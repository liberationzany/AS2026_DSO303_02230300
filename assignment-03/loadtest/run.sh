#!/usr/bin/env bash
# Run one load-test pass against the deployed Assignment 2 stack and keep the transcript as evidence.
#   ./assignment-03/loadtest/run.sh before            # Floci started with FLOCI_LAMBDA_MAX_PORT=9209
#   ./assignment-03/loadtest/run.sh after             # Floci started with the fix (default 9249)
# Extra arguments go to loadtest.py, e.g. --stages 5,15,30 --seconds 30
set -Eeuo pipefail
A3="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && { pwd -W 2>/dev/null || pwd; })"
source "$A3/../assignment-02/scripts/lib.sh"
export TARGET ENV_NAME
label="$1"; shift
mkdir -p "$A3/evidence/load-test"
{ echo "# load test '$label' - $(date -u +%Y-%m-%dT%H:%M:%SZ) - target=$TARGET region=$REGION"
  [ "$TARGET" = floci ] && echo "# Floci Lambda runtime port range: $(docker inspect floci --format '{{range .Config.Env}}{{println .}}{{end}}' | grep -E 'LAMBDA_RUNTIME_API_(BASE|MAX)_PORT' | tr '\n' ' ')"
  python -u "$A3/loadtest/loadtest.py" --label "$label" --out "$A3/evidence/load-test/$label.json" "$@"
} 2>&1 | tee "$A3/evidence/load-test/$label.txt"
