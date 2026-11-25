# Security-critical properties of the stack in the prod environment, asserted
# against a mocked AWS provider. No AWS credentials are needed and nothing is
# created. The dev environment, and what keeps the two apart, is in
# environments.tftest.hcl.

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
  site_basic_auth_enabled = false
  alert_email             = "alerts@example.com"
  lambda_zip_path         = "tests/fixtures/fake-lambda-package"
  amplify_app_id          = "d0example0app"
  # A mocked provider cannot import, and an import whose configuration
  # depends on values only known after apply (the Cognito ids on the branch)
  # cannot be planned against it, so these runs create the app and branch
  # instead of adopting them. Their arguments are identical on both paths.
  import_existing_hosting = false
  release_commit          = "0123456789abcdef0123456789abcdef01234567"
  signup_mode             = "open"
}

run "every_non_demo_route_requires_the_jwt_authorizer" {
  command = apply

  assert {
    condition = toset(keys(aws_apigatewayv2_route.operation)) == toset([
      "GET /v1/demo/scenarios",
      "POST /v1/demo/scenarios/{scenarioId}/attempts",
      "POST /v1/waitlist",
      "POST /v1/scenarios",
      "POST /v1/scenarios/{scenarioId}/attempts",
      "POST /v1/scenarios/{scenarioId}/audio",
      "GET /v1/me/progress",
      "POST /v1/analyses",
      "POST /v1/rounds",
      "GET /v1/rounds/current",
      "POST /v1/rounds/{roundId}/items/{itemId}/answer",
      "POST /v1/rounds/{roundId}/completion",
      "POST /v1/practice-pool/items",
      "POST /v1/practice-pool/items/{itemId}/audio",
      "GET /v1/me/progression",
      "GET /v1/me/reviews",
      "POST /v1/me/reviews/{itemId}/answer",
    ])
    error_message = "Routes must be exactly one per operation in api/openapi.yaml."
  }

  assert {
    condition = alltrue([
      for key, route in aws_apigatewayv2_route.operation :
      route.authorization_type == "JWT" && route.authorizer_id == aws_apigatewayv2_authorizer.cognito.id
      if !startswith(split(" ", key)[1], "/v1/demo/") && key != "POST /v1/waitlist"
    ])
    error_message = "Every route but the demo and the waitlist must use the Cognito JWT authorizer."
  }

  # API Gateway cannot tell an access token from an ID token, and both carry the
  # app client id. Only access tokens have a scope claim, and one from Cognito
  # API sign-in (SRP) carries exactly aws.cognito.signin.user.admin, so
  # requiring it rejects ID tokens.
  # https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-jwt-authorizer.html
  assert {
    condition = alltrue([
      for key, route in aws_apigatewayv2_route.operation :
      route.authorization_scopes == toset(["aws.cognito.signin.user.admin"])
      if !startswith(split(" ", key)[1], "/v1/demo/") && key != "POST /v1/waitlist"
    ])
    error_message = "Every route but the demo and the waitlist must require the access token scope aws.cognito.signin.user.admin, so ID tokens are rejected."
  }

  assert {
    condition = alltrue([
      for key, route in aws_apigatewayv2_route.operation :
      length(coalesce(route.authorization_scopes, toset([]))) == 0 && route.authorization_type == "NONE"
      if startswith(split(" ", key)[1], "/v1/demo/") || key == "POST /v1/waitlist"
    ])
    error_message = "The public demo routes and the waitlist take no token, so they require no scope."
  }

  assert {
    condition = toset([
      for key, route in aws_apigatewayv2_route.operation : key
      if route.authorization_type == "NONE"
    ]) == toset(["GET /v1/demo/scenarios", "POST /v1/demo/scenarios/{scenarioId}/attempts", "POST /v1/waitlist"])
    error_message = "Only the two demo routes and the waitlist may be public."
  }

  assert {
    condition     = aws_apigatewayv2_authorizer.cognito.authorizer_type == "JWT" && one(aws_apigatewayv2_authorizer.cognito.jwt_configuration).issuer == "https://cognito-idp.us-east-1.amazonaws.com/us-east-1_EXAMPLE"
    error_message = "The authorizer must validate tokens issued by this user pool."
  }

  # The SPA sends Cognito access tokens, which carry client_id and no aud.
  # HTTP API matches client_id against the audience when aud is absent.
  assert {
    condition     = one(aws_apigatewayv2_authorizer.cognito.jwt_configuration).audience == toset(["exampleclientid0123456789"])
    error_message = "The authorizer audience must be exactly the web app client id, so its access tokens (client_id claim) are accepted."
  }

  assert {
    condition     = toset(aws_apigatewayv2_authorizer.cognito.identity_sources) == toset(["$request.header.Authorization"])
    error_message = "The token must come from the Authorization header."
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
      if s.route_key != "POST /v1/waitlist"
    ])
    error_message = "Route throttling must be set from the variables."
  }

  # The waitlist is public and writes, so it has its own, lower bucket.
  assert {
    condition = alltrue([
      for s in aws_apigatewayv2_stage.default.route_settings :
      s.throttling_burst_limit == 5 && s.throttling_rate_limit == 1
      if s.route_key == "POST /v1/waitlist"
    ]) && contains([for s in aws_apigatewayv2_stage.default.route_settings : s.route_key], "POST /v1/waitlist")
    error_message = "The waitlist route must be throttled by waitlist_throttling_burst_limit and waitlist_throttling_rate_limit."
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

  # A pool item's clip is rendered once and serves every learner for as long as the item
  # exists, so no rule may expire, transition or delete it.
  assert {
    condition = alltrue([
      for rule in aws_s3_bucket_lifecycle_configuration.audio.rule :
      length(rule.expiration) == 0 || startswith(one(rule.filter).prefix, "audio/")
    ])
    error_message = "Only objects under audio/ may expire; pooled clips (pool-audio/) are kept."
  }

  # Nor may any other rule transition the clips or expire or transition noncurrent
  # versions. A rule that does any of these must be scoped under audio/, which never
  # covers pool-audio/; a rule filtered only by tag or size, or by none, covers every
  # prefix and fails (an unset prefix is not "audio/", even under the mock provider,
  # which fills it with a random string). Aborting incomplete multipart uploads is the
  # one action allowed bucket wide: it never touches a stored object, and clips are
  # written whole with PutObject.
  assert {
    condition = alltrue([
      for rule in aws_s3_bucket_lifecycle_configuration.audio.rule : (
        length(rule.expiration) + length(rule.transition) + length(rule.noncurrent_version_expiration) + length(rule.noncurrent_version_transition) == 0
        || startswith(
          length(one(rule.filter).and) > 0 ? coalesce(one(one(rule.filter).and).prefix, "-") : coalesce(one(rule.filter).prefix, "-"),
          "audio/"
        )
      )
    ])
    error_message = "Only rules scoped under audio/ may expire, transition or remove noncurrent versions; pooled clips (pool-audio/) are kept."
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
    condition = toset([
      for s in jsondecode(aws_iam_role_policy.lambda.policy).Statement : s.Resource
      if contains(flatten([s.Action]), "s3:PutObject")
      ]) == toset([
      "arn:aws:s3:::phishai-prod-audio-111122223333/audio/*",
      "arn:aws:s3:::phishai-prod-audio-111122223333/pool-audio/*",
    ])
    error_message = "S3 object access must be limited to the audio/ and pool-audio/ prefixes of this bucket."
  }

  assert {
    condition = toset(flatten([
      for s in jsondecode(aws_iam_role_policy.lambda.policy).Statement : flatten([s.Action])
      if startswith(flatten([s.Action])[0], "s3:")
    ])) == toset(["s3:GetObject", "s3:PutObject", "s3:ListBucket"])
    error_message = "Only GetObject, PutObject and ListBucket may be granted on S3."
  }

  # ListBucket makes HeadObject on a missing key a 404 instead of a 403, so
  # the backend can tell "not cached" from a real failure. S3 evaluates that
  # implicit ListBucket check with the HeadObject request's context, which
  # has no s3:prefix, so any s3:prefix condition turns the 404 back into a
  # 403. The grant is therefore unconditioned, on this one bucket only.
  assert {
    condition = one([
      for s in jsondecode(aws_iam_role_policy.lambda.policy).Statement : s
      if contains(flatten([s.Action]), "s3:ListBucket")
      ]) == {
      Sid      = "AudioCacheLookup"
      Effect   = "Allow"
      Action   = "s3:ListBucket"
      Resource = "arn:aws:s3:::phishai-prod-audio-111122223333"
    }
    error_message = "ListBucket must be granted on this bucket only and without conditions (an s3:prefix condition never matches HeadObject, so a missing clip would read as 403)."
  }

  # The Standard tier evaluates through the cross-Region guardrail profile, so
  # ApplyGuardrail also needs the profile in every destination Region.
  # https://docs.aws.amazon.com/bedrock/latest/userguide/guardrail-profiles-permissions.html
  assert {
    condition = toset(one([
      for s in jsondecode(aws_iam_role_policy.lambda.policy).Statement : s
      if contains(flatten([s.Action]), "bedrock:ApplyGuardrail")
      ]).Resource) == toset([
      "arn:aws:bedrock:us-east-1:111122223333:guardrail/gr0example",
      "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/us.guardrail.v1:0",
      "arn:aws:bedrock:us-east-2:111122223333:guardrail-profile/us.guardrail.v1:0",
      "arn:aws:bedrock:us-west-2:111122223333:guardrail-profile/us.guardrail.v1:0",
    ])
    error_message = "ApplyGuardrail must be limited to this guardrail and its guardrail profile in the profile's destination Regions."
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
      Resource  = "arn:aws:bedrock:us-east-1:111122223333:inference-profile/global.anthropic.claude-haiku-4-5-20251001-v1:0"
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
      Resource = "arn:aws:bedrock:us-east-1::foundation-model/anthropic.claude-haiku-4-5-20251001-v1:0"
      Condition = { StringEquals = {
        "aws:RequestedRegion"         = "us-east-1"
        "bedrock:InferenceProfileArn" = "arn:aws:bedrock:us-east-1:111122223333:inference-profile/global.anthropic.claude-haiku-4-5-20251001-v1:0"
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
      Resource = "arn:aws:bedrock:::foundation-model/anthropic.claude-haiku-4-5-20251001-v1:0"
      Condition = { StringEquals = {
        "aws:RequestedRegion"         = "unspecified"
        "bedrock:InferenceProfileArn" = "arn:aws:bedrock:us-east-1:111122223333:inference-profile/global.anthropic.claude-haiku-4-5-20251001-v1:0"
      } }
    }
    error_message = "The global foundation model statement does not match the documented shape."
  }
}

run "lambda_is_bounded_and_configured" {
  command = apply

  assert {
    condition     = aws_lambda_function.api.reserved_concurrent_executions == var.lambda_reserved_concurrency
    error_message = "Reserved concurrency must be set from the variable."
  }

  assert {
    condition     = aws_lambda_function.api.runtime == "python3.14" && toset(aws_lambda_function.api.architectures) == toset(["arm64"])
    error_message = "The function must run python3.14 on arm64."
  }

  assert {
    condition     = aws_lambda_function.api.handler == "phishai.handler.lambda_handler" && aws_lambda_function.api.memory_size == 512 && aws_lambda_function.api.timeout == 29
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
      TABLE_NAME                  = aws_dynamodb_table.main.name
      AUDIO_BUCKET                = aws_s3_bucket.audio.bucket
      MODEL_ID                    = "global.anthropic.claude-haiku-4-5-20251001-v1:0"
      GUARDRAIL_ID                = "gr0example"
      GUARDRAIL_VERSION           = "1"
      POLLY_VOICE_ID              = "Ruth"
      POLLY_ENGINE                = "generative"
      USER_DAILY_QUOTA            = "20"
      GLOBAL_DAILY_QUOTA          = "30"
      USER_DAILY_AUDIO_QUOTA      = "3"
      GLOBAL_DAILY_AUDIO_QUOTA    = "5"
      USER_DAILY_POOL_QUOTA       = "6"
      GLOBAL_DAILY_POOL_QUOTA     = "12"
      POOL_FILLER_DAILY_QUOTA     = "0"
      SIGNUP_MODE                 = "open"
      WAITLIST_IP_DAILY_QUOTA     = "5"
      WAITLIST_GLOBAL_DAILY_QUOTA = "500"
      WAITLIST_MAX_ENTRIES        = "10000"
      LOG_LEVEL                   = "INFO"
    })
    error_message = "Function environment variables do not match the backend contract."
  }

  assert {
    condition     = aws_lambda_permission.api_gateway.principal == "apigateway.amazonaws.com" && aws_lambda_permission.api_gateway.source_arn == "arn:aws:execute-api:us-east-1:111122223333:api0example/*/*"
    error_message = "Only this API may invoke the function."
  }
}

# infra/function-contract.json is the agreement with the backend: the backend's
# tests read the same file. These asserts keep the Terraform side honest, so a
# renamed variable, TTL attribute or IAM action fails here instead of at the
# first cold start in production.
run "function_matches_the_shared_backend_contract" {
  command = apply

  assert {
    condition     = toset(keys(one(aws_lambda_function.api.environment).variables)) == toset(jsondecode(file("function-contract.json")).environment)
    error_message = "The function's environment variable names must be exactly those in infra/function-contract.json."
  }

  assert {
    condition = alltrue([
      aws_lambda_function.api.handler == jsondecode(file("function-contract.json")).function.handler,
      aws_lambda_function.api.runtime == jsondecode(file("function-contract.json")).function.runtime,
      toset(aws_lambda_function.api.architectures) == toset([jsondecode(file("function-contract.json")).function.architecture]),
      aws_lambda_function.api.timeout == jsondecode(file("function-contract.json")).function.timeoutSeconds,
    ])
    error_message = "Handler, runtime, architecture and timeout must match infra/function-contract.json."
  }

  assert {
    condition = alltrue([
      aws_dynamodb_table.main.hash_key == jsondecode(file("function-contract.json")).table.partitionKey,
      aws_dynamodb_table.main.range_key == jsondecode(file("function-contract.json")).table.sortKey,
      one(aws_dynamodb_table.main.ttl).attribute_name == jsondecode(file("function-contract.json")).table.ttlAttribute,
      one(aws_dynamodb_table.main.ttl).enabled,
    ])
    error_message = "Table keys and the TTL attribute must match infra/function-contract.json."
  }

  assert {
    condition = toset(flatten([
      for s in jsondecode(aws_iam_role_policy.lambda.policy).Statement : flatten([s.Action])
      if s.Resource == aws_dynamodb_table.main.arn
    ])) == toset(jsondecode(file("function-contract.json")).permissions.dynamodbTable)
    error_message = "The function's table actions must be exactly those in infra/function-contract.json."
  }

  assert {
    condition = toset(flatten([
      for s in jsondecode(aws_iam_role_policy.lambda.policy).Statement : flatten([s.Action])
      if s.Resource == "${aws_s3_bucket.audio.arn}/${jsondecode(file("function-contract.json")).permissions.audioObjectPrefix}*"
    ])) == toset(jsondecode(file("function-contract.json")).permissions.audioObjects)
    error_message = "The function's object actions must be exactly those in infra/function-contract.json, on its audio prefix."
  }

  assert {
    condition = toset(flatten([
      for s in jsondecode(aws_iam_role_policy.lambda.policy).Statement : flatten([s.Action])
      if s.Resource == "${aws_s3_bucket.audio.arn}/${jsondecode(file("function-contract.json")).permissions.poolAudioObjectPrefix}*"
    ])) == toset(jsondecode(file("function-contract.json")).permissions.audioObjects)
    error_message = "The function's object actions must be exactly those in infra/function-contract.json, on the pooled clips' prefix."
  }

  assert {
    condition = toset(flatten([
      for s in jsondecode(aws_iam_role_policy.lambda.policy).Statement : flatten([s.Action])
      if s.Resource == aws_s3_bucket.audio.arn
    ])) == toset(jsondecode(file("function-contract.json")).permissions.audioBucket)
    error_message = "The function's bucket actions must be exactly those in infra/function-contract.json."
  }

  assert {
    condition = toset(flatten([
      for s in jsondecode(aws_iam_role_policy.lambda.policy).Statement : flatten([s.Action])
    ])) == toset(concat(["logs:CreateLogStream", "logs:PutLogEvents"], flatten(values({ for k, v in jsondecode(file("function-contract.json")).permissions : k => v if !endswith(k, "ObjectPrefix") }))))
    error_message = "The function may be granted only the actions in infra/function-contract.json (plus writing its own logs)."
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

  # Classic supports English, French and Spanish only; pasted phishing comes in
  # any language, and Standard detects prompt attacks more reliably.
  # https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-tiers.html
  assert {
    condition     = one(one(aws_bedrock_guardrail.main.content_policy_config).tier_config).tier_name == "STANDARD"
    error_message = "The content filters must use the Standard tier."
  }

  # The provider requires cross_region_config for STANDARD, and AWS routes
  # Standard tier evaluation through a guardrail profile.
  assert {
    condition     = one(aws_bedrock_guardrail.main.cross_region_config).guardrail_profile_identifier == "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/us.guardrail.v1:0"
    error_message = "The guardrail must use the US guardrail profile in the stack's Region."
  }
}

run "alerts_reach_the_owner" {
  command = apply

  # The account budget is in infra/bootstrap, once per account.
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
      ] : alarm.alarm_actions == toset([aws_sns_topic.alerts.arn]) && startswith(alarm.alarm_name, "phishai-prod-")
    ])
    error_message = "Every alarm must notify the alerts topic and carry the environment's name."
  }

  # The topic accepts exactly this environment's alarms, by ARN.
  assert {
    condition = toset(one(jsondecode(aws_sns_topic_policy.alerts.policy).Statement).Condition.ArnEquals["aws:SourceArn"]) == toset([
      for alarm in [
        aws_cloudwatch_metric_alarm.lambda_errors,
        aws_cloudwatch_metric_alarm.lambda_throttles,
        aws_cloudwatch_metric_alarm.api_5xx,
        aws_cloudwatch_metric_alarm.upstream_model_failures,
        aws_cloudwatch_metric_alarm.pool_filler_failures,
        aws_cloudwatch_metric_alarm.pool_items_unverified,
        aws_cloudwatch_metric_alarm.waitlist_near_capacity,
      ] : "arn:aws:cloudwatch:us-east-1:111122223333:alarm:${alarm.alarm_name}"
    ])
    error_message = "The alerts topic must admit exactly this environment's alarms."
  }
}

# A retired, renamed or inaccessible model fails every model call. The backend
# writes one "upstream model failure" record per failed Converse call
# (infra/function-contract.json, logMetrics); this filter counts them and the
# alarm notifies on the first one.
run "failed_model_calls_raise_an_alarm" {
  command = apply

  assert {
    condition     = aws_cloudwatch_log_metric_filter.upstream_model_failures.log_group_name == aws_cloudwatch_log_group.lambda.name
    error_message = "The filter must read the function's log group."
  }

  assert {
    condition     = aws_cloudwatch_log_metric_filter.upstream_model_failures.pattern == "{ $.message = \"${jsondecode(file("function-contract.json")).logMetrics.upstreamModelFailure.message}\" }"
    error_message = "The filter must match the backend's upstream model failure record exactly (infra/function-contract.json)."
  }

  assert {
    condition = alltrue([
      one(aws_cloudwatch_log_metric_filter.upstream_model_failures.metric_transformation).name == jsondecode(file("function-contract.json")).logMetrics.upstreamModelFailure.metricName,
      one(aws_cloudwatch_log_metric_filter.upstream_model_failures.metric_transformation).namespace == "phishai/prod",
      one(aws_cloudwatch_log_metric_filter.upstream_model_failures.metric_transformation).value == "1",
      one(aws_cloudwatch_log_metric_filter.upstream_model_failures.metric_transformation).unit == "Count",
    ])
    error_message = "Each failure record must count 1 in the stack's metric namespace."
  }

  assert {
    condition = alltrue([
      aws_cloudwatch_metric_alarm.upstream_model_failures.namespace == one(aws_cloudwatch_log_metric_filter.upstream_model_failures.metric_transformation).namespace,
      aws_cloudwatch_metric_alarm.upstream_model_failures.metric_name == one(aws_cloudwatch_log_metric_filter.upstream_model_failures.metric_transformation).name,
      aws_cloudwatch_metric_alarm.upstream_model_failures.statistic == "Sum",
      aws_cloudwatch_metric_alarm.upstream_model_failures.threshold == 1,
      aws_cloudwatch_metric_alarm.upstream_model_failures.comparison_operator == "GreaterThanOrEqualToThreshold",
      aws_cloudwatch_metric_alarm.upstream_model_failures.treat_missing_data == "notBreaching",
    ])
    error_message = "The alarm must fire on the first failed model call in a period."
  }
}

# Pool items not judged under the content rules in force are never served until the
# owner's revalidation (--backfill); the backend writes one "pool items unverified"
# record per pool read that finds any (function-contract.json, logMetrics), and the
# alarm says the revalidation is due.
run "unverified_pool_items_raise_an_alarm" {
  command = apply

  assert {
    condition = alltrue([
      aws_cloudwatch_log_metric_filter.pool_items_unverified.log_group_name == aws_cloudwatch_log_group.lambda.name,
      aws_cloudwatch_log_metric_filter.pool_items_unverified.pattern == "{ $.message = \"${jsondecode(file("function-contract.json")).logMetrics.poolItemsUnverified.message}\" }",
      one(aws_cloudwatch_log_metric_filter.pool_items_unverified.metric_transformation).name == jsondecode(file("function-contract.json")).logMetrics.poolItemsUnverified.metricName,
      one(aws_cloudwatch_log_metric_filter.pool_items_unverified.metric_transformation).namespace == "phishai/prod",
      one(aws_cloudwatch_log_metric_filter.pool_items_unverified.metric_transformation).value == "1",
    ])
    error_message = "The filter must count the backend's pool items unverified record exactly (infra/function-contract.json)."
  }

  assert {
    condition = alltrue([
      aws_cloudwatch_metric_alarm.pool_items_unverified.alarm_name == "phishai-prod-pool-items-unverified",
      aws_cloudwatch_metric_alarm.pool_items_unverified.namespace == one(aws_cloudwatch_log_metric_filter.pool_items_unverified.metric_transformation).namespace,
      aws_cloudwatch_metric_alarm.pool_items_unverified.metric_name == one(aws_cloudwatch_log_metric_filter.pool_items_unverified.metric_transformation).name,
      aws_cloudwatch_metric_alarm.pool_items_unverified.statistic == "Sum",
      aws_cloudwatch_metric_alarm.pool_items_unverified.threshold == 1,
      aws_cloudwatch_metric_alarm.pool_items_unverified.comparison_operator == "GreaterThanOrEqualToThreshold",
      aws_cloudwatch_metric_alarm.pool_items_unverified.treat_missing_data == "notBreaching",
    ])
    error_message = "The alarm must fire on the first pool read that finds unverified pool items."
  }
}

# The waitlist has a fixed maximum size; from 90 percent of it every join
# writes one "waitlist near capacity" record (function-contract.json,
# logMetrics), and the alarm tells the owner before the list is full.
run "a_nearly_full_waitlist_raises_an_alarm" {
  command = apply

  assert {
    condition = alltrue([
      aws_cloudwatch_log_metric_filter.waitlist_near_capacity.log_group_name == aws_cloudwatch_log_group.lambda.name,
      aws_cloudwatch_log_metric_filter.waitlist_near_capacity.pattern == "{ $.message = \"${jsondecode(file("function-contract.json")).logMetrics.waitlistNearCapacity.message}\" }",
      one(aws_cloudwatch_log_metric_filter.waitlist_near_capacity.metric_transformation).name == jsondecode(file("function-contract.json")).logMetrics.waitlistNearCapacity.metricName,
      one(aws_cloudwatch_log_metric_filter.waitlist_near_capacity.metric_transformation).namespace == "phishai/prod",
      one(aws_cloudwatch_log_metric_filter.waitlist_near_capacity.metric_transformation).value == "1",
    ])
    error_message = "The filter must count the backend's waitlist near capacity record exactly (infra/function-contract.json)."
  }

  assert {
    condition = alltrue([
      aws_cloudwatch_metric_alarm.waitlist_near_capacity.alarm_name == "phishai-prod-waitlist-near-capacity",
      aws_cloudwatch_metric_alarm.waitlist_near_capacity.namespace == one(aws_cloudwatch_log_metric_filter.waitlist_near_capacity.metric_transformation).namespace,
      aws_cloudwatch_metric_alarm.waitlist_near_capacity.metric_name == one(aws_cloudwatch_log_metric_filter.waitlist_near_capacity.metric_transformation).name,
      aws_cloudwatch_metric_alarm.waitlist_near_capacity.statistic == "Sum",
      aws_cloudwatch_metric_alarm.waitlist_near_capacity.threshold == 1,
      aws_cloudwatch_metric_alarm.waitlist_near_capacity.comparison_operator == "GreaterThanOrEqualToThreshold",
      aws_cloudwatch_metric_alarm.waitlist_near_capacity.treat_missing_data == "notBreaching",
    ])
    error_message = "The alarm must fire on the first near capacity record in a period."
  }
}

# Sign up mode: open keeps Cognito self sign up as it was; waitlist closes it
# at the user pool, so the SignUp API refuses whatever the site does, and the
# function and the site build get the same mode.
run "open_sign_up_keeps_self_sign_up" {
  command = apply

  assert {
    condition     = !one(aws_cognito_user_pool.main.admin_create_user_config).allow_admin_create_user_only
    error_message = "In open mode the user pool must allow self sign up, as before the waitlist."
  }
}

run "waitlist_mode_closes_self_sign_up_at_the_user_pool" {
  command = apply

  variables {
    signup_mode = "waitlist"
  }

  assert {
    condition     = one(aws_cognito_user_pool.main.admin_create_user_config).allow_admin_create_user_only
    error_message = "In waitlist mode only administrators may create users, so Cognito refuses SignUp."
  }

  # Sign in is unchanged: the same client, flows and recovery.
  assert {
    condition = alltrue([
      toset(aws_cognito_user_pool_client.web.explicit_auth_flows) == toset(["ALLOW_USER_SRP_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"]),
      one(one(aws_cognito_user_pool.main.account_recovery_setting).recovery_mechanism).name == "verified_email",
    ])
    error_message = "Existing accounts must still sign in and recover their password in waitlist mode."
  }

  assert {
    condition = alltrue([
      one(aws_lambda_function.api.environment).variables["SIGNUP_MODE"] == "waitlist",
      output.site_build_environment["VITE_SIGNUP_MODE"] == "waitlist",
      aws_amplify_branch.site.environment_variables["VITE_SIGNUP_MODE"] == "waitlist",
    ])
    error_message = "The function and the site build must get the same sign up mode as the user pool."
  }

  # The routes and who may call them do not change with the mode.
  assert {
    condition     = aws_apigatewayv2_route.operation["POST /v1/waitlist"].authorization_type == "NONE" && aws_apigatewayv2_route.operation["POST /v1/scenarios"].authorization_type == "JWT"
    error_message = "The waitlist stays the one public route besides the demo in either mode."
  }
}

run "rejects_an_unknown_signup_mode" {
  command = plan

  variables {
    signup_mode = "closed"
  }

  expect_failures = [var.signup_mode]
}

run "every_environment_states_its_signup_mode" {
  command = plan

  assert {
    # These runs mirror prod.tfvars, so its mode is the one they plan with.
    condition = one(regex("(?m)^signup_mode\\s*=\\s*\"([a-z]+)\"\\s*$", file("environments/prod.tfvars"))) == var.signup_mode && alltrue([
      for env in ["dev", "prod"] :
      contains(["open", "waitlist"], one(regex("(?m)^signup_mode\\s*=\\s*\"([a-z]+)\"\\s*$", file("environments/${env}.tfvars"))))
    ])
    error_message = "environments/dev.tfvars and environments/prod.tfvars must each state signup_mode, so switching it is a reviewed change to that environment's file; the variable has no default."
  }
}

run "hosting_app_is_wired_to_the_stack" {
  command = apply

  # prod owns the app level settings (infra/environments.json,
  # manageHostingApp): exactly one app, adopted, never replaced.
  assert {
    condition     = length(aws_amplify_app.site) == 1 && output.manages_hosting_app
    error_message = "prod must own the hosting app's app level settings."
  }

  # The existing app is adopted, never replaced: same id, name and repository.
  assert {
    condition     = aws_amplify_app.site[0].name == "PhishAI" && aws_amplify_app.site[0].repository == "https://github.com/AmiyaI/PhishAI" && aws_amplify_app.site[0].platform == "WEB"
    error_message = "The hosting app must keep the existing app's name, repository and platform so the import is an in place update."
  }

  assert {
    condition     = aws_amplify_app.site[0].description == null && aws_amplify_app.site[0].iam_service_role_arn == null
    error_message = "description and iam_service_role_arn must stay unset: clearing either on the existing app forces a replacement."
  }

  # An app level variable applies to every branch, so the build environment
  # is on the branch only. The live app has none, so adopting removes nothing.
  assert {
    condition     = length(aws_amplify_app.site[0].environment_variables) == 0
    error_message = "The hosting app must have no app level environment variables; each environment sets its own on its branch."
  }

  assert {
    condition = output.site_build_environment == tomap({
      AMPLIFY_MONOREPO_APP_ROOT = "frontend"
      VITE_API_URL              = "https://api.phishai.co"
      VITE_SITE_URL             = "https://phishai.co"
      VITE_COGNITO_USER_POOL_ID = "us-east-1_EXAMPLE"
      VITE_COGNITO_CLIENT_ID    = "exampleclientid0123456789"
      VITE_AWS_REGION           = "us-east-1"
      VITE_AUDIO_MEDIA_ORIGINS  = "https://phishai-prod-audio-111122223333.s3.us-east-1.amazonaws.com"
      VITE_ENVIRONMENT          = "prod"
      VITE_SIGNUP_MODE          = "open"
      PHISHAI_ROBOTS_TAG        = "all"
    })
    error_message = "Build environment variables must be the monorepo app root, the site origin, the audio media origins, the API and Cognito settings from this stack, the environment, the sign up mode and the robots tag; the web build (amplify.yml) fails if any is missing."
  }

  # Amplify's documented single page app rule (Redirects for single page web
  # apps), extended with avif and mp3.
  assert {
    condition = [for r in aws_amplify_app.site[0].custom_rule : { source = r.source, target = r.target, status = r.status }] == [
      {
        source = "</^[^.]+$|\\.(?!(css|gif|ico|jpg|js|png|txt|svg|woff|woff2|ttf|map|json|webp|avif|mp3)$)([^.]+$)/>"
        target = "/index.html"
        status = "200"
      },
    ]
    error_message = "The only rewrite must be the documented single page app rule: a 200 rewrite to index.html for paths without a static file extension."
  }

  # A 200 rewrite applies even where a file exists, so every static file type
  # the site ships must be excluded from it, or that file is answered with
  # index.html (frontend/scripts/spa-rewrite.test.ts checks the shipped files).
  assert {
    condition = length(setsubtract(
      ["css", "js", "json", "map", "txt", "png", "jpg", "gif", "svg", "ico", "webp", "avif", "woff", "woff2", "ttf", "mp3"],
      split("|", one(regex("\\(\\?!\\(([a-z0-9|]+)\\)\\$\\)", one(aws_amplify_app.site[0].custom_rule).source))),
    )) == 0
    error_message = "The single page app rewrite must exclude every static extension the site ships (css, js, json, map, txt, png, jpg, gif, svg, ico, webp, avif, woff, woff2, ttf, mp3), so those files are served as files and not as index.html."
  }

  assert {
    condition     = !aws_amplify_app.site[0].enable_basic_auth && !aws_amplify_app.site[0].enable_auto_branch_creation
    error_message = "App wide basic auth and automatic branch creation must stay off."
  }

  # The backend presigns on the bucket's regional virtual hosted origin
  # (infra/function-contract.json, audioUrlOrigin); the site's media-src allows
  # exactly that origin.
  assert {
    condition = output.audio_media_origins == [
      replace(replace(jsondecode(file("function-contract.json")).audioUrlOrigin, "<AUDIO_BUCKET>", "phishai-prod-audio-111122223333"), "<AWS_REGION>", "us-east-1"),
    ]
    error_message = "The audio media origins must be exactly the origin the backend presigns on (infra/function-contract.json)."
  }

  assert {
    condition     = output.audio_media_origins == ["https://phishai-prod-audio-111122223333.s3.us-east-1.amazonaws.com"]
    error_message = "The audio media origin must be the bucket's regional virtual hosted origin."
  }

  assert {
    condition     = aws_amplify_branch.site.environment_variables["VITE_AUDIO_MEDIA_ORIGINS"] == join(" ", output.audio_media_origins)
    error_message = "The site must build with the audio media origins the stack outputs, space separated."
  }
}

# Amplify must not build the site on push: the push to main would put the new
# site live before the production approval applies the API, the function and
# the build settings (VITE_*) it depends on. The deploy workflow builds the
# applied commit after the apply instead.
run "site_is_built_only_after_the_apply" {
  command = apply

  assert {
    condition     = aws_amplify_branch.site.app_id == "d0example0app" && aws_amplify_branch.site.branch_name == "main" && output.site_branch_name == "main"
    error_message = "The site branch (main) of the hosting app must be managed by the stack and output for the deploy workflow."
  }

  assert {
    condition     = aws_amplify_branch.site.enable_auto_build == false
    error_message = "Amplify must not build the site branch on push; the deploy builds it once the apply has succeeded."
  }

  # As the live branch has them (read on 2026-11-23), so adopting it changes
  # only the automatic build and the branch's build environment.
  assert {
    condition = (
      aws_amplify_branch.site.stage == "PRODUCTION" &&
      aws_amplify_branch.site.framework == "Web" &&
      aws_amplify_branch.site.ttl == "5" &&
      aws_amplify_branch.site.enable_basic_auth == false &&
      aws_amplify_branch.site.basic_auth_credentials == null &&
      aws_amplify_branch.site.enable_notification == false &&
      aws_amplify_branch.site.enable_performance_mode == false &&
      aws_amplify_branch.site.enable_pull_request_preview == false &&
      aws_amplify_branch.site.description == null
    )
    error_message = "The adopted branch must keep the live branch's settings: public (no basic auth), production stage, no notifications, performance mode or previews."
  }

  # A RELEASE job builds whatever the branch points to when it starts, so the
  # branch names the one commit the deploy applied, and amplify.yml refuses
  # to build any other (.github/scripts/test_release_guard.py). Besides it the
  # branch carries exactly the site build environment.
  assert {
    condition     = aws_amplify_branch.site.environment_variables == tomap(merge(output.site_build_environment, { PHISHAI_RELEASE_COMMIT = "0123456789abcdef0123456789abcdef01234567" }))
    error_message = "The site branch must carry exactly the site build environment and the released commit (PHISHAI_RELEASE_COMMIT), which the build checks."
  }

  # The public site is indexable; only previews say noindex.
  assert {
    condition     = aws_amplify_branch.site.environment_variables["PHISHAI_ROBOTS_TAG"] == "all"
    error_message = "The production site must not be marked noindex."
  }
}

run "rejects_a_release_that_is_not_a_full_commit_id" {
  command = plan

  variables {
    release_commit = "main"
  }

  expect_failures = [var.release_commit]
}

run "rejects_an_environment_that_is_not_defined" {
  command = plan

  variables {
    environment = "staging"
  }

  expect_failures = [var.environment]
}

# Basic auth defaults to on, so an environment is public only when its
# tfvars says so; without a password the plan fails rather than publishing
# an open preview.
run "basic_auth_defaults_to_on_and_needs_a_password" {
  command = plan

  variables {
    environment             = "prod"
    site_basic_auth_enabled = null
  }

  expect_failures = [var.site_basic_auth_password]
}

run "outputs_name_every_resource_the_apply_role_is_pinned_to" {
  command = apply

  assert {
    condition = output.apply_role_scope == {
      user_pool_id          = "us-east-1_EXAMPLE"
      guardrail_id          = "gr0example"
      http_api_id           = "api0example"
      api_certificate_arn   = "arn:aws:acm:us-east-1:111122223333:certificate/00000000-0000-0000-0000-000000000000"
      guardrail_profile_arn = "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/us.guardrail.v1:0"
    }
    error_message = "apply_role_scope must hold the ids infra/bootstrap pins the apply role to (variable stack_resources)."
  }
}

run "quotas_default_to_the_agreed_limits" {
  command = plan

  assert {
    condition     = var.user_daily_quota == 20 && var.global_daily_quota == 30 && var.user_daily_audio_quota == 3 && var.global_daily_audio_quota == 5
    error_message = "Quota defaults must be 20 and 30 model calls, 3 and 5 speech syntheses."
  }

  assert {
    condition     = var.user_daily_pool_quota == 6 && var.global_daily_pool_quota == 12 && var.pool_filler_daily_quota == 6
    error_message = "Pool defaults must be 6 per learner, 12 in all and 6 for the filler per day."
  }

  assert {
    condition     = var.waitlist_ip_daily_quota == 5 && var.waitlist_global_daily_quota == 500 && var.waitlist_max_entries == 10000
    error_message = "Waitlist defaults must be 5 requests per network and 500 in all per day, and at most 10,000 entries."
  }

  assert {
    condition     = var.model_id == "global.anthropic.claude-haiku-4-5-20251001-v1:0"
    error_message = "The default model must be the Claude Haiku 4.5 global inference profile."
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
    model_id = "anthropic.claude-haiku-4-5-20251001-v1:0"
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

# Every route shares the function's reserved concurrency, and the paid calls
# are the slow ones (up to the 29 second timeout). The global quotas cap how
# many paid calls can start in a UTC day, and calls started just before
# midnight still run when the next day's quota starts, so up to twice the
# global quotas can be in flight at once. More slots than that means paid
# calls, from any number of accounts, can never hold every slot and throttle
# the public demo and the other signed-in routes.
run "paid_calls_can_never_hold_every_function_slot" {
  command = plan

  assert {
    condition     = var.lambda_reserved_concurrency > 2 * (var.global_daily_quota + var.global_daily_audio_quota + var.global_daily_pool_quota)
    error_message = "The default reserved concurrency must exceed twice the global paid call quotas (model, audio and pool) (two UTC days overlap at midnight)."
  }

  assert {
    condition     = var.lambda_reserved_concurrency == 100
    error_message = "The default reserved concurrency must be 100 (docs/architecture.md, infra/README.md)."
  }
}

run "rejects_concurrency_that_paid_calls_could_fill" {
  command = plan

  variables {
    global_daily_quota          = 50
    global_daily_audio_quota    = 10
    lambda_reserved_concurrency = 60
  }

  expect_failures = [var.lambda_reserved_concurrency]
}

# One day's quota fits (70 > 35), but the calls of two days around midnight
# could fill all 70 slots.
run "rejects_concurrency_that_two_days_of_paid_calls_could_fill" {
  command = plan

  variables {
    global_daily_quota          = 30
    global_daily_audio_quota    = 5
    global_daily_pool_quota     = 12
    lambda_reserved_concurrency = 94
  }

  expect_failures = [var.lambda_reserved_concurrency]
}

# The pool quota counts: 2 * (30 + 5 + 12) = 94 is rejected, 95 is accepted.
run "pool_quota_counts_toward_the_concurrency_bound" {
  command = plan

  variables {
    lambda_reserved_concurrency = 94
  }

  expect_failures = [var.lambda_reserved_concurrency]
}

run "concurrency_just_above_twice_all_global_quotas_is_accepted" {
  command = plan

  variables {
    lambda_reserved_concurrency = 95
  }

  assert {
    condition     = var.lambda_reserved_concurrency == 95
    error_message = "95 exceeds 2 * (30 + 5 + 12) and must be accepted."
  }
}

run "rejects_global_pool_quota_below_user_pool_quota" {
  command = plan

  variables {
    user_daily_pool_quota   = 8
    global_daily_pool_quota = 7
  }

  expect_failures = [var.global_daily_pool_quota]
}

run "rejects_fractional_or_zero_pool_quota" {
  command = plan

  variables {
    user_daily_pool_quota = 0
  }

  expect_failures = [var.user_daily_pool_quota]
}

run "rejects_fractional_global_pool_quota" {
  command = plan

  variables {
    global_daily_pool_quota = 12.5
  }

  expect_failures = [var.global_daily_pool_quota]
}

run "rejects_a_learner_pool_quota_below_a_first_round" {
  command = plan

  variables {
    user_daily_pool_quota = 5
  }

  expect_failures = [var.user_daily_pool_quota]
}

# The filler's cap plus one learner's must fit the global pool quota, so the
# filler can never starve a learner's on-demand fill (prod: 6 + 6 <= 12).
run "rejects_a_filler_cap_that_could_starve_a_learner" {
  command = plan

  variables {
    pool_filler_daily_quota = 7
  }

  expect_failures = [var.pool_filler_daily_quota]
}

run "rejects_a_fractional_filler_cap" {
  command = plan

  variables {
    pool_filler_daily_quota = 2.5
  }

  expect_failures = [var.pool_filler_daily_quota]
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

run "rejects_global_audio_quota_below_user_audio_quota" {
  command = plan

  variables {
    user_daily_audio_quota   = 6
    global_daily_audio_quota = 5
  }

  expect_failures = [var.global_daily_audio_quota]
}

run "rejects_fractional_audio_quota" {
  command = plan

  variables {
    user_daily_audio_quota = 1.5
  }

  expect_failures = [var.user_daily_audio_quota]
}

run "rejects_malformed_amplify_app_id" {
  command = plan

  variables {
    amplify_app_id = "not an app id"
  }

  expect_failures = [var.amplify_app_id]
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

# The other direction: a contract that puts the waitlist behind the token is
# refused too, so the site's public form would never meet an authorizer.
run "rejects_a_contract_whose_waitlist_is_not_public" {
  command = plan

  variables {
    openapi_spec_path = "tests/fixtures/openapi-waitlist-not-public.yaml"
  }

  expect_failures = [aws_apigatewayv2_route.operation]
}

run "rejects_a_guardrail_profile_that_does_not_serve_the_region" {
  command = plan

  variables {
    guardrail_profile_destination_regions = ["us-east-2", "us-west-2"]
  }

  expect_failures = [var.guardrail_profile_destination_regions]
}

run "rejects_a_malformed_guardrail_profile_id" {
  command = plan

  variables {
    guardrail_profile_id = "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/*"
  }

  expect_failures = [var.guardrail_profile_id]
}
