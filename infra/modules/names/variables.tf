variable "project" {
  description = "Project name; every resource name starts with <project>-<environment>."
  type        = string
}

variable "environment" {
  description = "Environment name: a key of infra/environments.json."
  type        = string

  validation {
    condition     = contains(keys(jsondecode(file("${path.module}/../../environments.json")).environments), var.environment)
    error_message = "environment must be one of the environments in infra/environments.json."
  }

  # The state prefix is <project>/<environment>/ and bootstrap's own state is
  # <project>/bootstrap/terraform.tfstate, so an environment of that name
  # would get read and write access to bootstrap's state.
  validation {
    condition     = var.environment != "bootstrap"
    error_message = "bootstrap is reserved: its state prefix is infra/bootstrap's own state."
  }
}

variable "region" {
  description = "AWS Region of the environment's regional resources."
  type        = string
}

variable "account_id" {
  description = "AWS account id the environment is deployed in."
  type        = string
}

variable "partition" {
  description = "AWS partition (aws, aws-us-gov, aws-cn)."
  type        = string
}

variable "domain_name" {
  description = "Apex domain of the existing public hosted zone."
  type        = string
}

variable "amplify_app_id" {
  description = "Id of the one Amplify Hosting app every environment's site branch belongs to."
  type        = string
}

# The function's model is part of the environment's identity for IAM: the
# stack's function role and bootstrap's function boundary both name exactly
# this model's ARNs (arns.model_invoke), so a push cannot point the function
# at another model without the owner re-applying bootstrap.
variable "model_id" {
  description = "Bedrock global cross-Region inference profile id the environment's function invokes (global.<provider>.<model>)."
  type        = string

  validation {
    condition     = can(regex("^global\\.[a-z0-9-]+\\.[a-z0-9.:-]+$", var.model_id))
    error_message = "model_id must be a global inference profile id (global.<provider>.<model>), without wildcards."
  }
}
