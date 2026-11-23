terraform {
  required_version = "~> 1.17"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.73"
    }
  }

  # The first apply runs with a local backend (backend_override.tf, see
  # README.md) because the state bucket does not exist yet; the state is then
  # migrated into the bucket this root creates.
  backend "s3" {}
}
