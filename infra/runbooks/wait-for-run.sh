#!/usr/bin/env bash
# Prints the id of the workflow_dispatch run of WORKFLOW on dev created at or
# after SINCE (UTC, as date -u +%Y-%m-%dT%H:%M:%SZ prints it): the run a step
# just dispatched, never an earlier one (such as the failed push run of the
# merge). Fails if none appears within WAIT_TRIES polls of WAIT_SECONDS.
set -euo pipefail

if [ "$#" -ne 2 ]; then
  echo "usage: REPO=<owner/name> $0 <workflow file> <since>" >&2
  exit 2
fi
: "${REPO:?REPO must be set}"
workflow="$1"
since="$2"
tries="${WAIT_TRIES:-24}"
pause="${WAIT_SECONDS:-5}"
i=0
while [ "$i" -lt "$tries" ]; do
  runs="$(gh run list --repo "$REPO" --workflow "$workflow" --branch dev --event workflow_dispatch --limit 10 --json databaseId,createdAt)"
  run="$(printf '%s' "$runs" | jq -r --arg since "$since" '[.[] | select(.createdAt >= $since)] | sort_by(.createdAt) | first | .databaseId // empty')"
  if [ -n "$run" ]; then
    echo "$run"
    exit 0
  fi
  i=$((i + 1))
  sleep "$pause"
done
echo "wait-for-run: no $workflow run dispatched on dev since $since appeared" >&2
exit 1
