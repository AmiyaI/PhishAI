resource "aws_cloudwatch_log_group" "lambda" {
  #checkov:skip=CKV_AWS_158:Encrypted at rest with the CloudWatch Logs service key. The function never logs submitted content or secrets, so a customer managed key adds cost without changing exposure.
  #checkov:skip=CKV_AWS_338:Retention is deliberately short (variable log_retention_days: 30 days in prod, 14 in dev) to keep logs cheap and short lived; one year is not required for this app.
  name              = local.names.lambda_log_group
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "api" {
  #checkov:skip=CKV_AWS_50:X-Ray tracing is not used; structured JSON logs with request ids are the chosen observability for one function.
  #checkov:skip=CKV_AWS_116:Invoked synchronously by API Gateway, and asynchronously only by the two scheduled rules (pool filler and health canary) with no retries (a paid call is never retried, and the next run retries); a dead letter queue would never receive synchronous events, and failures are alarmed instead.
  #checkov:skip=CKV_AWS_117:The function reaches only AWS public endpoints over TLS with IAM auth and has no private resources to reach; a VPC would add NAT cost.
  #checkov:skip=CKV_AWS_173:Environment variables hold resource names and settings, and one secret, the waitlist network hashing key (random_bytes below). Lambda encrypts them at rest with its service key; a customer managed key adds a fixed monthly fee and changes nothing for the principals that can already read the function configuration (the owner and the environment deploy roles, who also read the key from state).
  #checkov:skip=CKV_AWS_272:Code signing needs a signing profile and a separate build trust chain; the package is built and deployed only by the OIDC-restricted deploy workflow.
  function_name = local.names.function
  description   = "PhishAI HTTP API."
  role          = aws_iam_role.lambda.arn

  runtime       = "python3.14"
  architectures = ["arm64"]
  handler       = "phishai.handler.lambda_handler"
  memory_size   = 512
  # One second under the HTTP API's 30 second integration limit, so the
  # function, not the gateway, reports a timeout. The backend makes each
  # Bedrock or Polly call once, never retried (a timed out call may still be
  # billed), within 25 seconds.
  timeout = 29

  filename         = var.lambda_zip_path
  source_code_hash = filebase64sha256(var.lambda_zip_path)

  reserved_concurrent_executions = var.lambda_reserved_concurrency

  logging_config {
    log_format = "JSON"
    log_group  = aws_cloudwatch_log_group.lambda.name
  }

  environment {
    variables = merge(local.function_settings, local.team_mode_environment, {
      TABLE_NAME        = aws_dynamodb_table.main.name
      AUDIO_BUCKET      = aws_s3_bucket.audio.bucket
      GUARDRAIL_ID      = aws_bedrock_guardrail.main.guardrail_id
      GUARDRAIL_VERSION = aws_bedrock_guardrail_version.main.version
      # The waitlist's network hashing key (below). Sensitive: the plan shows it as
      # (sensitive value), and nothing outputs or logs it.
      WAITLIST_NETWORK_KEY = random_bytes.waitlist_network_key.base64
    })
  }

  lifecycle {
    # The values the function accepts are stated once, in function-contract.json
    # (settings): a value outside them would stop the function at cold start and
    # take down every route, so the plan refuses it here instead.
    precondition {
      condition     = length(local.function_settings_violations) == 0
      error_message = "These function settings are outside what the function accepts (infra/function-contract.json, settings): ${join("; ", local.function_settings_violations)}."
    }
  }

  # The role's inline policy must exist before the first invocation.
  depends_on = [aws_iam_role_policy.lambda]
}

resource "aws_lambda_permission" "api_gateway" {
  statement_id  = "AllowInvokeFromHttpApi"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.api.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.main.execution_arn}/*/*"
}

# The function's asynchronous invokers are the two scheduled rules
# (scheduler.tf): the pool filler and the health canary. API Gateway invokes
# it synchronously. Lambda would retry a failed asynchronous invocation twice
# by default, which would repeat the filler's paid model call, so there are
# no retries for either rule: the next scheduled run retries (the canary's a
# minute later).
resource "aws_lambda_function_event_invoke_config" "api" {
  function_name                = aws_lambda_function.api.function_name
  maximum_retry_attempts       = 0
  maximum_event_age_in_seconds = 60
}

# The key the waitlist hashes each caller's network with (HMAC-SHA256,
# backend/src/phishai/domain/waitlist.py), so a counter in the table says
# nothing about an address to someone who reads the table without it. 32
# random bytes generated here, kept in the environment's state like the other
# secrets (only the owner and that environment's deploy roles read it), passed
# to the function only, never in code, an output or a log. Rotate by raising
# waitlist_network_key_generation: today's per network counts restart, the
# global count is unaffected, and every counter is per UTC day anyway.
resource "random_bytes" "waitlist_network_key" {
  length = 32

  keepers = {
    generation = var.waitlist_network_key_generation
  }
}

locals {
  # Every setting function-contract.json bounds, as the function receives it.
  function_settings = {
    MODEL_ID                 = var.model_id
    POLLY_VOICE_ID           = var.polly_voice_id
    POLLY_ENGINE             = var.polly_engine
    USER_DAILY_QUOTA         = tostring(var.user_daily_quota)
    GLOBAL_DAILY_QUOTA       = tostring(var.global_daily_quota)
    USER_DAILY_AUDIO_QUOTA   = tostring(var.user_daily_audio_quota)
    GLOBAL_DAILY_AUDIO_QUOTA = tostring(var.global_daily_audio_quota)
    USER_DAILY_POOL_QUOTA    = tostring(var.user_daily_pool_quota)
    GLOBAL_DAILY_POOL_QUOTA  = tostring(var.global_daily_pool_quota)
    # 0 while the filler is disabled, so even a direct invocation pays nothing.
    POOL_FILLER_DAILY_QUOTA     = tostring(var.pool_filler_enabled ? var.pool_filler_daily_quota : 0)
    SIGNUP_MODE                 = var.signup_mode
    WAITLIST_IP_DAILY_QUOTA     = tostring(var.waitlist_ip_daily_quota)
    WAITLIST_GLOBAL_DAILY_QUOTA = tostring(var.waitlist_global_daily_quota)
    WAITLIST_MAX_ENTRIES        = tostring(var.waitlist_max_entries)
    LOG_LEVEL                   = var.log_level
  }

  # Team mode's variables, all or none (function-contract.json, teamMode): their
  # bounds are checked by the variables themselves (variables.tf).
  team_mode_environment = var.team_mode_enabled ? {
    TEAM_MODE                = "on"
    TEAM_SEAT_LIMIT          = tostring(var.team_seat_limit)
    TEAM_DAILY_QUOTA_PERCENT = tostring(var.team_daily_quota_percent)
  } : {}

  setting_rules = local.function_contract.settings
  function_settings_violations = concat(
    [
      for name, b in local.setting_rules.bounds : "${name} must be a whole number from ${b.minimum} to ${b.maximum}"
      if !(tonumber(local.function_settings[name]) >= b.minimum && tonumber(local.function_settings[name]) <= b.maximum && floor(tonumber(local.function_settings[name])) == tonumber(local.function_settings[name]))
    ],
    [
      for name, choices in local.setting_rules.choices : "${name} must be one of ${join(", ", choices)}"
      if !contains(choices, local.function_settings[name])
    ],
    [
      for pair in local.setting_rules.atMost : "${pair[0]} must not exceed ${pair[1]}"
      if tonumber(local.function_settings[pair[0]]) > tonumber(local.function_settings[pair[1]])
    ],
    [
      for rule in local.setting_rules.sumAtMost : "${join(" plus ", rule.terms)} must not exceed ${rule.limit}"
      if sum([for t in rule.terms : tonumber(local.function_settings[t])]) > tonumber(local.function_settings[rule.limit])
    ],
  )
}
