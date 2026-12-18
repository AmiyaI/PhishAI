provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project = var.project
      # Bootstrap serves every environment.
      Environment = "shared"
      ManagedBy   = "terraform"
    }
  }
}
