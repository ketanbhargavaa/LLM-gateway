variable "name_prefix" {
  description = "Prefix for resource names (e.g. llm-gateway-dev)."
  type        = string
}

variable "private_subnet_ids" {
  description = "List of private subnet IDs for RDS and optional ElastiCache."
  type        = list(string)
}

variable "db_security_group_id" {
  description = "Security group ID attached to RDS."
  type        = string
}

variable "redis_security_group_id" {
  description = "Security group ID attached to ElastiCache Redis."
  type        = string
}

variable "postgres_version" {
  description = "PostgreSQL major engine version."
  type        = string
  default     = "16"
}

variable "db_instance_class" {
  description = "RDS instance class (db.t4g.micro is Free Tier eligible and lowest cost)."
  type        = string
  default     = "db.t4g.micro"
}

variable "db_allocated_storage" {
  description = "Initial RDS storage in GiB."
  type        = number
  default     = 20
}

variable "db_max_allocated_storage" {
  description = "Maximum autoscaling RDS storage in GiB (0 disables autoscaling)."
  type        = number
  default     = 50
}

variable "db_name" {
  description = "Initial PostgreSQL database name."
  type        = string
  default     = "gateway"
}

variable "db_username" {
  description = "PostgreSQL master username."
  type        = string
  default     = "gateway"
}

variable "multi_az" {
  description = "Enable Multi-AZ deployment for RDS (doubles DB cost; keep false in dev)."
  type        = bool
  default     = false
}

variable "backup_retention_period" {
  description = "Automated backup retention in days (0 disables automated backups)."
  type        = number
  default     = 0
}

variable "skip_final_snapshot" {
  description = "Skip final snapshot on destroy (true for dev so destroy is clean and free)."
  type        = bool
  default     = true
}

variable "deletion_protection" {
  description = "Prevent accidental RDS deletion."
  type        = bool
  default     = false
}

variable "apply_immediately" {
  description = "Apply RDS changes immediately rather than during maintenance window."
  type        = bool
  default     = true
}

variable "enable_redis" {
  description = "Provision ElastiCache Redis (~$11.50/mo). When false, the gateway uses its built-in in-memory store."
  type        = bool
  default     = false
}

variable "redis_node_type" {
  description = "ElastiCache node type."
  type        = string
  default     = "cache.t4g.micro"
}
