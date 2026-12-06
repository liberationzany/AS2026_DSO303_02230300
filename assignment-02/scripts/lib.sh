# Shared settings for every exam-platform script. Sourced, not executed.
# shellcheck shell=bash
TARGET="${TARGET:-floci}"
REGION="${REGION:-ap-southeast-1}"
ENV_NAME="${ENV_NAME:-exam}"
STACK="${ENV_NAME}-platform"
EDGE_STACK="${ENV_NAME}-edge"
export AWS_REGION="$REGION" AWS_DEFAULT_REGION="$REGION" AWS_PAGER=""
export MSYS_NO_PATHCONV=1   # Git Bash on Windows: stop /aws/lambda/... being rewritten to C:/...

if [ "$TARGET" = floci ]; then
  export AWS_ENDPOINT_URL="${FLOCI_ENDPOINT:-http://localhost:4566}"
  export AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test
  unset AWS_PROFILE AWS_SESSION_TOKEN
fi

log()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[!]\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31m[x]\033[0m %s\n' "$*" >&2; exit 1; }

ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)" || die "no AWS credentials / Floci not running"

stack_output() {  # stack key [region]
  aws cloudformation describe-stacks --region "${3:-$REGION}" --stack-name "$1" \
    --query "Stacks[0].Outputs[?OutputKey=='$2'].OutputValue" --output text
}

api_base() {
  local id; id="$(stack_output "$STACK" ApiId)"
  if [ "$TARGET" = floci ]; then
    echo "${AWS_ENDPOINT_URL}/_aws/execute-api/${id}/\$default"
  else
    stack_output "$STACK" ApiEndpoint
  fi
}

frontend_url() {
  if [ "$TARGET" = floci ]; then
    echo "${AWS_ENDPOINT_URL}/$(stack_output "$STACK" FrontendBucket)/index.html"
  else
    echo "https://$(stack_output "$EDGE_STACK" DistributionDomain us-east-1)"
  fi
}

invoke() {  # function payload -> prints the response, fails on a function error
  # Repo-relative temp file: with MSYS_NO_PATHCONV=1 a /tmp path would not resolve for aws.exe.
  mkdir -p "${A2:-.}/.build"
  local tmp="${A2:-.}/.build/invoke-$$.json"
  local err
  err="$(aws lambda invoke --function-name "$1" --cli-binary-format raw-in-base64-out \
          --payload "$2" "$tmp" --query FunctionError --output text)"
  cat "$tmp"; echo; rm -f "$tmp"
  [ "$err" = "None" ] || die "$1 returned FunctionError=$err"
}
