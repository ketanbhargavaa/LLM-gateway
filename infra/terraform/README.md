# Terraform AWS Infrastructure (Phase 5)

Cost-optimized, modular Terraform configuration for deploying **LLM Gateway** on AWS ECS Fargate.

## Architecture & Cost-Optimization Choices

| Component | `dev` (Cost-Optimized) | `prod` | Why |
| :--- | :--- | :--- | :--- |
| **Compute** | ECS Fargate Spot (0.25 vCPU / 512 MiB, 1 task) | Fargate (1 base) + Fargate Spot burst (0.5 vCPU / 1 GiB) | Fargate Spot saves up to 70% vs on-demand; no EKS control plane ($73/mo saved). |
| **NAT Gateway** | Disabled (`enable_nat_gateway = false`) | Single NAT Gateway (`enable_nat_gateway = true`) | Running `dev` ECS tasks in public subnets with strict SG saves **~$32.40/mo**. |
| **Database** | RDS PostgreSQL 16 `db.t4g.micro`, Single-AZ, 20 GB gp3 | `db.t4g.micro` Multi-AZ, 7-day backups | `db.t4g.micro` is AWS Free Tier eligible (~$11.50/mo after Free Tier). |
| **Redis** | Disabled (`enable_redis = false`, in-memory fallback) | ElastiCache `cache.t4g.micro` | Saves **~$11.50/mo** in `dev`; single-task gateway uses built-in in-memory store. |
| **Secrets** | 2 bundled JSON secrets (`app-secrets` + `db-credentials`) | Same (with 30-day recovery window) | Bundling keys into 1 JSON secret costs $0.40/mo instead of $1.60/mo. |
| **Logs & ECR** | 7-day CloudWatch retention, max 5 ECR images | 30-day retention, max 10 ECR images | Prevents unbounded CloudWatch & ECR storage growth. |
| **Budget Alert** | Monthly AWS Budget alert (50%, 80%, 100% forecast) | Same | Early email warning before unexpected spend. |

### Estimated `dev` Cost (us-east-1, if left running 24/7)
- **ALB**: ~$16.20/mo (~$0.0225/hr)
- **RDS `db.t4g.micro`**: $0/mo on AWS Free Tier, or ~$11.50/mo (~$0.016/hr)
- **ECS Fargate Spot (0.25 vCPU / 512 MiB)**: ~$2.20/mo (~$0.003/hr)
- **Secrets Manager (2 secrets)**: ~$0.80/mo
- **Total**: **~$19/mo** on Free Tier (~**$0.026/hr** when spun up only for demos, or **~$31/mo** without Free Tier). Always run `terraform destroy` after demos!

---

## Usage

### 1. Bootstrap Remote State & Budget Alert (One-Time)

```bash
cd infra/terraform/bootstrap
terraform init
terraform apply -var="budget_alert_email=you@example.com" -var="monthly_budget_limit_usd=15"
```

Note the `state_bucket_name` and `lock_table_name` outputs.

### 2. Initialize & Deploy `dev`

```bash
cd infra/terraform/envs/dev
cp backend.hcl.example backend.hcl
cp terraform.tfvars.example terraform.tfvars
# Edit backend.hcl with your state_bucket_name from step 1
```

On the very first deploy (before an image exists in ECR), set `desired_count = 0` so the ALB and ECR are created first:

```bash
terraform init -backend-config=backend.hcl
terraform apply -var="desired_count=0"
```

Build and push the Docker image to ECR, then scale up to 1 task:

```bash
ECR_URL=$(terraform output -raw ecr_repository_url)
aws ecr get-login-password --region us-east-1 | docker login --username AWS --password-stdin "$ECR_URL"
docker build -t "$ECR_URL:latest" ../../..
docker push "$ECR_URL:latest"

terraform apply -var="desired_count=1"
```

Verify the gateway on the ALB URL:

```bash
curl "$(terraform output -raw gateway_url)/health"
```

### 3. Tear Down (Avoid Idle Charges)

```bash
terraform destroy
```
