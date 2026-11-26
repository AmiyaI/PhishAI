# Incidents

Short notes on what went wrong in a deployed environment, why nobody noticed,
and what now catches it. The runbooks they point to are in
`infra/README.md`.

## 2026-11-25: dev's API failed at every cold start for a day

**What happened.** The dev function failed at import with
`ConfigurationError`: three environment variables a merged change had added
(`GLOBAL_DAILY_POOL_QUOTA`, `POOL_FILLER_DAILY_QUOTA`,
`USER_DAILY_POOL_QUOTA`) were missing. Every API call answered 500. Every
deploy in that time reported success.

**Cause.** Lambda encrypts and decrypts a function's environment variables
with the AWS managed `aws/lambda` key, and calls AWS KMS for that with the
identity of the caller of `GetFunction` and `UpdateFunctionConfiguration`.
The deploy roles' inline `deny-data-reads` policy denied `kms:Decrypt`,
`kms:ReEncrypt*` and `kms:GenerateDataKey*` on every resource, as part of a
guard against reading application data. So:

- CloudTrail recorded `kms:Decrypt` AccessDenied ("explicit deny in an
  identity-based policy") for the plan and apply roles, invoked by Lambda,
  at every refresh;
- `GetFunction` still succeeded, returning `Environment.Error` and no
  variables, and the AWS provider (v6.73) read that as an empty environment;
- every plan therefore proposed adding the whole environment, and every
  apply's `UpdateFunctionConfiguration` returned success while the stored
  environment stayed as it was.

The only environment the function ever had was written by the owner's own
first apply. No deploy role's change to it ever landed; the outage began
with the first change that needed a new variable.

**Why nobody noticed.**

- The deploy checked nothing after the apply: no fresh plan, no read of the
  live function, no call to the API.
- The reviewed plan check compares the plan job's change list with the
  apply job's, both made before the apply, by address and action only. The
  same phantom change, planned on every deploy, matched every time.
- The function contract test is static: it compares the Terraform with the
  backend, never with the live function.
- The 5xx and function error alarms fired and their email was delivered,
  but they treated missing data as not breaching: once nobody called the
  idle API, they went back to OK.

**What changed.**

- The deploy roles may use KMS only through Lambda in the stack's Region and
  only for their own function's environment (`kms:ViaService` and the
  `aws:lambda:FunctionArn` encryption context), in two Deny statements that
  a test pins whole (`infra/bootstrap/iam.tf`,
  `infra/bootstrap/tests/bootstrap.tftest.hcl`). The rest of the deny list
  was checked for the same mistake against every resource type the stack
  manages and against the deploys' CloudTrail; nothing else is performed
  with the caller's identity during a deploy.
- After the apply and before the site is built, the deploy requires a fresh
  plan with nothing left to change, a live function with no
  `Environment.Error` and the contract's variable names, and an API that
  answers its public route and whose JWT authorizer refuses a signed-in one
  without a token (`.github/scripts/deploy_guards.py`, `infra/README.md`,
  Deploy).
- A health canary invokes the function every minute with a task that makes
  no AWS call, so the function error alarm sees an outage on an idle API and
  treats a period with no data as breaching; the 5xx alarm keeps its state
  through idle periods (`infra/scheduler.tf`, `infra/monitoring.tf`).

**Recovery.** `infra/README.md`, Function cannot start and Deploy did not
converge; bootstrap changes follow Changing bootstrap (bootstrap applied
from the reviewed pull request's head, before the merge).
