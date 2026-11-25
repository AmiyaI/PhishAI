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

output "function_name" {
  description = "Name of the API function; the deploy reads its live configuration after the apply (.github/scripts/deploy_guards.py)."
  value       = aws_lambda_function.api.function_name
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

output "environment" {
  description = "Environment this state belongs to."
  value       = var.environment
}

output "site_build_environment" {
  description = "Build environment variables set on this environment's site branch (without the released commit)."
  value       = tomap(local.site_build_environment)
}

output "site_branch_name" {
  description = "Hosting app branch the deploy builds once the apply has succeeded."
  value       = aws_amplify_branch.site.branch_name
}

output "site_url" {
  description = "Canonical origin of this environment's site (VITE_SITE_URL)."
  value       = local.site_url
}

output "site_branch_url" {
  description = "Amplify's default URL for this environment's branch; works without any domain association."
  value       = module.names.amplify_branch_url
}

output "site_origins" {
  description = "Origins CORS allows on the API and the audio bucket."
  value       = local.site_origins
}

output "manages_hosting_app" {
  description = "Whether this environment owns the hosting app's app level settings (infra/environments.json, manageHostingApp)."
  value       = length(aws_amplify_app.site) == 1
}

# Every name this environment gives an AWS resource, for the tests that check
# environments never share one (tests/environments.tftest.hcl).
output "resource_names" {
  description = "Exact names of the environment's resources and alarms, its API host, site branch and state key."
  value = merge(module.names.resources, module.names.alarms, {
    api_domain_name = local.api_domain_name
    site_branch     = aws_amplify_branch.site.branch_name
    state_key       = module.names.state_key
  })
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

output "social_sign_in_redirect_uri" {
  description = "The redirect URI to register with Google (Authorized redirect URIs) and Apple (Return URLs) for this environment's social sign-in: the Cognito domain's /oauth2/idpresponse. Derived from the domain prefix, so it is known before any provider is enabled (infra/README.md, Social sign-in)."
  value       = local.oauth_redirect_uri
}

output "social_sign_in_providers" {
  description = "The social sign-in providers enabled in this environment (VITE_SOCIAL_SIGN_IN), empty while they are all off."
  value       = sort(keys(local.social_providers))
}
