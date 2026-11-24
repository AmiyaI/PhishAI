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
user_daily_pool_quota    = 3
global_daily_pool_quota  = 6
pool_stock_per_cell      = 4

# Must exceed twice the global quotas (2 * (15 + 3 + 6) = 48). Reserving is
# free; the account limit is 400 and must keep 100 unreserved, and prod's 100
# plus this 50 leaves 250.
lambda_reserved_concurrency = 50

# The owner enables the scheduled practice pool filler after the first deploy
# and the one-time seed (backend/scripts/seed_practice_pool.py), by setting
# this to true (infra/README.md, Practice pool filler).
pool_filler_enabled = false

api_throttling_burst_limit  = 5
api_throttling_rate_limit   = 2
demo_throttling_burst_limit = 5
demo_throttling_rate_limit  = 2

log_retention_days = 14

# The preview is password protected (Amplify branch basic auth).
site_basic_auth_enabled = true
