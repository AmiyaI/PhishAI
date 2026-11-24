# The prod environment: phishai.co and www, API at api.<domain>. The
# variables' defaults are prod's values, so this file only names the
# environment and turns off the preview password. Only non-secret values
# belong here (infra/README.md, Environments). Passed with
# -var-file=environments/prod.tfvars by the deploy.
environment = "prod"

# The public site has no password.
site_basic_auth_enabled = false

# The owner enables the scheduled practice pool filler after the first deploy
# and the one-time seed (backend/scripts/seed_practice_pool.py), by setting
# this to true (infra/README.md, Practice pool filler).
pool_filler_enabled = false
