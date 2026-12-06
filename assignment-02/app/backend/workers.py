"""Asynchronous workers. Each is an SQS-triggered Lambda with its own DLQ.

- mark:        exam submitted   -> auto-mark MCQs, flag short answers for review
- submission:  S3 ObjectCreated -> validate file, record it, email the course tutor
- notify:      results released -> email the student

Failures raise, so SQS retries the message and, after maxReceiveCount, moves it to the DLQ:
nothing is lost silently. Each handler reports partial batch failures so one bad message
does not force good ones in the same batch to be re-processed.
"""
import json
import os
import urllib.parse

import boto3

from common import client, log, metric, rows

ddb = boto3.resource("dynamodb", region_name=os.environ.get("AWS_REGION"))
MAX_UPLOAD = 50 * 1024 * 1024


def _batch(event, fn):
    failures = []
    for rec in event.get("Records", []):
        try:
            fn(json.loads(rec["body"]))
        except Exception as exc:
            log(level="ERROR", worker=fn.__name__, messageId=rec.get("messageId"), error=repr(exc))
            metric("WorkerFailures", worker=fn.__name__)
            failures.append({"itemIdentifier": rec["messageId"]})
    return {"batchItemFailures": failures}


# --------------------------------------------------------------------------- marking
def mark_handler(event, context):
    return _batch(event, mark_one)


def mark_one(msg):
    attempt_id, exam_id = msg["attemptId"], msg["examId"]
    table = ddb.Table(os.environ["ANSWERS_TABLE"])
    items = table.query(KeyConditionExpression="attempt_id = :a",
                        ExpressionAttributeValues={":a": attempt_id})["Items"]
    given = {int(i["item"][2:]): i["value"] for i in items if i["item"].startswith("Q#")}
    username = next(i["username"] for i in items if i["item"] == "META")
    score = max_score = 0
    needs_review = False
    for q in rows("SELECT question_no, kind, correct, marks FROM questions WHERE exam_id = :e", e=exam_id):
        max_score += q["marks"]
        if q["kind"] == "mcq":
            if str(given.get(q["question_no"], "")).strip() == str(q["correct"]).strip():
                score += q["marks"]
        elif given.get(q["question_no"]):
            needs_review = True          # short answers go to the tutor's marking queue
    rows("INSERT INTO results (attempt_id, exam_id, username, score, max_score, needs_review) "
         "VALUES (:a, :e, :u, :s, :m, :r) ON CONFLICT (attempt_id) DO UPDATE SET score = :s, "
         "max_score = :m, needs_review = :r, marked_at = now()",
         a=attempt_id, e=exam_id, u=username, s=score, m=max_score, r=needs_review)
    rows("UPDATE attempts SET status = 'marked' WHERE attempt_id = :a", a=attempt_id)
    metric("AttemptsMarked")
    log(event="marked", attempt=attempt_id, score=score, max=max_score, review=needs_review)


# --------------------------------------------------------------------------- uploads
def submission_handler(event, context):
    return _batch(event, process_upload)


def process_upload(msg):
    if msg.get("Event") == "s3:TestEvent":
        return
    for r in msg.get("Records", []):
        bucket = r["s3"]["bucket"]["name"]
        key = urllib.parse.unquote_plus(r["s3"]["object"]["key"])
        s3 = client("s3")
        head = s3.head_object(Bucket=bucket, Key=key)
        meta = head.get("Metadata", {})
        size = head["ContentLength"]
        parts = key.split("/")                     # submissions/<course>/<username>/<id>.<ext>
        course, username = parts[1], parts[2]
        sub_id = os.path.splitext(parts[-1])[0]
        status = "received"
        if size > MAX_UPLOAD or not key.lower().endswith((".pdf", ".zip")):
            status = "rejected"                    # defence in depth: the presign check can be bypassed
        rows("INSERT INTO submissions (submission_id, course_code, username, s3_key, original_name, "
             "size_bytes, status) VALUES (:i, :c, :u, :k, :n, :s, :st) ON CONFLICT (submission_id) DO NOTHING",
             i=sub_id, c=course, u=username, k=key, n=meta.get("original-name", parts[-1]), s=size, st=status)
        tutor = rows("SELECT tutor_email FROM courses WHERE course_code = :c", c=course)
        if tutor and status == "received":
            send_email(tutor[0]["tutor_email"], f"[{course}] New submission from {username}",
                       f"{username} submitted {meta.get('original-name', parts[-1])} "
                       f"({size / 1048576:.1f} MB).\nSubmission id: {sub_id}\n")
        metric("SubmissionsReceived", status=status)
        log(event="submission", id=sub_id, size=size, status=status, notified=bool(tutor))


# --------------------------------------------------------------------------- notifications
def notify_handler(event, context):
    return _batch(event, notify_one)


def notify_one(msg):
    if msg.get("type") == "results-released":
        idp = client("cognito-idp")
        user = idp.admin_get_user(UserPoolId=os.environ["USER_POOL_ID"], Username=msg["username"])
        email = {a["Name"]: a["Value"] for a in user["UserAttributes"]}.get("email")
        send_email(email, f"Results released: {msg['examTitle']}",
                   f"Your result for {msg['examTitle']}: {msg['score']}/{msg['maxScore']}.\n"
                   f"Sign in to the exam portal for details.\n")
        metric("ResultEmailsSent")


def send_email(to, subject, text):
    client("ses").send_email(
        Source=os.environ["MAIL_FROM"], Destination={"ToAddresses": [to]},
        Message={"Subject": {"Data": subject}, "Body": {"Text": {"Data": text}}})


# --------------------------------------------------------------------------- schema
SCHEMA = """
CREATE TABLE IF NOT EXISTS courses (
  course_code TEXT PRIMARY KEY, title TEXT NOT NULL, tutor_email TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS exams (
  exam_id TEXT PRIMARY KEY, title TEXT NOT NULL, course_code TEXT REFERENCES courses,
  duration_minutes INT NOT NULL, opens_at TIMESTAMPTZ NOT NULL, closes_at TIMESTAMPTZ NOT NULL,
  created_by TEXT NOT NULL, published BOOLEAN DEFAULT false, results_released BOOLEAN DEFAULT false);
CREATE TABLE IF NOT EXISTS questions (
  exam_id TEXT REFERENCES exams, question_no INT, kind TEXT CHECK (kind IN ('mcq','short')),
  prompt TEXT NOT NULL, options JSONB DEFAULT '[]', correct TEXT, marks INT DEFAULT 1,
  PRIMARY KEY (exam_id, question_no));
CREATE TABLE IF NOT EXISTS attempts (
  attempt_id TEXT PRIMARY KEY, exam_id TEXT REFERENCES exams, username TEXT NOT NULL,
  status TEXT NOT NULL, started_at TIMESTAMPTZ DEFAULT now(), submitted_at TIMESTAMPTZ);
CREATE TABLE IF NOT EXISTS results (
  attempt_id TEXT PRIMARY KEY REFERENCES attempts, exam_id TEXT REFERENCES exams, username TEXT,
  score INT, max_score INT, needs_review BOOLEAN DEFAULT false, marked_at TIMESTAMPTZ DEFAULT now());
CREATE TABLE IF NOT EXISTS submissions (
  submission_id TEXT PRIMARY KEY, course_code TEXT, username TEXT, s3_key TEXT, original_name TEXT,
  size_bytes BIGINT, status TEXT, received_at TIMESTAMPTZ DEFAULT now());
"""


def migrate_handler(event, context):
    """Idempotent schema + reference data. Invoked by the deploy pipeline after every deploy."""
    for stmt in [s.strip() for s in SCHEMA.split(";") if s.strip()]:
        rows(stmt)
    for c in event.get("courses", []):
        rows("INSERT INTO courses VALUES (:c, :t, :e) ON CONFLICT (course_code) DO UPDATE SET "
             "tutor_email = :e", c=c["code"], t=c["title"], e=c["tutorEmail"])
    tables = rows("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY 1")
    return {"tables": [t["table_name"] for t in tables]}
