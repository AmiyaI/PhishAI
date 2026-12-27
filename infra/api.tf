resource "aws_apigatewayv2_api" "main" {
  name          = local.names.http_api
  description   = "PhishAI HTTP API. Routes follow api/openapi.yaml."
  protocol_type = "HTTP"

  # Traffic enters only through api.<domain>, never the default endpoint.
  disable_execute_api_endpoint = true

  cors_configuration {
    allow_origins = local.site_origins
    allow_methods = ["GET", "POST"]
    allow_headers = ["authorization", "content-type"]
    # The app reads Retry-After on 429 quota responses (api/openapi.yaml).
    expose_headers = ["retry-after"]
    max_age        = 3600
  }
}

resource "aws_apigatewayv2_authorizer" "cognito" {
  name             = "cognito"
  api_id           = aws_apigatewayv2_api.main.id
  authorizer_type  = "JWT"
  identity_sources = ["$request.header.Authorization"]

  jwt_configuration {
    issuer = "https://${aws_cognito_user_pool.main.endpoint}"
    # The SPA sends the Cognito ACCESS token, which has no aud claim and
    # carries the app client id in client_id. HTTP API "validates client_id
    # only if aud is not present", against these audience entries, so the
    # audience is the app client id. An ID token has aud = the client id too,
    # so the routes also require a scope only access tokens carry. The backend
    # reads the sub claim.
    # https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-jwt-authorizer.html
    audience = [aws_cognito_user_pool_client.web.id]
  }
}

resource "aws_apigatewayv2_integration" "lambda" {
  api_id                 = aws_apigatewayv2_api.main.id
  integration_type       = "AWS_PROXY"
  integration_method     = "POST"
  integration_uri        = aws_lambda_function.api.invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "operation" {
  for_each = local.operations

  api_id    = aws_apigatewayv2_api.main.id
  route_key = each.key
  target    = "integrations/${aws_apigatewayv2_integration.lambda.id}"

  authorization_type = contains(local.public_route_keys, each.key) ? "NONE" : "JWT"
  authorizer_id      = contains(local.public_route_keys, each.key) ? null : aws_apigatewayv2_authorizer.cognito.id
  # "There is no standard mechanism to differentiate JWT access tokens from
  # other types of JWTs, such as OpenID Connect ID tokens", so AWS recommends
  # requiring scopes; this rejects ID tokens (see local.access_token_scope).
  authorization_scopes = contains(local.public_route_keys, each.key) ? null : [local.access_token_scope]

  lifecycle {
    precondition {
      condition     = local.contract_public_route_keys == local.public_route_keys
      error_message = "api/openapi.yaml marks a different set of operations public (security: []) than the demo routes under ${local.public_path_prefix}, ${join(", ", local.waitlist_route_keys)}, ${join(", ", local.webhook_route_keys)}, and ${join(", ", local.verify_route_keys)}. Refusing to plan: public routes must match exactly."
    }
  }
}

resource "aws_cloudwatch_log_group" "api_access" {
  #checkov:skip=CKV_AWS_158:Access logs hold request metadata only (no bodies, no tokens), encrypted with the CloudWatch Logs service key.
  #checkov:skip=CKV_AWS_338:Retention is deliberately short (variable log_retention_days: 30 days in prod, 14 in dev) to keep logs cheap and short lived.
  name              = local.names.api_access_log_group
  retention_in_days = var.log_retention_days
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.main.id
  name        = "$default"
  auto_deploy = true

  default_route_settings {
    throttling_burst_limit = var.api_throttling_burst_limit
    throttling_rate_limit  = var.api_throttling_rate_limit
  }

  # A bucket per route, so a flood on the public demo routes or the waitlist
  # cannot use up the allowance of the signed-in routes, nor of each other.
  dynamic "route_settings" {
    for_each = local.operations

    content {
      route_key = route_settings.key
      throttling_burst_limit = (
        contains(local.waitlist_route_keys, route_settings.key) ? var.waitlist_throttling_burst_limit :
        contains(local.webhook_route_keys, route_settings.key) ? var.webhook_throttling_burst_limit :
        contains(local.verify_route_keys, route_settings.key) ? var.verify_throttling_burst_limit :
        contains(local.demo_route_keys, route_settings.key) ? var.demo_throttling_burst_limit : var.api_throttling_burst_limit
      )
      throttling_rate_limit = (
        contains(local.waitlist_route_keys, route_settings.key) ? var.waitlist_throttling_rate_limit :
        contains(local.webhook_route_keys, route_settings.key) ? var.webhook_throttling_rate_limit :
        contains(local.verify_route_keys, route_settings.key) ? var.verify_throttling_rate_limit :
        contains(local.demo_route_keys, route_settings.key) ? var.demo_throttling_rate_limit : var.api_throttling_rate_limit
      )
    }
  }

  # Route settings can only reference routes that exist.
  depends_on = [aws_apigatewayv2_route.operation]

  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.api_access.arn
    format = jsonencode({
      requestId          = "$context.requestId"
      requestTime        = "$context.requestTime"
      sourceIp           = "$context.identity.sourceIp"
      httpMethod         = "$context.httpMethod"
      routeKey           = "$context.routeKey"
      status             = "$context.status"
      responseLength     = "$context.responseLength"
      responseLatency    = "$context.responseLatency"
      integrationStatus  = "$context.integrationStatus"
      integrationLatency = "$context.integrationLatency"
      integrationError   = "$context.integrationErrorMessage"
      authorizerError    = "$context.authorizer.error"
      userAgent          = "$context.identity.userAgent"
    })
  }
}
