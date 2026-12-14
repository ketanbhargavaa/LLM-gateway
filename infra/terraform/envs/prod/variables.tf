variable "aws_region" {
  description = "AWS region for prod environment."
  type        = string
  default     = "us-east-1"
}

variable "project_name" {
  description = "Project prefix."
  type        = string
  default     = "llm-gateway"
}

variable "vpc_cidr" {
  description = "VPC CIDR block."
  type        = string
  default     = "10.20.0.0/16"
}

variable "enable_nat_gateway" {
  description = "Provision a single NAT Gateway so ECS tasks run in private subnets."
  type        = bool
  default     = true
}

variable "db_instance_class" {
  description = "RDS instance class."
  type        = string
  default     = "db.t4g.micro"
}

variable "multi_az" {
  description = "Enable Multi-AZ RDS for high availability."
  type        = bool
  default     = true
}

variable "deletion_protection" {
  description = "Protect RDS and ALB against accidental deletion."
  type        = bool
  default     = true
}

variable "enable_redis" {
  description = "Provision ElastiCache Redis for shared rate limiting and caching across tasks."
  type        = bool
  default     = true
}

variable "container_image" {
  description = "Optional full image URI. Defaults to the ECR repository created by this stack."
  type        = string
  default     = ""
}

variable "image_tag" {
  description = "Docker image tag in ECR."
  type        = string
  default     = "latest"
}

variable "task_cpu" {
  description = "Fargate CPU units."
  type        = number
  default     = 512
}

variable "task_memory" {
  description = "Fargate memory in MiB."
  type        = number
  default     = 1024
}

variable "cpu_architecture" {
  description = "Fargate CPU architecture (X86_64 or ARM64)."
  type        = string
  default     = "X86_64"
}

variable "desired_count" {
  description = "Number of ECS tasks."
  type        = number
  default     = 2
}

variable "acm_certificate_arn" {
  description = "Optional ACM certificate ARN for HTTPS."
  type        = string
  default     = ""
}

variable "admin_api_key" {
  description = "Admin API key (auto-generated if empty)."
  type        = string
  default     = ""
  sensitive   = true
}

variable "openai_api_key" {
  type      = string
  default   = ""
  sensitive = true
}

variable "gemini_api_key" {
  type      = string
  default   = ""
  sensitive = true
}

variable "xai_api_key" {
  type      = string
  default   = ""
  sensitive = true
}

variable "provider_mode" {
  type    = string
  default = "live"
}

variable "provider_order" {
  type    = string
  default = "openai,gemini,grok"
}

variable "openai_model" {
  type    = string
  default = ""
}

variable "gemini_model" {
  type    = string
  default = ""
}

variable "xai_model" {
  type    = string
  default = ""
}
