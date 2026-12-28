# Which environments bootstrap provisions, and what keeps them apart.
#
# The default of variable environments is dev and prod (prod was added by its
# cutover's step 2, infra/README.md, First deploy of prod). This file pins the
# default, that an environment that is not listed gets no role, policy or
# boundary at all (a run with environments = ["dev"], the shape bootstrap had
# until the cutover), and the isolation of the environments from each other:
# each environment's roles trust only its own branch (prod's only main and
# only through the production GitHub environment), and no environment's grant
# names another environment's or a legacy resource. The full permission
# assertions are in bootstrap.tftest.hcl.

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

# Distinct ARNs, so a policy that names the wrong environment's boundary or
# read policy cannot pass by two policies sharing a mocked ARN.
override_resource {
  target = aws_iam_policy.lambda_boundary["dev"]
  values = { arn = "arn:aws:iam::111122223333:policy/phishai-dev-lambda-boundary" }
}

override_resource {
  target = aws_iam_policy.lambda_boundary["prod"]
  values = { arn = "arn:aws:iam::111122223333:policy/phishai-prod-lambda-boundary" }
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
  target = aws_iam_policy.read_stack["prod"]
  values = { arn = "arn:aws:iam::111122223333:policy/github-phishai-prod-read-stack" }
}

# No environments variable: the default.
variables {
  github_repository    = "example-owner/example-repo"
  github_repository_id = 123456789
  amplify_app_id       = "d0example0app"
  alert_email          = "alerts@example.com"
}

run "the_default_provisions_dev_and_prod" {
  command = apply

  assert {
    condition     = var.environments == toset(["dev", "prod"])
    error_message = "Bootstrap must provision dev and prod by default."
  }

  assert {
    condition = alltrue([
      for resources in [
        keys(aws_iam_role.plan),
        keys(aws_iam_role.apply),
        keys(aws_iam_policy.lambda_boundary),
        keys(aws_iam_policy.signin_link_boundary),
        keys(aws_iam_policy.read_stack),
        keys(aws_iam_role_policy.plan),
        keys(aws_iam_role_policy.apply),
        keys(aws_iam_role_policy.deny_data_reads_plan),
        keys(aws_iam_role_policy.deny_data_reads_apply),
        keys(aws_iam_role_policy_attachment.read_stack_plan),
        keys(aws_iam_role_policy_attachment.read_stack_apply),
        keys(aws_iam_role_policy_attachments_exclusive.plan),
        keys(aws_iam_role_policy_attachments_exclusive.apply),
        keys(aws_iam_role_policies_exclusive.plan),
        keys(aws_iam_role_policies_exclusive.apply),
        keys(aws_cloudwatch_log_resource_policy.api_access_log_delivery),
      ] : toset(resources) == toset(["dev", "prod"])
    ])
    error_message = "Bootstrap must create every per environment role, policy, boundary and access log delivery policy for dev and prod, and for nothing else."
  }

  assert {
    condition = alltrue([
      for outputs in [output.plan_role_arns, output.apply_role_arns, output.lambda_boundary_policy_arns, output.signin_link_boundary_policy_arns] : toset(keys(outputs)) == toset(["dev", "prod"])
    ])
    error_message = "The role and boundary outputs must name dev and prod, and nothing else."
  }

  # Before an environment is pinned (variable stack_resources: its first
  # apply has not happened yet) its apply role holds its read policy and
  # nothing else attached, and its inline policy grants nothing on user
  # pools, guardrails, HTTP APIs or certificates.
  assert {
    condition     = length(aws_iam_policy.apply_stack_resources) == 0
    error_message = "Nothing is pinned by default, so no environment may hold an apply_stack_resources policy."
  }

  assert {
    condition = alltrue([
      for e in ["dev", "prod"] :
      toset(aws_iam_role_policy_attachments_exclusive.apply[e].policy_arns) == toset([aws_iam_policy.read_stack[e].arn])
    ])
    error_message = "An unpinned apply role must hold only its own read policy."
  }

  assert {
    condition = alltrue(flatten([
      for e in ["dev", "prod"] : [
        for s in jsondecode(aws_iam_role_policy.apply[e].policy).Statement : [
          for a in flatten([s.Action]) : !contains(["cognito-idp", "apigateway", "acm"], split(":", a)[0]) && !strcontains(a, "Guardrail")
        ]
        if s.Effect == "Allow"
      ]
    ]))
    error_message = "An unpinned apply role must not be allowed anything on user pools, guardrails, HTTP APIs or certificates."
  }

  # The read policy both roles of an unpinned environment hold reads none of
  # them either (the pinned reads arrive with the pin). Not vacuous: the
  # policy does read the environment's own table.
  assert {
    condition = alltrue(flatten([
      for e in ["dev", "prod"] : [
        for s in jsondecode(aws_iam_policy.read_stack[e].policy).Statement : [
          for a in flatten([s.Action]) : !contains(["cognito-idp", "apigateway", "acm"], split(":", a)[0]) && !strcontains(a, "Guardrail")
        ]
      ]
    ]))
    error_message = "An unpinned environment's read policy must not read user pools, guardrails, HTTP APIs or certificates."
  }

  assert {
    condition = alltrue([
      for e in ["dev", "prod"] : anytrue(flatten([
        for s in jsondecode(aws_iam_policy.read_stack[e].policy).Statement : [for a in flatten([s.Action]) : startswith(a, "dynamodb:")]
      ]))
    ])
    error_message = "Each environment's read policy must read its own table (the pinned reads assertion above is not vacuous)."
  }

  # The one intended change to dev when prod is added: the apply roles' deny
  # of boundary changes names exactly the boundaries of dev's and prod's two roles, in
  # both environments' apply policies (a Deny grants nothing).
  assert {
    condition = alltrue([
      for e in ["dev", "prod"] : (
        length(distinct(concat(values(aws_iam_policy.lambda_boundary)[*].arn, values(aws_iam_policy.signin_link_boundary)[*].arn))) == 4 &&
        sort(flatten([one([for s in jsondecode(aws_iam_role_policy.apply[e].policy).Statement : s if s.Sid == "DenyBoundaryChanges"]).Resource])) == sort(concat(values(aws_iam_policy.lambda_boundary)[*].arn, values(aws_iam_policy.signin_link_boundary)[*].arn))
      )
    ])
    error_message = "Each apply role's DenyBoundaryChanges must name exactly dev's and prod's boundaries."
  }

  # Each environment's roles trust only its own branch; a role trusting the
  # other's branch or GitHub environment would let one environment's run
  # assume the other's role. (The exact conditions are in bootstrap.tftest.hcl.)
  assert {
    condition = alltrue(concat(
      [
        for r in concat([aws_iam_role.plan["dev"], aws_iam_role.apply["dev"]]) :
        !strcontains(r.name, "prod") && !strcontains(r.assume_role_policy, "production") && !strcontains(r.assume_role_policy, "refs/heads/main")
      ],
      [
        for r in [aws_iam_role.plan["prod"], aws_iam_role.apply["prod"]] :
        strcontains(r.name, "prod") && !strcontains(r.assume_role_policy, "development") && !strcontains(r.assume_role_policy, "refs/heads/dev") && strcontains(r.assume_role_policy, "refs/heads/main")
      ],
    ))
    error_message = "dev's roles must trust only dev and the development environment, and prod's only main."
  }

  # prod is deployable only through the production GitHub environment: its
  # apply role requires it, and its plan role (which has no approval gate)
  # is read only and trusts no environment at all, so it cannot be mistaken
  # for the apply role's gate.
  assert {
    condition = (
      strcontains(one(jsondecode(aws_iam_role.apply["prod"].assume_role_policy).Statement).Condition.StringEquals["token.actions.githubusercontent.com:sub"], ":environment:production:") &&
      !strcontains(one(jsondecode(aws_iam_role.plan["prod"].assume_role_policy).Statement).Condition.StringEquals["token.actions.githubusercontent.com:sub"], ":environment:") &&
      strcontains(one(jsondecode(aws_iam_role.apply["dev"].assume_role_policy).Statement).Condition.StringEquals["token.actions.githubusercontent.com:sub"], ":environment:development:")
    )
    error_message = "prod's apply role must be assumable only through the production GitHub environment, dev's only through development."
  }

  # No grant of one environment names the other's resources, and none names a
  # legacy resource (the previous stack's phishai-dev-backend,
  # phishai-dev-lambda-role, phishai-dev-lambda-custom,
  # phishai-dev-interactions, phishai-dev-audio-files, phishai-audio-files).
  # The apply roles' own deny of boundary changes names every environment's
  # boundary on purpose (a Deny grants nothing), so for the inline role
  # policies only what they Allow is compared.
  assert {
    condition = alltrue(concat(
      [
        for p in concat(
          [for s in [aws_iam_role_policy.plan["dev"].policy, aws_iam_role_policy.apply["dev"].policy] : jsonencode([for st in jsondecode(s).Statement : st if st.Effect == "Allow"])],
          [aws_iam_policy.read_stack["dev"].policy, aws_iam_policy.lambda_boundary["dev"].policy, aws_iam_policy.signin_link_boundary["dev"].policy, aws_iam_role_policy.deny_data_reads_plan["dev"].policy, aws_iam_role_policy.deny_data_reads_apply["dev"].policy],
          [aws_cloudwatch_log_resource_policy.api_access_log_delivery["dev"].policy_document],
        ) : !strcontains(p, "phishai-prod") && !strcontains(p, "api.phishai.co\"") && !strcontains(p, "branches/main")
      ],
      [
        for p in concat(
          [for s in [aws_iam_role_policy.plan["prod"].policy, aws_iam_role_policy.apply["prod"].policy] : jsonencode([for st in jsondecode(s).Statement : st if st.Effect == "Allow"])],
          [aws_iam_policy.read_stack["prod"].policy, aws_iam_policy.lambda_boundary["prod"].policy, aws_iam_policy.signin_link_boundary["prod"].policy, aws_iam_role_policy.deny_data_reads_plan["prod"].policy, aws_iam_role_policy.deny_data_reads_apply["prod"].policy],
          [aws_cloudwatch_log_resource_policy.api_access_log_delivery["prod"].policy_document],
        ) : !strcontains(p, "phishai-dev") && !strcontains(p, "api-dev.phishai.co") && !strcontains(p, "branches/dev")
      ],
    ))
    error_message = "No environment's grant may name the other environment's resources, host or site branch."
  }

  assert {
    condition = alltrue([
      for p in concat(
        values(aws_iam_role_policy.plan)[*].policy, values(aws_iam_role_policy.apply)[*].policy,
        values(aws_iam_policy.read_stack)[*].policy, values(aws_iam_policy.lambda_boundary)[*].policy, values(aws_iam_policy.signin_link_boundary)[*].policy,
        values(aws_iam_role_policy.deny_data_reads_plan)[*].policy, values(aws_iam_role_policy.deny_data_reads_apply)[*].policy,
        values(aws_cloudwatch_log_resource_policy.api_access_log_delivery)[*].policy_document,
      ) : alltrue([for legacy in ["phishai-dev-backend", "lambda-role", "lambda-custom", "phishai-dev-interactions", "audio-files"] : !strcontains(p, legacy)])
    ])
    error_message = "No role, policy or boundary may name a resource of the legacy stack."
  }

  assert {
    condition = (
      toset(keys(output.github_repository_variables)) == toset(["TF_STATE_BUCKET", "AMPLIFY_APP_ID", "AWS_PLAN_ROLE_ARN_DEV", "AWS_APPLY_ROLE_ARN_DEV", "AWS_PLAN_ROLE_ARN_PROD", "AWS_APPLY_ROLE_ARN_PROD"]) &&
      output.github_repository_variables["AWS_APPLY_ROLE_ARN_PROD"] == aws_iam_role.apply["prod"].arn &&
      output.github_repository_variables["AWS_APPLY_ROLE_ARN_DEV"] == aws_iam_role.apply["dev"].arn
    )
    error_message = "The repository variables must name each environment's own roles."
  }

  # The account level resources exist once, whatever is provisioned.
  assert {
    condition     = aws_budgets_budget.monthly.name == "phishai-monthly" && aws_iam_openid_connect_provider.github[0].url == "https://token.actions.githubusercontent.com"
    error_message = "The state bucket, OIDC provider and budget exist once, whatever the environments."
  }
}

# An environment that is not listed has no role, policy, boundary or log
# delivery policy at all, so no workflow can deploy it, not even one that
# names its predictable role ARN, and nothing GitHub creates on first use (an
# environment of that name without reviewers) can matter. This is bootstrap as
# it was applied until prod's cutover.
run "an_environment_that_is_not_listed_has_no_role" {
  command = apply

  variables {
    environments = ["dev"]
  }

  assert {
    condition = alltrue([
      for resources in [
        keys(aws_iam_role.plan),
        keys(aws_iam_role.apply),
        keys(aws_iam_policy.lambda_boundary),
        keys(aws_iam_policy.signin_link_boundary),
        keys(aws_iam_policy.read_stack),
        keys(aws_iam_role_policy.plan),
        keys(aws_iam_role_policy.apply),
        keys(aws_iam_role_policy.deny_data_reads_plan),
        keys(aws_iam_role_policy.deny_data_reads_apply),
        keys(aws_iam_role_policy_attachment.read_stack_plan),
        keys(aws_iam_role_policy_attachment.read_stack_apply),
        keys(aws_iam_role_policy_attachments_exclusive.plan),
        keys(aws_iam_role_policy_attachments_exclusive.apply),
        keys(aws_iam_role_policies_exclusive.plan),
        keys(aws_iam_role_policies_exclusive.apply),
        keys(aws_cloudwatch_log_resource_policy.api_access_log_delivery),
      ] : toset(resources) == toset(["dev"])
    ])
    error_message = "A bootstrap that lists dev only must create every per environment role, policy, boundary and access log delivery policy for dev and for nothing else."
  }

  assert {
    condition     = length(aws_iam_policy.apply_stack_resources) == 0
    error_message = "Nothing is pinned before dev's first apply."
  }

  # Not one ARN or name of prod anywhere: no role, no boundary, no policy
  # names a prod resource, and no output hands out a prod role.
  assert {
    condition = alltrue(concat(
      [
        for p in concat(
          values(aws_iam_role_policy.plan), values(aws_iam_role_policy.apply), values(aws_iam_policy.read_stack),
          values(aws_iam_policy.lambda_boundary), values(aws_iam_policy.signin_link_boundary), values(aws_iam_role_policy.deny_data_reads_apply),
        ) : !strcontains(p.policy, "phishai-prod")
      ],
      [for p in values(aws_cloudwatch_log_resource_policy.api_access_log_delivery) : !strcontains(p.policy_document, "phishai-prod")],
    ))
    error_message = "A dev only bootstrap must not name any prod resource."
  }

  assert {
    condition = alltrue(concat(
      [for r in concat(values(aws_iam_role.plan), values(aws_iam_role.apply)) : !strcontains(r.name, "prod") && !strcontains(r.assume_role_policy, "production") && !strcontains(r.assume_role_policy, "refs/heads/main")],
      [for k in keys(output.github_repository_variables) : !endswith(k, "_PROD")],
      [for k in concat(keys(output.plan_role_arns), keys(output.apply_role_arns), keys(output.lambda_boundary_policy_arns), keys(output.signin_link_boundary_policy_arns)) : k == "dev"],
    ))
    error_message = "A dev only bootstrap must create no role trusting main or production, and output no prod role."
  }

  assert {
    condition     = aws_budgets_budget.monthly.name == "phishai-monthly" && aws_iam_openid_connect_provider.github[0].url == "https://token.actions.githubusercontent.com"
    error_message = "The state bucket, OIDC provider and budget exist once, whatever the environments."
  }
}

# The same for the other environment: listing prod alone gives dev no role.
run "listing_prod_alone_gives_dev_no_role" {
  command = apply

  variables {
    environments = ["prod"]
  }

  assert {
    condition = alltrue([
      for resources in [keys(aws_iam_role.plan), keys(aws_iam_role.apply), keys(aws_iam_policy.lambda_boundary), keys(aws_iam_policy.signin_link_boundary), keys(aws_iam_policy.read_stack), keys(aws_cloudwatch_log_resource_policy.api_access_log_delivery)] :
      toset(resources) == toset(["prod"])
    ])
    error_message = "A bootstrap that lists prod only must create nothing for dev."
  }
}

# A pin for an environment that is not provisioned would give an apply role
# that does not exist permissions, or a typo would pin under the wrong name.
run "rejects_stack_resources_for_an_environment_that_is_not_provisioned" {
  command = plan

  variables {
    environments = ["dev"]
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

  expect_failures = [var.stack_resources]
}

run "rejects_an_unknown_environment" {
  command = plan

  variables {
    environments = ["dev", "staging"]
  }

  expect_failures = [var.environments]
}

run "rejects_no_environment" {
  command = plan

  variables {
    environments = []
  }

  expect_failures = [var.environments]
}
