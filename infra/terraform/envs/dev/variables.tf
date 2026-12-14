variable "aws_region" {
  description = "AWS region for dev environment."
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
  default     = "10.10.0.0/16"
}

variable "enable_nat_gateway" {
  description = "Disabled by default in dev to save ~$32.40/mo; ECS runs in public subnets."
  type        = bool
  default     = false
}

variable "db_instance_class" {
  description = "RDS instance class."
  type        = string
  default     = "db.t4g.micro"
}

variable "enable_redis" {
  description = "Disabled by default in dev to save ~$11.50/mo; app uses in-memory store."
  type        = bool
  default     = false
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
  description = "Fargate CPU units (256 = 0.25 vCPU)."
  type        = number
  default     = 256
}

variable "task_memory" {
  description = "Fargate memory in MiB."
  type        = number
  default     = 512
}

variable "cpu_architecture" {
  description = "Fargate CPU architecture (X86_64 or ARM64)."
  type        = string
  default     = "X86_64"
}

variable "desired_count" {
  description = "Number of ECS tasks (set 0 before first image push or to pause compute cost)."
  type        = number
  default     = 1
}

variable "acm_certificate_arn" {
  description = "Optional ACM certificate ARN for HTTPS."
  type        = string
  default     = ""
}

variable "admin_api_key" {
  description = "Optional admin API key (auto-generated if empty)."
  type        = string
  default     = ""
  sensitive   = true
}

variable "openai_api_key" {
  description = "OpenAI API key (leave empty in mock mode)."
  type        = string
  default     = ""
  sensitive   = true
}

variable "gemini_api_key" {
  description = "Gemini API key (leave empty in mock mode)."
  type        = string
  default     = ""
  sensitive   = true
}

variable "xai_api_key" {
  description = "xAI Grok API key (leave empty in mock mode)."
  type        = string
  default     = ""
  sensitive   = true
}

variable "provider_mode" {
  description = "mock or live."
  type        = string
  default     = "mock"
}

variable "provider_order" {
  description = "Comma-separated provider fallback order."
  type        = string
  default     = "openai,gemini,grok"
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

variable "mock_latency_ms" {
  type    = number
  default = 50
}

variable "mock_primary_failure_rate" {
  type    = number
  default = 0.0
}
