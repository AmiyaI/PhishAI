resource "aws_apigatewayv2_api" "main" {
  name          = local.name
  description   = "PhishAI HTTP API. Routes follow api/openapi.yaml."
  protocol_type = "HTTP"

  # Traffic enters only through api.<domain>, never the default endpoint.
  disable_execute_api_endpoint = true

  cors_configuration {
    allow_origins = var.site_origins
    allow_methods = ["GET", "POST"]
    allow_headers = ["authorization", "content-type"]
    max_age       = 3600
  }
}

resource "aws_apigatewayv2_authorizer" "cognito" {
  name             = "cognito"
  api_id           = aws_apigatewayv2_api.main.id
  authorizer_type  = "JWT"
  identity_sources = ["$request.header.Authorization"]

  jwt_configuration {
    issuer = "https://${aws_cognito_user_pool.main.endpoint}"
    # HTTP API checks this against the aud claim of ID tokens and the
    # client_id claim of access tokens.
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

  lifecycle {
    precondition {
      condition     = local.contract_public_route_keys == local.public_route_keys
      error_message = "api/openapi.yaml marks a different set of operations public (security: []) than the demo routes under ${local.public_path_prefix}. Refusing to plan: public routes must be exactly the demo routes."
    }
  }
}

resource "aws_cloudwatch_log_group" "api_access" {
  #checkov:skip=CKV_AWS_158:Access logs hold request metadata only (no bodies, no tokens), encrypted with the CloudWatch Logs service key.
  #checkov:skip=CKV_AWS_338:Retention is a deliberate 30 days (variable) to keep logs cheap and short lived.
  name              = "/aws/apigateway/${local.name}-access"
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
