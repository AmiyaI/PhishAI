#!/usr/bin/env bash
# Restores production to the baseline the first deploy recorded
# (infra/runbooks/prod-snapshot.sh --once), when a production check of
# infra/runbooks/dev-first-deploy.yml printed PRODUCTION CHANGED:
#
#   1. deletes the Amplify branch dev, so no dev build can reach anything
#      (its AWS resources stay; nothing recreates the branch until the owner
#      applies dev again);
#   2. restores the app's custom headers and rewrite rules from the baseline
#      when they differ, and stops if any other app setting differs (restore
#      those by hand; this script changes only what it can prove);
#   3. redeploys the commit production served at the baseline (main's last
#      SUCCEEDED job, not its latest job, which may have failed), while
#      main's head is still that commit: a RELEASE job builds main's head;
#   4. waits for that build, then snapshots production into AFTER and checks
#      the app, the domain and both hosts' responses equal the baseline.
#
#   APP_ID=... AWS_REGION=... REPO=owner/name prod-rollback.sh BASELINE AFTER
#
# No command prints a response that holds credentials: Amplify returns a
# branch's or an app's basic auth credentials in full, so each call selects
# one non-secret field (--query) or discards the response.
set -euo pipefail

if [ "$#" -ne 2 ]; then
  echo "usage: APP_ID=<app id> AWS_REGION=<region> REPO=<owner/name> $0 <baseline> <after>" >&2
  exit 2
fi
: "${APP_ID:?APP_ID must be set}"
: "${AWS_REGION:?AWS_REGION must be set}"
: "${REPO:?REPO must be set}"
baseline="$1"
after="$2"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
poll="${ROLLBACK_POLL_SECONDS:-15}"
deadline_polls="${ROLLBACK_MAX_POLLS:-120}"

fail() {
  echo "prod-rollback: $*" >&2
  exit 1
}

for file in app.json main-served-job.json domain.json; do
  [ -s "$baseline/$file" ] || fail "$baseline/$file is missing: not a baseline"
done

# 1. The dev branch.
branches="$(aws amplify list-branches --region "$AWS_REGION" --app-id "$APP_ID" --query 'branches[].branchName' --output json)"
has_dev="$(printf '%s' "$branches" | jq -r 'index("dev") != null')"
if [ "$has_dev" = true ]; then
  deleted="$(aws amplify delete-branch --region "$AWS_REGION" --app-id "$APP_ID" --branch-name dev --query branch.branchName --output text)"
  echo "deleted branch $deleted"
else
  echo "branch dev does not exist"
fi

# 2. App level settings.
current="$(aws amplify get-app --region "$AWS_REGION" --app-id "$APP_ID" --output json \
  | jq -S '.app | del(.basicAuthCredentials, .autoBranchCreationConfig.basicAuthCredentials, .updateTime)')"
want_headers="$(jq -r '.customHeaders // ""' "$baseline/app.json")"
have_headers="$(printf '%s' "$current" | jq -r '.customHeaders // ""')"
if [ "$have_headers" != "$want_headers" ]; then
  restored="$(aws amplify update-app --region "$AWS_REGION" --app-id "$APP_ID" --custom-headers "$want_headers" --query app.appId --output text)"
  echo "restored the custom headers of $restored"
fi
want_rules="$(jq -c '.customRules' "$baseline/app.json")"
have_rules="$(printf '%s' "$current" | jq -c '.customRules')"
if [ "$have_rules" != "$want_rules" ]; then
  restored="$(aws amplify update-app --region "$AWS_REGION" --app-id "$APP_ID" --custom-rules "$want_rules" --query app.appId --output text)"
  echo "restored the rewrite rules of $restored"
fi
others="$(printf '%s' "$current" | jq -r --slurpfile base "$baseline/app.json" '
  . as $now | $base[0] as $was
  | [($now + $was | keys[]) | select(. != "customHeaders" and . != "customRules" and . != "productionBranch") | select($now[.] != $was[.])]
  | join(", ")')"
[ -z "$others" ] || fail "other app settings differ from the baseline ($others); restore them by hand from $baseline/app.json, then run this again"

# 3. The commit production served.
served_commit="$(jq -r .commitId "$baseline/main-served-job.json")"
served_job="$(jq -r .jobId "$baseline/main-served-job.json")"
head="$(gh api "repos/$REPO/commits/main" --jq .sha)"
if [ "$head" != "$served_commit" ]; then
  fail "main has moved on from the served commit $served_commit to $head, and a RELEASE job builds main's head: redeploy job $served_job from the Amplify console (branch main, the job, Redeploy this version), then run this again"
fi
job="$(aws amplify start-job --region "$AWS_REGION" --app-id "$APP_ID" --branch-name main --job-type RELEASE --job-reason "rollback to the baseline, commit $served_commit" --query jobSummary.jobId --output text)"
echo "Amplify job $job redeploys $served_commit"
i=0
while :; do
  status="$(aws amplify get-job --region "$AWS_REGION" --app-id "$APP_ID" --branch-name main --job-id "$job" --query job.summary.status --output text)"
  case "$status" in
    SUCCEED) break ;;
    FAILED | CANCELLED) fail "job $job ended $status; see the Amplify console" ;;
  esac
  i=$((i + 1))
  [ "$i" -lt "$deadline_polls" ] || fail "job $job did not finish (status $status)"
  sleep "$poll"
done

# 4. Proof. main's job files and counters change with the new job; what the
# site serves, the app's settings and the domain must equal the baseline.
"$here/prod-snapshot.sh" "$after"
# productionBranch carries main's last deploy time, which the redeploy moves.
was="$(jq -S 'del(.productionBranch)' "$baseline/app.json")"
now="$(jq -S 'del(.productionBranch)' "$after/app.json")"
[ "$was" = "$now" ] || fail "app.json still differs from the baseline"
diff "$baseline/domain.json" "$after/domain.json" || fail "domain.json still differs from the baseline"
for response in "$baseline"/*.response; do
  diff "$response" "$after/$(basename "$response")" || fail "$(basename "$response") still differs from the baseline"
done
echo "production restored to the baseline"
