variable "project" {
  description = "Project name. Prefixes every resource name together with the environment."
  type        = string
  default     = "phishai"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,20}$", var.project))
    error_message = "project must be 2 to 21 lowercase letters, digits or hyphens, starting with a letter."
  }
}

# No default: every plan names its environment, through
# -var-file=environments/<environment>.tfvars (infra/README.md, Environments).
variable "environment" {
  description = "Deployment environment: a key of infra/environments.json (dev or prod). Selects the environment's names, API host, site branch and hosting role; its tunable values are in environments/<environment>.tfvars."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,10}$", var.environment)) && contains(keys(jsondecode(file("${path.module}/environments.json")).environments), var.environment)
    error_message = "environment must be one of the environments in infra/environments.json."
  }
}

variable "region" {
  description = "AWS region for every regional resource."
  type        = string
  default     = "us-east-1"

  validation {
    condition     = can(regex("^[a-z]{2}(-[a-z]+)+-[0-9]$", var.region))
    error_message = "region must be an AWS region name such as us-east-1."
  }
}

variable "domain_name" {
  description = "Apex domain of the existing public Route 53 hosted zone. The API is served at <apiHost>.<domain_name> (infra/environments.json: api for prod, api-dev for dev)."
  type        = string
  default     = "phishai.co"

  validation {
    condition     = can(regex("^([a-z0-9-]+\\.)+[a-z]{2,}$", var.domain_name))
    error_message = "domain_name must be a lowercase DNS name without a trailing dot."
  }
}

variable "site_origins" {
  description = "Browser origins allowed by CORS on the API and the audio bucket. null (the default) means the environment's own site origins (infra/environments.json, siteHosts, plus the Amplify branch URL where it is canonical) and http://localhost:5173."
  type        = list(string)
  default     = null
  nullable    = true

  validation {
    condition     = var.site_origins == null || (length(coalesce(var.site_origins, [])) > 0 && alltrue([for o in coalesce(var.site_origins, []) : can(regex("^https?://[a-z0-9.-]+(:[0-9]{1,5})?$", o))]))
    error_message = "site_origins must be a non-empty list of exact origins (scheme://host[:port]); wildcards and paths are not allowed."
  }
}

variable "openapi_spec_path" {
  description = "Path to the OpenAPI contract, relative to the Terraform working directory. One API route is created per operation."
  type        = string
  default     = "../api/openapi.yaml"

  validation {
    condition     = fileexists(var.openapi_spec_path)
    error_message = "openapi_spec_path does not point to an existing file."
  }
}

variable "lambda_zip_path" {
  description = "Path to the built Lambda deployment package, relative to the Terraform working directory."
  type        = string
  default     = "../backend/dist/lambda.zip"

  validation {
    condition     = fileexists(var.lambda_zip_path)
    error_message = "lambda_zip_path does not exist. Build the backend package first (see README.md)."
  }
}

variable "lambda_reserved_concurrency" {
  description = "Reserved concurrent executions for the API function, shared by every route. Must exceed twice global_daily_quota plus global_daily_audio_quota plus global_daily_pool_quota: paid calls are the slow ones (up to the 29 second timeout), the global quotas (model, audio and pool, all slow paid calls) cap how many can start in a UTC day, and calls started just before midnight overlap the next day's, so at most twice the global quotas run at once and they can never hold every slot and throttle the demo and the other routes. Reserving costs nothing; the account must keep 100 unreserved. Cost is bounded by the quotas, request rate by the route throttles."
  type        = number
  default     = 100

  validation {
    condition     = floor(var.lambda_reserved_concurrency) == var.lambda_reserved_concurrency && var.lambda_reserved_concurrency > 2 * (var.global_daily_quota + var.global_daily_audio_quota + var.global_daily_pool_quota)
    error_message = "lambda_reserved_concurrency must be a whole number greater than twice global_daily_quota plus global_daily_audio_quota plus global_daily_pool_quota (two UTC days of paid calls overlap at midnight). Unreserved (-1) and zero are not allowed."
  }
}

variable "model_id" {
  description = "Bedrock global cross-Region inference profile id used for every model call. The default is Claude Haiku 4.5, which this account can invoke and which supports Converse structured output (outputConfig.textFormat json_schema)."
  type        = string
  default     = "global.anthropic.claude-haiku-4-5-20251001-v1:0"

  validation {
    condition     = can(regex("^global\\.[a-z0-9-]+\\.[a-z0-9.:-]+$", var.model_id))
    error_message = "model_id must be a global inference profile id (global.<provider>.<model>). The IAM policy is written for the global profile shape."
  }
}

# The guardrail uses the Standard safeguard tier, which evaluates through a
# cross-Region guardrail profile. Profiles and their destination Regions per
# source Region are listed at
# https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-cross-region-support.html
variable "guardrail_profile_id" {
  description = "System defined guardrail profile the Standard tier guardrail routes through. Must be available in var.region; us.guardrail.v1:0 serves the US Regions."
  type        = string
  default     = "us.guardrail.v1:0"

  validation {
    condition     = can(regex("^[a-z]+(-[a-z]+)?\\.guardrail\\.v[0-9]+:[0-9]+$", var.guardrail_profile_id))
    error_message = "guardrail_profile_id must be a guardrail profile id such as us.guardrail.v1:0, not an ARN or a wildcard."
  }
}

variable "guardrail_profile_destination_regions" {
  description = "Destination Regions of guardrail_profile_id for requests from var.region, as AWS lists them. The function may apply the guardrail through the profile in each of these Regions."
  type        = list(string)
  default     = ["us-east-1", "us-east-2", "us-west-2"]

  validation {
    condition     = length(var.guardrail_profile_destination_regions) > 0 && alltrue([for r in var.guardrail_profile_destination_regions : can(regex("^[a-z]{2}(-[a-z]+)+-[0-9]$", r))]) && contains(var.guardrail_profile_destination_regions, var.region)
    error_message = "guardrail_profile_destination_regions must be Region names and include var.region (every guardrail profile serves its own source Region)."
  }
}

variable "polly_voice_id" {
  description = "Amazon Polly voice used for voice scenarios. Must support the chosen engine."
  type        = string
  default     = "Ruth"

  validation {
    condition     = can(regex("^[A-Z][A-Za-z]+$", var.polly_voice_id))
    error_message = "polly_voice_id must be a Polly voice id such as Ruth."
  }
}

variable "polly_engine" {
  description = "Amazon Polly engine."
  type        = string
  default     = "generative"

  validation {
    condition     = contains(["standard", "neural", "long-form", "generative"], var.polly_engine)
    error_message = "polly_engine must be one of standard, neural, long-form or generative."
  }
}

# Daily quotas are counted per kind (docs/architecture.md, Cost controls):
# "model" counts generateScenario and analyzeMessage, "audio" counts speech
# synthesis that actually runs (a cached clip is free), "pool" counts paid calls
# for the shared practice pool (a learner's fill, and the filler's fills and
# pooled voice clips under its own cap). Each kind has a per
# learner and a global counter; the global one is the spend ceiling, because
# new accounts do not raise it.
variable "user_daily_quota" {
  description = "Model calls (scenario generation and message analysis) allowed per learner per UTC day."
  type        = number
  default     = 20

  validation {
    condition     = var.user_daily_quota >= 1 && floor(var.user_daily_quota) == var.user_daily_quota
    error_message = "user_daily_quota must be a whole number of at least 1."
  }
}

variable "global_daily_quota" {
  description = "Model calls allowed across all learners per UTC day. The ceiling on Bedrock spend."
  type        = number
  default     = 30

  validation {
    condition     = floor(var.global_daily_quota) == var.global_daily_quota && var.global_daily_quota >= var.user_daily_quota
    error_message = "global_daily_quota must be a whole number no smaller than user_daily_quota."
  }
}

variable "user_daily_audio_quota" {
  description = "Speech syntheses allowed per learner per UTC day. Serving an already cached clip does not count."
  type        = number
  default     = 3

  validation {
    condition     = var.user_daily_audio_quota >= 1 && floor(var.user_daily_audio_quota) == var.user_daily_audio_quota
    error_message = "user_daily_audio_quota must be a whole number of at least 1."
  }
}

variable "global_daily_audio_quota" {
  description = "Speech syntheses allowed across all learners per UTC day. The ceiling on Polly spend."
  type        = number
  default     = 5

  validation {
    condition     = floor(var.global_daily_audio_quota) == var.global_daily_audio_quota && var.global_daily_audio_quota >= var.user_daily_audio_quota
    error_message = "global_daily_audio_quota must be a whole number no smaller than user_daily_audio_quota."
  }
}

variable "user_daily_pool_quota" {
  description = "Practice pool items one learner may cause to be generated per UTC day (pool kind quota). At least 6, half the 12 an empty pool needs before a first round (6 places, an item of each kind behind each), so one learner can always reach a first round within two days."
  type        = number
  default     = 6

  validation {
    condition     = var.user_daily_pool_quota >= 6 && floor(var.user_daily_pool_quota) == var.user_daily_pool_quota
    error_message = "user_daily_pool_quota must be a whole number of at least 6 (half the items an empty pool needs before a first round)."
  }
}

variable "global_daily_pool_quota" {
  description = "Paid calls for the shared practice pool per UTC day, across all learners and the scheduled filler: the ceiling on its Bedrock and Polly spend. Must hold pool_filler_daily_quota plus user_daily_pool_quota, so the filler can never take the room a learner's fills need."
  type        = number
  default     = 12

  validation {
    condition     = floor(var.global_daily_pool_quota) == var.global_daily_pool_quota && var.global_daily_pool_quota >= var.user_daily_pool_quota
    error_message = "global_daily_pool_quota must be a whole number no smaller than user_daily_pool_quota."
  }
}

variable "pool_filler_daily_quota" {
  description = "The scheduled pool filler's own cap per UTC day: its generations and pooled voice clips together, one per run, counted within global_daily_pool_quota. It must leave room for one learner's whole daily allowance: pool_filler_daily_quota + user_daily_pool_quota <= global_daily_pool_quota. The function gets 0 while the filler is disabled."
  type        = number
  default     = 6

  validation {
    condition     = floor(var.pool_filler_daily_quota) == var.pool_filler_daily_quota && var.pool_filler_daily_quota >= 0 && var.pool_filler_daily_quota + var.user_daily_pool_quota <= var.global_daily_pool_quota
    error_message = "pool_filler_daily_quota must be a whole number from 0, and pool_filler_daily_quota + user_daily_pool_quota must not exceed global_daily_pool_quota (the filler must never starve a learner's fill)."
  }
}

variable "practice_pool_seeded" {
  description = "Set to true in an environment's tfvars once the owner has run the full seed there (backend/scripts/seed_practice_pool.py, infra/README.md, Practice pool). The filler publishes templates added later; it is not how an empty pool is stocked, so it can be enabled only after the seed."
  type        = bool
  default     = false
  nullable    = false
}

variable "pool_filler_enabled" {
  description = "Whether the scheduled practice pool filler runs. Off unless the owner enables it per environment, and enabling requires the documented preconditions: the environment is seeded (practice_pool_seeded) and the filler has a cap of at least 1 (pool_filler_daily_quota). The rule always exists, DISABLED while this is false."
  type        = bool
  default     = false
  nullable    = false

  validation {
    condition     = !var.pool_filler_enabled || (var.practice_pool_seeded && var.pool_filler_daily_quota >= 1)
    error_message = "pool_filler_enabled needs practice_pool_seeded = true (run the full seed first) and pool_filler_daily_quota of at least 1."
  }
}

variable "pool_filler_schedule" {
  description = "EventBridge schedule expression of the practice pool filler, rate(...) or cron(...). Each run makes at most one paid call (the function's 29 second timeout fits one), so runs a day should be about pool_filler_daily_quota: the default of every 4 hours is 6 a day. Runs past the cap, or with nothing to publish, pay nothing."
  type        = string
  default     = "rate(4 hours)"

  validation {
    condition     = can(regex("^(rate|cron)\\(.+\\)$", var.pool_filler_schedule))
    error_message = "pool_filler_schedule must be an EventBridge rate(...) or cron(...) expression."
  }
}

variable "log_level" {
  description = "Application log level passed to the function."
  type        = string
  default     = "INFO"

  validation {
    condition     = contains(["DEBUG", "INFO", "WARNING", "ERROR"], var.log_level)
    error_message = "log_level must be one of DEBUG, INFO, WARNING or ERROR."
  }
}

variable "log_retention_days" {
  description = "Retention for the function and API access log groups."
  type        = number
  default     = 30

  validation {
    condition     = contains([1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365], var.log_retention_days)
    error_message = "log_retention_days must be a CloudWatch Logs retention value between 1 and 365."
  }

  # The privacy page states the longest period logs are kept (the access log
  # holds every request's IP address and user agent), so no environment may
  # keep them longer without the page changing first.
  validation {
    condition     = var.log_retention_days <= jsondecode(file("${path.module}/data-retention.json")).logMaxDays
    error_message = "log_retention_days may not exceed logMaxDays in data-retention.json, the period the privacy page states."
  }
}

variable "api_throttling_burst_limit" {
  description = "Burst limit for each signed-in route, and the stage default."
  type        = number
  default     = 10

  validation {
    condition     = var.api_throttling_burst_limit >= 1
    error_message = "api_throttling_burst_limit must be at least 1."
  }
}

variable "api_throttling_rate_limit" {
  description = "Steady-state requests per second for each signed-in route, and the stage default."
  type        = number
  default     = 5

  validation {
    condition     = var.api_throttling_rate_limit > 0
    error_message = "api_throttling_rate_limit must be greater than 0."
  }
}

variable "demo_throttling_burst_limit" {
  description = "Burst limit for each public demo route."
  type        = number
  default     = 10

  validation {
    condition     = var.demo_throttling_burst_limit >= 1
    error_message = "demo_throttling_burst_limit must be at least 1."
  }
}

variable "demo_throttling_rate_limit" {
  description = "Steady-state requests per second for each public demo route."
  type        = number
  default     = 5

  validation {
    condition     = var.demo_throttling_rate_limit > 0
    error_message = "demo_throttling_rate_limit must be greater than 0."
  }
}

variable "waitlist_throttling_burst_limit" {
  description = "Burst limit for the public waitlist route (POST /v1/waitlist), on its own bucket so a flood on it cannot use up the demo's or the signed in routes' allowance."
  type        = number
  default     = 5

  validation {
    condition     = var.waitlist_throttling_burst_limit >= 1
    error_message = "waitlist_throttling_burst_limit must be at least 1."
  }
}

variable "waitlist_throttling_rate_limit" {
  description = "Steady-state requests per second for the public waitlist route."
  type        = number
  default     = 1

  validation {
    condition     = var.waitlist_throttling_rate_limit > 0
    error_message = "waitlist_throttling_rate_limit must be greater than 0."
  }
}

# Sign up and the waitlist (docs/architecture.md, Waitlist). No default: every
# environment file states its mode, so a forgotten value fails the plan instead
# of quietly opening or closing sign up.
variable "signup_mode" {
  description = "How this environment takes new accounts. \"open\": Cognito self sign up, as before the waitlist existed. \"waitlist\": self sign up is disabled at the user pool (AllowAdminCreateUserOnly, so the SignUp API refuses whatever any page does), existing accounts still sign in, and the site shows the waitlist form in place of sign up. The same value reaches the user pool, the function (SIGNUP_MODE) and the site build (VITE_SIGNUP_MODE)."
  type        = string
  nullable    = false

  validation {
    condition     = contains(jsondecode(file("${path.module}/function-contract.json")).settings.choices.SIGNUP_MODE, var.signup_mode)
    error_message = "signup_mode must be \"open\" or \"waitlist\"."
  }
}

variable "team_mode_enabled" {
  description = "Whether teams exist in this environment (docs/architecture.md, Team mode): a manager invites people by link, assigns practice and prints a completion report. Off unless the owner turns it on per environment. On: API Gateway gets the operations api/openapi.yaml marks x-feature: team, the function TEAM_MODE, TEAM_SEAT_LIMIT and TEAM_DAILY_QUOTA_PERCENT, and the site build VITE_TEAM_MODE. Off: none of these exist, and the plan, the API and the site are what they are without the feature. infra/README.md, Team mode, says what to do first."
  type        = bool
  default     = false
  nullable    = false
}

variable "team_seat_limit" {
  description = "The most people a team may have, its owner included, while team_mode_enabled. One number for every team: the place a paid plan would change. From 1 to 250 (function-contract.json, teamMode): a report reads one item per person, so this bounds what one request reads."
  type        = number
  default     = 25
  nullable    = false

  validation {
    condition     = var.team_seat_limit >= jsondecode(file("${path.module}/function-contract.json")).teamMode.bounds.TEAM_SEAT_LIMIT.minimum && var.team_seat_limit <= jsondecode(file("${path.module}/function-contract.json")).teamMode.bounds.TEAM_SEAT_LIMIT.maximum && floor(var.team_seat_limit) == var.team_seat_limit
    error_message = "team_seat_limit must be a whole number from 1 to 250."
  }
}

variable "team_daily_quota_percent" {
  description = "How much of each global daily limit (model, audio and pool calls) the people of one team may use together per UTC day, in percent, while team_mode_enabled; never less than one person's own limit. Keeps one busy team from using up the day for everyone else."
  type        = number
  default     = 50
  nullable    = false

  validation {
    condition     = var.team_daily_quota_percent >= jsondecode(file("${path.module}/function-contract.json")).teamMode.bounds.TEAM_DAILY_QUOTA_PERCENT.minimum && var.team_daily_quota_percent <= jsondecode(file("${path.module}/function-contract.json")).teamMode.bounds.TEAM_DAILY_QUOTA_PERCENT.maximum && floor(var.team_daily_quota_percent) == var.team_daily_quota_percent
    error_message = "team_daily_quota_percent must be a whole number from 1 to 100."
  }
}

# What a whole team may use in a day, per kind, as the function works it out
# (backend/src/phishai/domain/quota.py, TeamShare). While the shared limits are small this is
# one person's own limit, so a teammate can use the whole team's day: a percentage alone does
# not show that. A warning, not an error, so the owner can still try teams on dev as it is.
locals {
  team_daily_limits = {
    model = { person = var.user_daily_quota, everyone = var.global_daily_quota }
    audio = { person = var.user_daily_audio_quota, everyone = var.global_daily_audio_quota }
    pool  = { person = var.user_daily_pool_quota, everyone = var.global_daily_pool_quota }
  }
  team_limits_one_person_fills = [
    for kind, limit in local.team_daily_limits : kind
    if floor(limit.everyone * var.team_daily_quota_percent / 100) < 2 * limit.person
  ]
}

check "team_daily_limits" {
  assert {
    condition     = !var.team_mode_enabled || length(local.team_limits_one_person_fills) == 0
    error_message = "One person's daily limit is more than half of what their whole team may use, for: ${join(", ", local.team_limits_one_person_fills)}. Raise the global limits before inviting teams (infra/README.md, Team mode)."
  }
}

variable "waitlist_ip_daily_quota" {
  description = "Waitlist requests allowed per network (an IPv4 address or an IPv6 /48, the largest block normally delegated to one customer) per UTC day, through the same counters as the paid quotas (kind waitlist). From 1 to 1,000,000 like every quota (function-contract.json, settings)."
  type        = number
  default     = 5

  validation {
    condition     = var.waitlist_ip_daily_quota >= 1 && floor(var.waitlist_ip_daily_quota) == var.waitlist_ip_daily_quota
    error_message = "waitlist_ip_daily_quota must be a whole number of at least 1."
  }
}

variable "waitlist_global_daily_quota" {
  description = "Waitlist requests allowed across everyone per UTC day: with the route throttle, the bound on the waitlist's daily writes."
  type        = number
  default     = 500

  validation {
    condition     = floor(var.waitlist_global_daily_quota) == var.waitlist_global_daily_quota && var.waitlist_global_daily_quota >= var.waitlist_ip_daily_quota
    error_message = "waitlist_global_daily_quota must be a whole number no smaller than waitlist_ip_daily_quota."
  }
}

variable "waitlist_max_entries" {
  description = "The most joins the waitlist admits: a join counts whether its address is new or already listed (so no answer says which), and every stored entry was written by one, so it also bounds the entries stored. Only joins raise the count and nothing lowers it (deletes, purges and TTL leave it, so no answer depends on what was listed): capacity comes back only by raising this value. Once reached, every join the daily limits let through is refused with 409 waitlist_full, and from 90 percent the waitlist near capacity alarm fires."
  type        = number
  default     = 10000

  validation {
    condition     = var.waitlist_max_entries >= 1 && var.waitlist_max_entries <= 1000000 && floor(var.waitlist_max_entries) == var.waitlist_max_entries
    error_message = "waitlist_max_entries must be a whole number from 1 to 1,000,000."
  }
}

variable "waitlist_network_key_generation" {
  description = "Raise by one to rotate the waitlist's network hashing key (random_bytes.waitlist_network_key in lambda.tf). Rotating restarts today's per network waitlist counts; the global count and everything else are unaffected."
  type        = number
  default     = 1

  validation {
    condition     = var.waitlist_network_key_generation >= 1 && floor(var.waitlist_network_key_generation) == var.waitlist_network_key_generation
    error_message = "waitlist_network_key_generation must be a whole number of at least 1."
  }
}

variable "alert_email" {
  description = "Email address the environment's alarms notify (through its SNS topic). Required; supply it at plan time and never commit it. The account budget is in infra/bootstrap."
  type        = string
  sensitive   = true

  validation {
    condition     = can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", var.alert_email))
    error_message = "alert_email must be an email address."
  }
}

variable "amplify_app_id" {
  description = "Id of the existing Amplify Hosting app that serves every environment's site (account specific, so no default: the deploy passes the AMPLIFY_APP_ID repository variable). Each environment manages its own branch of it; only the environment with manageHostingApp (prod) adopts the app's settings, with an import block, and never creates or replaces it."
  type        = string

  validation {
    condition     = can(regex("^d[a-z0-9]{1,20}$", var.amplify_app_id))
    error_message = "amplify_app_id must be an Amplify app id (d followed by lowercase letters and digits)."
  }
}

variable "import_existing_hosting" {
  description = "Adopt the live hosting app (where this environment owns it) and the environment's existing branch with import blocks (infra/hosting.tf). Always true for a real plan; only the terraform tests set false, because a mocked provider cannot import."
  type        = bool
  default     = true
  nullable    = false
}

variable "amplify_app_name" {
  description = "Name of the existing Amplify app. Kept as it is so adopting the app changes nothing but its build settings."
  type        = string
  default     = "PhishAI"

  validation {
    condition     = length(var.amplify_app_name) >= 1 && length(var.amplify_app_name) <= 255
    error_message = "amplify_app_name must be 1 to 255 characters."
  }
}

variable "amplify_app_repository" {
  description = "Repository URL the existing Amplify app is connected to. Must match the app exactly; a different value would disconnect it."
  type        = string
  default     = "https://github.com/AmiyaI/PhishAI"

  validation {
    condition     = can(regex("^https://github\\.com/[A-Za-z0-9-]+/[A-Za-z0-9._-]+$", var.amplify_app_repository))
    error_message = "amplify_app_repository must be an https://github.com/<owner>/<name> URL."
  }
}

# A RELEASE job builds the branch's latest commit, which may be newer than the
# one applied. The branch records the commit this apply releases and
# amplify.yml refuses to build any other, so only an applied (and approved)
# commit is ever published.
variable "release_commit" {
  description = "Full commit id this apply releases (the deploy passes github.sha). Written to the environment's site branch as PHISHAI_RELEASE_COMMIT; the site build fails for any other commit."
  type        = string

  validation {
    condition     = can(regex("^[0-9a-f]{40}$", var.release_commit))
    error_message = "release_commit must be a full 40 character commit id (git rev-parse HEAD)."
  }
}

variable "frontend_app_root" {
  description = "Folder of the web app inside the repository (the monorepo app root). Must equal appRoot in amplify.yml."
  type        = string
  default     = "frontend"

  validation {
    condition     = can(regex("^[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*$", var.frontend_app_root))
    error_message = "frontend_app_root must be a relative folder path without leading or trailing slashes."
  }
}

# A preview environment is a public URL. Amplify's branch basic auth keeps it
# private without blocking a phone (the browser asks once). On by default, so
# an environment is public only when its tfvars says so (prod).
variable "site_basic_auth_enabled" {
  description = "Require a user name and password (Amplify branch basic auth) for this environment's site. Defaults to on; environments/prod.tfvars turns it off. The API is not behind it: it keeps its Cognito authorizer, quotas and throttles."
  type        = bool
  default     = true
  nullable    = false
}

variable "site_basic_auth_username" {
  description = "User name for the site's basic auth."
  type        = string
  default     = "preview"

  validation {
    condition     = can(regex("^[A-Za-z0-9._-]{1,64}$", var.site_basic_auth_username))
    error_message = "site_basic_auth_username must be 1 to 64 letters, digits, dots, hyphens or underscores (no colon)."
  }
}

variable "site_basic_auth_password" {
  description = "Password for the site's basic auth. Required (at least 16 characters) when site_basic_auth_enabled; supply it with TF_VAR_site_basic_auth_password (the deploy reads the SITE_BASIC_AUTH_PASSWORD_DEV secret) and never commit it. It is kept in the environment's state, which only the owner and that environment's deploy roles can read."
  type        = string
  default     = null
  nullable    = true
  sensitive   = true

  validation {
    condition     = !var.site_basic_auth_enabled || try(length(var.site_basic_auth_password), 0) >= 16
    error_message = "site_basic_auth_password must be at least 16 characters while site_basic_auth_enabled is true."
  }
}

# Social sign-in (infra/cognito.tf, infra/README.md, Social sign-in). Off by
# default: an environment offers "Continue with Google" or "Continue with
# Apple" only when its tfvars turns the provider on and the deploy supplies
# that provider's credentials. The ids come from repository variables and the
# secrets from repository secrets, one per environment, through TF_VAR_*
# (.github/workflows/deploy.yml); nothing here is committed.
variable "google_sign_in_enabled" {
  description = "Offer Continue with Google in this environment. Needs google_client_id and google_client_secret."
  type        = bool
  default     = false
  nullable    = false
}

variable "google_client_id" {
  description = "Client ID of the environment's Google OAuth client (Web application), from TF_VAR_google_client_id. Not a secret, but not committed either."
  type        = string
  default     = ""
  nullable    = false

  validation {
    condition     = !var.google_sign_in_enabled || can(regex("^[0-9]+-[a-z0-9]+\\.apps\\.googleusercontent\\.com$", var.google_client_id))
    error_message = "google_client_id must be a Google OAuth client ID (<number>-<id>.apps.googleusercontent.com) while google_sign_in_enabled is true."
  }
}

variable "google_client_secret" {
  description = "Client secret of the environment's Google OAuth client, from TF_VAR_google_client_secret. Kept in the environment's state (Cognito returns it when the provider is read), which only the owner and that environment's deploy roles can read."
  type        = string
  default     = ""
  nullable    = false
  sensitive   = true

  validation {
    condition     = !var.google_sign_in_enabled || can(regex("^[A-Za-z0-9_-]{16,}$", var.google_client_secret))
    error_message = "google_client_secret must be set (at least 16 letters, digits, underscores or hyphens) while google_sign_in_enabled is true."
  }
}

variable "apple_sign_in_enabled" {
  description = "Offer Continue with Apple in this environment. Needs apple_services_id, apple_team_id, apple_key_id and apple_private_key."
  type        = bool
  default     = false
  nullable    = false
}

variable "apple_services_id" {
  description = "Identifier of the environment's Sign in with Apple Services ID (the client ID Cognito sends to Apple), from TF_VAR_apple_services_id."
  type        = string
  default     = ""
  nullable    = false

  validation {
    condition     = !var.apple_sign_in_enabled || can(regex("^[A-Za-z0-9-]+(\\.[A-Za-z0-9-]+)+$", var.apple_services_id))
    error_message = "apple_services_id must be a reverse domain identifier such as com.example.signin while apple_sign_in_enabled is true."
  }
}

variable "apple_team_id" {
  description = "Apple Developer Team ID (10 characters), from TF_VAR_apple_team_id."
  type        = string
  default     = ""
  nullable    = false

  validation {
    condition     = !var.apple_sign_in_enabled || can(regex("^[A-Z0-9]{10}$", var.apple_team_id))
    error_message = "apple_team_id must be the 10 character Apple Developer Team ID while apple_sign_in_enabled is true."
  }
}

variable "apple_key_id" {
  description = "Key ID (10 characters) of the Sign in with Apple private key, from TF_VAR_apple_key_id."
  type        = string
  default     = ""
  nullable    = false

  validation {
    condition     = !var.apple_sign_in_enabled || can(regex("^[A-Z0-9]{10}$", var.apple_key_id))
    error_message = "apple_key_id must be the 10 character Key ID of the Sign in with Apple key while apple_sign_in_enabled is true."
  }
}

variable "apple_private_key" {
  description = "The Sign in with Apple private key (the whole .p8 file), from TF_VAR_apple_private_key. Cognito signs Apple's client secret with it. Kept in the environment's state, which only the owner and that environment's deploy roles can read."
  type        = string
  default     = ""
  nullable    = false
  sensitive   = true

  validation {
    condition     = !var.apple_sign_in_enabled || (strcontains(var.apple_private_key, "-----BEGIN PRIVATE KEY-----") && strcontains(var.apple_private_key, "-----END PRIVATE KEY-----"))
    error_message = "apple_private_key must be the contents of the .p8 key file (BEGIN PRIVATE KEY ... END PRIVATE KEY) while apple_sign_in_enabled is true."
  }
}

variable "social_sign_in_domain_prefix" {
  description = "Prefix of the Cognito domain for social sign-in (<prefix>.auth.<region>.amazoncognito.com). Defaults to <project>-<environment>-signin (infra/modules/names); set it only if that prefix is taken."
  type        = string
  default     = null
  nullable    = true

  validation {
    # Cognito: lower case letters, numbers and hyphens, not starting or ending
    # with a hyphen, and never the reserved words aws, amazon or cognito.
    condition     = var.social_sign_in_domain_prefix == null || (can(regex("^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$", coalesce(var.social_sign_in_domain_prefix, "x"))) && !can(regex("aws|amazon|cognito", coalesce(var.social_sign_in_domain_prefix, "x"))))
    error_message = "social_sign_in_domain_prefix must be 1 to 63 lower case letters, numbers or hyphens, not starting or ending with a hyphen, without aws, amazon or cognito."
  }
}

variable "social_sign_in_local_callback" {
  description = "Also allow the local dev server (the http://localhost origins in site_origins) as a sign-in and sign-out redirect. On in dev only, so a production sign-in can never be redirected to a local port."
  type        = bool
  default     = false
  nullable    = false
}
