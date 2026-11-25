# The prod environment: phishai.co and www, API at api.<domain>. The
# variables' defaults are prod's values, so this file only names the
# environment and turns off the preview password. Only non-secret values
# belong here (infra/README.md, Environments). Passed with
# -var-file=environments/prod.tfvars by the deploy.
environment = "prod"

# The public site has no password.
site_basic_auth_enabled = false

# Sign up (docs/architecture.md, Waitlist): "open" is Cognito self sign up as
# before; "waitlist" closes self sign up at the user pool and shows the
# waitlist form instead. Existing accounts sign in either way. No default:
# this file must say. The waitlist's limits are the variables' defaults.
signup_mode = "open"

# The practice pool: set practice_pool_seeded = true once the full seed has
# run here (backend/scripts/seed_practice_pool.py), then the owner may enable
# the scheduled filler, which publishes templates added to the library later
# (infra/README.md, Practice pool).
practice_pool_seeded = false
pool_filler_enabled  = false

# Social sign-in (infra/README.md, Social sign-in): off until the owner has
# created the provider credentials and stored them as prod's repository
# variables and secrets.
google_sign_in_enabled = false
apple_sign_in_enabled  = false
