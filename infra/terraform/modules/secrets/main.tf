# Generate a secure admin key automatically if none is provided.
resource "random_password" "admin_api_key" {
  count   = var.admin_api_key == "" ? 1 : 0
  length  = 32
  special = false
}

locals {
  effective_admin_key = var.admin_api_key != "" ? var.admin_api_key : "adm-${random_password.admin_api_key[0].result}"
}

# Bundle application secrets into a single JSON secret ($0.40/mo instead of $1.60/mo).
resource "aws_secretsmanager_secret" "app" {
  name                    = "${var.name_prefix}/app-secrets"
  description             = "LLM Gateway admin and provider API keys"
  recovery_window_in_days = var.recovery_window_in_days

  tags = {
    Name = "${var.name_prefix}-app-secrets"
  }
}

resource "aws_secretsmanager_secret_version" "app" {
  secret_id = aws_secretsmanager_secret.app.id
  secret_string = jsonencode({
    ADMIN_API_KEY  = local.effective_admin_key
    OPENAI_API_KEY = var.openai_api_key
    GEMINI_API_KEY = var.gemini_api_key
    XAI_API_KEY    = var.xai_api_key
  })
}

# Store RDS credentials and full asyncpg DATABASE_URL in one JSON secret.
resource "aws_secretsmanager_secret" "db" {
  name                    = "${var.name_prefix}/db-credentials"
  description             = "PostgreSQL credentials and DATABASE_URL for LLM Gateway"
  recovery_window_in_days = var.recovery_window_in_days

  tags = {
    Name = "${var.name_prefix}-db-credentials"
  }
}

resource "aws_secretsmanager_secret_version" "db" {
  secret_id = aws_secretsmanager_secret.db.id
  secret_string = jsonencode({
    username     = var.db_username
    password     = var.db_password
    host         = var.db_host
    port         = var.db_port
    dbname       = var.db_name
    DATABASE_URL = "postgresql+asyncpg://${var.db_username}:${urlencode(var.db_password)}@${var.db_host}:${var.db_port}/${var.db_name}"
  })
}
