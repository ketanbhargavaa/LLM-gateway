output "db_host" {
  value = aws_db_instance.this.address
}

output "db_port" {
  value = aws_db_instance.this.port
}

output "db_name" {
  value = aws_db_instance.this.db_name
}

output "db_username" {
  value = aws_db_instance.this.username
}

output "db_password" {
  value     = random_password.db.result
  sensitive = true
}

output "redis_url" {
  description = "Redis connection URL, or empty string when enable_redis is false."
  value       = var.enable_redis ? "redis://${aws_elasticache_cluster.this[0].cache_nodes[0].address}:6379/0" : ""
}
