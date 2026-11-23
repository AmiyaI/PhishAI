output "state_bucket" {
  description = "S3 bucket for Terraform state. Set as the TF_STATE_BUCKET repository variable and pass to terraform init."
  value       = aws_s3_bucket.state.bucket
}

output "plan_role_arn" {
  description = "Role the deploy workflow assumes to plan. Set as the AWS_PLAN_ROLE_ARN repository variable."
  value       = aws_iam_role.plan.arn
}

output "apply_role_arn" {
  description = "Role the deploy workflow assumes to apply. Set as the AWS_APPLY_ROLE_ARN repository variable."
  value       = aws_iam_role.apply.arn
}

output "lambda_boundary_policy_arn" {
  description = "Permissions boundary every function role must carry."
  value       = aws_iam_policy.lambda_boundary.arn
}

output "github_oidc_subject_claim_keys" {
  description = "Subject claim template the repository must use (README.md, Bootstrap); the trust policies expect subjects built from these claims."
  value       = local.github_subject_claim_keys
}
