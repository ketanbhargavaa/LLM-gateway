variable "name_prefix" {
  description = "Prefix for resource names (e.g. llm-gateway-dev)."
  type        = string
}

variable "environment" {
  description = "Environment name passed to the application (dev, prod)."
  type        = string
}

variable "vpc_id" {
  description = "VPC ID."
  type        = string
}

variable "public_subnet_ids" {
  description = "Public subnet IDs for the ALB."
  type        = list(string)
}

variable "ecs_subnet_ids" {
  description = "Subnet IDs for ECS tasks (public when NAT is disabled, private when NAT is enabled)."
  type        = list(string)
}

variable "assign_public_ip" {
  description = "Assign a public IP to ECS tasks (required when running in public subnets without a NAT Gateway)."
  type        = bool
  default     = true
}

variable "alb_security_group_id" {
  description = "Security group ID for the ALB."
  type        = string
}

variable "ecs_security_group_id" {
  description = "Security group ID for ECS tasks."
  type        = string
}

variable "app_port" {
  description = "Container port exposed by the gateway."
  type        = number
  default     = 8000
}

variable "container_image" {
  description = "Full Docker image URI with tag (e.g. <account>.dkr.ecr.<region>.amazonaws.com/llm-gateway:latest)."
  type        = string
}

variable "task_cpu" {
  description = "Fargate task CPU units (256 = 0.25 vCPU)."
  type        = number
  default     = 256
}

variable "task_memory" {
  description = "Fargate task memory in MiB."
  type        = number
  default     = 512
}

variable "cpu_architecture" {
  description = "Fargate CPU architecture (X86_64 or ARM64). ARM64 is ~20% cheaper; ensure your Docker image matches."
  type        = string
  default     = "X86_64"
}

variable "desired_count" {
  description = "Number of ECS tasks to run (set to 0 to pause compute cost while keeping infra)."
  type        = number
  default     = 1
}

variable "fargate_base" {
  description = "Minimum number of tasks on on-demand FARGATE."
  type        = number
  default     = 0
}

variable "fargate_weight" {
  description = "Capacity provider weight for on-demand FARGATE."
  type        = number
  default     = 0
}

variable "fargate_spot_weight" {
  description = "Capacity provider weight for FARGATE_SPOT (up to 70% cheaper than on-demand)."
  type        = number
  default     = 1
}

variable "log_retention_days" {
  description = "CloudWatch Logs retention in days."
  type        = number
  default     = 7
}

variable "enable_container_insights" {
  description = "Enable ECS Container Insights (incurs CloudWatch custom metrics charges)."
  type        = bool
  default     = false
}

variable "enable_execute_command" {
  description = "Enable ECS Exec for debugging."
  type        = bool
  default     = false
}

variable "alb_deletion_protection" {
  description = "Protect ALB against accidental deletion."
  type        = bool
  default     = false
}

variable "acm_certificate_arn" {
  description = "Optional ACM certificate ARN for HTTPS on port 443."
  type        = string
  default     = ""
}

variable "app_secret_arn" {
  description = "Secrets Manager ARN for application secrets."
  type        = string
}

variable "db_secret_arn" {
  description = "Secrets Manager ARN for database credentials."
  type        = string
}

variable "redis_url" {
  description = "Redis URL, or empty string to use in-memory store."
  type        = string
  default     = ""
}

variable "log_level" {
  description = "Application log level."
  type        = string
  default     = "INFO"
}

variable "provider_mode" {
  description = "Gateway provider mode: mock or live."
  type        = string
  default     = "mock"
}

variable "provider_order" {
  description = "Comma-separated provider fallback order."
  type        = string
  default     = "openai,gemini,grok"
}

variable "openai_model" {
  description = "OpenAI model name (when provider_mode=live)."
  type        = string
  default     = ""
}

variable "gemini_model" {
  description = "Gemini model name (when provider_mode=live)."
  type        = string
  default     = ""
}

variable "xai_model" {
  description = "xAI Grok model name (when provider_mode=live)."
  type        = string
  default     = ""
}

variable "mock_latency_ms" {
  description = "Simulated latency in ms when provider_mode=mock."
  type        = number
  default     = 50
}

variable "mock_primary_failure_rate" {
  description = "Simulated primary provider failure rate (0.0 to 1.0) in mock mode."
  type        = number
  default     = 0.0
}
