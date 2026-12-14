# Infrastructure rules

The commands are in the root `AGENTS.md`; the design, variables and the
owner's runbooks are in `infra/README.md`. Paths below are relative to
`infra/`.

## What you may run

- Only the checks: `fmt`, `init -backend=false`, `validate`, `test`, tflint
  and checkov. They use a mocked provider and need no AWS credentials.
- Never `terraform apply`, `destroy`, `import`, `state` or an `init` with a
  real backend, never anything in `runbooks/` or `bootstrap/scripts/`, and
  never a mutating `aws` call or `gh api` call against the repository's
  settings. Bootstrap, first deploys, the production cutover and every local
  apply are the owner's, by the runbooks in `infra/README.md`, with approval
  each time.

## Environments

- `dev` and `prod` come from the same Terraform. `environments.json` defines
  them, `modules/names/` derives every resource name and ARN, and each has
  its tunables in `environments/<env>.tfvars` and its state key in
  `backend/<env>.s3.tfbackend`. Every plan names its environment with
  `-var-file`.
- dev never references prod: `tests/environments.tftest.hcl` checks that the
  two share no name, host, site branch or state key, and that dev changes no
  setting of the hosting app or of `main`. Keep it passing without loosening
  it.
- One Amplify app serves both, with a branch each. Only prod manages the
  app's own settings, and the app is never recreated (`prevent_destroy`, no
  create or delete permission).

## How deploys stay safe

Keep each of these intact; a change to one needs the owner's review.

- `../.github/workflows/deploy.yml` deploys only the environment whose branch
  was pushed (`dev` in GitHub environment `development`, `main` in
  `production`, which waits for approval), and stops on any other ref instead
  of falling back to another environment's roles.
- Each environment has its own OIDC roles, trusting that workflow on that
  branch. No AWS keys are stored anywhere. prod's roles exist from step 2 of its
  cutover (bootstrap's `environments`). What keeps them from being misused
  before the pin is not the unset role variables (they only stop the
  deploy's first job) but the trust policy (only `../.github/workflows/deploy.yml` as committed
  on `main`, with `job_workflow_ref`), `main`'s branch protection and, for
  the apply role, the `production` environment's required reviewers, which
  must exist first (`README.md`, First deploy of prod).
- The plan role is read only. The apply job plans again and stops if its
  change list differs from the reviewed plan.
- After the apply, and before the site is built, the deploy requires a
  fresh plan with nothing left to change, the live function's environment
  readable with the contract's variable names, and the API answering
  (`../.github/scripts/deploy_guards.py`). Never add an excused difference
  to `ALLOWED_PERSISTENT_DIFFS` without its proof, and key it by the exact
  resource address and the shape the proof covers, never by type.
- A change that needs bootstrap applies bootstrap from the reviewed pull
  request's head before the merge (`README.md`, Changing bootstrap).
- The deploy roles' deny policy must never deny an action a service performs
  with the role's identity during a deploy (Lambda's KMS calls for the
  function's environment, `bootstrap/iam.tf`; `../docs/incidents.md`).
- The deploy refuses to run while Bedrock model invocation logging is on.
- A site branch builds only the commit the deploy released: `../amplify.yml`
  checks `PHISHAI_RELEASE_COMMIT`, tested by
  `../.github/scripts/test_release_guard.py`.

## Rules

- Least privilege. Roles name exact ARNs of their own environment's
  resources; ownership never rests on tags, and no role may name another
  environment's or a legacy resource. A new resource type needs its read
  actions in the deploy roles' read policy (`bootstrap/iam.tf`), or the plan
  fails with AccessDenied.
- Routes are generated from `../api/openapi.yaml`. Only the `/v1/demo/`
  routes and `POST /v1/waitlist` are public (`main.tf`), and the plan fails
  if the contract opens any other or closes one of them.
- `signup_mode` has no default: each `environments/<env>.tfvars` states it,
  and it sets Cognito self sign up, the function and the site build together.
  Switching it is the owner's call (`README.md`, Waitlist).
- `function-contract.json` is what the stack provides to the function. Change
  it together with the backend and its contract test. Its `settings` are the
  values the function accepts (bounds, choices and the rules between them):
  the plan refuses any other (`lambda.tf`, a precondition), so a new setting
  or limit goes there first.
- Every checkov suppression is an inline `#checkov:skip=<id>:<reason>` on
  the resource it applies to.
- No secrets, account ids, app ids or email addresses in `.tf` or `.tfvars`
  files. They come from `TF_VAR_*` variables and the deploy's repository
  variables and secrets.
- Paid limits (the daily quotas, reserved concurrency and throttles in
  `environments/<env>.tfvars`, the budget in bootstrap) are the owner's call.
  Do not change them without approval.
