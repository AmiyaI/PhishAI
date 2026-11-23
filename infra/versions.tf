terraform {
  required_version = "~> 1.17"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.73"
    }
  }

  # Partial configuration: key, region and locking come from
  # backend/<environment>.s3.tfbackend, the bucket from -backend-config at init.
  # See README.md.
  backend "s3" {}
}
