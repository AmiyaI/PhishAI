variable "project" {
  description = "Project name. Prefixes every resource name together with the environment."
  type        = string
  default     = "phishai"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,20}$", var.project))
    error_message = "project must be 2 to 21 lowercase letters, digits or hyphens, starting with a letter."
  }
}

variable "environment" {
  description = "Deployment environment name, for example prod."
  type        = string
  default     = "prod"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,10}$", var.environment))
    error_message = "environment must be 2 to 11 lowercase letters, digits or hyphens, starting with a letter."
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
  description = "Apex domain of the existing public Route 53 hosted zone. The API is served at api.<domain_name>."
  type        = string
  default     = "phishai.co"

  validation {
    condition     = can(regex("^([a-z0-9-]+\\.)+[a-z]{2,}$", var.domain_name))
    error_message = "domain_name must be a lowercase DNS name without a trailing dot."
  }
}

variable "site_origins" {
  description = "Browser origins allowed by CORS on the API and the audio bucket."
  type        = list(string)
  default     = ["https://phishai.co", "https://www.phishai.co", "http://localhost:5173"]

  validation {
    condition     = length(var.site_origins) > 0 && alltrue([for o in var.site_origins : can(regex("^https?://[a-z0-9.-]+(:[0-9]{1,5})?$", o))])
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
  description = "Reserved concurrent executions for the API function. Bounds request rate and cost."
  type        = number
  default     = 5

  validation {
    condition     = var.lambda_reserved_concurrency >= 1 && floor(var.lambda_reserved_concurrency) == var.lambda_reserved_concurrency
    error_message = "lambda_reserved_concurrency must be a whole number of at least 1. Unreserved (-1) and zero are not allowed."
  }
}

variable "model_id" {
  description = "Bedrock global cross-Region inference profile id used for every model call."
  type        = string
  default     = "global.anthropic.claude-haiku-5-5"

  validation {
    condition     = can(regex("^global\\.[a-z0-9-]+\\.[a-z0-9.:-]+$", var.model_id))
    error_message = "model_id must be a global inference profile id (global.<provider>.<model>). The IAM policy is written for the global profile shape."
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

variable "user_daily_quota" {
  description = "Paid calls (model or speech) allowed per learner per UTC day."
  type        = number
  default     = 30

  validation {
    condition     = var.user_daily_quota >= 1 && floor(var.user_daily_quota) == var.user_daily_quota
    error_message = "user_daily_quota must be a whole number of at least 1."
  }
}

variable "global_daily_quota" {
  description = "Paid calls (model or speech) allowed across all learners per UTC day. The ceiling on Bedrock and Polly spend, since new accounts do not raise it."
  type        = number
  default     = 100

  validation {
    condition     = floor(var.global_daily_quota) == var.global_daily_quota && var.global_daily_quota >= var.user_daily_quota
    error_message = "global_daily_quota must be a whole number no smaller than user_daily_quota."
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

variable "monthly_budget_usd" {
  description = "Monthly AWS cost budget in US dollars. Alerts at 50, 80 and 100 percent actual and 100 percent forecast."
  type        = number
  default     = 10

  validation {
    condition     = var.monthly_budget_usd > 0
    error_message = "monthly_budget_usd must be greater than 0."
  }
}

variable "alert_email" {
  description = "Email address for budget and alarm notifications. Required; supply it at plan time and never commit it."
  type        = string
  sensitive   = true

  validation {
    condition     = can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", var.alert_email))
    error_message = "alert_email must be an email address."
  }
}
