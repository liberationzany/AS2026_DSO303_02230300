"""Revised (Assignment 3) Cloud Architecture Lab design, generated from the Assignment 2 builder so the
two diagrams cannot drift: same nodes and connections, then the Assignment 3 changes and SPOF markings.

    python assignment-03/architecture/cloud-lab/build_revised_lab_json.py   -> exam-platform-revised.lab.json
"""
import io
import json
import os
import runpy
import sys
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
A2_BUILDER = os.path.join(HERE, "..", "..", "..", "assignment-02", "architecture", "cloud-lab", "build_lab_json.py")

argv, sys.argv = sys.argv, [A2_BUILDER, "autosave"]
with redirect_stdout(io.StringIO()):          # the A2 builder also rewrites its own (unchanged) JSON
    g = runpy.run_path(A2_BUILDER)
sys.argv = argv
doc = g["doc"]
nodes = {n["id"]: n for n in doc["state"]["nodes"]}


def relabel(node_id, label=None, notes=None):
    d = nodes[node_id]["data"]
    if label:
        d["label"] = label
    if notes:
        d["notes"] = notes


# ---- Assignment 3 changes (change log #1-#7)
relabel("aurora-w", "Aurora Serverless v2 writer (0.5-16 ACU) - SPOF removed: failover 6.3 s (F1)",
        "CHANGED A3: was db.r6g.large on-demand ($500/month for two). Serverless v2 bills per ACU-hour: "
        "$168 normal month, $306 exam month. 35-day PITR.")
relabel("aurora-r", "Aurora Serverless v2 reader, tier 0 (failover target, scales with writer)",
        "CHANGED A3: tier 0/1 Serverless v2 readers scale with the writer, so after failover it carries full load.")
for a in ("a", "b"):
    relabel(f"api-{a}", None,
            "Python 3.12 arm64, 512 MB. CHANGED A3: provisioned concurrency 20 only in exam windows (load test: "
            "57 cold starts at the step-up); Lambda concurrency quota >= 1,000 checked before exams (load test "
            "bottleneck 1). Metrics as EMF log lines.")
relabel("ddb", "DynamoDB exam-answers (on-demand, PITR enforced - F2 restore RPO 2 s)")
relabel("cw", "CloudWatch: EMF metrics (no PutMetricData), 8 alarms",
        "CHANGED A3: PutMetricData per request cost $112-$368/month; EMF log lines cost nothing extra. "
        "Per-exam metric dimension removed.")
relabel("xray", "X-Ray: 1% sampling rule (+1/s)", "CHANGED A3: default sampling traced 15-30% of requests.")
relabel("backup", "AWS Backup: daily 35 d + monthly 5 y ($77/month at year 5)")
relabel("dlq", "DLQs (x3, alarmed) - F3: 0 submissions lost, redrive")
relabel("uploads", "S3 exam-uploads (KMS, versioned) - F4: delete undone in 5 s")
# ---- accepted single points of failure
nodes["box-region"]["data"]["label"] = "Region ap-southeast-1 (Singapore) - SPOF-1 ACCEPTED: single Region"
relabel("kms", "KMS CMK alias/exam-data - SPOF-2 ACCEPTED: one key (deletion guard)")
relabel("cognito", "Cognito user pool - SPOF-3 ACCEPTED: one pool (AWS multi-AZ)")
relabel("gh", "GitHub Actions - SPOF-4 ACCEPTED: one pipeline (Floci gate first)")
relabel("cfn", "CloudFormation (one stack; deploy freeze in exam weeks)")

doc["state"]["draftName"] = "Exam platform - Assignment 3 revised (cost-optimised)"
out = os.path.join(HERE, "exam-platform-revised.lab.json")
json.dump(doc, open(out, "w", encoding="utf-8"), indent=2)
print(f"{out}: {sum(n['type'] == 'serviceNode' for n in nodes.values())} services, {len(doc['state']['edges'])} connections")
