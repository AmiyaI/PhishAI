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
| `infra/bootstrap/` | Run by the owner: the state bucket, the GitHub OIDC provider and the account budget (once), and for each provisioned environment (`dev` and `prod`) its deploy roles, function permissions boundary and API access log delivery policy. |
| `infra/runbooks/dev-first-deploy.yml` | The first deploy of dev as a machine readable checklist (the same steps as [First deploy of dev](#first-deploy-of-dev)). |
| `infra/runbooks/prod-snapshot.sh` | Records what the production site depends on (app and `main` settings without credentials, domain association, last job, apex and `www` status, headers and content hash) so the runbook can diff it against a baseline. |
| `infra/bootstrap/scripts/merge-stack-resources.sh` | Merges one environment's `apply_role_scope` into bootstrap's local `stack_resources` file, keeping every other environment's. |
| `infra/runbooks/prod-rollback.sh` | Restores production to the baseline (dev branch removed, app headers and rules, the served commit redeployed) and proves it with a snapshot. |
| `infra/runbooks/require-account.sh`, `s3-object-exists.sh`, `wait-for-run.sh` | The runbook's account and Region check, its S3 state check (404 is no, anything else an error) and its lookup of the run a step dispatched. |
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
| Paid call quotas per day (learner / all) | model 10 / 15, audio 2 / 3, pool 3 / 6 | model 20 / 30, audio 3 / 5, pool 6 / 12 |
| Reserved concurrency, route throttles | 50; burst 5, 2 per second | 100; burst 10, 5 per second |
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
| GitHub OIDC provider | account | `infra/bootstrap` (one, trusted by every role), or, if another project already registered it, that project (bootstrap only reads it: `github_oidc_provider = "existing"`) | owner |
| Monthly budget (`phishai-monthly`) | account | `infra/bootstrap` (one, account wide) | owner; no deploy role can read or change it |
| Bedrock model invocation logging | account setting, not managed | checked by every plan and apply job of every environment; must stay off | owner |
| Route 53 zone `<domain>` | existing, looked up | nobody (data source in each root) | each apply role only its own API host's records |
| Deploy roles, read and deny policies, function boundary | per provisioned environment | `infra/bootstrap` (`for_each` over the bootstrap variable `environments`, default `dev` and `prod`) | owner |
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
  (`frontend/scripts/spa-rewrite.test.ts` reads the rules from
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

**Changing the preview password is not verified by the deploy.** Amplify
returns the credentials transformed, so every dev plan shows
`basic_auth_credentials` as changed and the converge check excuses exactly
that difference ([Deploy](#deploy)). A new password that did not take effect
looks the same to it. After a deploy that changes
`SITE_BASIC_AUTH_PASSWORD_DEV`, check by hand that the new password opens
the site and the old one no longer does (passwords on stdin, never as
arguments):

```sh
. "$HOME/.config/phishai/runbook.env"
# The old password, if you kept it, in a file of its own (mode 600).
for pw_file in "$PREVIEW_PASSWORD_FILE" "$HOME/.config/phishai/dev-preview-password.old"; do
  [ -f "$pw_file" ] || continue
  code=$(printf 'user = "preview:%s"\n' "$(cat "$pw_file")" | curl -K - -sS -o /dev/null -w '%{http_code}' "$DEV_URL/")
  echo "$pw_file: $code"   # 200 for the new password, 401 for the old one
done
```

Then delete the old file.

The API is not behind basic auth: the site calls it from the browser. It is
protected exactly as prod's is, with dev's own resources: every signed in
route needs an access token of dev's user pool (the JWT authorizer with the
`aws.cognito.signin.user.admin` scope, so ID tokens are refused); the public
demo routes never call a model; every route has its own throttle (burst 5, 2
per second); paid calls are capped by dev's global daily quotas (15 model
calls, 3 syntheses, 6 pool items), which are the ceiling on dev's spend; the
function has 50 reserved slots; the guardrail and the six alarms are the same. CORS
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
  function throttles, API 5xx, failed model calls, failed invocations of
  the practice pool filler rule, and unverified pool items (descriptors not
  judged under the content rules in force, or without a recorded company or
  premise: the owner's free `--backfill` is due, below). The backend writes one
  `upstream model failure` record per failed Converse call (502 or 500,
  including a retired or inaccessible model); a log metric filter counts them
  in the `<project>/<environment>` namespace (`function-contract.json`,
  `logMetrics`) and the alarm fires on the first one; likewise one
  `pool items unverified` record per pool read that finds any. The
  topic accepts exactly its environment's six alarms, by ARN. A new alarm
  widens the apply role's alarm scope, which bootstrap grants by name, so
  bootstrap is re-applied before the change that adds one deploys. A health
  canary rule (`<project>-<environment>-health-canary`, `scheduler.tf`)
  invokes the function every minute with a free task, so the function error
  alarm has data on an idle API: it stays in ALARM while the function cannot
  start and treats a period with no data (the canary stopped) as breaching.
  The 5xx alarm keeps its state through idle periods. Both rules are granted
  to the deploy roles by name, like the alarms. When the error alarm's
  setting first changes, or an environment is first applied, it can report
  ALARM once until the canary's first run (docs/architecture.md,
  Monitoring, with the cost).
- **Rate and spend limits.** Each route has its own throttling bucket (demo
  and signed-in limits are separate variables), the function has reserved
  concurrency above twice the global paid call quotas (two UTC days overlap
  at midnight; so paid calls can never hold every slot), and the backend enforces daily quotas per kind, each with a
  per-learner and a global counter: `model` (scenario generation and message
  analysis; `USER_DAILY_QUOTA`, `GLOBAL_DAILY_QUOTA`) and `audio` (speech
  synthesis that actually runs; `USER_DAILY_AUDIO_QUOTA`,
  `GLOBAL_DAILY_AUDIO_QUOTA`) and `pool` (Bedrock generation of shared
  practice pool items; `USER_DAILY_POOL_QUOTA`, `GLOBAL_DAILY_POOL_QUOTA`).
  The account's monthly AWS Budget (bootstrap)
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
  token whose subject (`workflow_ref`) these roles accept. Each role
  therefore also requires the IAM condition key `job_workflow_ref`
  ([supported by AWS for GitHub tokens](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_iam-condition-keys.html),
  "Available keys for AWS OIDC federation") to equal the same
  `deploy.yml@refs/heads/<branch>`: in a job that runs its own workflow the
  two claims are equal (checked on real tokens, step `oidc-claims`), and in a
  job that calls a reusable workflow they differ, so IAM rejects it. GitHub
  documents `job_workflow_ref` only ["for jobs using a reusable
  workflow"](https://docs.github.com/en/actions/reference/security/oidc), so
  the claim being present in ordinary jobs is an observed behaviour, which
  `oidc-claims` re-checks. If GitHub ever stopped sending it, every deploy
  would fail closed with AccessDenied and nothing would be opened. It is the
  second layer behind the structural guard, which stays: `.github/scripts/check_workflows.py`
  fails CI on any `jobs.<id>.uses` in `deploy.yml` or in any workflow that
  can request a token, and branch protection makes the `ci-ok` check
  required on the branches the roles trust ([Who can deploy dev](#who-can-deploy-dev)).
  The condition changes the roles' trust policies, so it takes effect only
  when the owner re-applies bootstrap (`terraform -chdir=infra/bootstrap plan`,
  read the in place update of the four roles' `assume_role_policy`, then
  `apply`); afterwards dispatch a dev deploy (Actions, deploy, Run workflow on
  `dev`) and confirm its plan job assumes the role. If that fails with
  AccessDenied on `sts:AssumeRoleWithWebIdentity`, revert the change and
  re-apply.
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
  user pool, guardrail, HTTP API, domain and certificate). The reads of the
  sign-in trigger's function ([Social sign-in](#social-sign-in)) are beside it, in
  the plan role's own policy and in `apply-stack-resources`, for the same limits.
  Five reads have no
  resource-level permissions and are allowed on `*`; none returns data:
  `bedrock:GetModelInvocationLoggingConfiguration`, `iam:ListPolicies`
  (policy names), `logs:DescribeLogGroups` (log group names and settings),
  `route53:ListHostedZones` (zone names) and, once the environment is pinned,
  `cognito-idp:DescribeUserPoolDomain` (which pool a domain belongs to). The only data the roles can
  read is their environment's state objects and its own function
  (Terraform refreshes it with `GetFunction`, which returns its code
  location). A second policy, `deny-data-reads`, denies data plane reads
  everywhere else (S3 objects, DynamoDB items and streams, Secrets Manager,
  SSM parameters, KMS decrypt, Bedrock invoke, retrieve and guardrail,
  Polly, Lambda invoke and other functions' code and layers, log events and
  queries, Cognito users, SQS messages, Kinesis records, Athena results), so
  a broader policy attached later still cannot read them. KMS decrypt,
  re-encrypt and data key generation are denied by two conditional
  statements instead of the blanket one: Lambda reads and writes a
  function's environment variables with the caller's identity, so the roles
  may use a key only when the request comes through Lambda in the stack's
  Region (`kms:ViaService`) for their own function's environment (encryption
  context `aws:lambda:FunctionArn`); a blanket deny once left dev's function
  without the variables every deploy reported as applied
  (`function_environment_key_actions` in `bootstrap/iam.tf`,
  `docs/incidents.md`). No Allow is involved: the AWS managed `aws/lambda`
  key's policy grants that use to principals of the account. Bootstrap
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
| `AUDIO_BUCKET` | Audio bucket: learners' cached clips under `audio/` (expire after 30 days), pooled clips under `pool-audio/` (kept) |
| `MODEL_ID` | Global inference profile id (`model_id`) |
| `GUARDRAIL_ID`, `GUARDRAIL_VERSION` | Guardrail and its published version |
| `POLLY_VOICE_ID`, `POLLY_ENGINE` | Polly voice and engine |
| `USER_DAILY_QUOTA`, `GLOBAL_DAILY_QUOTA` | `model` calls per learner and in total per UTC day |
| `USER_DAILY_AUDIO_QUOTA`, `GLOBAL_DAILY_AUDIO_QUOTA` | `audio` syntheses per learner and in total per UTC day |
| `USER_DAILY_POOL_QUOTA`, `GLOBAL_DAILY_POOL_QUOTA` | `pool` paid calls per learner and in total per UTC day |
| `POOL_FILLER_DAILY_QUOTA` | The scheduled filler's own daily cap within the global pool limit; `0` while the filler is disabled |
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
| `user_daily_pool_quota` | `6` (dev `6`) | `pool` fills (shared practice pool items) per learner per day. At least 6, half the 12 an empty pool needs before a first round, so a first round within two days. |
| `global_daily_pool_quota` | `12` (dev `6`) | `pool` paid calls across all learners and the scheduled filler per day; the ceiling on the pool's Bedrock and Polly spend. At least `user_daily_pool_quota`. |
| `pool_filler_daily_quota` | `6` (dev `0`) | The filler's own cap per day (fills and voice clips, one per run). `pool_filler_daily_quota + user_daily_pool_quota` must not exceed `global_daily_pool_quota`, so the filler never starves a learner's fill. The function gets `0` while the filler is disabled. |
| `practice_pool_seeded` | `false` (dev `false`, prod `false`) | Set to `true` in an environment's tfvars once the full seed has run there. |
| `pool_filler_enabled` | `false` (dev `false`, prod `false`) | Whether the scheduled practice pool filler fires. Needs `practice_pool_seeded = true` and a filler cap of at least 1 ([Practice pool](#practice-pool)). |
| `pool_filler_schedule` | `rate(4 hours)` | EventBridge `rate(...)` or `cron(...)` expression of the filler: 6 runs a day, one paid call at most each. |
| `lambda_reserved_concurrency` | `100` (dev `50`) | Shared by every route. Must exceed twice `global_daily_quota` plus `global_daily_audio_quota` plus `global_daily_pool_quota` (94 in prod, 48 in dev; calls started before UTC midnight overlap the next day's), so slow paid calls can never hold every slot. Reserving costs nothing; the account needs both environments' reservations plus 100 unreserved (the account limit is 400; 100 + 50 reserved leaves 250). |
| `api_throttling_burst_limit`, `api_throttling_rate_limit` | `10`, `5` (dev `5`, `2`) | Each signed-in route, and the stage default. |
| `demo_throttling_burst_limit`, `demo_throttling_rate_limit` | `10`, `5` (dev `5`, `2`) | Each public demo route. |
| `waitlist_throttling_burst_limit`, `waitlist_throttling_rate_limit` | `5`, `1` | The public waitlist route, on its own bucket. |
| `signup_mode` | none (required; dev `open`, prod `open`) | `open` (Cognito self sign up) or `waitlist` (self sign up disabled at the user pool, the site shows the waitlist). Reaches the user pool, the function (`SIGNUP_MODE`) and the site build (`VITE_SIGNUP_MODE`) ([Waitlist](#waitlist)). |
| `waitlist_ip_daily_quota` | `5` (dev `5`) | Waitlist requests per network (IPv4 address or IPv6 /48) per UTC day. |
| `waitlist_global_daily_quota` | `500` (dev `100`) | Waitlist requests across everyone per UTC day. At least `waitlist_ip_daily_quota`. When used up, the daily limit alarm fires. |
| `waitlist_max_entries` | `10000` (dev `1000`) | The most joins the waitlist admits (repeats count, so no answer says whether an address is listed); then every join the daily limits let through is 409 `waitlist_full`. From 90 percent the waitlist near capacity alarm fires. |
| `waitlist_network_key_generation` | `1` | Raise to rotate the waitlist's network hashing key. |
| `team_mode_enabled` | `false` | Whether teams exist in the environment: their routes, the function's three variables and the site's switch ([Team mode](#team-mode)). |
| `team_seat_limit` | `25` | The most people in a team, its owner included, 1 to 250. One number for every team. |
| `team_daily_quota_percent` | `50` | A team's share of each global daily limit, 1 to 100 percent; never less than one person's own limit. |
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
| `google_sign_in_enabled`, `apple_sign_in_enabled` | `false` (dev `false`, prod `false`) | Offer Continue with Google or Apple in the environment ([Social sign-in](#social-sign-in)). Each needs its credentials below, or the plan fails. |
| `google_client_id`, `google_client_secret` | `""` | From `TF_VAR_*`: the deploy reads the `GOOGLE_CLIENT_ID_<ENV>` repository variable and the `GOOGLE_CLIENT_SECRET_<ENV>` secret. The secret is sensitive and kept in the environment's state. |
| `apple_services_id`, `apple_team_id`, `apple_key_id`, `apple_private_key` | `""` | From `TF_VAR_*`: the `APPLE_SERVICES_ID_<ENV>`, `APPLE_TEAM_ID` and `APPLE_KEY_ID_<ENV>` variables and the `APPLE_PRIVATE_KEY_<ENV>` secret (the whole `.p8` file). The key is sensitive and kept in the environment's state. |
| `social_sign_in_domain_prefix` | `null` | The Cognito domain prefix; `null` means `<project>-<environment>-signin`. Set only if that prefix is taken. |
| `social_sign_in_local_callback` | `false` (dev `true`) | Lets `http://localhost:5173` finish a sign-in and sign out. dev only. |

Bootstrap takes `github_repository` (`owner/name`), `github_repository_id`
(its numeric id), `amplify_app_id` and `alert_email` (the budget's), all
required, and optionally `environments` (the environments it provisions,
`["dev", "prod"]` by default), `stack_resources` (a map from a
provisioned environment to that environment's `apply_role_scope` output; an
environment without an entry has not been applied yet), `model_id` (the
model the function boundary admits; must equal the stack's `model_id`),
`github_oidc_provider` (`create`, or `existing` to use a provider another project registered), `monthly_budget_usd` (`10`),
`github_deploy_workflow` (`.github/workflows/deploy.yml`), `project`,
`region` and `domain_name`. Each environment's branches and GitHub
environment come from `environments.json`.

### Practice pool

The pool's target is every template of the scenario library published once
(252 today, 74 of them voice), then up to three live items of each (revisit
variants). The owner stocks an environment with the seed, and the scheduled
filler then publishes templates added to the library later and keeps the variants
up.

Seed (`backend/scripts/seed_practice_pool.py`, owner only, paid). It takes
`--environment` and `--account`, and before any write or paid call checks
that the credentials resolve to that account (STS), that the function
`<project>-<environment>-api` exists there and that its own configuration
names `<project>-<environment>` as its table and
`<project>-<environment>-audio-<account>` as its bucket; the model,
guardrail and voice are read from that configuration. prod also needs
`--confirm-production`. It publishes every template the pool does not hold
and renders each pooled voice item's clip, under its own `--max-calls` (fills
and clips together), never the daily quota. From `backend/`:

```sh
uv run python scripts/seed_practice_pool.py --environment dev --account <ACCOUNT_ID> --dry-run
uv run python scripts/seed_practice_pool.py --environment dev --account <ACCOUNT_ID> --all-templates --max-calls 300 --confirm-cost
```

The dry run prints what is left, the estimate and the hard ceiling, for
free. The estimate is the work left within the cap, each item paid for
once: on an empty pool, 252 fills and 74 clips for the templates, at most
about 12.52 US dollars at list prices, and then their revisit variants
(`docs/architecture.md`, Cost controls). The hard
ceiling is what the cap alone allows, every one of `--max-calls` calls
billed at the dearer kind's most (a clip, 8.4 cents), failed calls included
since a call that timed out may still be billed: 25.20 US dollars for 300. A
paid call that fails stops the run, so no item is paid for twice in one run;
run it again to retry. About one generation in fifty to a hundred fails (the
model's filter refuses it, or its output fails validation twice), so a long
run can pass `--max-failures N` to go on past the first N failed calls and
stop at the next: an item may then be tried again in the same run, every try
a paid call under the same `--max-calls`, so the hard ceiling is unchanged
(the estimate is then a floor). Two failed calls in a row stop the run whatever
N is: a missing clip is always the next work, so one that cannot be rendered
would otherwise take every allowed failure.
Run it again after library entries are added (dev's
filler stays off): it publishes the templates the pool has no live item of,
new entries and replacements of withdrawn items (an item whose company its
entry no longer admits, or whose entry's premise changed since it was
written, gets one replacement, for a company the facts admit, under the next
claim generation), and never publishes or voices a retired or
alias entry (`docs/progression.md`, Withdrawn pool items).

Backfill (free, idempotent, the same target checks, no `--confirm-cost`): it
judges every pooled item again under today's content rules (the descriptor
records the rules version, `CONTENT_RULES`, it passed; its stored scenario is
run through the validation a newly generated scenario of its entry and
company passes) and writes its company. An item not judged under the current
version, or with no premise recorded, is unverified: never served, never
replaced, the `<project>-<environment>-pool-items-unverified` alarm fires,
and a paid run refuses. An item that fails is withdrawn and its template is
replaced by the next paid run. A descriptor whose stored scenario is gone or
names no company is withdrawn too, so it never holds its template for good.
Each descriptor also records the premise of the entry it was written from
(`PoolItem.premise`); one whose entry has changed since is withdrawn at once,
whatever its content, since no rule can tell whether its text follows the
corrected premise. dev's items predate that field: the backfill stamps each
with its entry's premise at the commit dev was seeded from
(`backend/src/phishai/domain/progression/seeded.py`), so the 24 seeded
templates whose entries changed since are withdrawn and replaced. Do these
steps in this order, exactly:

1. Re-apply bootstrap before merging (`terraform -chdir=infra/bootstrap plan`,
   then apply): the change adds an alarm, and the apply role may create an
   alarm only by name once bootstrap grants it. If this step is skipped, the
   deploy's apply stops with AccessDenied on the new alarm, but Terraform
   applies independent resources in parallel, so the function update may land
   before the stop: dev can then run the new code without its alarm, and the
   site release step does not run. Re-apply bootstrap and deploy again.
2. Merge and deploy.
3. Run `--backfill` immediately after the deploy. Until it has run, dev
   serves no round: its 158 seeded items have no recorded company, rules
   version or premise, so the old recognised items (the 145 of templates
   still in the catalog) are unverified and the other 13 withdrawn, and
   starting a practice round answers `pool_exhausted` (practice status
   `preparing`, `itemsNeeded` 6, zero fresh rounds left): a learner sees
   "practice is being prepared", not a round. A
   learner's finished rounds, reviews and served history still open. The paid
   seed refuses, and the alarm fires, until the backfill has run.
4. Run `--dry-run` (free) for the exact figures.
5. Run the paid top-up with `--max-calls` set to the fills plus clips the dry
   run prints.

```sh
uv run python scripts/seed_practice_pool.py --environment dev --account <ACCOUNT_ID> --backfill
uv run python scripts/seed_practice_pool.py --environment dev --account <ACCOUNT_ID> --dry-run
uv run python scripts/seed_practice_pool.py --environment dev --account <ACCOUNT_ID> --all-templates --max-calls <FILLS + CLIPS FROM THE DRY RUN> --confirm-cost
```

The targeted live evaluation of the 89 new entries (89 of 89 valid, 91
Converse calls) was run before this step; entries rewritten or added after it
were not covered. Expected top-up: 90 new templates and 28 clips, plus one
replacement for each seeded template whose drawn company the facts now
reject, whose entry's premise changed since the seed, or whose stored content
the rules now refuse. Of the 145 seeded templates still in the catalog, 24
changed premise (5 voice) and about 39 are expected to name a company the
facts reject (15 voice), about 55 together (17 or 18 voice): about 145 fills
and 46 clips, 7.49 US dollars (hard ceiling 16.04 for 191 calls), and at most
159 fills and 52 clips over the sampled company draws, 8.34 US dollars (hard
ceiling 17.72 for 211 calls). Content revalidation can only withdraw more, up
to all 145, so the worst case was the full seed of the library at that date: 235 fills and 65 clips, 11.34
US dollars (hard ceiling 25.20 for 300 calls). The seed then also stocks each
template's revisit variants (spaced revisits; every template before any
variant): 423 fills and 108 clips more with today's library, 19.65 US dollars
(hard ceiling 44.60 for 531 calls), which the dry run counts separately
("revisit variants") and which is a separate run, after the owner approves the
spend.

Copy (`backend/scripts/copy_practice_pool.py`, owner only, free). Production's
practice pool starts empty (owner's decision, 2026-12-10), and generating it again
costs about 32 US dollars, so the pool already generated and judged in dev is
copied into prod once, after prod's stack exists (First deploy of prod). It
makes no Bedrock or Polly call and no paid call of any kind, but it writes to
prod's table and bucket, so it is the owner's run. Both ends are verified
before anything is read from a pool or written, by the same checks the seed
script runs (`backend/scripts/environment_target.py`): the credentials resolve
to `--account` (STS), each function `<project>-<environment>-api` exists there
and its own configuration names `<project>-<environment>` as its table and
`<project>-<environment>-audio-<account>` as its bucket. prod needs
`--confirm-production`; the only source is dev (`--from prod` is refused: the
pool goes into production, never out of it), and `--from` and `--to` must
differ.

**First, run it from the code production runs.** The pool is judged by the
checkout the script runs from (the content rules, the library's premises, the
rule that says an item is live) but served by the release deployed to prod. An
item stamped as checked by a newer checkout reads as unverified or withdrawn to
an older release, and nobody is served it, which the seed's dry run from the
same checkout cannot show. Nothing in the function's configuration names its
release, so `--deployed-commit` is required: the commit prod was deployed from,
which the same apply wrote to the site branch as `PHISHAI_RELEASE_COMMIT`:

```sh
aws amplify get-branch --region us-east-1 --app-id <AMPLIFY_APP_ID> --branch-name main --query 'branch.environmentVariables.PHISHAI_RELEASE_COMMIT' --output text
```

(the deploy workflow's run for `main` shows the same commit). The script
refuses, with exit 2 and nothing read, unless that commit is in the clone and
the code under `backend/src/phishai/domain` in the working tree (no uncommitted
or untracked change) is identical to that commit's. So check out the deployed
commit, or a commit that changes nothing under that directory; if prod runs an
older release, deploy the newer one first. The check compares what the owner
passes with the local clone; it cannot read the function's code. From
`backend/`, in this order:

```sh
uv run python scripts/seed_practice_pool.py --environment dev --account <ACCOUNT_ID> --backfill --dry-run
uv run python scripts/copy_practice_pool.py --from dev --to prod --account <ACCOUNT_ID> --deployed-commit <DEPLOYED_COMMIT> --confirm-production --dry-run
uv run python scripts/copy_practice_pool.py --from dev --to prod --account <ACCOUNT_ID> --deployed-commit <DEPLOYED_COMMIT> --confirm-production
uv run python scripts/copy_practice_pool.py --from dev --to prod --account <ACCOUNT_ID> --deployed-commit <DEPLOYED_COMMIT> --confirm-production --dry-run
uv run python scripts/seed_practice_pool.py --environment prod --account <ACCOUNT_ID> --confirm-production --dry-run
```

The first line shows whether dev's pool is judged under the rules of this
checkout (nothing is written). The second prints the plan in counts only: the
source's items, how many are live and copyable and how many are left out and
why (withdrawn, unverified, parked, no stored scenario, failing the content
rules in force, voice without a clip), what the destination already holds, and
what it would copy. The third copies. The fourth shows nothing left to copy
("would copy 0 items and 0 clips"). The fifth, the seed's own dry run against
prod, must show no unverified items and no clip to render for what was copied;
what it still lists as left is what dev never held (the seed's paid top-up,
with the owner's approval, as always).

What it copies: every live item of dev's practice pool as this checkout judges
it (not withdrawn, not parked, not unverified under the content rules in force,
and its stored scenario passing them again), with its scenario, its place in
the pool index, its template claim, its company, premise and `checked`
fingerprint, written through the adapter's own `add_pool_item` (the same
conditional transaction a fill uses). A voice item's clip is copied bucket to
bucket under the same key (`pool-audio/practice/<id>.mp3`) before its item is
written, and an item whose clip is missing, empty or does not match in size
afterwards is left out rather than copied without a clip (the seed would render
one at a cost). Item ids are kept: the clip's key derives from the id, learners
differ between the environments so no id can clash, and the scenario is stored
under its own id. It copies nothing about a learner (served sets, rounds,
answers, progression, quotas, profiles, the waitlist), no reservation, no
parked item, no counter. It never overwrites, withdraws or doubles anything
prod already holds: an item prod holds (by id) is left as it is, a template
prod already holds a live item of for the same company, or up to
`ITEMS_PER_TEMPLATE` (3) live items of, or has a fill in progress for, is left out and
counted, and each copied item takes the next claim generation of its template
in prod, so a template dev withdrew and replaced leaves no gap that would make
prod's own later replacement a duplicate. Running it again copies nothing; a
run that stops half way (it stops at the first failure, counted by error type
only) is finished by running it again, and a clip an interrupted run left is
reused when its size matches. Exit 0 is done (what was left out is counted),
1 is something that did not finish or check out, 2 is a refusal with nothing
written.

When to run it: before launch, or while nobody is practising. Learners in
prod can trigger paid on-demand fills (`addPracticePoolItem`) even with the
scheduled filler off. A fill that publishes a template while the copy is
writing the same one wins the claim: the copy's item for it is refused as a
duplicate (it counts "duplicate" or "claim taken", exit 1; the fill cost cents).
Run the copy again and it ends clean: the template is then held by prod's own
item and counted as left out, not a problem.

Reading exit 1, reason by reason (the closing lines of the output say the same):

| Count | Meaning | What to do |
| --- | --- | --- |
| failed | an AWS call failed; the run stopped at it, nothing it had not finished is half written | run it again |
| duplicate, claim taken | a fill raced the copy for that template (above) | run it again; if a "claim taken" persists after a rerun, inspect the template's claim in prod's table |
| id held by another item | prod holds an item with that id about another template or company, which should be impossible | a rerun will not change it; inspect, do not force |
| clip differs | prod has an object at that item's clip key whose size is not the source's | a rerun will not change it; nothing was overwritten, the item was left out; inspect the object under `pool-audio/practice/` in prod's bucket and, if it is not wanted, remove it by hand, then run again |

Exit 2 is a refusal before anything was read from a pool or written (wrong
direction, a commit that does not match, an environment that does not check out,
an error verifying one); the line says which. The tool cannot undo or delete
anything it copied: there is no undo, and withdrawing an item is the seed's
backfill or the library's doing, never this script's. What a stopped run
leaves is whole items with their clips, and at most a clip with no item, which
the next run reuses.

From a fully stocked dev pool (252 templates, 423 variants, 182 clips) it would
copy 675 items and 182 clips, fewer by what stops an item: a dev item that is
unverified (run dev's `--backfill` first), withdrawn, parked, whose clip is
missing, or one that fails a rule; the figures it prints are the ones to read,
not this sum.

IAM for the owner's credentials (the account both environments share; no
deploy role holds these, and none of it is granted to the function):

| Where | Actions | Resource |
| --- | --- | --- |
| both | `sts:GetCallerIdentity` | `*` |
| both | `lambda:GetFunctionConfiguration` | `arn:aws:lambda:<REGION>:<ACCOUNT_ID>:function:phishai-dev-api` and `...:function:phishai-prod-api` |
| dev table (read) | `dynamodb:GetItem` | `arn:aws:dynamodb:<REGION>:<ACCOUNT_ID>:table/phishai-dev` |
| prod table (write) | `dynamodb:GetItem`, `dynamodb:PutItem`, `dynamodb:UpdateItem` (the pool transaction is authorized per item action) | `arn:aws:dynamodb:<REGION>:<ACCOUNT_ID>:table/phishai-prod` |
| dev bucket | `s3:GetObject` | `arn:aws:s3:::phishai-dev-audio-<ACCOUNT_ID>/pool-audio/practice/*` |
| dev bucket | `s3:ListBucket` (without it a missing clip answers 403, not 404, and the run stops) | `arn:aws:s3:::phishai-dev-audio-<ACCOUNT_ID>` |
| prod bucket | `s3:GetObject` (HeadObject), `s3:PutObject` | `arn:aws:s3:::phishai-prod-audio-<ACCOUNT_ID>/pool-audio/practice/*` |
| prod bucket | `s3:ListBucket` | `arn:aws:s3:::phishai-prod-audio-<ACCOUNT_ID>` |

The dry run needs only the reads (and no `PutItem`, `UpdateItem` or
`s3:PutObject`). No KMS grant: both buckets use SSE-S3.

Does the owner flip `practice_pool_seeded` and redeploy? Not for the pool to be
served: practice, rounds and readiness read the pool's items from the table
whatever that variable says, so prod serves the copied items as soon as the
copy has finished. The variable is only a precondition Terraform checks:
`pool_filler_enabled = true` is refused without it, and nothing in the function
or the stack reads it. Flip it, in a reviewed pull request with
`pool_filler_enabled` (which is what enables the rule and gives the function
its filler quota), only when the owner wants the filler to run in prod, after
the seed's dry run against prod shows what is left, as in Filler below.

Filler. `scheduler.tf` creates an EventBridge rule
(`<project>-<environment>-pool-filler`) that invokes the API function every
`pool_filler_schedule` with the fixed input
`{"phishai":{"task":"stock-practice-pool"}}`. Each run makes at most one paid
call: the clip of a pooled voice item that has none, else one fill for a
template the pool does not hold yet; with neither it pays nothing. It counts
against the `pool` quota under its own cap (`pool_filler_daily_quota`)
within `global_daily_pool_quota`. The target has no retries and a 60 second
event age, because a paid call is never retried automatically; the next
scheduled run tries again. Function errors raise the existing function error
alarm, and the `<project>-<environment>-pool-filler-failures` alarm covers
invocations EventBridge could not deliver. The function also has an event
invoke config with no retries (Lambda would otherwise retry a failed
asynchronous invocation twice, repeating a paid call). The rule needs no IAM
role: the function's resource policy admits this rule (the trust assumption
for other same-account principals is in `backend/src/phishai/handler.py`).

The filler is off unless the owner enables it per environment, and enabling
needs the documented preconditions, which Terraform enforces: each
environment's tfvars states `practice_pool_seeded` and `pool_filler_enabled`;
`pool_filler_enabled = true` is refused unless `practice_pool_seeded = true`
and `pool_filler_daily_quota` is at least 1. To enable it in prod: run the
seed there, set `practice_pool_seeded = true` and `pool_filler_enabled = true`
in `environments/prod.tfvars` in a reviewed pull request, and deploy. dev
keeps it off (`pool_filler_daily_quota = 0`) and is seeded instead.

Cost: the filler spends at most `pool_filler_daily_quota` paid calls a day (6:
at worst 6 clips at 8.4 cents, about 50 cents), and nothing once every
template is published and voiced (`docs/architecture.md`, Cost controls).

Bootstrap must be re-applied by the owner once, before the first deploy that
includes the filler: the deploy roles gain `events:*` actions scoped to the
rule's ARN (read for the plan role; write for the apply role), and the plan
fails with AccessDenied until they do.

### Waitlist

Each environment states `signup_mode` in `environments/<env>.tfvars`; the
variable has no default, so a plan without it fails. Both are `open`, the
behaviour from before the waitlist. The design is in
[docs/architecture.md](../docs/architecture.md#waitlist).

**Before the first deploy that carries the waitlist** (this change, once per
environment the bootstrap provisions): the owner re-applies bootstrap, as in
[Bootstrap](#bootstrap-once-by-the-owner). The stack gains two alarms,
`<project>-<env>-waitlist-near-capacity` and
`<project>-<env>-waitlist-daily-limit-reached`, and the deploy roles name
every alarm by its exact ARN (`infra/modules/names`), so until bootstrap is
applied the plan role cannot read them and the apply role cannot create them.
Nothing else in bootstrap changes.

What happens if this step is missed: Terraform does not read a resource it
has not created yet, so the plan alone would succeed, and the apply would stop
at `PutMetricAlarm` with AccessDenied part way through, after independent
changes (the function, the user pool, the routes) were already applied, which
Terraform does not roll back, and before the site build, which the workflow
then skips. The deploy now checks first: after planning, both the plan and the
apply job read every alarm the plan manages with their own role ("Stop if
bootstrap does not grant the plan's alarms", `.github/workflows/deploy.yml`),
before anything is applied. What it detects is a bootstrap that was not
re-applied at all: the read grant both roles share does not name the new
alarms yet, so the read is refused (exit 3, naming bootstrap as the fix;
re-apply it and deploy again). What it cannot detect is a bootstrap apply
that stopped part way, granting the read but not the apply role's separate
write statement: nothing can check a write without making one, so the deploy
then still stops at `PutMetricAlarm` as above. If a bootstrap apply failed,
finish it before deploying. Any other failure of the check (throttling, a
network error) is not an authorisation problem: it stops with its own message
(exit 4) and nothing was changed; deploy again.

The same deploy carries a new content rules pin (`CONTENT_RULES`: the
fingerprint's closure was narrowed to content modules, so the pin moves once),
so after it the owner runs the free `seed_practice_pool.py --backfill` there
([Practice pool](#practice-pool)); until then the pool items unverified alarm
fires and pooled items are not served. Later quota kinds and errors no longer
move it.

**Before any production cutover** (open or waitlist mode alike):

- The public contact mailbox, `admin@phishai.co`, must exist and be read: the
  privacy page and the terms show it in either mode, and they, the consent
  text and `SECURITY.md` send removal requests, data questions and security
  reports there (`frontend/src/site/contact.ts`). It must be a mailbox that
  can send, at one email service, not a forwarder into another account: the
  privacy page names "the email service that hosts PhishAI's mailbox" as the
  one service besides AWS that sees waitlist addresses (removal requests
  arrive there, and the launch email goes out from it), so a forwarded copy
  in a personal inbox would be a third place the page does not name.
- Review and retire the legacy 2025 REST API, its Python 3.9 function and
  that function's log group, which has no retention (owner action, in the
  dev account; [Legacy resources to remove after
  cutover](#legacy-resources-to-remove-after-cutover)). They are not part of
  this site: the privacy page's logging statements speak only for this
  site's API (`frontend/src/features/legal/retention.ts`), and stay true
  either way, but an old endpoint that still answers and keeps its logs
  forever should not outlive the launch. Until it is removed, set a retention
  of 30 days or less on its log group.

**Before ads run or the waitlist is switched on in production**, also:

- Decide the limits with the trade off in mind: a network is an IPv4 address
  or an IPv6 /48, so people who share one (carrier NAT, an office, a
  carrier's /48) share `waitlist_ip_daily_quota`; once
  `waitlist_global_daily_quota` is used up every visitor gets 429 until
  midnight UTC, and the daily limit alarm emails you; repeats count against
  `waitlist_max_entries` like new addresses, and no maintenance gives those
  slots back while the list is live (below), so set the cap with room for them.

**To switch an environment to waitlist mode**, in a pull request into `dev`
(and for prod, the promotion to `main`):

1. Set `signup_mode = "waitlist"` in `environments/<env>.tfvars`. Adjust
   `waitlist_ip_daily_quota`, `waitlist_global_daily_quota` and
   `waitlist_max_entries` there if the defaults do not fit (each from 1 to
   1,000,000, the bounds in `function-contract.json`, which the plan
   enforces).
2. Merge. The deploy plans and applies, which updates three things together:
   the user pool's `allow_admin_create_user_only` becomes `true` (in place;
   Cognito then refuses SignUp), the function's `SIGNUP_MODE` becomes
   `waitlist`, and the site branch's `VITE_SIGNUP_MODE` becomes `waitlist`,
   after which the deploy builds and publishes the site. Nothing is created
   or destroyed by the switch itself.
3. Check: the site's `/sign-up` opens the waitlist form; a sign up attempt
   through Cognito fails with "SignUp is not permitted for this user pool";
   an existing account still signs in; an account created before the switch
   but not yet confirmed can still confirm, resend its code and reset its
   password (untested against real Cognito until this check); joining the
   waitlist answers 202.

During the minutes between the apply and the new site build, and in tabs
opened before it, the old build is still running. It does not mislead: when
Cognito refuses sign up, the site says sign up is closed and offers the
waitlist; when the waitlist answers `signup_open`, its "Create an account"
reaches the sign up form; and while the pool and the function still
disagree, both pages say accounts are being switched over and offer a
reload (`docs/architecture.md`, Waitlist). Switching back is the same change
with `open`; entries already on the list are kept until they expire or the
owner deletes them.

**Export, count and delete** (the owner's own credentials, never the
function's role, which cannot Query; `--account` is the environment's account
id, `EXPECTED_ACCOUNT_ID` in the runbook environment):

```sh
cd backend
uv run python scripts/waitlist.py --environment dev --account "$EXPECTED_ACCOUNT_ID" count
uv run python scripts/waitlist.py --environment prod --account "$EXPECTED_ACCOUNT_ID" --confirm-production export --out waitlist-prod.csv
printf '%s\n' 'someone@example.com' | uv run python scripts/waitlist.py --environment prod --account "$EXPECTED_ACCOUNT_ID" --confirm-production delete
uv run python scripts/waitlist.py --environment prod --account "$EXPECTED_ACCOUNT_ID" --confirm-production purge --export waitlist-prod.csv --confirm-delete-exported
```

The script needs `dynamodb:Query`, `GetItem` and `DeleteItem` on the table
and `sts:GetCallerIdentity`. It never writes the count, and every command is
safe while joins arrive: the only deletes are a removal request's (`delete`)
and an export's own entries at their exported revisions (`purge`).

The export is a new file only its owner can read (it refuses to overwrite);
keep it out of the repository and delete it once used. A cell a spreadsheet
would read as a formula is written with a leading apostrophe (the stored
address is unchanged), so an address that starts with `=`, `+`, `-` or an
apostrophe appears with one; check such rows by hand before mailing. `delete`
reads the address from standard input so it stays out of shell history; a
removal request (by email to the public contact) is one `delete`, whatever
the entry's revision. The table's point in time recovery still holds a
deleted entry for 35 days (`data-retention.json`), as the privacy page says.

**A removal request**, by email to `admin@phishai.co`:

1. Run `delete` with the address the request names (above). It prints
   whether the address was listed, and the date by which step 3 is due.
2. If you reply, reply only to that address, and say nothing about whether
   it was listed (the waitlist never answers that, and neither does its
   owner).
3. Within 7 days of handling it, delete the request and any reply you sent,
   and empty the mailbox's trash. The consent text and the privacy page
   promise this (`domain/waitlist.py`, `REMOVAL_REQUEST_RETENTION`).

**The launch email, in this order**, so nobody is deleted without the email
the consent text promises, and every copy of the list is gone when the texts
say:

1. Switch the environment to `open` (above, with `"open"`), and wait for the
   deploy to finish: from then on the function refuses joins, so the list
   stops changing.
2. `export --out <file>`.
3. Send the email once, to the addresses in that file, from the public
   contact mailbox, `admin@phishai.co`, in that mailbox's own mail client
   (the product sends none). The consent text says it comes "from PhishAI's
   mailbox" with "every address hidden from the other recipients", so:
   - Put the addresses in Bcc, never in To or Cc, or send one message per
     address. Put only the mailbox's own address in To. A provider caps
     recipients per message and per day (often a few hundred to a few
     thousand): split the list into Bcc batches below the cap, each sent
     the same way.
   - No mail merge add-on, newsletter tool or other sending service: the
     privacy page names only the email service that hosts the mailbox. Using
     another needs the page changed first, with a new consent version.
   - Nothing personal in the message: no name, no join date, no source.
4. `purge --export <file> --confirm-delete-exported`, the same day. It
   deletes exactly that
   file's entries, each only at its exported revision (a random value every
   admitted join replaces, so a join in the same second as the exported one
   still differs): an address that joined again after the export, or that was
   already deleted, is kept and counted in the output. It never removes a
   join the file does not include, so even one that slipped in before step 1
   took effect is kept for the next export. It prints the date by which step
   5 is due.
5. Within 7 days of sending, delete the export file, delete every sent
   launch message (each Bcc batch, or each single message) and any bounce
   notices that quote addresses, and empty the mailbox's trash. Treat a
   reply that asks to be removed as a removal request (above); the purge
   has already removed the address. The consent text and the privacy page
   promise this period (`domain/waitlist.py`, `SENT_MAIL_RETENTION`). The
   email service may still keep deleted mail for a while under its own
   terms; the texts say so, and nothing here can shorten that.
6. Record that it was done: the date sent, the number of addresses, the
   purge's output line and the date step 5 was finished, in your own
   records (never in this repository: no addresses, only counts and dates).
7. Only to start a new list later (a new campaign): run `count`, set
   `waitlist_max_entries` to the capping count it prints plus the room the
   new list needs, and switch the environment back to `waitlist` in the same
   pull request. Nothing is reset: the count keeps every earlier admitted
   join.

Checklist, for each launch email and each removal request:

- [ ] Launch email sent once, from `admin@phishai.co`, addresses in Bcc
      (never in To or Cc) or one message per address.
- [ ] `purge` run the same day; its output line kept.
- [ ] Export file deleted, sent messages and bounces deleted and the trash
      emptied, within 7 days of sending.
- [ ] Removal request: `delete` run; the request and any reply deleted and
      the trash emptied within 7 days of handling it.
- [ ] Dates and counts recorded (no addresses).

Retention: every entry stops being used 365 days after the UTC day of its
address's first admitted join (the export skips it), and a repeat never moves
that or changes what the entry records (day, consent version, source); DynamoDB
TTL deletes it shortly after, usually within a few days. A repeat in the days
between expiry and TTL's deletion does not renew the entry; a join after the
deletion starts a new one. The consent text says exactly that.

**The count only rises while the list is live.** No answer may depend on which
addresses are listed, including after maintenance (docs/architecture.md,
Waitlist), so nothing sets the count from the entries stored and neither
`delete`, `purge` nor TTL lowers it: each would make the next answers depend
on whether the deleted address had been listed. `count` is a read only
report. Capacity comes back only by raising `waitlist_max_entries` (up to
1,000,000, the contract's bound). There is no reset: an earlier `reset` (and
the `close` and `reopen` it needed) raced the function's joins, deleting an
accepted join and zeroing the count under another (review round three). At
the prod global daily quota of 500 the count needs years of full days to
reach the bound. To stop joins without opening accounts, set the cap at or
below the current count: once the daily limits let a request through, it is
409 `waitlist_full`.

**The interest lists** (`teams` and `brand_watch`: people who asked on `/teams`
or `/brand-watch` to be written to about that offer; `docs/architecture.md`,
Interest lists). They take addresses in both sign up modes from the deploy that
carries contract 1.12.0. Before that deploy, `admin@phishai.co` must be able to
send as well as receive.

```sh
cd backend
uv run python scripts/waitlist.py --environment prod --account "$EXPECTED_ACCOUNT_ID" --confirm-production count --list teams
uv run python scripts/waitlist.py --environment prod --account "$EXPECTED_ACCOUNT_ID" --confirm-production export --list brand_watch --out brand-watch-prod.csv
```

1. Read a list with `export --list`, then write to each person yourself, one
   message to one address, from `admin@phishai.co`, about that offer and nothing
   else. Never use the launch email's Bcc batches here, and never send the
   launch email to these addresses: they did not agree to it.
2. Delete the export file once you have written.
3. A removal request covers every list: `delete` (above) removes the address
   from all of them. Delete your conversation with that person too, and empty
   the trash, within the same 7 days.
4. When an offer is dropped, `purge --list <name> --export <file>
   --confirm-delete-exported` clears that list. The launch steps' plain `purge`
   never touches it.

The alarms cover every list and do not say which one: run `count` for the
waitlist and for each interest list.

**When the near capacity alarm fires** (90 percent of `waitlist_max_entries`
admitted joins, repeats included, or a join that could not read the count
after it was admitted, the record `waitlist count unreadable`: run `count` to
see which): look at the traffic (repeats and the hidden field use slots too),
then raise `waitlist_max_entries` in a pull request or switch back to `open`.

**Reaching the cap, and the hard ceiling.** The count only rises, so every
list reaches its configured cap in time; from then on every join the daily
limits let through is 409 `waitlist_full` and the site says the list is full.
What the owner does:

1. The near capacity alarm warns first, at 90 percent of the cap. At most the
   global daily quota is admitted per day, so the warning comes at least
   (10 percent of the cap) / `waitlist_global_daily_quota` days before the
   list is full: prod's defaults give 1,000 / 500 = 2 days, dev's 100 / 100 =
   1 day. Raise the cap (or lower the daily quota) if that is too little
   notice for you.
2. On the alarm, or once full: run `count`, then raise `waitlist_max_entries`
   to that count plus the room the coming weeks need, in a pull request into
   `dev` (prod: `prod.tfvars`, then promote). The deploy changes only the
   function's `WAITLIST_MAX_ENTRIES`; joins are admitted again as soon as it
   finishes. Alternatively switch to `open`.
3. The cap can never exceed 1,000,000, the bound in
   `infra/function-contract.json` (`settings.bounds.WAITLIST_MAX_ENTRIES`),
   which `infra/variables.tf` and `backend/src/phishai/settings.py` enforce
   (the plan refuses a larger value). Lifting it is a code change, reviewed
   like any other: the bound in all three places and their tests together.
   Plan it once a cap above 900,000 is needed: with the cap at 1,000,000, the
   near capacity alarm fires at 900,000 admitted joins, at prod's quota of
   500 a day at least 200 days before the ceiling is reached, and raising the
   cap then needs that change first. **When the daily limit alarm fires**, every visitor is refused until
midnight UTC: look at the traffic, then raise `waitlist_global_daily_quota`
or wait.

**Rotating the network key** (the HMAC key behind each network's daily
count): raise `waitlist_network_key_generation` in `environments/<env>.tfvars`
in a pull request. Today's per network counts restart; nothing else changes.

### Team mode

A manager invites people by link, assigns practice rounds and prints a
completion report. The design, and what managers can and cannot see, is in
[docs/architecture.md](../docs/architecture.md#team-mode). It is on in
dev and off in prod: there the plan, the API and the site are what they are
without it.

**Before turning it on**, the owner decides:

- whether to raise the daily limits. A team shares one limit per kind,
  `team_daily_quota_percent` of the global one and never less than one person's
  own, and at the limits shipped today that is one person's own: a firm of 25
  gets what one person gets alone, and the first to use it uses it for all.
  The plan warns while one person's limit is more than half of their team's
  (`check "team_daily_limits"`). At 50 percent:

  | Kind | One person, prod / dev | Everyone, prod / dev | A whole team, prod / dev | Everyone, for a team to have room for two people's limits, prod / dev |
  |---|---|---|---|---|
  | Analyses and generated scenarios (`global_daily_quota`) | 20 / 10 | 30 / 15 | 20 / 10 | 80 / 40 |
  | Call recordings (`global_daily_audio_quota`) | 3 / 2 | 5 / 3 | 3 / 2 | 12 / 8 |
  | New practice scenarios (`global_daily_pool_quota`) | 6 / 6 | 12 / 6 | 6 / 6 | 24 / 24 |

  A first step for prod that gives one team room for two people's limits, and
  leaves some of the day for everybody else: `global_daily_quota` 50,
  `global_daily_audio_quota` 8, `global_daily_pool_quota` 15,
  `team_daily_quota_percent` 80 and `lambda_reserved_concurrency` 150. Counted
  as in [Cost controls](../docs/architecture.md#cost-controls), the most a month
  can cost goes from about 64 to about 95 US dollars.

  The global limits are the ceiling on what a day can cost, and
  `lambda_reserved_concurrency` must stay above twice their sum, so raising them
  is a decision about money. In dev one team can use all 6 new practice
  scenarios of the day, as one person already can. Practice with scenarios
  already in the pool costs nothing and does not count;
- whether the seat limit (25) suits, since nothing charges for a seat;
- whether the words fit. The privacy page, the terms and the public page `/teams`
  follow the switch by themselves: off, the page says that teams are not
  available yet; on, it says that they are open, free, and for up to 25 people
  (`frontend/src/features/team/firmPage.ts`). A price or another seat limit is a
  change to that file too, and a test holds the seats to `team_seat_limit`;
- in waitlist mode, how invited people get an account, since the link does not
  give one;
- when to write to the people on the `teams` list, who asked to hear about it
  ([Waitlist](#waitlist)).

**Turning it on**, on dev first: set `team_mode_enabled = true` in
`environments/<env>.tfvars` and deploy as usual. It needs no bootstrap change:
no alarm, role or AWS service is added. The function gets its variables and the
routes in the same apply, and the site follows with its build. Then, with two
test accounts: create a team, open its link as the second person, finish a
round, and see it in the report.

**Turning it off** is the reverse. The routes and the site's pages go, and
nobody can reach their team, their record or the button to leave. The records
stay as they are and nothing is added to them, so tell teams first and let them
print what they need. Turned on again, teams are back where they were, without
the rounds finished meanwhile.

**An account to be deleted.** Someone who asks for their account to be deleted
may be in a team, whose record holds the name they typed. They can leave in the
app. If they cannot, take them out before deleting the account; it does what
the app does, and only says what it would do until `--confirm`:

```sh
cd backend
uv run python scripts/leave_team.py --environment dev --account "$EXPECTED_ACCOUNT_ID" --user <COGNITO_SUB>
```

It refuses an owner whose team has other people: the team is theirs too, so
the owner hands it over or deletes it first.

**A deletion that did not finish.** It logs `team erasure started`, then
`team erasure finished`, or `team erasure incomplete` with the number of items
in `team_items_left`. A start with neither after it was cut short (a timeout,
which the function's error alarm also shows). Compare them in CloudWatch Logs
Insights with `filter message like /team erasure/`. The team is gone and nothing
is added to what is left. Each item expires on its own date (at most 1,097
days), but for an account's pointer (`TEAMOF#<sub>`), which has none. A pointer
holds two ids and no name. It and the person's part are erased when they next
open Home or the Team page. To remove them sooner, delete the items under that
`TEAM#<id>`, and the pointers whose `teamId` it is, by hand. There is no alarm
of its own for this: an alarm needs a bootstrap apply, and team mode needs none.

## Social sign-in

"Continue with Google" ships off. An environment offers it once the owner has
created its credentials, stored them for the deploy, re-applied bootstrap and
set the flag in the environment's tfvars. "Continue with Apple" is built the
same way and is not planned; what it would need is at the end. The design and
its safety reasoning are in `docs/architecture.md`, Social sign-in.

**Off**, nothing below exists: no Cognito domain, provider or trigger, no OAuth
setting on the app client, no value in the site's build, no code, button or word
in what is published. **On**, `infra/cognito.tf` and `infra/signin_link.tf`
create the Cognito prefix domain
`<project>-<environment>-signin.auth.<region>.amazoncognito.com` (the classic
hosted UI, whose pages the site never shows), the identity provider (the email
address and `email_verified` mapped, nothing else), the app client's code flow
with exact callback and sign-out addresses, and the pre sign-up trigger
(`backend/src/phishai/signin_link.py`: function, role, log group, Cognito's
permission to invoke it). The site's build gets `VITE_COGNITO_OAUTH_DOMAIN` and
`VITE_SOCIAL_SIGN_IN`, its `connect-src` gains the Cognito domain, and the
privacy page and the terms gain their part about it.

**With `signup_mode = "waitlist"`** Google makes no new account either: the
trigger itself refuses one, whatever the pool's own setting does, and the site
says that accounts are not open and leads to the waitlist. People who have an
account still sign in, and a Gmail address still links to its password account.
The mode is the trigger's handler, so changing `signup_mode` changes it in the
same apply.

**Costs.** Cognito counts these people as ordinary monthly active users (the
first 10,000 a month free on Lite), not at the SAML and OIDC rate; the prefix
domain is free. The trigger runs once per first sign-in, within Lambda's free
tier. Google charges nothing for these scopes.

**Where the credentials live, and why.** The plan job and the apply job must
see the same values (the apply plans again and stops on any difference), and the
plan job runs in no GitHub environment, so they are repository variables and
secrets, one set per environment, which the deploy passes to that environment's
jobs only (`.github/workflows/deploy.yml`). The deploy roles may read neither SSM
nor Secrets Manager, by design. Two consequences to accept before turning it on:

- any workflow a repository writer runs can read a repository secret, as with
  dev's preview password;
- the secret is in the environment's Terraform state, and that environment's two
  deploy roles can read it back from Cognito (`DescribeIdentityProvider`). Plans
  show it as sensitive.

What the Google secret alone allows is small: it works only with the redirect
addresses registered for its client, which are Cognito's. If it leaks, make a new
one in the Google console, store it (step 3), deploy, then delete the old one.

| Name | Kind | Value |
|---|---|---|
| `GOOGLE_CLIENT_ID_DEV`, `GOOGLE_CLIENT_ID_PROD` | variable | The OAuth client's Client ID, which ends in `.apps.googleusercontent.com` |
| `GOOGLE_CLIENT_SECRET_DEV`, `GOOGLE_CLIENT_SECRET_PROD` | secret | The OAuth client's Client secret |

### Turning Google on

One environment at a time, dev first. Written for dev; for prod read `prod` for
`dev`, `_PROD` for `_DEV`, and `main` for the branch the last pull request
reaches. The redirect address Google must know is, exactly:

- dev: `https://phishai-dev-signin.auth.us-east-1.amazoncognito.com/oauth2/idpresponse`
- prod: `https://phishai-prod-signin.auth.us-east-1.amazoncognito.com/oauth2/idpresponse`

(the stack's output `social_sign_in_redirect_uri`, whether it is on or off).

1. **Check that the domain prefix is free.** Prefixes are unique in a Region
   across all of AWS. `{"DomainDescription": {}}` means free. Otherwise choose
   another, set `social_sign_in_domain_prefix` in the environment's tfvars, and
   use it in the redirect address.

   ```sh
   aws cognito-idp describe-user-pool-domain --domain phishai-dev-signin --region us-east-1
   ```

2. **Google Cloud console**, in a project for PhishAI (a new one is fine; no
   billing account and no API to enable):
   1. *Google Auth Platform, Branding*: app name `PhishAI`, a support email the
      public may see, home page `https://phishai.co`, privacy policy
      `https://phishai.co/privacy`, terms `https://phishai.co/terms`, authorized
      domains `phishai.co` and `amazoncognito.com`.
   2. *Audience*: External, then Publish app (In production). Left in Testing,
      only the test users listed there can sign in.
   3. *Data access*: `openid` and `.../auth/userinfo.email`, nothing more. Both
      are non-sensitive, so no security review by Google is needed. **Expect
      Google's page to name the Cognito domain, not PhishAI, for as long as this
      domain is used**: it shows an app's name only once the brand is verified, for which
      "You must verify that you own all domains listed in your Authorized domains
      section" ([Google](https://support.google.com/cloud/answer/13464321)), and
      `amazoncognito.com` is Amazon's. A custom Cognito domain under `phishai.co`
      would lift it (a certificate, a DNS record and a code change). Decide whether
      that is acceptable before prod.
   4. *Clients, Create client*: Web application, name `PhishAI dev (Cognito)`.
      Authorized redirect URIs: the address above and no other. Authorized
      JavaScript origins: none. One client per environment, so dev's secret
      cannot act for prod. Copy the Client ID and the Client secret; Google
      shows the secret once. A new redirect address can take from five minutes to a
      few hours to work; until then Google answers `redirect_uri_mismatch`.
3. **Store them** for the deploy, from the repository's folder. Each command asks
   for the value, so neither is in the shell's history:

   ```sh
   gh variable set GOOGLE_CLIENT_ID_DEV
   gh secret set GOOGLE_CLIENT_SECRET_DEV
   ```

4. **Re-apply bootstrap**, once for both environments, before the flag's pull
   request is merged, as in [Changing bootstrap](#changing-bootstrap) steps 1
   and 2. Expect one new policy per environment
   (`phishai-<environment>-signin-link-boundary`, the trigger role's
   permissions boundary) and changes to the deploy roles' own policies only (the
   plan and apply roles' inline policies, `read-stack`,
   `apply-stack-resources`). The API function's boundary must not change. Both
   environments must be pinned (`stack_resources`), or the trigger's boundary
   names no pool and it can neither find nor link anybody.
5. **Turn it on** in a pull request into `dev`:
   - `google_sign_in_enabled = true` in `infra/environments/dev.tfvars`;
   - today's date in `privacy.updated` and `terms.updated`
     (`frontend/src/features/legal/content.ts`), since both pages gain a part. The
     date is one for every environment, so it changes when the first one turns
     it on, and again for prod if that is later.

   The deploy's plan must list as created: the domain, the Google provider, and
   the trigger's function, role, role policy, log group and permission; as
   updated: the user pool (its trigger), the app client and the site branch; and
   nothing else.
6. **Check**, on the environment's site, with Google accounts of your own:
   1. The deploy passed its converge check. If it stops there naming the
      identity provider, Cognito returned a detail that
      `aws_cognito_identity_provider.google`'s `ignore_changes` does not list: a
      code change, not a permission. Turn the flag off again meanwhile.
   2. *A new person*: Continue with Google with a Gmail address that has no
      account. You land on Home, and a round starts, so the API accepts the
      token. In the Cognito console the user is `google_<number>` (this pool
      ignores case, so Cognito writes the name in lower case), status
      `EXTERNAL_PROVIDER`, its email verified.
   3. *Linking*: make and confirm a password account with another Gmail address,
      sign out, then Continue with Google with that address. The site says the
      sign-in is connected and asks to continue once more; then you are in the
      password account, with its progress, and the password still works. The pool
      has one user for the address, and its email is still verified: Cognito
      writes Google's attributes to that user on every sign-in, and a password
      reset needs a verified address.
   4. *Refusal*: Continue with Google with a Google account on an address that is
      not Gmail and that has a password account here. The site sends you to the
      password, and no user appears.
   5. *A staged address*: start a password sign-up with a third Gmail address and
      never enter the code, then Continue with Google with that address. You get
      an account of your own. Then sign up with a password for the address of
      check 2, which already has a Google account: note whether Cognito makes a second,
      password account or answers that the address is taken. Its documentation
      says that an address used to sign in "must not already be in use by another
      user", and not whether a Google user's counts.
   6. *If 2 says that Google did not confirm the address*: Cognito did not pass
      Google's `email_verified` to the trigger, although it documents that mapping
      ([Add Google](https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-user-pools-social-idp-google.html)).
      Turn the flag off and raise it. Do not look for the cause in the client's
      `write_attributes`: Cognito does not let a client write `email_verified`.
   7. *An invitation* (teams on): open an invitation link signed out, create the
      account with Google, and you are back on the invitation. Do it once more
      and press Cancel on Google's page: the invitation is still there.
   8. *Cancel and sign out*: cancelling at Google says that nothing was changed.
      Signing out returns to the home page.
   9. The log group `/aws/lambda/phishai-dev-signin-link` has one line for each
      first sign-in (`linked`, `separate`, or `refused` with its reason) and no
      email address or identifier.
   10. *Waitlist mode*, before any environment has both: a new Google account must
      be refused and no user may appear in the pool.

**Turning it off.** Set the flag back to `false` and deploy. The domain, the
provider, the trigger and the client's OAuth settings go, and so do the buttons
and the words. The user pool lets go of the trigger before it is deleted; Cognito
says that such a change "can take up to 70 seconds" to reach all requests, so a
password sign-up may fail for about a minute, as it may while it is turned on.
People whose password account was linked sign in with their
password. **People who only ever used Google cannot sign in until it is on
again**, and their account and progress stay: tell them first. A password account
made then with the same address, if Cognito accepts it (check 5), is a new, empty
one.
In an emergency (the client's secret is misused, say), deleting the client in the
Google console stops every new Google sign-in at once; sessions that exist last
until their refresh token expires or the user is signed out in Cognito.

### Apple, if it is ever wanted

Not planned. It needs the Apple Developer Program (USD 99 a year), in whose
Certificates, Identifiers and Profiles the owner registers a primary App ID with
the Sign in with Apple capability, a Services ID per environment (its domain the
Cognito domain, its return URL the redirect address above) and a key per
environment (Apple allows two per App ID). Then the same steps with
`apple_sign_in_enabled` and these values, the key read from its file
(`gh secret set APPLE_PRIVATE_KEY_DEV < AuthKey_KEYID.p8`, then delete the file):

| Name | Kind | Value |
|---|---|---|
| `APPLE_TEAM_ID` | variable | The Team ID (10 characters, both environments) |
| `APPLE_SERVICES_ID_DEV`, `APPLE_SERVICES_ID_PROD` | variable | The Services ID's identifier |
| `APPLE_KEY_ID_DEV`, `APPLE_KEY_ID_PROD` | variable | The key's Key ID (10 characters) |
| `APPLE_PRIVATE_KEY_DEV`, `APPLE_PRIVATE_KEY_PROD` | secret | The whole `.p8` file, its first and last lines included |

With Hide My Email a person has a private address that never matches a password
account, so they always get an account of their own.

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
   (default `["dev", "prod"]`). The default carries prod since the cutover's
   step 2 ([First deploy of prod](#first-deploy-of-prod-the-cutover-later));
   from the cutover on, bootstrap is applied with the default (both
   environments). The dev-first runbook (below) is for a fresh account and
   passes `-var 'environments=["dev"]'` to every bootstrap apply it runs, so
   no prod role exists before the `production` GitHub environment has its
   reviewers. Never re-run its `bootstrap-apply` or `bootstrap-pin-dev` once
   prod's roles exist: that apply would remove them.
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

### Changing bootstrap

Deploys run with the roles bootstrap last applied, and no deploy role can
change bootstrap. When a change touches both (a new resource type, a new
permission), apply bootstrap **before** the merge, from the reviewed pull
request's head:

1. Check out the reviewed pull request's head commit, once its reviews are
   done and CI is green. Bootstrap can be applied from a reviewed branch: the
   new policies must be a superset of what the current `dev` code needs (no
   permission the running code uses is removed), so the deploys of the
   current code keep working under them. If that does not hold, split the
   change.
2. Apply bootstrap from `infra/bootstrap` with owner credentials
   (`terraform plan -out=tfplan`, read it: only the deploy roles' and
   boundary's policies should change, then `terraform apply tfplan`).
3. Optional: re-run the latest deploy of the branch (Actions, deploy, the
   last run, Re-run all jobs) to repair the environment now with the current
   code, if the change fixes a deploy role.
4. Merge. The merge's deploy runs with the new roles and must pass every
   check after the apply ([Deploy](#deploy)), then publishes the site.

If the pull request changes after step 2, apply bootstrap again from its new
head before merging. A mismatch fails closed (AccessDenied in the apply, or
the converge check), never silently.

**In the wrong order** (merged before bootstrap is applied), the merge's
deploy runs with the old roles. It applies what they allow and stops at
what they refuse, so the stack is half applied: AccessDenied in the apply
(for example on a new resource), or the converge check failing on what the
old roles cannot read or write. No site is published; the previous one
stays live. A half apply can leave a setting that depends on a part that
was refused, such as an alarm that treats missing data as breaching without
the canary that feeds it: it sits in ALARM and emails until the deploy
completes. To recover, apply bootstrap from the merged branch (step 2
above, on `dev` itself), then run the deploy again (Actions, deploy, Run
workflow on the branch). It must pass every check and publish the site,
and the alarm returns to OK within five minutes.

## First deploy of dev

dev can be deployed and used before prod has ever been applied, and its
deploy changes nothing the production site (branch `main`, `<domain>` and
`www`) depends on: dev creates only `phishai-dev-*` resources, the
`api-dev.<domain>` records and the `dev` branch, and never touches the app's
settings or `main` (`tests/environments.tftest.hcl`). The steps below are the
same, in the same order, as the machine readable checklist
[`runbooks/dev-first-deploy.yml`](runbooks/dev-first-deploy.yml)
(`.github/scripts/test_environments.py` keeps the two equal, and
`test_runbook.py` checks what running it does). Paste one step at a time
into bash (macOS's own `/bin/bash` 3.2 is fine), at the repository root of
a checkout of `origin/dev`, with a `gh` login that administers the
repository:

- **Account and Region first.** Step `prerequisites` asks for the AWS CLI
  profile and the account id to deploy to, stops unless the profile's
  credentials are for that account, sets `AWS_PROFILE`, `AWS_REGION` and
  `AWS_DEFAULT_REGION` (the Region from `environments.json`), and writes
  what later steps need to `~/.config/phishai/runbook.env` (no secret in
  it). Every other step loads that file, goes to the repository root and
  checks the account and Region again (`runbooks/require-account.sh`)
  before anything else, and every AWS CLI call names `--region`.
- **Stops on any failure.** Each step is one `( ... )` subshell under
  `set -euo pipefail`; a failed command, also inside a pipeline or a
  command substitution, stops it, its EXIT trap prints `STEP FAILED` and
  its status is non-zero, and the operator's shell is untouched. The
  subshell is never the left side of `||`: bash ignores `set -e` inside a
  command whose status is tested. Command substitutions appear only as
  plain assignments, there is no `|| true`, no process substitution and no
  `;` between commands, and every verify step fails on a wrong result
  instead of only printing it. History expansion is off (`set +H`) and no
  `!` is left where it could expand.
- **Safe to run again.** A re-run finds what the first run made
  (bootstrap's state in the bucket, the provider choice, the branch rule,
  the password file, the pin) and changes nothing; `first-dev-build` and
  `oidc-claims` then start another harmless run and `verify-tokens` another
  short lived test user.

The order is what keeps the account safe while it is half set up: the
branches and the `development` environment are protected before any role
exists, the runbook's bootstrap creates no prod role (it passes `environments=["dev"]`), the real token claims are compared
with the trust before anything relies on it, and the repository variables
that arm the deploy are set only after the owner's first apply and the pin,
so no push can run an apply with half its permissions. Production is
snapshotted once, read only (`infra/runbooks/prod-snapshot.sh --once`: the
app's full settings without credentials, `main`, the domain association,
`main`'s latest job and, apart from it, its last succeeded job (the commit
being served), and for the apex and `www` the status, headers and a hash of
the home page) and compared after the first apply, right after the first
build (the step that could change it) and at the end. A comparison can
never use old data: the snapshot removes an earlier one before any call,
builds the new one in a temporary directory, checks every call and every
output, and only then moves it into place; on any failure it exits non-zero
and the step stops before the diff.

Bootstrap uses the account's GitHub OIDC provider if another project
already registered it (AWS allows one per URL): step `github-oidc-provider`
decides, once and before the first apply, between creating it and reading
the existing one (variable `github_oidc_provider`, kept in the git-ignored
`infra/bootstrap/github-oidc-provider.auto.tfvars.json`). Bootstrap never
imports, changes or deletes a provider it does not own, and refuses one
without the `sts.amazonaws.com` audience.

1. `prerequisites` Tools, the AWS account and Region, and the commit to deploy. Expect: The chosen profile's ARN in the account you named and us-east-1 (anything else stops here), one app id, HEAD at origin/dev, and runbook.env listing PHISHAI_REPO, REPO, AWS_PROFILE, AWS_REGION, AWS_DEFAULT_REGION, EXPECTED_ACCOUNT_ID, APP_ID, DEV_URL, STATE_BUCKET, the two file paths and the TF_VAR_ values; no secret in it.

```sh
set +H
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: prerequisites" >&2; fi' EXIT
umask 077
tf=$(terraform version -json | jq -r .terraform_version)
case "$tf" in
  1.17.*) echo "Terraform $tf" ;;
  *) echo "Terraform 1.17 is required, found $tf" >&2; exit 1 ;;
esac
gh auth status
jq --version
uv --version
shasum --version
read -rp 'AWS CLI profile for the PhishAI account: ' profile
read -rp 'AWS account id to deploy to (12 digits): ' expected
if ! printf '%s\n' "$expected" | grep -Ex '[0-9]{12}' > /dev/null; then echo "not a 12 digit account id" >&2; exit 1; fi
repo_root=$(git rev-parse --show-toplevel)
cd "$repo_root"
region=$(jq -r .region infra/environments.json)
export AWS_PROFILE="$profile" AWS_REGION="$region" AWS_DEFAULT_REGION="$region"
account=$(aws sts get-caller-identity --region "$region" --query Account --output text)
if [ "$account" != "$expected" ]; then echo "profile $profile is account $account, not $expected" >&2; exit 1; fi
arn=$(aws sts get-caller-identity --region "$region" --query Arn --output text)
echo "Running as $arn in $account, $region"
git fetch origin
git checkout --detach origin/dev
repo=AmiyaI/PhishAI
app_id=$(aws amplify list-apps --region "$region" --query "apps[?repository=='https://github.com/$repo'].appId" --output text)
if ! printf '%s\n' "$app_id" | grep -Ex 'd[a-z0-9]+' > /dev/null; then echo "expected exactly one Amplify app for $repo, found: $app_id" >&2; exit 1; fi
repo_id=$(gh api "repos/$repo" --jq .id)
config="$HOME/.config/phishai"
mkdir -p "$config"
chmod 700 "$config"
read -rsp 'Alert email (not echoed): ' email
echo
printf '%s' "$email" > "$config/alert-email"
{
printf 'export %s=%q\n' PHISHAI_REPO "$repo_root" REPO "$repo" AWS_PROFILE "$profile"
printf 'export %s=%q\n' AWS_REGION "$region" AWS_DEFAULT_REGION "$region" EXPECTED_ACCOUNT_ID "$account"
printf 'export %s=%q\n' APP_ID "$app_id" DEV_URL "https://dev.$app_id.amplifyapp.com" STATE_BUCKET "phishai-tfstate-$account"
printf 'export %s=%q\n' ALERT_EMAIL_FILE "$config/alert-email" PREVIEW_PASSWORD_FILE "$config/dev-preview-password"
printf 'export %s=%q\n' TF_VAR_github_repository "$repo" TF_VAR_github_repository_id "$repo_id" TF_VAR_amplify_app_id "$app_id" TF_VAR_region "$region"
} > "$config/runbook.env"
cat "$config/runbook.env"
)
```

2. `baseline-prod` Record the production site once, before anything changes. Expect: app.json: the /<*> 404-200 rule, customHeaders "", no environment variables, basic auth and automatic branch creation off. main.json: enableAutoBuild true, no environment variables. domain.json: AVAILABLE, the apex verified false and www verified true. main-served-job.json: the commit phishai.co serves (main's last SUCCEED job); main-latest-job.json may be newer. phishai.co and www: HTTP/2 200, no content-security-policy or x-robots-tag, a body-sha256.

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: baseline-prod" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
# Taken once and read only: a re-run keeps the first baseline.
infra/runbooks/prod-snapshot.sh --once ~/phishai-baseline
cat ~/phishai-baseline/*
)
```

3. `bedrock-logging-off` Bedrock model invocation logging is off. Expect: invocation logging is off (the same check the deploy makes).

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: bedrock-logging-off" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
logging=$(aws bedrock get-model-invocation-logging-configuration --region "$AWS_REGION" --query loggingConfig --output json)
if [ "$logging" != "null" ]; then echo "Bedrock model invocation logging is configured in $AWS_REGION; the deploy refuses to run" >&2; exit 1; fi
echo "invocation logging is off"
)
```

4. `branch-protection` Protect dev and main before anything can deploy. Expect: For dev and for main, checks [{"context":"ci-ok","app_id":15368}] (GitHub Actions), approvals 0, admins true, force_pushes false, deletions false.

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: branch-protection" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
# Pull request and the ci-ok check required, for administrators too; no
# force push, no deletion. No approving review: one owner merges their
# own pull requests (infra/README.md, Who can deploy dev). Without
# app_id GitHub binds ci-ok to the app that last reported it (GitHub
# Actions), so a status posted through the API cannot stand in for it.
for branch in dev main; do
gh api -X PUT "repos/$REPO/branches/$branch/protection" --input - > /dev/null <<'JSON'
{"required_status_checks": {"strict": false, "checks": [{"context": "ci-ok"}]}, "enforce_admins": true, "required_pull_request_reviews": {"required_approving_review_count": 0, "dismiss_stale_reviews": false, "require_code_owner_reviews": false}, "restrictions": null, "allow_force_pushes": false, "allow_deletions": false}
JSON
protection=$(gh api "repos/$REPO/branches/$branch/protection")
printf '%s' "$protection" | jq -c --arg branch "$branch" '{branch: $branch, checks: .required_status_checks.checks, approvals: .required_pull_request_reviews.required_approving_review_count, admins: .enforce_admins.enabled, force_pushes: .allow_force_pushes.enabled, deletions: .allow_deletions.enabled}'
printf '%s' "$protection" | jq -e '([.required_status_checks.checks[].context] == ["ci-ok"]) and .required_pull_request_reviews.required_approving_review_count == 0 and .enforce_admins.enabled and (.allow_force_pushes.enabled | not) and (.allow_deletions.enabled | not)' > /dev/null
done
)
```

5. `github-environment-development` GitHub environment development, deployable from dev only. Expect: ["branch:dev"]: dev is the only deployment branch of development. (production, main only with required reviewers, is created at the cutover, before prod has any role.)

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: github-environment-development" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
gh api -X PUT "repos/$REPO/environments/development" --input - > /dev/null <<'JSON'
{"deployment_branch_policy": {"protected_branches": false, "custom_branch_policies": true}}
JSON
policies=$(gh api "repos/$REPO/environments/development/deployment-branch-policies" --jq '[.branch_policies[] | "\(.type):\(.name)"]')
if ! printf '%s' "$policies" | jq -e 'index("branch:dev") != null' > /dev/null; then
  gh api -X POST "repos/$REPO/environments/development/deployment-branch-policies" -f name=dev -f type=branch > /dev/null
fi
policies=$(gh api "repos/$REPO/environments/development/deployment-branch-policies" --jq '[.branch_policies[] | "\(.type):\(.name)"]')
echo "$policies"
printf '%s' "$policies" | jq -e '. == ["branch:dev"]' > /dev/null
)
```

6. `github-oidc-provider` Create GitHub's OIDC provider, or use the account's existing one. Expect: github_oidc_provider = create (the account has no GitHub provider today), or existing when another project registered it: bootstrap then only reads it. A re-run prints kept.

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: github-oidc-provider" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
# Decided once, before bootstrap's first apply, and kept in a git-ignored file.
choice_file=infra/bootstrap/github-oidc-provider.auto.tfvars.json
if [ -f "$choice_file" ]; then
  echo "kept:"
  cat "$choice_file"
else
  state=$(infra/runbooks/s3-object-exists.sh "$STATE_BUCKET" phishai/bootstrap/terraform.tfstate)
  if [ "$state" = yes ]; then echo "bootstrap is already applied but $choice_file is missing: restore it (create if bootstrap created the provider) instead of guessing" >&2; exit 1; fi
  providers=$(aws iam list-open-id-connect-providers --output json)
  github=$(printf '%s' "$providers" | jq -r '[.OpenIDConnectProviderList[].Arn | select(endswith(":oidc-provider/token.actions.githubusercontent.com"))] | join(" ")')
  choice=create
  if [ -n "$github" ]; then
    provider=$(aws iam get-open-id-connect-provider --open-id-connect-provider-arn "$github" --output json)
    if ! printf '%s' "$provider" | jq -e '.ClientIDList | index("sts.amazonaws.com") != null' > /dev/null; then echo "$github exists without the sts.amazonaws.com audience; its owner must add it (bootstrap never changes it)" >&2; exit 1; fi
    choice=existing
  fi
  jq -n --arg choice "$choice" '{github_oidc_provider: $choice}' > "$choice_file"
  echo "github_oidc_provider = $choice"
fi
)
```

7. `bootstrap-apply` Bootstrap (state bucket, OIDC provider, budget, dev's deploy roles). Expect: Creates the state bucket, the OIDC provider (unless existing), the budget phishai-monthly and, for dev only, a plan role, an apply role, a read policy, a function boundary and the log resource policy phishai-dev-api-access-log-delivery. Nothing named prod. No stack_resources yet. Prints the state bucket.

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: bootstrap-apply" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
TF_VAR_alert_email=$(cat "$ALERT_EMAIL_FILE")
export TF_VAR_alert_email
state=$(infra/runbooks/s3-object-exists.sh "$STATE_BUCKET" phishai/bootstrap/terraform.tfstate)
if [ "$state" = yes ]; then
  # A re-run after bootstrap-migrate-state: the state is in the bucket, never local again.
  rm -f infra/bootstrap/backend_override.tf
  terraform -chdir=infra/bootstrap init -reconfigure -backend-config=backend/bootstrap.s3.tfbackend -backend-config="bucket=$STATE_BUCKET"
else
  printf 'terraform {\n  backend "local" {}\n}\n' > infra/bootstrap/backend_override.tf
  terraform -chdir=infra/bootstrap init
fi
terraform -chdir=infra/bootstrap apply -var 'environments=["dev"]'
bucket=$(terraform -chdir=infra/bootstrap output -raw state_bucket)
if [ "$bucket" != "$STATE_BUCKET" ]; then echo "state bucket $bucket, expected $STATE_BUCKET" >&2; exit 1; fi
echo "state bucket $bucket"
)
```

8. `bootstrap-migrate-state` Move bootstrap's state into the bucket. Expect: Terraform copies the state to the s3 backend (answer yes), and only once it is in the bucket the local copies are removed. A re-run reports nothing to migrate.

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: bootstrap-migrate-state" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
rm -f infra/bootstrap/backend_override.tf
terraform -chdir=infra/bootstrap init -migrate-state -backend-config=backend/bootstrap.s3.tfbackend -backend-config="bucket=$STATE_BUCKET"
state=$(infra/runbooks/s3-object-exists.sh "$STATE_BUCKET" phishai/bootstrap/terraform.tfstate)
if [ "$state" != yes ]; then echo "bootstrap's state is not in the bucket; the local state is kept" >&2; exit 1; fi
rm -f infra/bootstrap/terraform.tfstate infra/bootstrap/terraform.tfstate.backup
echo "bootstrap's state is in s3://$STATE_BUCKET/phishai/bootstrap/terraform.tfstate"
)
```

9. `oidc-subject-template` Make the OIDC subject carry what the trust policies check. Expect: {"use_default":false,"use_immutable_subject":false,"include_claim_keys":["repo","repository_id","context","workflow_ref"]}

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: oidc-subject-template" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
keys=$(terraform -chdir=infra/bootstrap output -json github_oidc_subject_claim_keys)
printf '%s' "$keys" | jq '{use_default: false, use_immutable_subject: false, include_claim_keys: .}' | gh api -X PUT "repos/$REPO/actions/oidc/customization/sub" --input - > /dev/null
template=$(gh api "repos/$REPO/actions/oidc/customization/sub")
printf '%s' "$template" | jq -c '{use_default, use_immutable_subject, include_claim_keys}'
printf '%s' "$template" | jq -e --argjson keys "$keys" '.use_default == false and (.use_immutable_subject // false) == false and .include_claim_keys == $keys' > /dev/null
)
```

10. `oidc-claims` Compare real token claims with the trust policies (claims only, never a token). Expect: subjects match the trust policies' format, and job_workflow_ref equals workflow_ref. The roles expect the same two subjects with .github/workflows/deploy.yml in place of oidc-claims.yml (infra/bootstrap/iam.tf). job_workflow_ref must be present and equal workflow_ref in every job, because the roles require it (infra/README.md, Deploy roles). If gh workflow run answers 404, the workflow has not run on dev yet; it runs once when it lands there.

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: oidc-claims" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
since=$(date -u +%Y-%m-%dT%H:%M:%SZ)
gh workflow run oidc-claims.yml --repo "$REPO" --ref dev
run=$(infra/runbooks/wait-for-run.sh oidc-claims.yml "$since")
gh run watch "$run" --repo "$REPO" --exit-status > /dev/null
log=$(gh run view "$run" --repo "$REPO" --log)
printf '%s\n' "$log" | grep -oE '"(sub|workflow_ref|job_workflow_ref|environment)": "[^"]*"'
workflow="$REPO/.github/workflows/oidc-claims.yml@refs/heads/dev"
prefix="repo:$REPO:repository_id:$TF_VAR_github_repository_id"
expected=$(printf '%s\n' "$prefix:ref:refs/heads/dev:workflow_ref:$workflow" "$prefix:environment:development:workflow_ref:$workflow" | sort)
actual=$(printf '%s\n' "$log" | grep -oE '"sub": "[^"]*"' | sed -E 's/"sub": "(.*)"/\1/' | sort)
if [ "$actual" != "$expected" ]; then
  printf 'SUBJECT MISMATCH, do not continue: the trust would reject the deploy.\nexpected:\n%s\nactual:\n%s\n' "$expected" "$actual" >&2
  exit 1
fi
# The roles also require job_workflow_ref to be the deploy workflow
# (infra/bootstrap/iam.tf): in an ordinary job it must be present and equal
# workflow_ref, in every job printed.
workflow_refs=$(printf '%s\n' "$log" | grep -oE '"workflow_ref": "[^"]*"' | sed -E 's/"workflow_ref": "(.*)"/\1/' | sort)
job_workflow_refs=$(printf '%s\n' "$log" | grep -oE '"job_workflow_ref": "[^"]*"' | sed -E 's/"job_workflow_ref": "(.*)"/\1/' | sort)
if [ -z "$job_workflow_refs" ] || [ "$job_workflow_refs" != "$workflow_refs" ]; then
  printf 'JOB_WORKFLOW_REF MISMATCH, do not continue: the roles require it to equal workflow_ref.\nworkflow_ref:\n%s\njob_workflow_ref:\n%s\n' "$workflow_refs" "$job_workflow_refs" >&2
  exit 1
fi
echo "subjects match the trust policies' format, and job_workflow_ref equals workflow_ref"
)
```

11. `github-secrets` Repository secrets (alert email, dev preview password). Expect: ALERT_EMAIL and SITE_BASIC_AUTH_PASSWORD_DEV are listed (names only); the password file exists with mode -rw-------. Secrets arm nothing on their own.

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: github-secrets" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
umask 077
# Generated once, straight into the file, never printed; a re-run keeps it.
if [ ! -s "$PREVIEW_PASSWORD_FILE" ]; then
  openssl rand -base64 30 | tr -d '/+=\n' | cut -c1-24 | tr -d '\n' > "$PREVIEW_PASSWORD_FILE"
fi
chmod 600 "$PREVIEW_PASSWORD_FILE"
PREVIEW_PW=$(cat "$PREVIEW_PASSWORD_FILE")
if [ "${#PREVIEW_PW}" -ne 24 ]; then echo "$PREVIEW_PASSWORD_FILE does not hold a 24 character password" >&2; exit 1; fi
echo "The dev preview password (user preview) is in $PREVIEW_PASSWORD_FILE; copy it into your password manager from there."
gh secret set SITE_BASIC_AUTH_PASSWORD_DEV --repo "$REPO" < "$PREVIEW_PASSWORD_FILE"
gh secret set ALERT_EMAIL --repo "$REPO" < "$ALERT_EMAIL_FILE"
gh secret list --repo "$REPO"
)
```

12. `dev-first-apply` First apply of dev with owner credentials. Expect: Only creates (no update, no delete, no import), all named phishai-dev-* or api-dev.<domain>, plus aws_amplify_branch.site for branch dev. The jq check prints true. production unchanged.

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: dev-first-apply" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
(cd backend && ./scripts/build_lambda.sh)
TF_VAR_alert_email=$(cat "$ALERT_EMAIL_FILE")
TF_VAR_site_basic_auth_password=$(cat "$PREVIEW_PASSWORD_FILE")
TF_VAR_release_commit=$(git rev-parse HEAD)
export TF_VAR_alert_email TF_VAR_site_basic_auth_password TF_VAR_release_commit
terraform -chdir=infra init -reconfigure -backend-config=backend/dev.s3.tfbackend -backend-config="bucket=$STATE_BUCKET"
terraform -chdir=infra plan -var-file=environments/dev.tfvars -out=dev.tfplan
plan=$(terraform -chdir=infra show -json dev.tfplan)
printf '%s' "$plan" | jq -r '.resource_changes[] | select(.change.actions != ["no-op"]) | "\(.change.actions | join(",")) \(.address)"'
# No app level change, no branch but dev, nothing deleted.
printf '%s' "$plan" | jq -e '[.resource_changes[] | select(.type == "aws_amplify_app" or (.type == "aws_amplify_branch" and .change.after.branch_name != "dev") or (.change.actions | index("delete") != null))] | length == 0'
terraform -chdir=infra apply dev.tfplan
infra/runbooks/prod-snapshot.sh ~/phishai-after-dev-first-apply
if diff -r ~/phishai-baseline ~/phishai-after-dev-first-apply; then
  echo "production unchanged"
else
  echo "PRODUCTION CHANGED: stop here and follow infra/README.md, Rollback" >&2
  exit 1
fi
)
```

13. `confirm-sns` Confirm the dev alarm subscription. Expect: the alarm subscription of phishai-dev-alerts is confirmed (until the email is confirmed the step fails and says so).

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: confirm-sns" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
subscriptions=$(aws sns list-subscriptions-by-topic --region "$AWS_REGION" --topic-arn "arn:aws:sns:$AWS_REGION:$EXPECTED_ACCOUNT_ID:phishai-dev-alerts" --query 'Subscriptions[].SubscriptionArn' --output json)
if printf '%s' "$subscriptions" | jq -e 'length == 0 or index("PendingConfirmation") != null' > /dev/null; then
  echo "Open the 'AWS Notification - Subscription Confirmation' email for phishai-dev-alerts, confirm it, then run this step again." >&2
  exit 1
fi
echo "the alarm subscription of phishai-dev-alerts is confirmed"
)
```

14. `bootstrap-pin-dev` Re-apply bootstrap to pin the dev apply role to what the first apply created. Expect: stack_resources now pins: dev. The apply adds github-phishai-dev-apply-stack-resources and attaches it to the dev apply role, and the dev read policy gains the pinned reads. Nothing else changes; a re-run plans no change.

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: bootstrap-pin-dev" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
TF_VAR_alert_email=$(cat "$ALERT_EMAIL_FILE")
export TF_VAR_alert_email
terraform -chdir=infra init -reconfigure -backend-config=backend/dev.s3.tfbackend -backend-config="bucket=$STATE_BUCKET" > /dev/null
# Merges dev's entry into the git-ignored stack-resources.auto.tfvars.json, keeping every other environment's.
terraform -chdir=infra output -json apply_role_scope | infra/bootstrap/scripts/merge-stack-resources.sh dev
terraform -chdir=infra/bootstrap apply -var 'environments=["dev"]'
)
```

15. `github-variables` Repository variables for dev, which arm its deploy (prod's stay unset until its cutover). Expect: ["AMPLIFY_APP_ID","AWS_APPLY_ROLE_ARN_DEV","AWS_PLAN_ROLE_ARN_DEV","TF_STATE_BUCKET"]: no AWS_*_ROLE_ARN_PROD.

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: github-variables" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
# Last of the setup: from here a push to dev deploys. Not the *_PROD role
# variables (this runbook's bootstrap creates no prod role either):
# without them a push to main stops at the deploy's first job
# (infra/README.md, First deploy of prod).
terraform -chdir=infra/bootstrap output -json github_repository_variables \
  | jq -r 'to_entries[] | select(.key | endswith("_PROD") | not) | "\(.key)\t\(.value)"' \
  | while IFS=$'\t' read -r name value; do gh variable set "$name" --repo "$REPO" --body "$value"; done
names=$(gh variable list --repo "$REPO" --json name --jq '[.[].name] | sort')
echo "$names"
printf '%s' "$names" | jq -e '. == ["AMPLIFY_APP_ID", "AWS_APPLY_ROLE_ARN_DEV", "AWS_PLAN_ROLE_ARN_DEV", "TF_STATE_BUCKET"]' > /dev/null
)
```

16. `first-dev-build` First build of the dev site, through the deploy workflow. Expect: Select environment picks dev/development, the plan shows only the dev branch's update (PHISHAI_RELEASE_COMMIT) or nothing, the apply passes the reviewed plan check, and the Amplify job of branch dev ends SUCCEED. If the workflow cannot run yet, start the build by hand with aws amplify start-job --region us-east-1 --app-id "$APP_ID" --branch-name dev --job-type RELEASE --query jobSummary.jobId.

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: first-dev-build" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
since=$(date -u +%Y-%m-%dT%H:%M:%SZ)
gh workflow run deploy.yml --repo "$REPO" --ref dev
# The run this dispatch started, not the failed one from the merge.
run=$(infra/runbooks/wait-for-run.sh deploy.yml "$since")
gh run watch "$run" --repo "$REPO" --exit-status
)
```

17. `verify-prod-after-first-build` Production is unchanged right after the first dev build. Expect: production unchanged. This is the step that would show dev's build reaching phishai.co (assumptions A4 and A2): a content-security-policy or x-robots-tag on phishai.co or www, another status, another body-sha256, or any change in app.json, main.json, domain.json or main's jobs. Any difference, roll back before anything else.

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: verify-prod-after-first-build" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
infra/runbooks/prod-snapshot.sh ~/phishai-after-first-dev-build
if diff -r ~/phishai-baseline ~/phishai-after-first-dev-build; then
  echo "production unchanged"
else
  echo "PRODUCTION CHANGED: roll back now, infra/README.md, Rollback" >&2
  exit 1
fi
)
```

18. `verify-api` The dev API answers a public demo route, with CORS for the dev site only. Expect: status 200; allowed origin for the dev site: DEV_URL; for phishai.co: none.

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: verify-api" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
url="https://api-dev.phishai.co/v1/demo/scenarios?type=email"
code=$(curl -sS -o /dev/null -w '%{http_code}' "$url")
dev_headers=$(curl -sS -o /dev/null -D - -H "Origin: $DEV_URL" "$url")
prod_headers=$(curl -sS -o /dev/null -D - -H "Origin: https://phishai.co" "$url")
dev_allowed=$(printf '%s' "$dev_headers" | tr -d '\r' | awk 'tolower($0) ~ /^access-control-allow-origin:/ { sub(/^[^:]*: */, ""); print }')
prod_allowed=$(printf '%s' "$prod_headers" | tr -d '\r' | awk 'tolower($0) ~ /^access-control-allow-origin:/ { sub(/^[^:]*: */, ""); print }')
echo "status $code; allowed origin for the dev site: $dev_allowed; for phishai.co: ${prod_allowed:-none}"
if [ "$code" != 200 ] || [ "$dev_allowed" != "$DEV_URL" ] || [ -n "$prod_allowed" ]; then echo "expected 200, the dev site allowed and phishai.co not" >&2; exit 1; fi
)
```

19. `verify-site` The dev site loads, behind basic auth. Expect: without credentials: 401; app roots with them: 1. On a phone, the browser asks for the user name (preview) and password once.

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: verify-site" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
PREVIEW_PW=$(cat "$PREVIEW_PASSWORD_FILE")
anonymous=$(curl -sS -o /dev/null -w '%{http_code}' "$DEV_URL/")
# The password reaches curl on stdin (-K -), never as an argument.
page=$(printf 'user = "preview:%s"\n' "$PREVIEW_PW" | curl -K - -sS "$DEV_URL/")
roots=$(printf '%s' "$page" | awk 'index($0, "<div id=\"root\"></div>") { n++ } END { print n + 0 }')
echo "without credentials: $anonymous; app roots with them: $roots"
if [ "$anonymous" != 401 ] || [ "$roots" != 1 ]; then echo "expected 401 and 1" >&2; exit 1; fi
)
```

20. `verify-audio` A demo call recording is served as audio. Expect: 200 audio/mpeg (not text/html).

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: verify-audio" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
PREVIEW_PW=$(cat "$PREVIEW_PASSWORD_FILE")
result=$(printf 'user = "preview:%s"\n' "$PREVIEW_PW" | curl -K - -sS -o /dev/null -w '%{http_code} %{content_type}' "$DEV_URL/voiceovers/demo-voice-01.mp3")
echo "$result"
if [ "$result" != "200 audio/mpeg" ]; then echo "expected 200 audio/mpeg" >&2; exit 1; fi
)
```

21. `verify-headers` Security headers, dev's API in the policy, and noindex. Expect: All eight headers; content-security-policy has connect-src https://api-dev.phishai.co https://cognito-idp.us-east-1.amazonaws.com; x-robots-tag is noindex, nofollow. If connect-src names api.phishai.co instead, Amplify read customHttp.yml before the build (infra/README.md, Hosting, assumption A3).

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: verify-headers" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
PREVIEW_PW=$(cat "$PREVIEW_PASSWORD_FILE")
headers=$(printf 'user = "preview:%s"\n' "$PREVIEW_PW" | curl -K - -sS -D - -o /dev/null "$DEV_URL/")
security=$(printf '%s' "$headers" | tr -d '\r' | awk 'tolower($0) ~ /^(content-security-policy|strict-transport-security|x-content-type-options|x-frame-options|referrer-policy|permissions-policy|cross-origin-opener-policy|x-robots-tag):/')
echo "$security"
count=$(printf '%s\n' "$security" | awk 'NF { n++ } END { print n + 0 }')
csp=$(printf '%s\n' "$security" | awk 'tolower($0) ~ /^content-security-policy:/')
robots=$(printf '%s\n' "$security" | awk 'tolower($0) ~ /^x-robots-tag:/')
case "$csp" in
  *"connect-src https://api-dev.phishai.co https://cognito-idp.us-east-1.amazonaws.com;"*) ;;
  *) echo "connect-src does not name dev's API (assumption A3)" >&2; exit 1 ;;
esac
case "$robots" in
  *"noindex, nofollow"*) ;;
  *) echo "x-robots-tag is not noindex, nofollow" >&2; exit 1 ;;
esac
if [ "$count" != 8 ]; then echo "expected the eight security headers, found $count" >&2; exit 1; fi
)
```

22. `verify-deep-link` A deep link serves the deployed index (strict; SPA_REWRITE_APPLIED=no tolerates the legacy 404 until the production cutover). Expect: Strict (the default): `/app/progress` and `/app/progress/` each print 200 text/html with no redirect and the deployed index. With `SPA_REWRITE_APPLIED=no` exported (only until the production cutover, when it is removed): one redirect that only adds or drops the trailing slash of the same address, and status 404, are accepted and printed as KNOWN GAP. In both modes the body must be the deployed index: the one app root and the same hashed entry script as the home page. Any other redirect, status, content type or body, a cross-origin redirect or a transport error fails (infra/runbooks/check-site-routes.sh).

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: verify-deep-link" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
PREVIEW_PW=$(cat "$PREVIEW_PASSWORD_FILE")
# The rewrite rule of infra/hosting.tf replaces the app's legacy /<*> to
# /index.html 404-200 rule with prod's first apply, the production cutover. By
# default this step is strict: the deep link, with and without the trailing
# slash, must answer 200 with no redirect and serve the deployed index. Until
# the cutover that fails (the legacy rule is inferred to redirect to the trailing
# slash and answer 404; the cutover's step 7 verifies the final behaviour).
# Export SPA_REWRITE_APPLIED=no before this step to tolerate exactly that
# known gap for now; at the cutover stop exporting it (step 7 of
# First deploy of prod), and this step is strict again.
case "${SPA_REWRITE_APPLIED:-yes}" in
  yes) mode=strict ;;
  no)
    mode=legacy-gap
    echo "SPA_REWRITE_APPLIED=no: tolerating the legacy 404-200 rule's 404 on a deep link until the production cutover"
    ;;
  *) echo "SPA_REWRITE_APPLIED must be yes or no" >&2; exit 1 ;;
esac
printf 'user = "preview:%s"\n' "$PREVIEW_PW" | infra/runbooks/check-site-routes.sh "$DEV_URL" /app/progress "$mode"
)
```

23. `verify-tokens` The API rejects an ID token and accepts an access token. Expect: id token: 403 (the authorizer's insufficient scope answer; any 200 is a failure); access token: 200.

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: verify-tokens" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
POOL=$(terraform -chdir=infra output -raw user_pool_id)
CLIENT=$(terraform -chdir=infra output -raw user_pool_client_id)
stamp=$(date +%s)
TEST_USER="dev-check+$stamp@example.com"
random=$(openssl rand -hex 12)
TEST_PW='Aa1!'"$random"
# The test user is deleted however the step ends.
trap 'rc=$?; aws cognito-idp admin-delete-user --region "$AWS_REGION" --user-pool-id "$POOL" --username "$TEST_USER"; if [ "$rc" != 0 ]; then echo "STEP FAILED: verify-tokens" >&2; fi; exit "$rc"' EXIT
aws cognito-idp admin-create-user --region "$AWS_REGION" --user-pool-id "$POOL" --username "$TEST_USER" --message-action SUPPRESS --user-attributes Name=email,Value="$TEST_USER" Name=email_verified,Value=true > /dev/null
aws cognito-idp admin-set-user-password --region "$AWS_REGION" --user-pool-id "$POOL" --username "$TEST_USER" --password "$TEST_PW" --permanent
# SRP sign in, as the site signs in (the client allows SRP only). The password reaches Python in its environment.
TOKENS=$(POOL=$POOL CLIENT=$CLIENT TEST_USER=$TEST_USER TEST_PW=$TEST_PW uv run --no-project --with pycognito==2024.5.1 python -c 'import os; from pycognito import Cognito; u = Cognito(os.environ["POOL"], os.environ["CLIENT"], username=os.environ["TEST_USER"]); u.authenticate(password=os.environ["TEST_PW"]); print(u.id_token, u.access_token)')
read -r ID_TOKEN ACCESS_TOKEN <<< "$TOKENS"
url=https://api-dev.phishai.co/v1/me/progress
id_code=$(printf 'header = "Authorization: Bearer %s"\n' "$ID_TOKEN" | curl -K - -sS -o /dev/null -w '%{http_code}' "$url")
access_code=$(printf 'header = "Authorization: Bearer %s"\n' "$ACCESS_TOKEN" | curl -K - -sS -o /dev/null -w '%{http_code}' "$url")
echo "id token: $id_code; access token: $access_code"
if [ "$id_code" != 403 ] || [ "$access_code" != 200 ]; then echo "expected 403 and 200" >&2; exit 1; fi
)
```

24. `verify-prod-unchanged` main and phishai.co are exactly as before. Expect: production unchanged. Any difference in app.json, main.json, domain.json, main's jobs or phishai.co's and www's status, headers or content means the dev deploy touched production; stop and see infra/README.md, Rollback.

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: verify-prod-unchanged" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
infra/runbooks/prod-snapshot.sh ~/phishai-after
if diff -r ~/phishai-baseline ~/phishai-after; then
  echo "production unchanged"
else
  echo "PRODUCTION CHANGED: follow infra/README.md, Rollback" >&2
  exit 1
fi
)
```

25. `dev-subdomain` Optional, later - serve dev at dev.<domain> as well. Expect: https://dev.phishai.co serves the dev branch behind the same basic auth; the apex and www keep their domainStatus AVAILABLE and their verified values from the baseline; verify-prod-unchanged then differs only in domain.json's added dev entry.

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: dev-subdomain" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
echo "Only after every check above passes. Follow infra/README.md, The dev subdomain (it edits the phishai.co domain association, which production uses)."
)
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

Until step 2 below is applied, prod has no deploy role at all (bootstrap's
`environments` default was `["dev"]` until the reviewed change of that step,
which made it `["dev", "prod"]`), so nothing can deploy it. Two things follow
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
   `["dev", "prod"]`; this change is made, `tests/environments.tftest.hcl`),
   then apply bootstrap from that change's head: prod's roles, read policy,
   boundary and access log delivery policy appear. Of dev, only the apply
   role's inline policy `terraform-apply` changes, in place: its
   `DenyBoundaryChanges` deny lists every provisioned environment's
   boundary, so it gains prod's (a deny, nothing is granted). Read the plan
   (`terraform plan -out=tfplan`) before the apply: it must show prod's
   resources as additions, that one in place update of dev and nothing else.
   From this step until the pin (step 4), prod's apply role holds: prod's
   state prefix (read, write, delete); create and delete of prod's table,
   audio bucket, function and function role, log groups, alarms, alerts
   topic and scheduled rules; changes to the API host's DNS records
   (`api.<domain>` and its validation records); and `amplify:UpdateApp` on
   the live app and `UpdateBranch`/`StartJob` on `main`. The user pool,
   guardrail, HTTP API and certificate grants arrive only with the pin;
   before it neither of prod's roles can even read them. The barriers in the
   meantime are in AWS and GitHub, not in the unset role variables (those
   only stop `deploy.yml`'s first job): the roles' trust policies accept
   only `deploy.yml` as committed on `main` with a matching
   `job_workflow_ref`; `main`'s branch protection (a change merged to `main`
   could name the predictable role ARN); and, for the apply role only, the
   `production` environment's required reviewers. The plan role has no
   approval gate, as dev's has none, and is read only. Hence step 1 comes
   first, and the role variables are set only after the pin (step 5).
3. Build the Lambda zip,
   `terraform -chdir=infra init -reconfigure -backend-config=backend/prod.s3.tfbackend -backend-config="bucket=$STATE_BUCKET"`,
   `terraform -chdir=infra plan -var-file=environments/prod.tfvars -out=prod.tfplan`
   (check it shows the app and `main` as imports with in place updates and
   no replacement, and the app's rewrites replaced: the legacy `/<*>`
   `404-200` rule goes, the three rewrites of `hosting.tf` come: the app shell
   under `/app` and the custom 404 page),
   `terraform -chdir=infra apply prod.tfplan`.
4. Pin prod: `terraform -chdir=infra output -json apply_role_scope | infra/bootstrap/scripts/merge-stack-resources.sh prod`
   (dev's entry is kept), then apply bootstrap.
5. Only now set `AWS_PLAN_ROLE_ARN_PROD` and `AWS_APPLY_ROLE_ARN_PROD` from
   `github_repository_variables`; until both are set a push to `main` stops
   at the deploy's first job.
6. Start `main`'s build through the deploy (it waits for the production
   approval).
7. Verify the rewrite rule replaced the legacy one (the check the dev deploy
   cannot make while `SPA_REWRITE_APPLIED=no` tolerates the legacy 404).
   Once the build is published, stop exporting `SPA_REWRITE_APPLIED` (so
   `verify-deep-link` is strict again; re-run it) and run the same check
   against production. It follows no redirect and exits non-zero unless both
   `/app/progress` and `/app/progress/` answer `200 text/html` with the
   deployed index and the demo recording answers `200 audio/mpeg`:

   ```sh
   unset SPA_REWRITE_APPLIED
   infra/runbooks/check-site-routes.sh https://phishai.co /app/progress strict /voiceovers/demo-voice-01.mp3 audio/mpeg < /dev/null
   ```

   Any 301, 404, 5xx, another body or a transport error fails it: the legacy
   rule is still there (or the rewrite does not behave as inferred). Compare
   the app's rewrites and redirects in the Amplify console with `custom_rule`
   in `infra/hosting.tf` and follow [Rollback](#rollback) if the site is
   affected.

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

1. **Select environment** (`config`) first runs the release gates (below),
   then looks the branch up in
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
   unless the change list is the one the plan job showed (resources, actions
   and the names of the attributes an update changes), applies, checks what
   AWS now runs (below), then builds and publishes the environment's site
   branch.

**Reviewing a plan that changes the function's environment.** The function's
`environment` holds `WAITLIST_NETWORK_KEY`, a sensitive value, so Terraform
treats the whole `environment` block as sensitive: the plan log and
`plan-changes.json` show only that `aws_lambda_function.api` changes
`environment`, never which variable, for any change to it (a mode switch, a
quota, the cap). That is accepted, so the key never reaches a log. To see
what changes: the pull request's diff of `environments/<env>.tfvars` (and of
`lambda.tf`) is the list of variables that move; a mode switch also shows in
the plan as the user pool's `allow_admin_create_user_only` and the site
branch's `VITE_SIGNUP_MODE`. After the apply, the live function check prints
the function's variable names (never values), and the command under
[Function cannot start](#function-cannot-start) lists them by hand.

After the apply, and before the site is built, three checks
(`.github/scripts/deploy_guards.py`, tested by
`.github/scripts/test_deploy_guards.py`) must pass. A backend that did not
converge or does not answer never gets a new site; the previous one stays
live. Each prints names and verdicts, never values.

1. **Converge.** `terraform plan -detailed-exitcode` right after the apply
   must have nothing left to change. One difference is excused, in one shape
   only: `aws_amplify_branch.site` (that exact address), an in-place update
   whose only changed attribute is `basic_auth_credentials`, with basic auth
   on before and after and known, non-empty credentials on both sides.
   Amplify returns the credentials transformed, so the provider (v6.73)
   shows that on every dev plan (`ALLOWED_PERSISTENT_DIFFS`, with its
   proof). Anything else fails: another branch, the credentials removed,
   emptied or unknown, basic auth turned off, another attribute beside them,
   a replace or an import. The cost: a preview password change cannot be
   verified by this check ([Access to dev](#access-to-dev) says how to
   check it by hand). This check is what makes a change planned again on
   every deploy impossible to miss: the reviewed plan check compares two
   plans made before the apply, so a phantom change passes it every time,
   but it cannot survive this check.
2. **Live function.** `get-function-configuration` must have no
   `Environment.Error`, state `Active`, last update `Successful`, and exactly
   the environment variable names of `function-contract.json`.
3. **Smoke test.** `GET /v1/demo/scenarios?type=email` (the demo is served
   from the package: no model or speech call) must answer 200 with
   scenarios, and `GET /v1/me/progress` without a token must get the JWT
   authorizer's refusal: 401, `WWW-Authenticate: Bearer` and
   `{"message":"Unauthorized"}`. A 401 from the function itself (problem
   details, code `unauthenticated`) fails: the route has lost its
   authorizer. A 5xx, a gateway error body (`{"message": ...}`) on the
   public route, or any other answer fails after six attempts ten seconds
   apart, each with a 30 second timeout, which covers a cold start. The two
   routes are checked one after the other, so the worst case is 2 x 230
   seconds, 7 minutes 40 seconds (`SMOKE_BUDGET_SECONDS`); the step's own
   limit of 9 minutes is the hard stop. That every signed-in route has the
   authorizer is pinned by `tests/security.tftest.hcl`, and the converge
   check proves the live routes match the code.

A failed check says which of the sections below to follow.

### Deploy did not converge

The converge check lists each resource and attribute still planned. If the
same change appears in every deploy's plan (the step summary lists it), the
deploy roles cannot read or write what they manage, and the apply reports
success without changing it. Find the denial in CloudTrail (read only, owner
credentials), for the last run's sessions:

```sh
aws cloudtrail lookup-events --region us-east-1 --lookup-attributes AttributeKey=EventName,AttributeValue=Decrypt --max-results 20 --query 'Events[].CloudTrailEvent' --output json | jq -r '.[] | fromjson | select(.errorCode != null) | [.eventTime, .userIdentity.sessionContext.sessionIssuer.userName, .userIdentity.invokedBy, .errorCode] | @tsv'
```

Use the event name the plan points at (`Decrypt` for a function's
environment). Fix the role in `infra/bootstrap/iam.tf` with a test, have it
reviewed, apply bootstrap (owner), then run the deploy again
([Changing bootstrap](#changing-bootstrap)). A change that differs only
once (state or AWS changed between the apply and the check) passes on the
next run.

### Function cannot start

Signs: the live function check reports `Environment.Error` or missing
variable names; the smoke test sees 500 `{"message":"Internal Server
Error"}` from the public route; the `<project>-<env>-api-errors` alarm is
in ALARM (the health canary fails every minute); the function's log shows
`ConfigurationError` at import. To see the live variable names (never the
values):

```sh
aws lambda get-function-configuration --region us-east-1 --function-name "phishai-$ENV-api" --query '{error: Environment.Error.ErrorCode, names: keys(Environment.Variables || `{}`)}' --output json
```

- `error` is set (`AccessDeniedException` or a KMS error): the caller
  cannot use the function's key. Run it with owner credentials too: if the
  owner sees no error, it is the deploy roles (see the section above and
  `docs/incidents.md`). Deploys cannot repair the function until bootstrap
  is fixed and applied.
- Names are missing: the environment was not written. Restore it with
  owner credentials by the local apply in this section's parent,
  [Deploy](#deploy), for that environment (the plan must show only the
  environment's variables and the site branch's release commit), then
  confirm the smoke test's two calls by hand:

```sh
curl -sS -o /dev/null -w '%{http_code}\n' "https://$API_HOST/v1/demo/scenarios?type=email"   # 200
curl -sS -D - -o /dev/null "https://$API_HOST/v1/me/progress" | grep -iE '^HTTP|^www-authenticate'   # 401 and www-authenticate: Bearer
```

`API_HOST` is `api-dev.<domain>` for dev, `api.<domain>` for prod
(`environments.json`). The error alarm returns to OK within five minutes of
the canary succeeding again.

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
aws amplify start-job --region us-east-1 --app-id "$TF_VAR_amplify_app_id" --branch-name "$(terraform output -raw site_branch_name)" --job-type RELEASE --query jobSummary.jobId --output text
```

The build publishes only if the branch is still at `$TF_VAR_release_commit`.
After an environment's first apply, confirm its SNS subscription email.

After deploying, check that a missing cached clip reads as 404 for the
function role (the backend fails the request on any other answer): request
audio for a voice scenario that has not been synthesized yet and confirm a
200 with an audio URL, not a 500.

### Release gates

Some contract versions may reach a branch only once a precondition holds.
`api/release-gates.json` lists them: the branch, the first contract version
held back (`fromContract`), what must be true (`requires`), the records the
precondition is checked with (`probe`) and, when the owner records one, a
release (`metBy`). `.github/scripts/release_gates.py` reads the contract
version from `api/openapi.yaml` and fails, with what to do, any change headed
to that branch at `fromContract` or later while the precondition does not
hold. CI runs it on every pull request and push (the `Release gates` job,
which `ci-ok` needs, so a pull request into `main` cannot merge), and the
deploy's first job runs it before it selects an environment, so a push to
`main` that bypassed a pull request deploys nothing either. `dev` is never
held back.

The one gate today holds `main`, from contract 1.7.0, to this: what the
change can store is what the release a rollback returns to can read and write
back (`docs/architecture.md`, Stored records). Three checks, each against that
release:

- **The stored schema.** `api/compatibility/stored-schema.json` (the gate's
  `schema`) is the JSON Schema of every model the table stores, in validation
  and serialization mode, with each model's configuration, each field's
  exclusion rules and serialization alias, and a fingerprint of its custom
  validators (what a `functools.partial` binds and a closure captures too),
  and the adapter's raw layout (every item attribute it writes, by key
  space), generated from the models (`backend/tests/stored_schema.py`; a backend test fails
  while it is stale). The gate compares the change's file with the one
  committed at the release a rollback returns to. Identical, it passes.
  Different, it fails, printing the difference definition by definition and
  the two-step rule, unless the gate's `schemaChanges` holds an entry for
  exactly that pair of fingerprints: `from` (the release's) and `to` (the
  change's), `changed` (exactly the definitions the difference changes),
  `rollbackSafe` (the reviewed statement of why a rollback across it is
  safe) and `decidedBy` (who decided: the owner). The gate prints that entry
  with the statement left to fill in, and refuses a placeholder (`TODO`,
  `TBD`, `n/a`) or a statement shorter than 40 characters and 6 words. The
  machine detects a change to what the models declare; whether a rollback
  across it is safe is the owner's judgement, recorded there. Three optional
  fields open the one-release paths (`docs/architecture.md`, Stored records,
  Two-step changes), each checked by the gate: `readsOnly` (a limit widened
  for reading only, with the release's bound), `independentRoots` (a new
  item type in a key space the release never reads) and `probeDifferences`
  (differences in meaning the owner reviewed, by the probe's path). The gate binds
  the entry to that one change but cannot tell who wrote it: the owner's
  review of `api/release-gates.json` in the pull request is the control.
- **The round trip.** The probe (`.github/scripts/compat_probe.py`) extracts
  the release's own `backend/`, installs its locked runtime dependencies the
  way the Lambda package is built (exported from its own `uv.lock`, hash
  checked, binary wheels only, into a fresh environment; its own source is
  imported, never built; nothing touches AWS) and has its stored models read
  every record in every other file under `api/compatibility/`, through its
  own storage boundary, and write each back. Each file says what it expects:
  `progression-1.7.0.json` *known* (every field known at every depth, each
  record written back unchanged); `future-records.json` *kept* (every
  tolerant stored model with unknown fields at every depth, also under
  declared fields' Python names, and the fields of spaced revisits and
  content quality, written back with every field unchanged and nothing
  added). `backend/tests/unit/test_compatibility_probe.py` builds both and
  fails when one is stale. A release that refuses a record, does not know a
  field of a known record, or reads one and drops or adds something, fails
  with the file, the record and the paths.
- **The raw-items probe.** `api/compatibility/stored-items.json` (the gate's
  `items`) is every DynamoDB item the change's deterministic journey stores,
  attribute values exactly as stored, boundary records at every limit
  included (`backend/tests/stored_items_journey.py`; a backend test fails
  while it is stale). The release's environment above also holds its
  `probe` dependency group (moto, from the same lockfile, hash checked), and
  the probe runs that release's own reader (`backend/tests/stored_items.py`,
  `read_back`): the items loaded into moto, every document read and written
  back as stored, every item read through the release's adapter, the
  journey's views computed through its services, and a read-modify-write of
  each kind of document through its adapter leaving the raw items unchanged
  but for what that write changes. Then meaning: its read paths and
  conditional writes (quota consumed at the limit, a repeat waitlist join,
  a reservation, a claim takeover) must return from the same items exactly
  what the change's journey recorded they return in the change
  (`expected`), but for the acknowledged `probeDifferences`. A failure
  names the item and the attribute, or the path of the difference. A
  release without the reader (or without the `probe` group) fails closed.

Which release is probed:

- **The release a rollback returns to** is `main`'s commit before the change:
  the pull request's base, or, in the deploy run of a push, the pushed
  commit's first parent. Nothing needs recording for it.
- **Before any release of the backend is on `main`** (today: `main` still
  holds the earlier app, and prod serves none of this backend) there is
  nothing to roll back to: no schema to compare, and the change's own backend
  must pass the round trip and read its own raw items instead, so the first release to reach `main` is
  one the next can roll back to. Since `dev` carries the tolerant readers,
  that first release does.
- **`metBy`, when the owner records it.** The gate cannot see what prod
  serves. When that is not `main`'s commit before the change (after a
  rollback, or a prod deploy that did not finish), the owner records the
  release prod serves, in the pull request that promotes the change:
  `"metBy": {"contract": "<its version>", "commit": "<40 hex characters>"}`.
  The gate checks that the commit is on `main` and carries that contract
  version, and compares and probes it too. Otherwise `metBy` stays `null`.

**Bootstrapping the probe.** The `probe` group and the reader arrive with
the tolerant readers; a release from before them cannot be probed, and the
gate fails closed against one (uv reports that the group `probe` is not
defined). Today only `dev` commits from before them are such releases, and
`dev` is never held back, so nothing blocks; running the gate by hand with
`--base` at such a commit fails, as it should.

- **At the first promotion** (`main` still holding no backend), the gate
  takes the first-release path above: the change's own backend reads its own
  records and raw items, in an environment of its runtime dependencies and
  `probe` group only. The owner records nothing: `metBy` stays `null` and
  `schemaChanges` needs no entry. From then on every backend on `main`
  carries the reader and the group.
- **At the first rollback after it,** the owner redeploys `main`'s previous
  release by the runbook, which is that first release or a later one, so it
  carries the reader. In the pull request of the next promotion the owner
  records it as `metBy` (its contract version and commit), and the gate
  compares and probes the change against it as well as against `main`'s
  previous commit; once prod serves `main`'s commit again, `metBy` goes back
  to `null`. A rollback below the first release (to the earlier app, which
  has no backend) is outside the gate: nothing can be probed there, and it
  is not a rollback of this backend but a restore.

So the owner records nothing for an ordinary promotion that stores nothing
new. One whose stored schema differs needs the owner's acknowledgement in
`schemaChanges` (run the gate locally against `main` to print it:
`python3 .github/scripts/release_gates.py --branch main --base origin/main`).
A writing release (step two of a two-step change) usually has the same
schema as its reading release, so the gate cannot tell it apart: promote it
only after the reading release serves prod. Before merging any promotion,
the owner confirms that prod serves `main`'s current commit: the `deploy`
workflow run of that commit on `main` (Actions, deploy) finished green
through **Apply**, which applies the function built from that commit, checks
that the apply converged, that the live function matches the contract and
that the API answers (its smoke test), and publishes the site only for that
commit (above), and no later prod deploy failed or was rolled back. If it
does not, record the release it does serve as `metBy` (above) before merging.
After a rollback, remove `metBy` once prod again serves `main`'s commit.

**What the gate guarantees,** stated exactly in `docs/architecture.md`
(Stored records, What the gate guarantees, exactly): the snapshot detects a
change to what the models declare; the raw-items probe proves the release
before reads and safely rewrites what the change's journey writes, limits
included, and returns from them what the change's own read paths and
conditional writes return. **What it cannot see:** meaning beyond the read
paths and writes it exercises (a reading and a writing release can store the
same bytes); write paths or values the journey does not produce (a new model, adapter write method or limit fails
the backend's coverage tests until the journey covers it); which release is
deployed and serving on every instance (GitHub's history is all it can see,
so that is the owner's check above); and anything more than one release
back.

In the deploy workflow the gate is its own job (`Release gates`, which reads
the repository only and holds no deploy role), and the job that selects the
environment needs it, so nothing deploys when it fails.

`release_gates.py` still supports a gate that waits for a recorded
compatibility release of an exact version (`compatibilityContract`): such a
gate fails until `metBy` names a commit on the branch, below `fromContract`,
carrying exactly that version, whose own backend passes the probe. The
planned 1.6.1 compatibility release was such a gate; it is no longer needed,
because no release of this backend before the tolerant readers ever reaches
`main`.

To see what a promotion would meet, from the repository root with `main`
fetched and uv installed:

```sh
python3 .github/scripts/release_gates.py --branch main --base origin/main
```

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
app basic auth and automatic branch creation off, and three rewrites. The
build writes every public page as its own prerendered file (`index.html`,
`privacy.html`, `sign-in.html` and so on, `frontend/scripts/prerender.ts`;
why: `docs/discoverability.md`), and Amplify serves `/privacy` from
`privacy.html` with no rule ([Trailing slashes and clean URLs](https://docs.aws.amazon.com/amplify/latest/userguide/redirect-rewrite-examples.html#trailing-slashes-and-clean-urls)).
The rules, applied from the top down: each page's file name (`/privacy.html`, `/index.html`) redirects with a `301` to the page's address, so no page has a second one (the redirect loop this could cause is not expected, because a rule matches the requested path and not the file served for it, but only the cutover can show it); `/app` and every address under it
without a file extension (a regular expression, as in Amplify's single page
app example) answer `200` with `/app.html` (the signed in app is client side
routed; a missing file under `/app` is not the shell), and `/<*>`
answers `404` with `/404.html` for any address that has no file (Amplify's
documented custom 404 page rule), so an unknown address is a real 404 for a
search engine, not a `200` soft 404. A `200` rewrite applies even where a file
exists, so the only `200` rule is under `/app`, where no file is shipped and a file extension excludes the address.
`/guides` is served from `guides.html` while the guides themselves are files in
a folder of the same name (`guides/<guide>.html`). Amplify's documentation does
not say which of the two wins for `/guides`, so check at the cutover that
`/guides` answers `200` with the list and no redirect to `/guides/`. The
route check takes it as its file
(`check-site-routes.sh https://phishai.co /app/progress strict /guides text/html`).
If it does not, a `200` rule from `/guides` to `/guides.html`, like the one for
`/app`, settles it.
`tests/security.tftest.hcl`, `frontend/scripts/spa-rewrite.test.ts` and an
end-to-end check of the built site keep the rules and the shipped files in
agreement; `vite preview` serves the built site by the same rules
(`frontend/scripts/rewrites.ts`), so the end-to-end suite runs against them.

**Known gap until the production cutover.** Until prod's first apply the
live `404-200` rule stays (the owner decided the app wide rule changes at the
cutover, not before). It serves the new site's files as themselves, but a
deep link such as `/app/progress` is no file. What the first dev deploy
observed is a 301 to the trailing slash and then `index.html` with status
**404**. That is an inference from Amplify's documentation, not a documented
fact: the docs show only that a path whose file returns 404 gets a trailing
slash (["Trailing slashes and clean URLs"](https://docs.aws.amazon.com/amplify/latest/userguide/redirect-rewrite-examples.html#trailing-slashes-and-clean-urls),
`/about` becomes `/about/` "when about.html returns 404"), and the `404-200`
rule then serving `index.html`. The page is the app and a browser runs it, but
the status is wrong, for dev and for the live site alike. Step
`verify-deep-link` is strict by default; while the gap exists the owner exports
`SPA_REWRITE_APPLIED=no` before it, which tolerates exactly that answer
(one trailing slash redirect of the same address, status 404, the deployed
index as the body) and prints `KNOWN GAP`. Step 7 of
[First deploy of prod](#first-deploy-of-prod-the-cutover-later) removes the
variable and verifies the final behaviour.

Until the cutover the shell of a deep link is `index.html`, which is now the
prerendered landing page: the app replaces the static page it finds with the
page of the address it was asked for, so a deep link still works on dev, but
shows the landing page's HTML until the app's code has loaded.

Why the rules in `hosting.tf` should end the gap, an inference to be verified at
the cutover, not documented behaviour: Amplify applies redirects from the top
of the list down and a `200` rewrite answers on the server, so the browser
keeps the address, and the documented trigger of the trailing slash redirect,
a path that returns 404, should not occur for `/app/<*>`
([Setting up redirects and rewrites](https://docs.aws.amazon.com/amplify/latest/userguide/redirects.html),
"Rewrite (200)" and "Understanding the order of redirects"). `/privacy` is served from
`privacy.html` by the documented clean URL behaviour. That Amplify then really
answers as intended is not provable offline; step 7 of the cutover checks it on
the live site: a deep link with and without a trailing slash answers `200` with
no redirect and the same app shell, and, by hand, `/a-link-that-does-not-exist`
answers `404` with the site's own page, `/privacy` answers `200` with no
redirect, and `/robots.txt`, `/sitemap.xml` and `/llms.txt` answer `200` as
text (`docs/discoverability.md`).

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
| A5 | The live `404-200` rule serves an existing file as itself and any missing path as `index.html`. First deploy of dev observed a 301 to the trailing slash and then status 404 for a deep link (an inference, Hosting, known gap): the status is expected to be right only after prod's cutover replaces the rule with the 200 rewrite. | `verify-audio` (`audio/mpeg`) and `verify-deep-link` (strict, or the known 404 with `SPA_REWRITE_APPLIED=no`, the deployed index in both); the cutover's step 7 for the 200 without a redirect. |
| A6 | Every branch is served at `https://<branch>.<app id>.amplifyapp.com` (the app's default domain is `<app id>.amplifyapp.com`, read live). | `verify-site`. |
| A7 | Creating a branch with build on push off starts no build, and a `RELEASE` job of `dev` builds `dev`'s head. | `first-dev-build`; `aws amplify list-jobs --branch-name dev` shows only the deploy's job. |
| A8 | Branch basic auth (`base64(user:password)`) protects every path of the branch, including `.mp3` files, while app basic auth stays off. | `verify-site` (401 without credentials) and `verify-audio`. |
| A9 | Adding the `dev` prefix to the `<domain>` association keeps apex and `www` serving; whether Amplify re-issues its managed certificate for it is not documented. | Optional step `dev-subdomain`, with a backup, a check of the apex's and `www`'s status and `verified`, and a rollback. |

### The dev subdomain

Optional, by hand, only after every check of the first deploy passes. The
guaranteed address of dev is its Amplify branch URL; this adds
`https://dev.<domain>` (CORS already allows it). It edits the `<domain>`
domain association, which production uses, so it is an owner action with a
backup and a rollback.

The apex reports `verified: false` today while `www` is verified, and
whether the update re-verifies or re-issues the managed certificate is not
documented (A9), so the status and `verified` of both are recorded before
and checked after, and any move of the apex away from `AVAILABLE` or of a
`verified` value means roll back at once. In bash, as one step of the
runbook (same environment file and checks):

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: dev-subdomain" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
before=$(aws amplify get-domain-association --region "$AWS_REGION" --app-id "$APP_ID" --domain-name phishai.co --output json)
printf '%s' "$before" | jq -c '.domainAssociation.subDomains | map(.subDomainSetting)'
# Expect exactly [{"branchName":"main"},{"branchName":"main","prefix":"www"}] (the apex has no prefix).
was=$(printf '%s' "$before" | jq -S '.domainAssociation | {status: .domainStatus, verified: [.subDomains[] | {prefix: (.subDomainSetting.prefix // ""), verified}]}')
# The update replaces the whole list, so it repeats both existing entries unchanged.
aws amplify update-domain-association --region "$AWS_REGION" --app-id "$APP_ID" --domain-name phishai.co \
  --sub-domain-settings '[{"prefix":"","branchName":"main"},{"prefix":"www","branchName":"main"},{"prefix":"dev","branchName":"dev"}]' \
  --query domainAssociation.domainStatus --output text
# Once the association has settled (status AVAILABLE), the apex and www must be as before:
after=$(aws amplify get-domain-association --region "$AWS_REGION" --app-id "$APP_ID" --domain-name phishai.co --output json)
now=$(printf '%s' "$after" | jq -S '.domainAssociation | {status: .domainStatus, verified: [.subDomains[] | select((.subDomainSetting.prefix // "") != "dev") | {prefix: (.subDomainSetting.prefix // ""), verified}]}')
if [ "$was" != "$now" ]; then
  printf 'DOMAIN CHANGED: roll back now (the same update with only the first two entries).\nbefore: %s\nafter: %s\n' "$was" "$now" >&2
  exit 1
fi
codes=$(curl -sS -o /dev/null -w '%{http_code} ' https://phishai.co/ https://www.phishai.co/ https://dev.phishai.co/)
echo "$codes"
if [ "$codes" != "200 200 401 " ]; then echo "expected 200 200 401 (basic auth)" >&2; exit 1; fi
)
```

Amplify creates the dev record in the zone itself. Rollback: the same
update with only the first two entries.

### Rollback

dev can be removed without touching production: in `infra`, with dev's
backend, set `prevent_destroy = false` on the branch and the deletion
protections (see [Destroy](#destroy)) on a branch and
`terraform destroy -var-file=environments/dev.tfvars`.

If a production check ever fails (`dev-first-apply`,
`verify-prod-after-first-build` or `verify-prod-unchanged` prints
PRODUCTION CHANGED), restore production first, from the baseline taken
before anything changed, then find out why.
[`runbooks/prod-rollback.sh`](runbooks/prod-rollback.sh) does it and
proves it:

1. deletes the Amplify branch `dev`, so no dev build can reach anything
   (its AWS resources stay; nothing recreates the branch until the owner
   applies dev again);
2. restores the app's custom headers and rewrite rules from the baseline
   when they differ, and stops if any other app setting differs (restore
   those by hand from `~/phishai-baseline/app.json`);
3. redeploys the commit production served at the baseline, main's last
   **succeeded** job (`main-served-job.json`), not its latest job, which may
   have failed; a `RELEASE` job builds main's head, so this runs only while
   main's head is still that commit, and otherwise the script stops and
   names the job to redeploy from the console (main, the job, Redeploy this
   version);
4. waits for that build, snapshots production again and checks the app's
   settings, the domain association and the apex's and `www`'s status,
   headers and content equal the baseline (main's job files and counters
   change with the new job).

No call prints a response that holds credentials (`delete-branch` and
`update-app` answer with the branch's or the app's basic auth credentials;
the script selects one field with `--query`).

```sh
( set -euo pipefail
trap 'rc=$?; if [ "$rc" != 0 ]; then echo "STEP FAILED: rollback" >&2; fi' EXIT
. "$HOME/.config/phishai/runbook.env"
cd "$PHISHAI_REPO"
infra/runbooks/require-account.sh
infra/runbooks/prod-rollback.sh ~/phishai-baseline ~/phishai-after-rollback
)
```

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
