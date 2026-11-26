resource "aws_dynamodb_table" "main" {
  #checkov:skip=CKV_AWS_119:Encrypted with the AWS managed KMS key (aws/dynamodb). A customer managed key adds a fixed monthly fee against a 10 USD budget and no control this single-account app needs.
  name                        = local.names.table
  billing_mode                = "PAY_PER_REQUEST"
  hash_key                    = "pk"
  range_key                   = "sk"
  deletion_protection_enabled = true

  attribute {
    name = "pk"
    type = "S"
  }

  attribute {
    name = "sk"
    type = "S"
  }

  ttl {
    attribute_name = "expiresAt"
    enabled        = true
  }

  # Point in time recovery keeps every deleted or expired item restorable for
  # this many days. The privacy page says so with this number
  # (data-retention.json, checked by frontend/src/features/legal/retention.test.ts).
  point_in_time_recovery {
    enabled                 = true
    recovery_period_in_days = local.data_retention.backupDays
  }

  server_side_encryption {
    enabled = true
  }
}
