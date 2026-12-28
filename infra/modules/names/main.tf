# The names and ARNs of one environment, in one place. The stack (infra/)
# creates resources with these names and infra/bootstrap grants each
# environment's deploy roles exactly these ARNs, so the two can never drift
# apart and a role is never granted a name pattern.
#
# Exact names, not "<project>-<environment>-*" patterns: the account holds a
# legacy stack whose names start with phishai-dev- (infra/README.md, Legacy
# resources), and a pattern would let the dev roles change or read it. The
# same holds for any future environment whose name is a prefix of another's.
#
# No resources and no provider: the module only computes strings.

locals {
  environments = jsondecode(file("${path.module}/../../environments.json")).environments
  environment  = local.environments[var.environment]

  name = "${var.project}-${var.environment}"
  p    = var.partition
  r    = var.region
  a    = var.account_id

  # user_pool_domain_prefix is the prefix of the Cognito domain the Google and
  # Apple redirects use (<prefix>.auth.<region>.amazoncognito.com), created
  # only while a social sign-in provider is enabled (infra/cognito.tf).
  # Prefixes are unique per Region across all of AWS; variable
  # social_sign_in_domain_prefix overrides it if this one is taken.
  resources = {
    table                        = local.name
    audio_bucket                 = "${local.name}-audio-${var.account_id}"
    function                     = "${local.name}-api"
    function_role                = "${local.name}-api"
    function_policy              = "${local.name}-api"
    signin_link_function         = "${local.name}-signin-link"
    signin_link_role             = "${local.name}-signin-link"
    signin_link_policy           = "${local.name}-signin-link"
    signin_link_log_group        = "/aws/lambda/${local.name}-signin-link"
    lambda_log_group             = "/aws/lambda/${local.name}-api"
    api_access_log_group         = "/aws/apigateway/${local.name}-access"
    http_api                     = local.name
    user_pool                    = local.name
    user_pool_client             = "${local.name}-web"
    user_pool_domain_prefix      = "${local.name}-signin"
    guardrail                    = local.name
    alerts_topic                 = "${local.name}-alerts"
    upstream_model_failures      = "${local.name}-upstream-model-failures"
    pool_items_unverified        = "${local.name}-pool-items-unverified"
    waitlist_near_capacity       = "${local.name}-waitlist-near-capacity"
    waitlist_daily_limit_reached = "${local.name}-waitlist-daily-limit-reached"
    pool_filler_rule             = "${local.name}-pool-filler"
    health_canary_rule           = "${local.name}-health-canary"
    lambda_boundary_policy       = "${local.name}-lambda-boundary"
    signin_link_boundary_policy  = "${local.name}-signin-link-boundary"
    plan_role                    = "github-${local.name}-plan"
    apply_role                   = "github-${local.name}-apply"
    read_stack_policy            = "github-${local.name}-read-stack"
    apply_stack_resources_policy = "github-${local.name}-apply-stack-resources"
  }

  alarms = {
    lambda_errors                = "${local.name}-api-errors"
    lambda_throttles             = "${local.name}-api-throttles"
    api_5xx                      = "${local.name}-api-5xx"
    upstream_model_failures      = "${local.name}-upstream-model-failures"
    pool_filler_failures         = "${local.name}-pool-filler-failures"
    pool_items_unverified        = "${local.name}-pool-items-unverified"
    waitlist_near_capacity       = "${local.name}-waitlist-near-capacity"
    waitlist_daily_limit_reached = "${local.name}-waitlist-daily-limit-reached"
  }

  api_domain_name = "${local.environment.apiHost}.${var.domain_name}"

  # Amplify serves every branch at https://<branch>.<app id>.amplifyapp.com
  # (slashes in a branch name become hyphens). It needs no DNS change and no
  # domain association, so it is the environment's guaranteed address.
  amplify_branch_url = "https://${replace(local.environment.amplifyBranch, "/", "-")}.${var.amplify_app_id}.amplifyapp.com"
  custom_site_urls   = [for h in local.environment.siteHosts : h == "" ? "https://${var.domain_name}" : "https://${h}.${var.domain_name}"]
  site_url           = local.environment.canonicalSite == "amplifyDefault" ? local.amplify_branch_url : local.custom_site_urls[0]
  site_origins       = distinct(concat(local.custom_site_urls, local.environment.canonicalSite == "amplifyDefault" ? [local.amplify_branch_url] : []))

  state_prefix = "${var.project}/${var.environment}"

  amplify_app_arn    = "arn:${local.p}:amplify:${local.r}:${local.a}:apps/${var.amplify_app_id}"
  amplify_branch_arn = "${local.amplify_app_arn}/branches/${local.environment.amplifyBranch}"

  function_arn = "arn:${local.p}:lambda:${local.r}:${local.a}:function:${local.resources.function}"

  log_group_names = [local.resources.lambda_log_group, local.resources.api_access_log_group]

  # Global cross-Region inference is authorized on three ARNs: the inference
  # profile in the requesting Region, the foundation model in that Region,
  # and the Region-less foundation model ARN the service evaluates when it
  # routes elsewhere.
  # https://docs.aws.amazon.com/bedrock/latest/userguide/global-cross-region-inference.html
  foundation_model_id = trimprefix(var.model_id, "global.")
  model_invoke_arns = {
    inference_profile            = "arn:${local.p}:bedrock:${local.r}:${local.a}:inference-profile/${var.model_id}"
    regional_foundation_model    = "arn:${local.p}:bedrock:${local.r}::foundation-model/${local.foundation_model_id}"
    region_less_foundation_model = "arn:${local.p}:bedrock:::foundation-model/${local.foundation_model_id}"
  }

  arns = {
    table        = "arn:${local.p}:dynamodb:${local.r}:${local.a}:table/${local.resources.table}"
    audio_bucket = "arn:${local.p}:s3:::${local.resources.audio_bucket}"
    # The function's unqualified ARN: the value of the aws:lambda:FunctionArn
    # encryption context Lambda uses for its environment variables.
    function = local.function_arn
    # The function and its qualified ARNs (versions and aliases).
    functions = [
      local.function_arn,
      "${local.function_arn}:*",
    ]
    # The Cognito pre sign-up trigger (infra/signin_link.tf), its role and its
    # log group (both forms, as for log_groups).
    signin_link_functions = [
      "arn:${local.p}:lambda:${local.r}:${local.a}:function:${local.resources.signin_link_function}",
      "arn:${local.p}:lambda:${local.r}:${local.a}:function:${local.resources.signin_link_function}:*",
    ]
    signin_link_log_groups = [
      "arn:${local.p}:logs:${local.r}:${local.a}:log-group:${local.resources.signin_link_log_group}",
      "arn:${local.p}:logs:${local.r}:${local.a}:log-group:${local.resources.signin_link_log_group}:*",
    ]
    function_role               = "arn:${local.p}:iam::${local.a}:role/${local.resources.function_role}"
    signin_link_role            = "arn:${local.p}:iam::${local.a}:role/${local.resources.signin_link_role}"
    lambda_boundary_policy      = "arn:${local.p}:iam::${local.a}:policy/${local.resources.lambda_boundary_policy}"
    signin_link_boundary_policy = "arn:${local.p}:iam::${local.a}:policy/${local.resources.signin_link_boundary_policy}"
    # Log group actions are authorized on the group ARN, some with a ":*"
    # suffix (log streams), so both forms of each group.
    log_groups = flatten([
      for g in local.log_group_names : [
        "arn:${local.p}:logs:${local.r}:${local.a}:log-group:${g}",
        "arn:${local.p}:logs:${local.r}:${local.a}:log-group:${g}:*",
      ]
    ])
    lambda_log_streams      = "arn:${local.p}:logs:${local.r}:${local.a}:log-group:${local.resources.lambda_log_group}:log-stream:*"
    signin_link_log_streams = "arn:${local.p}:logs:${local.r}:${local.a}:log-group:${local.resources.signin_link_log_group}:log-stream:*"
    # Where the HTTP API stage's access logs are delivered (the log delivery
    # service writes them; infra/bootstrap allows it).
    api_access_log_streams = "arn:${local.p}:logs:${local.r}:${local.a}:log-group:${local.resources.api_access_log_group}:log-stream:*"
    alerts_topic           = "arn:${local.p}:sns:${local.r}:${local.a}:${local.resources.alerts_topic}"
    pool_filler_rule       = "arn:${local.p}:events:${local.r}:${local.a}:rule/${local.resources.pool_filler_rule}"
    health_canary_rule     = "arn:${local.p}:events:${local.r}:${local.a}:rule/${local.resources.health_canary_rule}"
    alarms                 = [for n in values(local.alarms) : "arn:${local.p}:cloudwatch:${local.r}:${local.a}:alarm:${n}"]
    amplify_app            = local.amplify_app_arn
    amplify_branch         = local.amplify_branch_arn
    amplify_jobs           = "${local.amplify_branch_arn}/jobs/*"
    # Exactly what the function may invoke (inference_profile,
    # regional_foundation_model, region_less_foundation_model).
    model_invoke = local.model_invoke_arns
  }
}
