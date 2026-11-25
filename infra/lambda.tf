resource "aws_cloudwatch_log_group" "lambda" {
  #checkov:skip=CKV_AWS_158:Encrypted at rest with the CloudWatch Logs service key. The function never logs submitted content or secrets, so a customer managed key adds cost without changing exposure.
  #checkov:skip=CKV_AWS_338:Retention is deliberately short (variable log_retention_days: 30 days in prod, 14 in dev) to keep logs cheap and short lived; one year is not required for this app.
  name              = local.names.lambda_log_group
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "api" {
  #checkov:skip=CKV_AWS_50:X-Ray tracing is not used; structured JSON logs with request ids are the chosen observability for one function.
  #checkov:skip=CKV_AWS_116:Invoked synchronously by API Gateway, and by the pool filler rule with no retries (a paid call is never retried); a dead letter queue would never receive synchronous events and failures are alarmed instead.
  #checkov:skip=CKV_AWS_117:The function reaches only AWS public endpoints over TLS with IAM auth and has no private resources to reach; a VPC would add NAT cost.
  #checkov:skip=CKV_AWS_173:Environment variables hold resource names and settings only, never secrets, so the default service key is sufficient.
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
    variables = {
      TABLE_NAME               = aws_dynamodb_table.main.name
      AUDIO_BUCKET             = aws_s3_bucket.audio.bucket
      MODEL_ID                 = var.model_id
      GUARDRAIL_ID             = aws_bedrock_guardrail.main.guardrail_id
      GUARDRAIL_VERSION        = aws_bedrock_guardrail_version.main.version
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

# The only asynchronous invoker of the function is the pool filler schedule
# (scheduler.tf); API Gateway invokes it synchronously. Lambda would retry a
# failed asynchronous invocation twice by default, which would repeat a paid
# model call, so there are no retries: the next scheduled run retries.
resource "aws_lambda_function_event_invoke_config" "api" {
  function_name                = aws_lambda_function.api.function_name
  maximum_retry_attempts       = 0
  maximum_event_age_in_seconds = 60
}
