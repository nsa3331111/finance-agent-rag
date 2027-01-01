terraform {
  required_version = ">= 1.9"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.70"
    }
  }

  # State stays local by default. For a team, add an S3 backend with locking, for example:
  # backend "s3" { bucket = "my-tf-state" key = "finance-agent-rag/terraform.tfstate" region = "eu-central-1" use_lockfile = true }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project   = var.name
      ManagedBy = "terraform"
    }
  }
}
