# The dev environment, and what keeps every environment apart, asserted
# against a mocked AWS provider. The prod environment's own properties are in
# security.tftest.hcl. Runs use separate state (state_key), as the two
# environments do (backend/<environment>.s3.tfbackend).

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
      arn = "arn:aws:iam::111122223333:policy/phishai-dev-lambda-boundary"
    }
  }

  mock_resource "aws_dynamodb_table" {
    defaults = {
      arn = "arn:aws:dynamodb:us-east-1:111122223333:table/phishai-dev"
    }
  }

  mock_resource "aws_s3_bucket" {
    defaults = {
      arn                         = "arn:aws:s3:::phishai-dev-audio-111122223333"
      id                          = "phishai-dev-audio-111122223333"
      bucket_regional_domain_name = "phishai-dev-audio-111122223333.s3.us-east-1.amazonaws.com"
    }
  }

  mock_resource "aws_cloudwatch_log_group" {
    defaults = {
      arn = "arn:aws:logs:us-east-1:111122223333:log-group:/aws/lambda/phishai-dev-api"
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
      arn = "arn:aws:iam::111122223333:role/phishai-dev-api"
    }
  }

  mock_resource "aws_lambda_function" {
    defaults = {
      arn        = "arn:aws:lambda:us-east-1:111122223333:function:phishai-dev-api"
      invoke_arn = "arn:aws:apigateway:us-east-1:lambda:path/2015-03-31/functions/arn:aws:lambda:us-east-1:111122223333:function:phishai-dev-api/invocations"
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
          domain_name           = "api-dev.phishai.co"
          resource_record_name  = "_example.api-dev.phishai.co."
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
      arn = "arn:aws:events:us-east-1:111122223333:rule/phishai-dev-pool-filler"
    }
  }

  mock_resource "aws_sns_topic" {
    defaults = {
      arn = "arn:aws:sns:us-east-1:111122223333:phishai-dev-alerts"
    }
  }
}

# environments/dev.tfvars, plus what the deploy passes. The first run checks
# that these equal the committed file, so the tests cannot drift from it.
variables {
  environment                 = "dev"
  user_daily_quota            = 10
  global_daily_quota          = 15
  user_daily_audio_quota      = 2
  global_daily_audio_quota    = 3
  user_daily_pool_quota       = 6
  global_daily_pool_quota     = 6
  pool_filler_daily_quota     = 0
  practice_pool_seeded        = false
  pool_filler_enabled         = false
  lambda_reserved_concurrency = 50
  api_throttling_burst_limit  = 5
  api_throttling_rate_limit   = 2
  demo_throttling_burst_limit = 5
  demo_throttling_rate_limit  = 2
  log_retention_days          = 14
  site_basic_auth_enabled     = true
  signup_mode                 = "open"
  waitlist_ip_daily_quota     = 5
  waitlist_global_daily_quota = 100
  waitlist_max_entries        = 1000

  site_basic_auth_password = "example-example-example"
  alert_email              = "alerts@example.com"
  lambda_zip_path          = "tests/fixtures/fake-lambda-package"
  amplify_app_id           = "d0example0app"
  release_commit           = "0123456789abcdef0123456789abcdef01234567"
  # A mocked provider cannot import (security.tftest.hcl explains); dev
  # imports nothing anyway.
  import_existing_hosting = false
}

run "dev_settings_are_the_committed_tfvars" {
  command = plan

  assert {
    condition = alltrue([
      for key, value in {
        user_daily_quota            = var.user_daily_quota
        global_daily_quota          = var.global_daily_quota
        user_daily_audio_quota      = var.user_daily_audio_quota
        global_daily_audio_quota    = var.global_daily_audio_quota
        user_daily_pool_quota       = var.user_daily_pool_quota
        global_daily_pool_quota     = var.global_daily_pool_quota
        pool_filler_daily_quota     = var.pool_filler_daily_quota
        practice_pool_seeded        = var.practice_pool_seeded
        pool_filler_enabled         = var.pool_filler_enabled
        lambda_reserved_concurrency = var.lambda_reserved_concurrency
        api_throttling_burst_limit  = var.api_throttling_burst_limit
        api_throttling_rate_limit   = var.api_throttling_rate_limit
        demo_throttling_burst_limit = var.demo_throttling_burst_limit
        demo_throttling_rate_limit  = var.demo_throttling_rate_limit
        log_retention_days          = var.log_retention_days
        site_basic_auth_enabled     = var.site_basic_auth_enabled
        waitlist_ip_daily_quota     = var.waitlist_ip_daily_quota
        waitlist_global_daily_quota = var.waitlist_global_daily_quota
        waitlist_max_entries        = var.waitlist_max_entries
      } : tostring(value) == one(regex("(?m)^${key}\\s*=\\s*(\\S+)\\s*$", file("environments/dev.tfvars")))
    ]) && one(regex("(?m)^environment\\s*=\\s*\"([a-z]+)\"", file("environments/dev.tfvars"))) == var.environment && one(regex("(?m)^signup_mode\\s*=\\s*\"([a-z]+)\"", file("environments/dev.tfvars"))) == var.signup_mode
    error_message = "The variables of these runs must equal infra/environments/dev.tfvars."
  }

  # Lower limits than prod's defaults, and still more slots than two UTC days
  # of paid calls can hold.
  assert {
    condition = (
      var.global_daily_quota < 30 && var.global_daily_audio_quota < 5 && var.global_daily_pool_quota < 12 &&
      var.user_daily_pool_quota >= 6 && var.pool_filler_daily_quota + var.user_daily_pool_quota <= var.global_daily_pool_quota &&
      var.lambda_reserved_concurrency < 100 &&
      var.lambda_reserved_concurrency > 2 * (var.global_daily_quota + var.global_daily_audio_quota + var.global_daily_pool_quota)
    )
    error_message = "dev's quotas and concurrency must be below prod's, with concurrency above twice the global quotas (model, audio and pool)."

  }

  # The account limit is 400 and must keep 100 unreserved: prod's default
  # plus dev's reservation fits.
  assert {
    condition     = 100 + var.lambda_reserved_concurrency <= 400 - 100
    error_message = "prod's 100 plus dev's reservation must leave 100 of the account's 400 unreserved."
  }
}

run "dev" {
  command   = apply
  state_key = "dev"

  assert {
    condition     = output.environment == "dev" && output.resource_names.state_key == one(regex("(?m)^key\\s*=\\s*\"([^\"]+)\"", file("backend/dev.s3.tfbackend")))
    error_message = "dev's state key must be the one in backend/dev.s3.tfbackend."
  }

  assert {
    condition     = alltrue([for k, n in output.resource_names : strcontains(n, "phishai-dev") if !contains(["api_domain_name", "site_branch", "state_key"], k)])
    error_message = "Every dev resource name must carry the environment (phishai-dev)."
  }

  assert {
    condition     = output.api_url == "https://api-dev.phishai.co" && aws_apigatewayv2_domain_name.api.domain_name == "api-dev.phishai.co" && aws_acm_certificate.api.domain_name == "api-dev.phishai.co" && aws_route53_record.api.name == "api-dev.phishai.co"
    error_message = "dev's API, its certificate and its DNS record must be api-dev.<domain>."
  }

  # dev references none of prod's resources: no prod name, host or branch
  # appears in anything it configures.
  assert {
    condition = alltrue([
      for text in [
        jsonencode(one(aws_lambda_function.api.environment).variables),
        aws_iam_role_policy.lambda.policy,
        aws_sns_topic_policy.alerts.policy,
        jsonencode(aws_amplify_branch.site.environment_variables),
        jsonencode(one(aws_apigatewayv2_api.main.cors_configuration).allow_origins),
        jsonencode([for r in aws_s3_bucket_cors_configuration.audio.cors_rule : r.allowed_origins]),
        jsonencode(output.resource_names),
        aws_iam_role.lambda.permissions_boundary,
        jsonencode([aws_route53_record.api.name, aws_route53_record.api_cert_validation.name]),
      ] : !strcontains(text, "phishai-prod") && !strcontains(text, "//api.phishai.co") && !strcontains(text, "\"api.phishai.co") && !strcontains(text, "//phishai.co") && !strcontains(text, "www.phishai.co")
    ])
    error_message = "dev must not reference any prod resource, host or origin."
  }

  assert {
    condition     = toset(one(aws_apigatewayv2_api.main.cors_configuration).allow_origins) == toset(["https://dev.phishai.co", "https://dev.d0example0app.amplifyapp.com", "http://localhost:5173"])
    error_message = "dev's CORS must allow exactly its own site origins (the dev subdomain, the Amplify branch URL) and local development."
  }

  assert {
    condition = one(aws_lambda_function.api.environment).variables == tomap({
      TABLE_NAME                  = "phishai-dev"
      AUDIO_BUCKET                = "phishai-dev-audio-111122223333"
      MODEL_ID                    = "global.anthropic.claude-haiku-4-5-20251001-v1:0"
      GUARDRAIL_ID                = "gr0example"
      GUARDRAIL_VERSION           = "1"
      POLLY_VOICE_ID              = "Ruth"
      POLLY_ENGINE                = "generative"
      USER_DAILY_QUOTA            = "10"
      GLOBAL_DAILY_QUOTA          = "15"
      USER_DAILY_AUDIO_QUOTA      = "2"
      GLOBAL_DAILY_AUDIO_QUOTA    = "3"
      USER_DAILY_POOL_QUOTA       = "6"
      GLOBAL_DAILY_POOL_QUOTA     = "6"
      POOL_FILLER_DAILY_QUOTA     = "0"
      SIGNUP_MODE                 = "open"
      WAITLIST_IP_DAILY_QUOTA     = "5"
      WAITLIST_GLOBAL_DAILY_QUOTA = "100"
      WAITLIST_MAX_ENTRIES        = "1000"
      LOG_LEVEL                   = "INFO"
    }) && aws_lambda_function.api.reserved_concurrent_executions == 50 && aws_lambda_function.api.function_name == "phishai-dev-api"
    error_message = "dev's function must use dev's table, bucket and lower quotas."
  }

  # The same protections as prod: authorizer and scope on every signed in
  # route, throttles on every route, the guardrail, the alarms.
  assert {
    condition = alltrue([
      for key, route in aws_apigatewayv2_route.operation :
      route.authorization_type == "JWT" && route.authorization_scopes == toset(["aws.cognito.signin.user.admin"])
      if !startswith(split(" ", key)[1], "/v1/demo/") && key != "POST /v1/waitlist"
    ]) && length([for key, route in aws_apigatewayv2_route.operation : key if route.authorization_type == "NONE"]) == 3
    error_message = "dev's signed in routes must require a Cognito access token, as prod's do; only the demo and the waitlist are public."
  }

  assert {
    condition = alltrue([
      for s in aws_apigatewayv2_stage.default.route_settings :
      s.route_key == "POST /v1/waitlist" ? s.throttling_burst_limit == 5 && s.throttling_rate_limit == 1 : s.throttling_burst_limit == 5 && s.throttling_rate_limit == 2
    ]) && length(aws_apigatewayv2_stage.default.route_settings) == length(aws_apigatewayv2_route.operation)
    error_message = "Every dev route must be throttled with dev's limits, the waitlist with its own."
  }

  assert {
    condition     = one(one(aws_bedrock_guardrail.main.content_policy_config).tier_config).tier_name == "STANDARD" && aws_bedrock_guardrail.main.name == "phishai-dev"
    error_message = "dev must have its own Standard tier guardrail."
  }

  assert {
    condition = alltrue([
      for alarm in [
        aws_cloudwatch_metric_alarm.lambda_errors,
        aws_cloudwatch_metric_alarm.lambda_throttles,
        aws_cloudwatch_metric_alarm.api_5xx,
        aws_cloudwatch_metric_alarm.upstream_model_failures,
        aws_cloudwatch_metric_alarm.pool_filler_failures,
        aws_cloudwatch_metric_alarm.pool_items_unverified,
        aws_cloudwatch_metric_alarm.waitlist_near_capacity,
      ] : alarm.alarm_actions == toset([aws_sns_topic.alerts.arn]) && startswith(alarm.alarm_name, "phishai-dev-")
    ]) && aws_sns_topic.alerts.name == "phishai-dev-alerts"
    error_message = "dev's alarms must notify dev's own topic."
  }

  assert {
    condition     = aws_cognito_user_pool.main.name == "phishai-dev" && aws_cognito_user_pool.main.user_pool_tier == "LITE" && aws_apigatewayv2_authorizer.cognito.jwt_configuration[0].audience == toset([aws_cognito_user_pool_client.web.id])
    error_message = "dev must have its own user pool, and its API must accept only that pool's web client."
  }

  # Applying dev changes nothing prod's site depends on: no app level
  # setting (rewrites, app variables, app basic auth) and no branch but dev.
  assert {
    condition     = length(aws_amplify_app.site) == 0 && !output.manages_hosting_app
    error_message = "dev must not manage the hosting app's app level settings; prod owns them."
  }

  assert {
    condition     = aws_amplify_branch.site.branch_name == "dev" && aws_amplify_branch.site.app_id == "d0example0app" && aws_amplify_branch.site.stage == "DEVELOPMENT" && !aws_amplify_branch.site.enable_auto_build
    error_message = "dev must manage only its own branch (dev), built by the deploy and never on push."
  }

  # The whole build environment is on the branch, so nothing dev sets
  # reaches main's builds.
  assert {
    condition = aws_amplify_branch.site.environment_variables == tomap({
      AMPLIFY_MONOREPO_APP_ROOT = "frontend"
      VITE_API_URL              = "https://api-dev.phishai.co"
      VITE_SITE_URL             = "https://dev.d0example0app.amplifyapp.com"
      VITE_COGNITO_USER_POOL_ID = "us-east-1_EXAMPLE"
      VITE_COGNITO_CLIENT_ID    = "exampleclientid0123456789"
      VITE_AWS_REGION           = "us-east-1"
      VITE_AUDIO_MEDIA_ORIGINS  = "https://phishai-dev-audio-111122223333.s3.us-east-1.amazonaws.com"
      VITE_ENVIRONMENT          = "dev"
      VITE_SIGNUP_MODE          = "open"
      PHISHAI_ROBOTS_TAG        = "noindex, nofollow"
      PHISHAI_RELEASE_COMMIT    = "0123456789abcdef0123456789abcdef01234567"
    })
    error_message = "dev's branch must carry dev's build environment (its API, site URL, Cognito ids, audio origin), the noindex robots tag and the released commit."
  }

  assert {
    condition     = aws_amplify_branch.site.enable_basic_auth && aws_amplify_branch.site.basic_auth_credentials == base64encode("preview:example-example-example")
    error_message = "The dev site must be behind basic auth with the given user name and password."
  }
}

run "prod" {
  command   = apply
  state_key = "prod"

  variables {
    environment                 = "prod"
    user_daily_quota            = 20
    global_daily_quota          = 30
    user_daily_audio_quota      = 3
    global_daily_audio_quota    = 5
    user_daily_pool_quota       = 6
    global_daily_pool_quota     = 12
    pool_filler_daily_quota     = 6
    lambda_reserved_concurrency = 100
    api_throttling_burst_limit  = 10
    api_throttling_rate_limit   = 5
    demo_throttling_burst_limit = 10
    demo_throttling_rate_limit  = 5
    log_retention_days          = 30
    site_basic_auth_enabled     = false
    site_basic_auth_password    = null
  }

  assert {
    condition     = output.resource_names.state_key == one(regex("(?m)^key\\s*=\\s*\"([^\"]+)\"", file("backend/prod.s3.tfbackend")))
    error_message = "prod's state key must be the one in backend/prod.s3.tfbackend."
  }

  assert {
    condition     = output.manages_hosting_app && aws_amplify_branch.site.branch_name == "main" && aws_amplify_branch.site.environment_variables["PHISHAI_ROBOTS_TAG"] == "all" && !aws_amplify_branch.site.enable_basic_auth
    error_message = "prod must own the app settings and its public, indexable main branch."
  }
}

# Nothing two environments create may share a name, and their state keys,
# API hosts and site branches differ.
run "environments_never_share_a_name_or_state" {
  command = plan

  assert {
    condition     = length(setintersection(toset(values(run.dev.resource_names)), toset(values(run.prod.resource_names)))) == 0
    error_message = "dev and prod must not share any resource name, API host, site branch or state key."
  }

  assert {
    condition     = run.dev.resource_names.state_key == "phishai/dev/terraform.tfstate" && run.prod.resource_names.state_key == "phishai/prod/terraform.tfstate"
    error_message = "Each environment must keep its state under its own key in the shared bucket."
  }

  # Exactly one environment owns the app level settings.
  assert {
    condition     = length([for m in [run.dev.manages_hosting_app, run.prod.manages_hosting_app] : m if m]) == 1
    error_message = "Exactly one environment may own the hosting app's app level settings."
  }
}

# Only the robots tag on the branch marks a preview, and only dev has it.
run "noindex_is_on_dev_only" {
  command = plan

  assert {
    condition     = run.dev.site_build_environment["PHISHAI_ROBOTS_TAG"] == "noindex, nofollow" && run.prod.site_build_environment["PHISHAI_ROBOTS_TAG"] == "all"
    error_message = "The dev site must be served noindex and the production site must not."
  }

  assert {
    condition     = alltrue([for name, e in jsondecode(file("environments.json")).environments : strcontains(e.robotsTag, "noindex") == (name == run.dev.environment)])
    error_message = "infra/environments.json must mark dev, and only dev, noindex."
  }
}

run "dev_without_a_password_is_refused" {
  command = plan

  variables {
    site_basic_auth_password = null
  }

  expect_failures = [var.site_basic_auth_password]
}

run "dev_password_shorter_than_16_characters_is_refused" {
  command = plan

  variables {
    site_basic_auth_password = "short"
  }

  expect_failures = [var.site_basic_auth_password]
}

run "dev_without_basic_auth_has_no_credentials" {
  command   = apply
  state_key = "dev-open"

  variables {
    site_basic_auth_enabled  = false
    site_basic_auth_password = null
  }

  assert {
    condition     = !aws_amplify_branch.site.enable_basic_auth && aws_amplify_branch.site.basic_auth_credentials == null
    error_message = "With basic auth off the branch must carry no credentials."
  }
}

run "rejects_a_basic_auth_user_name_with_a_colon" {
  command = plan

  variables {
    site_basic_auth_username = "pre:view"
  }

  expect_failures = [var.site_basic_auth_username]
}
