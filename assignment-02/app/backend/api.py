"""Exam platform HTTP API: one Lambda behind an API Gateway HTTP API (route ANY /{proxy+}).

Hot path design: the 30-second autosave touches DynamoDB only (attempt META item + one item per
answer), never Aurora, so 3,000 students autosaving is ~100 writes/s against an on-demand table
rather than 100 transactions/s against the relational database.
"""
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone

import boto3
from botocore.config import Config

from common import caller, client, log, metric, new_id, respond, rows

ddb = boto3.resource("dynamodb", region_name=os.environ.get("AWS_REGION"))
answers = ddb.Table(os.environ.get("ANSWERS_TABLE", "exam-answers"))
MAX_UPLOAD = 50 * 1024 * 1024
ALLOWED = {".pdf": "application/pdf", ".zip": "application/zip"}


def handler(event, context):
    method = event.get("requestContext", {}).get("http", {}).get("method") or event.get("httpMethod", "GET")
    path = event.get("rawPath") or event.get("path") or "/"
    # CloudFront forwards /api/* unchanged; Floci's invoke URL may keep the stage prefix.
    path = re.sub(r"^/(\$default|api)(?=/)", "", path) or "/"
    if method == "OPTIONS":
        return respond(204, {})
    started = time.time()
    try:
        body = json.loads(event.get("body") or "{}") if event.get("body") else {}
    except json.JSONDecodeError:
        return respond(400, {"error": "body must be JSON"})
    try:
        result = route(method, path, body, event)
    except PermissionError as exc:
        result = respond(403, {"error": str(exc)})
    except LookupError as exc:
        result = respond(404, {"error": str(exc)})
    except ValueError as exc:
        result = respond(400, {"error": str(exc)})
    except Exception as exc:
        log(level="ERROR", route=f"{method} {path}", error=repr(exc))
        metric("ApiErrors", route=path.split("/")[1] if "/" in path else path)
        result = respond(500, {"error": "internal error"})
    metric("ApiLatency", (time.time() - started) * 1000, "Milliseconds",
           route=(path.strip("/").split("/") or ["root"])[0] or "root")
    return result


# --------------------------------------------------------------------------- routing
def route(method, path, body, event):
    if path == "/health":
        return respond(200, {"ok": True, "region": os.environ.get("AWS_REGION")})
    if path == "/auth/login" and method == "POST":
        return login(body)

    who = caller(event)
    if not who:
        return respond(401, {"error": "sign in required"})

    m = re.fullmatch(r"/exams/([\w-]+)/results", path)
    if m and method == "GET":
        return exam_results(who, m.group(1))
    m = re.fullmatch(r"/exams/([\w-]+)/(start|release)", path)
    if m and method == "POST":
        return start_exam(who, m.group(1)) if m.group(2) == "start" else release(who, m.group(1))
    m = re.fullmatch(r"/attempts/([\w.@-]+)/(answers|submit)", path)
    if m:
        if m.group(2) == "answers" and method == "PUT":
            return autosave(who, m.group(1), body)
        if m.group(2) == "submit" and method == "POST":
            return submit(who, m.group(1))
    routes = {
        ("GET", "/me"): lambda: respond(200, who),
        ("GET", "/exams"): lambda: list_exams(who),
        ("POST", "/exams"): lambda: create_exam(who, body),
        ("POST", "/uploads"): lambda: presign(who, body),
        ("GET", "/submissions"): lambda: list_submissions(who),
        ("GET", "/results"): lambda: my_results(who),
        ("POST", "/admin/users"): lambda: create_user(who, body),
    }
    fn = routes.get((method, path))
    if not fn:
        raise LookupError(f"no route {method} {path}")
    return fn()


def need(who, *roles):
    if who["role"] not in roles:
        raise PermissionError(f"{who['role']} may not do this")


# --------------------------------------------------------------------------- auth
def login(body):
    try:
        res = client("cognito-idp").initiate_auth(
            ClientId=os.environ["USER_POOL_CLIENT_ID"], AuthFlow="USER_PASSWORD_AUTH",
            AuthParameters={"USERNAME": body["username"], "PASSWORD": body["password"]})
    except KeyError:
        raise ValueError("username and password required")
    except Exception:
        metric("LoginFailures")
        return respond(401, {"error": "invalid credentials"})
    r = res["AuthenticationResult"]
    return respond(200, {"accessToken": r["AccessToken"], "idToken": r.get("IdToken"),
                         "expiresIn": r.get("ExpiresIn")})


def create_user(who, body):
    need(who, "admin")
    role = body.get("role", "student")
    group = {"student": "Students", "tutor": "Tutors", "admin": "Admins"}[role]
    idp, pool = client("cognito-idp"), os.environ["USER_POOL_ID"]
    idp.admin_create_user(UserPoolId=pool, Username=body["username"], MessageAction="SUPPRESS",
                          UserAttributes=[{"Name": "email", "Value": body["email"]},
                                          {"Name": "email_verified", "Value": "true"}])
    idp.admin_set_user_password(UserPoolId=pool, Username=body["username"],
                                Password=body["password"], Permanent=True)
    idp.admin_add_user_to_group(UserPoolId=pool, Username=body["username"], GroupName=group)
    return respond(201, {"username": body["username"], "role": role})


# --------------------------------------------------------------------------- exams
def list_exams(who):
    if who["role"] == "student":
        data = rows("SELECT exam_id, title, course_code, duration_minutes, opens_at, closes_at "
                    "FROM exams WHERE published ORDER BY opens_at")
    else:
        data = rows("SELECT exam_id, title, course_code, duration_minutes, opens_at, closes_at, "
                    "published, results_released FROM exams ORDER BY opens_at")
    return respond(200, {"exams": data})


def create_exam(who, body):
    need(who, "tutor", "admin")
    qs = body.get("questions") or []
    if not body.get("title") or not qs:
        raise ValueError("title and questions required")
    exam_id = new_id("exam")
    now = datetime.now(timezone.utc)
    rows("INSERT INTO exams (exam_id, title, course_code, duration_minutes, opens_at, closes_at, "
         "created_by, published) VALUES (:e, :t, :c, :d, :o, :cl, :u, true)",
         e=exam_id, t=body["title"], c=body.get("courseCode", "DSO303"),
         d=int(body.get("durationMinutes", 60)), o=body.get("opensAt") or now,
         cl=body.get("closesAt") or now + timedelta(days=7), u=who["username"])
    for i, q in enumerate(qs, 1):
        rows("INSERT INTO questions (exam_id, question_no, kind, prompt, options, correct, marks) "
             "VALUES (:e, :n, :k, :p, :o, :c, :m)", e=exam_id, n=i, k=q.get("kind", "mcq"),
             p=q["prompt"], o=json.dumps(q.get("options", [])), c=q.get("correct"), m=int(q.get("marks", 1)))
    return respond(201, {"examId": exam_id, "questions": len(qs)})


def start_exam(who, exam_id):
    need(who, "student")
    exam = rows("SELECT exam_id, title, duration_minutes FROM exams WHERE exam_id = :e AND published", e=exam_id)
    if not exam:
        raise LookupError("exam not found")
    exam = exam[0]
    attempt_id = f"{exam_id}_{who['username']}"
    meta = answers.get_item(Key={"attempt_id": attempt_id, "item": "META"}).get("Item")
    if not meta:   # first open: create the attempt; a re-open (e.g. after a crash) resumes it
        deadline = int(time.time()) + int(exam["duration_minutes"]) * 60
        meta = {"attempt_id": attempt_id, "item": "META", "username": who["username"],
                "exam_id": exam_id, "deadline": deadline, "status": "in_progress",
                "started_at": int(time.time())}
        answers.put_item(Item=meta, ConditionExpression="attribute_not_exists(attempt_id)")
        rows("INSERT INTO attempts (attempt_id, exam_id, username, status) VALUES (:a, :e, :u, 'in_progress') "
             "ON CONFLICT (attempt_id) DO NOTHING", a=attempt_id, e=exam_id, u=who["username"])
        metric("ExamStarts")   # no per-exam dimension: each exam id would be a new billed metric
        log(event="exam_start", exam=exam_id, attempt=attempt_id)
    saved = answers.query(KeyConditionExpression="attempt_id = :a",
                          ExpressionAttributeValues={":a": attempt_id})["Items"]
    qs = rows("SELECT question_no, kind, prompt, options, marks FROM questions WHERE exam_id = :e "
              "ORDER BY question_no", e=exam_id)
    for q in qs:
        q["options"] = json.loads(q["options"]) if isinstance(q["options"], str) else q["options"]
    return respond(200, {
        "attemptId": attempt_id, "title": exam["title"], "deadline": int(meta["deadline"]),
        "status": meta["status"], "questions": qs,
        "saved": {i["item"][2:]: i["value"] for i in saved if i["item"].startswith("Q#")},
    })


def autosave(who, attempt_id, body):
    """Called every 30 s by the client. DynamoDB only - the exam-peak hot path."""
    meta = answers.get_item(Key={"attempt_id": attempt_id, "item": "META"}).get("Item")
    if not meta or meta["username"] != who["username"]:
        raise PermissionError("not your attempt")
    if meta["status"] != "in_progress":
        raise ValueError("attempt already submitted")
    now = int(time.time())
    if now > int(meta["deadline"]) + 60:          # 60 s grace for a save already in flight
        raise ValueError("exam time is over")
    items = (body.get("answers") or {}).items()
    with answers.batch_writer() as bw:
        for qno, value in items:
            bw.put_item(Item={"attempt_id": attempt_id, "item": f"Q#{int(qno):03d}",
                              "value": str(value)[:5000], "saved_at": now})
    metric("AutosaveWrites", len(items))
    return respond(200, {"saved": len(items), "savedAt": now})


def submit(who, attempt_id):
    meta = answers.get_item(Key={"attempt_id": attempt_id, "item": "META"}).get("Item")
    if not meta or meta["username"] != who["username"]:
        raise PermissionError("not your attempt")
    answers.update_item(Key={"attempt_id": attempt_id, "item": "META"},
                        UpdateExpression="SET #s = :s, submitted_at = :t",
                        ExpressionAttributeNames={"#s": "status"},
                        ExpressionAttributeValues={":s": "submitted", ":t": int(time.time())})
    rows("UPDATE attempts SET status = 'submitted', submitted_at = now() WHERE attempt_id = :a", a=attempt_id)
    client("sqs").send_message(QueueUrl=os.environ["MARKING_QUEUE_URL"],
                               MessageBody=json.dumps({"attemptId": attempt_id, "examId": meta["exam_id"]}))
    metric("ExamSubmissions")
    return respond(202, {"attemptId": attempt_id, "status": "submitted", "marking": "queued"})


def release(who, exam_id):
    need(who, "tutor", "admin")
    exam = rows("UPDATE exams SET results_released = true WHERE exam_id = :e RETURNING title", e=exam_id)
    if not exam:
        raise LookupError("exam not found")
    res = rows("SELECT r.attempt_id, r.username, r.score, r.max_score FROM results r "
               "WHERE r.exam_id = :e", e=exam_id)
    sqs = client("sqs")
    for r in res:
        sqs.send_message(QueueUrl=os.environ["NOTIFY_QUEUE_URL"], MessageBody=json.dumps({
            "type": "results-released", "username": r["username"], "examTitle": exam[0]["title"],
            "score": r["score"], "maxScore": r["max_score"]}))
    return respond(202, {"examId": exam_id, "notificationsQueued": len(res)})


def exam_results(who, exam_id):
    need(who, "tutor", "admin")
    data = rows("SELECT attempt_id, username, score, max_score, needs_review, marked_at FROM results "
                "WHERE exam_id = :e ORDER BY username", e=exam_id)
    return respond(200, {"examId": exam_id, "results": data})


def my_results(who):
    data = rows("SELECT e.title, r.score, r.max_score, r.needs_review, r.marked_at FROM results r "
                "JOIN exams e USING (exam_id) WHERE r.username = :u AND e.results_released",
                u=who["username"])
    return respond(200, {"results": data})


# --------------------------------------------------------------------------- uploads
def presign(who, body):
    """Return a presigned PUT URL so the 50 MB file goes browser -> S3 and never through the API."""
    need(who, "student")
    name = os.path.basename(body.get("fileName", ""))
    ext = os.path.splitext(name)[1].lower()
    size = int(body.get("size", 0))
    if ext not in ALLOWED:
        raise ValueError("only PDF or ZIP files are accepted")
    if not 0 < size <= MAX_UPLOAD:
        raise ValueError("file must be between 1 byte and 50 MB")
    course = re.sub(r"[^A-Za-z0-9]", "", body.get("courseCode", "DSO303"))[:12]
    key = f"submissions/{course}/{who['username']}/{new_id('sub')}{ext}"
    # Floci: Lambda reaches S3 at http://floci:4566 but the browser needs localhost; on AWS
    # PUBLIC_S3_ENDPOINT is empty and boto3 signs for the real regional endpoint.
    public = os.environ.get("PUBLIC_S3_ENDPOINT") or None
    s3 = boto3.client("s3", region_name=os.environ.get("AWS_REGION"), endpoint_url=public,
                      config=Config(signature_version="s3v4", s3={"addressing_style": "path"}))
    url = s3.generate_presigned_url(
        "put_object", ExpiresIn=900,
        Params={"Bucket": os.environ["UPLOAD_BUCKET"], "Key": key, "ContentType": ALLOWED[ext],
                "Metadata": {"username": who["username"], "course": course, "original-name": name[:200]}})
    metric("UploadUrlsIssued")
    return respond(200, {"uploadUrl": url, "key": key, "contentType": ALLOWED[ext],
                         "headers": {"x-amz-meta-username": who["username"], "x-amz-meta-course": course,
                                     "x-amz-meta-original-name": name[:200]}})


def list_submissions(who):
    need(who, "tutor", "admin")
    data = rows("SELECT submission_id, course_code, username, original_name, size_bytes, status, "
                "received_at FROM submissions ORDER BY received_at DESC LIMIT 200")
    return respond(200, {"submissions": data})
