# The prod environment: phishai.co and www, API at api.<domain>. The
# variables' defaults are prod's values, so this file only names the
# environment and turns off the preview password. Only non-secret values
# belong here (infra/README.md, Environments). Passed with
# -var-file=environments/prod.tfvars by the deploy.
environment = "prod"

# The public site has no password.
site_basic_auth_enabled = false
