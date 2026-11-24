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

  point_in_time_recovery {
    enabled = true
  }

  server_side_encryption {
    enabled = true
  }
}
