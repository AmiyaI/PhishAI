# Bootstrap in an account where another project already registered GitHub's
# OIDC provider. AWS allows one provider per URL in an account
# (CreateOpenIDConnectProvider), so bootstrap must use it as it is: read it,
# trust it, never create, import, change or delete it. The runbook decides
# create or existing before the first apply (step github-oidc-provider).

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

  # The provider another project manages; only read, never managed here.
  mock_data "aws_iam_openid_connect_provider" {
    defaults = {
      arn            = "arn:aws:iam::111122223333:oidc-provider/token.actions.githubusercontent.com"
      url            = "token.actions.githubusercontent.com"
      client_id_list = ["sts.amazonaws.com"]
    }
  }
}

override_resource {
  target = aws_iam_policy.lambda_boundary["dev"]
  values = { arn = "arn:aws:iam::111122223333:policy/phishai-dev-lambda-boundary" }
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

# The default provisions prod too: its policies need ARNs the attachments accept.
override_resource {
  target = aws_iam_policy.lambda_boundary["prod"]
  values = { arn = "arn:aws:iam::111122223333:policy/phishai-prod-lambda-boundary" }
}

override_resource {
  target = aws_iam_policy.read_stack["prod"]
  values = { arn = "arn:aws:iam::111122223333:policy/github-phishai-prod-read-stack" }
}

variables {
  github_repository    = "example-owner/example-repo"
  github_repository_id = 123456789
  amplify_app_id       = "d0example0app"
  alert_email          = "alerts@example.com"
  github_oidc_provider = "existing"
}

run "an_existing_provider_is_used_and_never_managed" {
  command = apply

  assert {
    condition     = length(aws_iam_openid_connect_provider.github) == 0 && length(data.aws_iam_openid_connect_provider.github) == 1
    error_message = "With an existing provider bootstrap must only read it: no managed provider resource."
  }

  assert {
    condition     = data.aws_iam_openid_connect_provider.github[0].url == "https://token.actions.githubusercontent.com"
    error_message = "The provider is looked up by GitHub's issuer URL."
  }

  assert {
    condition = alltrue([
      for r in concat(values(aws_iam_role.plan), values(aws_iam_role.apply)) :
      one(jsondecode(r.assume_role_policy).Statement).Principal.Federated == "arn:aws:iam::111122223333:oidc-provider/token.actions.githubusercontent.com"
    ])
    error_message = "Every deploy role must trust the account's existing GitHub provider."
  }
}

# A provider without the STS audience would reject every deploy token, and
# bootstrap may not add one to a provider it does not own: refuse.
run "an_existing_provider_without_the_sts_audience_is_refused" {
  command = plan

  override_data {
    target = data.aws_iam_openid_connect_provider.github[0]
    values = {
      arn            = "arn:aws:iam::111122223333:oidc-provider/token.actions.githubusercontent.com"
      url            = "token.actions.githubusercontent.com"
      client_id_list = ["https://github.com/someone-else"]
    }
  }

  expect_failures = [data.aws_iam_openid_connect_provider.github]
}

run "rejects_an_unknown_provider_choice" {
  command = plan

  variables {
    github_oidc_provider = "import"
  }

  expect_failures = [var.github_oidc_provider]
}
