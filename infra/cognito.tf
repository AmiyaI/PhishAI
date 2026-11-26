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
}

# Public client for the single page app: no secret, SRP sign in only.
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
}
