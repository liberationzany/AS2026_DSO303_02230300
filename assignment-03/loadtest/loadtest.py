"""Exam-start load test for the Assignment 2 platform, with CloudWatch as the source of proof.

Models the exam peak: students sign in, start the same exam, then autosave with no think time.
Virtual users (VUs) ramp up in stages, so the stage at which errors start shows where the bottleneck is.
The 30-second autosave timer is compressed to back-to-back requests, so 30 VUs here push more requests
per second than 900 real students do.

Every request result goes to CloudWatch (namespace ExamPlatform/LoadTest, dimension Run=<label>), next to
the metrics the API Lambda already emits itself (ExamPlatform/ApiLatency, ApiErrors). The report then
reads both back from CloudWatch, so the numbers come from the monitoring system, not just the client.

    python assignment-03/loadtest/loadtest.py --label before --stages 5,15,30 --seconds 30

Needs the environment that assignment-02/scripts/lib.sh exports (AWS CLI pointed at the target).
"""
import argparse
import json
import os
import subprocess
import sys
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone

A2 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "assignment-02")
sys.path.insert(0, os.path.join(A2, "scripts"))
from examcli import Api  # noqa: E402
import simulate  # noqa: E402  (reuses api_base, password, say, aws)

say, aws = simulate.say, simulate.aws
NS = "ExamPlatform/LoadTest"


class Recorder:
    """Thread-safe request log; flushes per-second aggregates to CloudWatch in the background."""

    def __init__(self, label):
        self.label, self.lock, self.rows = label, threading.Lock(), []
        self.pending = defaultdict(Counter)          # (epoch second) -> Counter(result)
        self.lat = defaultdict(list)

    def add(self, stage, op, ok, status, seconds):
        t = time.time()
        with self.lock:
            self.rows.append((t, stage, op, ok, status, seconds))
            sec = int(t)
            self.pending[sec]["OK" if ok else ("Timeout" if status == 599 else "5xx" if status >= 500 else "Error")] += 1
            if ok:
                self.lat[sec].append(seconds * 1000)

    def flush(self, final=False):
        now = int(time.time())
        with self.lock:
            secs = [s for s in self.pending if final or s < now]
            batch = [(s, self.pending.pop(s), self.lat.pop(s, [])) for s in secs]
        data = []
        for s, counts, lat in batch:
            ts = datetime.fromtimestamp(s, timezone.utc).isoformat()
            for result, n in counts.items():
                data.append({"MetricName": "Requests", "Timestamp": ts, "Value": n, "Unit": "Count",
                             "Dimensions": [{"Name": "Run", "Value": self.label}, {"Name": "Result", "Value": result}]})
            if lat:
                data.append({"MetricName": "Latency", "Timestamp": ts, "Unit": "Milliseconds",
                             "StatisticValues": {"SampleCount": len(lat), "Sum": sum(lat), "Minimum": min(lat), "Maximum": max(lat)},
                             "Dimensions": [{"Name": "Run", "Value": self.label}]})
        for i in range(0, len(data), 20):
            aws("cloudwatch", "put-metric-data", "--namespace", NS, "--metric-data", json.dumps(data[i:i + 20]), parse=False)


def timed(rec, stage, op, fn):
    t = time.time()
    try:
        out = fn()
        rec.add(stage, op, True, 200, time.time() - t)
        return out
    except Exception as e:  # examcli raises "METHOD path -> 500 {...}"; no HTTP status (timeout/reset) -> 599
        msg = str(e)
        status = next((int(w) for w in msg.split() if w.isdigit() and len(w) == 3), 599)
        rec.add(stage, op, False, status, time.time() - t)
        return None


def cw_sum(namespace, metric, dims, start, end, period=10, stat="Sum"):
    """Read a metric back from CloudWatch: returns {epoch: value}."""
    res = aws("cloudwatch", "get-metric-statistics", "--namespace", namespace, "--metric-name", metric,
              "--dimensions", *[f"Name={k},Value={v}" for k, v in dims.items()],
              "--start-time", datetime.fromtimestamp(start, timezone.utc).isoformat(),
              "--end-time", datetime.fromtimestamp(end, timezone.utc).isoformat(),
              "--period", str(period), "--statistics", stat)
    return {int(datetime.fromisoformat(p["Timestamp"].replace("Z", "+00:00")).timestamp()): p[stat]
            for p in res.get("Datapoints", [])}


def floci_pool_errors(since):
    """Root-cause evidence on Floci: count Lambda port-pool exhaustion lines in the emulator log."""
    if os.environ.get("TARGET", "floci") != "floci":
        return None
    out = subprocess.run(["docker", "logs", "floci", "--since", str(int(since))], capture_output=True, text=True)
    text = out.stdout + out.stderr
    return text.count("port pool exhausted")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--label", required=True, help="run name, e.g. before / after")
    p.add_argument("--stages", default="5,15,30", help="concurrent virtual users per stage")
    p.add_argument("--seconds", type=int, default=30, help="duration of each stage")
    p.add_argument("--out", help="write the JSON summary here")
    a = p.parse_args()
    stages = [int(x) for x in a.stages.split(",")]
    base, pw = simulate.api_base(), simulate.password()
    rec = Recorder(a.label)
    t_start = time.time()
    say(f"Load test '{a.label}': stages {stages} VUs x {a.seconds}s", api=base)

    tutor = Api(base, "tutor1", pw)
    exam = tutor.call("POST", "/exams", {
        "title": f"Load test {a.label} {time.strftime('%H%M%S')}", "courseCode": "DSO303", "durationMinutes": 30,
        "questions": [{"kind": "mcq", "prompt": "Q1", "options": ["a", "b"], "correct": "0", "marks": 1},
                      {"kind": "short", "prompt": "Q2", "marks": 1}]})["examId"]
    say("Fresh exam created for this run", exam=exam)

    stop_flush = threading.Event()

    def flusher():
        while not stop_flush.wait(5):
            rec.flush()
    threading.Thread(target=flusher, daemon=True).start()

    sessions, lock = {}, threading.Lock()

    def vu(i, stage, stop):
        user = f"student{i:02d}"
        with lock:
            sess = sessions.get(user)
        if sess is None:                                  # the exam-start burst: sign in + start
            api = timed(rec, stage, "login", lambda: Api(base, user, pw))
            att = api and timed(rec, stage, "start", lambda: api.call("POST", f"/exams/{exam}/start"))
            if not att:
                time.sleep(0.5)
                return vu(i, stage, stop) if not stop.is_set() else None
            sess = (api, att["attemptId"])
            with lock:
                sessions[user] = sess
        api, att = sess
        n = 0
        while not stop.is_set():
            n += 1
            timed(rec, stage, "autosave", lambda: api.call("PUT", f"/attempts/{att}/answers",
                                                            {"answers": {"1": str(n % 2), "2": f"draft {n}"}}))

    stage_windows, running = [], []
    for s_idx, n in enumerate(stages):
        stop = threading.Event()
        t0 = time.time()
        threads = [threading.Thread(target=vu, args=(i, n, stop), daemon=True) for i in range(1, n + 1)]
        for th in threads:
            th.start()
        time.sleep(a.seconds)
        stop.set()
        for th in threads:
            th.join(timeout=30)
        stage_windows.append((n, t0, time.time()))
        rows = [r for r in rec.rows if t0 <= r[0] <= time.time()]
        ok = [r for r in rows if r[3]]
        lat = sorted(r[5] for r in ok) or [0]
        say(f"stage {s_idx + 1}: {n} VUs", requests=len(rows), ok=len(ok),
            errors_5xx=sum(1 for r in rows if not r[3] and 500 <= r[4] < 599),
            timeouts=sum(1 for r in rows if not r[3] and r[4] == 599),
            success=f"{100 * len(ok) / max(1, len(rows)):.1f}%",
            rps=round(len(ok) / a.seconds, 1),
            errors_by_op=dict(Counter(f"{r[2]}:{r[4]}" for r in rows if not r[3])),
            p50_ms=round(lat[len(lat) // 2] * 1000), p95_ms=round(lat[max(0, int(len(lat) * .95) - 1)] * 1000))
    stop_flush.set()
    rec.flush(final=True)
    t_end = time.time()

    # ---------------------------------------------------------------- proof from CloudWatch
    time.sleep(3)
    say("Reading the run back from CloudWatch")
    cw = {r: cw_sum(NS, "Requests", {"Run": a.label, "Result": r}, t_start - 2, t_end + 2, period=1) for r in ("OK", "5xx", "Timeout", "Error")}
    report = {"label": a.label, "stages": [], "cloudwatch_namespace": NS}
    for n, t0, t1 in stage_windows:
        tot = {r: sum(v for k, v in cw[r].items() if int(t0) <= k < int(t1)) for r in cw}
        allr = sum(tot.values())
        report["stages"].append({"vus": n, "start": t0, "end": t1, "cw_ok": int(tot["OK"]), "cw_5xx": int(tot["5xx"]), "cw_timeouts": int(tot["Timeout"]), "cw_other_errors": int(tot["Error"]),
                                 "cw_ok_per_s": round(tot["OK"] / max(1, t1 - t0), 1),
                                 "cw_error_rate": f"{100 * (allr - tot['OK']) / max(1, allr):.1f}%"})
    api_errors = cw_sum("ExamPlatform", "ApiErrors", {}, t_start - 10, t_end + 10)
    report["server_side_ApiErrors"] = int(sum(api_errors.values()))
    report["floci_port_pool_exhausted_log_lines"] = floci_pool_errors(t_start - 5)
    streams = aws("logs", "describe-log-streams", "--log-group-name", f"/aws/lambda/{simulate.ENV}-api",
                  "--order-by", "LastEventTime", "--descending")["logStreams"]
    report["api_cold_starts"] = sum(1 for st in streams if st.get("creationTime", 0) >= (t_start - 1) * 1000)
    buckets = defaultdict(lambda: [0, 0])
    for r, idx in (("OK", 0), ("5xx", 1)):
        for k, v in cw[r].items():
            buckets[(k - int(t_start)) // 5 * 5][idx] += int(v)
    report["timeline_5s"] = [{"t": t, "ok": v[0], "5xx": v[1]} for t, v in sorted(buckets.items())]
    say("CloudWatch per stage", stages=report["stages"])
    say("CloudWatch 5 s timeline from run start (ok/5xx)", series=" ".join(f"{x['t']}s:{x['ok']}/{x['5xx']}" for x in report["timeline_5s"]))
    say("Root cause signal", api_lambda_ApiErrors=report["server_side_ApiErrors"],
        floci_port_pool_exhausted=report["floci_port_pool_exhausted_log_lines"],
        api_cold_starts_new_log_streams=report["api_cold_starts"])
    if a.out:
        os.makedirs(os.path.dirname(a.out), exist_ok=True)
        json.dump({**report, "window": [t_start, t_end]}, open(a.out, "w"), indent=2)


if __name__ == "__main__":
    main()
