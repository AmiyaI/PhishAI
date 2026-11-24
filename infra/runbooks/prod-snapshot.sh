#!/usr/bin/env bash
# Records everything the production site depends on into DIR, so two
# snapshots compare with `diff -r` (infra/runbooks/dev-first-deploy.yml takes
# a baseline before anything changes and compares after every step that could
# change production):
#
#   app.json              the Amplify app's full settings (aws amplify get-app),
#                         without basic auth credentials and without updateTime
#   main.json             branch main's full settings, without credentials
#   domain.json           the <domain> association: status, subdomains, verified
#   main-latest-job.json  main's latest job, whatever its status
#   main-served-job.json  main's latest SUCCEEDED job: the commit phishai.co
#                         serves, which a rollback redeploys
#   <host>.response       for <domain> and www.<domain>: the status line, the
#                         response headers the site's behaviour rests on, and a
#                         SHA-256 of the home page
#
#   prod-snapshot.sh DIR         replaces an earlier snapshot in DIR
#   prod-snapshot.sh --once DIR  the baseline: taken once, then read only;
#                                a re-run keeps it and changes nothing
#
# Never reports a stale or partial snapshot: an earlier snapshot in DIR is
# removed before any call, everything is written to a fresh temporary
# directory, every call and every output is checked, and only a complete
# snapshot is moved to DIR. On any failure it exits non-zero and DIR does not
# exist, so a later `diff -r` cannot compare with old data. A baseline (read
# only) is never removed or replaced.
#
# Needs APP_ID and AWS_REGION; DOMAIN defaults to phishai.co. Never writes a
# secret: credentials are removed before anything reaches the disk.
set -euo pipefail

once=false
if [ "${1:-}" = "--once" ]; then
  once=true
  shift
fi
if [ "$#" -ne 1 ] || [ -z "$1" ]; then
  echo "usage: APP_ID=<app id> AWS_REGION=<region> $0 [--once] <directory>" >&2
  exit 2
fi
: "${APP_ID:?APP_ID must be set (the Amplify app id)}"
: "${AWS_REGION:?AWS_REGION must be set (infra/environments.json, region)}"
domain="${DOMAIN:-phishai.co}"
dir="$1"

fail() {
  echo "prod-snapshot: $*" >&2
  exit 1
}

if [ -e "$dir" ]; then
  if [ "$once" = true ]; then
    [ -f "$dir/app.json" ] && [ ! -w "$dir" ] || fail "$dir exists and is not a baseline; choose another directory"
    echo "baseline kept: $dir (taken once, read only)"
    exit 0
  fi
  [ -w "$dir" ] || fail "$dir is read only: a baseline is never replaced"
  entries="$(ls -A "$dir")"
  if [ -n "$entries" ] && [ ! -f "$dir/app.json" ]; then
    fail "$dir exists and is not a snapshot; choose another directory"
  fi
  # Gone before any call: if this run fails, no old snapshot can stand in.
  rm -rf "$dir"
fi

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
out="$work/out"
mkdir "$out"

amplify() {
  aws amplify "$@" --region "$AWS_REGION" --app-id "$APP_ID" --output json
}

# Every response is filtered as it arrives: no credential reaches a file,
# not even a temporary one.
app="$(amplify get-app | jq -S '.app | del(.basicAuthCredentials, .autoBranchCreationConfig.basicAuthCredentials, .updateTime)')"
printf '%s' "$app" | jq -e '.appId' > /dev/null || fail "get-app returned no app"
printf '%s\n' "$app" > "$out/app.json"

main="$(amplify get-branch --branch-name main | jq -S '.branch | del(.basicAuthCredentials)')"
printf '%s' "$main" | jq -e '.branchName == "main"' > /dev/null || fail "get-branch returned no main branch"
printf '%s\n' "$main" > "$out/main.json"

association="$(amplify get-domain-association --domain-name "$domain" \
  | jq -S '.domainAssociation | {domainStatus, statusReason, updateStatus, certificateType: .certificate.type, subDomains: [.subDomains[] | {subDomainSetting, verified, dnsRecord}]}')"
printf '%s' "$association" | jq -e '.domainStatus' > /dev/null || fail "get-domain-association returned no status"
printf '%s\n' "$association" > "$out/domain.json"

jobs="$(amplify list-jobs --branch-name main --max-items 50 | jq -c '[.jobSummaries[] | {jobId, commitId, status}]')"
printf '%s' "$jobs" | jq -e -S 'first(.[])' > "$out/main-latest-job.json" || fail "main has no job"
printf '%s' "$jobs" | jq -e -S 'first(.[] | select(.status == "SUCCEED"))' > "$out/main-served-job.json" \
  || fail "none of main's last 50 jobs succeeded, so the served commit is unknown"

for host in "$domain" "www.$domain"; do
  curl -sS --max-time 30 -D "$work/headers" -o "$work/body" "https://$host/" || fail "https://$host/ did not answer"
  status="$(head -n 1 "$work/headers" | tr -d '\r' | sed 's/ *$//')"
  case "$status" in
    HTTP/*) ;;
    *) fail "https://$host/ answered without a status line" ;;
  esac
  [ -s "$work/body" ] || fail "https://$host/ answered an empty home page"
  sum="$(shasum -a 256 < "$work/body" | cut -d ' ' -f 1)"
  {
    echo "$status"
    tail -n +2 "$work/headers" | tr -d '\r' \
      | awk '{
            i = index($0, ":"); if (i == 0) next
            name = tolower(substr($0, 1, i - 1)); value = substr($0, i + 1); sub(/^ +/, "", value)
            if (name ~ /^(content-security-policy|x-robots-tag|strict-transport-security|x-frame-options|x-content-type-options|referrer-policy|permissions-policy|cross-origin-opener-policy|content-type|location|www-authenticate)$/) print name ": " value
          }' \
      | sort
    echo "body-sha256: $sum"
  } > "$out/$host.response"
done

for file in app.json main.json domain.json main-latest-job.json main-served-job.json "$domain.response" "www.$domain.response"; do
  [ -s "$out/$file" ] || fail "$file is empty"
done

mkdir -p "$(dirname "$dir")"
mv "$out" "$dir"
if [ "$once" = true ]; then
  chmod -R a-w "$dir"
  echo "baseline in $dir (read only)"
else
  echo "production snapshot in $dir"
fi
