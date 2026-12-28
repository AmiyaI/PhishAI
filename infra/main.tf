data "aws_caller_identity" "current" {}

data "aws_partition" "current" {}

data "aws_route53_zone" "main" {
  name         = var.domain_name
  private_zone = false
}

# Created by infra/bootstrap. The deploy role may only create roles that carry
# this boundary, so the function role can never exceed it.
data "aws_iam_policy" "lambda_boundary" {
  name = module.names.resources.lambda_boundary_policy
}

# Every name and ARN of this environment (infra/modules/names), shared with
# infra/bootstrap so the deploy roles are granted exactly these.
module "names" {
  source = "./modules/names"

  project        = var.project
  environment    = var.environment
  region         = var.region
  account_id     = data.aws_caller_identity.current.account_id
  partition      = data.aws_partition.current.partition
  domain_name    = var.domain_name
  amplify_app_id = var.amplify_app_id
  model_id       = var.model_id
}

locals {
  name       = module.names.name
  names      = module.names.resources
  env        = module.names.settings
  account_id = data.aws_caller_identity.current.account_id
  partition  = data.aws_partition.current.partition

  api_domain_name = module.names.api_domain_name
  api_url         = "https://${local.api_domain_name}"
  site_url        = module.names.site_url

  # CORS on the API and the audio bucket: the environment's site origins
  # (infra/environments.json) plus local development, unless overridden.
  site_origins = var.site_origins == null ? concat(module.names.site_origins, ["http://localhost:5173"]) : var.site_origins

  # How long backups and logs keep data, as the privacy page states it word for
  # word (data-retention.json; frontend/src/features/legal/retention.test.ts).
  data_retention = jsondecode(file("${path.module}/data-retention.json"))

  # What the function may rely on, shared with the backend's tests
  # (function-contract.json).
  function_contract      = jsondecode(file("${path.module}/function-contract.json"))
  upstream_model_failure = local.function_contract.logMetrics.upstreamModelFailure
  # Pool reads that find descriptors without their company (published before they
  # recorded it and not yet backfilled): their items are not served until then.
  pool_items_unverified = local.function_contract.logMetrics.poolItemsUnverified
  # Every join once the waitlist holds 90 percent of waitlist_max_entries.
  waitlist_near_capacity = local.function_contract.logMetrics.waitlistNearCapacity
  # Every waitlist request refused because the global daily waitlist limit is used up.
  waitlist_daily_limit_reached = local.function_contract.logMetrics.waitlistDailyLimitReached
  metrics_namespace            = module.names.metrics_namespace

  # The health canary (scheduler.tf): five runs in each five minute period of
  # the error alarm (monitoring.tf), so a period without a data point means
  # the canary stopped, never a late run.
  health_canary_schedule = "rate(1 minute)"

  # The one origin presigned audio URLs have: the bucket's regional virtual
  # hosted origin, the form the backend signs (function-contract.json).
  audio_media_origins = [
    replace(replace(local.function_contract.audioUrlOrigin, "<AUDIO_BUCKET>", aws_s3_bucket.audio.bucket), "<AWS_REGION>", var.region),
  ]

  # Build environment of the web app (frontend/.env.example), set on this
  # environment's branch only, never on the app (infra/hosting.tf): one
  # hosting app serves every environment, and an app level value would reach
  # the other environments' branches. The web build (amplify.yml) fails if a
  # VITE_* value is missing. Amplify needs AMPLIFY_MONOREPO_APP_ROOT to equal
  # appRoot in amplify.yml; on the branch it applies to this branch's builds
  # only. PHISHAI_ROBOTS_TAG becomes the X-Robots-Tag response header
  # (infra/hosting/render-custom-http.sh) and VITE_ENVIRONMENT lets the site
  # label a preview. VITE_SIGNUP_MODE is the same signup_mode the user pool
  # and the function get, so the site shows sign up or the waitlist to match.
  # VITE_TEAM_MODE is there only while team_mode_enabled.
  #
  # Social sign-in adds two values, only while a provider is enabled (absent
  # otherwise, so the branch is unchanged): the Cognito domain the redirect
  # runs through, which render-custom-http.sh adds to connect-src for the
  # token request, and the providers the sign-in pages offer.
  site_build_environment = merge({
    AMPLIFY_MONOREPO_APP_ROOT                   = var.frontend_app_root
    VITE_API_URL                                = local.api_url
    VITE_SITE_URL                               = local.site_url
    VITE_AUDIO_MEDIA_ORIGINS                    = join(" ", local.audio_media_origins)
    VITE_COGNITO_USER_POOL_ID                   = aws_cognito_user_pool.main.id
    VITE_COGNITO_CLIENT_ID                      = aws_cognito_user_pool_client.web.id
    VITE_AWS_REGION                             = var.region
    VITE_ENVIRONMENT                            = var.environment
    VITE_SIGNUP_MODE                            = var.signup_mode
    PHISHAI_ROBOTS_TAG                          = local.env.robotsTag
    }, var.team_mode_enabled ? { VITE_TEAM_MODE = "on" } : {}, local.social_sign_in_enabled ? {
    VITE_COGNITO_OAUTH_DOMAIN                   = "${aws_cognito_user_pool_domain.main[0].domain}.auth.${var.region}.amazoncognito.com"
    VITE_SOCIAL_SIGN_IN                         = join(" ", sort(keys(local.social_providers)))
  } : {})

  # Every signed-in route requires this access token scope. A token from
  # Cognito API sign-in (SRP, what the site uses) carries exactly it, and an ID
  # token has no scope claim, so ID tokens are rejected.
  access_token_scope = "aws.cognito.signin.user.admin"

  # The guardrail's cross-Region profile (Standard tier), in the stack's Region
  # and in each Region it routes to.
  guardrail_profile_arn = "arn:${local.partition}:bedrock:${var.region}:${local.account_id}:guardrail-profile/${var.guardrail_profile_id}"
  guardrail_profile_destination_arns = [
    for r in var.guardrail_profile_destination_regions :
    "arn:${local.partition}:bedrock:${r}:${local.account_id}:guardrail-profile/${var.guardrail_profile_id}"
  ]

  # One API route per operation in the OpenAPI contract, but those of team mode
  # (x-feature: team) while it is off, so a request for one gets the answer any
  # unknown path gets, from API Gateway.
  openapi      = yamldecode(file(var.openapi_spec_path))
  http_methods = ["get", "put", "post", "delete", "patch", "head", "options"]
  operations = merge([
    for path, item in local.openapi.paths : {
      for method, operation in item : "${upper(method)} ${path}" => {
        path = path
        # An operation is public in the contract when it overrides the global
        # security requirement with an empty list.
        contract_public = try(length(operation.security) == 0, false)
      } if contains(local.http_methods, method) && (var.team_mode_enabled || try(operation["x-feature"], "") != "team")
    }
  ]...)

  # Public routes are decided here, not by the contract: only the demo routes
  # and the one waitlist route skip the authorizer. A plan fails if the
  # contract disagrees. The waitlist route is public in both sign up modes;
  # in open mode the function answers it 409 signup_open.
  public_path_prefix  = "/v1/demo/"
  waitlist_route_keys = toset(["POST /v1/waitlist"])
  demo_route_keys     = toset([for key, op in local.operations : key if startswith(op.path, local.public_path_prefix)])
  public_route_keys   = setunion(local.demo_route_keys, setintersection(local.waitlist_route_keys, toset(keys(local.operations))))
  contract_public_route_keys = toset([
    for key, op in local.operations : key if op.contract_public
  ])

  # The model's three ARNs, computed once (infra/modules/names) and named
  # exactly by the function boundary as well (infra/bootstrap).
  model_invoke_arns     = module.names.arns.model_invoke
  inference_profile_arn = local.model_invoke_arns.inference_profile
}
