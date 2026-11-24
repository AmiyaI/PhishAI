# Bootstrap as it is applied until prod's cutover: the default of variable
# environments, dev only. prod's deploy roles, policies and boundary do not
# exist at all, so no workflow can deploy prod (not even one that names the
# predictable role ARN), and nothing GitHub creates on first use (an
# environment named production without reviewers) can matter. The cutover
# adds prod (infra/README.md, First deploy of prod).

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

override_resource {
  target = aws_iam_policy.lambda_boundary["dev"]
  values = { arn = "arn:aws:iam::111122223333:policy/phishai-dev-lambda-boundary" }
}

override_resource {
  target = aws_iam_policy.read_stack["dev"]
  values = { arn = "arn:aws:iam::111122223333:policy/github-phishai-dev-read-stack" }
}

# No environments variable: the default.
variables {
  github_repository    = "example-owner/example-repo"
  github_repository_id = 123456789
  amplify_app_id       = "d0example0app"
  alert_email          = "alerts@example.com"
}

run "the_default_provisions_dev_only" {
  command = apply

  assert {
    condition     = var.environments == toset(["dev"])
    error_message = "Until prod's cutover bootstrap must provision dev only, by default."
  }

  assert {
    condition = alltrue([
      for resources in [
        keys(aws_iam_role.plan),
        keys(aws_iam_role.apply),
        keys(aws_iam_policy.lambda_boundary),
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
    error_message = "A dev only bootstrap must create every per environment role, policy, boundary and access log delivery policy for dev and for nothing else."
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
          values(aws_iam_policy.lambda_boundary), values(aws_iam_role_policy.deny_data_reads_apply),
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
      [for k in concat(keys(output.plan_role_arns), keys(output.apply_role_arns), keys(output.lambda_boundary_policy_arns)) : k == "dev"],
    ))
    error_message = "A dev only bootstrap must create no role trusting main or production, and output no prod role."
  }

  # The account level resources exist whatever is provisioned.
  assert {
    condition     = aws_budgets_budget.monthly.name == "phishai-monthly" && aws_iam_openid_connect_provider.github[0].url == "https://token.actions.githubusercontent.com"
    error_message = "The state bucket, OIDC provider and budget exist once, whatever the environments."
  }
}

# prod's resources cannot be pinned before prod is provisioned: that would
# give an apply role that does not exist permissions, or a typo would pin
# under the wrong name.
run "rejects_stack_resources_for_an_environment_that_is_not_provisioned" {
  command = plan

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
