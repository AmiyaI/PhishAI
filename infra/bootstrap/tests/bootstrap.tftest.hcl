# Security-critical properties of the bootstrap root, asserted against a
# mocked AWS provider. Bootstrap creates the account level resources once
# (state bucket, GitHub OIDC provider, budget) and a separate set of deploy
# roles and a function boundary for each environment in
# infra/environments.json (dev and prod).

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
}

# Distinct ARNs for every managed policy of every environment, so assertions
# on which policies a role holds cannot pass by two policies sharing a mocked
# ARN.
override_resource {
  target = aws_iam_policy.lambda_boundary["prod"]
  values = { arn = "arn:aws:iam::111122223333:policy/phishai-prod-lambda-boundary" }
}

override_resource {
  target = aws_iam_policy.lambda_boundary["dev"]
  values = { arn = "arn:aws:iam::111122223333:policy/phishai-dev-lambda-boundary" }
}

override_resource {
  target = aws_iam_policy.read_stack["prod"]
  values = { arn = "arn:aws:iam::111122223333:policy/github-phishai-prod-read-stack" }
}

override_resource {
  target = aws_iam_policy.signin_link_boundary["dev"]
  values = { arn = "arn:aws:iam::111122223333:policy/phishai-dev-signin-link-boundary" }
}

override_resource {
  target = aws_iam_policy.signin_link_boundary["prod"]
  values = { arn = "arn:aws:iam::111122223333:policy/phishai-prod-signin-link-boundary" }
}

override_resource {
  target = aws_iam_policy.read_stack["dev"]
  values = { arn = "arn:aws:iam::111122223333:policy/github-phishai-dev-read-stack" }
}

override_resource {
  target = aws_iam_policy.apply_stack_resources["prod"]
  values = { arn = "arn:aws:iam::111122223333:policy/github-phishai-prod-apply-stack-resources" }
}

override_resource {
  target = aws_iam_policy.apply_stack_resources["dev"]
  values = { arn = "arn:aws:iam::111122223333:policy/github-phishai-dev-apply-stack-resources" }
}

# Both environments provisioned, which is the default of variable
# environments; what happens when one is not listed, and the isolation of the
# two, is tests/environments.tftest.hcl.
variables {
  github_repository    = "example-owner/example-repo"
  github_repository_id = 123456789
  amplify_app_id       = "d0example0app"
  alert_email          = "alerts@example.com"
  environments         = ["dev", "prod"]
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

# Account and repository level things exist once, whatever the number of
# environments: one state bucket, one OIDC provider every role trusts, one
# budget. Each environment gets exactly its own pair of roles and boundary.
run "shared_resources_exist_once_and_each_environment_has_its_own_roles" {
  command = apply

  assert {
    condition     = toset(keys(aws_iam_role.plan)) == toset(["dev", "prod"]) && toset(keys(aws_iam_role.apply)) == toset(["dev", "prod"]) && toset(keys(aws_iam_policy.lambda_boundary)) == toset(["dev", "prod"]) && toset(keys(aws_iam_policy.signin_link_boundary)) == toset(["dev", "prod"])
    error_message = "Every environment in infra/environments.json must get its own plan role, apply role and function boundary."
  }

  assert {
    condition = alltrue([
      for r in concat(values(aws_iam_role.plan), values(aws_iam_role.apply)) :
      one(jsondecode(r.assume_role_policy).Statement).Principal.Federated == aws_iam_openid_connect_provider.github[0].arn
    ])
    error_message = "Every deploy role must trust the one GitHub OIDC provider of the account."
  }

  assert {
    condition     = aws_budgets_budget.monthly.name == "phishai-monthly" && output.budget_name == "phishai-monthly"
    error_message = "The account budget must exist once, named for the project, not for an environment."
  }

  assert {
    condition     = length(distinct([for r in concat(values(aws_iam_role.plan), values(aws_iam_role.apply)) : r.name])) == 4
    error_message = "Each environment's roles must have their own names."
  }
}

# The account budget alerts the owner; it is an alert, not a cap (the global
# quotas are the cap, docs/architecture.md).
run "budget_reaches_the_owner" {
  command = apply

  assert {
    condition = toset([
      for n in aws_budgets_budget.monthly.notification : "${n.notification_type}:${n.threshold}"
    ]) == toset(["ACTUAL:50", "ACTUAL:80", "ACTUAL:100", "FORECASTED:100"])
    error_message = "Budget must notify at 50, 80 and 100 percent actual and 100 percent forecast."
  }

  assert {
    condition     = aws_budgets_budget.monthly.limit_amount == "10" && aws_budgets_budget.monthly.time_unit == "MONTHLY" && aws_budgets_budget.monthly.budget_type == "COST"
    error_message = "Budget must be a monthly 10 USD cost budget by default."
  }

  assert {
    condition = alltrue(flatten([
      for p in concat(values(aws_iam_role_policy.apply), values(aws_iam_policy.read_stack)) : [
        for s in jsondecode(p.policy).Statement : [for a in flatten([s.Action]) : !startswith(a, "budgets:")]
      ]
    ]))
    error_message = "No deploy role may read or change the account budget; only the owner's bootstrap apply does."
  }
}

run "deploy_roles_trust_only_this_repository_per_environment" {
  command = apply

  assert {
    condition     = aws_iam_openid_connect_provider.github[0].url == "https://token.actions.githubusercontent.com" && toset(aws_iam_openid_connect_provider.github[0].client_id_list) == toset(["sts.amazonaws.com"])
    error_message = "The OIDC provider must be GitHub Actions with the STS audience."
  }

  # AWS cannot evaluate workflow_ref, so the repository's subject claim
  # template carries it (output github_oidc_subject_claim_keys): the
  # repository id survives a rename or a re-created repository of the same
  # name, and workflow_ref pins the deploy workflow file on the environment's
  # branch, so no role depends on a GitHub setting alone. job_workflow_ref,
  # which AWS does evaluate, must name the same workflow: in a job that calls a
  # reusable workflow it is the called workflow while workflow_ref stays the
  # caller's, so the subject alone would accept a reusable workflow called by
  # deploy.yml.
  assert {
    condition = one(jsondecode(aws_iam_role.plan["prod"].assume_role_policy).Statement).Condition == {
      StringEquals = {
        "token.actions.githubusercontent.com:aud"              = "sts.amazonaws.com"
        "token.actions.githubusercontent.com:sub"              = "repo:example-owner/example-repo:repository_id:123456789:ref:refs/heads/main:workflow_ref:example-owner/example-repo/.github/workflows/deploy.yml@refs/heads/main"
        "token.actions.githubusercontent.com:job_workflow_ref" = "example-owner/example-repo/.github/workflows/deploy.yml@refs/heads/main"
      }
    }
    error_message = "The prod plan role must be assumable only by the deploy workflow on main of this repository (by name and id)."
  }

  assert {
    condition = one(jsondecode(aws_iam_role.apply["prod"].assume_role_policy).Statement).Condition == {
      StringEquals = {
        "token.actions.githubusercontent.com:aud"              = "sts.amazonaws.com"
        "token.actions.githubusercontent.com:sub"              = "repo:example-owner/example-repo:repository_id:123456789:environment:production:workflow_ref:example-owner/example-repo/.github/workflows/deploy.yml@refs/heads/main"
        "token.actions.githubusercontent.com:job_workflow_ref" = "example-owner/example-repo/.github/workflows/deploy.yml@refs/heads/main"
      }
    }
    error_message = "The prod apply role must be assumable only by the deploy workflow on main, in the production environment of this repository (by name and id)."
  }

  assert {
    condition = one(jsondecode(aws_iam_role.plan["dev"].assume_role_policy).Statement).Condition == {
      StringEquals = {
        "token.actions.githubusercontent.com:aud"              = "sts.amazonaws.com"
        "token.actions.githubusercontent.com:sub"              = "repo:example-owner/example-repo:repository_id:123456789:ref:refs/heads/dev:workflow_ref:example-owner/example-repo/.github/workflows/deploy.yml@refs/heads/dev"
        "token.actions.githubusercontent.com:job_workflow_ref" = "example-owner/example-repo/.github/workflows/deploy.yml@refs/heads/dev"
      }
    }
    error_message = "The dev plan role must be assumable only by the deploy workflow on dev of this repository (by name and id)."
  }

  assert {
    condition = one(jsondecode(aws_iam_role.apply["dev"].assume_role_policy).Statement).Condition == {
      StringEquals = {
        "token.actions.githubusercontent.com:aud"              = "sts.amazonaws.com"
        "token.actions.githubusercontent.com:sub"              = "repo:example-owner/example-repo:repository_id:123456789:environment:development:workflow_ref:example-owner/example-repo/.github/workflows/deploy.yml@refs/heads/dev"
        "token.actions.githubusercontent.com:job_workflow_ref" = "example-owner/example-repo/.github/workflows/deploy.yml@refs/heads/dev"
      }
    }
    error_message = "The dev apply role must be assumable only by the deploy workflow on dev, in the development environment of this repository (by name and id)."
  }

  # A subject that one environment's role accepts is never accepted by
  # another's, so a run on dev can never assume a prod role.
  assert {
    condition = length(distinct([
      for r in concat(values(aws_iam_role.plan), values(aws_iam_role.apply)) :
      one(jsondecode(r.assume_role_policy).Statement).Condition.StringEquals["token.actions.githubusercontent.com:sub"]
    ])) == 4
    error_message = "Every deploy role must trust a different subject."
  }

  # Derived, not copied: every role requires job_workflow_ref to be the very
  # workflow its subject names, whatever the repository, file or branch.
  assert {
    condition = alltrue([
      for r in concat(values(aws_iam_role.plan), values(aws_iam_role.apply)) :
      endswith(
        one(jsondecode(r.assume_role_policy).Statement).Condition.StringEquals["token.actions.githubusercontent.com:sub"],
        ":workflow_ref:${one(jsondecode(r.assume_role_policy).Statement).Condition.StringEquals["token.actions.githubusercontent.com:job_workflow_ref"]}",
      )
    ])
    error_message = "Every deploy role must require job_workflow_ref to equal the workflow_ref of its subject, so a reusable workflow called by the deploy workflow cannot assume it."
  }

  assert {
    condition = alltrue([
      for r in concat(values(aws_iam_role.plan), values(aws_iam_role.apply)) :
      keys(one(jsondecode(r.assume_role_policy).Statement).Condition.StringEquals) == [
        "token.actions.githubusercontent.com:aud",
        "token.actions.githubusercontent.com:job_workflow_ref",
        "token.actions.githubusercontent.com:sub",
      ]
    ])
    error_message = "A deploy role's trust must condition on exactly aud, sub and job_workflow_ref."
  }

  assert {
    condition     = output.github_oidc_subject_claim_keys == ["repo", "repository_id", "context", "workflow_ref"]
    error_message = "The subject claim template must produce exactly the subjects the trust policies expect."
  }

  assert {
    condition = output.github_repository_variables == {
      TF_STATE_BUCKET         = "phishai-tfstate-111122223333"
      AMPLIFY_APP_ID          = "d0example0app"
      AWS_PLAN_ROLE_ARN_DEV   = aws_iam_role.plan["dev"].arn
      AWS_APPLY_ROLE_ARN_DEV  = aws_iam_role.apply["dev"].arn
      AWS_PLAN_ROLE_ARN_PROD  = aws_iam_role.plan["prod"].arn
      AWS_APPLY_ROLE_ARN_PROD = aws_iam_role.apply["prod"].arn
    }
    error_message = "The repository variables output must name the variables the deploy workflow reads."
  }
}

run "deploy_policies_do_not_escalate" {
  command = apply

  assert {
    condition = alltrue(flatten([
      for p in concat(values(aws_iam_role_policy.apply), values(aws_iam_role_policy.plan), values(aws_iam_policy.read_stack), values(aws_iam_role_policy.deny_data_reads_plan), values(aws_iam_role_policy.deny_data_reads_apply)) : [
        for s in jsondecode(p.policy).Statement : [
          for a in flatten([try(s.Action, [])]) : a != "*" && !endswith(a, ":*")
        ]
      ]
    ]))
    error_message = "Deploy policies must not grant whole services."
  }

  # NotAction or NotResource in an Allow grants everything not listed.
  assert {
    condition = alltrue(flatten([
      for p in concat(values(aws_iam_role_policy.apply), values(aws_iam_role_policy.plan), values(aws_iam_policy.read_stack), values(aws_iam_role_policy.deny_data_reads_plan)) : [
        for s in jsondecode(p.policy).Statement : s.Effect == "Deny" || (try(s.NotAction, null) == null && try(s.NotResource, null) == null)
      ]
    ]))
    error_message = "Only Deny statements may use NotAction or NotResource."
  }

  # Each environment's roles may only create roles carrying its own boundary.
  assert {
    condition = alltrue(flatten([
      for e, p in aws_iam_role_policy.apply : [
        for s in jsondecode(p.policy).Statement :
        contains([aws_iam_policy.lambda_boundary[e].arn, aws_iam_policy.signin_link_boundary[e].arn], try(s.Condition.StringEquals["iam:PermissionsBoundary"], ""))
        if length(setintersection(toset(flatten([s.Action])), toset(["iam:CreateRole", "iam:PutRolePolicy", "iam:DeleteRolePolicy", "iam:PutRolePermissionsBoundary"]))) > 0
      ]
    ]))
    error_message = "Roles may only be created or given policies when they carry one of the environment's own function permissions boundaries."
  }

  assert {
    condition = alltrue(flatten([
      for p in values(aws_iam_role_policy.apply) : [
        for s in jsondecode(p.policy).Statement :
        !contains(flatten([s.Action]), "iam:AttachRolePolicy") && !contains(flatten([s.Action]), "iam:CreatePolicy") && !contains(flatten([s.Action]), "iam:CreatePolicyVersion")
        if s.Effect == "Allow"
      ]
    ]))
    error_message = "The apply roles must not attach or author managed policies."
  }

  assert {
    condition = alltrue([
      for p in values(aws_iam_role_policy.apply) : anytrue([
        for s in jsondecode(p.policy).Statement :
        s.Effect == "Deny" && contains(flatten([s.Action]), "iam:DeleteRolePermissionsBoundary")
      ])
    ])
    error_message = "Removing the permissions boundary must be explicitly denied."
  }

  # No apply role may change any environment's boundary.
  assert {
    condition = alltrue([
      for p in values(aws_iam_role_policy.apply) : anytrue([
        for s in jsondecode(p.policy).Statement :
        s.Effect == "Deny" && contains(flatten([s.Action]), "iam:CreatePolicyVersion") && toset(flatten([s.Resource])) == toset([for b in concat(values(aws_iam_policy.lambda_boundary), values(aws_iam_policy.signin_link_boundary)) : b.arn])
      ])
    ])
    error_message = "Every apply role must be denied changes to every environment's function boundary."
  }

  assert {
    condition = alltrue([
      for p in values(aws_iam_role_policy.apply) : one([
        for s in jsondecode(p.policy).Statement : s
        if contains(flatten([s.Action]), "iam:PassRole")
      ]).Condition == { StringEquals = { "iam:PassedToService" = "lambda.amazonaws.com" } }
    ])
    error_message = "The apply roles may pass roles to Lambda only."
  }

  assert {
    condition = alltrue([
      for p in values(aws_iam_role_policy.apply) : one([
        for s in jsondecode(p.policy).Statement : s
        if contains(flatten([s.Action]), "route53:ChangeResourceRecordSets")
      ]).Resource == "arn:aws:route53:::hostedzone/Z0EXAMPLE0ZONE"
    ])
    error_message = "DNS changes must be limited to the project hosted zone."
  }

  # Each environment may change only its own API host's records.
  assert {
    condition = {
      for e, p in aws_iam_role_policy.apply : e => one([
        for s in jsondecode(p.policy).Statement : s.Condition["ForAllValues:StringLike"]["route53:ChangeResourceRecordSetsNormalizedRecordNames"]
        if contains(flatten([s.Action]), "route53:ChangeResourceRecordSets")
      ])
      } == {
      dev  = ["api-dev.phishai.co", "_*.api-dev.phishai.co"]
      prod = ["api.phishai.co", "_*.api.phishai.co"]
    }
    error_message = "Each apply role may change only its environment's API record and certificate validation records."
  }

  assert {
    condition = alltrue(flatten([
      for p in values(aws_iam_role_policy.deny_data_reads_plan) : [for s in jsondecode(p.policy).Statement : s.Effect == "Deny"]
    ]))
    error_message = "The data read guard must only deny."
  }
}

run "deploy_roles_can_verify_bedrock_invocation_logging_is_off" {
  command = apply

  assert {
    condition = alltrue([
      for p in values(aws_iam_policy.read_stack) :
      anytrue([
        for s in jsondecode(p.policy).Statement :
        s.Effect == "Allow" && contains(flatten([s.Action]), "bedrock:GetModelInvocationLoggingConfiguration")
      ])
    ])
    error_message = "Every deploy role must be able to read the Bedrock invocation logging setting the deploy checks."
  }
}

run "boundary_limits_the_function_role" {
  command = apply

  assert {
    condition = alltrue(flatten([
      for b in values(aws_iam_policy.lambda_boundary) : [
        for s in jsondecode(b.policy).Statement : [
          for a in flatten([s.Action]) : contains(["logs", "dynamodb", "s3", "bedrock", "polly"], split(":", a)[0]) && !strcontains(a, "*")
        ]
      ]
    ]))
    error_message = "The boundary may only allow the services the function uses, with explicit actions."
  }

  assert {
    condition = alltrue(flatten([
      for b in values(aws_iam_policy.lambda_boundary) : [
        for s in jsondecode(b.policy).Statement :
        alltrue([for r in flatten([s.Resource]) : r != "*"]) || toset(flatten([s.Action])) == toset(["polly:SynthesizeSpeech"])
      ]
    ]))
    error_message = "Only polly:SynthesizeSpeech may use Resource \"*\" in the boundary."
  }

  assert {
    condition = toset(flatten([
      for s in jsondecode(aws_iam_policy.lambda_boundary["prod"].policy).Statement : flatten([s.Action])
      if startswith(flatten([s.Action])[0], "dynamodb:")
    ])) == toset(["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"])
    error_message = "The boundary must allow exactly the DynamoDB item actions the function uses."
  }

  assert {
    condition = one([
      for s in jsondecode(aws_iam_policy.lambda_boundary["prod"].policy).Statement : s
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
      for s in jsondecode(aws_iam_policy.lambda_boundary["prod"].policy).Statement : flatten([s.Action])
      if startswith(flatten([s.Action])[0], "s3:")
    ])) == toset(["s3:GetObject", "s3:PutObject", "s3:ListBucket"])
    error_message = "The boundary must allow exactly the S3 actions the function uses."
  }

  # A push to an environment's branch can rewrite its function role's inline
  # policy, so the boundary is what limits model spend: the configured
  # model's global inference profile and the foundation model ARNs it routes
  # to (the stack's three-statement shape, infra/iam.tf), never another
  # profile or model.
  assert {
    condition = {
      for e, b in aws_iam_policy.lambda_boundary : e => sort(flatten([
        for s in jsondecode(b.policy).Statement : flatten([s.Resource])
        if anytrue([for a in flatten([s.Action]) : startswith(a, "bedrock:Invoke")])
      ]))
      } == {
      for e in ["dev", "prod"] : e => sort([
        "arn:aws:bedrock:us-east-1:111122223333:inference-profile/global.anthropic.claude-haiku-4-5-20251001-v1:0",
        "arn:aws:bedrock:us-east-1::foundation-model/anthropic.claude-haiku-4-5-20251001-v1:0",
        "arn:aws:bedrock:::foundation-model/anthropic.claude-haiku-4-5-20251001-v1:0",
      ])
    }
    error_message = "Each boundary must allow model invocation only on the configured model's inference profile and its foundation model ARNs."
  }

  assert {
    condition = alltrue(flatten([
      for b in values(aws_iam_policy.lambda_boundary) : [
        for s in jsondecode(b.policy).Statement : [
          for r in flatten([s.Resource]) : !strcontains(r, "*")
        ]
        if anytrue([for a in flatten([s.Action]) : startswith(a, "bedrock:Invoke")])
      ]
    ]))
    error_message = "No boundary may allow model invocation on a wildcard (such as inference-profile/global.* or foundation-model/*)."
  }

  assert {
    condition = toset(flatten([
      for s in jsondecode(aws_iam_policy.lambda_boundary["dev"].policy).Statement : flatten([s.Action])
      if anytrue([for a in flatten([s.Action]) : startswith(a, "bedrock:")])
    ])) == toset(["bedrock:InvokeModel", "bedrock:ApplyGuardrail"])
    error_message = "The boundary may allow only InvokeModel and ApplyGuardrail of Bedrock."
  }

  # ApplyGuardrail on a Standard tier guardrail also needs the guardrail profile
  # in each destination Region; the boundary admits this account's guardrail
  # profiles, in any Region, and its guardrails in the stack's Region.
  assert {
    condition = toset(one([
      for s in jsondecode(aws_iam_policy.lambda_boundary["prod"].policy).Statement : s
      if contains(flatten([s.Action]), "bedrock:ApplyGuardrail")
      ]).Resource) == toset([
      "arn:aws:bedrock:us-east-1:111122223333:guardrail/*",
      "arn:aws:bedrock:*:111122223333:guardrail-profile/*",
    ])
    error_message = "The boundary must allow ApplyGuardrail on this account's guardrails and guardrail profiles only."
  }

  # Each environment's boundary names only that environment's table, bucket
  # and log group, exactly.
  assert {
    condition = {
      for e, b in aws_iam_policy.lambda_boundary : e => sort(flatten([
        for s in jsondecode(b.policy).Statement : flatten([s.Resource]) if contains(["Logs", "Table", "AudioCache", "AudioCacheLookup"], s.Sid)
      ]))
      } == {
      dev = sort([
        "arn:aws:logs:us-east-1:111122223333:log-group:/aws/lambda/phishai-dev-api:log-stream:*",
        "arn:aws:dynamodb:us-east-1:111122223333:table/phishai-dev",
        "arn:aws:s3:::phishai-dev-audio-111122223333/audio/*",
        "arn:aws:s3:::phishai-dev-audio-111122223333/pool-audio/*",
        "arn:aws:s3:::phishai-dev-audio-111122223333",
      ])
      prod = sort([
        "arn:aws:logs:us-east-1:111122223333:log-group:/aws/lambda/phishai-prod-api:log-stream:*",
        "arn:aws:dynamodb:us-east-1:111122223333:table/phishai-prod",
        "arn:aws:s3:::phishai-prod-audio-111122223333/audio/*",
        "arn:aws:s3:::phishai-prod-audio-111122223333/pool-audio/*",
        "arn:aws:s3:::phishai-prod-audio-111122223333",
      ])
    }
    error_message = "Each boundary must name exactly its environment's log group, table and bucket."
  }
}

# The Cognito pre sign-up trigger's boundary is exactly what infra/signin_link.tf
# grants it, on the environment's own log group and pinned pool. Before the pool
# is pinned the ARN names no pool.
run "signin_link_boundary_is_the_triggers_two_calls_and_its_logs" {
  command = apply

  assert {
    condition = jsonencode({
      for e, b in aws_iam_policy.signin_link_boundary : e => [
        for s in jsondecode(b.policy).Statement : { effect = s.Effect, actions = sort(flatten([s.Action])), resource = s.Resource, keys = sort(keys(s)) }
      ]
      }) == jsonencode({
      for e in ["dev", "prod"] : e => [
        {
          effect   = "Allow"
          actions  = ["logs:CreateLogStream", "logs:PutLogEvents"]
          resource = "arn:aws:logs:us-east-1:111122223333:log-group:/aws/lambda/phishai-${e}-signin-link:log-stream:*"
          keys     = ["Action", "Effect", "Resource", "Sid"]
        },
        {
          effect   = "Allow"
          actions  = ["cognito-idp:AdminLinkProviderForUser", "cognito-idp:ListUsers"]
          resource = "arn:aws:cognito-idp:us-east-1:111122223333:userpool/${try(var.stack_resources[e].user_pool_id, "")}"
          keys     = ["Action", "Effect", "Resource", "Sid"]
        },
      ]
    })
    error_message = "The trigger's boundary may allow only its own logs and ListUsers and AdminLinkProviderForUser on the environment's own pool."
  }

  # A plan with social sign-in on refreshes the trigger with the plan role.
  assert {
    condition = alltrue([
      for e, p in aws_iam_role_policy.plan : jsonencode([for s in jsondecode(p.policy).Statement : { effect = s.Effect, resource = s.Resource } if contains(flatten([s.Action]), "lambda:GetFunction")]) == jsonencode([{
        effect                                                                                              = "Allow"
        resource                                                                                            = ["arn:aws:lambda:us-east-1:111122223333:function:phishai-${e}-signin-link", "arn:aws:lambda:us-east-1:111122223333:function:phishai-${e}-signin-link:*"]
      }])
    ])
    error_message = "Each plan role must read its own environment's trigger, and no other function through this policy."
  }

  # Each role carries its own boundary: the API's role can never be created
  # with the trigger's, nor the trigger's with the API's.
  assert {
    condition = alltrue([
      for e, p in aws_iam_role_policy.apply : jsonencode({
        for s in jsondecode(p.policy).Statement : s.Resource => s.Condition.StringEquals["iam:PermissionsBoundary"]
        if try(s.Condition.StringEquals["iam:PermissionsBoundary"], null) != null
        }) == jsonencode({
        "arn:aws:iam::111122223333:role/phishai-${e}-api"         = aws_iam_policy.lambda_boundary[e].arn
        "arn:aws:iam::111122223333:role/phishai-${e}-signin-link" = aws_iam_policy.signin_link_boundary[e].arn
      })
    ])
    error_message = "The API function's role and the sign-in trigger's role must each be created with their own boundary only."
  }
}

run "deploy_roles_manage_only_the_stack_s_scheduled_rules" {
  command = apply

  assert {
    condition = alltrue([
      for action in ["events:PutRule", "events:DeleteRule", "events:PutTargets", "events:RemoveTargets", "events:TagResource", "events:UntagResource", "events:EnableRule", "events:DisableRule"] :
      anytrue([
        for s in jsondecode(aws_iam_role_policy.apply["prod"].policy).Statement :
        s.Effect == "Allow" && contains(flatten([s.Action]), action) && flatten([s.Resource]) == [
          "arn:aws:events:us-east-1:111122223333:rule/phishai-prod-pool-filler",
          "arn:aws:events:us-east-1:111122223333:rule/phishai-prod-health-canary",
        ]
      ])
    ])
    error_message = "The apply role must manage the pool filler and health canary rules, by their exact ARNs only."
  }

  assert {
    condition = alltrue([
      for e in ["dev", "prod"] : alltrue([
        for p in [aws_iam_role_policy.plan[e].policy, aws_iam_role_policy.apply[e].policy, aws_iam_policy.read_stack[e].policy] : alltrue([
          for s in jsondecode(p).Statement : flatten([s.Resource]) == [
            "arn:aws:events:us-east-1:111122223333:rule/phishai-${e}-pool-filler",
            "arn:aws:events:us-east-1:111122223333:rule/phishai-${e}-health-canary",
          ]
          if s.Effect == "Allow" && anytrue([for a in flatten([s.Action]) : startswith(a, "events:")])
        ])
      ])
    ])
    error_message = "Every events permission of a deploy role must name only its own environment's scheduled rules."
  }
}

# Lambda handles a function's environment variables with the caller's
# identity (iam.tf, function_environment_key_actions). The deploy roles may
# use the key only through Lambda and only for their own function's
# environment; the statements are pinned whole, so widening the exemption (a
# wildcard, an IfExists or set operator, another ARN, a third condition, one
# statement holding both conditions) fails here. Dropping
# DenyKeyUseOutsideLambda as redundant fails here too, and must: the
# aws/lambda key policy also allows a direct kms:Decrypt with only the
# function's encryption context and no kms:ViaService, so without that
# statement a deploy role could decrypt its function's environment itself.
run "key_use_is_exempt_only_for_the_own_function_environment_through_lambda" {
  command = apply

  assert {
    condition = alltrue([
      for e, p in aws_iam_role_policy.deny_data_reads_plan : jsonencode([
        for s in jsondecode(p.policy).Statement : s
        if anytrue([for a in flatten([s.Action]) : startswith(a, "kms:")])
        ]) == jsonencode([
        {
          Action    = ["kms:Decrypt", "kms:ReEncrypt*", "kms:GenerateDataKey*"]
          Condition = { StringNotEquals = { "kms:ViaService" = "lambda.us-east-1.amazonaws.com" } }
          Effect    = "Deny"
          Resource  = "*"
          Sid       = "DenyKeyUseOutsideLambda"
        },
        {
          Action    = ["kms:Decrypt", "kms:ReEncrypt*", "kms:GenerateDataKey*"]
          Condition = { StringNotEquals = { "kms:EncryptionContext:aws:lambda:FunctionArn" = "arn:aws:lambda:us-east-1:111122223333:function:phishai-${e}-api" } }
          Effect    = "Deny"
          Resource  = "*"
          Sid       = "DenyKeyUseOutsideOwnFunctionEnvironment"
        },
      ])
    ])
    error_message = "The only key use a deploy role keeps is through Lambda, for its own function's environment, in exactly two Deny statements. Both are needed: the aws/lambda key policy also allows a direct kms:Decrypt with only the function's encryption context (no kms:ViaService), which only DenyKeyUseOutsideLambda refuses."
  }

  # The plan and apply roles carry the same guard.
  assert {
    condition     = alltrue([for e in ["dev", "prod"] : aws_iam_role_policy.deny_data_reads_plan[e].policy == aws_iam_role_policy.deny_data_reads_apply[e].policy])
    error_message = "The plan and apply roles must carry the same data read guard."
  }

  # The blanket deny no longer names a key action (it would deny Lambda's
  # own handling of the environment), and no deploy policy allows one.
  assert {
    condition = alltrue(flatten([
      for p in values(aws_iam_role_policy.deny_data_reads_plan) : [
        for s in jsondecode(p.policy).Statement : !anytrue([for a in flatten([s.Action]) : startswith(a, "kms:")])
        if s.Sid == "DenyDataPlaneReads"
      ]
    ]))
    error_message = "DenyDataPlaneReads must not name KMS actions: they are denied by the two conditional statements."
  }

  assert {
    condition = alltrue(flatten([
      for p in concat(values(aws_iam_role_policy.plan), values(aws_iam_role_policy.apply), values(aws_iam_policy.read_stack), values(aws_iam_policy.lambda_boundary), values(aws_iam_policy.signin_link_boundary)) : [
        for s in jsondecode(p.policy).Statement : !anytrue([for a in flatten([s.Action]) : startswith(a, "kms:")])
        if s.Effect == "Allow"
      ]
    ]))
    error_message = "No deploy role or boundary may allow a KMS action: the AWS managed key's policy is what grants its use through Lambda."
  }
}

run "deploy_roles_manage_the_function_event_invoke_config" {
  command = apply

  assert {
    condition = alltrue([
      for action in ["lambda:PutFunctionEventInvokeConfig", "lambda:UpdateFunctionEventInvokeConfig", "lambda:DeleteFunctionEventInvokeConfig"] :
      anytrue([
        for s in jsondecode(aws_iam_role_policy.apply["prod"].policy).Statement :
        s.Effect == "Allow" && contains(flatten([s.Action]), action) && toset(flatten([s.Resource])) == toset([
          "arn:aws:lambda:us-east-1:111122223333:function:phishai-prod-api",
          "arn:aws:lambda:us-east-1:111122223333:function:phishai-prod-api:*",
        ])
      ])
      ]) && anytrue([
      for s in jsondecode(aws_iam_policy.read_stack["prod"].policy).Statement :
      contains(flatten([s.Action]), "lambda:GetFunctionEventInvokeConfig") && toset(flatten([s.Resource])) == toset([
        "arn:aws:lambda:us-east-1:111122223333:function:phishai-prod-api",
        "arn:aws:lambda:us-east-1:111122223333:function:phishai-prod-api:*",
      ])
    ])
    error_message = "The deploy roles must manage and read the function's event invoke config on the function ARNs only."
  }
}

run "apply_role_manages_the_function_log_metric_filter" {
  command = apply

  assert {
    condition = alltrue([
      for action in ["logs:PutMetricFilter", "logs:DeleteMetricFilter"] :
      anytrue([
        for s in jsondecode(aws_iam_role_policy.apply["prod"].policy).Statement :
        s.Effect == "Allow" && contains(flatten([s.Action]), action) && toset(flatten([s.Resource])) == toset([
          "arn:aws:logs:us-east-1:111122223333:log-group:/aws/lambda/phishai-prod-api",
          "arn:aws:logs:us-east-1:111122223333:log-group:/aws/lambda/phishai-prod-api:*",
          "arn:aws:logs:us-east-1:111122223333:log-group:/aws/apigateway/phishai-prod-access",
          "arn:aws:logs:us-east-1:111122223333:log-group:/aws/apigateway/phishai-prod-access:*",
        ])
      ])
    ])
    error_message = "The apply role must manage metric filters on the stack's own log groups only, by exact name."
  }
}

run "rejects_a_wildcard_guardrail_profile" {
  command = plan

  variables {
    stack_resources = {
      prod = {
        user_pool_id          = "us-east-1_EXAMPLE"
        guardrail_id          = "gr0example"
        http_api_id           = "api0example"
        api_certificate_arn   = "arn:aws:acm:us-east-1:111122223333:certificate/00000000-0000-0000-0000-000000000000"
        guardrail_profile_arn = "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/*"
      }
    }
  }

  expect_failures = [var.stack_resources]
}

run "rejects_stack_resources_for_an_unknown_environment" {
  command = plan

  variables {
    stack_resources = {
      staging = {
        user_pool_id          = "us-east-1_EXAMPLE"
        guardrail_id          = "gr0example"
        http_api_id           = "api0example"
        api_certificate_arn   = "arn:aws:acm:us-east-1:111122223333:certificate/00000000-0000-0000-0000-000000000000"
        guardrail_profile_arn = "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/us.guardrail.v1:0"
      }
    }
  }

  expect_failures = [var.stack_resources]
}

# prod's scope pasted under dev would let the dev apply role change prod.
run "rejects_one_environments_resources_under_another_environment" {
  command = plan

  variables {
    stack_resources = {
      dev = {
        user_pool_id          = "us-east-1_EXAMPLE"
        guardrail_id          = "gr0example"
        http_api_id           = "api0example"
        api_certificate_arn   = "arn:aws:acm:us-east-1:111122223333:certificate/00000000-0000-0000-0000-000000000000"
        guardrail_profile_arn = "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/us.guardrail.v1:0"
      }
      prod = {
        user_pool_id          = "us-east-1_EXAMPLE"
        guardrail_id          = "gr0example"
        http_api_id           = "api0example"
        api_certificate_arn   = "arn:aws:acm:us-east-1:111122223333:certificate/00000000-0000-0000-0000-000000000000"
        guardrail_profile_arn = "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/us.guardrail.v1:0"
      }
    }
  }

  expect_failures = [var.stack_resources]
}

run "apply_roles_can_update_but_never_replace_the_hosting_app" {
  command = apply

  # prod owns the app level settings (infra/environments.json,
  # manageHostingApp) and its main branch.
  assert {
    condition = [
      for s in jsondecode(aws_iam_role_policy.apply["prod"].policy).Statement : s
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
    error_message = "The prod apply role may only update and tag the existing hosting app and its main branch, and start and follow main's builds; it must never create or delete an app or a branch."
  }

  # dev may touch only its own branch: never the app's settings (which reach
  # main) and never main.
  assert {
    condition = [
      for s in jsondecode(aws_iam_role_policy.apply["dev"].policy).Statement : s
      if anytrue([for a in flatten([s.Action]) : startswith(a, "amplify:")])
      ] == [
      {
        Sid      = "HostingBranchSettings"
        Effect   = "Allow"
        Action   = ["amplify:UpdateBranch", "amplify:TagResource", "amplify:UntagResource"]
        Resource = "arn:aws:amplify:us-east-1:111122223333:apps/d0example0app/branches/dev"
      },
      {
        Sid      = "HostingRelease"
        Effect   = "Allow"
        Action   = ["amplify:StartJob", "amplify:GetJob"]
        Resource = "arn:aws:amplify:us-east-1:111122223333:apps/d0example0app/branches/dev/jobs/*"
      },
    ]
    error_message = "The dev apply role may only update and tag the dev branch and start and follow its builds; never the app or another branch."
  }

  assert {
    condition = one([
      for s in jsondecode(aws_iam_policy.read_stack["dev"].policy).Statement : s.Resource if s.Sid == "ReadHostingBranch"
    ]) == ["arn:aws:amplify:us-east-1:111122223333:apps/d0example0app/branches/dev"]
    error_message = "The dev deploy roles may read only the dev branch of the hosting app."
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

run "rejects_invalid_alert_email" {
  command = plan

  variables {
    alert_email = "not-an-email"
  }

  expect_failures = [var.alert_email]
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
      prod = {
        user_pool_id          = "us-east-1_EXAMPLE"
        guardrail_id          = "gr0example"
        http_api_id           = "api0example"
        api_certificate_arn   = "arn:aws:acm:us-east-1:111122223333:certificate/00000000-0000-0000-0000-000000000000"
        guardrail_profile_arn = "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/us.guardrail.v1:0"
      }
      dev = {
        user_pool_id          = "us-east-1_DEVEXAMPLE"
        guardrail_id          = "gr0devexample"
        http_api_id           = "api0devexample"
        api_certificate_arn   = "arn:aws:acm:us-east-1:111122223333:certificate/11111111-1111-1111-1111-111111111111"
        guardrail_profile_arn = "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/us.guardrail.v1:0"
      }
    }
  }

  assert {
    condition = alltrue(flatten([
      for p in concat(values(aws_iam_role_policy.apply), values(aws_iam_policy.apply_stack_resources)) : [
        for s in jsondecode(p.policy).Statement :
        !strcontains(jsonencode(try(s.Condition, {})), "aws:ResourceTag/")
      ]
    ]))
    error_message = "No apply role permission may rest on resource tags, which the role could forge."
  }

  assert {
    condition = alltrue(flatten([
      for p in concat(values(aws_iam_role_policy.apply), values(aws_iam_policy.apply_stack_resources)) : [
        for s in jsondecode(p.policy).Statement : [
          for r in flatten([s.Resource]) : r != "*"
        ]
        if s.Effect == "Allow" && anytrue([for a in flatten([s.Action]) : can(regex("(?i)(tagresource|addtags|tagrole|taglog)", a))])
      ]
    ]))
    error_message = "Tagging actions must name the stack's own resources, never \"*\"."
  }

  assert {
    condition = alltrue(flatten([
      for p in concat(values(aws_iam_role_policy.apply), values(aws_iam_policy.apply_stack_resources)) : [
        for s in jsondecode(p.policy).Statement : [
          for a in flatten([s.Action]) : !contains(["cognito-idp:CreateUserPool", "cognito-idp:DeleteUserPool", "bedrock:CreateGuardrail", "acm:RequestCertificate", "acm:DeleteCertificate", "amplify:CreateApp", "amplify:DeleteApp", "amplify:CreateBranch", "amplify:DeleteBranch"], a)
        ]
        if s.Effect == "Allow"
      ]
    ]))
    error_message = "The apply roles must not create or delete user pools, guardrails, certificates, hosting apps or branches; the owner's first apply creates them."
  }

  assert {
    condition = jsonencode({ for s in jsondecode(aws_iam_policy.apply_stack_resources["prod"].policy).Statement : s.Sid => sort(flatten([s.Resource])) }) == jsonencode({
      UserPool = ["arn:aws:cognito-idp:us-east-1:111122223333:userpool/us-east-1_EXAMPLE"]
      SignInLinkFunction = sort([
        "arn:aws:lambda:us-east-1:111122223333:function:phishai-prod-signin-link",
        "arn:aws:lambda:us-east-1:111122223333:function:phishai-prod-signin-link:*",
      ])
      SignInLinkLogGroup = sort([
        "arn:aws:logs:us-east-1:111122223333:log-group:/aws/lambda/phishai-prod-signin-link",
        "arn:aws:logs:us-east-1:111122223333:log-group:/aws/lambda/phishai-prod-signin-link:*",
      ])
      ReadSignInLinkFunction = sort([
        "arn:aws:lambda:us-east-1:111122223333:function:phishai-prod-signin-link",
        "arn:aws:lambda:us-east-1:111122223333:function:phishai-prod-signin-link:*",
      ])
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
    error_message = "User pool, guardrail, HTTP API, custom domain and certificate permissions must name exactly the prod stack's resources."
  }

  assert {
    condition = jsonencode({ for s in jsondecode(aws_iam_policy.apply_stack_resources["dev"].policy).Statement : s.Sid => sort(flatten([s.Resource])) }) == jsonencode({
      UserPool = ["arn:aws:cognito-idp:us-east-1:111122223333:userpool/us-east-1_DEVEXAMPLE"]
      SignInLinkFunction = sort([
        "arn:aws:lambda:us-east-1:111122223333:function:phishai-dev-signin-link",
        "arn:aws:lambda:us-east-1:111122223333:function:phishai-dev-signin-link:*",
      ])
      SignInLinkLogGroup = sort([
        "arn:aws:logs:us-east-1:111122223333:log-group:/aws/lambda/phishai-dev-signin-link",
        "arn:aws:logs:us-east-1:111122223333:log-group:/aws/lambda/phishai-dev-signin-link:*",
      ])
      ReadSignInLinkFunction = sort([
        "arn:aws:lambda:us-east-1:111122223333:function:phishai-dev-signin-link",
        "arn:aws:lambda:us-east-1:111122223333:function:phishai-dev-signin-link:*",
      ])
      Guardrail = sort([
        "arn:aws:bedrock:us-east-1:111122223333:guardrail/gr0devexample",
        "arn:aws:bedrock:us-east-1:111122223333:guardrail/gr0devexample:*",
        "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/us.guardrail.v1:0",
      ])
      HttpApi = sort([
        "arn:aws:apigateway:us-east-1::/apis/api0devexample",
        "arn:aws:apigateway:us-east-1::/apis/api0devexample/*",
        "arn:aws:apigateway:us-east-1::/domainnames/api-dev.phishai.co",
        "arn:aws:apigateway:us-east-1::/domainnames/api-dev.phishai.co/*",
        "arn:aws:apigateway:us-east-1::/tags/*apis*api0devexample*",
        "arn:aws:apigateway:us-east-1::/tags/*domainnames*api-dev.phishai.co",
      ])
      ApiCertificate = ["arn:aws:acm:us-east-1:111122223333:certificate/11111111-1111-1111-1111-111111111111"]
    })
    error_message = "User pool, guardrail, HTTP API, custom domain and certificate permissions must name exactly the dev stack's resources."
  }

  assert {
    condition     = aws_iam_role_policy_attachment.apply_stack_resources["prod"].role == aws_iam_role.apply["prod"].name && aws_iam_role_policy_attachment.apply_stack_resources["dev"].role == aws_iam_role.apply["dev"].name
    error_message = "Each environment's pinned permissions must be attached to that environment's apply role."
  }
}

# Before the owner's first apply of an environment there is nothing to pin
# to, so its apply role gets no permission on those resource types at all;
# an environment that is pinned does not change that for the others.
run "apply_role_has_no_access_to_unpinned_resource_types" {
  command = apply

  variables {
    stack_resources = {
      dev = {
        user_pool_id          = "us-east-1_DEVEXAMPLE"
        guardrail_id          = "gr0devexample"
        http_api_id           = "api0devexample"
        api_certificate_arn   = "arn:aws:acm:us-east-1:111122223333:certificate/11111111-1111-1111-1111-111111111111"
        guardrail_profile_arn = "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/us.guardrail.v1:0"
      }
    }
  }

  assert {
    condition     = toset(keys(aws_iam_policy.apply_stack_resources)) == toset(["dev"]) && toset(keys(aws_iam_role_policy_attachment.apply_stack_resources)) == toset(["dev"])
    error_message = "Only an environment with stack_resources may have user pool, guardrail, HTTP API or certificate permissions."
  }

  assert {
    condition = alltrue(flatten([
      for p in values(aws_iam_role_policy.apply) : [
        for s in jsondecode(p.policy).Statement : [
          for a in flatten([s.Action]) : !contains(["cognito-idp", "apigateway", "acm"], split(":", a)[0]) && !strcontains(a, "Guardrail")
        ]
        if s.Effect == "Allow"
      ]
    ]))
    error_message = "The base apply policies must not touch user pools, guardrails, HTTP APIs or certificates."
  }

  assert {
    condition = alltrue(flatten([
      for s in jsondecode(aws_iam_policy.read_stack["prod"].policy).Statement : [
        for a in flatten([s.Action]) : !contains(["cognito-idp", "apigateway", "acm"], split(":", a)[0]) && !strcontains(a, "Guardrail")
      ]
    ]))
    error_message = "Without stack_resources the prod read policy must not read user pools, guardrails, HTTP APIs or certificates."
  }

  assert {
    condition     = toset(aws_iam_role_policy_attachments_exclusive.apply["prod"].policy_arns) == toset([aws_iam_policy.read_stack["prod"].arn]) && toset(aws_iam_role_policy_attachments_exclusive.apply["dev"].policy_arns) == toset([aws_iam_policy.read_stack["dev"].arn, aws_iam_policy.apply_stack_resources["dev"].arn])
    error_message = "Each apply role must hold read-stack and, once its environment is pinned, only its own pinned resources policy."
  }
}

run "rejects_malformed_stack_resources" {
  command = plan

  variables {
    stack_resources = {
      prod = {
        user_pool_id          = "*"
        guardrail_id          = "gr0example"
        http_api_id           = "api0example"
        api_certificate_arn   = "arn:aws:acm:us-east-1:111122223333:certificate/00000000-0000-0000-0000-000000000000"
        guardrail_profile_arn = "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/us.guardrail.v1:0"
      }
    }
  }

  expect_failures = [var.stack_resources]
}

run "rejects_wildcard_api_id" {
  command = plan

  variables {
    stack_resources = {
      prod = {
        user_pool_id          = "us-east-1_EXAMPLE"
        guardrail_id          = "gr0example"
        http_api_id           = "*"
        api_certificate_arn   = "arn:aws:acm:us-east-1:111122223333:certificate/00000000-0000-0000-0000-000000000000"
        guardrail_profile_arn = "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/us.guardrail.v1:0"
      }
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
      prod = {
        user_pool_id          = "us-east-1_EXAMPLE"
        guardrail_id          = "gr0example"
        http_api_id           = "api0example"
        api_certificate_arn   = "arn:aws:acm:us-east-1:111122223333:certificate/00000000-0000-0000-0000-000000000000"
        guardrail_profile_arn = "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/us.guardrail.v1:0"
      }
    }
  }

  # No AWS managed policy (ReadOnlyAccess or any other): the roles hold only
  # the policies this file asserts, and bootstrap removes any other.
  assert {
    condition     = toset(aws_iam_role_policy_attachments_exclusive.plan["prod"].policy_arns) == toset([aws_iam_policy.read_stack["prod"].arn]) && toset(aws_iam_role_policy_attachments_exclusive.apply["prod"].policy_arns) == toset([aws_iam_policy.read_stack["prod"].arn, aws_iam_policy.apply_stack_resources["prod"].arn])
    error_message = "The deploy roles may hold no managed policy but read-stack (and, for the apply role, its pinned stack resources policy): no AWS managed policy."
  }

  # IAM caps the inline policies of one role at 10,240 characters in total
  # and a managed policy at 6,144 (whitespace not counted; jsonencode writes
  # none).
  # https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_iam-quotas.html
  assert {
    condition = alltrue([
      for e in keys(aws_iam_role.plan) : (
        length(aws_iam_role_policy.plan[e].policy) + length(aws_iam_role_policy.deny_data_reads_plan[e].policy) <= 10240 &&
        length(aws_iam_role_policy.apply[e].policy) + length(aws_iam_role_policy.deny_data_reads_apply[e].policy) <= 10240 &&
        length(aws_iam_policy.read_stack[e].policy) <= 6144
      )
    ]) && length(aws_iam_policy.apply_stack_resources["prod"].policy) <= 6144
    error_message = "Deploy role policies must fit IAM's limits: 10,240 characters of inline policy per role, 6,144 per managed policy."
  }

  assert {
    condition = alltrue([
      for e in keys(aws_iam_role.plan) : (
        toset(aws_iam_role_policies_exclusive.plan[e].policy_names) == toset(["terraform-plan", "deny-data-reads"]) &&
        toset(aws_iam_role_policies_exclusive.apply[e].policy_names) == toset(["terraform-apply", "deny-data-reads"])
      )
    ])
    error_message = "The deploy roles must hold exactly their own inline policies."
  }

  assert {
    condition = alltrue([
      for e in keys(aws_iam_role.plan) :
      aws_iam_role_policy_attachment.read_stack_plan[e].policy_arn == aws_iam_policy.read_stack[e].arn && aws_iam_role_policy_attachment.read_stack_apply[e].policy_arn == aws_iam_policy.read_stack[e].arn && aws_iam_role_policy.deny_data_reads_plan[e].policy == aws_iam_role_policy.deny_data_reads_apply[e].policy
    ])
    error_message = "Both deploy roles of an environment must read through its read policy and carry the same data read guard."
  }

  assert {
    condition = alltrue(flatten([
      for p in values(aws_iam_policy.read_stack) : [
        for s in jsondecode(p.policy).Statement : [
          for a in flatten([s.Action]) : s.Effect == "Allow" && !strcontains(a, "*") && !strcontains(a, "?")
        ]
      ]
    ]))
    error_message = "The read policies must only allow, and only exact actions."
  }

  # Each read names exactly the stack's resources.
  assert {
    condition = jsonencode({ for s in jsondecode(aws_iam_policy.read_stack["prod"].policy).Statement : s.Sid => sort(flatten([s.Resource])) }) == jsonencode({
      ReadTable                    = ["arn:aws:dynamodb:us-east-1:111122223333:table/phishai-prod"]
      ReadAudioBucketConfiguration = ["arn:aws:s3:::phishai-prod-audio-111122223333"]
      ReadFunction = sort([
        "arn:aws:lambda:us-east-1:111122223333:function:phishai-prod-api",
        "arn:aws:lambda:us-east-1:111122223333:function:phishai-prod-api:*",
      ])
      ReadFunctionRole     = sort(["arn:aws:iam::111122223333:role/phishai-prod-api", "arn:aws:iam::111122223333:role/phishai-prod-signin-link"])
      ReadFunctionBoundary = sort(["arn:aws:iam::111122223333:policy/phishai-prod-lambda-boundary", "arn:aws:iam::111122223333:policy/phishai-prod-signin-link-boundary"])
      ReadLogGroups = sort([
        "arn:aws:logs:us-east-1:111122223333:log-group:/aws/lambda/phishai-prod-api",
        "arn:aws:logs:us-east-1:111122223333:log-group:/aws/lambda/phishai-prod-api:*",
        "arn:aws:logs:us-east-1:111122223333:log-group:/aws/apigateway/phishai-prod-access",
        "arn:aws:logs:us-east-1:111122223333:log-group:/aws/apigateway/phishai-prod-access:*",
        "arn:aws:logs:us-east-1:111122223333:log-group:/aws/lambda/phishai-prod-signin-link",
        "arn:aws:logs:us-east-1:111122223333:log-group:/aws/lambda/phishai-prod-signin-link:*",
      ])
      ReadAlarms = sort([
        "arn:aws:cloudwatch:us-east-1:111122223333:alarm:phishai-prod-api-errors",
        "arn:aws:cloudwatch:us-east-1:111122223333:alarm:phishai-prod-api-throttles",
        "arn:aws:cloudwatch:us-east-1:111122223333:alarm:phishai-prod-api-5xx",
        "arn:aws:cloudwatch:us-east-1:111122223333:alarm:phishai-prod-upstream-model-failures",
        "arn:aws:cloudwatch:us-east-1:111122223333:alarm:phishai-prod-pool-filler-failures",
        "arn:aws:cloudwatch:us-east-1:111122223333:alarm:phishai-prod-pool-items-unverified",
        "arn:aws:cloudwatch:us-east-1:111122223333:alarm:phishai-prod-waitlist-near-capacity",
        "arn:aws:cloudwatch:us-east-1:111122223333:alarm:phishai-prod-waitlist-daily-limit-reached",
      ])
      ReadScheduledRules = sort([
        "arn:aws:events:us-east-1:111122223333:rule/phishai-prod-pool-filler",
        "arn:aws:events:us-east-1:111122223333:rule/phishai-prod-health-canary",
      ])
      ReadAlertsTopic = sort([
        "arn:aws:sns:us-east-1:111122223333:phishai-prod-alerts",
        "arn:aws:sns:us-east-1:111122223333:phishai-prod-alerts:*",
      ])
      ReadHostedZone = ["arn:aws:route53:::hostedzone/Z0EXAMPLE0ZONE"]
      ReadHostingBranch = sort([
        "arn:aws:amplify:us-east-1:111122223333:apps/d0example0app",
        "arn:aws:amplify:us-east-1:111122223333:apps/d0example0app/branches/main",
      ])
      ReadUnscopableMetadata = ["*"]
      ReadUserPool           = ["arn:aws:cognito-idp:us-east-1:111122223333:userpool/us-east-1_EXAMPLE"]
      ReadUserPoolDomain     = ["*"]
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
  # each is on the allowlist of run no_deploy_role_holds_an_unscopable_write.
  assert {
    condition = toset(flatten([
      for p in concat(values(aws_iam_role_policy.plan), values(aws_iam_role_policy.apply), values(aws_iam_policy.read_stack), values(aws_iam_policy.apply_stack_resources)) : [
        for s in jsondecode(p.policy).Statement : flatten([s.Action])
        if s.Effect == "Allow" && contains(flatten([s.Resource]), "*")
      ]
      ])) == toset([
      "bedrock:GetModelInvocationLoggingConfiguration",
      "iam:ListPolicies",
      "logs:DescribeLogGroups",
      "route53:ListHostedZones",
      "cognito-idp:DescribeUserPoolDomain",
      "logs:DescribeResourcePolicies",
      "logs:GetLogDelivery",
      "logs:ListLogDeliveries",
      "logs:CreateLogDelivery",
      "logs:UpdateLogDelivery",
      "logs:DeleteLogDelivery",
    ])
    error_message = "Only reads without resource-level permissions (and the permission-only log delivery actions HTTP API access logging checks) may be allowed on every resource."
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
        "lambda:GetFunction" = [
          "arn:aws:lambda:us-east-1:111122223333:function:phishai-prod-api",
          "arn:aws:lambda:us-east-1:111122223333:function:phishai-prod-api:*",
          "arn:aws:lambda:us-east-1:111122223333:function:phishai-prod-signin-link",
          "arn:aws:lambda:us-east-1:111122223333:function:phishai-prod-signin-link:*",
        ]
        "lambda:GetLayerVersion"   = []
        "lambda:InvokeFunction"    = []
        "logs:GetLogEvents"        = []
        "logs:FilterLogEvents"     = []
        "logs:StartQuery"          = []
        "logs:GetQueryResults"     = []
        "logs:GetLogRecord"        = []
        "logs:StartLiveTail"       = []
        "logs:Unmask"              = []
        "cognito-idp:ListUsers"    = []
        "cognito-idp:AdminGetUser" = []
        "sqs:ReceiveMessage"       = []
        "kinesis:GetRecords"       = []
      } :
      alltrue(flatten([
        for p in [aws_iam_role_policy.plan["prod"].policy, aws_iam_role_policy.apply["prod"].policy, aws_iam_policy.read_stack["prod"].policy, aws_iam_policy.apply_stack_resources["prod"].policy] : [
          for s in jsondecode(p).Statement : [
            for r in flatten([s.Resource]) : contains(exempt, r)
          ]
          if s.Effect == "Allow" && anytrue([
            for a in flatten([s.Action]) : can(regex("(?i)^${replace(replace(a, "*", ".*"), "?", ".")}$", action))
          ])
        ]
      ])) &&
      anytrue([
        for s in jsondecode(aws_iam_role_policy.deny_data_reads_plan["prod"].policy).Statement :
        s.Effect == "Deny" &&
        (try(s.Resource, null) == "*" || toset(flatten([try(s.NotResource, [])])) == toset(exempt)) &&
        anytrue([for a in flatten([s.Action]) : can(regex("(?i)^${replace(replace(a, "*", ".*"), "?", ".")}$", action))])
      ])
    ])
    error_message = "A deploy role may read data only from this environment's state objects and the stack's own function, and the data read guard must deny every other data plane read."
  }
}

# The roles of one environment can neither change nor read another
# environment's resources, nor the legacy phishai-dev-* stack still in the
# account (infra/README.md, Legacy resources). Every resource an allowed
# statement names is matched as IAM matches it (* is any text) against the
# other environment's exact ARNs, its state and its API host, and the legacy
# ARNs.
run "environments_cannot_touch_each_other_or_the_legacy_stack" {
  command = apply

  variables {
    stack_resources = {
      prod = {
        user_pool_id          = "us-east-1_EXAMPLE"
        guardrail_id          = "gr0example"
        http_api_id           = "api0example"
        api_certificate_arn   = "arn:aws:acm:us-east-1:111122223333:certificate/00000000-0000-0000-0000-000000000000"
        guardrail_profile_arn = "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/us.guardrail.v1:0"
      }
      dev = {
        user_pool_id          = "us-east-1_DEVEXAMPLE"
        guardrail_id          = "gr0devexample"
        http_api_id           = "api0devexample"
        api_certificate_arn   = "arn:aws:acm:us-east-1:111122223333:certificate/11111111-1111-1111-1111-111111111111"
        guardrail_profile_arn = "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/us.guardrail.v1:0"
      }
    }
  }

  assert {
    condition = alltrue(flatten([
      for e, others in {
        dev = [
          "arn:aws:dynamodb:us-east-1:111122223333:table/phishai-prod",
          "arn:aws:s3:::phishai-prod-audio-111122223333",
          "arn:aws:s3:::phishai-prod-audio-111122223333/audio/x.mp3",
          "arn:aws:s3:::phishai-prod-audio-111122223333/pool-audio/practice/x.mp3",
          "arn:aws:lambda:us-east-1:111122223333:function:phishai-prod-api",
          "arn:aws:iam::111122223333:role/phishai-prod-api",
          "arn:aws:iam::111122223333:policy/phishai-prod-lambda-boundary",
          "arn:aws:logs:us-east-1:111122223333:log-group:/aws/lambda/phishai-prod-api",
          "arn:aws:logs:us-east-1:111122223333:log-group:/aws/apigateway/phishai-prod-access",
          "arn:aws:sns:us-east-1:111122223333:phishai-prod-alerts",
          "arn:aws:cloudwatch:us-east-1:111122223333:alarm:phishai-prod-api-errors",
          "arn:aws:events:us-east-1:111122223333:rule/phishai-prod-pool-filler",
          "arn:aws:amplify:us-east-1:111122223333:apps/d0example0app",
          "arn:aws:amplify:us-east-1:111122223333:apps/d0example0app/branches/main",
          "arn:aws:amplify:us-east-1:111122223333:apps/d0example0app/branches/main/jobs/0000000001",
          "arn:aws:s3:::phishai-tfstate-111122223333/phishai/prod/terraform.tfstate",
          "arn:aws:cognito-idp:us-east-1:111122223333:userpool/us-east-1_EXAMPLE",
          "arn:aws:bedrock:us-east-1:111122223333:guardrail/gr0example",
          "arn:aws:apigateway:us-east-1::/apis/api0example",
          "arn:aws:apigateway:us-east-1::/domainnames/api.phishai.co",
          "arn:aws:acm:us-east-1:111122223333:certificate/00000000-0000-0000-0000-000000000000",
          # The legacy stack, whose names start with phishai-dev-.
          "arn:aws:lambda:us-east-1:111122223333:function:phishai-dev-backend",
          "arn:aws:iam::111122223333:role/phishai-dev-lambda-role",
          "arn:aws:iam::111122223333:policy/phishai-dev-lambda-custom",
          "arn:aws:logs:us-east-1:111122223333:log-group:/aws/lambda/phishai-dev-backend",
          "arn:aws:logs:us-east-1:111122223333:log-group:/aws/lambda/phishai-dev-backend:*",
          "arn:aws:dynamodb:us-east-1:111122223333:table/phishai-dev-interactions",
          "arn:aws:s3:::phishai-dev-audio-files",
        ]
        prod = [
          "arn:aws:dynamodb:us-east-1:111122223333:table/phishai-dev",
          "arn:aws:s3:::phishai-dev-audio-111122223333",
          "arn:aws:lambda:us-east-1:111122223333:function:phishai-dev-api",
          "arn:aws:iam::111122223333:role/phishai-dev-api",
          "arn:aws:iam::111122223333:policy/phishai-dev-lambda-boundary",
          "arn:aws:logs:us-east-1:111122223333:log-group:/aws/lambda/phishai-dev-api",
          "arn:aws:sns:us-east-1:111122223333:phishai-dev-alerts",
          "arn:aws:cloudwatch:us-east-1:111122223333:alarm:phishai-dev-api-errors",
          "arn:aws:events:us-east-1:111122223333:rule/phishai-dev-pool-filler",
          "arn:aws:amplify:us-east-1:111122223333:apps/d0example0app/branches/dev",
          "arn:aws:amplify:us-east-1:111122223333:apps/d0example0app/branches/dev/jobs/0000000001",
          "arn:aws:s3:::phishai-tfstate-111122223333/phishai/dev/terraform.tfstate",
          "arn:aws:cognito-idp:us-east-1:111122223333:userpool/us-east-1_DEVEXAMPLE",
          "arn:aws:bedrock:us-east-1:111122223333:guardrail/gr0devexample",
          "arn:aws:apigateway:us-east-1::/apis/api0devexample",
          "arn:aws:apigateway:us-east-1::/domainnames/api-dev.phishai.co",
          "arn:aws:acm:us-east-1:111122223333:certificate/11111111-1111-1111-1111-111111111111",
          "arn:aws:lambda:us-east-1:111122223333:function:phishai-dev-backend",
        ]
        } : [
        for p in [aws_iam_role_policy.plan[e].policy, aws_iam_role_policy.apply[e].policy, aws_iam_policy.read_stack[e].policy, aws_iam_policy.apply_stack_resources[e].policy] : [
          for s in jsondecode(p).Statement : [
            for r in flatten([s.Resource]) : [
              for other in others : !can(regex("^${replace(replace(r, ".", "\\."), "*", ".*")}$", other))
            ]
          ]
          if s.Effect == "Allow" && !contains(flatten([s.Resource]), "*")
        ]
      ]
    ]))
    error_message = "An environment's deploy roles must not name any resource of another environment, nor the legacy phishai-dev-* resources."
  }

  # The function code deny exempts only the environment's own function, so a
  # broader policy could still never read another function's code.
  assert {
    condition = alltrue([
      for e, p in aws_iam_role_policy.deny_data_reads_apply :
      toset(one([for s in jsondecode(p.policy).Statement : s.NotResource if s.Sid == "DenyOtherFunctionsCode"])) == toset([
        "arn:aws:lambda:us-east-1:111122223333:function:phishai-${e}-api",
        "arn:aws:lambda:us-east-1:111122223333:function:phishai-${e}-api:*",
        "arn:aws:lambda:us-east-1:111122223333:function:phishai-${e}-signin-link",
        "arn:aws:lambda:us-east-1:111122223333:function:phishai-${e}-signin-link:*",
      ]) &&
      one([for s in jsondecode(p.policy).Statement : s.NotResource if s.Sid == "DenyObjectReadsOutsideState"]) == "arn:aws:s3:::phishai-tfstate-111122223333/phishai/${e}/*"
    ])
    error_message = "Each environment's data read guard must exempt only its own functions and its own state prefix."
  }
}

# No deploy role of any environment may hold a write that IAM cannot scope
# to a resource: such a grant reaches every other project in the shared
# account. An Allow on "*" (or on a whole service in a Region and account)
# may carry only the actions below, each justified:
#
# Read only metadata, no resource-level permissions in the Service
# Authorization Reference, and none returns data:
#   bedrock:GetModelInvocationLoggingConfiguration  the deploy's logging guard
#   iam:ListPolicies                                data.aws_iam_policy by name; names and ARNs only
#   logs:DescribeLogGroups                          log group names and settings, never events
#   route53:ListHostedZones                         data.aws_route53_zone by name; zone names
#   logs:DescribeResourcePolicies                   listed by API Gateway for HTTP API access logging
#                                                   (apply role only); policy documents, never events
#   logs:GetLogDelivery, logs:ListLogDeliveries     permission-only reads of log delivery configuration
#
# Permission-only writes: "not directly invocable through any API
# operation" (Service Authorization Reference, CloudWatch Logs), so the role
# can exercise them only through a service it may call that sets up a log
# delivery for it, and the only such call it may make is API Gateway on its
# own HTTP API's stage (local.http_api_arns). AWS requires
# logs:CreateLogDelivery for HTTP API access logging even when the log
# group's resource policy already exists; Update and Delete follow the
# stage's access log settings. Apply role only.
#   logs:CreateLogDelivery, logs:UpdateLogDelivery, logs:DeleteLogDelivery
#
# The CloudWatch Logs resource policy that lets the log delivery service
# write the stage's access logs is account wide state, so the owner creates
# it in bootstrap (aws_cloudwatch_log_resource_policy.api_access_log_delivery)
# and no deploy role may put or delete any resource policy.
run "no_deploy_role_holds_an_unscopable_write" {
  command = apply

  variables {
    stack_resources = {
      prod = {
        user_pool_id          = "us-east-1_EXAMPLE"
        guardrail_id          = "gr0example"
        http_api_id           = "api0example"
        api_certificate_arn   = "arn:aws:acm:us-east-1:111122223333:certificate/00000000-0000-0000-0000-000000000000"
        guardrail_profile_arn = "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/us.guardrail.v1:0"
      }
      dev = {
        user_pool_id          = "us-east-1_DEVEXAMPLE"
        guardrail_id          = "gr0devexample"
        http_api_id           = "api0devexample"
        api_certificate_arn   = "arn:aws:acm:us-east-1:111122223333:certificate/11111111-1111-1111-1111-111111111111"
        guardrail_profile_arn = "arn:aws:bedrock:us-east-1:111122223333:guardrail-profile/us.guardrail.v1:0"
      }
    }
  }

  assert {
    condition = alltrue(flatten([
      for p in concat(values(aws_iam_role_policy.plan), values(aws_iam_role_policy.apply), values(aws_iam_policy.read_stack), values(aws_iam_policy.apply_stack_resources)) : [
        for s in jsondecode(p.policy).Statement : [
          for a in flatten([s.Action]) : contains([
            "bedrock:GetModelInvocationLoggingConfiguration",
            "iam:ListPolicies",
            "logs:DescribeLogGroups",
            "route53:ListHostedZones",
            "cognito-idp:DescribeUserPoolDomain",
            "logs:DescribeResourcePolicies",
            "logs:GetLogDelivery",
            "logs:ListLogDeliveries",
            "logs:CreateLogDelivery",
            "logs:UpdateLogDelivery",
            "logs:DeleteLogDelivery",
          ], a)
        ]
        if s.Effect == "Allow" && anytrue([for r in flatten([try(s.Resource, [])]) : r == "*" || can(regex("^arn:[^:]*:[^:]*:[^:]*:[^:]*:\\*$", r))])
      ]
    ]))
    error_message = "A deploy role may hold an action that cannot be scoped to a resource only if it is on the justified allowlist: read only metadata, or a permission-only log delivery action."
  }

  # The permission-only log delivery writes and the resource policy read are
  # the apply role's only; the plan role and the read policy never hold them.
  assert {
    condition = alltrue(flatten([
      for p in concat(values(aws_iam_role_policy.plan), values(aws_iam_policy.read_stack), values(aws_iam_policy.apply_stack_resources)) : [
        for s in jsondecode(p.policy).Statement : [
          for a in flatten([s.Action]) : !contains(["logs:CreateLogDelivery", "logs:UpdateLogDelivery", "logs:DeleteLogDelivery", "logs:DescribeResourcePolicies"], a)
        ]
      ]
    ]))
    error_message = "Only the apply role may hold the log delivery actions HTTP API access logging checks."
  }

  # No role may change a CloudWatch Logs resource or account policy, or any
  # newer log delivery resource, by any action pattern.
  assert {
    condition = alltrue(flatten([
      for p in concat(values(aws_iam_role_policy.plan), values(aws_iam_role_policy.apply), values(aws_iam_policy.read_stack), values(aws_iam_policy.apply_stack_resources)) : [
        for s in jsondecode(p.policy).Statement : [
          for a in flatten([s.Action]) : [
            for forbidden in ["logs:PutResourcePolicy", "logs:DeleteResourcePolicy", "logs:PutAccountPolicy", "logs:DeleteAccountPolicy", "logs:PutDeliverySource", "logs:PutDeliveryDestination", "logs:PutDeliveryDestinationPolicy", "logs:CreateDelivery", "logs:DeleteDelivery"] :
            !can(regex("(?i)^${replace(replace(a, "*", ".*"), "?", ".")}$", forbidden))
          ]
        ]
        if s.Effect == "Allow"
      ]
    ]))
    error_message = "No deploy role may put or delete a CloudWatch Logs resource or account policy, or a delivery source, destination or delivery: they are account wide."
  }

  assert {
    condition = alltrue([
      for p in values(aws_iam_role_policy.apply) : anytrue([
        for s in jsondecode(p.policy).Statement :
        s.Effect == "Deny" && s.Resource == "*" && toset(flatten([s.Action])) == toset(["logs:PutResourcePolicy", "logs:DeleteResourcePolicy"])
      ])
    ])
    error_message = "Every apply role must be explicitly denied putting or deleting CloudWatch Logs resource policies, so a broader policy attached later still cannot."
  }
}

# The one time, account level setup that lets each environment's HTTP API
# stage deliver access logs to its own log group: the resource policy AWS
# would otherwise create with PutResourcePolicy at the first stage update
# (CloudWatch Logs User Guide, Logs sent to CloudWatch Logs), created here by
# the owner with exactly that shape and only that environment's log group.
run "api_access_log_delivery_is_allowed_by_the_owner_per_environment" {
  command = apply

  assert {
    condition     = toset(keys(aws_cloudwatch_log_resource_policy.api_access_log_delivery)) == toset(["dev", "prod"])
    error_message = "Every provisioned environment needs its access log delivery policy."
  }

  assert {
    condition = {
      for e, p in aws_cloudwatch_log_resource_policy.api_access_log_delivery : e => {
        name     = p.policy_name
        document = jsondecode(p.policy_document)
      }
      } == {
      for e in ["dev", "prod"] : e => {
        name = "phishai-${e}-api-access-log-delivery"
        document = {
          Version = "2012-10-17"
          Statement = [
            {
              Sid       = "AWSLogDeliveryWrite20150319"
              Effect    = "Allow"
              Principal = { Service = ["delivery.logs.amazonaws.com"] }
              Action    = ["logs:CreateLogStream", "logs:PutLogEvents"]
              Resource  = ["arn:aws:logs:us-east-1:111122223333:log-group:/aws/apigateway/phishai-${e}-access:log-stream:*"]
              Condition = {
                StringEquals = { "aws:SourceAccount" = ["111122223333"] }
                ArnLike      = { "aws:SourceArn" = ["arn:aws:logs:us-east-1:111122223333:*"] }
              }
            },
          ]
        }
      }
    }
    error_message = "Each environment's access log delivery policy must let only the log delivery service of this account write log streams of that environment's API access log group."
  }
}

# The model the boundary admits has the stack's shape (a global inference
# profile); anything else would leave the function unable to call it.
run "rejects_a_model_that_is_not_a_global_inference_profile" {
  command = plan

  variables {
    model_id = "anthropic.claude-haiku-4-5-20251001-v1:0"
  }

  expect_failures = [var.model_id]
}

run "rejects_a_wildcard_model" {
  command = plan

  variables {
    model_id = "global.anthropic.*"
  }

  expect_failures = [var.model_id]
}
