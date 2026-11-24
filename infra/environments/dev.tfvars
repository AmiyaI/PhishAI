# The dev environment: a preview of the dev branch at
# https://dev.<app id>.amplifyapp.com (and dev.<domain> once that subdomain is
# associated), API at api-dev.<domain>. Same guardrail, authorizer, alarms
# and protections as prod, with lower limits. Only non-secret values belong
# here: the alert email, the app id and the basic auth password come from
# TF_VAR_* (infra/README.md, Environments). Passed with
# -var-file=environments/dev.tfvars by the deploy.
environment = "dev"

# Daily paid call quotas (docs/architecture.md, Cost controls): the global
# ones are the ceiling on dev's Bedrock and Polly spend.
user_daily_quota         = 10
global_daily_quota       = 15
user_daily_audio_quota   = 2
global_daily_audio_quota = 3

# Must exceed twice the global quotas (2 * (15 + 3) = 36). Reserving is free;
# prod's 80 plus this leaves the account's 100 unreserved.
lambda_reserved_concurrency = 40

api_throttling_burst_limit  = 5
api_throttling_rate_limit   = 2
demo_throttling_burst_limit = 5
demo_throttling_rate_limit  = 2

log_retention_days = 14

# The preview is password protected (Amplify branch basic auth).
site_basic_auth_enabled = true
