variable "project" {
  description = "Project name. Must match the main stack."
  type        = string
  default     = "phishai"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,20}$", var.project))
    error_message = "project must be 2 to 21 lowercase letters, digits or hyphens, starting with a letter."
  }
}

variable "region" {
  description = "AWS region of the state bucket and of every environment of the main stack."
  type        = string
  default     = "us-east-1"

  validation {
    condition     = can(regex("^[a-z]{2}(-[a-z]+)+-[0-9]$", var.region))
    error_message = "region must be an AWS region name such as us-east-1."
  }
}

variable "domain_name" {
  description = "Apex domain of the existing public hosted zone. Each environment's apply role may only change its own API host's records in it (infra/environments.json, apiHost)."
  type        = string
  default     = "phishai.co"

  validation {
    condition     = can(regex("^([a-z0-9-]+\\.)+[a-z]{2,}$", var.domain_name))
    error_message = "domain_name must be a lowercase DNS name without a trailing dot."
  }
}

variable "github_repository" {
  description = "GitHub repository (owner/name) whose deploy workflow may assume the deploy roles."
  type        = string

  validation {
    condition     = can(regex("^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$", var.github_repository))
    error_message = "github_repository must be owner/name."
  }
}

variable "github_repository_id" {
  description = "Numeric id of github_repository (gh api repos/<owner>/<name> --jq .id). Pinned in the trust policies so a renamed, transferred or re-created repository of the same name cannot assume the roles."
  type        = number

  validation {
    condition     = var.github_repository_id >= 1 && floor(var.github_repository_id) == var.github_repository_id
    error_message = "github_repository_id must be a positive whole number."
  }
}

variable "github_deploy_workflow" {
  description = "Path of the workflow whose jobs may assume the deploy roles, relative to the repository root. Each environment's roles trust it only as committed on that environment's git branch (infra/environments.json, gitBranch)."
  type        = string
  default     = ".github/workflows/deploy.yml"

  validation {
    condition     = can(regex("^\\.github/workflows/[A-Za-z0-9._-]+\\.ya?ml$", var.github_deploy_workflow))
    error_message = "github_deploy_workflow must be a file under .github/workflows/."
  }
}

variable "amplify_app_id" {
  description = "Id of the existing Amplify Hosting app every environment's site branch belongs to (account specific, so no default). Each apply role may update only its environment's branch of this app, and only the environment that owns the app's settings (manageHostingApp) may update the app. Must match the main stack's amplify_app_id (the AMPLIFY_APP_ID repository variable)."
  type        = string

  validation {
    condition     = can(regex("^d[a-z0-9]{1,20}$", var.amplify_app_id))
    error_message = "amplify_app_id must be an Amplify app id (d followed by lowercase letters and digits)."
  }
}

variable "github_oidc_provider" {
  description = "Whether bootstrap creates the account's GitHub OIDC provider (create) or uses the one another project already registered (existing; read only, never changed). The runbook decides before the first apply (infra/README.md, step github-oidc-provider); the choice is kept in the git-ignored github-oidc-provider.auto.tfvars.json."
  type        = string
  default     = "create"
  nullable    = false

  validation {
    condition     = contains(["create", "existing"], var.github_oidc_provider)
    error_message = "github_oidc_provider must be create or existing."
  }
}

# Which environments exist in the account at all. An environment that is not
# listed has no deploy role, no read policy and no function boundary, so no
# workflow can deploy it, not even one that names its predictable role ARN,
# and nothing GitHub creates on first use (an environment of that name
# without reviewers) can reach AWS. prod was added at its cutover (step 2),
# after the production GitHub environment existed with required reviewers
# (infra/README.md, First deploy of prod). An environment that is listed but
# not yet pinned (variable stack_resources) has an apply role with no
# permission on any user pool, guardrail, HTTP API or certificate.
variable "environments" {
  description = "Environments of infra/environments.json that bootstrap provisions deploy roles, policies, a function boundary and an API access log delivery policy for: dev and prod. Applying a narrower list removes the roles of the environment left out, so never do that in an account where prod is live."
  type        = set(string)
  default     = ["dev", "prod"]
  nullable    = false

  validation {
    condition     = length(var.environments) > 0 && alltrue([for e in var.environments : contains(keys(jsondecode(file("${path.module}/../environments.json")).environments), e)])
    error_message = "environments must name at least one environment, each a key of infra/environments.json."
  }
}

# The one model every environment's function may invoke. The stack's
# model_id (infra/variables.tf) must be the same value: the function role
# names it and this boundary admits nothing else, so a different model fails
# closed (AccessDenied on the first model call) until the owner re-applies
# bootstrap. .github/scripts/test_environments.py keeps the two defaults
# equal and the committed environment files from overriding either.
variable "model_id" {
  description = "Bedrock global cross-Region inference profile id the function boundary admits; must equal the stack's model_id."
  type        = string
  default     = "global.anthropic.claude-haiku-4-5-20251001-v1:0"

  validation {
    condition     = can(regex("^global\\.[a-z0-9-]+\\.[a-z0-9.:-]+$", var.model_id))
    error_message = "model_id must be a global inference profile id (global.<provider>.<model>), without wildcards."
  }
}

# Account level, so once here rather than once per environment.
variable "alert_email" {
  description = "Email address the account budget notifies. Required; supply it with TF_VAR_alert_email and never commit it."
  type        = string
  sensitive   = true

  validation {
    condition     = can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", var.alert_email))
    error_message = "alert_email must be an email address."
  }
}

variable "monthly_budget_usd" {
  description = "Monthly AWS cost budget for the whole account, in US dollars (every environment and any other project in it). Alerts at 50, 80 and 100 percent actual and 100 percent forecast."
  type        = number
  default     = 10

  validation {
    condition     = var.monthly_budget_usd > 0
    error_message = "monthly_budget_usd must be greater than 0."
  }
}

# Cognito, Bedrock and ACM authorize tag-on-create through their TagResource
# actions, so a role that may create tagged resources may also put the stack's
# tags on another application's resource. Tags therefore cannot mark what an
# apply role owns. These resources have random ids, so the owner creates them
# with the first apply of each environment and then passes that environment's
# apply_role_scope output here, under the environment's name; its apply role
# may change exactly these.
variable "stack_resources" {
  description = "Per provisioned environment (a member of var.environments), the main stack's apply_role_scope output. An environment without an entry has not been applied yet: its apply role has no permission on user pools, guardrails, HTTP APIs or certificates."
  type = map(object({
    user_pool_id          = string
    guardrail_id          = string
    http_api_id           = string
    api_certificate_arn   = string
    guardrail_profile_arn = string
  }))
  default  = {}
  nullable = false

  validation {
    condition = alltrue([
      for environment, r in var.stack_resources : alltrue([
        contains(var.environments, environment),
        can(regex("^[a-z]{2}(-[a-z]+)+-[0-9]_[A-Za-z0-9]+$", r.user_pool_id)),
        can(regex("^[a-z0-9]{1,64}$", r.guardrail_id)),
        can(regex("^[a-z0-9]{1,64}$", r.http_api_id)),
        can(regex("^arn:[a-z-]+:acm:[a-z0-9-]+:[0-9]{12}:certificate/[0-9a-f-]{36}$", r.api_certificate_arn)),
        can(regex("^arn:[a-z-]+:bedrock:[a-z0-9-]+:[0-9]{12}:guardrail-profile/[a-z]+(-[a-z]+)?\\.guardrail\\.v[0-9]+:[0-9]+$", r.guardrail_profile_arn)),
      ])
    ])
    error_message = "stack_resources must map provisioned environments (var.environments) to that environment's apply_role_scope output: exact ids and a certificate ARN, no wildcards."
  }

  # One environment's scope pasted under another's name would let that
  # environment's apply role change the first one's resources.
  validation {
    condition = alltrue([
      for attribute in ["user_pool_id", "guardrail_id", "http_api_id", "api_certificate_arn"] :
      length(distinct([for r in values(var.stack_resources) : r[attribute]])) == length(var.stack_resources)
    ])
    error_message = "stack_resources must name different resources for each environment; environments never share a user pool, guardrail, HTTP API or certificate."
  }
}
