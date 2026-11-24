#!/usr/bin/env bash
# Prints yes if s3://BUCKET/KEY exists and no if it (or the bucket) does not.
# Any other answer (expired credentials, no permission, a bucket of that name
# owned by another account) is an error, never a no, so a step cannot take
# the local path because a check failed.
set -euo pipefail

if [ "$#" -ne 2 ]; then
  echo "usage: $0 <bucket> <key>" >&2
  exit 2
fi
: "${AWS_REGION:?AWS_REGION must be set}"
if answer="$(aws s3api head-object --region "$AWS_REGION" --bucket "$1" --key "$2" --query ContentLength --output text 2>&1)"; then
  echo yes
  exit 0
fi
case "$answer" in
  *"(404)"* | *"Not Found"* | *NoSuchKey* | *NoSuchBucket*) echo no ;;
  *)
    echo "s3-object-exists: cannot tell whether s3://$1/$2 exists: $answer" >&2
    exit 1
    ;;
esac
