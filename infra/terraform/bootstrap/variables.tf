variable "aws_region" {
  description = "AWS region for the remote state bucket, lock table, and budget."
  type        = string
  default     = "us-east-1"
}

variable "project_name" {
  description = "Project prefix used in resource names and tags."
  type        = string
  default     = "llm-gateway"
}

variable "state_bucket_name" {
  description = "Optional custom S3 bucket name for Terraform state. Leave empty to auto-generate a globally unique name."
  type        = string
  default     = ""
}

variable "lock_table_name" {
  description = "DynamoDB table name for Terraform state locking."
  type        = string
  default     = "llm-gateway-tf-locks"
}

variable "force_destroy_state_bucket" {
  description = "Allow destroying the state bucket even if it contains objects (keep false in real environments)."
  type        = bool
  default     = false
}

variable "monthly_budget_limit_usd" {
  description = "Monthly AWS cost threshold in USD for budget alerts."
  type        = number
  default     = 5
}

variable "budget_alert_email" {
  description = "Email address for AWS Budget alerts (50% actual, 80% actual, 100% forecasted). Leave empty to skip."
  type        = string
  default     = ""
}
