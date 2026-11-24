# PhishAI infrastructure

Terraform for PhishAI: the HTTP API, its Lambda function and the AWS resources
behind it, for each environment (`dev` and `prod`, from the same code), plus
each environment's branch of the existing Amplify Hosting app that serves the
site (the app is adopted in place, never recreated; see [Hosting](#hosting)).
Decisions and their reasons are in
[`docs/architecture.md`](../docs/architecture.md); the API routes are generated
from [`api/openapi.yaml`](../api/openapi.yaml).

| Path | What it is |
|---|---|
| `infra/` | The stack, applied once per environment: DynamoDB, S3 audio cache, Cognito, Bedrock guardrail, Lambda, HTTP API on `<apiHost>.<domain>`, alarms, the environment's site branch, and (prod only) the hosting app's app level settings. |
| `infra/environments.json` | The environments and what identifies each: git branch, GitHub environment, Amplify branch, API host, site hosts, robots tag, and whether it owns the hosting app. |
| `infra/environments/<env>.tfvars` | Each environment's tunable, non-secret values (quotas, throttles, basic auth on or off). Committed. |
| `infra/backend/<env>.s3.tfbackend` | Each environment's state key in the shared state bucket (the bucket is passed at init). |
| `infra/modules/names/` | Every resource name and ARN of an environment, computed once and used by both the stack and bootstrap. |
| `infra/hosting/render-custom-http.sh` | Renders `customHttp.yml` for the branch Amplify is building. |
| `infra/bootstrap/` | Run by the owner: the state bucket, the GitHub OIDC provider and the account budget (once), and for each provisioned environment (`dev` until prod's cutover) its deploy roles, function permissions boundary and API access log delivery policy. |
| `infra/runbooks/dev-first-deploy.yml` | The first deploy of dev as a machine readable checklist (the same steps as [First deploy of dev](#first-deploy-of-dev)). |
| `infra/runbooks/prod-snapshot.sh` | Records what the production site depends on (app and `main` settings without credentials, domain association, last job, apex and `www` status, headers and content hash) so the runbook can diff it against a baseline. |
| `infra/bootstrap/scripts/merge-stack-resources.sh` | Merges one environment's `apply_role_scope` into bootstrap's local `stack_resources` file, keeping every other environment's. |
| `infra/tests/`, `infra/bootstrap/tests/` | `terraform test` suites against a mocked provider. No AWS access needed. |

Versions: Terraform `~> 1.17`, AWS provider `~> 6.73` (exact version in the
committed `.terraform.lock.hcl`, with hashes for `darwin_arm64` and
`linux_amd64`).

## Environments

| | dev | prod |
|---|---|---|
| Git branch, deployed on every push | `dev` | `main` |
| GitHub environment of the apply | `development` (no reviewers, `dev` only) | `production` (required reviewers, `main` only) |
| State | `phishai/dev/terraform.tfstate` | `phishai/prod/terraform.tfstate` |
| Resource names | `phishai-dev-*` (exact, `modules/names`) | `phishai-prod-*` |
| API | `https://api-dev.<domain>`, its own certificate and records | `https://api.<domain>` |
| Site | `https://dev.<app id>.amplifyapp.com` (canonical), `https://dev.<domain>` once [associated](#the-dev-subdomain) | `https://<domain>`, `https://www.<domain>` |
| Amplify branch | `dev`, created by dev's first apply | `main`, adopted |
| Site access | Amplify branch basic auth, `noindex` | public, indexable |
| Paid call quotas per day (learner / all) | model 10 / 15, audio 2 / 3 | model 20 / 30, audio 3 / 5 |
| Reserved concurrency, route throttles | 40; burst 5, 2 per second | 80; burst 10, 5 per second |
| Log retention | 14 days | 30 days |
| User pool, guardrail, alarms, topic | its own, same settings | its own |

Every plan names its environment: `-var-file=environments/<env>.tfvars`
(which sets `environment`) and `-backend-config=backend/<env>.s3.tfbackend`.
`environment` has no default, so a plan without the file fails.
`tests/environments.tftest.hcl` checks that the two environments share no
resource name, API host, site branch or state key, that dev references none
of prod's resources and changes no app level setting, and that the test
values equal `environments/dev.tfvars`.

### Who owns what

One AWS account and one Amplify app serve both environments. Everything that
exists once per account or per app has exactly one owner:

| Thing | Level | Owner | Changed by |
|---|---|---|---|
| State bucket | account | `infra/bootstrap` | owner; each environment's roles read and write only their own prefix |
| GitHub OIDC provider | account | `infra/bootstrap` (one, trusted by every role) | owner |
| Monthly budget (`phishai-monthly`) | account | `infra/bootstrap` (one, account wide) | owner; no deploy role can read or change it |
| Bedrock model invocation logging | account setting, not managed | checked by every plan and apply job of every environment; must stay off | owner |
| Route 53 zone `<domain>` | existing, looked up | nobody (data source in each root) | each apply role only its own API host's records |
| Deploy roles, read and deny policies, function boundary | per provisioned environment | `infra/bootstrap` (`for_each` over the bootstrap variable `environments`: `dev` until prod's cutover) | owner |
| CloudWatch Logs resource policy letting the log delivery service write the API access logs | account (one per environment) | `infra/bootstrap` (`aws_cloudwatch_log_resource_policy.api_access_log_delivery`) | owner; every apply role is denied `logs:PutResourcePolicy` and `DeleteResourcePolicy` |
| Branch protection of `dev` and `main`, GitHub environments, repository variables and secrets, the OIDC subject template | repository | not managed by Terraform | owner, by the runbook's `gh api` steps ([First deploy of dev](#first-deploy-of-dev)) |
| Amplify app: name, repository, rewrite rule, app wide basic auth, automatic branch creation, app variables (none) | app | the prod stack (`aws_amplify_app.site`, `manageHostingApp`) | prod's apply role, behind the production approval |
| Amplify app's saved build spec (console) | app | not managed | the legacy `main` uses it until cutover; any commit with `amplify.yml` overrides it |
| Branch `main`: build environment, released commit, build on push | branch | the prod stack | prod's apply role |
| Branch `dev`: build environment, released commit, basic auth, build on push | branch | the dev stack | created by the owner's first dev apply; then dev's apply role |
| Domain association `<domain>` (apex and `www` to `main`) | app | no root | owner, by hand ([The dev subdomain](#the-dev-subdomain)) |
| Response headers | per build | `customHttp.yml`, rendered per branch | code review |
| SNS alert topic and its email subscription | per environment | each stack | each apply role |

Why this split keeps the blast radius smallest:

- **Bootstrap** holds what no GitHub workflow may ever change: the roles
  themselves, the state, the identity provider and the budget. It is applied
  only with the owner's credentials, so a merged change cannot weaken them.
- **The hosting app's app level settings** apply to every branch, and they
  are what the production site depends on. They belong to prod, because they
  must change exactly when production changes: the first prod apply (the
  cutover) replaces the legacy rewrite rule in the same approved deploy that
  builds `main`'s new site. dev's roles have no permission on the app at all,
  only on the `dev` branch, so nothing a merge to `dev` does can reach `main`.
  A third root for the app would add a third state and credentials and split
  the cutover into two applies that must be coordinated.
  (`frontend/scripts/spa-rewrite.test.ts` reads the rule from
  `infra/hosting.tf`.)
- **Everything per environment** (build environment, basic auth, released
  commit) is set on the environment's branch, never on the app, so an
  environment's apply changes only its own branch.

### Access to dev

The dev site is a public URL, so its branch has Amplify basic auth
(`site_basic_auth_enabled`, default `true`; `environments/prod.tfvars` sets
`false`). The user name is `site_basic_auth_username` (`preview`); the
password comes from `TF_VAR_site_basic_auth_password` (the deploy reads the
`SITE_BASIC_AUTH_PASSWORD_DEV` repository secret; at least 16 characters, a
plan with basic auth on and no password fails) and is never committed or
printed: the runbook generates it into `~/.config/phishai/dev-preview-password`
(mode 600) and hands it to `gh` through stdin. It is kept in dev's state,
which only the owner and dev's deploy roles can read. It is a repository
secret, not an environment secret, because the plan job (which runs in no
GitHub environment) must see the same value as the apply; `deploy.yml`
passes it to dev's jobs only, but any workflow a collaborator with write
access runs on any branch could read it. It guards only the preview. A
phone asks for it once. The branch also builds with
`PHISHAI_ROBOTS_TAG=noindex, nofollow`, served as `X-Robots-Tag`, and with
`VITE_ENVIRONMENT=dev`, which the site can use to show a preview badge (the
badge itself is a frontend task).

The API is not behind basic auth: the site calls it from the browser. It is
protected exactly as prod's is, with dev's own resources: every signed in
route needs an access token of dev's user pool (the JWT authorizer with the
`aws.cognito.signin.user.admin` scope, so ID tokens are refused); the public
demo routes never call a model; every route has its own throttle (burst 5, 2
per second); paid calls are capped by dev's global daily quotas (15 model
calls, 3 syntheses), which are the ceiling on dev's spend; the function has
40 reserved slots; the guardrail and the four alarms are the same. CORS
allows only dev's site origins and `http://localhost:5173`.

### Who can deploy dev

The repository has more than one collaborator with write access, and a
merge to `dev` deploys dev with no reviewer (`development` has none). So
what a merge can do is bounded by AWS, not by people, and the GitHub
settings the runbook creates guard the path to it:

| Protection | What it guards |
|---|---|
| Branch protection on `dev` and `main` (step `branch-protection`): pull request required, the `ci-ok` check required (bound to GitHub Actions, so a status posted through the API cannot stand in for it), for administrators too, no force push, no deletion | Nothing reaches the branch the roles trust without CI, so the workflow guards in CI (no reusable workflow call where a token can be requested, the deploy workflow's environment selection) are binding, and the reviewed history cannot be rewritten. No approving review is required: there is one owner, who merges their own pull requests; a second collaborator's pull request is merged by the owner. |
| GitHub environment `development`, deployable from `dev` only (step `github-environment-development`), created before any role exists | A job on another branch cannot run in `development`, so it cannot get the subject the dev apply role trusts; GitHub cannot create the environment later on first use without the rule. |
| The trust policies: `deploy.yml` as committed on `dev`, by repository id (and `development` for the apply role) | No other workflow, branch, fork, tag or repository can assume a dev role. |
| prod does not exist in bootstrap until its cutover (bootstrap variable `environments`) | Nothing can deploy prod, whatever a workflow names. |

After the first deploy, a merged change to `dev` can, through dev's roles:
create, change and delete only `phishai-dev-*` resources by exact name and,
by id, dev's own user pool, guardrail, HTTP API, API domain and
certificate; change only the `api-dev.<domain>` records; update and build
only the Amplify branch `dev`; give the function role any policy, but
always inside dev's boundary, which allows exactly dev's table, the `audio/`
prefix of dev's bucket, dev's log streams, this account's guardrails, Polly
and `InvokeModel` on the configured model's inference profile and its two
foundation model ARNs only; read dev's state (which holds the preview
password and the alert email) and dev's function. It cannot: touch the
Amplify app's settings, `main`, the `<domain>` association or any
`phishai-prod-*` or legacy resource; read any other data (S3 objects outside
dev's state, table items, secrets, parameters, log events, other functions'
code: denied); change any IAM policy other than dev's function role's inline
one, or any boundary; put or delete any CloudWatch Logs resource policy;
invoke any other model; change the budget, the state bucket or the OIDC
provider. Its spend is bounded by dev's quotas and reserved concurrency,
which a merged change could raise in `dev.tfvars`; the boundary keeps it to
the configured model.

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
- **Alarms.** Email (SNS, one topic per environment) on function errors,
  function throttles, API 5xx and failed model calls. The backend writes one
  `upstream model failure` record per failed Converse call (502 or 500,
  including a retired or inaccessible model); a log metric filter counts them
  in the `<project>/<environment>` namespace (`function-contract.json`,
  `logMetrics`) and the alarm fires on the first one. The topic accepts
  exactly its environment's four alarms, by ARN.
- **Rate and spend limits.** Each route has its own throttling bucket (demo
  and signed-in limits are separate variables), the function has reserved
  concurrency above twice the global paid call quotas (two UTC days overlap
  at midnight; so paid calls can never hold every slot), and the backend enforces daily quotas per kind, each with a
  per-learner and a global counter: `model` (scenario generation and message
  analysis; `USER_DAILY_QUOTA`, `GLOBAL_DAILY_QUOTA`) and `audio` (speech
  synthesis that actually runs; `USER_DAILY_AUDIO_QUOTA`,
  `GLOBAL_DAILY_AUDIO_QUOTA`). The account's monthly AWS Budget (bootstrap)
  emails at 50, 80 and 100 percent actual and 100 percent forecast.
- **Least privilege.** The function role may touch only this table, the
  `audio/` prefix of this bucket (plus listing this one bucket, so a cache
  miss is a 404), this guardrail and its guardrail profile, the configured global
  inference profile and the foundation model ARNs it routes to (the
  three-statement shape from the
  [Bedrock docs](https://docs.aws.amazon.com/bedrock/latest/userguide/global-cross-region-inference.html)),
  and Polly. It also carries its environment's permissions boundary, created
  by bootstrap, which admits exactly the same model ARNs (computed once in
  `modules/names`, `arns.model_invoke`, from `model_id`; bootstrap's
  `model_id` must equal the stack's, `.github/scripts/test_environments.py`):
  a push that rewrote the function role's inline policy still could not
  invoke another model. Changing the model is therefore an owner action:
  both defaults in one change, then a bootstrap apply before the deploy.
- **Deploy roles.** GitHub Actions assumes a role through OIDC; there are no
  stored AWS keys. Each environment has its own plan and apply role. All of
  them trust only `.github/workflows/deploy.yml` of this repository, matched
  by name and numeric id (the repository's OIDC subject claim template carries
  the id and the workflow, see [Bootstrap](#bootstrap-once-by-the-owner)), as
  committed on **that environment's branch**: prod's roles trust
  `deploy.yml@refs/heads/main`, dev's `deploy.yml@refs/heads/dev`, so a
  workflow edited on `dev` can never assume a prod role. The workflow is
  matched on the `workflow_ref` claim,
  ["The ref path to the workflow"](https://docs.github.com/en/actions/reference/security/oidc).
  **Reusable workflows.** A job that calls a reusable workflow gets a token
  with ["the standard claims that contain information about the calling workflow"](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-with-reusable-workflows)
  plus `job_workflow_ref` for the called one, so a reusable workflow from
  anywhere, called from `deploy.yml` with `id-token: write`, would get a
  token these roles accept. Requiring `job_workflow_ref` would close that in
  IAM, but GitHub documents the claim only ["for jobs using a reusable
  workflow"](https://docs.github.com/en/actions/reference/security/oidc) and
  says nothing of it for ordinary jobs, so requiring it could reject every
  deploy. The gap is closed structurally instead, and that guard is load
  bearing: `.github/scripts/check_workflows.py` fails CI on any
  `jobs.<id>.uses` in `deploy.yml` or in any workflow that can request a
  token, and branch protection makes the `ci-ok` check required on the
  branches the roles trust ([Who can deploy dev](#who-can-deploy-dev)).
  Step `oidc-claims` of the first deploy prints the real claims of an
  ordinary job (never the token), including whether `job_workflow_ref` is
  present, so the trust is checked against what GitHub actually issues.
  **Subject format.** The template sets `use_immutable_subject` to `false`:
  GitHub's immutable subjects (`repo:OWNER@OWNER-ID/REPO@REPO-ID:...`) are
  opt-in for repositories created before 15 July 2026, and opting in (or a
  rename or transfer that moves the repository to them) changes every
  subject, so every role then fails closed until the trust is updated. The
  plan roles are read-only and
  trust the branch ref. The apply roles additionally require their GitHub
  environment (`production` for prod, `development` for dev). Each apply
  role can write only resources with its environment's exact names
  (`infra/modules/names`; never a `<project>-<environment>-*` pattern, which
  for dev would also cover the legacy `phishai-dev-*` resources) or, for the
  user pool, guardrail (and its guardrail profile), HTTP API, its domain and
  its certificate (which have random ids), exactly the ids bootstrap is
  given for that environment; it never relies on tags for ownership,
  because Cognito, Bedrock and ACM authorize tag-on-create through their
  tagging action, so a role allowed to create tagged resources could also
  tag another application's. It can only create roles that carry its
  environment's boundary, can change only its own API host's records in the
  hosted zone, can update and tag (never create or delete) its own site
  branch, and can start and follow that branch's builds. Only prod's apply
  role may update the hosting app itself. Creating or deleting the pool,
  guardrail, API, domain, certificate or a site branch is an owner action.
  **Reads.** The account is shared with other projects, the plan
  role runs with no approval gate, and a data source plus an output would
  print whatever a role can read into the public deploy log, so no role
  has an AWS managed read policy (`ReadOnlyAccess` would read every service,
  including data plane reads such as `bedrock:Retrieve`). Each reads through
  one customer managed policy, `github-<project>-<environment>-read-stack`
  (`local.read_stack_policies` in `bootstrap/iam.tf`; managed because IAM
  caps a role's inline policies at 10,240 characters in total, a test checks
  both limits): the exact actions the AWS provider (v6.73) calls to
  refresh each resource type and data source in `infra/*.tf`, each on its
  environment's own resources (table, audio bucket configuration but no
  objects, function, function role and boundary, log groups, alarms, topic,
  hosted zone, its site branch and, for prod, the hosting app, and by id the
  user pool, guardrail, HTTP API, domain and certificate). Four reads have no
  resource-level permissions and are allowed on `*`; none returns data:
  `bedrock:GetModelInvocationLoggingConfiguration`, `iam:ListPolicies`
  (policy names), `logs:DescribeLogGroups` (log group names and settings)
  and `route53:ListHostedZones` (zone names). The only data the roles can
  read is their environment's state objects and its own function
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
  AccessDenied. Before an environment's `stack_resources` entry is set its
  roles cannot read the pinned resources either, so its deploy fails closed
  until bootstrap is re-applied. `tests/bootstrap.tftest.hcl` checks that no
  role names another environment's resources or the legacy ones.
  **Nothing account wide.** No role holds a write that IAM cannot scope to a
  resource, except three permission-only log delivery actions (below);
  `no_deploy_role_holds_an_unscopable_write` in `tests/bootstrap.tftest.hcl`
  pins the allowlist. HTTP API access logging needs the log group to have a
  CloudWatch Logs resource policy for `delivery.logs.amazonaws.com`, which
  AWS creates at the first stage update when the caller holds
  `logs:PutResourcePolicy`
  ([Logs sent to CloudWatch Logs](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/AWS-logs-infrastructure-CWL.html)).
  That action cannot be scoped and a resource policy is account wide (one
  role could replace another project's), so bootstrap creates the policy per
  environment, in the documented shape and naming only that environment's
  access log group, and every apply role is denied `PutResourcePolicy` and
  `DeleteResourcePolicy`. AWS still requires `logs:CreateLogDelivery` ("you
  only need the `logs:CreateLogDelivery` permission" once the policy
  exists) and lists Get, Update, Delete and List log delivery and
  `DescribeResourcePolicies` for HTTP API logging
  ([HTTP API logging](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-logging.html)).
  The apply roles keep those: the log delivery ones are permission-only, "not
  directly invocable through any API operation"
  ([Service Authorization Reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazoncloudwatchlogs.html)),
  so a role exercises them only through API Gateway on its own API's stage.
  Residual: such a stage could be pointed at another log group whose
  resource policy admits the delivery service (the account has none today),
  which would write this API's access logs there.
- **Invocation logging guard.** Pasted analyzer content must never be logged,
  so every plan and apply job refuses to run while Bedrock model invocation
  logging is configured in the region.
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

`environment` comes from `environments/<env>.tfvars`. The other required
values are never committed: `alert_email` (`TF_VAR_alert_email`; the deploy
reads the `ALERT_EMAIL` secret), `amplify_app_id` (the `AMPLIFY_APP_ID`
repository variable), `release_commit` (the deploy passes `github.sha`) and,
for an environment with basic auth, `site_basic_auth_password`. Other
`*.tfvars` files are git-ignored for the same reason. The defaults are
prod's values; `environments/dev.tfvars` lowers them for dev.

| Variable | Default | Notes |
|---|---|---|
| `environment` | none (required) | A key of `environments.json` (`dev`, `prod`). Selects the names, API host, site branch and hosting role. |
| `alert_email` | none (required) | The environment's alarm emails. Confirm the SNS subscription email after the first apply. |
| `project` | `phishai` | Resource names are `<project>-<environment>...`. Must match bootstrap. |
| `region` | `us-east-1` | |
| `domain_name` | `phishai.co` | Existing public hosted zone; the API is served at `<apiHost>.<domain_name>`. |
| `site_origins` | `null` | CORS on the API and the audio bucket. `null` means the environment's site origins (`environments.json`) and `http://localhost:5173`. Exact origins only. |
| `model_id` | `global.anthropic.claude-haiku-4-5-20251001-v1:0` | Must be a `global.` inference profile. Claude Haiku 4.5: this account cannot invoke the Claude 5 family, and Haiku 4.5 supports Converse structured output (`outputConfig.textFormat` JSON schema). |
| `guardrail_profile_id` | `us.guardrail.v1:0` | Cross-Region guardrail profile of the Standard tier guardrail; must be one available in `region` ([list](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-cross-region-support.html)). |
| `guardrail_profile_destination_regions` | `us-east-1`, `us-east-2`, `us-west-2` | That profile's destination Regions for `region`, as AWS lists them; must include `region`. |
| `polly_voice_id`, `polly_engine` | `Ruth`, `generative` | |
| `user_daily_quota` | `20` (dev `10`) | `model` calls per learner per day. |
| `global_daily_quota` | `30` (dev `15`) | `model` calls across all learners per day; the ceiling on Bedrock spend. At least `user_daily_quota`. |
| `user_daily_audio_quota` | `3` (dev `2`) | `audio` syntheses per learner per day (a cached clip is free). |
| `global_daily_audio_quota` | `5` (dev `3`) | `audio` syntheses across all learners per day; the ceiling on Polly spend. At least `user_daily_audio_quota`. |
| `lambda_reserved_concurrency` | `80` (dev `40`) | Shared by every route. Must exceed twice `global_daily_quota` plus `global_daily_audio_quota` (calls started before UTC midnight overlap the next day's), so slow paid calls can never hold every slot. Reserving costs nothing; the account needs both environments' reservations plus 100 unreserved (the account limit is 400). |
| `api_throttling_burst_limit`, `api_throttling_rate_limit` | `10`, `5` (dev `5`, `2`) | Each signed-in route, and the stage default. |
| `demo_throttling_burst_limit`, `demo_throttling_rate_limit` | `10`, `5` (dev `5`, `2`) | Each public demo route. |
| `log_level`, `log_retention_days` | `INFO`, `30` (dev `14`) | |
| `lambda_zip_path`, `openapi_spec_path` | `../backend/dist/lambda.zip`, `../api/openapi.yaml` | Relative to `infra/`. |
| `amplify_app_id` | none (required) | The existing hosting app; account specific, so the deploy passes the `AMPLIFY_APP_ID` repository variable. |
| `amplify_app_name`, `amplify_app_repository` | `PhishAI`, `https://github.com/AmiyaI/PhishAI` | Must equal the live app's values, so prod's adoption of the app changes nothing else. |
| `frontend_app_root` | `frontend` | Monorepo app root; must equal `appRoot` in `amplify.yml`. |
| `release_commit` | none (required) | Full commit id this apply releases; the deploy passes `github.sha`, a local apply `$(git rev-parse HEAD)`. Written to the environment's branch as `PHISHAI_RELEASE_COMMIT`; the site build (`amplify.yml`) fails for any other commit. |
| `site_basic_auth_enabled` | `true` (prod `false`) | Amplify branch basic auth on the environment's site. |
| `site_basic_auth_username` | `preview` | |
| `site_basic_auth_password` | `null` | Sensitive. Required, 16 characters or more, while basic auth is on. |
| `import_existing_hosting` | `true` | Adopt the live app (prod) and an existing branch with import blocks. Only the tests set `false` (a mocked provider cannot import). |

Bootstrap takes `github_repository` (`owner/name`), `github_repository_id`
(its numeric id), `amplify_app_id` and `alert_email` (the budget's), all
required, and optionally `environments` (the environments it provisions,
`["dev"]` until prod's cutover), `stack_resources` (a map from a
provisioned environment to that environment's `apply_role_scope` output; an
environment without an entry has not been applied yet), `model_id` (the
model the function boundary admits; must equal the stack's `model_id`),
`monthly_budget_usd` (`10`),
`github_deploy_workflow` (`.github/workflows/deploy.yml`), `project`,
`region` and `domain_name`. Each environment's branches and GitHub
environment come from `environments.json`.

## Bootstrap (once, by the owner)

Run with administrator credentials for the account. Bootstrap's own state
starts local because the bucket it stores state in does not exist yet. The
steps of [First deploy of dev](#first-deploy-of-dev) have them as commands,
in this order; in short:

1. **Before any role exists:** branch protection on `dev` and `main` and the
   `development` environment (`dev` only), see
   [Who can deploy dev](#who-can-deploy-dev).
2. `terraform apply` in `infra/bootstrap` with a local backend
   (`backend_override.tf`, git-ignored), then `terraform init -migrate-state`
   into the bucket it created (`backend/bootstrap.s3.tfbackend`). Bootstrap
   provisions only the environments in its variable `environments`
   (default `["dev"]`): until prod's cutover no prod role, policy or
   boundary exists.
3. Set the repository's OIDC subject claim template from the output
   `github_oidc_subject_claim_keys`, with `use_immutable_subject` false.
   This changes the `sub` claim of every workflow in the repository; only
   `deploy.yml` and `oidc-claims.yml` (which no role trusts) request a
   token. Then compare real claims with the trust (step `oidc-claims`).
4. **Secrets:** `ALERT_EMAIL`, and `SITE_BASIC_AUTH_PASSWORD_DEV` (dev's
   preview password), through stdin. Secrets alone arm nothing.
5. The owner's first apply of the environment, then bootstrap re-applied
   to pin its apply role (below).
6. **Variables, last:** from the output `github_repository_variables`:
   `TF_STATE_BUCKET`, `AMPLIFY_APP_ID`, and per environment
   `AWS_PLAN_ROLE_ARN_<ENV>` and `AWS_APPLY_ROLE_ARN_<ENV>`. These arm the
   deploy: a missing role variable stops it at its first job, so before them
   no push can run a plan or an apply, let alone an unpinned one.

The trust policies already require `deploy.yml` on the environment's branch;
the environments' branch rules are a second, independent layer.

After each environment's first apply, bootstrap is re-applied with that
environment's `apply_role_scope` added to `stack_resources` (step
`bootstrap-pin-dev`), by
`infra/bootstrap/scripts/merge-stack-resources.sh <environment>`, which
merges that entry into the local, git-ignored
`infra/bootstrap/stack-resources.auto.tfvars.json` and keeps every other
environment's (overwriting the file would drop prod's pinned permissions).
Each entry can be read again with `terraform output -json apply_role_scope`
in that environment's state.

In the AWS account, make sure the Anthropic model is enabled for Bedrock in
the region and that model invocation logging is **off**:

```sh
aws bedrock get-model-invocation-logging-configuration --region us-east-1 --query loggingConfig --output json
# Must print null (no loggingConfig). The deploy fails otherwise.
```

## First deploy of dev

dev can be deployed and used before prod has ever been applied, and its
deploy changes nothing the production site (branch `main`, `<domain>` and
`www`) depends on: dev creates only `phishai-dev-*` resources, the
`api-dev.<domain>` records and the `dev` branch, and never touches the app's
settings or `main` (`tests/environments.tftest.hcl`). The steps below are the
same, in the same order, as the machine readable checklist
[`runbooks/dev-first-deploy.yml`](runbooks/dev-first-deploy.yml)
(`.github/scripts/test_environments.py` keeps the two equal, and
`test_runbook.py` checks that every step starts at the repository root and
never leaves it, that every directory and file it names exists, the order
below and that no step prints a secret). Run them in one bash shell from the
repository root of a checkout of `origin/dev`, with administrator
credentials and a `gh` login that administers the repository. Every step
can be run again: a re-run finds what the first run made (bootstrap's state
in the bucket, the branch rule, the password file, the pin) and changes
nothing; `first-dev-build` and `oidc-claims` then start another harmless
run and `verify-tokens` another short lived test user.

The order is what keeps the account safe while it is half set up: the
branches and the `development` environment are protected before any role
exists, bootstrap creates no prod role, the real token claims are compared
with the trust before anything relies on it, and the repository variables
that arm the deploy are set only after the owner's first apply and the pin,
so no push can run an apply with half its permissions. Production is
snapshotted first (`infra/runbooks/prod-snapshot.sh`: the app's full
settings without credentials, `main`, the domain association, `main`'s last
job, and for the apex and `www` the status, headers and a hash of the home
page) and compared after the first apply, right after the first build (the
step that could change it) and at the end.

1. `prerequisites` Tools, credentials and the commit to deploy. Expect: An administrator ARN, one app id in APP_ID, HEAD at origin/dev, PHISHAI_REPO the repository root.

```sh
terraform version | head -1        # Terraform v1.17.x
aws sts get-caller-identity --query Arn --output text
gh auth status
jq --version && uv --version && shasum --version
git fetch origin && git checkout --detach origin/dev
export PHISHAI_REPO="$(git rev-parse --show-toplevel)"
export REPO=AmiyaI/PhishAI
export APP_ID=$(aws amplify list-apps --query "apps[?repository=='https://github.com/$REPO'].appId" --output text)
export DEV_URL="https://dev.$APP_ID.amplifyapp.com"
export PREVIEW_PASSWORD_FILE="$HOME/.config/phishai/dev-preview-password"
read -rsp 'Alert email: ' TF_VAR_alert_email && export TF_VAR_alert_email && echo
```

2. `baseline-prod` Record the production site before anything changes. Expect: app.json: the /<*> 404-200 rule, customHeaders "", no environment variables, basic auth and automatic branch creation off. main.json: enableAutoBuild true, no environment variables. domain.json: AVAILABLE, the apex verified false and www verified true (note both; dev-subdomain must not change them). phishai.co and www: HTTP/2 200, no content-security-policy or x-robots-tag, a body-sha256.

```sh
cd "$PHISHAI_REPO"
# Taken once: a re-run keeps the first baseline.
if [ -e ~/phishai-baseline ]; then echo "baseline kept: ~/phishai-baseline"; else infra/runbooks/prod-snapshot.sh ~/phishai-baseline; fi
cat ~/phishai-baseline/*
```

3. `bedrock-logging-off` Bedrock model invocation logging is off. Expect: null (no loggingConfig), exactly what the deploy checks. It refuses to run otherwise.

```sh
cd "$PHISHAI_REPO"
aws bedrock get-model-invocation-logging-configuration --region us-east-1 --query loggingConfig --output json
```

4. `branch-protection` Protect dev and main before anything can deploy. Expect: For dev and for main, checks [{"context":"ci-ok","app_id":15368}] (GitHub Actions), approvals 0, admins true, force_pushes false, deletions false.

```sh
cd "$PHISHAI_REPO"
# Pull request and the ci-ok check required, for administrators too; no
# force push, no deletion. No approving review: one owner merges their
# own pull requests (infra/README.md, Who can deploy dev). Without
# app_id GitHub binds ci-ok to the app that last reported it (GitHub
# Actions), so a status posted through the API cannot stand in for it.
for branch in dev main; do
gh api -X PUT "repos/$REPO/branches/$branch/protection" --input - <<'JSON'
{"required_status_checks": {"strict": false, "checks": [{"context": "ci-ok"}]}, "enforce_admins": true, "required_pull_request_reviews": {"required_approving_review_count": 0, "dismiss_stale_reviews": false, "require_code_owner_reviews": false}, "restrictions": null, "allow_force_pushes": false, "allow_deletions": false}
JSON
done
for branch in dev main; do gh api "repos/$REPO/branches/$branch/protection" --jq "{branch: \"$branch\", checks: .required_status_checks.checks, approvals: .required_pull_request_reviews.required_approving_review_count, admins: .enforce_admins.enabled, force_pushes: .allow_force_pushes.enabled, deletions: .allow_deletions.enabled}"; done
```

5. `github-environment-development` GitHub environment development, deployable from dev only. Expect: ["branch:dev"]: dev is the only deployment branch of development. (production, main only with required reviewers, is created at the cutover, before prod has any role.)

```sh
cd "$PHISHAI_REPO"
gh api -X PUT "repos/$REPO/environments/development" --input - <<'JSON'
{"deployment_branch_policy": {"protected_branches": false, "custom_branch_policies": true}}
JSON
gh api "repos/$REPO/environments/development/deployment-branch-policies" --jq '.branch_policies[] | select(.type == "branch" and .name == "dev") | .name' | grep -qx dev \
  || gh api -X POST "repos/$REPO/environments/development/deployment-branch-policies" -f name=dev -f type=branch
gh api "repos/$REPO/environments/development/deployment-branch-policies" --jq '[.branch_policies[] | "\(.type):\(.name)"]'
```

6. `bootstrap-apply` Bootstrap (state bucket, OIDC provider, budget, dev's deploy roles). Expect: Creates the state bucket, the OIDC provider, the budget phishai-monthly and, for dev only, a plan role, an apply role, a read policy, a function boundary and the log resource policy phishai-dev-api-access-log-delivery. Nothing named prod. No stack_resources yet. Prints the state bucket.

```sh
cd "$PHISHAI_REPO"
export TF_VAR_github_repository=$REPO
export TF_VAR_github_repository_id=$(gh api "repos/$REPO" --jq .id)
export TF_VAR_amplify_app_id=$APP_ID
export STATE_BUCKET="phishai-tfstate-$(aws sts get-caller-identity --query Account --output text)"
if aws s3api head-object --bucket "$STATE_BUCKET" --key phishai/bootstrap/terraform.tfstate >/dev/null 2>&1; then
  # A re-run after bootstrap-migrate-state: the state is in the bucket, never local again.
  rm -f infra/bootstrap/backend_override.tf
  terraform -chdir=infra/bootstrap init -reconfigure -backend-config=backend/bootstrap.s3.tfbackend -backend-config="bucket=$STATE_BUCKET"
else
  printf 'terraform {\n  backend "local" {}\n}\n' > infra/bootstrap/backend_override.tf
  terraform -chdir=infra/bootstrap init
fi
terraform -chdir=infra/bootstrap apply
terraform -chdir=infra/bootstrap output -raw state_bucket | grep -qx "$STATE_BUCKET" && echo "state bucket $STATE_BUCKET"
```

7. `bootstrap-migrate-state` Move bootstrap's state into the bucket. Expect: Terraform copies the state to the s3 backend (answer yes), the object's size is printed and only then the local copies are removed. A re-run reports nothing to migrate.

```sh
cd "$PHISHAI_REPO"
rm -f infra/bootstrap/backend_override.tf
terraform -chdir=infra/bootstrap init -migrate-state -backend-config=backend/bootstrap.s3.tfbackend -backend-config="bucket=$STATE_BUCKET"
aws s3api head-object --bucket "$STATE_BUCKET" --key phishai/bootstrap/terraform.tfstate --query ContentLength --output text \
  && rm -f infra/bootstrap/terraform.tfstate infra/bootstrap/terraform.tfstate.backup
```

8. `oidc-subject-template` Make the OIDC subject carry what the trust policies check. Expect: {"use_default":false,"use_immutable_subject":false,"include_claim_keys":["repo","repository_id","context","workflow_ref"]}

```sh
cd "$PHISHAI_REPO"
terraform -chdir=infra/bootstrap output -json github_oidc_subject_claim_keys \
  | jq '{use_default: false, use_immutable_subject: false, include_claim_keys: .}' \
  | gh api -X PUT "repos/$REPO/actions/oidc/customization/sub" --input -
gh api "repos/$REPO/actions/oidc/customization/sub" --jq '{use_default, use_immutable_subject, include_claim_keys}'
```

9. `oidc-claims` Compare real token claims with the trust policies (claims only, never a token). Expect: subjects match the trust policies' format. The roles expect the same two subjects with .github/workflows/deploy.yml in place of oidc-claims.yml (infra/bootstrap/iam.tf). Note whether job_workflow_ref appears for these ordinary jobs (infra/README.md, Deploy roles). If gh workflow run answers 404, the workflow has not run on dev yet; it runs once when it lands there.

```sh
cd "$PHISHAI_REPO"
before=$(date -u +%Y-%m-%dT%H:%M:%SZ)
gh workflow run oidc-claims.yml --repo "$REPO" --ref dev
RUN=""; for _ in $(seq 1 24); do RUN=$(gh run list --repo "$REPO" --workflow oidc-claims.yml --branch dev --event workflow_dispatch --limit 5 --json databaseId,createdAt --jq "[.[] | select(.createdAt >= \"$before\")][0].databaseId // empty"); [ -n "$RUN" ] && break; sleep 5; done
gh run watch "$RUN" --repo "$REPO" --exit-status >/dev/null
gh run view "$RUN" --repo "$REPO" --log | grep -oE '"(sub|workflow_ref|job_workflow_ref|environment)": "[^"]*"'
ID=$(gh api "repos/$REPO" --jq .id); W="$REPO/.github/workflows/oidc-claims.yml@refs/heads/dev"
expected=$(printf '%s\n' "repo:$REPO:repository_id:$ID:ref:refs/heads/dev:workflow_ref:$W" "repo:$REPO:repository_id:$ID:environment:development:workflow_ref:$W" | sort)
actual=$(gh run view "$RUN" --repo "$REPO" --log | grep -oE '"sub": "[^"]*"' | sed -E 's/"sub": "(.*)"/\1/' | sort)
[ "$actual" = "$expected" ] && echo "subjects match the trust policies' format" || printf 'SUBJECT MISMATCH, do not continue: the trust would reject the deploy.\nexpected:\n%s\nactual:\n%s\n' "$expected" "$actual"
```

10. `github-secrets` Repository secrets (alert email, dev preview password). Expect: ALERT_EMAIL and SITE_BASIC_AUTH_PASSWORD_DEV are listed (names only); the password file exists with mode -rw-------. Secrets arm nothing on their own.

```sh
cd "$PHISHAI_REPO"
mkdir -p -m 700 "$(dirname "$PREVIEW_PASSWORD_FILE")"
# Generated once, straight into the file, never printed; a re-run keeps it.
[ -s "$PREVIEW_PASSWORD_FILE" ] || (umask 077 && openssl rand -base64 30 | tr -d '/+=\n' | cut -c1-24 | tr -d '\n' > "$PREVIEW_PASSWORD_FILE")
chmod 600 "$PREVIEW_PASSWORD_FILE"
echo "The dev preview password (user preview) is in $PREVIEW_PASSWORD_FILE; copy it into your password manager from there."
gh secret set SITE_BASIC_AUTH_PASSWORD_DEV --repo "$REPO" < "$PREVIEW_PASSWORD_FILE"
printf '%s' "$TF_VAR_alert_email" | gh secret set ALERT_EMAIL --repo "$REPO"
gh secret list --repo "$REPO"
```

11. `dev-first-apply` First apply of dev with owner credentials. Expect: Only creates (no update, no delete, no import), all named phishai-dev-* or api-dev.<domain>, plus aws_amplify_branch.site for branch dev. The jq check prints true. production unchanged.

```sh
cd "$PHISHAI_REPO"
(cd backend && ./scripts/build_lambda.sh)
export TF_VAR_amplify_app_id=$APP_ID TF_VAR_release_commit=$(git rev-parse HEAD)
export TF_VAR_site_basic_auth_password="$(cat "$PREVIEW_PASSWORD_FILE")"
terraform -chdir=infra init -reconfigure -backend-config=backend/dev.s3.tfbackend -backend-config="bucket=$STATE_BUCKET"
terraform -chdir=infra plan -var-file=environments/dev.tfvars -out=dev.tfplan
terraform -chdir=infra show -json dev.tfplan | jq -r '.resource_changes[] | select(.change.actions != ["no-op"]) | "\(.change.actions | join(",")) \(.address)"'
# Must print true: no app level change and no branch but dev.
terraform -chdir=infra show -json dev.tfplan | jq '[.resource_changes[] | select(.type == "aws_amplify_app" or (.type == "aws_amplify_branch" and .change.after.branch_name != "dev"))] | length == 0'
terraform -chdir=infra apply dev.tfplan
infra/runbooks/prod-snapshot.sh ~/phishai-after-dev-first-apply
diff -r ~/phishai-baseline ~/phishai-after-dev-first-apply && echo "production unchanged" || echo "PRODUCTION CHANGED: stop here and follow infra/README.md, Rollback"
```

12. `confirm-sns` Confirm the dev alarm subscription. Expect: The subscription of phishai-dev-alerts shows as confirmed (aws sns list-subscriptions-by-topic).

```sh
cd "$PHISHAI_REPO"
echo "Open the 'AWS Notification - Subscription Confirmation' email for phishai-dev-alerts and confirm it."
```

13. `bootstrap-pin-dev` Re-apply bootstrap to pin the dev apply role to what the first apply created. Expect: stack_resources now pins: dev. The apply adds github-phishai-dev-apply-stack-resources and attaches it to the dev apply role, and the dev read policy gains the pinned reads. Nothing else changes; a re-run plans no change.

```sh
cd "$PHISHAI_REPO"
terraform -chdir=infra init -reconfigure -backend-config=backend/dev.s3.tfbackend -backend-config="bucket=$STATE_BUCKET" >/dev/null
# Merges dev's entry into the git-ignored stack-resources.auto.tfvars.json, keeping every other environment's.
terraform -chdir=infra output -json apply_role_scope | infra/bootstrap/scripts/merge-stack-resources.sh dev
terraform -chdir=infra/bootstrap apply
```

14. `github-variables` Repository variables for dev, which arm its deploy (prod's stay unset until its cutover). Expect: TF_STATE_BUCKET, AMPLIFY_APP_ID, AWS_PLAN_ROLE_ARN_DEV and AWS_APPLY_ROLE_ARN_DEV are set; no AWS_*_ROLE_ARN_PROD.

```sh
cd "$PHISHAI_REPO"
# Last of the setup: from here a push to dev deploys. Not the *_PROD role
# variables (bootstrap has no prod role before the cutover anyway):
# without them a push to main stops at the deploy's first job
# (infra/README.md, First deploy of prod).
terraform -chdir=infra/bootstrap output -json github_repository_variables \
  | jq -r 'to_entries[] | select(.key | endswith("_PROD") | not) | "\(.key)\t\(.value)"' \
  | while IFS=$'\t' read -r name value; do gh variable set "$name" --repo "$REPO" --body "$value"; done
gh variable list --repo "$REPO"
```

15. `first-dev-build` First build of the dev site, through the deploy workflow. Expect: Select environment picks dev/development, the plan shows only the dev branch's update (PHISHAI_RELEASE_COMMIT) or nothing, the apply passes the reviewed plan check, and the Amplify job of branch dev ends SUCCEED. If the workflow cannot run yet, start the build by hand with aws amplify start-job --app-id "$APP_ID" --branch-name dev --job-type RELEASE.

```sh
cd "$PHISHAI_REPO"
before=$(date -u +%Y-%m-%dT%H:%M:%SZ)
gh workflow run deploy.yml --repo "$REPO" --ref dev
# The run this dispatch started, not the failed one from the merge.
RUN=""; for _ in $(seq 1 24); do RUN=$(gh run list --repo "$REPO" --workflow deploy.yml --branch dev --event workflow_dispatch --limit 5 --json databaseId,createdAt --jq "[.[] | select(.createdAt >= \"$before\")][0].databaseId // empty"); [ -n "$RUN" ] && break; sleep 5; done
gh run watch "$RUN" --repo "$REPO" --exit-status
```

16. `verify-prod-after-first-build` Production is unchanged right after the first dev build. Expect: production unchanged. This is the step that would show dev's build reaching phishai.co (assumptions A4 and A2): a content-security-policy or x-robots-tag on phishai.co or www, another status, another body-sha256, or any change in app.json, main.json or domain.json. Any difference, roll back before anything else.

```sh
cd "$PHISHAI_REPO"
infra/runbooks/prod-snapshot.sh ~/phishai-after-first-dev-build
diff -r ~/phishai-baseline ~/phishai-after-first-dev-build && echo "production unchanged" || echo "PRODUCTION CHANGED: roll back now, infra/README.md, Rollback"
```

17. `verify-api` The dev API answers a public demo route, with CORS for the dev site only. Expect: 200; access-control-allow-origin equal to DEV_URL; 0 for the production origin.

```sh
cd "$PHISHAI_REPO"
curl -sS -o /dev/null -w '%{http_code}\n' https://api-dev.phishai.co/v1/demo/scenarios
curl -sS -o /dev/null -D - -H "Origin: $DEV_URL" https://api-dev.phishai.co/v1/demo/scenarios | grep -i '^access-control-allow-origin'
curl -sS -o /dev/null -D - -H "Origin: https://phishai.co" https://api-dev.phishai.co/v1/demo/scenarios | grep -ic '^access-control-allow-origin' || true
```

18. `verify-site` The dev site loads, behind basic auth. Expect: 401 without credentials; 1 with them. On a phone, the browser asks for the user name (preview) and password once.

```sh
cd "$PHISHAI_REPO"
curl -sS -o /dev/null -w '%{http_code}\n' "$DEV_URL/"
curl -sS -u "preview:$(cat "$PREVIEW_PASSWORD_FILE")" "$DEV_URL/" | grep -c '<div id="root"></div>'
```

19. `verify-audio` A demo call recording is served as audio. Expect: 200 audio/mpeg (not text/html).

```sh
cd "$PHISHAI_REPO"
curl -sS -u "preview:$(cat "$PREVIEW_PASSWORD_FILE")" -o /dev/null -w '%{http_code} %{content_type}\n' "$DEV_URL/voiceovers/demo-voice-01.mp3"
```

20. `verify-headers` Security headers, dev's API in the policy, and noindex. Expect: All eight headers; content-security-policy has connect-src https://api-dev.phishai.co https://cognito-idp.us-east-1.amazonaws.com; x-robots-tag is noindex, nofollow. If connect-src names api.phishai.co instead, Amplify read customHttp.yml before the build (infra/README.md, Hosting, assumption A3).

```sh
cd "$PHISHAI_REPO"
curl -sS -u "preview:$(cat "$PREVIEW_PASSWORD_FILE")" -D - -o /dev/null "$DEV_URL/" \
  | grep -iE '^(content-security-policy|strict-transport-security|x-content-type-options|x-frame-options|referrer-policy|permissions-policy|cross-origin-opener-policy|x-robots-tag):'
```

21. `verify-deep-link` A deep link loads the app. Expect: 200 text/html.

```sh
cd "$PHISHAI_REPO"
curl -sS -u "preview:$(cat "$PREVIEW_PASSWORD_FILE")" -o /dev/null -w '%{http_code} %{content_type}\n' "$DEV_URL/app/progress"
```

22. `verify-tokens` The API rejects an ID token and accepts an access token. Expect: id token: 403 (the authorizer's insufficient scope answer; any 200 is a failure). access token: 200.

```sh
cd "$PHISHAI_REPO"
POOL=$(terraform -chdir=infra output -raw user_pool_id); CLIENT=$(terraform -chdir=infra output -raw user_pool_client_id)
TEST_USER="dev-check+$(date +%s)@example.com"; TEST_PW="Aa1!$(openssl rand -hex 12)"
aws cognito-idp admin-create-user --user-pool-id "$POOL" --username "$TEST_USER" --message-action SUPPRESS --user-attributes Name=email,Value="$TEST_USER" Name=email_verified,Value=true >/dev/null
aws cognito-idp admin-set-user-password --user-pool-id "$POOL" --username "$TEST_USER" --password "$TEST_PW" --permanent
# SRP sign in, as the site signs in (the client allows SRP only).
read -r ID_TOKEN ACCESS_TOKEN < <(POOL=$POOL CLIENT=$CLIENT TEST_USER=$TEST_USER TEST_PW=$TEST_PW uv run --no-project --with pycognito==2024.5.1 python -c 'import os; from pycognito import Cognito; u = Cognito(os.environ["POOL"], os.environ["CLIENT"], username=os.environ["TEST_USER"]); u.authenticate(password=os.environ["TEST_PW"]); print(u.id_token, u.access_token)')
curl -sS -o /dev/null -w 'id token: %{http_code}\n' -H "Authorization: Bearer $ID_TOKEN" https://api-dev.phishai.co/v1/me/progress
curl -sS -o /dev/null -w 'access token: %{http_code}\n' -H "Authorization: Bearer $ACCESS_TOKEN" https://api-dev.phishai.co/v1/me/progress
aws cognito-idp admin-delete-user --user-pool-id "$POOL" --username "$TEST_USER"
```

23. `verify-prod-unchanged` main and phishai.co are exactly as before. Expect: production unchanged. Any difference in app.json, main.json, domain.json, main's last job or phishai.co's and www's status, headers or content means the dev deploy touched production; stop and see infra/README.md, Rollback.

```sh
cd "$PHISHAI_REPO"
infra/runbooks/prod-snapshot.sh ~/phishai-after
diff -r ~/phishai-baseline ~/phishai-after && echo "production unchanged" || echo "PRODUCTION CHANGED: follow infra/README.md, Rollback"
```

24. `dev-subdomain` Optional, later - serve dev at dev.<domain> as well. Expect: https://dev.phishai.co serves the dev branch behind the same basic auth; the apex and www keep their domainStatus AVAILABLE and their verified values from the baseline; verify-prod-unchanged then differs only in domain.json's added dev entry.

```sh
cd "$PHISHAI_REPO"
echo "Only after every check above passes. Follow infra/README.md, The dev subdomain (it edits the phishai.co domain association, which production uses)."
```

What dev's first apply creates: the DynamoDB table `phishai-dev`, the bucket
`phishai-dev-audio-<account>` and its settings, the user pool `phishai-dev`
and client `phishai-dev-web`, the guardrail `phishai-dev` and a published
version, the function `phishai-dev-api`, its role (with the
`phishai-dev-lambda-boundary`) and log group, the HTTP API `phishai-dev` with
its routes, authorizer, stage, access log group `/aws/apigateway/phishai-dev-access`,
the certificate, custom domain, mapping and the two Route 53 records of
`api-dev.<domain>`, the topic `phishai-dev-alerts` and its email
subscription, the four `phishai-dev-*` alarms and the metric filter, and the
Amplify branch `dev`. What it does not touch: the Amplify app (its rewrite
rule, build spec, variables, basic auth, GitHub connection), the branch
`main`, the `<domain>` domain association, the apex and `www` records, the
`api.<domain>` names, anything named `phishai-prod-*`, the account budget,
and the legacy `phishai-dev-*` resources.

## First deploy of prod (the cutover, later)

prod's first apply adopts the live app and `main` (import blocks), so it is
the production cutover: it sets `main`'s build environment, turns off its
build on push and replaces the app's rewrite rule with the single page app
rule. `main` must already hold the monorepo layout with `amplify.yml` (a
promotion of `dev`).

Until the cutover, prod has no deploy role at all (bootstrap's
`environments` is `["dev"]`), so nothing can deploy it. Two things follow
from protecting `main` before then: a legacy fix to `main` from a branch
without `ci.yml` cannot get the required `ci-ok` check, and once `dev` is
promoted to `main` every automatic build of `main` fails at the release
guard (`PHISHAI_RELEASE_COMMIT` is unset on `main` until prod's first
apply). Both fail closed: phishai.co keeps serving its last deploy. So
promote only when the cutover follows, and ship no legacy hotfix in between.

The cutover, with owner credentials, in this order:

1. Create the `production` GitHub environment, deployable from `main`
   only, with required reviewers, **before** prod has any role (GitHub
   creates a missing environment on first use, without rules):

   ```sh
   gh api -X PUT "repos/$REPO/environments/production" --input - <<JSON
   {"reviewers": [{"type": "User", "id": $(gh api user --jq .id)}], "deployment_branch_policy": {"protected_branches": false, "custom_branch_policies": true}}
   JSON
   gh api "repos/$REPO/environments/production/deployment-branch-policies" --jq '.branch_policies[] | select(.type == "branch" and .name == "main") | .name' | grep -qx main \
     || gh api -X POST "repos/$REPO/environments/production/deployment-branch-policies" -f name=main -f type=branch
   gh api "repos/$REPO/environments/production" --jq '{reviewers: [.protection_rules[] | select(.type == "required_reviewers") | .reviewers[].reviewer.login], branches: .deployment_branch_policy}'
   ```

2. Add prod to bootstrap in a reviewed change (`environments` default
   `["dev", "prod"]`), then apply bootstrap: prod's roles, read policy,
   boundary and access log delivery policy appear, and nothing of dev
   changes.
3. Build the Lambda zip,
   `terraform -chdir=infra init -reconfigure -backend-config=backend/prod.s3.tfbackend -backend-config="bucket=$STATE_BUCKET"`,
   `terraform -chdir=infra plan -var-file=environments/prod.tfvars -out=prod.tfplan`
   (check it shows the app and `main` as imports with in place updates and
   no replacement), `terraform -chdir=infra apply prod.tfplan`.
4. Pin prod: `terraform -chdir=infra output -json apply_role_scope | infra/bootstrap/scripts/merge-stack-resources.sh prod`
   (dev's entry is kept), then apply bootstrap.
5. Only now set `AWS_PLAN_ROLE_ARN_PROD` and `AWS_APPLY_ROLE_ARN_PROD` from
   `github_repository_variables`; until both are set a push to `main` stops
   at the deploy's first job.
6. Start `main`'s build through the deploy (it waits for the production
   approval).

Until bootstrap is re-applied with prod's pin, a prod deploy from GitHub
fails closed with AccessDenied. Replacing any pinned resource later (for
example a new certificate after a domain change) is again an owner apply
followed by a pin and a bootstrap re-apply.

## Deploy

`.github/workflows/deploy.yml` deploys the environment whose git branch was
pushed: `dev` to dev, `main` to prod. It can also be started by hand (Actions,
deploy, Run workflow) on either branch; on any other ref it stops at its first
job. One workflow serves both, so the reviewed plan check, the invocation
logging guard and the release guard are written once:

1. **Select environment** (`config`) looks the branch up in
   `environments.json` and outputs the environment, its GitHub environment
   and its two role ARNs (`AWS_PLAN_ROLE_ARN_<ENV>`,
   `AWS_APPLY_ROLE_ARN_<ENV>`); a missing variable fails here, never falls
   back to another environment's role.
2. **Build** builds `backend/dist/lambda.zip` with
   `backend/scripts/build_lambda.sh`.
3. **Plan** assumes the environment's plan role and plans with
   `backend/<env>.s3.tfbackend` and `environments/<env>.tfvars`.
4. **Apply** runs in the environment's GitHub environment (`production`
   waits for approval), assumes its apply role, plans again, refuses to apply
   unless the change list is the one the plan job showed, applies, then
   builds and publishes the environment's site branch.

Concurrency is per branch (`deploy-<branch>`), never cancelling: a dev deploy
never waits for or cancels a prod one, and the newer commit of a branch
always deploys after the older one.

Amplify does not build a site branch on push (`enable_auto_build` is off on
both, `hosting.tf`). The apply job starts an Amplify build of the
environment's branch after the apply succeeds and fails unless it publishes,
so the site never goes live before the API, the function and the `VITE_*`
values it is built with (a replaced app client id, for example), and every
apply that changes those values is followed by a rebuild. A `RELEASE` job
builds
["the latest change from the specified branch"](https://docs.aws.amazon.com/amplify/latest/APIReference/API_StartJob.html),
not a commit the caller picks, so the apply also writes the commit it
released to the branch (`PHISHAI_RELEASE_COMMIT`, variable `release_commit`)
and the first build command in `amplify.yml` fails the build for any other
commit. If the branch moves on before the build starts, that build fails and
publishes nothing, and the newer commit's deploy, which the branch's
concurrency group always runs next, applies and publishes it. A commit whose
infrastructure was not applied, or whose production approval was refused, is
never published. Between the apply and the end of the build the previous
site talks to the new backend, so contract changes stay backward compatible
for one release (add before remove).

To run the same thing locally (owner credentials), for environment `ENV`:

```sh
(cd backend && ./scripts/build_lambda.sh)
cd infra
export TF_VAR_alert_email='you@example.com' TF_VAR_amplify_app_id=<app id> TF_VAR_release_commit=$(git rev-parse HEAD)
export TF_VAR_site_basic_auth_password=<dev preview password>   # dev only
terraform init -reconfigure \
  -backend-config=backend/$ENV.s3.tfbackend \
  -backend-config="bucket=$STATE_BUCKET"
terraform plan -var-file=environments/$ENV.tfvars -out=tfplan
terraform apply tfplan
aws amplify start-job --app-id "$TF_VAR_amplify_app_id" --branch-name "$(terraform output -raw site_branch_name)" --job-type RELEASE
```

The build publishes only if the branch is still at `$TF_VAR_release_commit`.
After an environment's first apply, confirm its SNS subscription email.

After deploying, check that a missing cached clip reads as 404 for the
function role (the backend fails the request on any other answer): request
audio for a voice scenario that has not been synthesized yet and confirm a
200 with an audio URL, not a 500.

## Hosting

The site is served by the existing Amplify Hosting app (`amplify_app_id`):
`<domain>` and `www.<domain>` from branch `main`, read on 2026-11-23 with
these app level settings: one rewrite (source `/<*>`, target `/index.html`,
type `404-200`), no app variables, no custom headers, app basic auth and
automatic branch creation off, and a saved build spec for the legacy layout
(`cd frontend`, `npm ci`, `npm run build`, artifacts `frontend/dist`). `main`'s
tree has no `amplify.yml`, so it builds with that saved spec; `main` still
builds on push until prod's first apply.

Each environment sets on **its own branch** (never on the app):

| Branch variable | Value |
|---|---|
| `AMPLIFY_MONOREPO_APP_ROOT` | `frontend` (equals `appRoot` in `amplify.yml`) |
| `VITE_API_URL` | `https://<apiHost>.<domain>` (output `api_url`) |
| `VITE_SITE_URL` | the environment's canonical site origin (output `site_url`) |
| `VITE_AUDIO_MEDIA_ORIGINS` | output `audio_media_origins`, space separated |
| `VITE_COGNITO_USER_POOL_ID`, `VITE_COGNITO_CLIENT_ID` | outputs `user_pool_id`, `user_pool_client_id` |
| `VITE_AWS_REGION` | output `region` |
| `VITE_ENVIRONMENT` | `dev` or `prod`, for a preview badge |
| `PHISHAI_ROBOTS_TAG` | `noindex, nofollow` for dev, `all` for prod (`environments.json`, `robotsTag`) |
| `PHISHAI_RELEASE_COMMIT` | `release_commit`, the one commit the build may publish |

Each branch also has build on push off, stage `DEVELOPMENT` or
`PRODUCTION`, framework `Web`, TTL 5, and no notifications, performance mode
or pull request previews (as the live `main`). Basic auth is on for dev and
off for prod.

prod also owns the app level settings (`aws_amplify_app.site`, adopted with
an `import` block): the app keeps its name and repository, no app variables,
app basic auth and automatic branch creation off, and one rewrite,
Amplify's documented single page app rule (Redirects for single page web
apps) with `avif` and `mp3` added: a `200` rewrite to `/index.html` for every
path without a static file extension. A `200` rewrite applies even where a
file exists, so every file type the site ships (including the demo's `.mp3`
call recordings) is in its exclusions, and a missing file answers 404.
`tests/security.tftest.hcl`, `frontend/scripts/spa-rewrite.test.ts` and an
end-to-end check of the built site keep the list complete. Until prod's first
apply the live `404-200` rule stays, which serves the new site too: a file
that exists is served as itself and any other path gets `index.html` with
200.

The app is never recreated: name and repository are kept, `description` and
`iam_service_role_arn` stay unset (clearing either is the only change that
makes the provider replace an Amplify app), `prevent_destroy` fails any plan
that would destroy it or a site branch, and no deploy role has
`amplify:CreateApp`, `DeleteApp`, `CreateBranch` or `DeleteBranch`.

Not managed here, and why:

- **Build spec.** `amplify.yml` at the repository root (monorepo format,
  `appRoot: frontend`, pnpm, Node 24) overrides the build settings saved on
  the app for every commit that has it. The saved spec stays for `main`'s
  legacy layout until cutover.
- **Security headers.** `customHttp.yml` sets them, including the
  Content-Security-Policy, with production's values. Amplify reads it from
  the commit it builds and cannot template it, so the build's second command
  (`infra/hosting/render-custom-http.sh`) rewrites the three environment
  specific lines from the branch variables above before anything is built:
  `connect-src` (`VITE_API_URL` and Cognito in `VITE_AWS_REGION`),
  `media-src` (S3 in `VITE_AWS_REGION`; the build also pins the exact bucket
  in a meta policy from `VITE_AUDIO_MEDIA_ORIGINS`) and `X-Robots-Tag`
  (`PHISHAI_ROBOTS_TAG`). It fails the build on a missing or malformed value
  and leaves the file unchanged for production's values
  (`.github/scripts/test_custom_http.py`).
- **GitHub connection and the domain association.** They work today, carry
  credentials or certificates Terraform does not need, and the association
  serves production; importing it into any root would let that root's
  apply change `<domain>` and `www`.

### What the Amplify docs confirm, and what the first deploy verifies

Read on 2026-11-23:
[build settings](https://docs.aws.amazon.com/amplify/latest/userguide/build-settings.html),
[monorepo build settings](https://docs.aws.amazon.com/amplify/latest/userguide/monorepo-configuration.html),
[environment variables](https://docs.aws.amazon.com/amplify/latest/userguide/environment-variables.html),
[setting environment variables](https://docs.aws.amazon.com/amplify/latest/userguide/setting-env-vars.html),
[custom headers](https://docs.aws.amazon.com/amplify/latest/userguide/custom-headers.html),
[setting custom headers](https://docs.aws.amazon.com/amplify/latest/userguide/setting-custom-headers.html),
[migrating custom headers](https://docs.aws.amazon.com/amplify/latest/userguide/migrate-custom-headers.html),
[monorepo custom headers](https://docs.aws.amazon.com/amplify/latest/userguide/monorepo-custom-headers.html),
[redirect examples](https://docs.aws.amazon.com/amplify/latest/userguide/redirect-rewrite-examples.html),
[custom domain in Route 53](https://docs.aws.amazon.com/amplify/latest/userguide/to-add-a-custom-domain-managed-by-amazon-route-53.html),
[managing subdomains](https://docs.aws.amazon.com/amplify/latest/userguide/to-manage-subdomains.html).

Confirmed by the docs:

- "Amplify applies the settings saved in the console to all of your branches
  unless it finds an `amplify.yml` file in your repository. When an
  `amplify.yml` file is present, its settings override any build settings
  saved in the Amplify console." So `dev` (with `amplify.yml`) builds the
  monorepo and `main` (without) keeps the saved legacy spec.
- Environment variables apply "across all branches" by default and can be
  overridden per branch ("Add variable override"), including
  `AMPLIFY_MONOREPO_APP_ROOT` ("For Branch, by default Amplify applies the
  environment variable to all branches"). appRoot "must ... have the same
  value as the `AMPLIFY_MONOREPO_APP_ROOT` environment variable".
- "Custom headers set in the `customHttp.yml` file and deployed in the app's
  root directory override custom headers defined in the Custom headers
  section", and take effect with "a new build from your Git repository that
  includes the new `customHttp.yml` file". A monorepo keeps it at the root of
  the repository.
- Adding a subdomain to an existing domain is an edit of that domain's
  configuration ("Domain configuration", "Add new").

Not stated by the docs, assumed, and checked at the first deploy (step ids
from the runbook):

| | Assumption | Verified by |
|---|---|---|
| A1 | Amplify decides between `amplify.yml` and the saved spec per build, from the commit being built (the docs say "in your repository"). | `first-dev-build` succeeds with the pnpm monorepo build; `verify-prod-after-first-build` shows no new `main` job. |
| A2 | A branch level `AMPLIFY_MONOREPO_APP_ROOT` is honoured for that branch and is invisible to other branches. | `first-dev-build`; `verify-prod-after-first-build` (main's variables stay `{}`). |
| A3 | Amplify reads `customHttp.yml` after the build's commands, so the rendered file is the one deployed. | `verify-headers`: `connect-src` names `api-dev.<domain>` and `X-Robots-Tag` is `noindex, nofollow`. If it shows production's values instead, the dev site fails closed (its API calls are blocked by the policy) and nothing is opened; the fix is a frontend change (both API origins in `connect-src`, plus a `<meta name="robots">` from `VITE_ENVIRONMENT`), not an app level setting. |
| A4 | Headers apply to the deployment of the branch that was built, never to other branches (the docs say to "redeploy any branch that you want the new custom headers to be applied to"). | `verify-prod-after-first-build`, right after the first build: `<domain>` and `www` still serve no `Content-Security-Policy` and no `X-Robots-Tag`, with the same status and home page hash, and the app's `customHeaders` are unchanged. Otherwise [Rollback](#rollback) at once. |
| A5 | The live `404-200` rule serves an existing file as itself and any missing path as `index.html` with 200 (the examples page shows the rule types but its definition page could not be read). | `verify-audio` (`audio/mpeg`) and `verify-deep-link` (`200 text/html`). |
| A6 | Every branch is served at `https://<branch>.<app id>.amplifyapp.com` (the app's default domain is `<app id>.amplifyapp.com`, read live). | `verify-site`. |
| A7 | Creating a branch with build on push off starts no build, and a `RELEASE` job of `dev` builds `dev`'s head. | `first-dev-build`; `aws amplify list-jobs --branch-name dev` shows only the deploy's job. |
| A8 | Branch basic auth (`base64(user:password)`) protects every path of the branch, including `.mp3` files, while app basic auth stays off. | `verify-site` (401 without credentials) and `verify-audio`. |
| A9 | Adding the `dev` prefix to the `<domain>` association keeps apex and `www` serving; whether Amplify re-issues its managed certificate for it is not documented. | Optional step `dev-subdomain`, with a backup, a check of the apex's and `www`'s status and `verified`, and a rollback. |

### The dev subdomain

Optional, by hand, only after every check of the first deploy passes. The
guaranteed address of dev is its Amplify branch URL; this adds
`https://dev.<domain>` (CORS already allows it). It edits the `<domain>`
domain association, which production uses, so it is an owner action with a
backup and a rollback:

The apex reports `verified: false` today while `www` is verified, and
whether the update re-verifies or re-issues the managed certificate is not
documented (A9), so the status and `verified` of both are recorded before
and checked after, and any move of the apex away from `AVAILABLE` or of a
`verified` value means roll back at once:

```sh
cd "$PHISHAI_REPO"
aws amplify get-domain-association --app-id "$APP_ID" --domain-name phishai.co --output json > ~/phishai-baseline/domain-full.json
jq '.domainAssociation.subDomains | map(.subDomainSetting)' ~/phishai-baseline/domain-full.json
# Expect exactly [{"branchName":"main"},{"prefix":"www","branchName":"main"}] (the apex has no prefix).
jq -S '.domainAssociation | {status: .domainStatus, verified: [.subDomains[] | {prefix: (.subDomainSetting.prefix // ""), verified}]}' ~/phishai-baseline/domain-full.json > ~/phishai-baseline/domain-verified.json
# The update replaces the whole list, so it repeats both existing entries unchanged:
aws amplify update-domain-association --app-id "$APP_ID" --domain-name phishai.co \
  --sub-domain-settings '[{"prefix":"","branchName":"main"},{"prefix":"www","branchName":"main"},{"prefix":"dev","branchName":"dev"}]'
# Wait for the association to settle (status AVAILABLE), then compare the apex and www with the record:
aws amplify get-domain-association --app-id "$APP_ID" --domain-name phishai.co --output json \
  | jq -S '.domainAssociation | {status: .domainStatus, verified: [.subDomains[] | select((.subDomainSetting.prefix // "") != "dev") | {prefix: (.subDomainSetting.prefix // ""), verified}]}' \
  | diff ~/phishai-baseline/domain-verified.json - && echo "apex and www unchanged" || echo "DOMAIN CHANGED: roll back now"
curl -sS -o /dev/null -w '%{http_code}\n' https://phishai.co/ https://www.phishai.co/ https://dev.phishai.co/
# Expect 200, 200, 401 (basic auth). Amplify creates the dev record in the zone itself.
# Rollback: the same update with only the first two entries.
```

### Rollback

dev can be removed without touching production: in `infra`, with dev's
backend, set `prevent_destroy = false` on the branch and the deletion
protections (see [Destroy](#destroy)) on a branch and
`terraform destroy -var-file=environments/dev.tfvars`.

If a production check ever differs (`dev-first-apply`,
`verify-prod-after-first-build` or `verify-prod-unchanged` prints
PRODUCTION CHANGED), restore production first, from the baseline taken
before anything changed, then find out why:

```sh
cd "$PHISHAI_REPO"
# 1. Stop dev's builds reaching anything: delete the dev branch (its
#    resources stay; the stack recreates nothing until the owner applies).
aws amplify delete-branch --app-id "$APP_ID" --branch-name dev
# 2. Reset the app level custom headers to the baseline (the live baseline is "").
aws amplify update-app --app-id "$APP_ID" --custom-headers "$(jq -r '.customHeaders // ""' ~/phishai-baseline/app.json)"
# (If the API refuses an empty value, clear them in the console: Hosting, Custom headers.)
# Any other app.json field that differs is restored the same way from the
# baseline, for example the rewrite rule:
#   aws amplify update-app --app-id "$APP_ID" --custom-rules "$(jq -c '.customRules' ~/phishai-baseline/app.json)"
# 3. Redeploy main's baseline commit. A RELEASE job builds main's head, so
#    use it only while main's head is still that commit; otherwise redeploy
#    the baseline job from the console (main, the job, Redeploy this version).
[ "$(gh api "repos/$REPO/commits/main" --jq .sha)" = "$(jq -r .commitId ~/phishai-baseline/main-last-job.json)" ] \
  && aws amplify start-job --app-id "$APP_ID" --branch-name main --job-type RELEASE --job-reason "rollback to the baseline" \
  || echo "main has moved on: redeploy job $(jq -r .jobId ~/phishai-baseline/main-last-job.json) from the console"
# 4. Prove it: once main's job has succeeded, production equals the baseline again.
infra/runbooks/prod-snapshot.sh ~/phishai-after-rollback
diff -r ~/phishai-baseline ~/phishai-after-rollback
```

The only expected difference after a rollback is `main-last-job.json` (a
new job of the same commit) and, in `main.json`, the job counters.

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

The workflow checks (`.github/scripts`, also run on `infra/` changes) check
the environment definitions, the deploy workflow's environment selection,
that no workflow that can request an OIDC token calls a reusable workflow,
the OIDC claims workflow, the first deploy runbook (directories, order,
secrets) and its two helper scripts, and the header rendering, from the
repository root:

```sh
uvx --exclude-newer 2026-11-23T14:00:00Z --with pyyaml==6.0.4 pytest@9.2.0 -p no:cacheprovider .github/scripts
```

Every checkov suppression is an inline `#checkov:skip=<id>:<reason>` on the
resource it applies to.

## Destroy

An environment is destroyed on its own, with its backend and variables file.
The table and the user pool have deletion protection, the site branch has
`prevent_destroy` and the audio bucket must be empty, so a destroy is
deliberate:

1. On a branch, set `deletion_protection_enabled = false` in `dynamodb.tf`,
   `deletion_protection = "INACTIVE"` in `cognito.tf` and remove
   `prevent_destroy` from `aws_amplify_branch.site` in `hosting.tf` (never
   from the app), and apply it to that environment.
2. Empty the audio bucket: `aws s3 rm "s3://$(terraform output -raw audio_bucket_name)" --recursive`.
3. `terraform destroy -var-file=environments/<env>.tfvars` (with the
   `TF_VAR_*` values set and a built `backend/dist/lambda.zip`, which the
   variable validation requires). For prod, first remove the app from the
   state (`terraform state rm 'aws_amplify_app.site[0]'`): the app serves
   other branches and is never destroyed.
4. Remove the environment's entry from bootstrap's `stack_resources` and
   re-apply bootstrap.
5. Bootstrap last, only if the account is being retired: remove
   `prevent_destroy` from the state bucket, empty all its object versions, then
   `terraform destroy` in `infra/bootstrap`.

## Legacy resources to remove after cutover

The previous stack (`infrastructure/`, deleted in this change) left these in
the account. They are not managed by this Terraform, and because every grant
names exact resource names (`modules/names`) the dev roles cannot change or
read them although their names start with `phishai-dev-`
(`tests/bootstrap.tftest.hcl`). Remove them by hand only after the new API is
live and the web app no longer calls the old one.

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
