# The Cognito pre sign-up trigger (backend/src/phishai/signin_link.py), only
# while a social provider is enabled. It decides what a first Google or Apple
# sign-in becomes: linked to the password account with the same address when
# the provider hosts that mailbox, refused when it does not, or a separate
# account when there is none, or, in waitlist mode, refused again: no new
# account is made there (docs/architecture.md, Social sign-in).
#
# Its own function and role, not the API's: it is the only code that may link
# identities, and the API function is never granted that. It ships in the
# same package as the API (var.lambda_zip_path) with its own handler.
#
# While it is attached, every password sign-up waits for it too, so switching
# the providers off must detach it from the pool before it is deleted: a pool
# that names a deleted function refuses every sign-up. create_before_destroy on
# the function and its permission is what puts the pool's update first
# (.github/scripts/test_environments.py).
# https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-user-pools-working-with-lambda-triggers.html

# The trigger's own permissions boundary, created by infra/bootstrap. Not the API
# function's: neither role can be given what only the other may do. A plan that
# finds no such policy means bootstrap was not applied again before a provider
# was switched on (README.md, Social sign-in).
data "aws_iam_policy" "signin_link_boundary" {
  count = local.social_sign_in_enabled ? 1 : 0
  name  = local.names.signin_link_boundary_policy
}

resource "aws_cloudwatch_log_group" "signin_link" {
  #checkov:skip=CKV_AWS_158:Encrypted at rest with the CloudWatch Logs service key. The trigger logs only its decision and the provider name, never an email, user name or token.
  #checkov:skip=CKV_AWS_338:Retention is deliberately short (variable log_retention_days), as for the API function's logs.
  count = local.social_sign_in_enabled ? 1 : 0

  name              = local.names.signin_link_log_group
  retention_in_days = var.log_retention_days
}

resource "aws_iam_role" "signin_link" {
  count = local.social_sign_in_enabled ? 1 : 0

  name                 = local.names.signin_link_role
  description          = "Execution role for the ${local.name} Cognito pre sign-up trigger."
  permissions_boundary = data.aws_iam_policy.signin_link_boundary[0].arn

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Principal = { Service = "lambda.amazonaws.com" }
        Action    = "sts:AssumeRole"
        Condition = {
          StringEquals = { "aws:SourceAccount" = local.account_id }
        }
      },
    ]
  })
}

# Exactly the two calls the trigger makes, on this environment's pool only
# (backend/tests/unit/test_signin_link.py pins the calls; tests/social_signin.tftest.hcl
# pins this policy).
resource "aws_iam_role_policy" "signin_link" {
  count = local.social_sign_in_enabled ? 1 : 0

  name = local.names.signin_link_policy
  role = aws_iam_role.signin_link[0].id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "WriteOwnLogs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.signin_link[0].arn}:log-stream:*"
      },
      {
        Sid      = "FindAndLinkUsers"
        Effect   = "Allow"
        Action   = ["cognito-idp:ListUsers", "cognito-idp:AdminLinkProviderForUser"]
        Resource = aws_cognito_user_pool.main.arn
      },
    ]
  })
}

resource "aws_lambda_function" "signin_link" {
  #checkov:skip=CKV_AWS_50:X-Ray tracing is not used; the trigger logs its decision as structured JSON.
  #checkov:skip=CKV_AWS_116:Cognito invokes the trigger synchronously and shows its error to the person signing in; a dead letter queue would never receive an event.
  #checkov:skip=CKV_AWS_117:The trigger reaches only the Cognito API over TLS with IAM auth; a VPC would add NAT cost.
  #checkov:skip=CKV_AWS_115:Invoked only by Cognito, once per first federated sign-in, so it stays in the account's unreserved pool rather than taking reserved concurrency from it.
  #checkov:skip=CKV_AWS_173:The trigger has no environment variables.
  #checkov:skip=CKV_AWS_272:Code signing needs a signing profile and a separate build trust chain; the package is built and deployed only by the OIDC-restricted deploy workflow.
  count = local.social_sign_in_enabled ? 1 : 0

  function_name = local.names.signin_link_function
  description   = "PhishAI Cognito pre sign-up trigger: links, refuses or separates a first Google or Apple sign-in."
  role          = aws_iam_role.signin_link[0].arn

  runtime       = "python3.14"
  architectures = ["arm64"]
  # The handler is the mode. In waitlist mode the trigger itself refuses a new
  # account: AWS does not document that the pool's allow_admin_create_user_only
  # stops a federated sign-up. The mode is not an environment variable because
  # the deploy roles may use the key that encrypts one only for the API function
  # (infra/bootstrap/iam.tf, function_environment_key_actions), so they could
  # neither read nor update it here.
  handler = var.signup_mode == "waitlist" ? "phishai.signin_link.waitlist_handler" : "phishai.signin_link.open_handler"
  # The API function's: CPU comes with memory, and a cold start has to load the
  # AWS SDK and make up to three calls within Cognito's 5 seconds.
  memory_size = 512
  # Cognito waits at most 5 seconds for a synchronous trigger.
  # https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-user-pools-working-with-lambda-triggers.html
  timeout = 5

  filename         = var.lambda_zip_path
  source_code_hash = filebase64sha256(var.lambda_zip_path)

  logging_config {
    log_format = "JSON"
    log_group  = aws_cloudwatch_log_group.signin_link[0].name
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_lambda_permission" "signin_link_cognito" {
  count = local.social_sign_in_enabled ? 1 : 0

  statement_id  = "AllowInvokeFromUserPool"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.signin_link[0].function_name
  principal     = "cognito-idp.amazonaws.com"
  source_arn    = aws_cognito_user_pool.main.arn

  lifecycle {
    create_before_destroy = true
  }
}
