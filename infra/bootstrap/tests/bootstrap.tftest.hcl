# Security-critical properties of the bootstrap root, asserted against a
# mocked AWS provider.

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = {
      account_id = "111122223333"
    }
  }

  mock_data "aws_partition" {
    defaults = {
      partition = "aws"
    }
  }

  mock_data "aws_route53_zone" {
    defaults = {
      zone_id = "Z0EXAMPLE0ZONE"
      arn     = "arn:aws:route53:::hostedzone/Z0EXAMPLE0ZONE"
    }
  }

  mock_resource "aws_s3_bucket" {
    defaults = {
      arn = "arn:aws:s3:::phishai-tfstate-111122223333"
      id  = "phishai-tfstate-111122223333"
    }
  }

  mock_resource "aws_iam_openid_connect_provider" {
    defaults = {
      arn = "arn:aws:iam::111122223333:oidc-provider/token.actions.githubusercontent.com"
    }
  }

  mock_resource "aws_iam_policy" {
    defaults = {
      arn = "arn:aws:iam::111122223333:policy/phishai-prod-lambda-boundary"
    }
  }
}

# Distinct ARNs for the other managed policies, so assertions on which
# policies a role holds cannot pass by two policies sharing a mocked ARN.
override_resource {
  target = aws_iam_policy.read_stack
  values = { arn = "arn:aws:iam::111122223333:policy/github-phishai-prod-read-stack" }
}

override_resource {
  target = aws_iam_policy.apply_stack_resources
  values = { arn = "arn:aws:iam::111122223333:policy/github-phishai-prod-apply-stack-resources" }
}

variables {
  github_repository    = "example-owner/example-repo"
  github_repository_id = 123456789
  amplify_app_id       = "d0example0app"
}

run "state_bucket_is_versioned_private_and_tls_only" {
  command = apply

  assert {
    condition     = one(aws_s3_bucket_versioning.state.versioning_configuration).status == "Enabled"
    error_message = "State bucket versioning must be enabled."
  }

  assert {
    condition = alltrue([
      aws_s3_bucket_public_access_block.state.block_public_acls,
      aws_s3_bucket_public_access_block.state.block_public_policy,
      aws_s3_bucket_public_access_block.state.ignore_public_acls,
      aws_s3_bucket_public_access_block.state.restrict_public_buckets,
    ])
    error_message = "All four public access block settings must be on."
  }

  assert {
    condition = alltrue([
      for rule in aws_s3_bucket_server_side_encryption_configuration.state.rule :
      one(rule.apply_server_side_encryption_by_default).sse_algorithm != ""
    ])
    error_message = "Default encryption must be configured."
  }

  assert {
    condition = anytrue([
      for s in jsondecode(aws_s3_bucket_policy.state.policy).Statement :
      s.Effect == "Deny" && s.Condition.Bool["aws:SecureTransport"] == "false"
    ])
    error_message = "The state bucket must deny requests that do not use TLS."
  }
}

run "deploy_roles_trust_only_this_repository" {
  command = apply

  assert {
    condition     = aws_iam_openid_connect_provider.github.url == "https://token.actions.githubusercontent.com" && toset(aws_iam_openid_connect_provider.github.client_id_list) == toset(["sts.amazonaws.com"])
    error_message = "The OIDC provider must be GitHub Actions with the STS audience."
  }

  # AWS cannot evaluate GitHub's other claims, so the repository's subject
  # claim template carries them (output github_oidc_subject_claim_keys): the
  # repository id survives a rename or a re-created repository of the same
  # name, and workflow_ref pins the deploy workflow file on main, so neither
  # role depends on a GitHub setting alone. GitHub documents job_workflow_ref
  # only for jobs that call a reusable workflow; deploy.yml runs its jobs
  # itself, and workflow_ref ("The ref path to the workflow") is the claim
  # every job has.
  assert {
    condition = one(jsondecode(aws_iam_role.plan.assume_role_policy).Statement).Condition == {
      StringEquals = {
        "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
        "token.actions.githubusercontent.com:sub" = "repo:example-owner/example-repo:repository_id:123456789:ref:refs/heads/main:workflow_ref:example-owner/example-repo/.github/workflows/deploy.yml@refs/heads/main"
      }
    }
    error_message = "The plan role must be assumable only by the deploy workflow on main of this repository (by name and id)."
  }

  assert {
    condition = one(jsondecode(aws_iam_role.apply.assume_role_policy).Statement).Condition == {
      StringEquals = {
        "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
        "token.actions.githubusercontent.com:sub" = "repo:example-owner/example-repo:repository_id:123456789:environment:production:workflow_ref:example-owner/example-repo/.github/workflows/deploy.yml@refs/heads/main"
      }
    }
    error_message = "The apply role must be assumable only by the deploy workflow on main, in the production environment of this repository (by name and id)."
  }

  assert {
    condition     = output.github_oidc_subject_claim_keys == ["repo", "repository_id", "context", "workflow_ref"]
    error_message = "The subject claim template must produce exactly the subjects the trust policies expect."
  }
}

run "deploy_policies_do_not_escalate" {
  command = apply

  assert {
    condition = alltrue(flatten([
      for p in [aws_iam_role_policy.apply.policy, aws_iam_role_policy.plan.policy, aws_iam_policy.read_stack.policy, aws_iam_role_policy.deny_data_reads_plan.policy, aws_iam_role_policy.deny_data_reads_apply.policy] : [
        for s in jsondecode(p).Statement : [
          for a in flatten([try(s.Action, [])]) : a != "*" && !endswith(a, ":*")
        ]
      ]
    ]))
    error_message = "Deploy policies must not grant whole services."
  }

  # NotAction or NotResource in an Allow grants everything not listed.
  assert {
    condition = alltrue(flatten([
      for p in [aws_iam_role_policy.apply.policy, aws_iam_role_policy.plan.policy, aws_iam_policy.read_stack.policy, aws_iam_role_policy.deny_data_reads_plan.policy] : [
        for s in jsondecode(p).Statement : s.Effect == "Deny" || (try(s.NotAction, null) == null && try(s.NotResource, null) == null)
      ]
    ]))
    error_message = "Only Deny statements may use NotAction or NotResource."
  }

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.apply.policy).Statement :
      try(s.Condition.StringEquals["iam:PermissionsBoundary"], "") == aws_iam_policy.lambda_boundary.arn
      if length(setintersection(toset(flatten([s.Action])), toset(["iam:CreateRole", "iam:PutRolePolicy", "iam:DeleteRolePolicy", "iam:PutRolePermissionsBoundary"]))) > 0
    ])
    error_message = "Roles may only be created or given policies when they carry the Lambda permissions boundary."
  }

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.apply.policy).Statement :
      !contains(flatten([s.Action]), "iam:AttachRolePolicy") && !contains(flatten([s.Action]), "iam:CreatePolicy") && !contains(flatten([s.Action]), "iam:CreatePolicyVersion")
      if s.Effect == "Allow"
    ])
    error_message = "The apply role must not attach or author managed policies."
  }

  assert {
    condition = anytrue([
      for s in jsondecode(aws_iam_role_policy.apply.policy).Statement :
      s.Effect == "Deny" && contains(flatten([s.Action]), "iam:DeleteRolePermissionsBoundary")
    ])
    error_message = "Removing the permissions boundary must be explicitly denied."
  }

  assert {
    condition = one([
      for s in jsondecode(aws_iam_role_policy.apply.policy).Statement : s
      if contains(flatten([s.Action]), "iam:PassRole")
    ]).Condition == { StringEquals = { "iam:PassedToService" = "lambda.amazonaws.com" } }
    error_message = "The apply role may pass roles to Lambda only."
  }

  assert {
    condition = one([
      for s in jsondecode(aws_iam_role_policy.apply.policy).Statement : s
      if contains(flatten([s.Action]), "route53:ChangeResourceRecordSets")
    ]).Resource == "arn:aws:route53:::hostedzone/Z0EXAMPLE0ZONE"
    error_message = "DNS changes must be limited to the project hosted zone."
  }

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.deny_data_reads_plan.policy).Statement : s.Effect == "Deny"
    ])
    error_message = "The data read guard must only deny."
  }
}

run "deploy_roles_can_verify_bedrock_invocation_logging_is_off" {
  command = apply

  assert {
    condition = alltrue([
      for p in [aws_iam_policy.read_stack.policy] :
      anytrue([
        for s in jsondecode(p).Statement :
        s.Effect == "Allow" && contains(flatten([s.Action]), "bedrock:GetModelInvocationLoggingConfiguration")
      ])
    ])
    error_message = "Both deploy roles must be able to read the Bedrock invocation logging setting the deploy checks."
  }
}

run "boundary_limits_the_function_role" {
  command = apply

  assert {
    condition = alltrue(flatten([
      for s in jsondecode(aws_iam_policy.lambda_boundary.policy).Statement : [
        for a in flatten([s.Action]) : contains(["logs", "dynamodb", "s3", "bedrock", "polly"], split(":", a)[0]) && !strcontains(a, "*")
      ]
    ]))
    error_message = "The boundary may only allow the services the function uses, with explicit actions."
  }

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_policy.lambda_boundary.policy).Statement :
      alltrue([for r in flatten([s.Resource]) : r != "*"]) || toset(flatten([s.Action])) == toset(["polly:SynthesizeSpeech"])
    ])
    error_message = "Only polly:SynthesizeSpeech may use Resource \"*\" in the boundary."
  }

  assert {
    condition = toset(flatten([
      for s in jsondecode(aws_iam_policy.lambda_boundary.policy).Statement : flatten([s.Action])
      if startswith(flatten([s.Action])[0], "dynamodb:")
    ])) == toset(["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"])
    error_message = "The boundary must allow exactly the DynamoDB item actions the function uses."
  }

  assert {
    condition = one([
      for s in jsondecode(aws_iam_policy.lambda_boundary.policy).Statement : s
      if contains(flatten([s.Action]), "s3:ListBucket")
      ]) == {
      Sid      = "AudioCacheLookup"
      Effect   = "Allow"
      Action   = "s3:ListBucket"
      Resource = "arn:aws:s3:::phishai-prod-audio-111122223333"
    }
    error_message = "The boundary must allow ListBucket on the audio bucket, without an s3:prefix condition (HeadObject carries no prefix), or a missing cached object reads as 403."
  }

  assert {
    condition = toset(flatten([
      for s in jsondecode(aws_iam_policy.lambda_boundary.policy).Statement : flatten([s.Action])
      if startswith(flatten([s.Action])[0], "s3:")
    ])) == toset(["s3:GetObject", "s3:PutObject", "s3:ListBucket"])
    error_message = "The boundary must allow exactly the S3 actions the function uses."
  }

  # ApplyGuardrail on a Standard tier guardrail also needs the guardrail profile
  # in each destination Region; the boundary admits this account's guardrail
  # profiles, in any Region, and its guardrails in the stack's Region.
  assert {
    condition = toset(one([
      for s in jsondecode(aws_iam_policy.lambda_boundary.policy).Statement : s
      if contains(flatten([s.Action]), "bedrock:ApplyGuardrail")
      ]).Resource) == toset([
      "arn:aws:bedrock:us-east-1:111122223333:guardrail/*",
      "arn:aws:bedrock:*:111122223333:guardrail-profile/*",
    ])
    error_message = "The boundary must allow ApplyGuardrail on this account's guardrails and guardrail profiles only."
  }
}

run "apply_role_manages_the_function_log_metric_filter" {
  command = apply

  assert {
    condition = alltrue([
      for action in ["logs:PutMetricFilter", "logs:DeleteMetricFilter"] :
      anytrue([
        for s in jsondecode(aws_iam_role_policy.apply.policy).Statement :
        s.Effect == "Allow" && contains(flatten([s.Action]), action) && toset(flatten([s.Resource])) == toset([
          "arn:aws:logs:us-east-1:111122223333:log-group:/aws/lambda/phishai-prod-*",
          "arn:aws:logs:us-east-1:111122223333:log-group:/aws/apigateway/phishai-prod-*",
        ])
      ])
    ])
    error_message = "The apply role must manage metric filters on the stack's log groups only."
  }
}

run "rejects_a_wildcard_guardrail_profile" {
  command = plan

  variables {
    stack_resources = {
      user_pool_id          = "us-east-1_EXAMPLE"
      guardrail_id          = "gr0example"
      http_api_id           = "api0example"
      api_certificate_arn   = "arn:aws:acm:us-east-1:111122223333:certificate/00000000-0000-0000-0000-000000000000"
      guardrail_profile_arn = "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/*"
    }
  }

  expect_failures = [var.stack_resources]
}

run "apply_role_can_update_but_never_replace_the_hosting_app" {
  command = apply

  assert {
    condition = [
      for s in jsondecode(aws_iam_role_policy.apply.policy).Statement : s
      if anytrue([for a in flatten([s.Action]) : startswith(a, "amplify:")])
      ] == [
      {
        Sid      = "HostingAppSettings"
        Effect   = "Allow"
        Action   = ["amplify:UpdateApp", "amplify:TagResource", "amplify:UntagResource"]
        Resource = "arn:aws:amplify:us-east-1:111122223333:apps/d0example0app"
      },
      {
        Sid      = "HostingBranchSettings"
        Effect   = "Allow"
        Action   = ["amplify:UpdateBranch", "amplify:TagResource", "amplify:UntagResource"]
        Resource = "arn:aws:amplify:us-east-1:111122223333:apps/d0example0app/branches/main"
      },
      {
        Sid      = "HostingRelease"
        Effect   = "Allow"
        Action   = ["amplify:StartJob", "amplify:GetJob"]
        Resource = "arn:aws:amplify:us-east-1:111122223333:apps/d0example0app/branches/main/jobs/*"
      },
    ]
    error_message = "The apply role may only update and tag the existing hosting app and its site branch, and start and follow that branch's builds; it must never create or delete an app or a branch."
  }
}

run "rejects_malformed_amplify_app_id" {
  command = plan

  variables {
    amplify_app_id = "apps/*"
  }

  expect_failures = [var.amplify_app_id]
}

run "rejects_malformed_repository" {
  command = plan

  variables {
    github_repository = "not a repo"
  }

  expect_failures = [var.github_repository]
}

# Tags cannot mark ownership for the apply role: Cognito, Bedrock and ACM
# authorize tag-on-create through their TagResource action, so a role that may
# create tagged resources may also put the stack's tags on anyone's resource.
# The apply role is therefore never given anything conditioned on resource
# tags, and never a tagging action on every resource.
run "apply_role_ownership_never_rests_on_tags" {
  command = apply

  variables {
    stack_resources = {
      user_pool_id          = "us-east-1_EXAMPLE"
      guardrail_id          = "gr0example"
      http_api_id           = "api0example"
      api_certificate_arn   = "arn:aws:acm:us-east-1:111122223333:certificate/00000000-0000-0000-0000-000000000000"
      guardrail_profile_arn = "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/us.guardrail.v1:0"
    }
  }

  assert {
    condition = alltrue(flatten([
      for p in [aws_iam_role_policy.apply.policy, one(aws_iam_policy.apply_stack_resources).policy] : [
        for s in jsondecode(p).Statement :
        !strcontains(jsonencode(try(s.Condition, {})), "aws:ResourceTag/")
      ]
    ]))
    error_message = "No apply role permission may rest on resource tags, which the role could forge."
  }

  assert {
    condition = alltrue(flatten([
      for p in [aws_iam_role_policy.apply.policy, one(aws_iam_policy.apply_stack_resources).policy] : [
        for s in jsondecode(p).Statement : [
          for r in flatten([s.Resource]) : r != "*"
        ]
        if s.Effect == "Allow" && anytrue([for a in flatten([s.Action]) : can(regex("(?i)(tagresource|addtags|tagrole|taglog)", a))])
      ]
    ]))
    error_message = "Tagging actions must name the stack's own resources, never \"*\"."
  }

  assert {
    condition = alltrue(flatten([
      for p in [aws_iam_role_policy.apply.policy, one(aws_iam_policy.apply_stack_resources).policy] : [
        for s in jsondecode(p).Statement : [
          for a in flatten([s.Action]) : !contains(["cognito-idp:CreateUserPool", "cognito-idp:DeleteUserPool", "bedrock:CreateGuardrail", "acm:RequestCertificate", "acm:DeleteCertificate"], a)
        ]
        if s.Effect == "Allow"
      ]
    ]))
    error_message = "The apply role must not create or delete user pools, guardrails or certificates; the owner's first apply creates them."
  }

  assert {
    condition = jsonencode({ for s in jsondecode(one(aws_iam_policy.apply_stack_resources).policy).Statement : s.Sid => sort(flatten([s.Resource])) }) == jsonencode({
      UserPool = ["arn:aws:cognito-idp:us-east-1:111122223333:userpool/us-east-1_EXAMPLE"]
      # The Standard tier guardrail names its cross-Region guardrail profile,
      # so updating it needs the profile too (guardrail-profiles-permissions).
      Guardrail = sort([
        "arn:aws:bedrock:us-east-1:111122223333:guardrail/gr0example",
        "arn:aws:bedrock:us-east-1:111122223333:guardrail/gr0example:*",
        "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/us.guardrail.v1:0",
      ])
      HttpApi = sort([
        "arn:aws:apigateway:us-east-1::/apis/api0example",
        "arn:aws:apigateway:us-east-1::/apis/api0example/*",
        "arn:aws:apigateway:us-east-1::/domainnames/api.phishai.co",
        "arn:aws:apigateway:us-east-1::/domainnames/api.phishai.co/*",
        "arn:aws:apigateway:us-east-1::/tags/*apis*api0example*",
        "arn:aws:apigateway:us-east-1::/tags/*domainnames*api.phishai.co",
      ])
      ApiCertificate = ["arn:aws:acm:us-east-1:111122223333:certificate/00000000-0000-0000-0000-000000000000"]
    })
    error_message = "User pool, guardrail, HTTP API, custom domain and certificate permissions must name exactly the stack's resources."
  }

  assert {
    condition     = aws_iam_role_policy_attachment.apply_stack_resources[0].role == aws_iam_role.apply.name
    error_message = "The pinned permissions must be attached to the apply role."
  }
}

# Before the owner's first apply of the stack there is nothing to pin to, so
# the apply role gets no permission on those resource types at all.
run "apply_role_has_no_access_to_unpinned_resource_types" {
  command = apply

  assert {
    condition     = length(aws_iam_policy.apply_stack_resources) == 0 && length(aws_iam_role_policy_attachment.apply_stack_resources) == 0
    error_message = "Without stack_resources the apply role must have no user pool, guardrail, HTTP API or certificate permissions."
  }

  assert {
    condition = alltrue(flatten([
      for s in jsondecode(aws_iam_role_policy.apply.policy).Statement : [
        for a in flatten([s.Action]) : !contains(["cognito-idp", "apigateway", "acm"], split(":", a)[0]) && !strcontains(a, "Guardrail")
      ]
      if s.Effect == "Allow"
    ]))
    error_message = "The base apply policy must not touch user pools, guardrails, HTTP APIs or certificates."
  }
}

run "rejects_malformed_stack_resources" {
  command = plan

  variables {
    stack_resources = {
      user_pool_id          = "*"
      guardrail_id          = "gr0example"
      http_api_id           = "api0example"
      api_certificate_arn   = "arn:aws:acm:us-east-1:111122223333:certificate/00000000-0000-0000-0000-000000000000"
      guardrail_profile_arn = "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/us.guardrail.v1:0"
    }
  }

  expect_failures = [var.stack_resources]
}

run "rejects_wildcard_api_id" {
  command = plan

  variables {
    stack_resources = {
      user_pool_id          = "us-east-1_EXAMPLE"
      guardrail_id          = "gr0example"
      http_api_id           = "*"
      api_certificate_arn   = "arn:aws:acm:us-east-1:111122223333:certificate/00000000-0000-0000-0000-000000000000"
      guardrail_profile_arn = "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/us.guardrail.v1:0"
    }
  }

  expect_failures = [var.stack_resources]
}

# The deploy roles share an account with other projects. The plan role has
# no approval gate, so a data source plus an output in a merged change would
# print whatever it can read into the public deploy log. So the roles read
# through exact actions on the stack's own resources (no AWS managed read
# policy), and a deny backs that up.
run "deploy_roles_read_only_the_stack" {
  command = apply

  variables {
    stack_resources = {
      user_pool_id          = "us-east-1_EXAMPLE"
      guardrail_id          = "gr0example"
      http_api_id           = "api0example"
      api_certificate_arn   = "arn:aws:acm:us-east-1:111122223333:certificate/00000000-0000-0000-0000-000000000000"
      guardrail_profile_arn = "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/us.guardrail.v1:0"
    }
  }

  # No AWS managed policy (ReadOnlyAccess or any other): the roles hold only
  # the policies this file asserts, and bootstrap removes any other.
  assert {
    condition     = toset(aws_iam_role_policy_attachments_exclusive.plan.policy_arns) == toset([aws_iam_policy.read_stack.arn]) && toset(aws_iam_role_policy_attachments_exclusive.apply.policy_arns) == toset([aws_iam_policy.read_stack.arn, one(aws_iam_policy.apply_stack_resources).arn])
    error_message = "The deploy roles may hold no managed policy but read-stack (and, for the apply role, its pinned stack resources policy): no AWS managed policy."
  }

  # IAM caps the inline policies of one role at 10,240 characters in total
  # and a managed policy at 6,144 (whitespace not counted; jsonencode writes
  # none).
  # https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_iam-quotas.html
  assert {
    condition = (
      length(aws_iam_role_policy.plan.policy) + length(aws_iam_role_policy.deny_data_reads_plan.policy) <= 10240 &&
      length(aws_iam_role_policy.apply.policy) + length(aws_iam_role_policy.deny_data_reads_apply.policy) <= 10240 &&
      length(aws_iam_policy.read_stack.policy) <= 6144 &&
      length(one(aws_iam_policy.apply_stack_resources).policy) <= 6144
    )
    error_message = "Deploy role policies must fit IAM's limits: 10,240 characters of inline policy per role, 6,144 per managed policy."
  }

  assert {
    condition = (
      toset(aws_iam_role_policies_exclusive.plan.policy_names) == toset(["terraform-plan", "deny-data-reads"]) &&
      toset(aws_iam_role_policies_exclusive.apply.policy_names) == toset(["terraform-apply", "deny-data-reads"])
    )
    error_message = "The deploy roles must hold exactly their own inline policies."
  }

  assert {
    condition     = aws_iam_role_policy_attachment.read_stack_plan.policy_arn == aws_iam_policy.read_stack.arn && aws_iam_role_policy_attachment.read_stack_apply.policy_arn == aws_iam_policy.read_stack.arn && aws_iam_role_policy.deny_data_reads_plan.policy == aws_iam_role_policy.deny_data_reads_apply.policy
    error_message = "Both deploy roles must read through the same policy and carry the same data read guard."
  }

  assert {
    condition = alltrue(flatten([
      for s in jsondecode(aws_iam_policy.read_stack.policy).Statement : [
        for a in flatten([s.Action]) : s.Effect == "Allow" && !strcontains(a, "*") && !strcontains(a, "?")
      ]
    ]))
    error_message = "The read policy must only allow, and only exact actions."
  }

  # Each read names exactly the stack's resources.
  assert {
    condition = jsonencode({ for s in jsondecode(aws_iam_policy.read_stack.policy).Statement : s.Sid => sort(flatten([s.Resource])) }) == jsonencode({
      ReadTable                    = ["arn:aws:dynamodb:us-east-1:111122223333:table/phishai-prod"]
      ReadAudioBucketConfiguration = ["arn:aws:s3:::phishai-prod-audio-111122223333"]
      ReadFunction                 = ["arn:aws:lambda:us-east-1:111122223333:function:phishai-prod-*"]
      ReadFunctionRole             = ["arn:aws:iam::111122223333:role/phishai-prod-*"]
      ReadFunctionBoundary         = ["arn:aws:iam::111122223333:policy/phishai-prod-lambda-boundary"]
      ReadLogGroups = sort([
        "arn:aws:logs:us-east-1:111122223333:log-group:/aws/lambda/phishai-prod-*",
        "arn:aws:logs:us-east-1:111122223333:log-group:/aws/apigateway/phishai-prod-*",
      ])
      ReadAlarms      = ["arn:aws:cloudwatch:us-east-1:111122223333:alarm:phishai-prod-*"]
      ReadAlertsTopic = ["arn:aws:sns:us-east-1:111122223333:phishai-prod-*"]
      ReadBudget      = ["arn:aws:budgets::111122223333:budget/phishai-prod-*"]
      ReadHostedZone  = ["arn:aws:route53:::hostedzone/Z0EXAMPLE0ZONE"]
      ReadHostingApp = sort([
        "arn:aws:amplify:us-east-1:111122223333:apps/d0example0app",
        "arn:aws:amplify:us-east-1:111122223333:apps/d0example0app/branches/main",
      ])
      ReadUnscopableMetadata = ["*"]
      ReadUserPool           = ["arn:aws:cognito-idp:us-east-1:111122223333:userpool/us-east-1_EXAMPLE"]
      ReadGuardrail = sort([
        "arn:aws:bedrock:us-east-1:111122223333:guardrail/gr0example",
        "arn:aws:bedrock:us-east-1:111122223333:guardrail/gr0example:*",
        "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/us.guardrail.v1:0",
      ])
      ReadHttpApi = sort([
        "arn:aws:apigateway:us-east-1::/apis/api0example",
        "arn:aws:apigateway:us-east-1::/apis/api0example/*",
        "arn:aws:apigateway:us-east-1::/domainnames/api.phishai.co",
        "arn:aws:apigateway:us-east-1::/domainnames/api.phishai.co/*",
        "arn:aws:apigateway:us-east-1::/tags/*apis*api0example*",
        "arn:aws:apigateway:us-east-1::/tags/*domainnames*api.phishai.co",
      ])
      ReadApiCertificate = ["arn:aws:acm:us-east-1:111122223333:certificate/00000000-0000-0000-0000-000000000000"]
    })
    error_message = "Every read must name exactly the stack's own resources."
  }

  # Only actions with no resource-level permissions are allowed on "*", and
  # none of them returns data: invocation logging settings, policy names, log
  # group names and settings, hosted zone names, and the log delivery calls
  # HTTP API access logging requires.
  assert {
    condition = toset(flatten([
      for p in [aws_iam_role_policy.plan.policy, aws_iam_role_policy.apply.policy, aws_iam_policy.read_stack.policy, one(aws_iam_policy.apply_stack_resources).policy] : [
        for s in jsondecode(p).Statement : flatten([s.Action])
        if s.Effect == "Allow" && contains(flatten([s.Resource]), "*")
      ]
      ])) == toset([
      "bedrock:GetModelInvocationLoggingConfiguration",
      "iam:ListPolicies",
      "logs:DescribeLogGroups",
      "route53:ListHostedZones",
      "logs:CreateLogDelivery",
      "logs:GetLogDelivery",
      "logs:UpdateLogDelivery",
      "logs:DeleteLogDelivery",
      "logs:ListLogDeliveries",
      "logs:PutResourcePolicy",
      "logs:DescribeResourcePolicies",
    ])
    error_message = "Only reads without resource-level permissions (and HTTP API log delivery) may be allowed on every resource."
  }

  # No data plane read is allowed anywhere except this environment's state
  # objects and the stack's own function (Terraform refreshes both); IAM
  # wildcards in an allowed action count as matching. The deny backs each one
  # up, so a broader policy attached later still cannot read them.
  assert {
    condition = alltrue([
      for action, exempt in {
        "s3:GetObject"                          = ["arn:aws:s3:::phishai-tfstate-111122223333/phishai/prod/*"]
        "s3:GetObjectVersion"                   = ["arn:aws:s3:::phishai-tfstate-111122223333/phishai/prod/*"]
        "s3:GetObjectAcl"                       = ["arn:aws:s3:::phishai-tfstate-111122223333/phishai/prod/*"]
        "dynamodb:GetItem"                      = []
        "dynamodb:BatchGetItem"                 = []
        "dynamodb:Query"                        = []
        "dynamodb:Scan"                         = []
        "dynamodb:PartiQLSelect"                = []
        "dynamodb:GetRecords"                   = []
        "secretsmanager:GetSecretValue"         = []
        "secretsmanager:BatchGetSecretValue"    = []
        "ssm:GetParameter"                      = []
        "ssm:GetParameters"                     = []
        "ssm:GetParametersByPath"               = []
        "ssm:GetParameterHistory"               = []
        "kms:Decrypt"                           = []
        "kms:GenerateDataKey"                   = []
        "bedrock:InvokeModel"                   = []
        "bedrock:InvokeModelWithResponseStream" = []
        "bedrock:Retrieve"                      = []
        "bedrock:RetrieveAndGenerate"           = []
        "bedrock:InvokeAgent"                   = []
        "bedrock:InvokeFlow"                    = []
        "bedrock:ApplyGuardrail"                = []
        "bedrock:GetAsyncInvoke"                = []
        "polly:SynthesizeSpeech"                = []
        "lambda:GetFunction"                    = ["arn:aws:lambda:us-east-1:111122223333:function:phishai-prod-*"]
        "lambda:GetLayerVersion"                = []
        "lambda:InvokeFunction"                 = []
        "logs:GetLogEvents"                     = []
        "logs:FilterLogEvents"                  = []
        "logs:StartQuery"                       = []
        "logs:GetQueryResults"                  = []
        "logs:GetLogRecord"                     = []
        "logs:StartLiveTail"                    = []
        "logs:Unmask"                           = []
        "cognito-idp:ListUsers"                 = []
        "cognito-idp:AdminGetUser"              = []
        "sqs:ReceiveMessage"                    = []
        "kinesis:GetRecords"                    = []
      } :
      alltrue(flatten([
        for p in [aws_iam_role_policy.plan.policy, aws_iam_role_policy.apply.policy, aws_iam_policy.read_stack.policy, one(aws_iam_policy.apply_stack_resources).policy] : [
          for s in jsondecode(p).Statement : [
            for r in flatten([s.Resource]) : contains(exempt, r)
          ]
          if s.Effect == "Allow" && anytrue([
            for a in flatten([s.Action]) : can(regex("(?i)^${replace(replace(a, "*", ".*"), "?", ".")}$", action))
          ])
        ]
      ])) &&
      anytrue([
        for s in jsondecode(aws_iam_role_policy.deny_data_reads_plan.policy).Statement :
        s.Effect == "Deny" &&
        (try(s.Resource, null) == "*" || toset(flatten([try(s.NotResource, [])])) == toset(exempt)) &&
        anytrue([for a in flatten([s.Action]) : can(regex("(?i)^${replace(replace(a, "*", ".*"), "?", ".")}$", action))])
      ])
    ])
    error_message = "A deploy role may read data only from this environment's state objects and the stack's own function, and the data read guard must deny every other data plane read."
  }
}

# Before the owner's first apply there are no ids to pin, so the roles read
# no user pool, guardrail, HTTP API or certificate at all (and a deploy fails
# closed until bootstrap is re-applied with stack_resources).
run "deploy_roles_read_no_unpinned_resource_types" {
  command = apply

  assert {
    condition = alltrue(flatten([
      for s in jsondecode(aws_iam_policy.read_stack.policy).Statement : [
        for a in flatten([s.Action]) : !contains(["cognito-idp", "apigateway", "acm"], split(":", a)[0]) && !strcontains(a, "Guardrail")
      ]
    ]))
    error_message = "Without stack_resources the read policy must not read user pools, guardrails, HTTP APIs or certificates."
  }

  assert {
    condition     = toset(aws_iam_role_policy_attachments_exclusive.plan.policy_arns) == toset([aws_iam_policy.read_stack.arn]) && toset(aws_iam_role_policy_attachments_exclusive.apply.policy_arns) == toset([aws_iam_policy.read_stack.arn])
    error_message = "Without stack_resources the deploy roles may hold no managed policy but read-stack."
  }
}

run "rejects_wildcard_amplify_branch" {
  command = plan

  variables {
    amplify_branch_name = "*"
  }

  expect_failures = [var.amplify_branch_name]
}
