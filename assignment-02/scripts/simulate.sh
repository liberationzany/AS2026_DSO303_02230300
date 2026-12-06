#!/usr/bin/env bash
# Run a simulation and keep its transcript as evidence.
#   ./scripts/simulate.sh walkthrough1 | walkthrough2 | az-failure
set -Eeuo pipefail
A2="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && { pwd -W 2>/dev/null || pwd; })"  # pwd -W: Windows form for native tools
source "$A2/scripts/lib.sh"
export TARGET ENV_NAME
mkdir -p "$A2/evidence/aws-deployment"
out="$A2/evidence/aws-deployment/$1.txt"
{ echo "# $1 - $(date -u +%Y-%m-%dT%H:%M:%SZ) - target=$TARGET region=$REGION"; python -u "$A2/scripts/simulate.py" "$@"; } 2>&1 | tee "$out"
