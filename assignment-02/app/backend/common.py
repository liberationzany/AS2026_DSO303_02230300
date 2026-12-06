"""Shared helpers for every exam-platform Lambda: DB connection, auth, responses, metrics.

The same module runs unchanged on real AWS and on Floci: boto3 picks up AWS_ENDPOINT_URL
when Floci injects it, and nothing here hard-codes an endpoint.
"""
import base64
import json
import os
import time
import uuid

import boto3

_db = None          # one connection per warm container (re-used across invocations)
_secret = None
REGION = os.environ.get("AWS_REGION", "ap-southeast-1")


def client(name):
    return boto3.client(name, region_name=REGION)


# --------------------------------------------------------------------------- database
def _db_secret(refresh=False):
    """Aurora's master password is RDS-managed (ManageMasterUserPassword): RDS creates it in
    Secrets Manager and rotates it. Its ARN is looked up from the cluster, so a rotation that
    replaces the secret needs no redeploy; refresh=True re-reads it after an auth failure."""
    global _secret
    if _secret is None or refresh:
        if os.environ.get("DB_SECRET_ARN"):      # Floci path: template-managed secret
            raw = client("secretsmanager").get_secret_value(SecretId=os.environ["DB_SECRET_ARN"])
            _secret = json.loads(raw["SecretString"])
            return _secret
        cluster = client("rds").describe_db_clusters(
            DBClusterIdentifier=os.environ["DB_CLUSTER_ID"])["DBClusters"][0]
        arn = cluster["MasterUserSecret"]["SecretArn"]
        _secret = json.loads(client("secretsmanager").get_secret_value(SecretId=arn)["SecretString"])
    return _secret


def db():
    """Return a live pg8000 connection, re-using the warm one when it is still healthy."""
    global _db
    import pg8000.native as pg

    if _db is not None:
        try:
            _db.run("SELECT 1")
            return _db
        except Exception:
            _db = None
    host = os.environ.get("DB_HOST_OVERRIDE") or os.environ["DB_HOST"]
    for attempt in (0, 1):
        s = _db_secret(refresh=attempt == 1)
        try:
            _db = pg.Connection(
                user=s["username"], password=s["password"], host=host,
                port=int(os.environ.get("DB_PORT", "5432")), database=os.environ.get("DB_NAME", "exams"),
                timeout=10,
            )
            return _db
        except pg.DatabaseError:
            if attempt == 1:       # still failing with a freshly read secret: a real error
                raise
    return _db


def rows(sql, **params):
    con = db()
    res = con.run(sql, **params)
    cols = [c["name"] for c in (con.columns or [])]
    return [dict(zip(cols, r)) for r in (res or [])]


# --------------------------------------------------------------------------- auth
def _decode_jwt_claims(token):
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return json.loads(base64.urlsafe_b64decode(payload))
    except Exception:
        return {}


def caller(event):
    """Identify the caller and their role.

    On AWS the HTTP API's Cognito JWT authorizer has already verified the token and put its
    claims in requestContext. If those claims are absent (the authorizer did not populate
    them), the token is verified server-side with Cognito GetUser, which fails for any token
    Cognito did not issue or that has been revoked, so an unsigned or forged token cannot
    pass either path.
    """
    claims = (((event.get("requestContext") or {}).get("authorizer") or {}).get("jwt") or {}).get("claims")
    if not claims:
        hdrs = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
        auth = hdrs.get("authorization", "")
        token = auth.split(" ", 1)[1] if auth.lower().startswith("bearer ") else auth
        if not token:
            return None
        idp = client("cognito-idp")
        try:
            user = idp.get_user(AccessToken=token)
        except Exception:
            return None
        username = user["Username"]
        groups = [g["GroupName"] for g in idp.admin_list_groups_for_user(
            UserPoolId=os.environ["USER_POOL_ID"], Username=username)["Groups"]]
        attrs = {a["Name"]: a["Value"] for a in user["UserAttributes"]}
        claims = {"username": username, "email": attrs.get("email", ""), "cognito:groups": groups}
    groups = claims.get("cognito:groups") or []
    if isinstance(groups, str):
        groups = [g.strip() for g in groups.strip("[]").replace(",", " ").split() if g.strip()]
    role = "admin" if "Admins" in groups else "tutor" if "Tutors" in groups else "student"
    return {
        "username": claims.get("username") or claims.get("cognito:username") or claims.get("sub"),
        "email": claims.get("email", ""),
        "role": role,
    }


# --------------------------------------------------------------------------- http
CORS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "authorization,content-type",
    "Access-Control-Allow-Methods": "GET,POST,PUT,OPTIONS",
}


def respond(status, body):
    return {"statusCode": status, "headers": {"Content-Type": "application/json", **CORS},
            "body": json.dumps(body, default=str)}


def new_id(prefix):
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


# --------------------------------------------------------------------------- telemetry
METRICS_MODE = os.environ.get("METRICS_MODE", "emf")


def metric(name, value=1, unit="Count", **dims):
    """Emit one custom metric. Best-effort: telemetry must never break a request.

    emf (default, AWS): one Embedded Metric Format log line. CloudWatch Logs turns it into the same
    metric with no API call, so there is no PutMetricData charge ($0.01 per 1,000) and no NAT hop.
    api (Floci): PutMetricData, because the emulator does not build metrics from log lines.
    """
    if METRICS_MODE == "emf":
        print(json.dumps({
            "_aws": {"Timestamp": int(time.time() * 1000), "CloudWatchMetrics": [{
                "Namespace": "ExamPlatform", "Dimensions": [sorted(dims)],
                "Metrics": [{"Name": name, "Unit": unit}]}]},
            name: value, **{k: str(v) for k, v in dims.items()}}))
        return
    try:
        client("cloudwatch").put_metric_data(
            Namespace="ExamPlatform",
            MetricData=[{
                "MetricName": name, "Value": value, "Unit": unit,
                "Dimensions": [{"Name": k, "Value": str(v)} for k, v in dims.items()],
            }],
        )
    except Exception as exc:  # pragma: no cover - telemetry is best effort
        print(json.dumps({"level": "WARN", "msg": "metric emit failed", "error": str(exc)}))


def log(**fields):
    print(json.dumps({"ts": time.time(), **fields}, default=str))
