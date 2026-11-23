variable "project" {
  description = "Project name. Must match the main stack."
  type        = string
  default     = "phishai"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,20}$", var.project))
    error_message = "project must be 2 to 21 lowercase letters, digits or hyphens, starting with a letter."
  }
}

variable "environment" {
  description = "Environment the deploy roles manage. Must match the main stack."
  type        = string
  default     = "prod"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,10}$", var.environment))
    error_message = "environment must be 2 to 11 lowercase letters, digits or hyphens, starting with a letter."
  }
}

variable "region" {
  description = "AWS region of the state bucket and the main stack."
  type        = string
  default     = "us-east-1"

  validation {
    condition     = can(regex("^[a-z]{2}(-[a-z]+)+-[0-9]$", var.region))
    error_message = "region must be an AWS region name such as us-east-1."
  }
}

variable "domain_name" {
  description = "Apex domain of the existing public hosted zone. The apply role may only change api.<domain_name> records in it."
  type        = string
  default     = "phishai.co"

  validation {
    condition     = can(regex("^([a-z0-9-]+\\.)+[a-z]{2,}$", var.domain_name))
    error_message = "domain_name must be a lowercase DNS name without a trailing dot."
  }
}

variable "github_repository" {
  description = "GitHub repository (owner/name) whose workflows may assume the deploy roles."
  type        = string

  validation {
    condition     = can(regex("^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$", var.github_repository))
    error_message = "github_repository must be owner/name."
  }
}

variable "github_deploy_branch" {
  description = "Branch whose workflow runs may assume the plan role."
  type        = string
  default     = "main"

  validation {
    condition     = can(regex("^[A-Za-z0-9._/-]+$", var.github_deploy_branch)) && !strcontains(var.github_deploy_branch, "*")
    error_message = "github_deploy_branch must be a single branch name without wildcards."
  }
}

variable "github_environment" {
  description = "GitHub environment whose jobs may assume the apply role."
  type        = string
  default     = "production"

  validation {
    condition     = can(regex("^[A-Za-z0-9._-]+$", var.github_environment))
    error_message = "github_environment must be a single environment name without wildcards."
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
  description = "Path of the workflow whose jobs may assume the deploy roles, relative to the repository root."
  type        = string
  default     = ".github/workflows/deploy.yml"

  validation {
    condition     = can(regex("^\\.github/workflows/[A-Za-z0-9._-]+\\.ya?ml$", var.github_deploy_workflow))
    error_message = "github_deploy_workflow must be a file under .github/workflows/."
  }
}

variable "amplify_app_id" {
  description = "Id of the existing Amplify Hosting app the stack adopts (account specific, so no default). The apply role may update only this app. Must match the main stack's amplify_app_id (the AMPLIFY_APP_ID repository variable)."
  type        = string

  validation {
    condition     = can(regex("^d[a-z0-9]{1,20}$", var.amplify_app_id))
    error_message = "amplify_app_id must be an Amplify app id (d followed by lowercase letters and digits)."
  }
}

variable "amplify_branch_name" {
  description = "Branch of the hosting app that serves the site. The apply role may update only this branch and start its builds. Must match the main stack's amplify_branch_name."
  type        = string
  default     = "main"

  validation {
    condition     = can(regex("^[A-Za-z0-9._/-]{1,255}$", var.amplify_branch_name))
    error_message = "amplify_branch_name must be a single branch name (letters, digits, ., _, / and -), no wildcards."
  }
}

# Cognito, Bedrock and ACM authorize tag-on-create through their TagResource
# actions, so a role that may create tagged resources may also put the stack's
# tags on another application's resource. Tags therefore cannot mark what the
# apply role owns. These resources have random ids, so the owner creates them
# with the first apply of the stack and then passes the stack's
# apply_role_scope output here; the apply role may change exactly these.
variable "stack_resources" {
  description = "The main stack's apply_role_scope output. null until the owner's first apply of the stack: the apply role then has no permission on user pools, guardrails, HTTP APIs or certificates."
  type = object({
    user_pool_id          = string
    guardrail_id          = string
    http_api_id           = string
    api_certificate_arn   = string
    guardrail_profile_arn = string
  })
  default  = null
  nullable = true

  validation {
    condition = var.stack_resources == null || alltrue([
      can(regex("^[a-z]{2}(-[a-z]+)+-[0-9]_[A-Za-z0-9]+$", var.stack_resources.user_pool_id)),
      can(regex("^[a-z0-9]{1,64}$", var.stack_resources.guardrail_id)),
      can(regex("^[a-z0-9]{1,64}$", var.stack_resources.http_api_id)),
      can(regex("^arn:[a-z-]+:acm:[a-z0-9-]+:[0-9]{12}:certificate/[0-9a-f-]{36}$", var.stack_resources.api_certificate_arn)),
      can(regex("^arn:[a-z-]+:bedrock:[a-z0-9-]+:[0-9]{12}:guardrail-profile/[a-z]+(-[a-z]+)?\\.guardrail\\.v[0-9]+:[0-9]+$", var.stack_resources.guardrail_profile_arn)),
    ])
    error_message = "stack_resources must be the main stack's apply_role_scope output: exact ids and a certificate ARN, no wildcards."
  }
}
