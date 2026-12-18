terraform {
  required_version = "~> 1.17"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.73"
    }
    # Generates the waitlist's network hashing key (lambda.tf). Runs locally:
    # no API, no credentials.
    random = {
      source  = "hashicorp/random"
      version = "~> 3.7"
    }
  }

  # Partial configuration: key, region and locking come from
  # backend/<environment>.s3.tfbackend, the bucket from -backend-config at init.
  # See README.md.
  backend "s3" {}
}
