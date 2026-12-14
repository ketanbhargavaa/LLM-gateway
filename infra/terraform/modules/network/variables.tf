variable "name_prefix" {
  description = "Prefix for resource names (e.g. llm-gateway-dev)."
  type        = string
}

variable "vpc_cidr" {
  description = "CIDR block for the VPC."
  type        = string
  default     = "10.0.0.0/16"
}

variable "az_count" {
  description = "Number of Availability Zones to span (minimum 2 for ALB and RDS)."
  type        = number
  default     = 2
}

variable "app_port" {
  description = "Container port exposed by the LLM gateway."
  type        = number
  default     = 8000
}

variable "enable_nat_gateway" {
  description = "Provision a single NAT Gateway for private subnets (~$32/mo). Keep false in dev to run ECS in public subnets."
  type        = bool
  default     = false
}

variable "enable_https" {
  description = "Allow port 443 inbound on the ALB security group."
  type        = bool
  default     = false
}
