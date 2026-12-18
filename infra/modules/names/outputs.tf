output "name" {
  description = "<project>-<environment>, the prefix of every resource name."
  value       = local.name
}

output "settings" {
  description = "The environment's entry in infra/environments.json."
  value       = local.environment
}

output "resources" {
  description = "Exact name of each resource the environment owns."
  value       = local.resources
}

output "alarms" {
  description = "Exact name of each CloudWatch alarm the environment owns."
  value       = local.alarms
}

output "arns" {
  description = "Exact ARNs (and the qualified forms IAM evaluates) of the environment's named resources."
  value       = local.arns
}

output "api_domain_name" {
  description = "Host the environment's API is served on."
  value       = local.api_domain_name
}

output "site_url" {
  description = "Canonical origin of the environment's site."
  value       = local.site_url
}

output "site_origins" {
  description = "Every origin the environment's site is served on (custom domain hosts and, where it is canonical, the Amplify branch URL)."
  value       = local.site_origins
}

output "amplify_branch_url" {
  description = "Amplify's default URL for the environment's branch, which needs no domain association."
  value       = local.amplify_branch_url
}

output "state_prefix" {
  description = "Prefix of the environment's Terraform state objects in the state bucket."
  value       = local.state_prefix
}

output "state_key" {
  description = "Key of the environment's Terraform state (must equal key in infra/backend/<environment>.s3.tfbackend)."
  value       = "${local.state_prefix}/terraform.tfstate"
}

output "metrics_namespace" {
  description = "CloudWatch namespace of the environment's custom metrics."
  value       = "${var.project}/${var.environment}"
}
