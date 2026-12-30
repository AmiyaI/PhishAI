# Social sign-in (infra/cognito.tf, infra/signin_link.tf), asserted against a
# mocked AWS provider: off by default with nothing created and the app client
# exactly as before, on per provider with its credentials, and refused when a
# provider is enabled without them. No AWS credentials are needed. The dummy
# Apple key's header is split with an interpolation so the secret scan does not
# read it as a key.

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = {
      account_id = "111122223333"
    }
  }

  mock_data "aws_partition" {
    defaults = {
      partition  = "aws"
      dns_suffix = "amazonaws.com"
    }
  }

  mock_data "aws_route53_zone" {
    defaults = {
      zone_id = "Z0EXAMPLE0ZONE"
      name    = "phishai.co"
    }
  }

  mock_data "aws_iam_policy" {
    defaults = {
      arn = "arn:aws:iam::111122223333:policy/phishai-prod-lambda-boundary"
    }
  }

  override_data {
    target = data.aws_iam_policy.signin_link_boundary[0]
    values = { arn = "arn:aws:iam::111122223333:policy/phishai-prod-signin-link-boundary" }
  }

  mock_resource "aws_dynamodb_table" {
    defaults = {
      arn = "arn:aws:dynamodb:us-east-1:111122223333:table/phishai-prod"
    }
  }

  mock_resource "aws_s3_bucket" {
    defaults = {
      arn                         = "arn:aws:s3:::phishai-prod-audio-111122223333"
      id                          = "phishai-prod-audio-111122223333"
      bucket_regional_domain_name = "phishai-prod-audio-111122223333.s3.us-east-1.amazonaws.com"
    }
  }

  mock_resource "aws_cloudwatch_log_group" {
    defaults = {
      arn = "arn:aws:logs:us-east-1:111122223333:log-group:/aws/lambda/phishai-prod-api"
    }
  }

  mock_resource "aws_bedrock_guardrail" {
    defaults = {
      guardrail_arn = "arn:aws:bedrock:us-east-1:111122223333:guardrail/gr0example"
      guardrail_id  = "gr0example"
    }
  }

  mock_resource "aws_bedrock_guardrail_version" {
    defaults = {
      version = "1"
    }
  }

  mock_resource "aws_iam_role" {
    defaults = {
      arn = "arn:aws:iam::111122223333:role/phishai-prod-api"
    }
  }

  mock_resource "aws_lambda_function" {
    defaults = {
      arn        = "arn:aws:lambda:us-east-1:111122223333:function:phishai-prod-api"
      invoke_arn = "arn:aws:apigateway:us-east-1:lambda:path/2015-03-31/functions/arn:aws:lambda:us-east-1:111122223333:function:phishai-prod-api/invocations"
    }
  }

  mock_resource "aws_apigatewayv2_api" {
    defaults = {
      id            = "api0example"
      execution_arn = "arn:aws:execute-api:us-east-1:111122223333:api0example"
      api_endpoint  = "https://api0example.execute-api.us-east-1.amazonaws.com"
    }
  }

  mock_resource "aws_apigatewayv2_authorizer" {
    defaults = {
      id = "authz0example"
    }
  }

  mock_resource "aws_cognito_user_pool" {
    defaults = {
      id       = "us-east-1_EXAMPLE"
      arn      = "arn:aws:cognito-idp:us-east-1:111122223333:userpool/us-east-1_EXAMPLE"
      endpoint = "cognito-idp.us-east-1.amazonaws.com/us-east-1_EXAMPLE"
    }
  }

  mock_resource "aws_cognito_user_pool_client" {
    defaults = {
      id = "exampleclientid0123456789"
    }
  }

  mock_resource "aws_acm_certificate" {
    defaults = {
      arn = "arn:aws:acm:us-east-1:111122223333:certificate/00000000-0000-0000-0000-000000000000"
      domain_validation_options = [
        {
          domain_name           = "api.phishai.co"
          resource_record_name  = "_example.api.phishai.co."
          resource_record_type  = "CNAME"
          resource_record_value = "_example.acm-validations.aws."
        }
      ]
    }
  }

  mock_resource "aws_apigatewayv2_domain_name" {
    defaults = {
      # Mocked per block element: only the computed attributes.
      domain_name_configuration = {
        hosted_zone_id     = "Z1UJRXOUMOOFQ8"
        target_domain_name = "d-example.execute-api.us-east-1.amazonaws.com"
      }
    }
  }

  mock_resource "aws_cloudwatch_event_rule" {
    defaults = {
      arn = "arn:aws:events:us-east-1:111122223333:rule/phishai-prod-pool-filler"
    }
  }

  mock_resource "aws_sns_topic" {
    defaults = {
      arn = "arn:aws:sns:us-east-1:111122223333:phishai-prod-alerts"
    }
  }
}

# What environments/prod.tfvars sets, plus the values the deploy passes.
variables {
  environment             = "prod"
  signup_mode             = "open"
  site_basic_auth_enabled = false
  alert_email             = "alerts@example.com"
  lambda_zip_path         = "tests/fixtures/fake-lambda-package"
  amplify_app_id          = "d0example0app"
  import_existing_hosting = false
  release_commit          = "0123456789abcdef0123456789abcdef01234567"
}

run "off_by_default_creates_nothing_and_leaves_the_client_as_it_was" {
  command = apply

  assert {
    condition = alltrue([
      length(aws_cognito_user_pool_domain.main) == 0,
      length(aws_cognito_identity_provider.google) == 0,
      length(aws_cognito_identity_provider.apple) == 0,
      length(aws_lambda_function.signin_link) == 0,
      length(aws_iam_role.signin_link) == 0,
      length(aws_iam_role_policy.signin_link) == 0,
      length(aws_lambda_permission.signin_link_cognito) == 0,
      length(aws_cloudwatch_log_group.signin_link) == 0,
      length(aws_cognito_user_pool.main.lambda_config) == 0,
    ])
    error_message = "With every provider off, no social sign-in resource and no pool trigger may exist."
  }

  # What DescribeUserPoolClient reports for the live client, which has no
  # OAuth: the plan of an environment that keeps the providers off is a no-op.
  assert {
    condition = alltrue([
      aws_cognito_user_pool_client.web.allowed_oauth_flows_user_pool_client == false,
      length(aws_cognito_user_pool_client.web.allowed_oauth_flows) == 0,
      length(aws_cognito_user_pool_client.web.allowed_oauth_scopes) == 0,
      length(aws_cognito_user_pool_client.web.callback_urls) == 0,
      length(aws_cognito_user_pool_client.web.logout_urls) == 0,
      length(aws_cognito_user_pool_client.web.supported_identity_providers) == 0,
      toset(aws_cognito_user_pool_client.web.explicit_auth_flows) == toset(["ALLOW_USER_SRP_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"]),
    ])
    error_message = "With every provider off, the app client must have no OAuth settings and keep SRP sign in."
  }

  assert {
    condition     = !contains(keys(aws_amplify_branch.site.environment_variables), "VITE_COGNITO_OAUTH_DOMAIN") && !contains(keys(aws_amplify_branch.site.environment_variables), "VITE_SOCIAL_SIGN_IN") && length(output.social_sign_in_providers) == 0
    error_message = "With every provider off, the site must not be built with social sign-in."
  }

  assert {
    condition     = output.social_sign_in_redirect_uri == "https://phishai-prod-signin.auth.us-east-1.amazoncognito.com/oauth2/idpresponse"
    error_message = "The redirect URI to register with the providers is known before any is enabled."
  }
}

run "google_on_creates_the_provider_domain_trigger_and_client_flow" {
  command = apply

  variables {
    google_sign_in_enabled = true
    google_client_id       = "123456789012-abcdefghijklmnop.apps.googleusercontent.com"
    google_client_secret   = "test-only-not-a-secret"
  }

  assert {
    condition = alltrue([
      length(aws_cognito_identity_provider.google) == 1,
      length(aws_cognito_identity_provider.apple) == 0,
      aws_cognito_identity_provider.google[0].provider_name == "Google",
      aws_cognito_identity_provider.google[0].provider_type == "Google",
      aws_cognito_identity_provider.google[0].provider_details["authorize_scopes"] == "openid email",
      aws_cognito_identity_provider.google[0].attribute_mapping == tomap({ username = "sub", email = "email", email_verified = "email_verified" }),
    ])
    error_message = "Google must be configured with the openid and email scopes and map only the email, its verification and the subject."
  }

  assert {
    condition     = aws_cognito_user_pool_domain.main[0].domain == "phishai-prod-signin" && aws_cognito_user_pool_domain.main[0].managed_login_version == 1 && aws_cognito_user_pool_domain.main[0].certificate_arn == null
    error_message = "The redirect flow must use the Cognito prefix domain with the classic hosted UI (the Lite plan's only option)."
  }

  assert {
    condition = alltrue([
      aws_cognito_user_pool_client.web.allowed_oauth_flows_user_pool_client,
      toset(aws_cognito_user_pool_client.web.allowed_oauth_flows) == toset(["code"]),
      toset(aws_cognito_user_pool_client.web.allowed_oauth_scopes) == toset(["openid", "email", "aws.cognito.signin.user.admin"]),
      toset(aws_cognito_user_pool_client.web.supported_identity_providers) == toset(["Google"]),
      toset(aws_cognito_user_pool_client.web.explicit_auth_flows) == toset(["ALLOW_USER_SRP_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"]),
      !aws_cognito_user_pool_client.web.generate_secret,
    ])
    error_message = "The client must allow only the code flow, the scopes the authorizer needs, and Google (never COGNITO), and keep SRP."
  }

  # The authorizer's scope is the one the client grants federated tokens.
  assert {
    condition     = alltrue([for r in aws_apigatewayv2_route.operation : r.authorization_type == "NONE" || contains(aws_cognito_user_pool_client.web.allowed_oauth_scopes, one(r.authorization_scopes))])
    error_message = "Every authorized route's scope must be one a federated access token carries."
  }

  assert {
    condition     = toset(aws_cognito_user_pool_client.web.callback_urls) == toset(["https://phishai.co/app/auth/callback", "https://www.phishai.co/app/auth/callback"]) && toset(aws_cognito_user_pool_client.web.logout_urls) == toset(["https://phishai.co/", "https://www.phishai.co/"])
    error_message = "prod must redirect only to its own https origins, never to localhost."
  }

  assert {
    condition     = aws_amplify_branch.site.environment_variables["VITE_COGNITO_OAUTH_DOMAIN"] == "phishai-prod-signin.auth.us-east-1.amazoncognito.com" && aws_amplify_branch.site.environment_variables["VITE_SOCIAL_SIGN_IN"] == "google"
    error_message = "The site must be built with the Cognito domain and the enabled providers."
  }

  assert {
    condition = alltrue([
      length(aws_cognito_user_pool.main.lambda_config) == 1,
      aws_lambda_function.signin_link[0].handler == "phishai.signin_link.open_handler",
      length(aws_lambda_function.signin_link[0].environment) == 0,
      aws_lambda_function.signin_link[0].timeout <= 5,
      aws_lambda_function.signin_link[0].memory_size == 512,
      aws_lambda_function.signin_link[0].function_name == "phishai-prod-signin-link",
      aws_lambda_permission.signin_link_cognito[0].principal == "cognito-idp.amazonaws.com",
      aws_lambda_permission.signin_link_cognito[0].source_arn == aws_cognito_user_pool.main.arn,
      aws_iam_role.signin_link[0].permissions_boundary == "arn:aws:iam::111122223333:policy/phishai-prod-signin-link-boundary",
      aws_iam_role.lambda.permissions_boundary == "arn:aws:iam::111122223333:policy/phishai-prod-lambda-boundary",
    ])
    error_message = "The pre sign-up trigger must be attached, bounded, invocable only by this pool and within Cognito's 5 second limit."
  }

  # Exactly the two calls backend/src/phishai/signin_link.py makes, on this
  # pool only, plus its own logs.
  assert {
    condition = alltrue([
      length(jsondecode(aws_iam_role_policy.signin_link[0].policy).Statement) == 2,
      toset(flatten([for s in jsondecode(aws_iam_role_policy.signin_link[0].policy).Statement : s.Action if s.Sid == "FindAndLinkUsers"])) == toset(["cognito-idp:ListUsers", "cognito-idp:AdminLinkProviderForUser"]),
      one([for s in jsondecode(aws_iam_role_policy.signin_link[0].policy).Statement : s.Resource if s.Sid == "FindAndLinkUsers"]) == aws_cognito_user_pool.main.arn,
      toset(flatten([for s in jsondecode(aws_iam_role_policy.signin_link[0].policy).Statement : s.Action if s.Sid == "WriteOwnLogs"])) == toset(["logs:CreateLogStream", "logs:PutLogEvents"]),
      alltrue([for s in jsondecode(aws_iam_role_policy.signin_link[0].policy).Statement : s.Effect == "Allow" && !strcontains(jsonencode(s.Resource), "*") || s.Sid == "WriteOwnLogs"]),
    ])
    error_message = "The trigger's role may only find and link users of this pool and write its own logs."
  }
}

# Waitlist mode takes no new account through a provider either. The trigger
# refuses it (backend/tests/unit/test_signin_link.py), whatever the pool's own
# setting does for federated sign-ups, which AWS does not say.
run "waitlist_mode_attaches_the_trigger_that_makes_no_account" {
  command = apply

  variables {
    signup_mode            = "waitlist"
    google_sign_in_enabled = true
    google_client_id       = "123456789012-abcdefghijklmnop.apps.googleusercontent.com"
    google_client_secret   = "test-only-not-a-secret"
  }

  assert {
    condition = alltrue([
      aws_lambda_function.signin_link[0].handler == "phishai.signin_link.waitlist_handler",
      length(aws_lambda_function.signin_link[0].environment) == 0,
      aws_cognito_user_pool.main.lambda_config[0].pre_sign_up == aws_lambda_function.signin_link[0].arn,
      aws_cognito_user_pool.main.admin_create_user_config[0].allow_admin_create_user_only,
      aws_amplify_branch.site.environment_variables["VITE_SIGNUP_MODE"] == "waitlist",
      aws_amplify_branch.site.environment_variables["VITE_SOCIAL_SIGN_IN"] == "google",
    ])
    error_message = "In waitlist mode the pool must run the trigger that refuses new accounts, and the site must know both settings."
  }
}

run "apple_on_alone_offers_only_apple" {
  command = apply

  variables {
    apple_sign_in_enabled = true
    apple_services_id     = "com.example.phishai.signin"
    apple_team_id         = "ABCDE12345"
    apple_key_id          = "KEY1234567"
    apple_private_key     = "-----BEGIN ${"PRIVATE"} KEY-----\ntest-only\n-----END ${"PRIVATE"} KEY-----\n"
  }

  assert {
    condition = alltrue([
      length(aws_cognito_identity_provider.google) == 0,
      aws_cognito_identity_provider.apple[0].provider_name == "SignInWithApple",
      aws_cognito_identity_provider.apple[0].provider_details["authorize_scopes"] == "email",
      aws_cognito_identity_provider.apple[0].provider_details["team_id"] == "ABCDE12345",
      aws_cognito_identity_provider.apple[0].provider_details["key_id"] == "KEY1234567",
      toset(aws_cognito_user_pool_client.web.supported_identity_providers) == toset(["SignInWithApple"]),
      aws_amplify_branch.site.environment_variables["VITE_SOCIAL_SIGN_IN"] == "apple",
    ])
    error_message = "Apple alone must offer only Apple, asking for the email scope only."
  }
}

# After an environment that had a provider on: everything of it goes, and what
# stays no longer names it. The order (the pool and the client first) is
# .github/scripts/test_environments.py's.
run "switching_off_again_leaves_nothing_behind" {
  command = apply

  assert {
    condition = alltrue([
      length(aws_cognito_user_pool.main.lambda_config) == 0,
      length(aws_lambda_function.signin_link) == 0,
      length(aws_iam_role.signin_link) == 0,
      length(aws_cognito_identity_provider.apple) == 0,
      length(aws_cognito_user_pool_domain.main) == 0,
      !aws_cognito_user_pool_client.web.allowed_oauth_flows_user_pool_client,
      length(aws_cognito_user_pool_client.web.supported_identity_providers) == 0,
      length(aws_cognito_user_pool_client.web.callback_urls) == 0,
    ])
    error_message = "Switching the providers off must remove the domain, the provider, the trigger and the client's OAuth settings."
  }
}

run "both_on_lists_both_providers" {
  command = plan

  variables {
    google_sign_in_enabled = true
    google_client_id       = "123456789012-abcdefghijklmnop.apps.googleusercontent.com"
    google_client_secret   = "test-only-not-a-secret"
    apple_sign_in_enabled  = true
    apple_services_id      = "com.example.phishai.signin"
    apple_team_id          = "ABCDE12345"
    apple_key_id           = "KEY1234567"
    apple_private_key      = "-----BEGIN ${"PRIVATE"} KEY-----\ntest-only\n-----END ${"PRIVATE"} KEY-----\n"
  }

  assert {
    condition     = join(",", output.social_sign_in_providers) == "apple,google" && length(aws_cognito_user_pool_domain.main) == 1 && length(aws_lambda_function.signin_link) == 1
    error_message = "Both providers share one domain and one trigger."
  }
}

run "a_custom_domain_prefix_is_used_when_set" {
  command = plan

  variables {
    google_sign_in_enabled       = true
    google_client_id             = "123456789012-abcdefghijklmnop.apps.googleusercontent.com"
    google_client_secret         = "test-only-not-a-secret"
    social_sign_in_domain_prefix = "phishai-learn"
  }

  assert {
    condition     = aws_cognito_user_pool_domain.main[0].domain == "phishai-learn" && output.social_sign_in_redirect_uri == "https://phishai-learn.auth.us-east-1.amazoncognito.com/oauth2/idpresponse"
    error_message = "The domain and the redirect URI must follow social_sign_in_domain_prefix."
  }
}

run "rejects_a_reserved_word_in_the_domain_prefix" {
  command = plan

  variables {
    social_sign_in_domain_prefix = "phishai-cognito"
  }

  expect_failures = [var.social_sign_in_domain_prefix]
}

run "rejects_google_without_a_secret" {
  command = plan

  variables {
    google_sign_in_enabled = true
    google_client_id       = "123456789012-abcdefghijklmnop.apps.googleusercontent.com"
  }

  expect_failures = [var.google_client_secret]
}

run "rejects_google_without_a_client_id" {
  command = plan

  variables {
    google_sign_in_enabled = true
    google_client_secret   = "test-only-not-a-secret"
  }

  expect_failures = [var.google_client_id]
}

run "rejects_apple_without_its_key" {
  command = plan

  variables {
    apple_sign_in_enabled = true
    apple_services_id     = "com.example.phishai.signin"
    apple_team_id         = "ABCDE12345"
    apple_key_id          = "KEY1234567"
  }

  expect_failures = [var.apple_private_key]
}

run "rejects_apple_without_its_ids" {
  command = plan

  variables {
    apple_sign_in_enabled = true
    apple_private_key     = "-----BEGIN ${"PRIVATE"} KEY-----\ntest-only\n-----END ${"PRIVATE"} KEY-----\n"
  }

  expect_failures = [var.apple_services_id, var.apple_team_id, var.apple_key_id]
}
