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

variables {
  github_repository = "example-owner/example-repo"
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

  assert {
    condition = one(jsondecode(aws_iam_role.plan.assume_role_policy).Statement).Condition == {
      StringEquals = {
        "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
        "token.actions.githubusercontent.com:sub" = "repo:example-owner/example-repo:ref:refs/heads/main"
      }
    }
    error_message = "The plan role must be assumable only from the main branch of this repository."
  }

  assert {
    condition = one(jsondecode(aws_iam_role.apply.assume_role_policy).Statement).Condition == {
      StringEquals = {
        "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
        "token.actions.githubusercontent.com:sub" = "repo:example-owner/example-repo:environment:production"
      }
    }
    error_message = "The apply role must be assumable only from the production environment of this repository."
  }
}

run "deploy_policies_do_not_escalate" {
  command = apply

  assert {
    condition = alltrue(flatten([
      for p in [aws_iam_role_policy.apply.policy, aws_iam_role_policy.plan.policy, aws_iam_role_policy.deny_data_reads_plan.policy, aws_iam_role_policy.deny_data_reads_apply.policy] : [
        for s in jsondecode(p).Statement : [
          for a in flatten([s.Action]) : a != "*" && !endswith(a, ":*")
        ]
      ]
    ]))
    error_message = "Deploy policies must not grant whole services."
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
      for p in [aws_iam_role_policy.plan.policy, aws_iam_role_policy.apply.policy] :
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
      Sid       = "AudioCacheLookup"
      Effect    = "Allow"
      Action    = "s3:ListBucket"
      Resource  = "arn:aws:s3:::phishai-prod-audio-111122223333"
      Condition = { StringLike = { "s3:prefix" = ["audio/*"] } }
    }
    error_message = "The boundary must allow ListBucket on the audio bucket only under the audio/ prefix, or a missing cached object reads as 403."
  }

  assert {
    condition = toset(flatten([
      for s in jsondecode(aws_iam_policy.lambda_boundary.policy).Statement : flatten([s.Action])
      if startswith(flatten([s.Action])[0], "s3:")
    ])) == toset(["s3:GetObject", "s3:PutObject", "s3:ListBucket"])
    error_message = "The boundary must allow exactly the S3 actions the function uses."
  }
}

run "apply_role_can_update_but_never_replace_the_hosting_app" {
  command = apply

  assert {
    condition = one([
      for s in jsondecode(aws_iam_role_policy.apply.policy).Statement : s
      if anytrue([for a in flatten([s.Action]) : startswith(a, "amplify:")])
      ]) == {
      Sid      = "HostingAppSettings"
      Effect   = "Allow"
      Action   = ["amplify:UpdateApp", "amplify:TagResource", "amplify:UntagResource"]
      Resource = "arn:aws:amplify:us-east-1:111122223333:apps/d1imywqnzklbx7"
    }
    error_message = "The apply role may only update and tag the existing hosting app; it must never create or delete an app."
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
