# Security-critical properties of the stack, asserted against a mocked AWS
# provider. No AWS credentials are needed and nothing is created.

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

  mock_resource "aws_dynamodb_table" {
    defaults = {
      arn = "arn:aws:dynamodb:us-east-1:111122223333:table/phishai-prod"
    }
  }

  mock_resource "aws_s3_bucket" {
    defaults = {
      arn = "arn:aws:s3:::phishai-prod-audio-111122223333"
      id  = "phishai-prod-audio-111122223333"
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

  mock_resource "aws_sns_topic" {
    defaults = {
      arn = "arn:aws:sns:us-east-1:111122223333:phishai-prod-alerts"
    }
  }
}

variables {
  alert_email     = "alerts@example.com"
  lambda_zip_path = "tests/fixtures/fake-lambda-package"
}

run "every_non_demo_route_requires_the_jwt_authorizer" {
  command = apply

  assert {
    condition = toset(keys(aws_apigatewayv2_route.operation)) == toset([
      "GET /v1/demo/scenarios",
      "POST /v1/demo/scenarios/{scenarioId}/attempts",
      "POST /v1/scenarios",
      "POST /v1/scenarios/{scenarioId}/attempts",
      "POST /v1/scenarios/{scenarioId}/audio",
      "GET /v1/me/progress",
      "POST /v1/analyses",
    ])
    error_message = "Routes must be exactly one per operation in api/openapi.yaml."
  }

  assert {
    condition = alltrue([
      for key, route in aws_apigatewayv2_route.operation :
      route.authorization_type == "JWT" && route.authorizer_id == aws_apigatewayv2_authorizer.cognito.id
      if !startswith(split(" ", key)[1], "/v1/demo/")
    ])
    error_message = "Every non-demo route must use the Cognito JWT authorizer."
  }

  assert {
    condition = length([
      for key, route in aws_apigatewayv2_route.operation : key
      if route.authorization_type == "NONE"
    ]) == 2
    error_message = "Only the two demo routes may be public."
  }

  assert {
    condition     = aws_apigatewayv2_authorizer.cognito.authorizer_type == "JWT" && one(aws_apigatewayv2_authorizer.cognito.jwt_configuration).issuer == "https://cognito-idp.us-east-1.amazonaws.com/us-east-1_EXAMPLE"
    error_message = "The authorizer must validate tokens issued by this user pool."
  }

  assert {
    condition     = aws_apigatewayv2_api.main.disable_execute_api_endpoint
    error_message = "The default execute-api endpoint must be disabled so traffic only enters through the custom domain."
  }
}

run "stage_is_throttled_and_access_logged" {
  command = apply

  assert {
    condition     = one(aws_apigatewayv2_stage.default.default_route_settings).throttling_burst_limit == 10 && one(aws_apigatewayv2_stage.default.default_route_settings).throttling_rate_limit == 5
    error_message = "Default route throttling must be set from the variables."
  }

  # Each route gets its own bucket so a flood on the public demo routes cannot
  # use up the allowance of the signed in routes.
  assert {
    condition     = toset([for s in aws_apigatewayv2_stage.default.route_settings : s.route_key]) == toset(keys(aws_apigatewayv2_route.operation))
    error_message = "Every route must have its own throttling settings."
  }

  assert {
    condition = alltrue([
      for s in aws_apigatewayv2_stage.default.route_settings :
      s.throttling_burst_limit == 10 && s.throttling_rate_limit == 5
    ])
    error_message = "Route throttling must be set from the variables."
  }

  assert {
    condition     = aws_apigatewayv2_stage.default.name == "$default" && aws_apigatewayv2_stage.default.auto_deploy
    error_message = "The $default stage must auto deploy."
  }

  assert {
    condition     = length(aws_apigatewayv2_stage.default.access_log_settings) == 1
    error_message = "Access logging must be enabled."
  }
}

run "cors_allows_only_site_origins" {
  command = apply

  assert {
    condition     = !contains(one(aws_apigatewayv2_api.main.cors_configuration).allow_origins, "*")
    error_message = "API CORS must not allow every origin."
  }

  assert {
    condition     = toset(one(aws_apigatewayv2_api.main.cors_configuration).allow_origins) == toset(["https://phishai.co", "https://www.phishai.co", "http://localhost:5173"])
    error_message = "API CORS must allow exactly the site origins."
  }

  assert {
    condition     = toset(one(aws_apigatewayv2_api.main.cors_configuration).allow_methods) == toset(["GET", "POST"]) && toset(one(aws_apigatewayv2_api.main.cors_configuration).allow_headers) == toset(["authorization", "content-type"])
    error_message = "API CORS must allow only GET and POST with the authorization and content-type headers."
  }

  assert {
    condition     = toset(one(aws_apigatewayv2_api.main.cors_configuration).expose_headers) == toset(["retry-after"])
    error_message = "The browser must be able to read Retry-After on quota responses."
  }

  assert {
    condition = alltrue([
      for rule in aws_s3_bucket_cors_configuration.audio.cors_rule :
      !contains(rule.allowed_origins, "*") && toset(rule.allowed_methods) == toset(["GET"])
    ])
    error_message = "Audio bucket CORS must allow only GET from the site origins."
  }
}

run "audio_bucket_is_private_and_tls_only" {
  command = apply

  assert {
    condition = alltrue([
      aws_s3_bucket_public_access_block.audio.block_public_acls,
      aws_s3_bucket_public_access_block.audio.block_public_policy,
      aws_s3_bucket_public_access_block.audio.ignore_public_acls,
      aws_s3_bucket_public_access_block.audio.restrict_public_buckets,
    ])
    error_message = "All four public access block settings must be on."
  }

  assert {
    condition = anytrue([
      for s in jsondecode(aws_s3_bucket_policy.audio.policy).Statement :
      s.Effect == "Deny" && s.Condition.Bool["aws:SecureTransport"] == "false" && s.Principal == "*"
    ])
    error_message = "The bucket policy must deny requests that do not use TLS."
  }

  assert {
    condition = alltrue([
      for s in jsondecode(aws_s3_bucket_policy.audio.policy).Statement : s.Effect == "Deny"
    ])
    error_message = "The bucket policy must only contain Deny statements; access is granted through IAM."
  }

  assert {
    condition     = one(aws_s3_bucket_ownership_controls.audio.rule).object_ownership == "BucketOwnerEnforced"
    error_message = "ACLs must be disabled on the audio bucket."
  }

  assert {
    condition = anytrue([
      for rule in aws_s3_bucket_lifecycle_configuration.audio.rule :
      rule.status == "Enabled" && one(rule.filter).prefix == "audio/" && one(rule.expiration).days == 30
    ])
    error_message = "Objects under audio/ must expire after 30 days."
  }

  assert {
    condition = alltrue([
      for rule in aws_s3_bucket_server_side_encryption_configuration.audio.rule :
      one(rule.apply_server_side_encryption_by_default).sse_algorithm != ""
    ])
    error_message = "Default encryption must be configured."
  }
}

run "lambda_policy_is_least_privilege" {
  command = apply

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.lambda.policy).Statement :
      alltrue([for r in flatten([s.Resource]) : r != "*"]) || toset(flatten([s.Action])) == toset(["polly:SynthesizeSpeech"])
    ])
    error_message = "Only polly:SynthesizeSpeech may use Resource \"*\" (a stock voice with no lexicon has no resource ARN)."
  }

  assert {
    condition = alltrue(flatten([
      for s in jsondecode(aws_iam_role_policy.lambda.policy).Statement :
      [for a in flatten([s.Action]) : !strcontains(a, "*")]
    ]))
    error_message = "Actions must be listed explicitly, never with wildcards."
  }

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.lambda.policy).Statement : s.Effect == "Allow" && !can(s.NotAction) && !can(s.NotResource)
    ])
    error_message = "The function policy must only use Allow with Action and Resource."
  }

  assert {
    condition = one([
      for s in jsondecode(aws_iam_role_policy.lambda.policy).Statement : s
      if contains(flatten([s.Action]), "dynamodb:GetItem")
    ]).Resource == "arn:aws:dynamodb:us-east-1:111122223333:table/phishai-prod"
    error_message = "DynamoDB access must be limited to this table."
  }

  assert {
    condition = toset(flatten([
      for s in jsondecode(aws_iam_role_policy.lambda.policy).Statement : flatten([s.Action])
      if startswith(flatten([s.Action])[0], "dynamodb:")
    ])) == toset(["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"])
    error_message = "Only the DynamoDB item actions the API uses may be granted."
  }

  assert {
    condition = one([
      for s in jsondecode(aws_iam_role_policy.lambda.policy).Statement : s
      if contains(flatten([s.Action]), "s3:PutObject")
    ]).Resource == "arn:aws:s3:::phishai-prod-audio-111122223333/audio/*"
    error_message = "S3 access must be limited to the audio/ prefix of this bucket."
  }

  assert {
    condition = one([
      for s in jsondecode(aws_iam_role_policy.lambda.policy).Statement : s
      if contains(flatten([s.Action]), "bedrock:ApplyGuardrail")
    ]).Resource == "arn:aws:bedrock:us-east-1:111122223333:guardrail/gr0example"
    error_message = "ApplyGuardrail must be limited to this guardrail."
  }

  assert {
    condition     = aws_iam_role.lambda.permissions_boundary == "arn:aws:iam::111122223333:policy/phishai-prod-lambda-boundary"
    error_message = "The function role must carry the permissions boundary created by bootstrap."
  }
}

run "bedrock_policy_matches_the_global_inference_profile_shape" {
  command = apply

  # Shape documented at
  # https://docs.aws.amazon.com/bedrock/latest/userguide/global-cross-region-inference.html
  assert {
    condition = one([
      for s in jsondecode(aws_iam_role_policy.lambda.policy).Statement : s
      if s.Sid == "InvokeGlobalInferenceProfile"
      ]) == {
      Sid       = "InvokeGlobalInferenceProfile"
      Effect    = "Allow"
      Action    = "bedrock:InvokeModel"
      Resource  = "arn:aws:bedrock:us-east-1:111122223333:inference-profile/global.anthropic.claude-haiku-5-5"
      Condition = { StringEquals = { "aws:RequestedRegion" = "us-east-1" } }
    }
    error_message = "The inference profile statement does not match the documented shape."
  }

  assert {
    condition = one([
      for s in jsondecode(aws_iam_role_policy.lambda.policy).Statement : s
      if s.Sid == "InvokeInRegionFoundationModel"
      ]) == {
      Sid      = "InvokeInRegionFoundationModel"
      Effect   = "Allow"
      Action   = "bedrock:InvokeModel"
      Resource = "arn:aws:bedrock:us-east-1::foundation-model/anthropic.claude-haiku-5-5"
      Condition = { StringEquals = {
        "aws:RequestedRegion"         = "us-east-1"
        "bedrock:InferenceProfileArn" = "arn:aws:bedrock:us-east-1:111122223333:inference-profile/global.anthropic.claude-haiku-5-5"
      } }
    }
    error_message = "The in-region foundation model statement does not match the documented shape."
  }

  assert {
    condition = one([
      for s in jsondecode(aws_iam_role_policy.lambda.policy).Statement : s
      if s.Sid == "InvokeGlobalFoundationModel"
      ]) == {
      Sid      = "InvokeGlobalFoundationModel"
      Effect   = "Allow"
      Action   = "bedrock:InvokeModel"
      Resource = "arn:aws:bedrock:::foundation-model/anthropic.claude-haiku-5-5"
      Condition = { StringEquals = {
        "aws:RequestedRegion"         = "unspecified"
        "bedrock:InferenceProfileArn" = "arn:aws:bedrock:us-east-1:111122223333:inference-profile/global.anthropic.claude-haiku-5-5"
      } }
    }
    error_message = "The global foundation model statement does not match the documented shape."
  }
}

run "lambda_is_bounded_and_configured" {
  command = apply

  assert {
    condition     = aws_lambda_function.api.reserved_concurrent_executions == 5
    error_message = "Reserved concurrency must be set from the variable."
  }

  assert {
    condition     = aws_lambda_function.api.runtime == "python3.14" && toset(aws_lambda_function.api.architectures) == toset(["arm64"])
    error_message = "The function must run python3.14 on arm64."
  }

  assert {
    condition     = aws_lambda_function.api.handler == "phishai.handler.lambda_handler" && aws_lambda_function.api.memory_size == 512 && aws_lambda_function.api.timeout == 30
    error_message = "Handler, memory and timeout must match the architecture."
  }

  assert {
    condition     = one(aws_lambda_function.api.logging_config).log_format == "JSON" && one(aws_lambda_function.api.logging_config).log_group == aws_cloudwatch_log_group.lambda.name
    error_message = "The function must log JSON to its explicit log group."
  }

  assert {
    condition     = aws_cloudwatch_log_group.lambda.retention_in_days == 30 && aws_cloudwatch_log_group.api_access.retention_in_days == 30
    error_message = "Log groups must keep logs for 30 days."
  }

  assert {
    condition = one(aws_lambda_function.api.environment).variables == tomap({
      TABLE_NAME         = aws_dynamodb_table.main.name
      AUDIO_BUCKET       = aws_s3_bucket.audio.bucket
      MODEL_ID           = "global.anthropic.claude-haiku-5-5"
      GUARDRAIL_ID       = "gr0example"
      GUARDRAIL_VERSION  = "1"
      POLLY_VOICE_ID     = "Ruth"
      POLLY_ENGINE       = "generative"
      USER_DAILY_QUOTA   = "30"
      GLOBAL_DAILY_QUOTA = "100"
      LOG_LEVEL          = "INFO"
    })
    error_message = "Function environment variables do not match the backend contract."
  }

  assert {
    condition     = aws_lambda_permission.api_gateway.principal == "apigateway.amazonaws.com" && aws_lambda_permission.api_gateway.source_arn == "arn:aws:execute-api:us-east-1:111122223333:api0example/*/*"
    error_message = "Only this API may invoke the function."
  }
}

run "table_is_protected" {
  command = apply

  assert {
    condition     = aws_dynamodb_table.main.billing_mode == "PAY_PER_REQUEST" && aws_dynamodb_table.main.hash_key == "pk" && aws_dynamodb_table.main.range_key == "sk"
    error_message = "The table must be on demand with pk/sk keys."
  }

  assert {
    condition     = one(aws_dynamodb_table.main.point_in_time_recovery).enabled && aws_dynamodb_table.main.deletion_protection_enabled
    error_message = "Point in time recovery and deletion protection must be on."
  }

  assert {
    condition     = one(aws_dynamodb_table.main.ttl).enabled && one(aws_dynamodb_table.main.ttl).attribute_name == "expiresAt"
    error_message = "TTL must be enabled on expiresAt."
  }

  assert {
    condition     = one(aws_dynamodb_table.main.server_side_encryption).enabled
    error_message = "Server side encryption with a KMS key must be enabled."
  }
}

run "auth_is_locked_down" {
  command = apply

  assert {
    condition     = aws_cognito_user_pool.main.user_pool_tier == "LITE" && toset(aws_cognito_user_pool.main.username_attributes) == toset(["email"]) && toset(aws_cognito_user_pool.main.auto_verified_attributes) == toset(["email"])
    error_message = "The user pool must be Lite tier with verified email as the username."
  }

  assert {
    condition = alltrue([
      one(aws_cognito_user_pool.main.password_policy).minimum_length >= 12,
      one(aws_cognito_user_pool.main.password_policy).require_lowercase,
      one(aws_cognito_user_pool.main.password_policy).require_uppercase,
      one(aws_cognito_user_pool.main.password_policy).require_numbers,
      one(aws_cognito_user_pool.main.password_policy).require_symbols,
    ])
    error_message = "The password policy must be strong."
  }

  assert {
    condition     = length(aws_cognito_user_pool.main.sms_configuration) == 0 && aws_cognito_user_pool.main.mfa_configuration == "OFF"
    error_message = "SMS must not be configured."
  }

  assert {
    condition     = !aws_cognito_user_pool_client.web.generate_secret && toset(aws_cognito_user_pool_client.web.explicit_auth_flows) == toset(["ALLOW_USER_SRP_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"])
    error_message = "The SPA client must be public and use SRP only."
  }

  assert {
    condition     = aws_cognito_user_pool_client.web.enable_token_revocation && aws_cognito_user_pool_client.web.prevent_user_existence_errors == "ENABLED"
    error_message = "Token revocation and user existence error prevention must be on."
  }

  assert {
    condition     = aws_cognito_user_pool_client.web.access_token_validity <= 60 && aws_cognito_user_pool_client.web.id_token_validity <= 60 && one(aws_cognito_user_pool_client.web.token_validity_units).access_token == "minutes" && one(aws_cognito_user_pool_client.web.token_validity_units).id_token == "minutes"
    error_message = "Access and ID tokens must be short lived."
  }
}

run "guardrail_blocks_prompt_attacks_but_not_training_content" {
  command = apply

  assert {
    condition = anytrue([
      for f in one(aws_bedrock_guardrail.main.content_policy_config).filters_config :
      f.type == "PROMPT_ATTACK" && f.input_strength == "HIGH"
    ])
    error_message = "Prompt attacks must be filtered on input."
  }

  assert {
    condition     = length(aws_bedrock_guardrail.main.topic_policy_config) == 0
    error_message = "No denied topics: the product writes fictional phishing examples by design."
  }

  assert {
    condition     = aws_bedrock_guardrail_version.main.guardrail_arn == aws_bedrock_guardrail.main.guardrail_arn
    error_message = "A published guardrail version must exist."
  }
}

run "alerts_reach_the_owner" {
  command = apply

  assert {
    condition = toset([
      for n in aws_budgets_budget.monthly.notification : "${n.notification_type}:${n.threshold}"
    ]) == toset(["ACTUAL:50", "ACTUAL:80", "ACTUAL:100", "FORECASTED:100"])
    error_message = "Budget must notify at 50, 80 and 100 percent actual and 100 percent forecast."
  }

  assert {
    condition     = aws_budgets_budget.monthly.limit_amount == "10" && aws_budgets_budget.monthly.time_unit == "MONTHLY"
    error_message = "Budget must be a monthly 10 USD cost budget by default."
  }

  assert {
    condition     = length(aws_cloudwatch_metric_alarm.lambda_errors.alarm_actions) == 1 && length(aws_cloudwatch_metric_alarm.lambda_throttles.alarm_actions) == 1 && length(aws_cloudwatch_metric_alarm.api_5xx.alarm_actions) == 1
    error_message = "Every alarm must notify the alerts topic."
  }
}

run "rejects_wildcard_cors_origin" {
  command = plan

  variables {
    site_origins = ["*"]
  }

  expect_failures = [var.site_origins]
}

run "rejects_non_global_model_id" {
  command = plan

  variables {
    model_id = "anthropic.claude-haiku-5-5"
  }

  expect_failures = [var.model_id]
}

run "rejects_unbounded_concurrency" {
  command = plan

  variables {
    lambda_reserved_concurrency = -1
  }

  expect_failures = [var.lambda_reserved_concurrency]
}

run "rejects_missing_lambda_package" {
  command = plan

  variables {
    lambda_zip_path = "tests/fixtures/does-not-exist.zip"
  }

  expect_failures = [var.lambda_zip_path]
}

run "rejects_global_quota_below_user_quota" {
  command = plan

  variables {
    user_daily_quota   = 30
    global_daily_quota = 10
  }

  expect_failures = [var.global_daily_quota]
}

run "rejects_invalid_alert_email" {
  command = plan

  variables {
    alert_email = "not-an-email"
  }

  expect_failures = [var.alert_email]
}

run "refuses_a_contract_that_makes_a_non_demo_route_public" {
  command = plan

  variables {
    openapi_spec_path = "tests/fixtures/openapi-public-non-demo.yaml"
  }

  expect_failures = [aws_apigatewayv2_route.operation]
}
