#!/usr/bin/env bash
# Deploy the whole exam platform from code. Idempotent: re-running updates in place.
#
#   TARGET=floci ./scripts/deploy.sh      # local Floci emulator (default)
#   TARGET=aws   ./scripts/deploy.sh      # a real AWS account (credentials from the environment)
#
# Steps: build the Lambda package -> upload it -> deploy the regional stack -> deploy the edge
# stack (us-east-1) -> grant CloudFront read on the frontend bucket -> run DB migrations ->
# seed demo users -> publish the frontend with a generated config.js.
set -Eeuo pipefail

A2="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && { pwd -W 2>/dev/null || pwd; })"  # pwd -W: Windows form for native tools
# shellcheck source=lib.sh
source "$A2/scripts/lib.sh"

log "Target: $TARGET  Region: $REGION  Env: $ENV_NAME"

# ---------------------------------------------------------------- 1. build
BUILD="$A2/.build"
rm -rf "$BUILD" && mkdir -p "$BUILD/pkg"
log "Building Lambda package (pg8000 vendored, pure Python)"
python -m pip install --quiet --disable-pip-version-check --no-compile \
  --target "$BUILD/pkg" -r "$A2/app/backend/requirements.txt"
cp "$A2"/app/backend/*.py "$BUILD/pkg/"
python "$A2/scripts/zipdir.py" "$BUILD/pkg" "$BUILD/lambda.zip"
HASH="$(python -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest()[:12])" "$BUILD/lambda.zip")"
CODE_KEY="lambda/${ENV_NAME}-${HASH}.zip"

# ---------------------------------------------------------------- 2. artifacts
ART="${ENV_NAME}-artifacts-${ACCOUNT_ID}-${REGION}"
if ! aws s3api head-bucket --bucket "$ART" >/dev/null 2>&1; then
  log "Creating artifact bucket $ART"
  aws s3api create-bucket --bucket "$ART" --create-bucket-configuration "LocationConstraint=$REGION" >/dev/null
  aws s3api put-public-access-block --bucket "$ART" --public-access-block-configuration \
    BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
fi
aws s3 cp "$BUILD/lambda.zip" "s3://$ART/$CODE_KEY" --only-show-errors
log "Uploaded s3://$ART/$CODE_KEY"

# ---------------------------------------------------------------- 3. regional stack
PARAMS=(Env="$ENV_NAME" ArtifactBucket="$ART" CodeKey="$CODE_KEY")
if [ "$TARGET" = floci ]; then
  # Floci differences, each documented in README "Floci vs AWS": the browser reaches S3 at
  # localhost, Lambdas reach the DB through the floci host, Floci's Cognito tokens are not
  # verifiable by an API Gateway JWT authorizer (the Lambda verifies them with GetUser instead), and
  # Floci does not build metrics from EMF log lines, so the Lambdas call PutMetricData there.
  mkdir -p "$A2/.local"
  [ -f "$A2/.local/db.env" ] || python -c "import secrets;print('DB_MASTER_PASSWORD='+secrets.token_urlsafe(24).replace('-','x').replace('_','y'))" > "$A2/.local/db.env"
  # shellcheck disable=SC1091
  source "$A2/.local/db.env"
  PARAMS+=(PublicS3Endpoint="http://localhost:4566" DbHostOverride="floci" UseJwtAuthorizer=false MetricsMode=api
           AuroraInstanceClass=db.t4g.medium DbMasterPassword="$DB_MASTER_PASSWORD")
fi
log "Deploying regional stack $STACK"
aws cloudformation deploy --stack-name "$STACK" --template-file "$A2/infra/exam-platform.yaml" \
  --capabilities CAPABILITY_NAMED_IAM --no-fail-on-empty-changeset \
  --parameter-overrides "${PARAMS[@]}" --tags project=exam-platform env="$ENV_NAME"
out() { stack_output "$STACK" "$1"; }

if [ "$TARGET" = floci ]; then
  # Floci's CloudFormation drops BackupRetentionPeriod on create (its RDS API honours it),
  # so re-apply it through the API. A no-op on later deploys.
  CLUSTER="$(out AuroraCluster)"
  if [ "$(aws rds describe-db-clusters --db-cluster-identifier "$CLUSTER" \
          --query 'DBClusters[0].BackupRetentionPeriod' --output text)" != 35 ]; then
    log "Floci: setting 35-day backup retention on $CLUSTER"
    aws rds modify-db-cluster --db-cluster-identifier "$CLUSTER" --backup-retention-period 35 \
      --apply-immediately >/dev/null
  fi
  # Same for DynamoDB point-in-time recovery (found by the Assignment 3 restore test): the template
  # asks for it, Floci's CloudFormation does not apply it, its DynamoDB API does.
  TABLE="$(out AnswersTable)"
  if [ "$(aws dynamodb describe-continuous-backups --table-name "$TABLE" \
          --query 'ContinuousBackupsDescription.PointInTimeRecoveryDescription.PointInTimeRecoveryStatus' --output text)" != ENABLED ]; then
    log "Floci: enabling point-in-time recovery on $TABLE"
    aws dynamodb update-continuous-backups --table-name "$TABLE" \
      --point-in-time-recovery-specification PointInTimeRecoveryEnabled=true >/dev/null
  fi
  # Floci's CloudFormation skips AWS::XRay::SamplingRule (Assignment 3: 1 % API trace sampling);
  # its X-Ray API accepts the same rule.
  if ! aws xray get-sampling-rules --query 'SamplingRuleRecords[].SamplingRule.RuleName' --output text | grep -qw "${ENV_NAME}-api-1pct"; then
    log "Floci: creating X-Ray sampling rule ${ENV_NAME}-api-1pct"
    aws xray create-sampling-rule --sampling-rule "{\"RuleName\":\"${ENV_NAME}-api-1pct\",\"Priority\":100,\"FixedRate\":0.01,\"ReservoirSize\":1,\"ServiceName\":\"*\",\"ServiceType\":\"*\",\"Host\":\"*\",\"HTTPMethod\":\"*\",\"URLPath\":\"*\",\"ResourceARN\":\"*\",\"Version\":1}" >/dev/null
  fi
  # Floci's CloudFormation also ignores AvailabilityZone on AWS::RDS::DBInstance, placing both
  # instances in AZ-a; the RDS API honours it, so the reader is re-created in AZ-b (same id, so
  # the stack's reference to it stays valid). A no-op once the reader is in AZ-b.
  READER="${ENV_NAME}-aurora-b"; AZ_B="${REGION}b"
  if [ "$(aws rds describe-db-instances --db-instance-identifier "$READER" \
          --query 'DBInstances[0].AvailabilityZone' --output text)" != "$AZ_B" ]; then
    log "Floci: re-placing $READER in $AZ_B"
    aws rds delete-db-instance --db-instance-identifier "$READER" --skip-final-snapshot >/dev/null
    aws rds wait db-instance-deleted --db-instance-identifier "$READER" 2>/dev/null || true
    aws rds create-db-instance --db-instance-identifier "$READER" --db-cluster-identifier "$CLUSTER" \
      --engine aurora-postgresql --db-instance-class db.t4g.medium --availability-zone "$AZ_B" \
      --no-publicly-accessible --promotion-tier 0 >/dev/null
    aws rds wait db-instance-available --db-instance-identifier "$READER"
  fi
fi

# ---------------------------------------------------------------- 4. edge stack
API_ID="$(out ApiId)"
API_DOMAIN="${API_ID}.execute-api.${REGION}.amazonaws.com"
log "Deploying edge stack $EDGE_STACK (us-east-1)"
aws cloudformation deploy --region us-east-1 --stack-name "$EDGE_STACK" --template-file "$A2/infra/edge.yaml" \
  --no-fail-on-empty-changeset \
  --parameter-overrides Env="$ENV_NAME" FrontendBucketDomain="$(out FrontendBucketDomain)" ApiDomain="$API_DOMAIN" \
  --tags project=exam-platform env="$ENV_NAME"
DIST_ARN="$(stack_output "$EDGE_STACK" DistributionArn us-east-1)"
FRONT="$(out FrontendBucket)"
aws s3api put-bucket-policy --bucket "$FRONT" --policy "$(cat <<JSON
{"Version":"2012-10-17","Statement":[{"Sid":"CloudFrontOacRead","Effect":"Allow",
 "Principal":{"Service":"cloudfront.amazonaws.com"},"Action":"s3:GetObject",
 "Resource":"arn:aws:s3:::$FRONT/*","Condition":{"StringEquals":{"AWS:SourceArn":"$DIST_ARN"}}}]}
JSON
)"

# ---------------------------------------------------------------- 5. database migration
log "Running DB migration"
invoke "${ENV_NAME}-db-migrate" \
  '{"courses":[{"code":"DSO303","title":"Cloud Architecture","tutorEmail":"tutor1@exams.example.edu"},{"code":"CSC201","title":"Data Structures","tutorEmail":"tutor1@exams.example.edu"}]}'

# ---------------------------------------------------------------- 6. demo users + exam
"$A2/scripts/seed.sh"

# ---------------------------------------------------------------- 7. frontend
if [ "$TARGET" = floci ]; then API_BASE="$(api_base)"; else API_BASE="/api"; fi
cat > "$BUILD/config.js" <<JS
window.EXAM_CONFIG = { apiBase: "$API_BASE", region: "$REGION", env: "$ENV_NAME" };
JS
aws s3 sync "$A2/app/frontend" "s3://$FRONT" --only-show-errors --delete --exclude config.js
aws s3 cp "$BUILD/config.js" "s3://$FRONT/config.js" --only-show-errors
log "Frontend published to s3://$FRONT"

cat <<EOF

Deployed.
  API          : $API_BASE
  CloudFront   : https://$(stack_output "$EDGE_STACK" DistributionDomain us-east-1)
  Frontend     : $(frontend_url)
  Aurora       : $(out AuroraCluster)
EOF
