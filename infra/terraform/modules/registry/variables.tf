variable "repository_name" {
  description = "Name of the ECR repository."
  type        = string
}

variable "image_tag_mutability" {
  description = "Image tag mutability setting (MUTABLE or IMMUTABLE)."
  type        = string
  default     = "MUTABLE"
}

variable "force_delete" {
  description = "Allow terraform destroy to delete the repository even when it contains images."
  type        = bool
  default     = false
}

variable "max_image_count" {
  description = "Maximum number of images to retain in ECR."
  type        = number
  default     = 5
}
