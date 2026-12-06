"""Simulate the two request walkthroughs and an Availability Zone failure against a deployed
stack, printing a timestamped transcript (saved under evidence/ by scripts/simulate.sh).

  python scripts/simulate.py walkthrough1   # student opens an exam, answers autosave
  python scripts/simulate.py walkthrough2   # student uploads a 40 MB assignment, tutor notified
  python scripts/simulate.py az-failure     # lose AZ-a while students keep autosaving

Requires the environment that scripts/lib.sh exports (AWS CLI pointed at the target).
"""
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request

sys.path.insert(0, os.path.dirname(__file__))
from examcli import Api  # noqa: E402

ENV = os.environ.get("ENV_NAME", "exam")
STACK = f"{ENV}-platform"
T0 = time.time()


def say(msg, **kv):
    extra = "  " + json.dumps(kv, default=str) if kv else ""
    print(f"[{time.strftime('%H:%M:%S')} +{time.time() - T0:6.2f}s] {msg}{extra}", flush=True)


def aws(*args, parse=True):
    out = subprocess.run(["aws", *args, "--output", "json"], capture_output=True, text=True)
    if out.returncode:
        raise RuntimeError(f"aws {' '.join(args)}: {out.stderr.strip()}")
    return json.loads(out.stdout) if parse and out.stdout.strip() else out.stdout


def output(key):
    outs = aws("cloudformation", "describe-stacks", "--stack-name", STACK)["Stacks"][0]["Outputs"]
    return next(o["OutputValue"] for o in outs if o["OutputKey"] == key)


def api_base():
    if os.environ.get("TARGET", "floci") == "floci":
        return f"{os.environ['AWS_ENDPOINT_URL']}/_aws/execute-api/{output('ApiId')}/$default"
    return output("ApiEndpoint")


def password():
    path = os.path.join(os.path.dirname(__file__), "..", ".local", "demo-users.env")
    return open(path).read().split("=", 1)[1].strip()


def wait_for(desc, fn, timeout=120, every=2):
    start = time.time()
    while time.time() - start < timeout:
        v = fn()
        if v:
            say(f"{desc} after {time.time() - start:.1f}s")
            return v
        time.sleep(every)
    raise TimeoutError(desc)


def emails_to(addr):
    if os.environ.get("TARGET", "floci") != "floci":
        return []
    raw = urllib.request.urlopen(os.environ["AWS_ENDPOINT_URL"] + "/_aws/ses").read()
    return [m for m in json.loads(raw)["messages"] if addr in json.dumps(m.get("Destination", m))]


def demo_exam(api):
    return next(e for e in api.call("GET", "/exams")["exams"] if e["title"].startswith("DSO303 Mid-term"))


# ----------------------------------------------------------------------------- walkthrough 1
def walkthrough1(student="student01"):
    base, pw = api_base(), password()
    say("1. Student signs in (Cognito USER_PASSWORD_AUTH via POST /auth/login)", api=base)
    s = Api(base, student, pw)
    say("   access token issued", token_prefix=s.token[:16] + "...")
    exam = demo_exam(s)
    say("2. GET /exams -> exam list from Aurora", exam=exam["exam_id"], title=exam["title"])
    t = time.time()
    a = s.call("POST", f"/exams/{exam['exam_id']}/start")
    say(f"3. POST /exams/{{id}}/start -> attempt META written to DynamoDB, questions read from Aurora "
        f"({(time.time() - t) * 1000:.0f} ms)", attempt=a["attemptId"], questions=len(a["questions"]),
        deadline=a["deadline"], status=a["status"])
    if a["status"] != "in_progress":
        say("   attempt already submitted on an earlier run - walkthrough 1 needs a fresh student")
        return
    saves = [{"1": "0"}, {"1": "0", "2": "0"}, {"3": "1", "4": "Login is the only route an attacker can brute-force; "
                                                         "a campus NAT shares one IP across hundreds of students."}]
    for i, batch in enumerate(saves, 1):
        t = time.time()
        r = s.call("PUT", f"/attempts/{a['attemptId']}/answers", {"answers": batch})
        say(f"4.{i} autosave tick {i} (client timer: every 30 s; compressed here) -> PUT /attempts/{{id}}/answers "
            f"({(time.time() - t) * 1000:.0f} ms)", saved=r["saved"], answers=list(batch))
    item = aws("dynamodb", "get-item", "--table-name", output("AnswersTable"),
               "--key", json.dumps({"attempt_id": {"S": a["attemptId"]}, "item": {"S": "Q#004"}}))
    say("5. Proof in DynamoDB: Q#004 as stored", saved_at=item["Item"]["saved_at"]["N"],
        value=item["Item"]["value"]["S"][:40] + "...")
    say("6. Browser crash simulated: a new session re-opens the exam")
    s2 = Api(base, student, pw)
    a2 = s2.call("POST", f"/exams/{exam['exam_id']}/start")
    say("   saved answers restored from DynamoDB - nothing lost", restored=sorted(a2["saved"]),
        same_deadline=a2["deadline"] == a["deadline"])
    r = s2.call("POST", f"/attempts/{a['attemptId']}/submit")
    say("7. POST /attempts/{id}/submit -> 202, message on the marking queue", **r)
    res = wait_for("8. marker Lambda (SQS-triggered) wrote the result row",
                   lambda: _result_for(exam["exam_id"], a["attemptId"]), timeout=180)
    say("   result", **res)
    tutor = Api(base, "tutor1", pw)
    rel = tutor.call("POST", f"/exams/{exam['exam_id']}/release")
    say("9. Tutor releases results -> one notify message per result", **rel)
    wait_for(f"10. notifier Lambda sent the results email to {student}",
             lambda: [m for m in emails_to(f"{student}@") if "Results released" in json.dumps(m)], timeout=180)
    say("11. Student sees the released result", results=s2.call("GET", "/results")["results"])


def _result_for(exam_id, attempt_id):
    res = Api(api_base(), "tutor1", password()).call("GET", f"/exams/{exam_id}/results")["results"]
    return next((r for r in res if r["attempt_id"] == attempt_id), None)


# ----------------------------------------------------------------------------- walkthrough 2
def walkthrough2(student="student02", size_mb=40):
    base, pw = api_base(), password()
    s = Api(base, student, pw)
    size = size_mb * 1024 * 1024
    say(f"1. Student signs in and asks for an upload URL for a {size_mb} MB PDF")
    t = time.time()
    p = s.call("POST", "/uploads", {"fileName": "cloud-architecture-report.pdf", "size": size, "courseCode": "DSO303"})
    say(f"2. POST /uploads -> presigned S3 PUT URL, valid 15 min ({(time.time() - t) * 1000:.0f} ms); "
        f"the API never handles the file bytes", key=p["key"])
    try:
        s.call("POST", "/uploads", {"fileName": "huge.pdf", "size": 60 * 1024 * 1024}, expect=400)
        say("   guard rail: a 60 MB request is refused with 400 before any URL is issued")
        s.call("POST", "/uploads", {"fileName": "malware.exe", "size": 1000}, expect=400)
        say("   guard rail: a .exe is refused with 400")
    except RuntimeError as e:
        say("   guard rail check FAILED", error=str(e))
    body = b"%PDF-1.7\n" + os.urandom(size - 9)
    req = urllib.request.Request(p["uploadUrl"], data=body, method="PUT")
    req.add_header("content-type", p["contentType"])
    for k, v in p["headers"].items():
        req.add_header(k, v)
    t = time.time()
    with urllib.request.urlopen(req, timeout=300) as r:
        status = r.status
    secs = time.time() - t
    say(f"3. Browser PUTs {size_mb} MB straight to S3 -> HTTP {status} in {secs:.1f}s "
        f"({size_mb / secs:.0f} MB/s)")
    head = aws("s3api", "head-object", "--bucket", output("UploadsBucket"), "--key", p["key"])
    say("4. Object stored KMS-encrypted and versioned", bytes=head["ContentLength"],
        sse=head.get("ServerSideEncryption"), kms_key=str(head.get("SSEKMSKeyId", ""))[-12:],
        version=head.get("VersionId"))
    say("5. S3 ObjectCreated -> SQS exam-submission-events -> submission-processor Lambda")
    tutor = Api(base, "tutor1", pw)
    sub_id = os.path.splitext(p["key"].rsplit("/", 1)[1])[0]
    row = wait_for("6. submission recorded in Aurora", lambda: next(
        (x for x in tutor.call("GET", "/submissions")["submissions"] if x["submission_id"] == sub_id), None),
        timeout=180)
    say("   tutor's GET /submissions shows it", **{k: row[k] for k in ("username", "original_name", "size_bytes", "status")})
    mail = wait_for("7. SES email delivered to the course tutor",
                    lambda: [m for m in emails_to("tutor1@") if sub_id in json.dumps(m)], timeout=120)
    say("   email", message=json.dumps(mail[-1])[:300])


# ----------------------------------------------------------------------------- AZ failure
def az_failure(students=20, seconds=90):
    base, pw = api_base(), password()
    cluster = output("AuroraCluster")
    fn = f"{ENV}-api"
    members = aws("rds", "describe-db-clusters", "--db-cluster-identifier", cluster)["DBClusters"][0]["DBClusterMembers"]
    writer = next(m["DBInstanceIdentifier"] for m in members if m["IsClusterWriter"])
    insts = {i["DBInstanceIdentifier"]: i["AvailabilityZone"] for i in aws("rds", "describe-db-instances")["DBInstances"]
             if i["DBInstanceIdentifier"] in [m["DBInstanceIdentifier"] for m in members]}
    say("Before: Aurora writer and reader", writer=writer, azs=insts)
    vpc = aws("lambda", "get-function-configuration", "--function-name", fn)["VpcConfig"]
    subnets = aws("ec2", "describe-subnets", "--subnet-ids", *vpc["SubnetIds"])["Subnets"]
    say("Before: API Lambda subnets", subnets={s["SubnetId"]: s["AvailabilityZone"] for s in subnets})

    exam = demo_exam(Api(base, "student03", pw))
    sessions = []
    for i in range(1, students + 1):
        u = f"student{i:02d}"
        try:
            api = Api(base, u, pw)
            a = api.call("POST", f"/exams/{exam['exam_id']}/start")
            if a["status"] == "in_progress":
                sessions.append((api, a["attemptId"]))
        except Exception as e:
            say(f"   {u} could not start", error=str(e)[:80])
    say(f"{len(sessions)} students mid-exam; each autosaves continuously during the test")

    stats = {"ok": 0, "err": 0, "errors": [], "timeline": []}
    stop = threading.Event()

    def student_loop(api, att):
        n = 0
        while not stop.is_set():
            n += 1
            t = time.time()
            try:
                api.call("PUT", f"/attempts/{att}/answers", {"answers": {"1": str(n % 3)}})
                stats["ok"] += 1
                stats["timeline"].append((t - T0, 1, time.time() - t))
            except Exception as e:
                stats["err"] += 1
                stats["errors"].append((round(t - T0, 1), str(e)[:100]))
                stats["timeline"].append((t - T0, 0, time.time() - t))
            time.sleep(1)

    threads = [threading.Thread(target=student_loop, args=s, daemon=True) for s in sessions]
    for th in threads:
        th.start()
    time.sleep(10)                     # warm-up: cold starts are excluded from the baseline
    t_base = time.time()
    say("Warm-up done; baseline window starts")
    time.sleep(20)
    good_az = next(s["AvailabilityZone"] for s in subnets if s["AvailabilityZone"] != insts[writer])
    survivors = [s["SubnetId"] for s in subnets if s["AvailabilityZone"] == good_az]
    say(f"FAILURE: {insts[writer]} lost. (a) Aurora writer {writer} fails over; "
        f"(b) Lambda can no longer place ENIs in {insts[writer]} -> runs only in {good_az}")
    t_fail = time.time()
    aws("rds", "failover-db-cluster", "--db-cluster-identifier", cluster)
    aws("lambda", "update-function-configuration", "--function-name", fn,
        "--vpc-config", f"SubnetIds={','.join(survivors)},SecurityGroupIds={','.join(vpc['SecurityGroupIds'])}")
    members = aws("rds", "describe-db-clusters", "--db-cluster-identifier", cluster)["DBClusters"][0]["DBClusterMembers"]
    new_writer = next(m["DBInstanceIdentifier"] for m in members if m["IsClusterWriter"])
    say(f"After failover ({time.time() - t_fail:.1f}s): writer is now {new_writer} in {insts[new_writer]}")
    time.sleep(max(10, seconds - 10))
    stop.set()
    for th in threads:
        th.join(timeout=20)

    before = [x for x in stats["timeline"] if t_base - T0 <= x[0] < t_fail - T0]
    after = [x for x in stats["timeline"] if x[0] >= t_fail - T0]

    def summary(xs):
        ok = [x for x in xs if x[1]]
        lat = sorted(x[2] for x in ok) or [0]
        return {"requests": len(xs), "ok": len(ok), "success_rate": f"{100 * len(ok) / max(1, len(xs)):.2f}%",
                "p50_ms": round(lat[len(lat) // 2] * 1000), "p95_ms": round(lat[int(len(lat) * .95) - 1] * 1000), "max_ms": round(lat[-1] * 1000)}

    say("Autosave results BEFORE the failure", **summary(before))
    say("Autosave results AFTER the failure", **summary(after))
    say("Timeline (5 s buckets, relative to the failure; ok/total)")
    buckets = {}
    for t, ok, _ in stats["timeline"]:
        if t < t_base - T0:
            continue
        b = int((t - (t_fail - T0)) // 5) * 5
        o, n = buckets.get(b, (0, 0))
        buckets[b] = (o + ok, n + 1)
    print("    " + "  ".join(f"{b:+d}s:{o}/{n}" for b, (o, n) in sorted(buckets.items())), flush=True)
    if stats["errors"]:
        say("errors seen", first=stats["errors"][:5], total=len(stats["errors"]))
    lost = 0
    for api, att in sessions:
        r = api.call("POST", f"/exams/{exam['exam_id']}/start")
        if not r["saved"]:
            lost += 1
    say("Data check: every in-progress attempt still has its saved answers", attempts=len(sessions), attempts_with_no_answers=lost)
    say("Restoring both AZs for the API Lambda")
    aws("lambda", "update-function-configuration", "--function-name", fn,
        "--vpc-config", f"SubnetIds={','.join(vpc['SubnetIds'])},SecurityGroupIds={','.join(vpc['SecurityGroupIds'])}")


if __name__ == "__main__":
    {"walkthrough1": walkthrough1, "walkthrough2": walkthrough2, "az-failure": az_failure}[sys.argv[1]](*sys.argv[2:])
