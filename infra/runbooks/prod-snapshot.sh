#!/usr/bin/env bash
# Records everything the production site depends on into DIR, so two
# snapshots compare with `diff -r` (infra/runbooks/dev-first-deploy.yml takes
# one before anything changes and one after every step that could change
# production):
#
#   app.json          the Amplify app's full settings (aws amplify get-app),
#                     without basic auth credentials and without updateTime
#   main.json         branch main's full settings, without credentials
#   domain.json       the <domain> association: status, subdomains, verified
#   main-last-job.json  main's latest job: id, commit, status
#   <host>.response   for <domain> and www.<domain>: the status line, the
#                     response headers the site's behaviour rests on, and a
#                     SHA-256 of the home page
#
# Needs APP_ID; DOMAIN defaults to phishai.co. Never writes a secret: basic
# auth credentials are removed before anything reaches the disk. Fails on
# any error rather than recording a partial snapshot.
set -euo pipefail

if [ "$#" -ne 1 ]; then
  echo "usage: APP_ID=<app id> $0 <directory>" >&2
  exit 2
fi
: "${APP_ID:?APP_ID must be set (the Amplify app id)}"
domain="${DOMAIN:-phishai.co}"
dir="$1"

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/out"

aws amplify get-app --app-id "$APP_ID" --output json \
  | jq -S '.app | del(.basicAuthCredentials, .autoBranchCreationConfig.basicAuthCredentials, .updateTime)' > "$work/out/app.json"
aws amplify get-branch --app-id "$APP_ID" --branch-name main --output json \
  | jq -S '.branch | del(.basicAuthCredentials)' > "$work/out/main.json"
aws amplify get-domain-association --app-id "$APP_ID" --domain-name "$domain" --output json \
  | jq -S '.domainAssociation | {domainStatus, statusReason, updateStatus, certificateType: .certificate.type, subDomains: [.subDomains[] | {subDomainSetting, verified, dnsRecord}]}' > "$work/out/domain.json"
aws amplify list-jobs --app-id "$APP_ID" --branch-name main --max-items 1 --output json \
  | jq -S '.jobSummaries[0] | {jobId, commitId, status}' > "$work/out/main-last-job.json"

for host in "$domain" "www.$domain"; do
  curl -sS --max-time 30 -D "$work/headers" -o "$work/body" "https://$host/"
  {
    head -n 1 "$work/headers" | tr -d '\r' | sed 's/ *$//'
    tail -n +2 "$work/headers" | tr -d '\r' \
      | awk '{
            i = index($0, ":"); if (i == 0) next
            name = tolower(substr($0, 1, i - 1)); value = substr($0, i + 1); sub(/^ +/, "", value)
            if (name ~ /^(content-security-policy|x-robots-tag|strict-transport-security|x-frame-options|x-content-type-options|referrer-policy|permissions-policy|cross-origin-opener-policy|content-type|location|www-authenticate)$/) print name ": " value
          }' \
      | sort
    echo "body-sha256: $(shasum -a 256 < "$work/body" | cut -d ' ' -f 1)"
  } > "$work/out/$host.response"
done

# Replaces an earlier snapshot in DIR, and nothing else.
if [ -e "$dir" ] && [ ! -f "$dir/app.json" ] && [ -n "$(ls -A "$dir")" ]; then
  echo "error: $dir exists and is not a snapshot; choose another directory" >&2
  exit 1
fi
rm -rf "$dir"
mkdir -p "$(dirname "$dir")"
mv "$work/out" "$dir"
echo "production snapshot in $dir"
