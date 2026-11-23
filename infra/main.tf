data "aws_caller_identity" "current" {}

data "aws_partition" "current" {}

data "aws_route53_zone" "main" {
  name         = var.domain_name
  private_zone = false
}

# Created by infra/bootstrap. The deploy role may only create roles that carry
# this boundary, so the function role can never exceed it.
data "aws_iam_policy" "lambda_boundary" {
  name = "${local.name}-lambda-boundary"
}

locals {
  name       = "${var.project}-${var.environment}"
  account_id = data.aws_caller_identity.current.account_id
  partition  = data.aws_partition.current.partition

  api_domain_name = "api.${var.domain_name}"
  api_url         = "https://${local.api_domain_name}"
  site_url        = "https://${var.domain_name}"

  # Build environment of the web app (frontend/.env.example); the web build
  # (amplify.yml) fails if any of these is missing. Amplify needs
  # AMPLIFY_MONOREPO_APP_ROOT to equal appRoot in amplify.yml.
  site_build_environment = {
    AMPLIFY_MONOREPO_APP_ROOT = var.frontend_app_root
    VITE_API_URL              = local.api_url
    VITE_SITE_URL             = local.site_url
    VITE_COGNITO_USER_POOL_ID = aws_cognito_user_pool.main.id
    VITE_COGNITO_CLIENT_ID    = aws_cognito_user_pool_client.web.id
    VITE_AWS_REGION           = var.region
  }

  # One API route per operation in the OpenAPI contract.
  openapi      = yamldecode(file(var.openapi_spec_path))
  http_methods = ["get", "put", "post", "delete", "patch", "head", "options"]
  operations = merge([
    for path, item in local.openapi.paths : {
      for method, operation in item : "${upper(method)} ${path}" => {
        path = path
        # An operation is public in the contract when it overrides the global
        # security requirement with an empty list.
        contract_public = try(length(operation.security) == 0, false)
      } if contains(local.http_methods, method)
    }
  ]...)

  # Public routes are decided here, not by the contract: only the demo routes
  # skip the authorizer. A plan fails if the contract disagrees.
  public_path_prefix = "/v1/demo/"
  public_route_keys  = toset([for key, op in local.operations : key if startswith(op.path, local.public_path_prefix)])
  contract_public_route_keys = toset([
    for key, op in local.operations : key if op.contract_public
  ])

  # Foundation model behind the global inference profile: the profile id
  # without its "global." prefix.
  foundation_model_id   = trimprefix(var.model_id, "global.")
  inference_profile_arn = "arn:${local.partition}:bedrock:${var.region}:${local.account_id}:inference-profile/${var.model_id}"
}
