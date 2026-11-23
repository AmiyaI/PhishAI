output "api_url" {
  description = "Base URL of the API (custom domain; the default endpoint is disabled)."
  value       = local.api_url
  # The URL is built from the name; wait until the custom domain exists.
  depends_on = [aws_apigatewayv2_domain_name.api]
}

output "user_pool_id" {
  description = "Cognito user pool id."
  value       = aws_cognito_user_pool.main.id
}

output "user_pool_client_id" {
  description = "Cognito app client id for the web app."
  value       = aws_cognito_user_pool_client.web.id
}

output "region" {
  description = "AWS region of the stack."
  value       = var.region
}

output "table_name" {
  description = "DynamoDB table name."
  value       = aws_dynamodb_table.main.name
}

output "audio_bucket_name" {
  description = "S3 bucket that caches synthesized audio."
  value       = aws_s3_bucket.audio.bucket
}

output "audio_media_origins" {
  description = "Origins presigned audio URLs have, for the site's Content-Security-Policy media-src (VITE_AUDIO_MEDIA_ORIGINS): the bucket's regional virtual hosted origin, which the backend signs on (function-contract.json, audioUrlOrigin)."
  value       = local.audio_media_origins
}

output "site_build_environment" {
  description = "Build environment variables set on the Amplify Hosting app."
  value       = aws_amplify_app.site.environment_variables
}

output "site_branch_name" {
  description = "Hosting app branch the deploy builds once the apply has succeeded."
  value       = aws_amplify_branch.site.branch_name
}

output "amplify_default_domain" {
  description = "Default amplifyapp.com domain of the hosting app."
  value       = aws_amplify_app.site.default_domain
}

output "guardrail_id" {
  description = "Bedrock guardrail id."
  value       = aws_bedrock_guardrail.main.guardrail_id
}

output "http_api_id" {
  description = "HTTP API id."
  value       = aws_apigatewayv2_api.main.id
}

# The apply role may change only these resources; their ids are random, so
# infra/bootstrap is re-applied with this object as stack_resources after the
# owner's first apply (README.md, First deploy).
output "apply_role_scope" {
  description = "Value of infra/bootstrap's stack_resources variable."
  value = {
    user_pool_id          = aws_cognito_user_pool.main.id
    guardrail_id          = aws_bedrock_guardrail.main.guardrail_id
    http_api_id           = aws_apigatewayv2_api.main.id
    api_certificate_arn   = aws_acm_certificate.api.arn
    guardrail_profile_arn = local.guardrail_profile_arn
  }
}
