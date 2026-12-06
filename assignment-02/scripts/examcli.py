"""Tiny client for the exam platform API - used by seeding, the walkthrough simulations and the
load test. Standard library only, so it runs anywhere Python does (including CI)."""
import argparse
import json
import sys
import time
import urllib.error
import urllib.request


class Api:
    def __init__(self, base, user=None, password=None, timeout=30):
        self.base, self.timeout, self.token = base.rstrip("/"), timeout, None
        if user:
            self.token = self.call("POST", "/auth/login", {"username": user, "password": password})["accessToken"]

    def call(self, method, path, body=None, expect=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("content-type", "application/json")
        if self.token:
            req.add_header("authorization", "Bearer " + self.token)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                status, raw = r.status, r.read()
        except urllib.error.HTTPError as e:
            status, raw = e.code, e.read()
        payload = json.loads(raw or b"{}")
        if expect is None and status >= 400:
            raise RuntimeError(f"{method} {path} -> {status} {payload}")
        if expect is not None and status != expect:
            raise RuntimeError(f"{method} {path} -> {status} (expected {expect}) {payload}")
        return payload


DEMO_EXAM = {
    "title": "DSO303 Mid-term Quiz",
    "courseCode": "DSO303",
    "durationMinutes": 45,
    "questions": [
        {"kind": "mcq", "prompt": "Which service keeps 50 MB uploads off the API path?",
         "options": ["Amazon S3 presigned URL", "API Gateway binary media", "Lambda /tmp"], "correct": "0", "marks": 2},
        {"kind": "mcq", "prompt": "Aurora's reader in AZ-b is promoted when...",
         "options": ["the writer's AZ fails", "CPU exceeds 80%", "a backup runs"], "correct": "0", "marks": 2},
        {"kind": "mcq", "prompt": "Which store absorbs the 30-second autosave writes?",
         "options": ["Aurora", "DynamoDB on-demand", "ElastiCache"], "correct": "1", "marks": 2},
        {"kind": "short", "prompt": "In one sentence, why is the WAF rate limit scoped to the login route?", "marks": 4},
    ],
}


def ensure_demo_exam(api):
    exams = api.call("GET", "/exams")["exams"]
    found = [e for e in exams if e["title"] == DEMO_EXAM["title"]]
    if found:
        print(json.dumps({"examId": found[0]["exam_id"], "created": False}))
        return
    res = api.call("POST", "/exams", DEMO_EXAM)
    print(json.dumps({"examId": res["examId"], "created": True}))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--api", required=True)
    p.add_argument("--user")
    p.add_argument("--password")
    p.add_argument("command", choices=["ensure-demo-exam", "health"])
    a = p.parse_args()
    t0 = time.time()
    api = Api(a.api, a.user, a.password)
    if a.command == "ensure-demo-exam":
        ensure_demo_exam(api)
    else:
        print(json.dumps(api.call("GET", "/health")))
    print(f"({time.time() - t0:.2f}s)", file=sys.stderr)


if __name__ == "__main__":
    main()
