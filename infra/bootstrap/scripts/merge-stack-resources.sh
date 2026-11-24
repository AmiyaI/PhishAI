#!/usr/bin/env bash
# Pins one environment's apply role to what that environment's first apply
# created: reads the environment's apply_role_scope output (JSON, on stdin)
# and merges it into bootstrap's stack_resources, kept in the git-ignored
# infra/bootstrap/stack-resources.auto.tfvars.json, then the owner re-applies
# bootstrap.
#
# Merges, never overwrites: every other environment's entry is kept as it
# is, so pinning dev after prod is live cannot drop prod's pinned
# permissions. Running it again with the same scope changes nothing.
#
#   terraform -chdir=infra output -json apply_role_scope | infra/bootstrap/scripts/merge-stack-resources.sh dev
#
# STACK_RESOURCES_FILE overrides the file (tests).
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
environments_file="$here/../../environments.json"
file="${STACK_RESOURCES_FILE:-$here/../stack-resources.auto.tfvars.json}"

if [ "$#" -ne 1 ]; then
  echo "usage: $0 <environment> < apply_role_scope.json" >&2
  exit 2
fi
environment="$1"

if ! jq -e --arg e "$environment" '.environments | has($e)' "$environments_file" >/dev/null; then
  echo "error: $environment is not an environment of infra/environments.json" >&2
  exit 1
fi

scope="$(cat)"
# Exactly the stack's apply_role_scope output: five strings, nothing else.
if ! printf '%s' "$scope" | jq -e '
    type == "object"
    and (keys == ["api_certificate_arn", "guardrail_id", "guardrail_profile_arn", "http_api_id", "user_pool_id"])
    and all(.[]; type == "string" and length > 0)' >/dev/null 2>&1; then
  echo "error: stdin is not an apply_role_scope output (an object of user_pool_id, guardrail_id, http_api_id, api_certificate_arn, guardrail_profile_arn)" >&2
  exit 1
fi

existing='{}'
if [ -e "$file" ]; then
  existing="$(cat "$file")"
  if ! printf '%s' "$existing" | jq -e 'type == "object" and ((.stack_resources // {}) | type == "object")' >/dev/null 2>&1; then
    echo "error: $file is not a stack_resources variables file; fix it by hand, nothing was changed" >&2
    exit 1
  fi
fi

# Written next to the file and moved into place, so an interrupted run never
# leaves a half written file.
tmp="$(mktemp "$file.XXXXXX")"
trap 'rm -f "$tmp"' EXIT
printf '%s' "$existing" | jq -S --arg e "$environment" --argjson scope "$scope" '.stack_resources = ((.stack_resources // {}) + {($e): $scope})' > "$tmp"
mv "$tmp" "$file"
trap - EXIT

echo "stack_resources now pins: $(jq -r '.stack_resources | keys | join(", ")' "$file")"
