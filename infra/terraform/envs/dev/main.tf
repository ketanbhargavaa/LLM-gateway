terraform {
  required_version = ">= 1.6"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

  backend "s3" {}
}

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project     = var.project_name
      Environment = "dev"
      ManagedBy   = "terraform"
    }
  }
}

locals {
  name_prefix     = "${var.project_name}-dev"
  container_image = var.container_image != "" ? var.container_image : "${module.registry.repository_url}:${var.image_tag}"
}

module "network" {
  source = "../../modules/network"

  name_prefix        = local.name_prefix
  vpc_cidr           = var.vpc_cidr
  enable_nat_gateway = var.enable_nat_gateway
  enable_https       = var.acm_certificate_arn != ""
}

module "registry" {
  source = "../../modules/registry"

  repository_name = local.name_prefix
  force_delete    = true
  max_image_count = 5
}

module "database" {
  source = "../../modules/database"

  name_prefix             = local.name_prefix
  private_subnet_ids      = module.network.private_subnet_ids
  db_security_group_id    = module.network.db_security_group_id
  redis_security_group_id = module.network.redis_security_group_id

  db_instance_class       = var.db_instance_class
  multi_az                = false
  backup_retention_period = 0
  skip_final_snapshot     = true
  deletion_protection     = false
  enable_redis            = var.enable_redis
}

module "secrets" {
  source = "../../modules/secrets"

  name_prefix             = local.name_prefix
  recovery_window_in_days = 0

  admin_api_key  = var.admin_api_key
  openai_api_key = var.openai_api_key
  gemini_api_key = var.gemini_api_key
  xai_api_key    = var.xai_api_key

  db_username = module.database.db_username
  db_password = module.database.db_password
  db_host     = module.database.db_host
  db_port     = module.database.db_port
  db_name     = module.database.db_name
}

module "compute" {
  source = "../../modules/compute"

  name_prefix           = local.name_prefix
  environment           = "dev"
  vpc_id                = module.network.vpc_id
  public_subnet_ids     = module.network.public_subnet_ids
  ecs_subnet_ids        = var.enable_nat_gateway ? module.network.private_subnet_ids : module.network.public_subnet_ids
  assign_public_ip      = !var.enable_nat_gateway
  alb_security_group_id = module.network.alb_security_group_id
  ecs_security_group_id = module.network.ecs_security_group_id

  container_image  = local.container_image
  task_cpu         = var.task_cpu
  task_memory      = var.task_memory
  cpu_architecture = var.cpu_architecture
  desired_count    = var.desired_count

  # 100% Fargate Spot in dev (~70% cheaper than on-demand Fargate).
  fargate_base        = 0
  fargate_weight      = 0
  fargate_spot_weight = 1

  log_retention_days        = 7
  enable_container_insights = false
  alb_deletion_protection   = false
  acm_certificate_arn       = var.acm_certificate_arn

  app_secret_arn = module.secrets.app_secret_arn
  db_secret_arn  = module.secrets.db_secret_arn
  redis_url      = module.database.redis_url

  provider_mode             = var.provider_mode
  provider_order            = var.provider_order
  openai_model              = var.openai_model
  gemini_model              = var.gemini_model
  xai_model                 = var.xai_model
  mock_latency_ms           = var.mock_latency_ms
  mock_primary_failure_rate = var.mock_primary_failure_rate
}
