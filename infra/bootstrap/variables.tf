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

variable "amplify_app_id" {
  description = "Id of the existing Amplify Hosting app the stack adopts. The apply role may update only this app. Must match the main stack."
  type        = string
  default     = "d1imywqnzklbx7"

  validation {
    condition     = can(regex("^d[a-z0-9]{1,20}$", var.amplify_app_id))
    error_message = "amplify_app_id must be an Amplify app id such as d1imywqnzklbx7."
  }
}
