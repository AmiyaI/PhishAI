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

output "audio_bucket_origin" {
  description = "Origin of presigned audio URLs (regional virtual hosted style), for the site's Content-Security-Policy media-src."
  value       = "https://${aws_s3_bucket.audio.bucket_regional_domain_name}"
}

output "site_build_environment" {
  description = "Build environment variables set on the Amplify Hosting app."
  value       = aws_amplify_app.site.environment_variables
}

output "amplify_default_domain" {
  description = "Default amplifyapp.com domain of the hosting app."
  value       = aws_amplify_app.site.default_domain
}
