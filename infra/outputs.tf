output "api_url" {
  description = "Base URL of the API (custom domain; the default endpoint is disabled)."
  value       = "https://${aws_apigatewayv2_domain_name.api.domain_name}"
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
