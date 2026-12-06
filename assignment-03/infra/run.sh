#!/usr/bin/env bash
# Run one failure test against the deployed Assignment 2 stack; transcript saved as evidence.
#   ./assignment-03/infra/run.sh az-loss | answers-corrupt | marker-down | file-deleted | all
set -Eeuo pipefail
A3="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && { pwd -W 2>/dev/null || pwd; })"
source "$A3/../assignment-02/scripts/lib.sh"
export TARGET ENV_NAME
mkdir -p "$A3/evidence/failure-tests"
tests=("$@"); [ "${1:-}" = all ] && tests=(az-loss answers-corrupt marker-down file-deleted)
for t in "${tests[@]}"; do
  { echo "# failure test $t - $(date -u +%Y-%m-%dT%H:%M:%SZ) - target=$TARGET region=$REGION"
    python -u "$A3/infra/failure_tests.py" "$t"; } 2>&1 | tee "$A3/evidence/failure-tests/$t.txt"
done
