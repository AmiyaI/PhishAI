locals {
  p = local.partition
  r = var.region
  a = local.account_id

  state_objects_arn = "${aws_s3_bucket.state.arn}/${local.state_prefix}/*"
  state_lock_arn    = "${aws_s3_bucket.state.arn}/${local.state_prefix}/terraform.tfstate.tflock"

  function_role_arn = "arn:${local.p}:iam::${local.a}:role/${local.name}-*"

  # ReadOnlyAccess lets Terraform refresh every resource type, in every
  # service, in an account other projects share. These denies, attached to
  # both deploy roles (the plan role runs with no approval gate), keep them
  # to what the stack needs:
  # - no service the stack is not built from (ReadOnlyAccess also reads
  #   queues, streams, task definitions, build projects, instance user data
  #   and more);
  # - no application data or secrets anywhere; this environment's state
  #   objects are the only S3 objects they may read;
  # - no configuration that carries other workloads' secrets, code or
  #   personal data (function environment variables and code, hosting app
  #   and branch environment variables and basic auth, app client and
  #   identity provider secrets, API key values, subscriber addresses), except
  #   on this stack's own resources, which Terraform must refresh.
  # Each list is pinned by tests/bootstrap.tftest.hcl.
  deploy_services = [
    "acm", "amplify", "apigateway", "bedrock", "budgets", "cloudwatch", "cognito-idp",
    "dynamodb", "iam", "lambda", "logs", "route53", "s3", "sns", "sts",
  ]

  stack_function_arn = "arn:${local.p}:lambda:${local.r}:${local.a}:function:${local.name}-*"
  site_app_arn       = "arn:${local.p}:amplify:${local.r}:${local.a}:apps/${var.amplify_app_id}"
  site_branch_arn    = "${local.site_app_arn}/branches/${var.amplify_branch_name}"
  stack_topic_arn    = "arn:${local.p}:sns:${local.r}:${local.a}:${local.name}-*"

  # Until the owner's first apply there is no user pool to exempt (variable
  # stack_resources), so app client secrets are denied on every pool.
  user_pool_secret_reads = ["cognito-idp:DescribeUserPoolClient", "cognito-idp:DescribeIdentityProvider"]
  deny_user_pool_secrets = concat(
    [for s in [{
      Sid      = "DenyUserPoolSecrets"
      Effect   = "Deny"
      Action   = local.user_pool_secret_reads
      Resource = "*"
    }] : s if var.stack_resources == null],
    [for s in [{
      Sid         = "DenyOtherUserPoolSecrets"
      Effect      = "Deny"
      Action      = local.user_pool_secret_reads
      NotResource = ["arn:${local.p}:cognito-idp:${local.r}:${local.a}:userpool/${try(var.stack_resources.user_pool_id, "")}"]
    }] : s if var.stack_resources != null],
  )

  deny_data_reads_policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat([
      {
        Sid       = "DenyServicesOutsideTheStack"
        Effect    = "Deny"
        NotAction = [for service in local.deploy_services : "${service}:*"]
        Resource  = "*"
      },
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
          "s3:GetObject*",
          "logs:GetLogEvents",
          "logs:FilterLogEvents",
          "logs:StartQuery",
          "logs:GetQueryResults",
          "logs:GetLogRecord",
          "logs:StartLiveTail",
          "cognito-idp:ListUsers",
          "cognito-idp:ListUsersInGroup",
          "cognito-idp:AdminGet*",
          "cognito-idp:AdminList*",
          # Also outside deploy_services; denied by name as well so adding
          # either service later cannot expose them.
          "secretsmanager:GetSecretValue",
          "secretsmanager:BatchGetSecretValue",
          "ssm:GetParameter",
          "ssm:GetParameters",
          "ssm:GetParametersByPath",
          "ssm:GetParameterHistory",
        ]
        NotResource = [local.state_objects_arn]
      },
      {
        Sid    = "DenyOtherFunctionsConfigurationAndCode"
        Effect = "Deny"
        Action = [
          "lambda:GetFunction",
          "lambda:GetFunctionConfiguration",
          "lambda:ListFunctions",
          "lambda:ListVersionsByFunction",
          "lambda:GetLayerVersion",
        ]
        NotResource = [local.stack_function_arn]
      },
      {
        Sid    = "DenyOtherHostingAppsConfiguration"
        Effect = "Deny"
        Action = [
          "amplify:GetApp",
          "amplify:ListApps",
          "amplify:GetBranch",
          "amplify:ListBranches",
          "amplify:GetBackendEnvironment",
          "amplify:ListBackendEnvironments",
          "amplify:GetJob",
          "amplify:ListJobs",
          "amplify:ListArtifacts",
        ]
        NotResource = [local.site_app_arn, "${local.site_app_arn}/*"]
      },
      {
        Sid    = "DenyApiKeyValues"
        Effect = "Deny"
        Action = "apigateway:GET"
        Resource = [for path in ["/apikeys", "/apikeys/*", "/usageplans/*/keys", "/usageplans/*/keys/*"] :
        "arn:${local.p}:apigateway:*::${path}"]
      },
      {
        Sid         = "DenyOtherSubscriptions"
        Effect      = "Deny"
        Action      = ["sns:GetSubscriptionAttributes", "sns:ListSubscriptions", "sns:ListSubscriptionsByTopic"]
        NotResource = [local.stack_topic_arn]
      },
    ], local.deny_user_pool_secrets)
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
      {
        Sid      = "HostingRelease"
        Effect   = "Allow"
        Action   = "amplify:StartJob"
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
      # Routes, integrations, the stage and the authorizer live under the
      # API's path; the mapping lives under the domain's. Tag requests name
      # the tagged resource's ARN, URL encoded, after /tags/.
      {
        Sid    = "HttpApi"
        Effect = "Allow"
        Action = ["apigateway:GET", "apigateway:POST", "apigateway:PUT", "apigateway:PATCH", "apigateway:DELETE"]
        Resource = [for path in [
          "/apis/${var.stack_resources.http_api_id}",
          "/apis/${var.stack_resources.http_api_id}/*",
          "/domainnames/${local.api_domain_name}",
          "/domainnames/${local.api_domain_name}/*",
          "/tags/*apis*${var.stack_resources.http_api_id}*",
          "/tags/*domainnames*${local.api_domain_name}",
        ] : "arn:${local.p}:apigateway:${local.r}::${path}"]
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
