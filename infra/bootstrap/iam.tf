locals {
  p = local.partition
  r = var.region
  a = local.account_id

  state_objects_arn = "${aws_s3_bucket.state.arn}/${local.state_prefix}/*"
  state_lock_arn    = "${aws_s3_bucket.state.arn}/${local.state_prefix}/terraform.tfstate.tflock"

  function_role_arn = "arn:${local.p}:iam::${local.a}:role/${local.name}-*"

  stack_tags = {
    "aws:RequestTag/Project"     = var.project
    "aws:RequestTag/Environment" = var.environment
  }

  # ReadOnlyAccess lets Terraform refresh every resource type. These denies
  # keep the deploy roles away from application data and secrets; this
  # environment's state objects are the only S3 objects they may read.
  deny_data_reads_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "DenyApplicationDataAndSecrets"
        Effect = "Deny"
        Action = [
          "dynamodb:GetItem",
          "dynamodb:BatchGetItem",
          "dynamodb:Query",
          "dynamodb:Scan",
          "dynamodb:PartiQLSelect",
          "dynamodb:GetRecords",
          "s3:GetObject",
          "s3:GetObjectVersion",
          "logs:GetLogEvents",
          "logs:FilterLogEvents",
          "logs:StartQuery",
          "logs:StartLiveTail",
          "cognito-idp:ListUsers",
          "cognito-idp:ListUsersInGroup",
          "cognito-idp:AdminGetUser",
          "secretsmanager:GetSecretValue",
          "ssm:GetParameter",
          "ssm:GetParameters",
          "ssm:GetParametersByPath",
        ]
        NotResource = [local.state_objects_arn]
      },
    ]
  })

  # The deploy refuses to run if Bedrock model invocation logging is on
  # (docs/architecture.md, Security). The action has no resource-level
  # permissions.
  read_invocation_logging_statement = {
    Sid      = "ReadBedrockInvocationLoggingSetting"
    Effect   = "Allow"
    Action   = "bedrock:GetModelInvocationLoggingConfiguration"
    Resource = "*"
  }

  github_trust = {
    plan  = "repo:${var.github_repository}:ref:refs/heads/${var.github_deploy_branch}"
    apply = "repo:${var.github_repository}:environment:${var.github_environment}"
  }
}

# Every role the deploy role creates must carry this boundary, so the
# function role can never be granted more than the app needs, whatever its
# inline policy says.
resource "aws_iam_policy" "lambda_boundary" {
  #checkov:skip=CKV_AWS_355:The only "*" resource is polly:SynthesizeSpeech, restrictable only to lexicons and custom voices; the app uses a stock voice (enforced by tests/bootstrap.tftest.hcl).
  name        = "${local.name}-lambda-boundary"
  description = "Permissions boundary for ${local.name} function roles."

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "Logs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "arn:${local.p}:logs:${local.r}:${local.a}:log-group:/aws/lambda/${local.name}-*"
      },
      {
        Sid      = "Table"
        Effect   = "Allow"
        Action   = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"]
        Resource = "arn:${local.p}:dynamodb:${local.r}:${local.a}:table/${local.name}"
      },
      {
        Sid      = "AudioCache"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject"]
        Resource = "arn:${local.p}:s3:::${local.audio_bucket_name}/audio/*"
      },
      # Lets HeadObject on a missing cached clip return 404 instead of 403.
      {
        Sid       = "AudioCacheLookup"
        Effect    = "Allow"
        Action    = "s3:ListBucket"
        Resource  = "arn:${local.p}:s3:::${local.audio_bucket_name}"
        Condition = { StringLike = { "s3:prefix" = ["audio/*"] } }
      },
      {
        Sid    = "InvokeGlobalProfiles"
        Effect = "Allow"
        Action = "bedrock:InvokeModel"
        Resource = [
          "arn:${local.p}:bedrock:${local.r}:${local.a}:inference-profile/global.*",
          "arn:${local.p}:bedrock:${local.r}::foundation-model/*",
          "arn:${local.p}:bedrock:::foundation-model/*",
        ]
      },
      {
        Sid      = "ApplyGuardrail"
        Effect   = "Allow"
        Action   = "bedrock:ApplyGuardrail"
        Resource = "arn:${local.p}:bedrock:${local.r}:${local.a}:guardrail/*"
      },
      {
        Sid      = "SynthesizeSpeech"
        Effect   = "Allow"
        Action   = "polly:SynthesizeSpeech"
        Resource = "*"
      },
    ]
  })
}

resource "aws_iam_role" "plan" {
  name                 = "github-${local.name}-plan"
  description          = "Read-only Terraform plan from ${var.github_repository} on ${var.github_deploy_branch}."
  max_session_duration = 3600

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Principal = { Federated = aws_iam_openid_connect_provider.github.arn }
        Action    = "sts:AssumeRoleWithWebIdentity"
        Condition = {
          StringEquals = {
            "${local.github_oidc_host}:aud" = "sts.amazonaws.com"
            "${local.github_oidc_host}:sub" = local.github_trust.plan
          }
        }
      },
    ]
  })
}

resource "aws_iam_role" "apply" {
  name                 = "github-${local.name}-apply"
  description          = "Terraform apply from the ${var.github_environment} environment of ${var.github_repository}."
  max_session_duration = 3600

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Principal = { Federated = aws_iam_openid_connect_provider.github.arn }
        Action    = "sts:AssumeRoleWithWebIdentity"
        Condition = {
          StringEquals = {
            "${local.github_oidc_host}:aud" = "sts.amazonaws.com"
            "${local.github_oidc_host}:sub" = local.github_trust.apply
          }
        }
      },
    ]
  })
}

resource "aws_iam_role_policy_attachment" "plan_read_only" {
  role       = aws_iam_role.plan.name
  policy_arn = "arn:${local.p}:iam::aws:policy/ReadOnlyAccess"
}

resource "aws_iam_role_policy_attachment" "apply_read_only" {
  role       = aws_iam_role.apply.name
  policy_arn = "arn:${local.p}:iam::aws:policy/ReadOnlyAccess"
}

resource "aws_iam_role_policy" "deny_data_reads_plan" {
  name   = "deny-data-reads"
  role   = aws_iam_role.plan.id
  policy = local.deny_data_reads_policy
}

resource "aws_iam_role_policy" "deny_data_reads_apply" {
  name   = "deny-data-reads"
  role   = aws_iam_role.apply.id
  policy = local.deny_data_reads_policy
}

resource "aws_iam_role_policy" "plan" {
  name = "terraform-plan"
  role = aws_iam_role.plan.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ListState"
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = aws_s3_bucket.state.arn
      },
      {
        Sid      = "ReadState"
        Effect   = "Allow"
        Action   = "s3:GetObject"
        Resource = local.state_objects_arn
      },
      {
        Sid      = "LockState"
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:DeleteObject"]
        Resource = local.state_lock_arn
      },
      local.read_invocation_logging_statement,
    ]
  })
}

resource "aws_iam_role_policy" "apply" {
  name = "terraform-apply"
  role = aws_iam_role.apply.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ListState"
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = aws_s3_bucket.state.arn
      },
      {
        Sid      = "ReadWriteState"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
        Resource = local.state_objects_arn
      },
      local.read_invocation_logging_statement,
      {
        Sid    = "Table"
        Effect = "Allow"
        Action = [
          "dynamodb:CreateTable",
          "dynamodb:UpdateTable",
          "dynamodb:DeleteTable",
          "dynamodb:UpdateContinuousBackups",
          "dynamodb:UpdateTimeToLive",
          "dynamodb:TagResource",
          "dynamodb:UntagResource",
        ]
        Resource = "arn:${local.p}:dynamodb:${local.r}:${local.a}:table/${local.name}"
      },
      {
        Sid    = "AudioBucketConfiguration"
        Effect = "Allow"
        Action = [
          "s3:CreateBucket",
          "s3:DeleteBucket",
          "s3:PutBucketPolicy",
          "s3:DeleteBucketPolicy",
          "s3:PutBucketPublicAccessBlock",
          "s3:PutBucketOwnershipControls",
          "s3:PutEncryptionConfiguration",
          "s3:PutLifecycleConfiguration",
          "s3:PutBucketCORS",
          "s3:PutBucketTagging",
        ]
        Resource = "arn:${local.p}:s3:::${local.audio_bucket_name}"
      },
      {
        Sid    = "FunctionRoleWithBoundary"
        Effect = "Allow"
        Action = [
          "iam:CreateRole",
          "iam:PutRolePolicy",
          "iam:DeleteRolePolicy",
          "iam:PutRolePermissionsBoundary",
          "iam:UpdateAssumeRolePolicy",
        ]
        Resource  = local.function_role_arn
        Condition = { StringEquals = { "iam:PermissionsBoundary" = aws_iam_policy.lambda_boundary.arn } }
      },
      {
        Sid    = "FunctionRole"
        Effect = "Allow"
        Action = [
          "iam:DeleteRole",
          "iam:UpdateRole",
          "iam:UpdateRoleDescription",
          "iam:TagRole",
          "iam:UntagRole",
        ]
        Resource = local.function_role_arn
      },
      {
        Sid       = "PassFunctionRole"
        Effect    = "Allow"
        Action    = "iam:PassRole"
        Resource  = local.function_role_arn
        Condition = { StringEquals = { "iam:PassedToService" = "lambda.amazonaws.com" } }
      },
      {
        Sid       = "ApiGatewayServiceLinkedRole"
        Effect    = "Allow"
        Action    = "iam:CreateServiceLinkedRole"
        Resource  = "arn:${local.p}:iam::${local.a}:role/aws-service-role/ops.apigateway.amazonaws.com/*"
        Condition = { StringEquals = { "iam:AWSServiceName" = "ops.apigateway.amazonaws.com" } }
      },
      {
        Sid    = "Function"
        Effect = "Allow"
        Action = [
          "lambda:CreateFunction",
          "lambda:DeleteFunction",
          "lambda:UpdateFunctionCode",
          "lambda:UpdateFunctionConfiguration",
          "lambda:PutFunctionConcurrency",
          "lambda:DeleteFunctionConcurrency",
          "lambda:AddPermission",
          "lambda:RemovePermission",
          "lambda:TagResource",
          "lambda:UntagResource",
        ]
        Resource = "arn:${local.p}:lambda:${local.r}:${local.a}:function:${local.name}-*"
      },
      {
        Sid    = "LogGroups"
        Effect = "Allow"
        Action = [
          "logs:CreateLogGroup",
          "logs:DeleteLogGroup",
          "logs:PutRetentionPolicy",
          "logs:DeleteRetentionPolicy",
          "logs:TagResource",
          "logs:UntagResource",
          "logs:TagLogGroup",
          "logs:UntagLogGroup",
        ]
        Resource = [
          "arn:${local.p}:logs:${local.r}:${local.a}:log-group:/aws/lambda/${local.name}-*",
          "arn:${local.p}:logs:${local.r}:${local.a}:log-group:/aws/apigateway/${local.name}-*",
        ]
      },
      # Required to turn on HTTP API access logging; these actions have no
      # resource-level permissions.
      # https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-logging.html
      {
        Sid    = "ApiAccessLogDelivery"
        Effect = "Allow"
        Action = [
          "logs:CreateLogDelivery",
          "logs:GetLogDelivery",
          "logs:UpdateLogDelivery",
          "logs:DeleteLogDelivery",
          "logs:ListLogDeliveries",
          "logs:PutResourcePolicy",
          "logs:DescribeResourcePolicies",
          "logs:DescribeLogGroups",
        ]
        Resource = "*"
      },
      {
        Sid      = "HttpApi"
        Effect   = "Allow"
        Action   = ["apigateway:GET", "apigateway:POST", "apigateway:PUT", "apigateway:PATCH", "apigateway:DELETE"]
        Resource = [for path in ["/apis", "/apis/*", "/domainnames", "/domainnames/*", "/tags/*"] : "arn:${local.p}:apigateway:${local.r}::${path}"]
      },
      {
        Sid      = "RequestApiCertificate"
        Effect   = "Allow"
        Action   = "acm:RequestCertificate"
        Resource = "*"
        Condition = {
          "ForAllValues:StringEquals" = { "acm:DomainNames" = [local.api_domain_name] }
          StringEquals                = { "acm:ValidationMethod" = "DNS" }
        }
      },
      {
        Sid      = "ManageCertificates"
        Effect   = "Allow"
        Action   = ["acm:DeleteCertificate", "acm:AddTagsToCertificate", "acm:RemoveTagsFromCertificate"]
        Resource = "arn:${local.p}:acm:${local.r}:${local.a}:certificate/*"
      },
      {
        Sid      = "ApiDnsRecords"
        Effect   = "Allow"
        Action   = "route53:ChangeResourceRecordSets"
        Resource = data.aws_route53_zone.main.arn
        Condition = {
          "ForAllValues:StringLike" = {
            "route53:ChangeResourceRecordSetsNormalizedRecordNames" = [local.api_domain_name, "_*.${local.api_domain_name}"]
          }
        }
      },
      {
        Sid       = "CreateUserPool"
        Effect    = "Allow"
        Action    = ["cognito-idp:CreateUserPool", "cognito-idp:TagResource"]
        Resource  = "*"
        Condition = { StringEquals = local.stack_tags }
      },
      {
        Sid    = "ManageUserPool"
        Effect = "Allow"
        Action = [
          "cognito-idp:UpdateUserPool",
          "cognito-idp:DeleteUserPool",
          "cognito-idp:SetUserPoolMfaConfig",
          "cognito-idp:CreateUserPoolClient",
          "cognito-idp:UpdateUserPoolClient",
          "cognito-idp:DeleteUserPoolClient",
          "cognito-idp:TagResource",
          "cognito-idp:UntagResource",
        ]
        Resource = "arn:${local.p}:cognito-idp:${local.r}:${local.a}:userpool/*"
        Condition = { StringEquals = {
          "aws:ResourceTag/Project"     = var.project
          "aws:ResourceTag/Environment" = var.environment
        } }
      },
      {
        Sid       = "CreateGuardrail"
        Effect    = "Allow"
        Action    = ["bedrock:CreateGuardrail", "bedrock:TagResource"]
        Resource  = "*"
        Condition = { StringEquals = local.stack_tags }
      },
      {
        Sid    = "ManageGuardrail"
        Effect = "Allow"
        Action = [
          "bedrock:UpdateGuardrail",
          "bedrock:DeleteGuardrail",
          "bedrock:CreateGuardrailVersion",
          "bedrock:TagResource",
          "bedrock:UntagResource",
        ]
        Resource = "arn:${local.p}:bedrock:${local.r}:${local.a}:guardrail/*"
      },
      # The stack adopts the existing hosting app and only changes its
      # settings and tags. No CreateApp or DeleteApp: a plan that would
      # replace the app cannot be applied.
      {
        Sid      = "HostingAppSettings"
        Effect   = "Allow"
        Action   = ["amplify:UpdateApp", "amplify:TagResource", "amplify:UntagResource"]
        Resource = "arn:${local.p}:amplify:${local.r}:${local.a}:apps/${var.amplify_app_id}"
      },
      {
        Sid      = "Budget"
        Effect   = "Allow"
        Action   = ["budgets:ModifyBudget", "budgets:TagResource", "budgets:UntagResource"]
        Resource = "arn:${local.p}:budgets::${local.a}:budget/${local.name}-*"
      },
      {
        Sid    = "AlertsTopic"
        Effect = "Allow"
        Action = [
          "sns:CreateTopic",
          "sns:DeleteTopic",
          "sns:SetTopicAttributes",
          "sns:Subscribe",
          "sns:Unsubscribe",
          "sns:TagResource",
          "sns:UntagResource",
        ]
        Resource = "arn:${local.p}:sns:${local.r}:${local.a}:${local.name}-*"
      },
      {
        Sid      = "Alarms"
        Effect   = "Allow"
        Action   = ["cloudwatch:PutMetricAlarm", "cloudwatch:DeleteAlarms", "cloudwatch:TagResource", "cloudwatch:UntagResource"]
        Resource = "arn:${local.p}:cloudwatch:${local.r}:${local.a}:alarm:${local.name}-*"
      },
      {
        Sid      = "DenyBoundaryRemoval"
        Effect   = "Deny"
        Action   = "iam:DeleteRolePermissionsBoundary"
        Resource = "*"
      },
      {
        Sid      = "DenyBoundaryChanges"
        Effect   = "Deny"
        Action   = ["iam:CreatePolicyVersion", "iam:DeletePolicy", "iam:DeletePolicyVersion", "iam:SetDefaultPolicyVersion"]
        Resource = aws_iam_policy.lambda_boundary.arn
      },
    ]
  })
}
