resource "aws_iam_role" "lambda" {
  name                 = local.names.function_role
  description          = "Execution role for the ${local.name} API function."
  permissions_boundary = data.aws_iam_policy.lambda_boundary.arn

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Principal = { Service = "lambda.amazonaws.com" }
        Action    = "sts:AssumeRole"
        Condition = {
          StringEquals = { "aws:SourceAccount" = local.account_id }
        }
      },
    ]
  })
}

resource "aws_iam_role_policy" "lambda" {
  #checkov:skip=CKV_AWS_355:The only "*" resource is polly:SynthesizeSpeech, restrictable only to lexicons and custom voices. The app uses a stock voice and no lexicon, so no narrower ARN can match (enforced by tests/security.tftest.hcl).
  name = local.names.function_policy
  role = aws_iam_role.lambda.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "WriteOwnLogs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.lambda.arn}:log-stream:*"
      },
      {
        Sid    = "TableItems"
        Effect = "Allow"
        # Item reads, conditional puts (also inside TransactWriteItems, which
        # is authorized per item action) and atomic quota counter updates.
        Action   = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"]
        Resource = aws_dynamodb_table.main.arn
      },
      {
        Sid      = "AudioCache"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject"]
        Resource = "${aws_s3_bucket.audio.arn}/audio/*"
      },
      # Pooled clips: one per shared practice item, kept as long as the item.
      {
        Sid      = "PoolAudio"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject"]
        Resource = "${aws_s3_bucket.audio.arn}/pool-audio/*"
      },
      # The backend checks the cache with HeadObject and treats only 404 as
      # "not cached". S3 answers 404 for a missing key only when the caller
      # may list the bucket (403 otherwise). That check is evaluated with the
      # HeadObject request's context, which has no s3:prefix key, so an
      # s3:prefix condition here would never match and every miss would read
      # as 403. The grant is on this one bucket, which holds only audio/ and
      # pool-audio/.
      # https://docs.aws.amazon.com/AmazonS3/latest/API/API_HeadObject.html
      {
        Sid      = "AudioCacheLookup"
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = aws_s3_bucket.audio.arn
      },
      # Global cross-Region inference needs three grants: the inference profile
      # in the requesting region, the foundation model in that region, and the
      # region-less foundation model ARN that the service evaluates (with
      # aws:RequestedRegion "unspecified") when it routes to other regions.
      # https://docs.aws.amazon.com/bedrock/latest/userguide/global-cross-region-inference.html
      {
        Sid       = "InvokeGlobalInferenceProfile"
        Effect    = "Allow"
        Action    = "bedrock:InvokeModel"
        Resource  = local.inference_profile_arn
        Condition = { StringEquals = { "aws:RequestedRegion" = var.region } }
      },
      {
        Sid      = "InvokeInRegionFoundationModel"
        Effect   = "Allow"
        Action   = "bedrock:InvokeModel"
        Resource = local.model_invoke_arns.regional_foundation_model
        Condition = { StringEquals = {
          "aws:RequestedRegion"         = var.region
          "bedrock:InferenceProfileArn" = local.inference_profile_arn
        } }
      },
      {
        Sid      = "InvokeGlobalFoundationModel"
        Effect   = "Allow"
        Action   = "bedrock:InvokeModel"
        Resource = local.model_invoke_arns.region_less_foundation_model
        Condition = { StringEquals = {
          "aws:RequestedRegion"         = "unspecified"
          "bedrock:InferenceProfileArn" = local.inference_profile_arn
        } }
      },
      # A Standard tier guardrail is applied through its cross-Region guardrail
      # profile, which needs the profile in every destination Region.
      # https://docs.aws.amazon.com/bedrock/latest/userguide/guardrail-profiles-permissions.html
      {
        Sid      = "ApplyGuardrail"
        Effect   = "Allow"
        Action   = "bedrock:ApplyGuardrail"
        Resource = concat([aws_bedrock_guardrail.main.guardrail_arn], local.guardrail_profile_destination_arns)
      },
      # SynthesizeSpeech supports resource-level permissions only for lexicons
      # and custom voices (account resources). A stock voice with no lexicon
      # puts no resource in the request, so "*" is the only value that matches.
      # https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonpolly.html
      {
        Sid      = "SynthesizeSpeech"
        Effect   = "Allow"
        Action   = "polly:SynthesizeSpeech"
        Resource = "*"
      },
    ]
  })
}
