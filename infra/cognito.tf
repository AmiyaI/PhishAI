resource "aws_cognito_user_pool" "main" {
  name                     = local.names.user_pool
  user_pool_tier           = "LITE"
  username_attributes      = ["email"]
  auto_verified_attributes = ["email"]
  deletion_protection      = "ACTIVE"
  mfa_configuration        = "OFF"

  username_configuration {
    case_sensitive = false
  }

  password_policy {
    minimum_length                   = 12
    require_lowercase                = true
    require_uppercase                = true
    require_numbers                  = true
    require_symbols                  = true
    temporary_password_validity_days = 3
  }

  account_recovery_setting {
    recovery_mechanism {
      name     = "verified_email"
      priority = 1
    }
  }

  # Self sign up is the environment's signup_mode, enforced here, at the user
  # pool: in waitlist mode Cognito refuses the SignUp API ("SignUp is not
  # permitted for this user pool") for every caller, whatever the site shows.
  # Existing users still sign in and reset their password; only new accounts
  # are closed. Changing it updates the pool in place (UpdateUserPool).
  # https://docs.aws.amazon.com/cognito/latest/developerguide/signing-up-users-in-your-app.html
  admin_create_user_config {
    allow_admin_create_user_only = var.signup_mode == "waitlist"
  }

  user_attribute_update_settings {
    attributes_require_verification_before_update = ["email"]
  }

  verification_message_template {
    default_email_option = "CONFIRM_WITH_CODE"
  }

  # Cognito's own sender, accepted for this scale: with the default
  # configuration Cognito sends at most 50 emails a day per AWS account (not
  # adjustable, resets at 09:00 UTC), and sign up codes and password resets
  # beyond that are not delivered that day. AWS: "For typical production
  # environments, the default email limit is below the required delivery
  # volume." Moving to SES (email_sending_account = "DEVELOPER" with a verified
  # identity) lifts it.
  # https://docs.aws.amazon.com/cognito/latest/developerguide/user-pool-email.html
  # https://docs.aws.amazon.com/cognito/latest/developerguide/quotas.html
  email_configuration {
    email_sending_account = "COGNITO_DEFAULT"
  }

  # While a social provider is enabled, the pre sign-up trigger decides what a
  # first Google or Apple sign-in becomes: linked to the password account with
  # the same address, refused, or a separate account (infra/signin_link.tf,
  # docs/architecture.md, Social sign-in). No block while they are all off.
  dynamic "lambda_config" {
    for_each = aws_lambda_function.signin_link
    content {
      pre_sign_up = lambda_config.value.arn
    }
  }
}

# Public client for the single page app: no secret. SRP sign in always; while
# a social provider is enabled, also the authorization code flow (with PKCE,
# which Amplify sends) through the Cognito domain, for that provider only.
resource "aws_cognito_user_pool_client" "web" {
  name         = local.names.user_pool_client
  user_pool_id = aws_cognito_user_pool.main.id

  generate_secret               = false
  explicit_auth_flows           = ["ALLOW_USER_SRP_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"]
  prevent_user_existence_errors = "ENABLED"
  enable_token_revocation       = true
  auth_session_validity         = 3

  access_token_validity  = 15
  id_token_validity      = 15
  refresh_token_validity = 7

  token_validity_units {
    access_token  = "minutes"
    id_token      = "minutes"
    refresh_token = "days"
  }

  read_attributes  = ["email", "email_verified"]
  write_attributes = ["email"]

  # Social sign-in. While every provider is off these are exactly what the
  # live client has (no OAuth: false and empty lists, as DescribeUserPoolClient
  # reports and the provider stores them), so the plan changes nothing, and
  # turning the providers off again clears them. Only the providers
  # themselves are supported: COGNITO is not listed, so the domain's own
  # sign-in page never offers a password sign in, which stays on the site
  # through SRP. The scopes: openid and email for the ID token, and the one
  # the API's authorizer requires of every access token
  # (local.access_token_scope); a token from the token endpoint "can contain
  # any scopes that your app client supports", so the client allows it and
  # the site requests it (frontend/src/auth/amplify.ts).
  # https://docs.aws.amazon.com/cognito/latest/developerguide/amazon-cognito-user-pools-using-the-access-token.html
  # https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-user-pools-define-resource-servers.html
  allowed_oauth_flows_user_pool_client = local.social_sign_in_enabled
  allowed_oauth_flows                  = local.social_sign_in_enabled ? ["code"] : []
  allowed_oauth_scopes                 = local.social_sign_in_enabled ? local.oauth_scopes : []
  callback_urls                        = local.social_sign_in_enabled ? local.oauth_callback_urls : []
  logout_urls                          = local.social_sign_in_enabled ? local.oauth_logout_urls : []
  supported_identity_providers         = concat(aws_cognito_identity_provider.google[*].provider_name, aws_cognito_identity_provider.apple[*].provider_name)
}

locals {
  # The enabled providers: the site's name for each (VITE_SOCIAL_SIGN_IN) and
  # Cognito's provider name (signInWithRedirect's provider, the trigger's
  # user name prefix, backend/src/phishai/signin_link.py).
  social_providers = merge(
    var.google_sign_in_enabled ? { google = "Google" } : {},
    var.apple_sign_in_enabled ? { apple = "SignInWithApple" } : {},
  )
  social_sign_in_enabled = length(local.social_providers) > 0

  # The Cognito prefix domain: free, needs no certificate or DNS record, and
  # is the host Google and Apple redirect back to (/oauth2/idpresponse).
  user_pool_domain_prefix = coalesce(var.social_sign_in_domain_prefix, local.names.user_pool_domain_prefix)
  oauth_domain            = "${local.user_pool_domain_prefix}.auth.${var.region}.amazoncognito.com"
  oauth_redirect_uri      = "https://${local.oauth_domain}/oauth2/idpresponse"

  # Where Cognito may send the browser back: the site's callback route and,
  # after sign out, its home page, on each of the environment's origins. The
  # local dev server only where social_sign_in_local_callback allows it (dev).
  # The path is frontend/src/auth/redirect.ts, CALLBACK_PATH: under /app, whose
  # addresses hosting.tf answers with the app.
  oauth_site_origins  = [for o in local.site_origins : o if var.social_sign_in_local_callback || !startswith(o, "http://localhost")]
  oauth_callback_urls = [for o in local.oauth_site_origins : "${o}/app/auth/callback"]
  oauth_logout_urls   = [for o in local.oauth_site_origins : "${o}/"]
  oauth_scopes        = ["openid", "email", local.access_token_scope]
}

# The domain the redirect flow runs through. managed_login_version 1 is the
# classic hosted UI, the only one the Lite feature plan has ("Managed login is
# available in the Essentials and Plus tiers. The classic hosted UI is
# available in all feature tiers."). The site never shows its pages: it sends
# identity_provider, which goes straight to Google or Apple.
# https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-sign-in-feature-plans.html
# https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-user-pools-assign-domain-prefix.html
resource "aws_cognito_user_pool_domain" "main" {
  count = local.social_sign_in_enabled ? 1 : 0

  domain                = local.user_pool_domain_prefix
  user_pool_id          = aws_cognito_user_pool.main.id
  managed_login_version = 1
}

# Attributes: only the email and whether the provider verified it (the
# trigger links on it). No name, picture or profile. Cognito fills
# provider_details with the provider's endpoints when it creates a provider;
# those keys are ignored so a plan never tries to remove them.
# https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-user-pools-social-idp.html
# https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-user-pools-specifying-attribute-mapping.html
resource "aws_cognito_identity_provider" "google" {
  count = var.google_sign_in_enabled ? 1 : 0

  user_pool_id  = aws_cognito_user_pool.main.id
  provider_name = local.social_providers.google
  provider_type = "Google"

  provider_details = {
    client_id        = var.google_client_id
    client_secret    = var.google_client_secret
    authorize_scopes = "openid email"
  }

  attribute_mapping = {
    username       = "sub"
    email          = "email"
    email_verified = "email_verified"
  }

  lifecycle {
    # Switched off, the app client stops naming the provider before it is deleted.
    create_before_destroy = true
    ignore_changes = [
      provider_details["attributes_url"],
      provider_details["attributes_url_add_attributes"],
      provider_details["authorize_url"],
      provider_details["oidc_issuer"],
      provider_details["token_request_method"],
      provider_details["token_url"],
    ]
  }
}

# Cognito signs Apple's client secret with the private key itself. Only the
# email scope: Apple sends the name once, on the first authorization, and the
# app does not need it.
# https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-user-pools-social-idp-apple.html
resource "aws_cognito_identity_provider" "apple" {
  count = var.apple_sign_in_enabled ? 1 : 0

  user_pool_id  = aws_cognito_user_pool.main.id
  provider_name = local.social_providers.apple
  provider_type = "SignInWithApple"

  provider_details = {
    client_id        = var.apple_services_id
    team_id          = var.apple_team_id
    key_id           = var.apple_key_id
    private_key      = var.apple_private_key
    authorize_scopes = "email"
  }

  attribute_mapping = {
    username       = "sub"
    email          = "email"
    email_verified = "email_verified"
  }

  lifecycle {
    # Switched off, the app client stops naming the provider before it is deleted.
    create_before_destroy = true
    ignore_changes = [
      provider_details["attributes_url"],
      provider_details["attributes_url_add_attributes"],
      provider_details["authorize_url"],
      provider_details["oidc_issuer"],
      provider_details["token_request_method"],
      provider_details["token_url"],
    ]
  }
}
