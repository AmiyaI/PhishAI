locals {
  p = local.partition
  r = var.region
  a = local.account_id

  # Per environment: its exact names and ARNs (infra/modules/names). Every
  # grant below names these and nothing broader, so one environment's roles
  # can never touch another environment's resources, nor the legacy
  # phishai-dev-* resources still in the account (infra/README.md).
  envs = {
    for e, cfg in local.environments : e => {
      settings          = cfg
      arns              = module.names[e].arns
      api_domain_name   = module.names[e].api_domain_name
      state_objects_arn = "${aws_s3_bucket.state.arn}/${module.names[e].state_prefix}/*"
      state_lock_arn    = "${aws_s3_bucket.state.arn}/${module.names[e].state_key}.tflock"
      # The topic and its subscriptions (topic ARN plus ":<id>").
      topic_arns = [module.names[e].arns.alerts_topic, "${module.names[e].arns.alerts_topic}:*"]
      # The EventBridge rules the stack owns (infra/scheduler.tf).
      scheduled_rule_arns = [module.names[e].arns.pool_filler_rule, module.names[e].arns.health_canary_rule]
      # Only the environment that owns the app level settings
      # (manageHostingApp, prod) may read or update the app itself.
      hosting_read_arns = cfg.manageHostingApp ? [module.names[e].arns.amplify_app, module.names[e].arns.amplify_branch] : [module.names[e].arns.amplify_branch]
    }
  }

  # The resources with random ids (variable stack_resources); before the
  # owner's first apply of an environment there is nothing to read, and its
  # plans fail closed.
  pinned = {
    for e in keys(local.environments) : e => lookup(var.stack_resources, e, {
      user_pool_id = "", guardrail_id = "", http_api_id = "", api_certificate_arn = "", guardrail_profile_arn = ""
    })
  }
  is_pinned = { for e in keys(local.environments) : e => contains(keys(var.stack_resources), e) }

  # Routes, integrations, the stage and the authorizer live under the API's
  # path; the mapping lives under the domain's. Tag requests name the tagged
  # resource's ARN, URL encoded, after /tags/.
  http_api_arns = {
    for e, v in local.envs : e => [
      for path in [
        "/apis/${local.pinned[e].http_api_id}",
        "/apis/${local.pinned[e].http_api_id}/*",
        "/domainnames/${v.api_domain_name}",
        "/domainnames/${v.api_domain_name}/*",
        "/tags/*apis*${local.pinned[e].http_api_id}*",
        "/tags/*domainnames*${v.api_domain_name}",
      ] : "arn:${local.p}:apigateway:${local.r}::${path}"
    ]
  }

  # What Terraform reads to refresh an environment of the stack (infra/*.tf),
  # as exact actions on that environment's own resources. Both deploy roles
  # of the environment read through this (aws_iam_policy.read_stack) and
  # nothing else: no AWS managed read policy, which in an account other
  # projects share would read every service and, through data plane reads
  # such as bedrock:Retrieve, other workloads' data. The plan role runs with
  # no approval gate, and a data source plus an output in a merged change
  # would print whatever it can read into the public deploy log.
  #
  # The actions are the ones the AWS provider (v6.73, .terraform.lock.hcl)
  # calls to read each resource type and data source in infra/*.tf, mapped
  # to IAM actions and resource types with the Service Authorization
  # Reference. Five reads have no resource-level permissions and are granted
  # on "*": bedrock:GetModelInvocationLoggingConfiguration (the deploy's
  # logging guard), iam:ListPolicies (data.aws_iam_policy by name; returns
  # policy names and ARNs, never documents), logs:DescribeLogGroups (log
  # group names and settings, never events) and route53:ListHostedZones
  # (data.aws_route53_zone by name; zone names), and, once the environment
  # is pinned, cognito-idp:DescribeUserPoolDomain (the social sign-in domain,
  # infra/cognito.tf; a domain's pool id and hosting, never users). A
  # resource type added to
  # the stack needs its reads added here, or the plan fails with
  # AccessDenied. Pinned by tests/bootstrap.tftest.hcl.
  read_stack_policies = {
    for e, v in local.envs : e => jsonencode({
      Version = "2012-10-17"
      Statement = concat([
        {
          Sid    = "ReadTable"
          Effect = "Allow"
          # No GetItem, Query or Scan: the table's items are never read.
          Action   = ["dynamodb:DescribeTable", "dynamodb:DescribeContinuousBackups", "dynamodb:DescribeTimeToLive", "dynamodb:ListTagsOfResource"]
          Resource = v.arns.table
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
          Resource = v.arns.audio_bucket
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
            "lambda:GetFunctionEventInvokeConfig",
            "lambda:ListVersionsByFunction",
            "lambda:ListTags",
          ]
          # The function and its qualified ARNs (versions and aliases).
          Resource = v.arns.functions
        },
        {
          Sid      = "ReadFunctionRole"
          Effect   = "Allow"
          Action   = ["iam:GetRole", "iam:GetRolePolicy", "iam:ListRolePolicies", "iam:ListAttachedRolePolicies", "iam:ListRoleTags"]
          Resource = [v.arns.function_role, v.arns.signin_link_role]
        },
        {
          Sid      = "ReadFunctionBoundary"
          Effect   = "Allow"
          Action   = ["iam:GetPolicy", "iam:GetPolicyVersion", "iam:ListPolicyVersions", "iam:ListPolicyTags"]
          Resource = [v.arns.lambda_boundary_policy, v.arns.signin_link_boundary_policy]
        },
        {
          Sid      = "ReadLogGroups"
          Effect   = "Allow"
          Action   = ["logs:DescribeMetricFilters", "logs:ListTagsForResource", "logs:ListTagsLogGroup"]
          Resource = concat(v.arns.log_groups, v.arns.signin_link_log_groups)
        },
        {
          Sid      = "ReadAlarms"
          Effect   = "Allow"
          Action   = ["cloudwatch:DescribeAlarms", "cloudwatch:ListTagsForResource"]
          Resource = v.arns.alarms
        },
        {
          # The pool filler and the health canary (infra/scheduler.tf).
          Sid      = "ReadScheduledRules"
          Effect   = "Allow"
          Action   = ["events:DescribeRule", "events:ListTargetsByRule", "events:ListTagsForResource"]
          Resource = v.scheduled_rule_arns
        },
        {
          Sid      = "ReadAlertsTopic"
          Effect   = "Allow"
          Action   = ["sns:GetTopicAttributes", "sns:GetSubscriptionAttributes", "sns:ListSubscriptionsByTopic", "sns:ListTagsForResource"]
          Resource = v.topic_arns
        },
        {
          Sid      = "ReadHostedZone"
          Effect   = "Allow"
          Action   = ["route53:GetHostedZone", "route53:ListResourceRecordSets", "route53:ListTagsForResource"]
          Resource = data.aws_route53_zone.main.arn
        },
        {
          Sid      = "ReadHostingBranch"
          Effect   = "Allow"
          Action   = ["amplify:GetApp", "amplify:GetBranch", "amplify:ListTagsForResource"]
          Resource = v.hosting_read_arns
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
        ], [for s in [
          {
            Sid    = "ReadUserPool"
            Effect = "Allow"
            # DescribeIdentityProvider returns the provider's client secret or
            # private key, which the state holds anyway (infra/README.md,
            # Social sign-in).
            Action   = ["cognito-idp:DescribeUserPool", "cognito-idp:GetUserPoolMfaConfig", "cognito-idp:DescribeUserPoolClient", "cognito-idp:DescribeIdentityProvider", "cognito-idp:ListTagsForResource"]
            Resource = ["arn:${local.p}:cognito-idp:${local.r}:${local.a}:userpool/${local.pinned[e].user_pool_id}"]
          },
          # Takes the domain name, not the pool: no resource-level permissions.
          {
            Sid      = "ReadUserPoolDomain"
            Effect   = "Allow"
            Action   = ["cognito-idp:DescribeUserPoolDomain"]
            Resource = "*"
          },
          # A guardrail with a cross-Region guardrail profile is viewed with the
          # action granted on the profile too (guardrail-profiles-permissions).
          {
            Sid    = "ReadGuardrail"
            Effect = "Allow"
            Action = ["bedrock:GetGuardrail", "bedrock:ListTagsForResource"]
            Resource = [
              "arn:${local.p}:bedrock:${local.r}:${local.a}:guardrail/${local.pinned[e].guardrail_id}",
              "arn:${local.p}:bedrock:${local.r}:${local.a}:guardrail/${local.pinned[e].guardrail_id}:*",
              local.pinned[e].guardrail_profile_arn,
            ]
          },
          {
            Sid      = "ReadHttpApi"
            Effect   = "Allow"
            Action   = ["apigateway:GET"]
            Resource = local.http_api_arns[e]
          },
          {
            Sid      = "ReadApiCertificate"
            Effect   = "Allow"
            Action   = ["acm:DescribeCertificate", "acm:ListTagsForCertificate"]
            Resource = [local.pinned[e].api_certificate_arn]
          },
      ] : s if local.is_pinned[e]])
    })
  }

  # A second line behind the allowlist: if a broader policy is ever attached
  # to a deploy role, it still cannot read application data, secrets or code.
  # Terraform calls none of these itself, except on the environment's own
  # state objects and its own function (GetFunction returns its configuration
  # and a code location). The KMS key actions are not in this list: they are
  # denied below (function_environment_key_actions) everywhere except where
  # Lambda performs them for the role on this environment's own function.
  #
  # A deny here also applies inside any service call that performs the action
  # with the role's identity (forward access sessions,
  # https://docs.aws.amazon.com/IAM/latest/UserGuide/access_forward_access_sessions.html),
  # and that service call may still report success. Of the stack's resource
  # types (infra/*.tf), only the function's environment variables are handled
  # that way during a deploy: both buckets are SSE-S3, DynamoDB uses the
  # table's AWS managed key itself, and SNS, CloudWatch Logs, Cognito,
  # Amplify, the guardrail, the EventBridge rules, ACM and API Gateway use no
  # key on the caller's behalf. The stack has no layers
  # (lambda:GetLayerVersion), no code read from S3 (s3:GetObject*) and no
  # secrets or parameters. Before this was fixed, the kms:Decrypt calls Lambda
  # made for the deploy roles were the only explicit denials CloudTrail
  # recorded for them in a deploy (docs/incidents.md).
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

  # Lambda encrypts and decrypts a function's environment variables with the
  # AWS managed key aws/lambda, calling AWS KMS with the identity of the
  # principal that calls GetFunction, GetFunctionConfiguration or
  # UpdateFunctionConfiguration (CloudTrail records the deploy role, invoked
  # by lambda.amazonaws.com). When that is denied, GetFunction still succeeds,
  # with Environment.Error and no variables: the provider reads the
  # environment as empty, every plan proposes adding all of it, and the
  # update is reported as applied while the stored environment stays as it
  # was (docs/incidents.md).
  #
  # So these actions are denied unless both hold:
  # - kms:ViaService is Lambda in this Region: Lambda makes the request for
  #   the role, the role never calls AWS KMS itself
  #   (https://docs.aws.amazon.com/kms/latest/developerguide/conditions-kms.html#conditions-kms-via-service);
  # - the encryption context aws:lambda:FunctionArn, which Lambda sets on
  #   these requests, is this environment's own function (its unqualified
  #   ARN, as CloudTrail records it)
  #   (https://docs.aws.amazon.com/kms/latest/developerguide/conditions-kms.html#conditions-kms-encryption-context).
  # Two statements, because every condition of one statement must match for
  # it to apply: a request that fails either check is denied. A negated
  # operator (StringNotEquals) matches a request that lacks the key, so a
  # request with no encryption context, or not made through a service, is
  # denied too
  # (https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_elements_condition_operators.html).
  #
  # Both statements are load bearing. The live aws/lambda key policy (an AWS
  # managed key policy, read with kms:GetKeyPolicy) has two allows for the
  # account's principals: use through Lambda (kms:ViaService and
  # kms:CallerAccount), and a direct kms:Decrypt with only the
  # aws:lambda:FunctionArn encryption context and no kms:ViaService. That
  # second allow is why DenyKeyUseOutsideLambda exists: with only the context
  # statement, a deploy role could call kms:Decrypt itself, outside Lambda,
  # with its function's context. Never drop it as redundant.
  #
  # No Allow is added: the aws/lambda key policy allows every principal of
  # the account to use the key through Lambda (kms:ViaService and
  # kms:CallerAccount), and "No AWS KMS permissions are required for your
  # user or the function's execution role to use the default encryption key"
  # (https://docs.aws.amazon.com/lambda/latest/dg/configuration-envvars-encryption.html).
  # kms:Encrypt, which an update uses, was never denied. The plan role keeps
  # the exemption as well, or every plan shows the same phantom change: the
  # variables are resource names and settings, never secrets (infra/lambda.tf,
  # CKV_AWS_173), and the plan role already reads them in the state.
  function_environment_key_actions = ["kms:Decrypt", "kms:ReEncrypt*", "kms:GenerateDataKey*"]

  # What Terraform reads to refresh the Cognito pre sign-up trigger's function
  # (infra/signin_link.tf); it has no concurrency setting or event invoke config.
  # Granted beside read_stack_policies, which is near the size limit of a managed
  # policy: in the plan role's own policy and in the apply role's
  # apply_stack_resources.
  signin_link_reads = {
    for e, v in local.envs : e => {
      Sid    = "ReadSignInLinkFunction"
      Effect = "Allow"
      Action = [
        "lambda:GetFunction",
        "lambda:GetFunctionConfiguration",
        "lambda:GetFunctionCodeSigningConfig",
        "lambda:GetPolicy",
        "lambda:ListVersionsByFunction",
        "lambda:ListTags",
      ]
      Resource = v.arns.signin_link_functions
    }
  }

  deny_data_plane_reads_policies = {
    for e, v in local.envs : e => jsonencode({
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
          NotResource = v.state_objects_arn
        },
        {
          Sid         = "DenyOtherFunctionsCode"
          Effect      = "Deny"
          Action      = "lambda:GetFunction"
          NotResource = concat(v.arns.functions, v.arns.signin_link_functions)
        },
        {
          Sid       = "DenyKeyUseOutsideLambda"
          Effect    = "Deny"
          Action    = local.function_environment_key_actions
          Resource  = "*"
          Condition = { StringNotEquals = { "kms:ViaService" = "lambda.${local.r}.amazonaws.com" } }
        },
        {
          Sid       = "DenyKeyUseOutsideOwnFunctionEnvironment"
          Effect    = "Deny"
          Action    = local.function_environment_key_actions
          Resource  = "*"
          Condition = { StringNotEquals = { "kms:EncryptionContext:aws:lambda:FunctionArn" = v.arns.function } }
        },
      ]
    })
  }

  # The trust of each deploy role is three claims of the GitHub token:
  #
  # - aud, and sub. The repository's subject claim template (set once by the
  #   owner, see README.md) puts the repository id and the running workflow
  #   into sub. AWS has no condition key for workflow_ref, so sub is the only
  #   way to pin it. Each environment's roles require the deploy workflow as
  #   committed on that environment's git branch (infra/environments.json,
  #   gitBranch), whatever the GitHub environment's branch rules say: a
  #   workflow edited on dev can never assume a prod role, and the reverse.
  #   workflow_ref is "The ref path to the workflow" (owner/repo/<path>@<ref>).
  # - job_workflow_ref, a condition key AWS supports for GitHub tokens
  #   (https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_iam-condition-keys.html,
  #   "Available keys for AWS OIDC federation"), required to equal the same
  #   workflow. In a job that runs its own workflow the two claims are equal
  #   (checked on real tokens, in the first deploy's claims
  #   check, infra/README.md). In a job that calls a reusable workflow,
  #   workflow_ref stays the caller's and job_workflow_ref is the called workflow
  #   (https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-with-reusable-workflows),
  #   so sub alone would accept a reusable workflow from anywhere called by
  #   deploy.yml, and this condition rejects it in IAM. It is the second layer
  #   behind .github/scripts/check_workflows.py, which fails CI on any
  #   `jobs.<id>.uses` in deploy.yml.
  github_subject_claim_keys = ["repo", "repository_id", "context", "workflow_ref"]
  github_subject_prefix     = "repo:${var.github_repository}:repository_id:${var.github_repository_id}"
  github_trust = {
    for e, v in local.envs : e => {
      workflow = "${var.github_repository}/${var.github_deploy_workflow}@refs/heads/${v.settings.gitBranch}"
      plan     = "${local.github_subject_prefix}:ref:refs/heads/${v.settings.gitBranch}:workflow_ref:${var.github_repository}/${var.github_deploy_workflow}@refs/heads/${v.settings.gitBranch}"
      apply    = "${local.github_subject_prefix}:environment:${v.settings.githubEnvironment}:workflow_ref:${var.github_repository}/${var.github_deploy_workflow}@refs/heads/${v.settings.gitBranch}"
    }
  }
}

# Every role an environment's apply role creates must carry that
# environment's boundary, so its function role can never be granted more
# than the app needs, whatever its inline policy says.
resource "aws_iam_policy" "lambda_boundary" {
  #checkov:skip=CKV_AWS_355:The only "*" resource is polly:SynthesizeSpeech, restrictable only to lexicons and custom voices; the app uses a stock voice (enforced by tests/bootstrap.tftest.hcl).
  for_each = local.envs

  name        = module.names[each.key].resources.lambda_boundary_policy
  description = "Permissions boundary for the ${module.names[each.key].name} function role."

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "Logs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = each.value.arns.lambda_log_streams
      },
      {
        Sid      = "Table"
        Effect   = "Allow"
        Action   = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"]
        Resource = each.value.arns.table
      },
      {
        Sid    = "AudioCache"
        Effect = "Allow"
        Action = ["s3:GetObject", "s3:PutObject"]
        # Learners' cached clips, and the pooled clips kept as long as their item.
        Resource = [
          "${each.value.arns.audio_bucket}/audio/*",
          "${each.value.arns.audio_bucket}/pool-audio/*",
        ]
      },
      # Lets HeadObject on a missing cached clip return 404 instead of 403.
      # No s3:prefix condition: HeadObject's context has no prefix, so such a
      # condition never matches (see infra/iam.tf).
      {
        Sid      = "AudioCacheLookup"
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = each.value.arns.audio_bucket
      },
      # Only the configured model (var.model_id): its global inference
      # profile and the foundation model ARNs it routes to, the same ARNs the
      # stack's function role names (infra/modules/names, arns.model_invoke).
      # A push to the environment's branch can rewrite the function role's
      # inline policy, so this is what caps which model it can pay for.
      {
        Sid      = "InvokeConfiguredModel"
        Effect   = "Allow"
        Action   = "bedrock:InvokeModel"
        Resource = values(each.value.arns.model_invoke)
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

# The pre sign-up trigger's own boundary (infra/signin_link.tf): its logs and
# its two calls on this environment's pool, find the password account with a
# federated sign-in's email and link the provider identity to it. Separate from
# the API function's, so neither function's role can ever be given what the
# other one may do: the API never links identities, and the trigger never
# reads the table, the audio or a model. It exists whether or not social
# sign-in is on, and grants nothing by itself. The pool's id is known once it
# is pinned (variable stack_resources); before that the ARN names no pool.
resource "aws_iam_policy" "signin_link_boundary" {
  for_each = local.envs

  name        = module.names[each.key].resources.signin_link_boundary_policy
  description = "Permissions boundary for the ${module.names[each.key].name} Cognito pre sign-up trigger role."

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "Logs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = each.value.arns.signin_link_log_streams
      },
      {
        Sid      = "FindAndLinkUsers"
        Effect   = "Allow"
        Action   = ["cognito-idp:ListUsers", "cognito-idp:AdminLinkProviderForUser"]
        Resource = "arn:${local.p}:cognito-idp:${local.r}:${local.a}:userpool/${local.pinned[each.key].user_pool_id}"
      },
    ]
  })
}

resource "aws_iam_role" "plan" {
  for_each = local.envs

  name                 = module.names[each.key].resources.plan_role
  description          = "Read-only Terraform plan of ${each.key} from ${var.github_repository} on ${each.value.settings.gitBranch}."
  max_session_duration = 3600

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Principal = { Federated = local.github_oidc_provider_arn }
        Action    = "sts:AssumeRoleWithWebIdentity"
        Condition = {
          StringEquals = {
            "${local.github_oidc_host}:aud"              = "sts.amazonaws.com"
            "${local.github_oidc_host}:sub"              = local.github_trust[each.key].plan
            "${local.github_oidc_host}:job_workflow_ref" = local.github_trust[each.key].workflow
          }
        }
      },
    ]
  })
}

resource "aws_iam_role" "apply" {
  for_each = local.envs

  name                 = module.names[each.key].resources.apply_role
  description          = "Terraform apply of ${each.key} from the ${each.value.settings.githubEnvironment} environment of ${var.github_repository}."
  max_session_duration = 3600

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Principal = { Federated = local.github_oidc_provider_arn }
        Action    = "sts:AssumeRoleWithWebIdentity"
        Condition = {
          StringEquals = {
            "${local.github_oidc_host}:aud"              = "sts.amazonaws.com"
            "${local.github_oidc_host}:sub"              = local.github_trust[each.key].apply
            "${local.github_oidc_host}:job_workflow_ref" = local.github_trust[each.key].workflow
          }
        }
      },
    ]
  })
}

# A managed policy, not inline: IAM caps a role's inline policies at 10,240
# characters in total and the apply role's own policy is about half of that.
resource "aws_iam_policy" "read_stack" {
  for_each = local.envs

  name        = module.names[each.key].resources.read_stack_policy
  description = "What Terraform reads to refresh the ${module.names[each.key].name} stack, on its own resources only."
  policy      = local.read_stack_policies[each.key]
}

resource "aws_iam_role_policy_attachment" "read_stack_plan" {
  for_each = local.envs

  role       = aws_iam_role.plan[each.key].name
  policy_arn = aws_iam_policy.read_stack[each.key].arn
}

resource "aws_iam_role_policy_attachment" "read_stack_apply" {
  for_each = local.envs

  role       = aws_iam_role.apply[each.key].name
  policy_arn = aws_iam_policy.read_stack[each.key].arn
}

resource "aws_iam_role_policy" "deny_data_reads_plan" {
  for_each = local.envs

  name   = "deny-data-reads"
  role   = aws_iam_role.plan[each.key].id
  policy = local.deny_data_plane_reads_policies[each.key]
}

resource "aws_iam_role_policy" "deny_data_reads_apply" {
  for_each = local.envs

  name   = "deny-data-reads"
  role   = aws_iam_role.apply[each.key].id
  policy = local.deny_data_plane_reads_policies[each.key]
}

resource "aws_iam_role_policy" "plan" {
  for_each = local.envs

  name = "terraform-plan"
  role = aws_iam_role.plan[each.key].id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      local.signin_link_reads[each.key],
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
        Resource = each.value.state_objects_arn
      },
      {
        Sid      = "LockState"
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:DeleteObject"]
        Resource = each.value.state_lock_arn
      },
    ]
  })
}

resource "aws_iam_role_policy" "apply" {
  for_each = local.envs

  name = "terraform-apply"
  role = aws_iam_role.apply[each.key].id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat([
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
        Resource = each.value.state_objects_arn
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
        Resource = each.value.arns.table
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
        Resource = each.value.arns.audio_bucket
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
        Resource  = each.value.arns.function_role
        Condition = { StringEquals = { "iam:PermissionsBoundary" = aws_iam_policy.lambda_boundary[each.key].arn } }
      },
      {
        Sid    = "SignInLinkRoleWithBoundary"
        Effect = "Allow"
        Action = [
          "iam:CreateRole",
          "iam:PutRolePolicy",
          "iam:DeleteRolePolicy",
          "iam:PutRolePermissionsBoundary",
          "iam:UpdateAssumeRolePolicy",
        ]
        Resource  = each.value.arns.signin_link_role
        Condition = { StringEquals = { "iam:PermissionsBoundary" = aws_iam_policy.signin_link_boundary[each.key].arn } }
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
        Resource = [each.value.arns.function_role, each.value.arns.signin_link_role]
      },
      {
        Sid       = "PassFunctionRole"
        Effect    = "Allow"
        Action    = "iam:PassRole"
        Resource  = [each.value.arns.function_role, each.value.arns.signin_link_role]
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
          "lambda:PutFunctionEventInvokeConfig",
          "lambda:UpdateFunctionEventInvokeConfig",
          "lambda:DeleteFunctionEventInvokeConfig",
          "lambda:TagResource",
          "lambda:UntagResource",
        ]
        Resource = each.value.arns.functions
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
        Resource = each.value.arns.log_groups
      },
      # HTTP API access logging checks these for the caller
      # (http-api-logging.html). They have no resource-level permissions,
      # and the log delivery ones are permission-only: "not directly
      # invocable through any API operation" (Service Authorization
      # Reference, CloudWatch Logs), so this role exercises them only
      # through API Gateway on its own API's stage. CreateLogDelivery is
      # needed even when the log group's resource policy exists ("you only
      # need the logs:CreateLogDelivery permission", AWS-logs-infrastructure-
      # CWL.html). No logs:PutResourcePolicy: that resource policy is
      # account wide, so the owner creates it in bootstrap
      # (aws_cloudwatch_log_resource_policy.api_access_log_delivery) and
      # DenyAccountWideLogPolicies below keeps every apply role from it.
      {
        Sid    = "ApiAccessLogDelivery"
        Effect = "Allow"
        Action = [
          "logs:CreateLogDelivery",
          "logs:GetLogDelivery",
          "logs:UpdateLogDelivery",
          "logs:DeleteLogDelivery",
          "logs:ListLogDeliveries",
          "logs:DescribeResourcePolicies",
          "logs:DescribeLogGroups",
        ]
        Resource = "*"
      },
      # The HTTP API, its custom domain, its certificate, the user pool and
      # the guardrail are granted by aws_iam_policy.apply_stack_resources,
      # pinned to their ids. DNS: only this environment's API host and its
      # certificate validation records.
      {
        Sid      = "ApiDnsRecords"
        Effect   = "Allow"
        Action   = "route53:ChangeResourceRecordSets"
        Resource = data.aws_route53_zone.main.arn
        Condition = {
          "ForAllValues:StringLike" = {
            "route53:ChangeResourceRecordSetsNormalizedRecordNames" = [each.value.api_domain_name, "_*.${each.value.api_domain_name}"]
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
      ], [for s in [
        # Only the environment that owns the app level settings (prod) may
        # change the hosting app; it adopts the app and only changes its
        # settings and tags. No CreateApp or DeleteApp: a plan that would
        # replace the app cannot be applied.
        {
          Sid      = "HostingAppSettings"
          Effect   = "Allow"
          Action   = ["amplify:UpdateApp", "amplify:TagResource", "amplify:UntagResource"]
          Resource = each.value.arns.amplify_app
        },
      ] : s if each.value.settings.manageHostingApp], [
      # The environment's own site branch, updated and tagged only (no
      # CreateBranch or DeleteBranch: the owner's first apply creates a new
      # environment's branch). Amplify does not build it on push; the deploy
      # builds the applied commit once the apply has succeeded
      # (infra/hosting.tf).
      {
        Sid      = "HostingBranchSettings"
        Effect   = "Allow"
        Action   = ["amplify:UpdateBranch", "amplify:TagResource", "amplify:UntagResource"]
        Resource = each.value.arns.amplify_branch
      },
      # The deploy starts the site build and polls it until it publishes.
      {
        Sid      = "HostingRelease"
        Effect   = "Allow"
        Action   = ["amplify:StartJob", "amplify:GetJob"]
        Resource = each.value.arns.amplify_jobs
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
        Resource = each.value.topic_arns
      },
      # The pool filler and the health canary (infra/scheduler.tf).
      {
        Sid    = "ScheduledRules"
        Effect = "Allow"
        Action = [
          "events:PutRule",
          "events:DeleteRule",
          "events:PutTargets",
          "events:RemoveTargets",
          "events:TagResource",
          "events:UntagResource",
          "events:EnableRule",
          "events:DisableRule",
        ]
        Resource = each.value.scheduled_rule_arns
      },
      {
        Sid      = "Alarms"
        Effect   = "Allow"
        Action   = ["cloudwatch:PutMetricAlarm", "cloudwatch:DeleteAlarms", "cloudwatch:TagResource", "cloudwatch:UntagResource"]
        Resource = each.value.arns.alarms
      },
      # A CloudWatch Logs resource policy is account wide and IAM cannot
      # scope these to a resource: one role could replace another project's
      # log delivery policy. Denied, so a broader policy attached later still
      # cannot.
      {
        Sid      = "DenyAccountWideLogPolicies"
        Effect   = "Deny"
        Action   = ["logs:PutResourcePolicy", "logs:DeleteResourcePolicy"]
        Resource = "*"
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
        Resource = concat([for b in aws_iam_policy.lambda_boundary : b.arn], [for b in aws_iam_policy.signin_link_boundary : b.arn])
      },
    ])
  })
}

# An environment's resources whose ARNs carry random ids. They are created by
# the owner's first apply of that environment (owner credentials) and its
# apply role may then change exactly these, never another environment's or
# another application's pool, guardrail, API, domain or certificate.
# Ownership is not inferred from tags: tag-on-create is authorized through
# TagResource, so any role that can create tagged resources can also tag
# someone else's. Creating or deleting any of these (including replacing the
# certificate) is an owner action.
resource "aws_iam_policy" "apply_stack_resources" {
  for_each = { for e, v in local.envs : e => v if local.is_pinned[e] }

  name        = module.names[each.key].resources.apply_stack_resources_policy
  description = "Changes the ${module.names[each.key].name} stack's user pool, guardrail, HTTP API, API domain and certificate, by id."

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
          # Social sign-in (infra/cognito.tf): the Google and Apple providers
          # and the domain their redirects use.
          "cognito-idp:CreateIdentityProvider",
          "cognito-idp:UpdateIdentityProvider",
          "cognito-idp:DeleteIdentityProvider",
          "cognito-idp:CreateUserPoolDomain",
          "cognito-idp:UpdateUserPoolDomain",
          "cognito-idp:DeleteUserPoolDomain",
          "cognito-idp:TagResource",
          "cognito-idp:UntagResource",
        ]
        Resource = "arn:${local.p}:cognito-idp:${local.r}:${local.a}:userpool/${var.stack_resources[each.key].user_pool_id}"
      },
      # The Cognito pre sign-up trigger, only while social sign-in is on
      # (infra/signin_link.tf): its function and log group, with just what the
      # stack sets on them (no concurrency, invoke config or metric filter).
      # Here and not in the role's inline policy, which is near IAM's size limit;
      # the trigger needs the pinned pool anyway (signin_link_boundary).
      {
        Sid    = "SignInLinkFunction"
        Effect = "Allow"
        Action = [
          "lambda:CreateFunction",
          "lambda:DeleteFunction",
          "lambda:UpdateFunctionCode",
          "lambda:UpdateFunctionConfiguration",
          "lambda:AddPermission",
          "lambda:RemovePermission",
          "lambda:TagResource",
          "lambda:UntagResource",
        ]
        Resource = each.value.arns.signin_link_functions
      },
      {
        Sid    = "SignInLinkLogGroup"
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
        Resource = each.value.arns.signin_link_log_groups
      },
      local.signin_link_reads[each.key],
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
          "arn:${local.p}:bedrock:${local.r}:${local.a}:guardrail/${var.stack_resources[each.key].guardrail_id}",
          "arn:${local.p}:bedrock:${local.r}:${local.a}:guardrail/${var.stack_resources[each.key].guardrail_id}:*",
          var.stack_resources[each.key].guardrail_profile_arn,
        ]
      },
      # The API's and its domain's paths (local.http_api_arns).
      {
        Sid      = "HttpApi"
        Effect   = "Allow"
        Action   = ["apigateway:GET", "apigateway:POST", "apigateway:PUT", "apigateway:PATCH", "apigateway:DELETE"]
        Resource = local.http_api_arns[each.key]
      },
      {
        Sid      = "ApiCertificate"
        Effect   = "Allow"
        Action   = ["acm:AddTagsToCertificate", "acm:RemoveTagsFromCertificate"]
        Resource = var.stack_resources[each.key].api_certificate_arn
      },
    ]
  })
}

resource "aws_iam_role_policy_attachment" "apply_stack_resources" {
  for_each = aws_iam_policy.apply_stack_resources

  role       = aws_iam_role.apply[each.key].name
  policy_arn = each.value.arn
}

# The deploy roles hold exactly the policies above. Any other managed or
# inline policy found on them (an AWS managed read policy attached by hand,
# for example) is removed on the next bootstrap apply, so their reads stay
# the allowlist in local.read_stack_policies.
resource "aws_iam_role_policy_attachments_exclusive" "plan" {
  for_each = local.envs

  role_name   = aws_iam_role.plan[each.key].name
  policy_arns = [aws_iam_role_policy_attachment.read_stack_plan[each.key].policy_arn]
}

resource "aws_iam_role_policy_attachments_exclusive" "apply" {
  for_each = local.envs

  role_name   = aws_iam_role.apply[each.key].name
  policy_arns = concat([aws_iam_role_policy_attachment.read_stack_apply[each.key].policy_arn], [for k, a in aws_iam_role_policy_attachment.apply_stack_resources : a.policy_arn if k == each.key])
}

resource "aws_iam_role_policies_exclusive" "plan" {
  for_each = local.envs

  role_name    = aws_iam_role.plan[each.key].name
  policy_names = [aws_iam_role_policy.plan[each.key].name, aws_iam_role_policy.deny_data_reads_plan[each.key].name]
}

resource "aws_iam_role_policies_exclusive" "apply" {
  for_each = local.envs

  role_name    = aws_iam_role.apply[each.key].name
  policy_names = [aws_iam_role_policy.apply[each.key].name, aws_iam_role_policy.deny_data_reads_apply[each.key].name]
}
