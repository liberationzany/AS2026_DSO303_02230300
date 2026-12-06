"""Generate the Cloud Architecture Lab design (format "aws-architecture-lab" v2) for the exam
platform, so the diagram is code: re-run after a design change and re-import the JSON.

    python architecture/cloud-lab/build_lab_json.py           -> exam-platform.lab.json (walkthrough 1 scenario)
    python architecture/cloud-lab/build_lab_json.py upload    -> exam-platform-upload.lab.json (walkthrough 2)
"""
import json
import os
import sys

nodes, edges = [], []

CAT = {
    "user": "Client / Ingress", "developer": "Third-Party & External", "github": "Third-Party & External",
    "route53": "Networking & Content Delivery", "cloudfront": "Networking & Content Delivery",
    "api_gateway": "Networking & Content Delivery", "internet_gateway": "Networking & Content Delivery",
    "nat_gateway": "Networking & Content Delivery", "s3_gateway_endpoint": "Networking & Content Delivery",
    "waf": "Security, Identity & Compliance", "shield": "Security, Identity & Compliance",
    "acm": "Security, Identity & Compliance", "cognito": "Security, Identity & Compliance",
    "kms": "Security, Identity & Compliance", "secrets_manager": "Security, Identity & Compliance",
    "iam": "Security, Identity & Compliance", "lambda": "Compute", "s3": "Storage", "s3_glacier": "Storage",
    "backup": "Storage", "aurora": "Databases", "dynamodb": "Databases", "sqs": "Integration & Messaging",
    "sqs_dlq": "Integration & Messaging", "sns": "Integration & Messaging", "ses": "Business Applications",
    "cloudwatch": "Management & Governance", "cloudtrail": "Management & Governance",
    "cloudformation": "Management & Governance", "xray": "Developer Tools",
}


def box(id_, label, kind, x, y, w, h, z, **extra):
    nodes.append({"id": id_, "type": "boundaryNode", "position": {"x": x, "y": y},
                  "data": {"label": label, "boundaryType": kind, "width": w, "height": h, **extra},
                  "style": {"width": w, "height": h}, "draggable": True, "selectable": True, "zIndex": z})


def svc(id_, sid, label, x, y, az="Edge / Global", subnet="global", multi=False, replicas=1, notes="", **extra):
    data = {"serviceId": sid, "label": label, "category": CAT[sid], "health": "healthy", "az": az,
            "subnet": subnet, "replicas": replicas, "multiAz": multi, **extra}
    if notes:
        data["notes"] = notes
    nodes.append({"id": id_, "type": "serviceNode", "position": {"x": x, "y": y}, "data": data})


def link(src, dst, proto, step=None, kind="synchronous", critical=True, timeout=3000, rel="request", **extra):
    """rel: request (simulated request path, lowest stepNumber wins), dependency (side call made by
    compute, e.g. DynamoDB PutItem), manages (configuration/management line, not simulated)."""
    data = {"protocol": proto, "interactionType": kind, "isCriticalDependency": critical,
            "timeoutMs": timeout, "relationship": rel, **extra}
    if step is not None:
        data["stepNumber"] = step
    edges.append({"id": f"e-{src}-{dst}", "source": src, "target": dst, "type": "custom", "data": data})


# ------------------------------------------------------------------ boundaries
box("box-region", "Region ap-southeast-1 (Singapore)", "region", 330, 20, 1900, 1090, -4)
box("box-vpc", "VPC exam-vpc", "vpc", 350, 70, 1180, 1010, -3, cidr="10.20.0.0/16")
box("box-az-a", "Availability Zone ap-southeast-1a (AZ-A)", "az", 370, 110, 560, 830, -2, az="AZ-A")
box("box-az-b", "Availability Zone ap-southeast-1b (AZ-B)", "az", 950, 110, 560, 830, -2, az="AZ-B")
for az, x in (("A", 390), ("B", 970)):
    a = az.lower()
    box(f"box-pub-{a}", f"Public subnet - AZ-{az}", "public_subnet",
        x, 160, 520, 170, -1, cidr=f"10.20.{0 if az == 'A' else 1}.0/24", az=f"AZ-{az}")
    box(f"box-app-{a}", f"Private app subnet - AZ-{az}", "private_subnet",
        x, 360, 520, 290, -1, cidr=f"10.20.{10 if az == 'A' else 11}.0/24", az=f"AZ-{az}")
    box(f"box-data-{a}", f"Private data subnet - AZ-{az} (no internet route)",
        "private_subnet", x, 680, 520, 230, -1, cidr=f"10.20.{20 if az == 'A' else 21}.0/24", az=f"AZ-{az}")
box("box-sg-lambda", "Security group exam-lambda-sg (egress only)", "security_group", 380, 420, 1120, 210, 0)
box("box-sg-db", "Security group exam-db-sg (5432 from exam-lambda-sg only)", "security_group", 380, 730, 1120, 160, 0)
box("box-auth", "Authentication", "auth", 30, 600, 260, 150, -1)

# ------------------------------------------------------------------ users and edge (global)
svc("student", "user", "Students (8,000; 3,000 peak)", 40, 60)
svc("tutor", "user", "Tutors / Admins (400 staff)", 40, 960)
svc("r53", "route53", "Route 53 exams.example.edu (alias A/AAAA)", 40, 170, multi=True,
    notes="Hosted zone; alias to CloudFront. 100% SLA control plane.")
svc("waf", "waf", "AWS WAF (managed rules + login rate limit)", 40, 280, multi=True,
    notes="AWSManagedRulesCommonRuleSet, KnownBadInputs, rate limit 1000/5 min/IP scoped to /api/auth/login only "
          "(campus NAT shares IPs).")
svc("cf", "cloudfront", "CloudFront (HTTPS, HTTP/3, PriceClass_200)", 40, 390, multi=True,
    notes="Default behaviour -> S3 frontend (OAC, CachingOptimized). /api/* -> HTTP API (CachingDisabled).")
svc("acm", "acm", "ACM certificate (us-east-1)", 200, 470, multi=True)
svc("frontend", "s3", "S3 frontend bucket (SPA, OAC only)", 40, 500, multi=True,
    notes="Private bucket; readable only by this CloudFront distribution (OAC). Versioned.")
svc("cognito", "cognito", "Cognito user pool (Students/Tutors/Admins)", 50, 650, multi=True,
    notes="Admin-created users only; groups drive role-based access; 4-hour access tokens; optional TOTP MFA.")
svc("apigw", "api_gateway", "API Gateway HTTP API + Cognito JWT authorizer", 40, 800, multi=True,
    notes="Regional, multi-AZ managed. Throttle 1000 rps / burst 2000. Routes: /health, /auth/login, ANY /{proxy+}.")

def lambda_role():
    """Mirror of exam-lambda-role in infra/exam-platform.yaml (least privilege, per resource)."""
    arn = lambda sid, nid: f"arn:aws:{sid}:::{nid}"
    allow = lambda actions, *res: {"effect": "Allow", "actions": list(actions), "resources": list(res)}
    return {
        "id": "exam-lambda-role",
        "trustPolicy": {"id": "exam-lambda-role-trust", "kind": "trust",
                        "statements": [{"effect": "Allow", "actions": ["sts:AssumeRole"], "resources": [],
                                        "principals": ["lambda.amazonaws.com"]}]},
        "identityPolicies": [{"id": "exam-platform-least-privilege", "kind": "identity", "statements": [
            allow(["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:Query",
                   "dynamodb:BatchWriteItem"], arn("dynamodb", "ddb")),
            allow(["s3:PutObject", "s3:GetObject"], arn("s3", "uploads")),
            allow(["sqs:SendMessage", "sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"],
                  arn("sqs", "q-mark"), arn("sqs", "q-sub"), arn("sqs", "q-notify")),
            allow(["secretsmanager:GetSecretValue"], arn("secrets_manager", "secrets")),
            allow(["kms:Decrypt", "kms:GenerateDataKey"], arn("kms", "kms")),
            allow(["ses:SendEmail"], arn("ses", "ses")),
            allow(["cloudwatch:PutMetricData"], arn("cloudwatch", "cw")),
            allow(["xray:PutTraceSegments"], arn("xray", "xray")),
        ]}],
    }


# ------------------------------------------------------------------ VPC
svc("igw", "internet_gateway", "Internet gateway", 900, 80, az="Multi-AZ", multi=True)
for az, x in (("A", 410), ("B", 990)):
    a = az.lower()
    svc(f"nat-{a}", "nat_gateway", f"NAT gateway AZ-{az}", x + 170, 230, az=f"AZ-{az}", subnet="public")
    svc(f"api-{a}", "lambda", f"API Lambda exam-api (ENIs AZ-{az})", x + 20, 470, az=f"AZ-{az}", subnet="private",
        replicas=2, autoScalingEnabled=True, minReplicas=2, maxReplicas=500,
        notes="Python 3.12 arm64, 512 MB, 15 s. Provisioned concurrency 50 during exam windows.",
        iamRole=lambda_role())
    svc(f"workers-{a}", "lambda", f"Worker Lambdas: marker / submission / notifier (AZ-{az})", x + 280, 470,
        az=f"AZ-{az}", subnet="private", replicas=2, autoScalingEnabled=True, minReplicas=1, maxReplicas=20,
        notes="SQS-triggered, partial-batch failure reporting, DLQ after 5 receives. Marker reserved concurrency 20.",
        iamRole=lambda_role())
svc("aurora-w", "aurora", "Aurora PostgreSQL writer exam-aurora-a", 500, 780, az="AZ-A", subnet="private",
    multi=True, notes="Encrypted (KMS), 35-day continuous backup (PITR, RPO ~5 min), RDS-managed master secret.")
svc("aurora-r", "aurora", "Aurora reader exam-aurora-b (failover target, tier 0)", 1080, 780, az="AZ-B",
    subnet="private", multi=True, notes="Same storage volume replicated 6 ways across 3 AZs; promoted in ~30 s.")
svc("s3gw", "s3_gateway_endpoint", "Gateway endpoints: S3 + DynamoDB (free)", 900, 960, az="Multi-AZ",
    subnet="private", multi=True, notes="Keeps upload/answer traffic off the NAT gateways.")

# ------------------------------------------------------------------ regional services (right)
X1, X2, X3 = 1570, 1790, 2010
svc("ddb", "dynamodb", "DynamoDB exam-answers (on-demand, PITR)", X1, 80, multi=True,
    notes="PK attempt_id, SK item (META | Q#nnn). Autosave hot path. PITR = 35-day restore to any second.")
svc("uploads", "s3", "S3 exam-uploads (KMS, versioned, Retain)", X1, 230, multi=True,
    notes="Lifecycle: Standard -> Standard-IA 30d -> Glacier IR 180d -> Deep Archive 365d -> expire 1830d.")
svc("glacier", "s3_glacier", "Glacier IR / Deep Archive tiers (years 1-5)", X2, 230, multi=True)
svc("q-sub", "sqs", "SQS exam-submission-events", X1, 380, multi=True)
svc("q-mark", "sqs", "SQS exam-marking", X2, 380, multi=True)
svc("q-notify", "sqs", "SQS exam-notify", X3, 380, multi=True)
svc("dlq", "sqs_dlq", "DLQs (x3, 14-day retention, alarmed)", X2, 500, multi=True)
svc("ses", "ses", "SES noreply@exams.example.edu", X3, 520, multi=True)
svc("secrets", "secrets_manager", "Secrets Manager (RDS-managed DB secret)", X1, 640, multi=True)
svc("kms", "kms", "KMS CMK alias/exam-data (rotation on)", X2, 640, multi=True)
svc("cw", "cloudwatch", "CloudWatch logs (30 d), metrics, 8 alarms", X1, 790, multi=True)
svc("sns", "sns", "SNS exam-ops-alarms -> on-call email", X2, 790, multi=True)
svc("xray", "xray", "X-Ray active tracing", X3, 790, multi=True)
svc("backup", "backup", "AWS Backup: daily 35 d + monthly 5 y", X1, 940, multi=True)
svc("trail", "cloudtrail", "CloudTrail (multi-region, log validation)", X2, 940, multi=True)
svc("logs", "s3", "S3 exam-logs (CloudTrail, 400-day expiry)", X3, 940, multi=True)

# ------------------------------------------------------------------ CI/CD (below region)
svc("dev", "developer", "Developer", 400, 1150)
svc("gh", "github", "GitHub repo + Actions (push to main)", 640, 1150)
svc("iam", "iam", "IAM OIDC deploy role (least privilege)", 900, 1150, multi=True)
svc("cfn", "cloudformation", "CloudFormation: exam-platform + exam-edge stacks", 1160, 1150, multi=True)

# ------------------------------------------------------------------ walkthrough 1: open exam + autosave
# Request path the simulator follows (lowest step first):
# student -> Route 53 -> WAF -> CloudFront -> API Gateway -> API Lambda (AZ-A, or AZ-B when AZ-A is down)
#   -> [dependency] DynamoDB PutItem (autosave) -> Aurora (exam + questions) -> async marking queue.
link("student", "r53", "DNS", 1)
link("r53", "waf", "HTTPS", 2)
link("waf", "cf", "HTTPS", 3)
link("cf", "apigw", "HTTPS", 4)                 # /api/* behaviour
link("apigw", "api-a", "HTTPS", 5)
link("apigw", "api-b", "HTTPS", 6)
for a in ("a", "b"):
    link(f"api-{a}", "ddb", "HTTPS", rel="dependency", action="dynamodb:PutItem")   # autosave every 30 s
    link(f"api-{a}", "aurora-w", "SQL", 7, timeout=5000)
    link(f"api-{a}", "aurora-r", "SQL", 8, timeout=5000, critical=False)         # used after failover
    link(f"api-{a}", "q-mark", "Message", 9, kind="asynchronous", critical=False)
    link(f"api-{a}", "secrets", "HTTPS", rel="manages", critical=False)
    link(f"api-{a}", "cw", "HTTPS", rel="manages", critical=False)
    link(f"api-{a}", "xray", "HTTPS", rel="manages", critical=False)
    link(f"api-{a}", "s3gw", "HTTPS", rel="manages", critical=False)
link("cf", "frontend", "HTTPS", 12)             # default behaviour: the SPA itself
link("apigw", "cognito", "HTTPS", rel="manages", critical=False)   # JWT authorizer (JWKS)
link("aurora-w", "aurora-r", "Replication", rel="manages", critical=False)
link("q-mark", "workers-a", "Message", 10, kind="asynchronous", critical=False)
link("q-mark", "workers-b", "Message", 11, kind="asynchronous", critical=False)

# ------------------------------------------------------------------ walkthrough 2: 40 MB upload
# student browser -[presigned PUT]-> S3 uploads -> SQS -> worker Lambda -> NAT -> IGW -> SES -> tutor
svc("student-upload", "user", "Student browser (presigned PUT, 40 MB)", 1600, 1150)
link("student-upload", "uploads", "HTTPS", 20)
link("uploads", "q-sub", "Message", 21, kind="asynchronous", critical=False)
link("q-sub", "workers-a", "Message", 22, kind="asynchronous", critical=False)
link("q-sub", "workers-b", "Message", 23, kind="asynchronous", critical=False)
for a in ("a", "b"):
    link(f"workers-{a}", f"nat-{a}", "HTTPS", 24)
    link(f"nat-{a}", "igw", "HTTPS", 25)
    link(f"workers-{a}", "aurora-w", "SQL", 28, timeout=5000)   # submission row (and marks)
    link(f"workers-{a}", "s3gw", "HTTPS", rel="manages", critical=False)
link("igw", "ses", "HTTPS", 26)
link("ses", "tutor", "HTTPS", 27, kind="asynchronous", critical=False)
link("q-notify", "workers-a", "Message", 29, kind="asynchronous", critical=False)
link("q-notify", "workers-b", "Message", 29, kind="asynchronous", critical=False)  # same ESM, both AZs
link("tutor", "r53", "DNS", 30)

# ------------------------------------------------------------------ management / configuration lines
for q in ("q-mark", "q-sub", "q-notify"):
    link(q, "dlq", "Message", rel="manages", kind="asynchronous", critical=False)
link("uploads", "glacier", "Object access", rel="manages", kind="asynchronous", critical=False)
link("s3gw", "ddb", "HTTPS", rel="manages", critical=False)
link("s3gw", "uploads", "HTTPS", rel="manages", critical=False)
for t in ("uploads", "ddb", "aurora-w", "q-mark", "secrets"):
    link("kms", t, "HTTPS", rel="manages", critical=False)
link("cw", "sns", "Message", rel="manages", kind="asynchronous", critical=False)
link("backup", "aurora-w", "HTTPS", rel="manages", kind="asynchronous", critical=False)
link("backup", "ddb", "HTTPS", rel="manages", kind="asynchronous", critical=False)
link("acm", "cf", "HTTPS", rel="manages", critical=False)
link("trail", "logs", "HTTPS", rel="manages", kind="asynchronous", critical=False)
link("dev", "gh", "HTTPS", 40)
link("gh", "iam", "HTTPS", 41)
link("iam", "cfn", "HTTPS", 42)
link("cfn", "apigw", "HTTPS", rel="manages", critical=False)

SCENARIOS = {
    "autosave": ("exam-platform.lab.json", {
        "id": "autosave", "name": "Walkthrough 1 - open exam and autosave", "method": "PUT",
        "path": "/api/attempts/{attemptId}/answers", "startNodeId": "student", "trafficLevel": "normal"}),
    "upload": ("exam-platform-upload.lab.json", {
        "id": "upload", "name": "Walkthrough 2 - 40 MB assignment upload", "method": "PUT",
        "path": "/submissions/DSO303/student02/sub-1.pdf", "startNodeId": "student-upload",
        "trafficLevel": "normal"}),
}
which = sys.argv[1] if len(sys.argv) > 1 else "autosave"
filename, scenario = SCENARIOS[which]

doc = {
    "format": "aws-architecture-lab",
    "version": 2,
    "savedAt": "2026-12-06T00:00:00.000Z",
    "state": {
        "draftName": f"Exam platform - Assignment 2 ({scenario['name'].split(' - ')[0]})",
        "nodes": nodes, "edges": edges,
        # Workspace fields the importer requires (validated by the lab's draft loader).
        "scenario": scenario,
        "activeFailures": [], "appMode": "design", "selectedNodeId": None, "selectedEdgeId": None,
        "activeChallengeId": None, "challengeResult": None, "playbackSpeed": 1,
        "highlightTaskFlow": True, "showNaclSideColumn": False, "activeStepIndex": None,
        "viewport": {"x": 40, "y": 20, "zoom": 0.55}, "simulationResult": None, "activeLabReference": None,
    },
}
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), filename)
json.dump(doc, open(out, "w", encoding="utf-8"), indent=2)
print(f"{out}: {len([n for n in nodes if n['type'] == 'serviceNode'])} services, "
      f"{len([n for n in nodes if n['type'] == 'boundaryNode'])} boundaries, {len(edges)} connections")
