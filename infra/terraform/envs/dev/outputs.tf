output "gateway_url" {
  description = "Public ALB URL for the LLM Gateway."
  value       = module.compute.gateway_url
}

output "ecr_repository_url" {
  description = "ECR repository URL for pushing Docker images."
  value       = module.registry.repository_url
}

output "ecs_cluster_name" {
  value = module.compute.ecs_cluster_name
}

output "ecs_service_name" {
  value = module.compute.ecs_service_name
}

output "app_secret_arn" {
  value = module.secrets.app_secret_arn
}

output "db_secret_arn" {
  value = module.secrets.db_secret_arn
}
