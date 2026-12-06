#!/usr/bin/env bash
# Create demo users (admin, tutor, students) and one demo exam. Idempotent.
# The demo password is generated once and kept in .local/demo-users.env (git-ignored).
set -Eeuo pipefail
A2="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && { pwd -W 2>/dev/null || pwd; })"  # pwd -W: Windows form for native tools
source "$A2/scripts/lib.sh"

mkdir -p "$A2/.local"
CREDS="$A2/.local/demo-users.env"
if [ ! -f "$CREDS" ]; then
  python - "$CREDS" <<'PY'
import secrets, string, sys
pw = "Exam-" + "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(10)) + "9a"
open(sys.argv[1], "w").write(f"DEMO_PASSWORD={pw}\n")
PY
fi
# shellcheck disable=SC1090
source "$CREDS"
POOL="$(stack_output "$STACK" UserPoolId)"

ensure_user() {  # username group
  if ! aws cognito-idp admin-get-user --user-pool-id "$POOL" --username "$1" >/dev/null 2>&1; then
    aws cognito-idp admin-create-user --user-pool-id "$POOL" --username "$1" --message-action SUPPRESS \
      --user-attributes Name=email,Value="$1@exams.example.edu" Name=email_verified,Value=true >/dev/null
  fi
  aws cognito-idp admin-set-user-password --user-pool-id "$POOL" --username "$1" \
    --password "$DEMO_PASSWORD" --permanent >/dev/null
  aws cognito-idp admin-add-user-to-group --user-pool-id "$POOL" --username "$1" --group-name "$2" >/dev/null
}

log "Seeding Cognito users in $POOL"
ensure_user admin1 Admins
ensure_user tutor1 Tutors
for i in $(seq 1 "${SEED_STUDENTS:-30}"); do ensure_user "$(printf "student%02d" "$i")" Students; done

# SES sandbox: recipients must be verified identities (production requests SES production access).
for addr in tutor1@exams.example.edu noreply@exams.example.edu; do
  aws ses verify-email-identity --email-address "$addr" >/dev/null 2>&1 || true
done

log "Ensuring a demo exam exists"
python "$A2/scripts/examcli.py" --api "$(api_base)" --user tutor1 --password "$DEMO_PASSWORD" ensure-demo-exam
