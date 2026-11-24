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
