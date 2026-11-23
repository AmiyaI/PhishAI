# Cache of synthesized speech. Every object can be regenerated from the
# scenario transcript, so objects expire and the bucket is not versioned.
resource "aws_s3_bucket" "audio" {
  #checkov:skip=CKV_AWS_18:Server access logging would need a second bucket for a private cache whose reads all go through presigned URLs issued by the API, which is already access logged.
  #checkov:skip=CKV_AWS_21:Versioning is pointless for a cache of regenerable objects that expire after 30 days.
  #checkov:skip=CKV_AWS_144:Cross-region replication is pointless for a cache of regenerable objects.
  #checkov:skip=CKV_AWS_145:SSE-S3 is used. SSE-KMS would add KMS charges and a kms:Decrypt grant to every presigned read for no added control in a single account.
  #checkov:skip=CKV2_AWS_62:Nothing consumes object events from this cache.
  bucket = "${local.name}-audio-${local.account_id}"
}

resource "aws_s3_bucket_ownership_controls" "audio" {
  bucket = aws_s3_bucket.audio.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_public_access_block" "audio" {
  bucket                  = aws_s3_bucket.audio.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "audio" {
  bucket = aws_s3_bucket.audio.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "audio" {
  bucket = aws_s3_bucket.audio.id

  rule {
    id     = "expire-audio"
    status = "Enabled"

    filter {
      prefix = "audio/"
    }

    expiration {
      days = 30
    }
  }

  rule {
    id     = "abort-incomplete-uploads"
    status = "Enabled"

    filter {}

    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

resource "aws_s3_bucket_cors_configuration" "audio" {
  bucket = aws_s3_bucket.audio.id

  cors_rule {
    allowed_methods = ["GET"]
    allowed_origins = var.site_origins
    max_age_seconds = 3600
  }
}

resource "aws_s3_bucket_policy" "audio" {
  bucket = aws_s3_bucket.audio.id

  # Applied after the public access block so the policy is never evaluated on
  # a bucket that still accepts public policies.
  depends_on = [aws_s3_bucket_public_access_block.audio]

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "DenyInsecureTransport"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:*"
        Resource  = [aws_s3_bucket.audio.arn, "${aws_s3_bucket.audio.arn}/*"]
        Condition = { Bool = { "aws:SecureTransport" = "false" } }
      },
    ]
  })
}
