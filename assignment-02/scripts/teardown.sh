#!/usr/bin/env bash
# Tear the platform down. The uploads bucket is DeletionPolicy: Retain (five-year records), and
# Aurora takes a final snapshot (DeletionPolicy: Snapshot), so student data survives a teardown
# unless PURGE_DATA=yes is given explicitly.
#
#   TARGET=floci ./scripts/teardown.sh
#   TARGET=floci PURGE_DATA=yes ./scripts/teardown.sh   # also empties + deletes the retained bucket
set -Eeuo pipefail
A2="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && { pwd -W 2>/dev/null || pwd; })"  # pwd -W: Windows form for native tools
source "$A2/scripts/lib.sh"

empty_bucket() {  # delete every version and delete marker, then the bucket
  local b="$1"
  aws s3api head-bucket --bucket "$b" >/dev/null 2>&1 || return 0
  log "Emptying $b"
  while :; do
    local batch
    batch="$(aws s3api list-object-versions --bucket "$b" --max-items 500 --output json \
      --query '{Objects: [Versions[].{Key:Key,VersionId:VersionId}, DeleteMarkers[].{Key:Key,VersionId:VersionId}][] }')"
    [ "$(echo "$batch" | python -c 'import json,sys;print(len(json.load(sys.stdin).get("Objects") or []))')" = 0 ] && break
    aws s3api delete-objects --bucket "$b" --delete "$batch" >/dev/null
  done
  aws s3 rm "s3://$b" --recursive --only-show-errors || true
}

UPLOADS="$(stack_output "$STACK" UploadsBucket 2>/dev/null || true)"
FRONT="$(stack_output "$STACK" FrontendBucket 2>/dev/null || true)"
LOGS="${ENV_NAME}-logs-${ACCOUNT_ID}-${REGION}"

log "Deleting edge stack $EDGE_STACK"
aws cloudformation delete-stack --region us-east-1 --stack-name "$EDGE_STACK"
aws cloudformation wait stack-delete-complete --region us-east-1 --stack-name "$EDGE_STACK" || warn "edge stack wait failed"

# Buckets CloudFormation manages must be empty before the stack can delete them.
[ -n "$FRONT" ] && [ "$FRONT" != None ] && empty_bucket "$FRONT"
empty_bucket "$LOGS"

log "Deleting regional stack $STACK"
aws cloudformation delete-stack --stack-name "$STACK"
aws cloudformation wait stack-delete-complete --stack-name "$STACK" || warn "regional stack wait failed"

if [ "${PURGE_DATA:-no}" = yes ]; then
  [ -n "$UPLOADS" ] && [ "$UPLOADS" != None ] && { empty_bucket "$UPLOADS"; aws s3api delete-bucket --bucket "$UPLOADS" || true; }
  empty_bucket "${ENV_NAME}-artifacts-${ACCOUNT_ID}-${REGION}"
  aws s3api delete-bucket --bucket "${ENV_NAME}-artifacts-${ACCOUNT_ID}-${REGION}" || true
  for s in $(aws rds describe-db-cluster-snapshots --query "DBClusterSnapshots[?DBClusterIdentifier=='${ENV_NAME}-aurora'].DBClusterSnapshotIdentifier" --output text); do
    aws rds delete-db-cluster-snapshot --db-cluster-snapshot-identifier "$s" >/dev/null || true
  done
  log "Data purged."
else
  log "Kept: s3://$UPLOADS (retained) and Aurora's final snapshot. PURGE_DATA=yes removes them."
fi
