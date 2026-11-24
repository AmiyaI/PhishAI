# Infrastructure rules

The commands are in the root `AGENTS.md`; the design, variables and the
owner's runbooks are in `infra/README.md`. Paths below are relative to
`infra/`.

## What you may run

- Only the checks: `fmt`, `init -backend=false`, `validate`, `test`, tflint
  and checkov. They use a mocked provider and need no AWS credentials.
- Never `terraform apply`, `destroy`, `import`, `state` or an `init` with a
  real backend, and never a mutating `aws` or `gh api` call against the
  repository settings. Bootstrap, the first deploy and every apply are the
  owner's, by the runbooks in `infra/README.md`, with approval each time.

## How deploys stay safe

Keep each of these intact; a change to one needs the owner's review.

- Production deploys only from `../.github/workflows/deploy.yml` on `main`,
  through OIDC roles that trust that workflow on that branch. No AWS keys are
  stored anywhere.
- The plan role is read only. The apply job plans again and stops if its
  change list differs from the reviewed plan.
- The deploy refuses to run while Bedrock model invocation logging is on.
- The site builds only the commit the deploy released: `../amplify.yml`
  checks `PHISHAI_RELEASE_COMMIT`, tested by
  `../.github/scripts/test_release_guard.py`.

## Rules

- Least privilege. The function role and the deploy roles name this stack's
  own resources; ownership never rests on tags. A new resource type needs its
  read actions in `local.read_stack_statements` (`bootstrap/iam.tf`), or the
  plan fails with AccessDenied.
- Routes are generated from `../api/openapi.yaml`. Only `/v1/demo/` routes
  are public, and the plan fails if the contract opens any other.
- `function-contract.json` is what the stack provides to the function. Change
  it together with the backend and its contract test.
- Every checkov suppression is an inline `#checkov:skip=<id>:<reason>` on
  the resource it applies to.
- No secrets, account ids, app ids or email addresses in `.tf` files or
  committed tfvars. They come from `TF_VAR_*` variables and the deploy's
  repository variables and secrets.
- Paid limits (the daily quotas, reserved concurrency, the budget) are the
  owner's call. Do not change their defaults without approval.
- The Amplify app is adopted and never recreated (`prevent_destroy`, no
  create or delete permission). Keep it that way.
