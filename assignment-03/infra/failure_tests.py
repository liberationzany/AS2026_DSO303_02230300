"""Failure tests for the exam platform, each measured against the targets RPO 5 min and RTO 1 h.

    python assignment-03/infra/failure_tests.py az-loss          # F1 lose the Aurora writer's AZ under load
    python assignment-03/infra/failure_tests.py answers-corrupt  # F2 bad release overwrites answers -> DynamoDB PITR
    python assignment-03/infra/failure_tests.py marker-down      # F3 marking worker broken -> DLQ, alarm, redrive
    python assignment-03/infra/failure_tests.py file-deleted     # F4 submitted file deleted -> S3 version restore

RPO is measured as data that was acknowledged to a user and is missing afterwards (expressed as the
time window it covers). RTO is measured from the moment of failure to the moment service or data is
fully back. Run through run.sh so the transcript is saved to evidence/failure-tests/.
"""
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request

A2 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "assignment-02")
sys.path.insert(0, os.path.join(A2, "scripts"))
from examcli import Api  # noqa: E402
import simulate  # noqa: E402

say, aws, output = simulate.say, simulate.aws, simulate.output
ENV = simulate.ENV
RPO_TARGET, RTO_TARGET = 300, 3600


def verdict(name, rpo_s, rto_s, **extra):
    ok_rpo, ok_rto = rpo_s <= RPO_TARGET, rto_s <= RTO_TARGET
    say(f"RESULT {name}", RPO_s=round(rpo_s, 1), RPO_target_s=RPO_TARGET, RPO_met=ok_rpo,
        RTO_s=round(rto_s, 1), RTO_target_s=RTO_TARGET, RTO_met=ok_rto, **extra)
    return ok_rpo and ok_rto


def fresh_exam(label):
    tutor = Api(simulate.api_base(), "tutor1", simulate.password())
    return tutor, tutor.call("POST", "/exams", {
        "title": f"Failure test {label} {time.strftime('%H%M%S')}", "courseCode": "DSO303", "durationMinutes": 30,
        "questions": [{"kind": "mcq", "prompt": "Q1", "options": ["a", "b", "c"], "correct": "0", "marks": 1},
                      {"kind": "short", "prompt": "Q2", "marks": 1}]})["examId"]


def start_students(exam, n):
    base, pw = simulate.api_base(), simulate.password()
    out = []
    for i in range(1, n + 1):
        api = Api(base, f"student{i:02d}", pw)
        out.append((api, api.call("POST", f"/exams/{exam}/start")["attemptId"]))
    return out


# ----------------------------------------------------------------------------------------------- F1
def az_loss(students=15, before_s=20, after_s=60):
    """Writer AZ lost while students autosave: Aurora fails over, Lambda runs only in the other AZ."""
    cluster, fn = output("AuroraCluster"), f"{ENV}-api"
    members = aws("rds", "describe-db-clusters", "--db-cluster-identifier", cluster)["DBClusters"][0]["DBClusterMembers"]
    writer = next(m["DBInstanceIdentifier"] for m in members if m["IsClusterWriter"])
    az_of = {i["DBInstanceIdentifier"]: i["AvailabilityZone"] for i in aws("rds", "describe-db-instances")["DBInstances"]}
    vpc = aws("lambda", "get-function-configuration", "--function-name", fn)["VpcConfig"]
    subnets = aws("ec2", "describe-subnets", "--subnet-ids", *vpc["SubnetIds"])["Subnets"]
    lost_az = az_of[writer]
    survivors = [s["SubnetId"] for s in subnets if s["AvailabilityZone"] != lost_az]
    say("F1 setup", writer=writer, writer_az=lost_az, surviving_subnets=survivors)

    _, exam = fresh_exam("az-loss")
    sessions = start_students(exam, students)
    acked, log, stop = {}, [], threading.Event()           # acked[attempt] = (value, time acknowledged)

    def loop(api, att):
        n = 0
        while not stop.is_set():
            n += 1
            val, t = f"v{n}", time.time()
            try:
                api.call("PUT", f"/attempts/{att}/answers", {"answers": {"2": val}})
                acked[att] = (val, time.time())
                log.append((t, True))
            except Exception:
                log.append((t, False))
            time.sleep(1)

    threads = [threading.Thread(target=loop, args=s, daemon=True) for s in sessions]
    for th in threads:
        th.start()
    time.sleep(before_s)
    say(f"FAILURE INJECTED: {lost_az} lost - writer {writer} fails over, Lambda pinned to the surviving AZ")
    t_fail = time.time()
    aws("rds", "failover-db-cluster", "--db-cluster-identifier", cluster)
    aws("lambda", "update-function-configuration", "--function-name", fn, "--vpc-config",
        f"SubnetIds={','.join(survivors)},SecurityGroupIds={','.join(vpc['SecurityGroupIds'])}")
    members = aws("rds", "describe-db-clusters", "--db-cluster-identifier", cluster)["DBClusters"][0]["DBClusterMembers"]
    new_writer = next(m["DBInstanceIdentifier"] for m in members if m["IsClusterWriter"])
    failover_s = round(time.time() - t_fail, 1)
    say(f"Aurora writer is now {new_writer} ({az_of[new_writer]}) after {failover_s}s")
    time.sleep(after_s)
    stop.set()
    for th in threads:
        th.join(timeout=35)

    # RTO: time from failure until the last failed or stalled moment, i.e. when steady service resumed.
    after = sorted(x for x in log if x[0] >= t_fail)
    ok_times = [t for t, ok in after if ok]
    fails = [t for t, ok in after if not ok]
    gaps = [b - a for a, b in zip([t_fail] + ok_times, ok_times)]
    interruption = max(gaps or [0])
    rto = max(interruption, (max(fails) - t_fail) if fails else 0)
    # RPO: every acknowledged save must be readable afterwards.
    lost = []
    for api, att in sessions:
        saved = api.call("POST", f"/exams/{exam}/start")["saved"].get("002")
        if att in acked and saved != acked[att][0]:
            lost.append((att, acked[att], saved))
    rpo = max((time.time() - a[1][1] for a in lost), default=0)
    say("F1 data check", attempts=len(sessions), acknowledged_saves_lost=len(lost))
    say("F1 traffic", before_ok=sum(1 for t, ok in log if t < t_fail and ok), before_total=sum(1 for t, _ in log if t < t_fail),
        after_ok=len(ok_times), after_total=len(after), longest_gap_s=round(interruption, 1))
    aws("lambda", "update-function-configuration", "--function-name", fn, "--vpc-config",
        f"SubnetIds={','.join(vpc['SubnetIds'])},SecurityGroupIds={','.join(vpc['SecurityGroupIds'])}")
    say("Restored the API Lambda to both AZs (Aurora keeps the new writer - no failback needed)")
    return verdict("F1 AZ loss", rpo, rto, failover_s=failover_s)


# ----------------------------------------------------------------------------------------------- F2
def answers_corrupt(students=10):
    """A bad release blanks saved answers in DynamoDB; recover with point-in-time restore."""
    table = output("AnswersTable")
    _, exam = fresh_exam("answers-corrupt")
    sessions = start_students(exam, students)
    for i, (api, att) in enumerate(sessions):
        api.call("PUT", f"/attempts/{att}/answers", {"answers": {"1": str(i % 3), "2": f"essay by student {i + 1}"}})
    say(f"{students} students saved answers")
    time.sleep(2)
    restore_point = time.time()                            # last known-good moment (from logs/deploy time)
    time.sleep(2)

    say("FAILURE INJECTED: a faulty release overwrites every answer of this exam with an empty string")
    t_fail = time.time()
    for api, att in sessions:
        for q in ("Q#001", "Q#002"):
            aws("dynamodb", "update-item", "--table-name", table, "--key",
                json.dumps({"attempt_id": {"S": att}, "item": {"S": q}}),
                "--update-expression", "SET #v = :e", "--expression-attribute-names", '{"#v":"value"}',
                "--expression-attribute-values", '{":e":{"S":""}}', parse=False)
    damaged = sum(1 for api, att in sessions if not api.call("POST", f"/exams/{exam}/start")["saved"].get("002"))
    say("Impact: students re-opening the exam see blank answers", attempts_damaged=damaged)

    t_detect = time.time()
    restored = f"{table}-restore-{int(t_detect)}"
    ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(restore_point))
    say("RECOVERY 1/3: restore the table to the last good second into a new table", restore_to=ts, target=restored)
    aws("dynamodb", "restore-table-to-point-in-time", "--source-table-name", table,
        "--target-table-name", restored, "--restore-date-time", ts)
    simulate.wait_for("restored table ACTIVE", lambda: aws("dynamodb", "describe-table", "--table-name", restored)
                      ["Table"]["TableStatus"] == "ACTIVE", timeout=1800, every=2)
    say("RECOVERY 2/3: copy only the damaged exam's items back (other exams keep newer data)")
    copied = 0
    for api, att in sessions:
        items = aws("dynamodb", "query", "--table-name", restored, "--key-condition-expression", "attempt_id = :a",
                    "--expression-attribute-values", json.dumps({":a": {"S": att}}))["Items"]
        for it in items:
            aws("dynamodb", "put-item", "--table-name", table, "--item", json.dumps(it), parse=False)
            copied += 1
    say("RECOVERY 3/3: verify through the API, then drop the restore table", items_copied=copied)
    bad = [att for i, (api, att) in enumerate(sessions)
           if api.call("POST", f"/exams/{exam}/start")["saved"].get("002") != f"essay by student {i + 1}"]
    rto = time.time() - t_fail
    aws("dynamodb", "delete-table", "--table-name", restored)
    rpo = t_fail - restore_point if bad == [] else float("inf")
    say("F2 data check", attempts=len(sessions), still_wrong=len(bad))
    return verdict("F2 answers corrupted", rpo, rto,
                   note="RPO = writes between the restore point and the corruption (none were made here)")


# ----------------------------------------------------------------------------------------------- F3
def marker_down(students=8):
    """Marking Lambda cannot reach the database (bad config release): messages retry, land in the
    DLQ, the alarm fires; fix the config and redrive. Visibility timeout is shortened for the test
    only (180 s -> 5 s) so five receives take seconds instead of 15 minutes."""
    fn = f"{ENV}-marker"
    q_url = aws("sqs", "get-queue-url", "--queue-name", f"{ENV}-marking")["QueueUrl"]
    dlq_url = aws("sqs", "get-queue-url", "--queue-name", f"{ENV}-marking-dlq")["QueueUrl"]
    dlq_arn = aws("sqs", "get-queue-attributes", "--queue-url", dlq_url, "--attribute-names", "QueueArn")["Attributes"]["QueueArn"]
    env = aws("lambda", "get-function-configuration", "--function-name", fn)["Environment"]["Variables"]
    tutor, exam = fresh_exam("marker-down")
    sessions = start_students(exam, students)
    for api, att in sessions:
        api.call("PUT", f"/attempts/{att}/answers", {"answers": {"1": "0", "2": "short answer"}})

    def set_env(e):
        aws("lambda", "update-function-configuration", "--function-name", fn,
            "--environment", json.dumps({"Variables": e}), parse=False)

    aws("sqs", "set-queue-attributes", "--queue-url", q_url, "--attributes", "VisibilityTimeout=5", parse=False)
    say("FAILURE INJECTED: marker released with a wrong DB port (connection refused)")
    t_fail = time.time()
    set_env({**env, "DB_PORT": "1"})
    for api, att in sessions:
        api.call("POST", f"/attempts/{att}/submit", expect=202)
    say(f"{students} exams submitted while marking is broken (students still get 202 'marking queued')")

    depth = lambda u: int(aws("sqs", "get-queue-attributes", "--queue-url", u, "--attribute-names",
                              "ApproximateNumberOfMessages")["Attributes"]["ApproximateNumberOfMessages"])
    simulate.wait_for(f"all {students} messages in the DLQ after 5 failed receives", lambda: depth(dlq_url) >= students, timeout=300)
    alarm = lambda: aws("cloudwatch", "describe-alarms", "--alarm-names", f"{ENV}-marking-dlq-not-empty")["MetricAlarms"][0]["StateValue"]
    try:
        simulate.wait_for("alarm exam-marking-dlq-not-empty in ALARM (ops paged via SNS)", lambda: alarm() == "ALARM", timeout=180, every=5)
    except TimeoutError:
        say("alarm did not reach ALARM within 180 s on this target", state=alarm())
    t_detect = time.time()
    marked = lambda: len(tutor.call("GET", f"/exams/{exam}/results")["results"])
    say("Impact so far", results_written=marked(), messages_in_dlq=depth(dlq_url))

    say("RECOVERY 1/2: roll the marker config back")
    set_env(env)
    say("RECOVERY 2/2: redrive the DLQ back to the marking queue")
    aws("sqs", "start-message-move-task", "--source-arn", dlq_arn)
    simulate.wait_for(f"all {students} results written", lambda: marked() >= students, timeout=300)
    rto = time.time() - t_fail
    aws("sqs", "set-queue-attributes", "--queue-url", q_url, "--attributes", "VisibilityTimeout=180", parse=False)
    say("Queue visibility timeout restored to 180 s")
    lost = students - marked()
    return verdict("F3 marking worker down", 0 if lost == 0 else float("inf"), rto,
                   submissions_lost=lost, detection_s=round(t_detect - t_fail, 1),
                   note="RTO here includes the compressed retry window; on AWS add up to 5 x 180 s before the DLQ alarm")


# ----------------------------------------------------------------------------------------------- F4
def file_deleted():
    """A submitted file is deleted by mistake (or by a compromised tutor account); restore its
    previous version - the bucket is versioned."""
    bucket = output("UploadsBucket")
    base, pw = simulate.api_base(), simulate.password()
    api = Api(base, "student04", pw)
    body = os.urandom(2 * 1024 * 1024)
    p = api.call("POST", "/uploads", {"fileName": "f4-report.pdf", "size": len(body), "courseCode": "DSO303"})
    req = urllib.request.Request(p["uploadUrl"], data=body, method="PUT")
    req.add_header("content-type", p["contentType"])
    for k, v in (p.get("headers") or {}).items():
        req.add_header(k, v)
    urllib.request.urlopen(req).read()
    key = p["key"]
    head = aws("s3api", "head-object", "--bucket", bucket, "--key", key)
    say("Submission stored", key=key, version=head.get("VersionId"), etag=head["ETag"])

    say("FAILURE INJECTED: the object is deleted")
    t_fail = time.time()
    aws("s3api", "delete-object", "--bucket", bucket, "--key", key)
    try:
        aws("s3api", "head-object", "--bucket", bucket, "--key", key)
        say("Impact: object still readable (unexpected)")
    except RuntimeError as e:
        say("Impact: tutor download fails", error=str(e)[-60:])

    say("RECOVERY: find the delete marker and remove it, so the previous version is current again")
    versions = aws("s3api", "list-object-versions", "--bucket", bucket, "--prefix", key)
    marker = next(m for m in versions.get("DeleteMarkers", []) if m["Key"] == key and m["IsLatest"])
    aws("s3api", "delete-object", "--bucket", bucket, "--key", key, "--version-id", marker["VersionId"])
    after = aws("s3api", "head-object", "--bucket", bucket, "--key", key)
    rto = time.time() - t_fail
    same = after["ETag"] == head["ETag"] and after.get("VersionId") == head.get("VersionId")
    say("Restored", version=after.get("VersionId"), etag=after["ETag"], identical_to_original=same)
    return verdict("F4 file deleted", 0 if same else float("inf"), rto)


if __name__ == "__main__":
    tests = {"az-loss": az_loss, "answers-corrupt": answers_corrupt, "marker-down": marker_down, "file-deleted": file_deleted}
    ok = tests[sys.argv[1]]()
    sys.exit(0 if ok else 1)
