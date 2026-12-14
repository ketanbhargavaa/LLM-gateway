variable "name_prefix" {
  description = "Prefix for secret names (e.g. llm-gateway-dev)."
  type        = string
}

variable "recovery_window_in_days" {
  description = "Days before a deleted secret is permanently removed (0 allows immediate recreate in dev)."
  type        = number
  default     = 0
}

variable "admin_api_key" {
  description = "Admin API key for /admin/* endpoints. Leave empty to auto-generate one."
  type        = string
  default     = ""
  sensitive   = true
}

variable "openai_api_key" {
  description = "OpenAI API key (optional when provider_mode=mock)."
  type        = string
  default     = ""
  sensitive   = true
}

variable "gemini_api_key" {
  description = "Gemini API key (optional when provider_mode=mock)."
  type        = string
  default     = ""
  sensitive   = true
}

variable "xai_api_key" {
  description = "xAI Grok API key (optional when provider_mode=mock)."
  type        = string
  default     = ""
  sensitive   = true
}

variable "db_username" {
  description = "PostgreSQL master username."
  type        = string
}

variable "db_password" {
  description = "PostgreSQL master password."
  type        = string
  sensitive   = true
}

variable "db_host" {
  description = "PostgreSQL endpoint hostname."
  type        = string
}

variable "db_port" {
  description = "PostgreSQL port."
  type        = number
  default     = 5432
}

variable "db_name" {
  description = "PostgreSQL database name."
  type        = string
}
