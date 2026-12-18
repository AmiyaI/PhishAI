data "aws_caller_identity" "current" {}

data "aws_partition" "current" {}

data "aws_route53_zone" "main" {
  name         = var.domain_name
  private_zone = false
}

locals {
  account_id = data.aws_caller_identity.current.account_id
  partition  = data.aws_partition.current.partition

  # Every provisioned environment of the main stack (var.environments: dev,
  # and prod from its cutover) gets its own deploy roles and function
  # boundary here; the account level resources below (state bucket, OIDC
  # provider, budget) exist once.
  environments = {
    for e, cfg in jsondecode(file("${path.module}/../environments.json")).environments : e => cfg
    if contains(var.environments, e)
  }

  github_oidc_host = "token.actions.githubusercontent.com"
  github_oidc_provider_arn = (
    var.github_oidc_provider == "create"
    ? aws_iam_openid_connect_provider.github[0].arn
    : data.aws_iam_openid_connect_provider.github[0].arn
  )
}

# The names and ARNs each environment's stack creates (the same module the
# stack uses), so each environment's roles are granted exactly those.
module "names" {
  source   = "../modules/names"
  for_each = local.environments

  project        = var.project
  environment    = each.key
  region         = var.region
  account_id     = local.account_id
  partition      = local.partition
  domain_name    = var.domain_name
  amplify_app_id = var.amplify_app_id
  model_id       = var.model_id
}

# Terraform state for every root except this one's first apply. Each
# environment's state is under its own prefix (<project>/<environment>/) and
# its roles can read and write only that prefix.
resource "aws_s3_bucket" "state" {
  #checkov:skip=CKV_AWS_18:Access logging would need a second bucket; state access is limited to two OIDC roles and the owner, and CloudTrail records the API calls.
  #checkov:skip=CKV_AWS_144:Cross-region replication is not needed; versioning protects against bad writes and the stack can be re-imported.
  #checkov:skip=CKV_AWS_145:SSE-S3 is used. SSE-KMS would add KMS grants to every deploy role for no extra control in a single account.
  #checkov:skip=CKV2_AWS_62:Nothing consumes object events from the state bucket.
  bucket = "${var.project}-tfstate-${local.account_id}"

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_ownership_controls" "state" {
  bucket = aws_s3_bucket.state.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "state" {
  bucket = aws_s3_bucket.state.id

  # Versioning must be on before noncurrent version rules apply.
  depends_on = [aws_s3_bucket_versioning.state]

  rule {
    id     = "expire-old-state-versions"
    status = "Enabled"

    filter {}

    noncurrent_version_expiration {
      noncurrent_days           = 90
      newer_noncurrent_versions = 10
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

resource "aws_s3_bucket_policy" "state" {
  bucket     = aws_s3_bucket.state.id
  depends_on = [aws_s3_bucket_public_access_block.state]

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "DenyInsecureTransport"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:*"
        Resource  = [aws_s3_bucket.state.arn, "${aws_s3_bucket.state.arn}/*"]
        Condition = { Bool = { "aws:SecureTransport" = "false" } }
      },
    ]
  })
}

# Lets the log delivery service write each environment's HTTP API access
# logs to that environment's own log group. AWS creates this policy itself
# at the first stage update when the caller holds logs:PutResourcePolicy
# (https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/AWS-logs-infrastructure-CWL.html);
# that action cannot be scoped to a resource and a resource policy is account
# wide, so no deploy role holds it and the owner creates the policy here,
# in the documented shape, naming only the environment's access log group.
# One account level policy per environment (CloudWatch Logs allows 10 per
# Region).
resource "aws_cloudwatch_log_resource_policy" "api_access_log_delivery" {
  for_each = local.environments

  policy_name = "${module.names[each.key].name}-api-access-log-delivery"
  policy_document = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "AWSLogDeliveryWrite20150319"
        Effect    = "Allow"
        Principal = { Service = ["delivery.logs.amazonaws.com"] }
        Action    = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource  = [module.names[each.key].arns.api_access_log_streams]
        Condition = {
          StringEquals = { "aws:SourceAccount" = [local.account_id] }
          ArnLike      = { "aws:SourceArn" = ["arn:${local.partition}:logs:${var.region}:${local.account_id}:*"] }
        }
      },
    ]
  })
}

# GitHub's OIDC provider. AWS registers a provider URL once per account
# (CreateOpenIDConnectProvider), so in an account where another project
# already registered it bootstrap only reads it (var.github_oidc_provider =
# "existing", decided by the runbook before the first apply): it never
# creates, imports, changes or deletes a provider it does not own.
# AWS validates GitHub's certificate chain itself, so no thumbprint is pinned.
resource "aws_iam_openid_connect_provider" "github" {
  count = var.github_oidc_provider == "create" ? 1 : 0

  url            = "https://${local.github_oidc_host}"
  client_id_list = ["sts.amazonaws.com"]

  # Every deploy role trusts it; switching to "existing" after bootstrap
  # created it would destroy it, so such a plan fails instead.
  lifecycle {
    prevent_destroy = true
  }
}

moved {
  from = aws_iam_openid_connect_provider.github
  to   = aws_iam_openid_connect_provider.github[0]
}

data "aws_iam_openid_connect_provider" "github" {
  count = var.github_oidc_provider == "existing" ? 1 : 0

  url = "https://${local.github_oidc_host}"

  lifecycle {
    postcondition {
      condition     = contains(self.client_id_list, "sts.amazonaws.com")
      error_message = "The account's existing GitHub OIDC provider does not list the sts.amazonaws.com audience, so it would reject every deploy token. Bootstrap does not change a provider it does not own; ask its owner to add the audience."
    }
  }
}

# One account wide budget, whatever the number of environments. Account wide
# on purpose: Bedrock and Polly on-demand calls carry no resource tags, so a
# tag-filtered budget would miss the main spend (and reports zero until cost
# allocation tags are activated). It also counts other projects in the
# account. An alert, not a cap: the cap is each environment's global quotas
# (docs/architecture.md, Cost controls). No deploy role may change it.
resource "aws_budgets_budget" "monthly" {
  name         = "${var.project}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  dynamic "notification" {
    for_each = {
      actual_50      = { type = "ACTUAL", threshold = 50 }
      actual_80      = { type = "ACTUAL", threshold = 80 }
      actual_100     = { type = "ACTUAL", threshold = 100 }
      forecasted_100 = { type = "FORECASTED", threshold = 100 }
    }

    content {
      comparison_operator        = "GREATER_THAN"
      notification_type          = notification.value.type
      threshold                  = notification.value.threshold
      threshold_type             = "PERCENTAGE"
      subscriber_email_addresses = [var.alert_email]
    }
  }
}
