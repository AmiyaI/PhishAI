output "state_bucket" {
  description = "S3 bucket for every environment's Terraform state (each under its own key). Set as the TF_STATE_BUCKET repository variable and pass to terraform init."
  value       = aws_s3_bucket.state.bucket
}

output "plan_role_arns" {
  description = "Per environment, the role the deploy workflow assumes to plan."
  value       = { for e, r in aws_iam_role.plan : e => r.arn }
}

output "apply_role_arns" {
  description = "Per environment, the role the deploy workflow assumes to apply."
  value       = { for e, r in aws_iam_role.apply : e => r.arn }
}

output "lambda_boundary_policy_arns" {
  description = "Per environment, the permissions boundary its function role must carry."
  value       = { for e, p in aws_iam_policy.lambda_boundary : e => p.arn }
}

output "signin_link_boundary_policy_arns" {
  description = "Per environment, the permissions boundary the Cognito pre sign-up trigger's role must carry (only while social sign-in is on)."
  value       = { for e, p in aws_iam_policy.signin_link_boundary : e => p.arn }
}

# The repository variables the deploy workflow reads (.github/workflows/
# deploy.yml, job config), ready for gh variable set (README.md, Bootstrap).
output "github_repository_variables" {
  description = "Repository variables the deploy workflow needs, by name. AMPLIFY_APP_ID is set from the same value bootstrap was given."
  value = merge(
    { TF_STATE_BUCKET = aws_s3_bucket.state.bucket, AMPLIFY_APP_ID = var.amplify_app_id },
    { for e, r in aws_iam_role.plan : "AWS_PLAN_ROLE_ARN_${upper(e)}" => r.arn },
    { for e, r in aws_iam_role.apply : "AWS_APPLY_ROLE_ARN_${upper(e)}" => r.arn },
  )
}

output "github_oidc_subject_claim_keys" {
  description = "Subject claim template the repository must use (README.md, Bootstrap); the trust policies expect subjects built from these claims."
  value       = local.github_subject_claim_keys
}

output "budget_name" {
  description = "The account wide monthly budget (one per account)."
  value       = aws_budgets_budget.monthly.name
}
