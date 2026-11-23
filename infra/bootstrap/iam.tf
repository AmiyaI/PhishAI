locals {
  p = local.partition
  r = var.region
  a = local.account_id

  state_objects_arn = "${aws_s3_bucket.state.arn}/${local.state_prefix}/*"
  state_lock_arn    = "${aws_s3_bucket.state.arn}/${local.state_prefix}/terraform.tfstate.tflock"

  function_role_arn = "arn:${local.p}:iam::${local.a}:role/${local.name}-*"

  # What Terraform reads to refresh the stack (infra/*.tf), as exact actions
  # on the stack's own resources. Both deploy roles read through this
  # (aws_iam_policy.read_stack) and nothing else: no AWS managed read policy,
  # which in an account other projects share would read every service and,
  # through data plane reads such as bedrock:Retrieve, other workloads' data. The plan role runs with
  # no approval gate, and a data source plus an output in a merged change
  # would print whatever it can read into the public deploy log.
  #
  # The actions are the ones the AWS provider (v6.73, .terraform.lock.hcl)
  # calls to read each resource type and data source in infra/*.tf, mapped
  # to IAM actions and resource types with the Service Authorization
  # Reference. Four reads have no resource-level permissions and are granted
  # on "*": bedrock:GetModelInvocationLoggingConfiguration (the deploy's
  # logging guard), iam:ListPolicies (data.aws_iam_policy by name; returns
  # policy names and ARNs, never documents), logs:DescribeLogGroups (log
  # group names and settings, never events) and route53:ListHostedZones
  # (data.aws_route53_zone by name; zone names). A resource type added to
  # the stack needs its reads added here, or the plan fails with
  # AccessDenied. Pinned by tests/bootstrap.tftest.hcl.
  stack_table_arn    = "arn:${local.p}:dynamodb:${local.r}:${local.a}:table/${local.name}"
  audio_bucket_arn   = "arn:${local.p}:s3:::${local.audio_bucket_name}"
  stack_function_arn = "arn:${local.p}:lambda:${local.r}:${local.a}:function:${local.name}-*"
  stack_log_group_arns = [
    "arn:${local.p}:logs:${local.r}:${local.a}:log-group:/aws/lambda/${local.name}-*",
    "arn:${local.p}:logs:${local.r}:${local.a}:log-group:/aws/apigateway/${local.name}-*",
  ]
  stack_topic_arn  = "arn:${local.p}:sns:${local.r}:${local.a}:${local.name}-*"
  stack_alarm_arn  = "arn:${local.p}:cloudwatch:${local.r}:${local.a}:alarm:${local.name}-*"
  stack_budget_arn = "arn:${local.p}:budgets::${local.a}:budget/${local.name}-*"
  site_app_arn     = "arn:${local.p}:amplify:${local.r}:${local.a}:apps/${var.amplify_app_id}"
  site_branch_arn  = "${local.site_app_arn}/branches/${var.amplify_branch_name}"

  read_stack_statements = [
    {
      Sid    = "ReadTable"
      Effect = "Allow"
      # No GetItem, Query or Scan: the table's items are never read.
      Action   = ["dynamodb:DescribeTable", "dynamodb:DescribeContinuousBackups", "dynamodb:DescribeTimeToLive", "dynamodb:ListTagsOfResource"]
      Resource = local.stack_table_arn
    },
    {
      Sid    = "ReadAudioBucketConfiguration"
      Effect = "Allow"
      # Bucket configuration only (HeadBucket is s3:ListBucket). The bucket
      # ARN, not its objects, so no object can be read.
      Action = [
        "s3:ListBucket",
        "s3:GetBucketLocation",
        "s3:GetBucketPolicy",
        "s3:GetBucketAcl",
        "s3:GetBucketCORS",
        "s3:GetBucketWebsite",
        "s3:GetBucketVersioning",
        "s3:GetAccelerateConfiguration",
        "s3:GetBucketRequestPayment",
        "s3:GetBucketLogging",
        "s3:GetLifecycleConfiguration",
        "s3:GetReplicationConfiguration",
        "s3:GetEncryptionConfiguration",
        "s3:GetBucketObjectLockConfiguration",
        "s3:GetBucketPublicAccessBlock",
        "s3:GetBucketOwnershipControls",
        "s3:GetBucketTagging",
        "s3:ListTagsForResource",
      ]
      Resource = local.audio_bucket_arn
    },
    {
      Sid    = "ReadFunction"
      Effect = "Allow"
      Action = [
        "lambda:GetFunction",
        "lambda:GetFunctionConfiguration",
        "lambda:GetFunctionCodeSigningConfig",
        "lambda:GetFunctionConcurrency",
        "lambda:GetPolicy",
        "lambda:ListVersionsByFunction",
        "lambda:ListTags",
      ]
      # Also matches the qualified ARNs (versions and aliases).
      Resource = local.stack_function_arn
    },
    {
      Sid      = "ReadFunctionRole"
      Effect   = "Allow"
      Action   = ["iam:GetRole", "iam:GetRolePolicy", "iam:ListRolePolicies", "iam:ListAttachedRolePolicies", "iam:ListRoleTags"]
      Resource = local.function_role_arn
    },
    {
      Sid      = "ReadFunctionBoundary"
      Effect   = "Allow"
      Action   = ["iam:GetPolicy", "iam:GetPolicyVersion", "iam:ListPolicyVersions", "iam:ListPolicyTags"]
      Resource = aws_iam_policy.lambda_boundary.arn
    },
    {
      Sid      = "ReadLogGroups"
      Effect   = "Allow"
      Action   = ["logs:DescribeMetricFilters", "logs:ListTagsForResource", "logs:ListTagsLogGroup"]
      Resource = local.stack_log_group_arns
    },
    {
      Sid      = "ReadAlarms"
      Effect   = "Allow"
      Action   = ["cloudwatch:DescribeAlarms", "cloudwatch:ListTagsForResource"]
      Resource = local.stack_alarm_arn
    },
    {
      Sid      = "ReadAlertsTopic"
      Effect   = "Allow"
      Action   = ["sns:GetTopicAttributes", "sns:GetSubscriptionAttributes", "sns:ListSubscriptionsByTopic", "sns:ListTagsForResource"]
      Resource = local.stack_topic_arn
    },
    {
      Sid      = "ReadBudget"
      Effect   = "Allow"
      Action   = ["budgets:ViewBudget", "budgets:ListTagsForResource"]
      Resource = local.stack_budget_arn
    },
    {
      Sid      = "ReadHostedZone"
      Effect   = "Allow"
      Action   = ["route53:GetHostedZone", "route53:ListResourceRecordSets", "route53:ListTagsForResource"]
      Resource = data.aws_route53_zone.main.arn
    },
    {
      Sid      = "ReadHostingApp"
      Effect   = "Allow"
      Action   = ["amplify:GetApp", "amplify:GetBranch", "amplify:ListTagsForResource"]
      Resource = [local.site_app_arn, local.site_branch_arn]
    },
    {
      Sid    = "ReadUnscopableMetadata"
      Effect = "Allow"
      Action = [
        "bedrock:GetModelInvocationLoggingConfiguration",
        "iam:ListPolicies",
        "logs:DescribeLogGroups",
        "route53:ListHostedZones",
      ]
      Resource = "*"
    },
  ]

  # The resources with random ids (variable stack_resources); before the
  # owner's first apply there is nothing to read, and a plan fails closed.
  pinned = var.stack_resources == null ? {
    user_pool_id = "", guardrail_id = "", http_api_id = "", api_certificate_arn = "", guardrail_profile_arn = ""
  } : var.stack_resources
  read_pinned_statements = [for s in [
    {
      Sid      = "ReadUserPool"
      Effect   = "Allow"
      Action   = ["cognito-idp:DescribeUserPool", "cognito-idp:GetUserPoolMfaConfig", "cognito-idp:DescribeUserPoolClient", "cognito-idp:ListTagsForResource"]
      Resource = "arn:${local.p}:cognito-idp:${local.r}:${local.a}:userpool/${local.pinned.user_pool_id}"
    },
    # A guardrail with a cross-Region guardrail profile is viewed with the
    # action granted on the profile too (guardrail-profiles-permissions).
    {
      Sid    = "ReadGuardrail"
      Effect = "Allow"
      Action = ["bedrock:GetGuardrail", "bedrock:ListTagsForResource"]
      Resource = [
        "arn:${local.p}:bedrock:${local.r}:${local.a}:guardrail/${local.pinned.guardrail_id}",
        "arn:${local.p}:bedrock:${local.r}:${local.a}:guardrail/${local.pinned.guardrail_id}:*",
        local.pinned.guardrail_profile_arn,
      ]
    },
    {
      Sid      = "ReadHttpApi"
      Effect   = "Allow"
      Action   = "apigateway:GET"
      Resource = [for path in local.http_api_paths : "arn:${local.p}:apigateway:${local.r}::${path}"]
    },
    {
      Sid      = "ReadApiCertificate"
      Effect   = "Allow"
      Action   = ["acm:DescribeCertificate", "acm:ListTagsForCertificate"]
      Resource = local.pinned.api_certificate_arn
    },
  ] : s if var.stack_resources != null]

  # Routes, integrations, the stage and the authorizer live under the API's
  # path; the mapping lives under the domain's. Tag requests name the tagged
  # resource's ARN, URL encoded, after /tags/.
  http_api_paths = [
    "/apis/${local.pinned.http_api_id}",
    "/apis/${local.pinned.http_api_id}/*",
    "/domainnames/${local.api_domain_name}",
    "/domainnames/${local.api_domain_name}/*",
    "/tags/*apis*${local.pinned.http_api_id}*",
    "/tags/*domainnames*${local.api_domain_name}",
  ]

  read_stack_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = concat(local.read_stack_statements, local.read_pinned_statements)
  })

  # A second line behind the allowlist: if a broader policy is ever attached
  # to a deploy role, it still cannot read application data, secrets or code.
  # Terraform reads none of these, except this environment's state objects
  # and the stack's own function (GetFunction returns its configuration and a
  # code location).
  data_plane_reads = [
    "s3:GetObject*",
    "dynamodb:GetItem",
    "dynamodb:BatchGetItem",
    "dynamodb:Query",
    "dynamodb:Scan",
    "dynamodb:PartiQLSelect",
    "dynamodb:GetRecords",
    "dynamodb:GetShardIterator",
    "secretsmanager:GetSecretValue",
    "secretsmanager:BatchGetSecretValue",
    "ssm:GetParameter",
    "ssm:GetParameters",
    "ssm:GetParametersByPath",
    "ssm:GetParameterHistory",
    "kms:Decrypt",
    "kms:ReEncrypt*",
    "kms:GenerateDataKey*",
    "bedrock:Invoke*",
    "bedrock:Retrieve*",
    "bedrock:ApplyGuardrail",
    "bedrock:GetAsyncInvoke",
    "polly:SynthesizeSpeech",
    "lambda:InvokeFunction",
    "lambda:InvokeFunctionUrl",
    "lambda:GetLayerVersion",
    "logs:GetLogEvents",
    "logs:FilterLogEvents",
    "logs:StartQuery",
    "logs:GetQueryResults",
    "logs:GetLogRecord",
    "logs:StartLiveTail",
    "logs:Unmask",
    "cognito-idp:ListUsers",
    "cognito-idp:ListUsersInGroup",
    "cognito-idp:AdminGet*",
    "cognito-idp:AdminList*",
    "sqs:ReceiveMessage",
    "kinesis:GetRecords",
    "athena:GetQueryResults",
  ]
  deny_data_plane_reads_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "DenyDataPlaneReads"
        Effect   = "Deny"
        Action   = [for a in local.data_plane_reads : a if a != "s3:GetObject*"]
        Resource = "*"
      },
      {
        Sid         = "DenyObjectReadsOutsideState"
        Effect      = "Deny"
        Action      = "s3:GetObject*"
        NotResource = local.state_objects_arn
      },
      {
        Sid         = "DenyOtherFunctionsCode"
        Effect      = "Deny"
        Action      = "lambda:GetFunction"
        NotResource = local.stack_function_arn
      },
    ]
  })

  # AWS evaluates only the aud and sub claims of a GitHub token, so the
  # repository's subject claim template (set once by the owner, see
  # README.md) puts the repository id and the running workflow into sub.
  # Both roles then require the deploy workflow as committed on the deploy
  # branch, whatever the environment's branch rules say.
  # The workflow is identified by workflow_ref, which GitHub defines for
  # every job as "The ref path to the workflow" (owner/repo/<path>@<ref>).
  # Not job_workflow_ref: GitHub documents it only "For jobs using a reusable
  # workflow", and deploy.yml runs its jobs itself.
  # https://docs.github.com/en/actions/reference/security/oidc
  github_subject_claim_keys = ["repo", "repository_id", "context", "workflow_ref"]
  github_subject_prefix     = "repo:${var.github_repository}:repository_id:${var.github_repository_id}"
  github_workflow_ref       = "workflow_ref:${var.github_repository}/${var.github_deploy_workflow}@refs/heads/${var.github_deploy_branch}"
  github_trust = {
    plan  = "${local.github_subject_prefix}:ref:refs/heads/${var.github_deploy_branch}:${local.github_workflow_ref}"
    apply = "${local.github_subject_prefix}:environment:${var.github_environment}:${local.github_workflow_ref}"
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
      # No s3:prefix condition: HeadObject's context has no prefix, so such a
      # condition never matches (see infra/iam.tf).
      {
        Sid      = "AudioCacheLookup"
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = "arn:${local.p}:s3:::${local.audio_bucket_name}"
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
      # The guardrail is on the Standard tier and is applied through a
      # cross-Region guardrail profile, which needs the profile in each of its
      # destination Regions (infra/iam.tf names them exactly).
      {
        Sid    = "ApplyGuardrail"
        Effect = "Allow"
        Action = "bedrock:ApplyGuardrail"
        Resource = [
          "arn:${local.p}:bedrock:${local.r}:${local.a}:guardrail/*",
          "arn:${local.p}:bedrock:*:${local.a}:guardrail-profile/*",
        ]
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

# A managed policy, not inline: IAM caps a role's inline policies at 10,240
# characters in total and the apply role's own policy is about half of that.
resource "aws_iam_policy" "read_stack" {
  name        = "github-${local.name}-read-stack"
  description = "What Terraform reads to refresh the ${local.name} stack, on its own resources only."
  policy      = local.read_stack_policy
}

resource "aws_iam_role_policy_attachment" "read_stack_plan" {
  role       = aws_iam_role.plan.name
  policy_arn = aws_iam_policy.read_stack.arn
}

resource "aws_iam_role_policy_attachment" "read_stack_apply" {
  role       = aws_iam_role.apply.name
  policy_arn = aws_iam_policy.read_stack.arn
}

resource "aws_iam_role_policy" "deny_data_reads_plan" {
  name   = "deny-data-reads"
  role   = aws_iam_role.plan.id
  policy = local.deny_data_plane_reads_policy
}

resource "aws_iam_role_policy" "deny_data_reads_apply" {
  name   = "deny-data-reads"
  role   = aws_iam_role.apply.id
  policy = local.deny_data_plane_reads_policy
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
        Resource = local.stack_function_arn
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
          # The upstream model failure count (infra/monitoring.tf).
          "logs:PutMetricFilter",
          "logs:DeleteMetricFilter",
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
      # The HTTP API, its custom domain, its certificate, the user pool and
      # the guardrail are granted by aws_iam_policy.apply_stack_resources,
      # pinned to their ids.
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
      # Terraform waits for a record change to become INSYNC.
      {
        Sid      = "ApiDnsChangeStatus"
        Effect   = "Allow"
        Action   = "route53:GetChange"
        Resource = "arn:${local.p}:route53:::change/*"
      },
      # The stack adopts the existing hosting app and only changes its
      # settings and tags. No CreateApp or DeleteApp: a plan that would
      # replace the app cannot be applied.
      {
        Sid      = "HostingAppSettings"
        Effect   = "Allow"
        Action   = ["amplify:UpdateApp", "amplify:TagResource", "amplify:UntagResource"]
        Resource = local.site_app_arn
      },
      # The site branch is adopted the same way (no CreateBranch or
      # DeleteBranch). Amplify does not build it on push; the deploy builds
      # the applied commit once the apply has succeeded (infra/hosting.tf).
      {
        Sid      = "HostingBranchSettings"
        Effect   = "Allow"
        Action   = ["amplify:UpdateBranch", "amplify:TagResource", "amplify:UntagResource"]
        Resource = local.site_branch_arn
      },
      # The deploy starts the site build and polls it until it publishes.
      {
        Sid      = "HostingRelease"
        Effect   = "Allow"
        Action   = ["amplify:StartJob", "amplify:GetJob"]
        Resource = "${local.site_branch_arn}/jobs/*"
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

# The stack's resources whose ARNs carry random ids. They are created by the
# owner's first apply (owner credentials) and the apply role may then change
# exactly these, never another application's pool, guardrail, API, domain or
# certificate. Ownership is not inferred from tags: tag-on-create is
# authorized through TagResource, so any role that can create tagged
# resources can also tag someone else's. Creating or deleting any of these
# (including replacing the certificate) is an owner action.
resource "aws_iam_policy" "apply_stack_resources" {
  count = var.stack_resources == null ? 0 : 1

  name        = "github-${local.name}-apply-stack-resources"
  description = "Changes the ${local.name} stack's user pool, guardrail, HTTP API, API domain and certificate, by id."

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "UserPool"
        Effect = "Allow"
        Action = [
          "cognito-idp:UpdateUserPool",
          "cognito-idp:SetUserPoolMfaConfig",
          "cognito-idp:CreateUserPoolClient",
          "cognito-idp:UpdateUserPoolClient",
          "cognito-idp:DeleteUserPoolClient",
          "cognito-idp:TagResource",
          "cognito-idp:UntagResource",
        ]
        Resource = "arn:${local.p}:cognito-idp:${local.r}:${local.a}:userpool/${var.stack_resources.user_pool_id}"
      },
      # A guardrail with a cross-Region guardrail profile (Standard tier) is
      # managed with the same actions granted on the profile as well.
      # https://docs.aws.amazon.com/bedrock/latest/userguide/guardrail-profiles-permissions.html
      {
        Sid    = "Guardrail"
        Effect = "Allow"
        Action = [
          "bedrock:UpdateGuardrail",
          "bedrock:CreateGuardrailVersion",
          # Removes the superseded published version when the definition changes.
          "bedrock:DeleteGuardrail",
          "bedrock:TagResource",
          "bedrock:UntagResource",
        ]
        Resource = [
          "arn:${local.p}:bedrock:${local.r}:${local.a}:guardrail/${var.stack_resources.guardrail_id}",
          "arn:${local.p}:bedrock:${local.r}:${local.a}:guardrail/${var.stack_resources.guardrail_id}:*",
          var.stack_resources.guardrail_profile_arn,
        ]
      },
      # The API's and its domain's paths (local.http_api_paths).
      {
        Sid      = "HttpApi"
        Effect   = "Allow"
        Action   = ["apigateway:GET", "apigateway:POST", "apigateway:PUT", "apigateway:PATCH", "apigateway:DELETE"]
        Resource = [for path in local.http_api_paths : "arn:${local.p}:apigateway:${local.r}::${path}"]
      },
      {
        Sid      = "ApiCertificate"
        Effect   = "Allow"
        Action   = ["acm:AddTagsToCertificate", "acm:RemoveTagsFromCertificate"]
        Resource = var.stack_resources.api_certificate_arn
      },
    ]
  })
}

resource "aws_iam_role_policy_attachment" "apply_stack_resources" {
  count = var.stack_resources == null ? 0 : 1

  role       = aws_iam_role.apply.name
  policy_arn = aws_iam_policy.apply_stack_resources[0].arn
}

# The deploy roles hold exactly the policies above. Any other managed or
# inline policy found on them (an AWS managed read policy attached by hand,
# for example) is removed on the next bootstrap apply, so their reads stay
# the allowlist in local.read_stack_statements.
resource "aws_iam_role_policy_attachments_exclusive" "plan" {
  role_name   = aws_iam_role.plan.name
  policy_arns = [aws_iam_role_policy_attachment.read_stack_plan.policy_arn]
}

resource "aws_iam_role_policy_attachments_exclusive" "apply" {
  role_name   = aws_iam_role.apply.name
  policy_arns = concat([aws_iam_role_policy_attachment.read_stack_apply.policy_arn], aws_iam_role_policy_attachment.apply_stack_resources[*].policy_arn)
}

resource "aws_iam_role_policies_exclusive" "plan" {
  role_name    = aws_iam_role.plan.name
  policy_names = [aws_iam_role_policy.plan.name, aws_iam_role_policy.deny_data_reads_plan.name]
}

resource "aws_iam_role_policies_exclusive" "apply" {
  role_name    = aws_iam_role.apply.name
  policy_names = [aws_iam_role_policy.apply.name, aws_iam_role_policy.deny_data_reads_apply.name]
}
