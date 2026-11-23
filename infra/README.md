# PhishAI infrastructure

Terraform for the PhishAI backend: the HTTP API, its Lambda function and the
AWS resources behind it. The site itself stays on the existing Amplify Hosting
app and is not managed here. Decisions and their reasons are in
[`docs/architecture.md`](../docs/architecture.md); the API routes are generated
from [`api/openapi.yaml`](../api/openapi.yaml).

| Path | What it is |
|---|---|
| `infra/` | The stack: DynamoDB, S3 audio cache, Cognito, Bedrock guardrail, Lambda, HTTP API on `api.<domain>`, budget and alarms. |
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
- **Rate and spend limits.** Each route has its own throttling bucket (demo
  and signed-in limits are separate variables), the function has reserved
  concurrency, and the backend enforces per-user and global daily quotas from
  `USER_DAILY_QUOTA` and `GLOBAL_DAILY_QUOTA`. A monthly AWS Budget emails at
  50, 80 and 100 percent actual and 100 percent forecast.
- **Least privilege.** The function role may touch only this table, the
  `audio/` prefix of this bucket, this guardrail, the configured global
  inference profile and the foundation model ARNs it routes to (the
  three-statement shape from the
  [Bedrock docs](https://docs.aws.amazon.com/bedrock/latest/userguide/global-cross-region-inference.html)),
  and Polly. It also carries a permissions boundary created by bootstrap.
- **Deploy roles.** GitHub Actions assumes a role through OIDC; there are no
  stored AWS keys. The plan role is read-only and trusts only `main`. The
  apply role trusts only the `production` environment, can write only
  resources named for this stack, can only create roles that carry the
  boundary, and can change only the `api.<domain>` records in the hosted zone.
  Both read through `ReadOnlyAccess` with an explicit deny on application data
  (DynamoDB items, S3 objects, logs, Cognito users) and secrets.
- **Invocation logging guard.** Pasted analyzer content must never be logged,
  so the deploy refuses to run while Bedrock model invocation logging is
  configured in the region.

## Function contract with the backend

The deploy builds `backend/dist/lambda.zip` from the `backend/` uv project: the
locked runtime dependencies as manylinux arm64 wheels for Python 3.14, plus the
project's own wheel (so `backend/pyproject.toml` must declare a build system).
The handler is `phishai.handler.lambda_handler`. The function receives:

| Variable | Value |
|---|---|
| `TABLE_NAME` | DynamoDB table name |
| `AUDIO_BUCKET` | Audio cache bucket; objects go under `audio/` |
| `MODEL_ID` | Global inference profile id (`model_id`) |
| `GUARDRAIL_ID`, `GUARDRAIL_VERSION` | Guardrail and its published version |
| `POLLY_VOICE_ID`, `POLLY_ENGINE` | Polly voice and engine |
| `USER_DAILY_QUOTA`, `GLOBAL_DAILY_QUOTA` | Paid calls per learner and in total per UTC day |
| `LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING` or `ERROR` |

The function may call `dynamodb:GetItem`, `PutItem` and `UpdateItem` (a
`TransactWriteItems` is authorized per item action), and `s3:GetObject` and
`PutObject` under `audio/`. Without `s3:ListBucket`, a `HeadObject` on a
missing key returns 403, not 404.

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
| `model_id` | `global.anthropic.claude-haiku-5-5` | Must be a `global.` inference profile. |
| `polly_voice_id`, `polly_engine` | `Ruth`, `generative` | |
| `user_daily_quota` | `30` | Paid calls per learner per day. |
| `global_daily_quota` | `100` | Paid calls across all learners per day; the ceiling on model and speech spend. |
| `lambda_reserved_concurrency` | `5` | At least 1. |
| `api_throttling_burst_limit`, `api_throttling_rate_limit` | `10`, `5` | Each signed-in route, and the stage default. |
| `demo_throttling_burst_limit`, `demo_throttling_rate_limit` | `10`, `5` | Each public demo route. |
| `monthly_budget_usd` | `10` | Account-wide monthly cost budget. |
| `log_level`, `log_retention_days` | `INFO`, `30` | |
| `lambda_zip_path`, `openapi_spec_path` | `../backend/dist/lambda.zip`, `../api/openapi.yaml` | Relative to `infra/`. |

Bootstrap takes `github_repository` (required, `owner/name`) and optionally
`github_deploy_branch` (`main`), `github_environment` (`production`),
`project`, `environment`, `region` and `domain_name`.

## Bootstrap (once, by the owner)

Run with administrator credentials for the account. Bootstrap's own state
starts local because the bucket it stores state in does not exist yet.

```sh
cd infra/bootstrap

# 1. First apply with a local backend (backend_override.tf is git-ignored).
printf 'terraform {\n  backend "local" {}\n}\n' > backend_override.tf
terraform init
terraform apply -var github_repository=AmiyaI/PhishAI
STATE_BUCKET=$(terraform output -raw state_bucket)

# 2. Move bootstrap's state into the bucket it just created.
rm backend_override.tf
terraform init -migrate-state \
  -backend-config=backend/bootstrap.s3.tfbackend \
  -backend-config="bucket=$STATE_BUCKET"
rm -f terraform.tfstate terraform.tfstate.backup

# 3. Values for GitHub.
terraform output
```

Then in the GitHub repository settings:

1. **Variables:** `TF_STATE_BUCKET` (= `state_bucket`), `AWS_PLAN_ROLE_ARN`
   (= `plan_role_arn`), `AWS_APPLY_ROLE_ARN` (= `apply_role_arn`).
2. **Secret:** `ALERT_EMAIL`.
3. **Environment `production`:** set *Deployment branches* to `main` only
   (the apply role trusts this environment, so this rule is what keeps other
   branches out). Add required reviewers if applies should wait for approval.
4. **Branch protection** on `dev` and `main`: require the `ci-ok` check.

In the AWS account, make sure the Anthropic model is enabled for Bedrock in
the region and that model invocation logging is **off**:

```sh
aws bedrock get-model-invocation-logging-configuration --region us-east-1
# Must print {} (no loggingConfig). The deploy fails otherwise.
```

## Deploy

Pushing to `main` runs `.github/workflows/deploy.yml`: build the Lambda zip,
plan with the plan role, then plan and apply with the apply role in the
`production` environment. It can also be started by hand (Actions, deploy,
Run workflow) on `main`.

To run the same thing locally (owner credentials):

```sh
# Build backend/dist/lambda.zip exactly as the workflow does (see the
# "Build dist/lambda.zip" step in .github/workflows/deploy.yml).
cd infra
export TF_VAR_alert_email='you@example.com'
terraform init \
  -backend-config=backend/prod.s3.tfbackend \
  -backend-config="bucket=$STATE_BUCKET"
terraform plan -out=tfplan
terraform apply tfplan
```

After the first apply, confirm the SNS subscription email, then point the web
app at the outputs: `api_url`, `user_pool_id`, `user_pool_client_id`, `region`.

## Checks

CI runs these on every change under `infra/`; run them locally from `infra/`:

```sh
terraform fmt -check -recursive
terraform init -backend=false && terraform validate && terraform test
(cd bootstrap && terraform init -backend=false && terraform validate && terraform test)
tflint --init --config "$PWD/.tflint.hcl" && tflint --recursive --config "$PWD/.tflint.hcl"
uvx checkov@3.4.7 --config-file .checkov.yaml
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
| API Gateway REST API | `gml3dcqdwk` (`phishai-dev-api`) | `aws apigateway delete-rest-api --rest-api-id gml3dcqdwk` |
| IAM role | `phishai-dev-lambda-role` | Detach `phishai-dev-lambda-custom` and `AWSLambdaBasicExecutionRole`, then `aws iam delete-role --role-name phishai-dev-lambda-role` |
| IAM policy | `phishai-dev-lambda-custom` | `aws iam delete-policy --policy-arn arn:aws:iam::<account>:policy/phishai-dev-lambda-custom` |
| DynamoDB table | `phishai-dev-interactions` | `aws dynamodb delete-table --table-name phishai-dev-interactions` |
| S3 bucket | `phishai-dev-audio-files` | `aws s3 rb s3://phishai-dev-audio-files --force` |
| S3 bucket | `phishai-audio-files` | `aws s3 rb s3://phishai-audio-files --force` |
