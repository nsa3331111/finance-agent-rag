variable "name" {
  description = "Prefix for every resource name."
  type        = string
  default     = "finance-agent-rag"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,27}$", var.name))
    error_message = "Use 3-28 lower-case letters, digits or hyphens, starting with a letter (ALB names cap the length)."
  }
}

variable "region" {
  description = "AWS region."
  type        = string
  default     = "eu-central-1"
}

variable "availability_zones" {
  description = "Two or more zones in the region. Empty means <region>a and <region>b."
  type        = list(string)
  default     = []
}

variable "vpc_cidr" {
  description = "Address range for the new VPC."
  type        = string
  default     = "10.40.0.0/16"
}

variable "image_tag" {
  description = "Tag of the image in the ECR repository this stack creates. Tags are immutable, so push a new tag for each release."
  type        = string
  default     = "0.1.0"
}

variable "agent_mode" {
  description = "mock needs no model and no keys. bedrock calls Claude on Amazon Bedrock and needs bedrock_model_id and bedrock_model_arns."
  type        = string
  default     = "mock"

  validation {
    condition     = contains(["mock", "bedrock"], var.agent_mode)
    error_message = "agent_mode must be mock or bedrock."
  }
}

variable "retriever" {
  description = "bm25 needs no model. hybrid also calls a Titan embedding model, so add its ARN to bedrock_model_arns."
  type        = string
  default     = "bm25"

  validation {
    condition     = contains(["bm25", "hybrid"], var.retriever)
    error_message = "retriever must be bm25 or hybrid."
  }
}

variable "bedrock_model_id" {
  description = "Model or inference-profile ID passed to the app as BEDROCK_MODEL_ID (bedrock mode only)."
  type        = string
  default     = ""

  validation {
    condition     = var.agent_mode != "bedrock" || length(trimspace(var.bedrock_model_id)) > 0
    error_message = "Set bedrock_model_id when agent_mode is bedrock."
  }
}

variable "bedrock_model_arns" {
  description = "The exact Bedrock model and inference-profile ARNs the task may invoke. For a cross-region inference profile, list the profile ARN and the foundation-model ARN in each region it routes to. Wildcards are refused."
  type        = list(string)
  default     = []

  validation {
    condition     = alltrue([for arn in var.bedrock_model_arns : can(regex("^arn:aws[a-z-]*:bedrock:[a-z0-9-]*:[0-9]*:(foundation-model|inference-profile|application-inference-profile)/[^*]+$", arn))])
    error_message = "Each entry must be a Bedrock foundation-model or inference-profile ARN without wildcards."
  }

  validation {
    condition     = var.agent_mode != "bedrock" || length(var.bedrock_model_arns) > 0
    error_message = "List at least one model ARN when agent_mode is bedrock; the task role grants nothing else."
  }
}

variable "cpu" {
  description = "Fargate task CPU units (256 = 0.25 vCPU)."
  type        = number
  default     = 256
}

variable "memory" {
  description = "Fargate task memory in MiB."
  type        = number
  default     = 512
}

variable "desired_count" {
  description = "Number of running tasks. The in-app rate limit and cache are per task."
  type        = number
  default     = 1
}

variable "rate_limit_per_min" {
  description = "Questions per minute per client address, enforced in the app."
  type        = number
  default     = 10
}

variable "certificate_arn" {
  description = "ACM certificate for HTTPS on the load balancer. Empty serves plain HTTP, which is only fit for a short-lived demo."
  type        = string
  default     = ""
}

variable "allowed_cidrs" {
  description = "Client ranges allowed to reach the load balancer. Narrow this to your office or VPN for anything but a public demo."
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

variable "log_retention_days" {
  description = "CloudWatch retention for app logs and VPC flow logs."
  type        = number
  default     = 30
}

variable "force_delete_images" {
  description = "Let terraform destroy remove the ECR repository while it still holds images. Keep false outside a demo."
  type        = bool
  default     = false
}

variable "deletion_protection" {
  description = "Block deleting the load balancer. Turn on for anything that isn't a throwaway demo."
  type        = bool
  default     = false
}

variable "container_insights" {
  description = "CPU and memory metrics per task in CloudWatch. They are billed as CloudWatch metrics; turn off to save a few dollars a month."
  type        = bool
  default     = true
}
