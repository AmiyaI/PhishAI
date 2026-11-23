# PhishAI infrastructure

Terraform for PhishAI: the HTTP API, its Lambda function and the AWS resources
behind it, plus the build settings of the existing Amplify Hosting app that
serves the site (adopted in place, never recreated; see [Hosting](#hosting)).
Decisions and their reasons are in
[`docs/architecture.md`](../docs/architecture.md); the API routes are generated
from [`api/openapi.yaml`](../api/openapi.yaml).

| Path | What it is |
|---|---|
| `infra/` | The stack: DynamoDB, S3 audio cache, Cognito, Bedrock guardrail, Lambda, HTTP API on `api.<domain>`, budget and alarms, and the Amplify Hosting app's build settings. |
| `infra/bootstrap/` | Run once per account by the owner: the state bucket, the GitHub OIDC provider, the deploy roles and the function permissions boundary. |
| `infra/backend/prod.s3.tfbackend` | Backend settings for the stack (the bucket is passed at init). |
| `infra/tests/`, `infra/bootstrap/tests/` | `terraform test` suites against a mocked provider. No AWS access needed. |

Versions: Terraform `~> 1.17`, AWS provider `~> 6.73` (exact version in the
committed `.terraform.lock.hcl`, with hashes for `darwin_arm64` and
`linux_amd64`).

## How it fits together

- **Routes.** One route per operation in `api/openapi.yaml`. Every route uses
  the Cognito JWT authorizer except the routes under `/v1/demo/`. The plan
  fails if the contract marks any other operation public (`security: []`), so
  a contract edit can never silently open a route.
- **Tokens.** The web app sends the Cognito **access** token. Access tokens
  have no `aud` claim; they carry the app client id in `client_id`. The HTTP
  API JWT authorizer
  ["validates `client_id` only if `aud` is not present"](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-jwt-authorizer.html),
  against its audience list, so the audience is exactly the web app client id.
  An ID token carries the client id too (in `aud`), and AWS notes "there is no
  standard mechanism to differentiate JWT access tokens from other types of
  JWTs", so every signed-in route also requires the scope
  `aws.cognito.signin.user.admin`: a token from Cognito API sign-in (SRP, what
  the site uses) carries exactly that scope and an ID token has none, so ID
  tokens are rejected. The backend reads the `sub` claim.
- **Guardrail.** The content filters use the Standard tier
  ([tiers](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-tiers.html)):
  Classic supports English, French and Spanish only, and Standard detects
  prompt attacks more reliably. Standard evaluates through a cross-Region
  guardrail profile (`guardrail_profile_id`, default `us.guardrail.v1:0`), so
  prompts may be evaluated in any of `guardrail_profile_destination_regions`
  (us-east-1, us-east-2, us-west-2); the guardrail stays in the stack's Region.
- **Alarms.** Email (SNS) on function errors, function throttles, API 5xx and
  failed model calls. The backend writes one `upstream model failure` record
  per failed Converse call (502 or 500, including a retired or inaccessible
  model); a log metric filter counts them in the `<project>/<environment>`
  namespace (`function-contract.json`, `logMetrics`) and the alarm fires on the
  first one.
- **Rate and spend limits.** Each route has its own throttling bucket (demo
  and signed-in limits are separate variables), the function has reserved
  concurrency above twice the global paid call quotas (two UTC days overlap
  at midnight; so paid calls can never hold every slot), and the backend enforces daily quotas per kind, each with a
  per-learner and a global counter: `model` (scenario generation and message
  analysis; `USER_DAILY_QUOTA`, `GLOBAL_DAILY_QUOTA`) and `audio` (speech
  synthesis that actually runs; `USER_DAILY_AUDIO_QUOTA`,
  `GLOBAL_DAILY_AUDIO_QUOTA`). A monthly AWS Budget emails at 50, 80 and 100
  percent actual and 100 percent forecast.
- **Least privilege.** The function role may touch only this table, the
  `audio/` prefix of this bucket (plus listing this one bucket, so a cache
  miss is a 404), this guardrail and its guardrail profile, the configured global
  inference profile and the foundation model ARNs it routes to (the
  three-statement shape from the
  [Bedrock docs](https://docs.aws.amazon.com/bedrock/latest/userguide/global-cross-region-inference.html)),
  and Polly. It also carries a permissions boundary created by bootstrap.
- **Deploy roles.** GitHub Actions assumes a role through OIDC; there are no
  stored AWS keys. Both roles trust only `.github/workflows/deploy.yml` as
  committed on `main` of this repository, matched by name and numeric id (the
  repository's OIDC subject claim template carries the id and the workflow,
  see [Bootstrap](#bootstrap-once-by-the-owner)). The workflow is matched on
  the `workflow_ref` claim, which GitHub defines for every job as
  ["The ref path to the workflow"](https://docs.github.com/en/actions/reference/security/oidc);
  `job_workflow_ref` is documented only for jobs that call a reusable
  workflow, which `deploy.yml` does not. The plan role is read-only.
  The apply role additionally requires the `production` environment, can
  write only resources named for this stack or, for the user pool,
  guardrail (and its guardrail profile), HTTP API, its domain and its
  certificate (which have random ids), exactly the ids bootstrap is given; it never relies on tags for
  ownership, because Cognito, Bedrock and ACM authorize tag-on-create through
  their tagging action, so a role allowed to create tagged resources could
  also tag another application's. It can only create roles that carry the
  boundary, can change only the `api.<domain>` records in the hosted zone,
  can update and tag (never create or delete) the one hosting app and its
  site branch, and can start and follow that branch's builds. Creating or
  deleting the pool, guardrail, API, domain or certificate is an owner
  action. **Reads.** The account is shared with other projects, the plan
  role runs with no approval gate, and a data source plus an output would
  print whatever a role can read into the public deploy log, so neither role
  has an AWS managed read policy (`ReadOnlyAccess` would read every service,
  including data plane reads such as `bedrock:Retrieve`). Both read through
  one customer managed policy, `github-<project>-<environment>-read-stack`
  (`local.read_stack_statements` in `bootstrap/iam.tf`; managed because IAM
  caps a role's inline policies at 10,240 characters in total, a test checks
  both limits): the exact actions the AWS provider (v6.73) calls to
  refresh each resource type and data source in `infra/*.tf`, each on this
  stack's own resources (table, audio bucket configuration but no objects,
  function, function role and boundary, log groups, alarms, topic, budget,
  hosted zone, hosting app and branch, and by id the user pool, guardrail,
  HTTP API, domain and certificate). Four reads have no resource-level
  permissions and are allowed on `*`; none returns data:
  `bedrock:GetModelInvocationLoggingConfiguration`, `iam:ListPolicies`
  (policy names), `logs:DescribeLogGroups` (log group names and settings)
  and `route53:ListHostedZones` (zone names). The only data the roles can
  read is this environment's state objects and the stack's own function
  (Terraform refreshes it with `GetFunction`, which returns its code
  location). A second policy, `deny-data-reads`, denies data plane reads
  everywhere else (S3 objects, DynamoDB items and streams, Secrets Manager,
  SSM parameters, KMS decrypt, Bedrock invoke, retrieve and guardrail,
  Polly, Lambda invoke and other functions' code and layers, log events and
  queries, Cognito users, SQS messages, Kinesis records, Athena results), so
  a broader policy attached later still cannot read them, and bootstrap
  removes any managed or inline policy it did not create
  (`aws_iam_role_policy_attachments_exclusive`,
  `aws_iam_role_policies_exclusive`). A resource type added to the stack
  needs its reads added to that policy, or the plan fails with
  AccessDenied. Before `stack_resources` is set the roles cannot read the
  pinned resources either, so a deploy fails closed until bootstrap is
  re-applied. Residual: the apply role holds `logs:PutResourcePolicy`, which
  HTTP API access logging requires and which IAM cannot scope to a resource
  or a condition, so it is account-wide.
- **Invocation logging guard.** Pasted analyzer content must never be logged,
  so the deploy refuses to run while Bedrock model invocation logging is
  configured in the region.
- **Reviewed plan.** The plan job publishes the list of resources it would
  change and how (no attribute values). The apply job plans again and stops
  without applying if its list differs, so changes that appeared after the
  plan was shown are never applied unseen.

## Function contract with the backend

[`function-contract.json`](function-contract.json) is the machine-readable
version of this section: `tests/security.tftest.hcl` asserts the Terraform
against it, and the backend's tests
(`backend/tests/contract/test_function_contract.py`) assert its settings, table
keys and TTL attribute, quota sort key, AWS calls, audio URL origin and failed
model call record against the same file, so a rename on either side fails CI
instead of the first cold start. The stack also reads `audioUrlOrigin` and
`logMetrics` from it. Change the file, the Terraform and the backend in the
same change.

The deploy builds `backend/dist/lambda.zip` with the backend's own
`backend/scripts/build_lambda.sh` (locked, hash-checked dependencies as
manylinux aarch64 CPython 3.14 wheels plus the `phishai` package, zipped
reproducibly). There is no seed step: the demo pool ships inside the package
and is graded in memory. The handler is `phishai.handler.lambda_handler`, the
runtime `python3.14` on arm64, the timeout 29 seconds (one under the HTTP
API's 30 second integration limit; the backend makes each Bedrock or Polly
call exactly once, never retried because a timed out call may still be
billed, within 25 seconds).

The function receives exactly these variables:

| Variable | Value |
|---|---|
| `TABLE_NAME` | DynamoDB table name |
| `AUDIO_BUCKET` | Audio cache bucket; objects go under `audio/` |
| `MODEL_ID` | Global inference profile id (`model_id`) |
| `GUARDRAIL_ID`, `GUARDRAIL_VERSION` | Guardrail and its published version |
| `POLLY_VOICE_ID`, `POLLY_ENGINE` | Polly voice and engine |
| `USER_DAILY_QUOTA`, `GLOBAL_DAILY_QUOTA` | `model` calls per learner and in total per UTC day |
| `USER_DAILY_AUDIO_QUOTA`, `GLOBAL_DAILY_AUDIO_QUOTA` | `audio` syntheses per learner and in total per UTC day |
| `LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING` or `ERROR` |

Table: keys `pk` and `sk` (strings), TTL on `expiresAt` (epoch seconds).
Quota counters use the sort key `QUOTA#<kind>#<yyyy-mm-dd>`.

Audio URLs: the backend presigns on the bucket's regional virtual hosted
origin, `https://<bucket>.s3.<region>.amazonaws.com` (`audioUrlOrigin`); the
output `audio_media_origins` is exactly that origin and the site's build
environment gets it as `VITE_AUDIO_MEDIA_ORIGINS`.

Permissions:

- DynamoDB: exactly `GetItem`, `PutItem` and `UpdateItem` on the table. The
  attempt transaction (`TransactWriteItems`) is authorized per item action.
  No `Query`.
- S3: `GetObject` and `PutObject` on `audio/*`, and `ListBucket` on the
  bucket. The backend checks the cache with `HeadObject` and treats only 404
  as "not cached"; S3 answers a missing key with 404 only to callers that may
  list the bucket (403 otherwise). `ListBucket` carries no `s3:prefix`
  condition: S3 evaluates that check with the HeadObject request's context,
  which has no prefix, so such a condition never matches and every miss would
  read as 403 (the IAM policy simulator confirms an `s3:prefix` condition is
  an implicit deny when the key is absent). The bucket holds only `audio/`.
- Bedrock: `InvokeModel` on the global inference profile and the two
  foundation model ARNs it routes to, in the
  [documented three-statement shape](https://docs.aws.amazon.com/bedrock/latest/userguide/global-cross-region-inference.html),
  and `ApplyGuardrail` on the guardrail and on its guardrail profile in each
  destination Region, as
  [cross-Region guardrails require](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrail-profiles-permissions.html).
- Polly: `SynthesizeSpeech` (resource `*`; a stock voice has no ARN).

## Variables

Only `alert_email` is required. Never commit it: pass it with
`TF_VAR_alert_email` (the deploy reads the `ALERT_EMAIL` secret). `*.tfvars`
files are git-ignored for the same reason.

| Variable | Default | Notes |
|---|---|---|
| `alert_email` | none (required) | Budget and alarm emails. Confirm the SNS subscription email after the first apply. |
| `project`, `environment` | `phishai`, `prod` | Resource names are `<project>-<environment>...`. Must match bootstrap. |
| `region` | `us-east-1` | |
| `domain_name` | `phishai.co` | Existing public hosted zone; the API is served at `api.<domain_name>`. |
| `site_origins` | `https://phishai.co`, `https://www.phishai.co`, `http://localhost:5173` | CORS on the API and the audio bucket. Exact origins only. |
| `model_id` | `global.anthropic.claude-haiku-4-5-20251001-v1:0` | Must be a `global.` inference profile. Claude Haiku 4.5: this account cannot invoke the Claude 5 family, and Haiku 4.5 supports Converse structured output (`outputConfig.textFormat` JSON schema). |
| `guardrail_profile_id` | `us.guardrail.v1:0` | Cross-Region guardrail profile of the Standard tier guardrail; must be one available in `region` ([list](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-cross-region-support.html)). |
| `guardrail_profile_destination_regions` | `us-east-1`, `us-east-2`, `us-west-2` | That profile's destination Regions for `region`, as AWS lists them; must include `region`. |
| `polly_voice_id`, `polly_engine` | `Ruth`, `generative` | |
| `user_daily_quota` | `20` | `model` calls per learner per day. |
| `global_daily_quota` | `30` | `model` calls across all learners per day; the ceiling on Bedrock spend. At least `user_daily_quota`. |
| `user_daily_audio_quota` | `3` | `audio` syntheses per learner per day (a cached clip is free). |
| `global_daily_audio_quota` | `5` | `audio` syntheses across all learners per day; the ceiling on Polly spend. At least `user_daily_audio_quota`. |
| `lambda_reserved_concurrency` | `80` | Shared by every route. Must exceed twice `global_daily_quota` plus `global_daily_audio_quota` (calls started before UTC midnight overlap the next day's), so slow paid calls can never hold every slot. Reserving costs nothing; the account needs this plus 100 unreserved (400 in total by default). |
| `api_throttling_burst_limit`, `api_throttling_rate_limit` | `10`, `5` | Each signed-in route, and the stage default. |
| `demo_throttling_burst_limit`, `demo_throttling_rate_limit` | `10`, `5` | Each public demo route. |
| `monthly_budget_usd` | `10` | Account-wide monthly cost budget (an alert, not a cap). The global quotas' worst case at list prices is above it; see docs/architecture.md, Cost controls. |
| `log_level`, `log_retention_days` | `INFO`, `30` | |
| `lambda_zip_path`, `openapi_spec_path` | `../backend/dist/lambda.zip`, `../api/openapi.yaml` | Relative to `infra/`. |
| `amplify_app_id` | none (required) | Existing hosting app to adopt; account specific, so the deploy passes the `AMPLIFY_APP_ID` repository variable. `null` plans a new app instead, which the production apply role cannot create. |
| `amplify_app_name`, `amplify_app_repository` | `PhishAI`, `https://github.com/AmiyaI/PhishAI` | Must equal the live app's values, so adopting it changes nothing else. |
| `frontend_app_root` | `frontend` | Monorepo app root; must equal `appRoot` in `amplify.yml`. |
| `amplify_branch_name` | `main` | Site branch of the hosting app; the deploy builds it after each apply. Must equal bootstrap's `amplify_branch_name` and the deploy branch. |
| `release_commit` | none (required) | Full commit id this apply releases; the deploy passes `github.sha`, a local apply `$(git rev-parse HEAD)`. Written to the site branch as `PHISHAI_RELEASE_COMMIT`; the site build (`amplify.yml`) fails for any other commit. |

Bootstrap takes `github_repository` (`owner/name`), `github_repository_id`
(its numeric id) and `amplify_app_id` (the only app the apply role may
update), all required, and optionally `stack_resources` (the main stack's
`apply_role_scope` output; `null` until the owner's first apply),
`amplify_branch_name` (`main`, the site branch the apply role may update and
build), `github_deploy_branch` (`main`), `github_deploy_workflow`
(`.github/workflows/deploy.yml`), `github_environment` (`production`),
`project`, `environment`, `region` and `domain_name`.

## Bootstrap (once, by the owner)

Run with administrator credentials for the account. Bootstrap's own state
starts local because the bucket it stores state in does not exist yet.

```sh
cd infra/bootstrap
REPO=<owner>/<name>
APP_ID=$(aws amplify list-apps --query "apps[?repository=='https://github.com/$REPO'].appId" --output text)
export TF_VAR_github_repository=$REPO
export TF_VAR_github_repository_id=$(gh api "repos/$REPO" --jq .id)
export TF_VAR_amplify_app_id=$APP_ID

# 1. First apply with a local backend (backend_override.tf is git-ignored).
printf 'terraform {\n  backend "local" {}\n}\n' > backend_override.tf
terraform init
terraform apply
STATE_BUCKET=$(terraform output -raw state_bucket)

# 2. Move bootstrap's state into the bucket it just created.
rm backend_override.tf
terraform init -migrate-state \
  -backend-config=backend/bootstrap.s3.tfbackend \
  -backend-config="bucket=$STATE_BUCKET"
rm -f terraform.tfstate terraform.tfstate.backup

# 3. Values for GitHub.
terraform output

# 4. Make the OIDC subject carry what the trust policies check. This changes
#    the sub claim of every workflow in the repository; only deploy.yml uses
#    OIDC.
terraform output -json github_oidc_subject_claim_keys \
  | jq '{use_default: false, include_claim_keys: .}' \
  | gh api -X PUT "repos/$REPO/actions/oidc/customization/sub" --input -
```

Then in the GitHub repository settings:

1. **Variables:** `TF_STATE_BUCKET` (= `state_bucket`), `AWS_PLAN_ROLE_ARN`
   (= `plan_role_arn`), `AWS_APPLY_ROLE_ARN` (= `apply_role_arn`),
   `AMPLIFY_APP_ID` (= `$APP_ID`).
2. **Secret:** `ALERT_EMAIL`.
3. **Environment `production`:** set *Deployment branches* to `main` only
   and add required reviewers if applies should wait for approval. The trust
   policy already requires `deploy.yml` on `main`; this rule is a second,
   independent layer.
4. **Branch protection** on `dev` and `main`: require the `ci-ok` check.

In the AWS account, make sure the Anthropic model is enabled for Bedrock in
the region and that model invocation logging is **off**:

```sh
aws bedrock get-model-invocation-logging-configuration --region us-east-1
# Must print {} (no loggingConfig). The deploy fails otherwise.
```

## First deploy (once, by the owner)

The apply role cannot create the user pool, guardrail, HTTP API, its domain
or its certificate (see Deploy roles), so the first apply of the stack runs
with owner credentials, then bootstrap is re-applied to pin the apply role
to what it created:

```sh
(cd backend && ./scripts/build_lambda.sh)
cd infra
export TF_VAR_alert_email='you@example.com' TF_VAR_amplify_app_id=$APP_ID TF_VAR_release_commit=$(git rev-parse HEAD)
terraform init -backend-config=backend/prod.s3.tfbackend -backend-config="bucket=$STATE_BUCKET"
terraform apply
SCOPE=$(terraform output -json apply_role_scope)

cd bootstrap   # same TF_VAR_* exports as in Bootstrap
terraform apply -var "stack_resources=$SCOPE"
```

Until bootstrap is re-applied, a deploy from GitHub fails closed with
AccessDenied. Replacing any of those five resources later (for example a new
certificate after a domain change) is again an owner apply followed by a
bootstrap re-apply.

## Deploy

Pushing to `main` runs `.github/workflows/deploy.yml`: build the Lambda zip,
plan with the plan role, then plan and apply with the apply role in the
`production` environment, then build and publish the site. It can also be
started by hand (Actions, deploy, Run workflow) on `main`.

Amplify does not build `main` on push (`enable_auto_build` is off on the
adopted branch, `hosting.tf`). The apply job starts an Amplify build of
`main` after the apply succeeds and fails unless it publishes, so the site
never goes live before the API, the function and the `VITE_*` values it is
built with (a replaced app client id, for example), and every apply that
changes those values is followed by a rebuild. A `RELEASE` job builds
["the latest change from the specified branch"](https://docs.aws.amazon.com/amplify/latest/APIReference/API_StartJob.html),
not a commit the caller picks, so the apply also writes the commit it
released to the branch (`PHISHAI_RELEASE_COMMIT`, variable `release_commit`)
and the first build command in `amplify.yml` fails the build for any other
commit. If `main` moves on before the build starts, that build fails and
publishes nothing, and the newer commit's deploy, which the
`deploy-production` concurrency group always runs next, applies and
publishes it. A commit whose infrastructure was not applied, or whose
production approval was refused, is never published.
Between the apply and the end of the build the previous site talks to the
new backend, so contract changes stay backward compatible for one release
(add before remove).

To run the same thing locally (owner credentials):

```sh
# Build backend/dist/lambda.zip exactly as the workflow does.
(cd backend && ./scripts/build_lambda.sh)
cd infra
export TF_VAR_alert_email='you@example.com' TF_VAR_amplify_app_id=<app id> TF_VAR_release_commit=$(git rev-parse HEAD)
terraform init \
  -backend-config=backend/prod.s3.tfbackend \
  -backend-config="bucket=$STATE_BUCKET"
terraform plan -out=tfplan
terraform apply tfplan
```

After the first apply, confirm the SNS subscription email. The apply also
writes the API and Cognito values into the hosting app's build environment
(output `site_build_environment`); the deploy workflow builds the site with
them. After a local apply, start that build yourself:
`aws amplify start-job --app-id "$TF_VAR_amplify_app_id" --branch-name main --job-type RELEASE`;
it publishes only if `main` is still at `$TF_VAR_release_commit`.

**Upgrading an existing deployment.** Re-apply `infra/bootstrap` (owner
credentials, with `stack_resources` from `terraform output -json
apply_role_scope`, which now includes `guardrail_profile_arn`) before the
first deploy of this version, and set the repository's OIDC subject claim
template (Bootstrap, step 4). Bootstrap grants the boundary's
`ApplyGuardrail` on guardrail profiles, the apply role's metric filter
actions, its permission on the guardrail profile and on the site branch
(update, tag, start and follow a build), and the deploy roles' read
allowlist, which replaces `ReadOnlyAccess` (the re-apply detaches it). Until then
the deploy fails closed: the roles cannot be assumed, or AccessDenied on the
pinned resources, the metric filter or the site branch, and a missing cached
clip would read as 403. The first deploy of this version adopts the `main`
branch and turns off its build on push; the push that merges it is the last
one Amplify builds by itself.
Moving the guardrail to the Standard tier is an update of the existing
guardrail plus a new published version.

After deploying, check that a missing cached clip reads as 404 for the
function role (the backend fails the request on any other answer): request
audio for a voice scenario that has not been synthesized yet and confirm a
200 with an audio URL, not a 500.

## Hosting

The site is served by the existing Amplify Hosting app (`amplify_app_id`;
`phishai.co` and `www.phishai.co`, branch `main`). `hosting.tf` adopts it with
an `import` block and manages only the settings below. Before this stack was
written the live app had no environment variables and exactly one rewrite
(source `/<*>`, target `/index.html`, type `404-200`, read on 2026-11-23);
the stack replaces it with the rule below, so adopting it removes nothing
else. The plan shows the adoption and its changes as an import with in place
updates.

| Setting | Value |
|---|---|
| `AMPLIFY_MONOREPO_APP_ROOT` | `frontend` (equals `appRoot` in `amplify.yml`) |
| `VITE_API_URL` | `https://api.<domain_name>` (output `api_url`) |
| `VITE_SITE_URL` | `https://<domain_name>` (the web build requires it) |
| `VITE_AUDIO_MEDIA_ORIGINS` | output `audio_media_origins`, space separated (the audio bucket's regional origin) |
| `VITE_COGNITO_USER_POOL_ID` | output `user_pool_id` |
| `VITE_COGNITO_CLIENT_ID` | output `user_pool_client_id` |
| `VITE_AWS_REGION` | output `region` |
| Rewrite | Amplify's documented single page app rule (Redirects for single page web apps) with `avif` and `mp3` added: a `200` rewrite to `/index.html` for every path without a static file extension. A `200` rewrite applies even where a file exists, so every file type the site ships (including the demo's `.mp3` call recordings) is in its exclusions, and a missing file answers 404. `tests/security.tftest.hcl`, `frontend/scripts/spa-rewrite.test.ts` and an end-to-end check of the built site keep the list complete |
| Basic auth, automatic branch creation | off |
| Branch `main` (`amplify_branch_name`) | adopted with an `import` block; build on push off, everything else as the live branch has it (stage `PRODUCTION`, framework `Web`, TTL 5, no basic auth, notifications, performance mode or previews; read on 2026-11-23) |
| Branch environment variable `PHISHAI_RELEASE_COMMIT` | `release_commit`, the one commit the build may publish (the only branch level variable, so none overrides the app's `VITE_*`) |

The app is never recreated: name and repository are kept, `description` and
`iam_service_role_arn` stay unset (clearing either is the only change that
makes the provider replace an Amplify app), `prevent_destroy` fails any plan
that would destroy it, and the apply role has no `amplify:CreateApp` or
`amplify:DeleteApp`.

Not managed here, and why:

- **Build spec.** `amplify.yml` at the repository root (monorepo format,
  `appRoot: frontend`, pnpm, Node 24; it comes with the web app's change)
  overrides the build settings saved on the app. It must reach `main`
  together with or before this stack, because the monorepo app root variable
  needs the monorepo build spec.
- **Security headers.** `customHttp.yml` (also part of the web app's change)
  sets them, including the Content-Security-Policy. Its origins come from
  this stack: `connect-src` needs `api_url` and
  `https://cognito-idp.<region>.amazonaws.com`; `media-src` admits `'self'`
  and regional S3 in the stack's Region, and the build pins it to the exact
  origin in `VITE_AUDIO_MEDIA_ORIGINS` (output `audio_media_origins`).
- **GitHub connection and the domain association.** They work today and
  carry credentials or certificates Terraform does not need.

If the app ever has to be configured by hand (for example while this stack
cannot be applied), set exactly the values in the table above under Hosting,
Environment variables (all branches) and Hosting, Rewrites and redirects, turn
off automatic builds on `main` (App settings, Branch settings), set
`PHISHAI_RELEASE_COMMIT` on `main` to the commit to publish (Environment
variables, branch override), then redeploy `main`.

## Checks

CI runs these on every change under `infra/`; run them locally from `infra/`
with Terraform 1.17:

```sh
terraform fmt -check -recursive
terraform init -backend=false && terraform validate && terraform test
(cd bootstrap && terraform init -backend=false && terraform validate && terraform test)
tflint --init --config "$PWD/.tflint.hcl" && tflint --recursive --config "$PWD/.tflint.hcl"
uvx --exclude-newer 2026-11-23T14:00:00Z checkov@3.4.7 --config-file .checkov.yaml
```

Every checkov suppression is an inline `#checkov:skip=<id>:<reason>` on the
resource it applies to.

## Destroy

The table and the user pool have deletion protection and the audio bucket must
be empty, so a destroy is deliberate:

1. On a branch, set `deletion_protection_enabled = false` in `dynamodb.tf` and
   `deletion_protection = "INACTIVE"` in `cognito.tf`, and apply it.
2. Empty the audio bucket: `aws s3 rm "s3://$(terraform output -raw audio_bucket_name)" --recursive`.
3. `terraform destroy` (with `TF_VAR_alert_email` set and a built
   `backend/dist/lambda.zip`, which the variable validation requires).
4. Bootstrap last, only if the account is being retired: remove
   `prevent_destroy` from the state bucket, empty all its object versions, then
   `terraform destroy` in `infra/bootstrap`.

## Legacy resources to remove after cutover

The previous stack (`infrastructure/`, deleted in this change) left these in
the account. They are not managed by this Terraform. Remove them by hand only
after the new API is live and the web app no longer calls the old one.

> **Requires owner confirmation.** Nothing below has been deleted. Each line
> must be confirmed by the owner before it is run, because deletion is
> permanent (the S3 buckets and the table may hold data worth exporting first).

| Resource | Name | Removal (after confirmation) |
|---|---|---|
| Lambda function (python3.9) | `phishai-dev-backend` | `aws lambda delete-function --function-name phishai-dev-backend` |
| Its log group | `/aws/lambda/phishai-dev-backend` | `aws logs delete-log-group --log-group-name /aws/lambda/phishai-dev-backend` |
| API Gateway REST API | `phishai-dev-api` | `aws apigateway delete-rest-api --rest-api-id "$(aws apigateway get-rest-apis --query "items[?name=='phishai-dev-api'].id" --output text)"` |
| IAM role | `phishai-dev-lambda-role` | Detach `phishai-dev-lambda-custom` and `AWSLambdaBasicExecutionRole`, then `aws iam delete-role --role-name phishai-dev-lambda-role` |
| IAM policy | `phishai-dev-lambda-custom` | `aws iam delete-policy --policy-arn arn:aws:iam::<account>:policy/phishai-dev-lambda-custom` |
| DynamoDB table | `phishai-dev-interactions` | `aws dynamodb delete-table --table-name phishai-dev-interactions` |
| S3 bucket | `phishai-dev-audio-files` | `aws s3 rb s3://phishai-dev-audio-files --force` |
| S3 bucket | `phishai-audio-files` | `aws s3 rb s3://phishai-audio-files --force` |
