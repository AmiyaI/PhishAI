#!/usr/bin/env bash
# Every runbook step runs this first: stops unless the AWS credentials in use
# belong to the account the operator named in step prerequisites
# (EXPECTED_ACCOUNT_ID) and the Region is the stack's (AWS_REGION, from
# infra/environments.json). An expired session or another profile fails here,
# before any command acts on the wrong account.
set -euo pipefail

: "${EXPECTED_ACCOUNT_ID:?EXPECTED_ACCOUNT_ID is not set: run step prerequisites}"
: "${AWS_REGION:?AWS_REGION is not set: run step prerequisites}"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
region="$(jq -r .region "$here/../environments.json")"
if [ "$AWS_REGION" != "$region" ] || [ "${AWS_DEFAULT_REGION:-}" != "$region" ]; then
  echo "require-account: AWS_REGION and AWS_DEFAULT_REGION must be $region (infra/environments.json)" >&2
  exit 1
fi
account="$(aws sts get-caller-identity --region "$AWS_REGION" --query Account --output text)"
if [ "$account" != "$EXPECTED_ACCOUNT_ID" ]; then
  echo "require-account: these credentials are for account $account, not $EXPECTED_ACCOUNT_ID; nothing was run" >&2
  exit 1
fi
echo "account $account, region $AWS_REGION"
