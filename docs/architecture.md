# Architecture & Diagrams

This document captures the three core views of **LLM Gateway**:
1. [Application & Request Flow](#1-application--request-flow)
2. [AWS Cost-Optimized Infrastructure (Terraform)](#2-aws-cost-optimized-infrastructure-terraform)
3. [Jenkins CI/CD Pipeline](#3-jenkins-cicd-pipeline)

---

## 1. Application & Request Flow

```mermaid
flowchart LR
    Client["Client Apps<br/>(OpenAI-compatible SDK / curl)"]
    Admin["Admin / Ops<br/>(/admin/*, /providers/status)"]

    subgraph GW["LLM Gateway (FastAPI + Uvicorn, :8000)"]
        direction LR
        MW["Middleware<br/>Request ID + JSON Logs<br/>+ Prometheus Metrics"]
        Auth["Auth & Budget<br/>SHA-256 Key Lookup<br/>Monthly Micro-USD Check"]
        RL["Rate Limiter<br/>Fixed 1-min Window<br/>(Fail-Open)"]
        Cache["Exact Cache<br/>temperature=0<br/>HIT / MISS / BYPASS"]
        Router["Router & Circuit Breaker<br/>Closed -> Open -> Half-Open"]
        Usage["Usage Logger<br/>Tokens + Micro-USD Cost<br/>(pricing.json)"]
    end

    PG[("PostgreSQL 16<br/>api_keys, usage_logs")]
    Redis[("Redis 7<br/>(or In-Memory Store)<br/>Counters + Cache")]

    subgraph Providers["LLM Providers (Fallback Order)"]
        direction TB
        OpenAI["OpenAI<br/>(or Mock Primary)"]
        Gemini["Google Gemini<br/>(OpenAI-compat)"]
        Grok["xAI Grok<br/>(OpenAI-compat)"]
    end

    Prom["Prometheus<br/>Scrapes /metrics<br/>+ alerts.yml"]
    Graf["Grafana<br/>Gateway Dashboard"]

    Client -->|"POST /v1/chat/completions<br/>GET /v1/usage"| MW
    Admin -->|"Bearer ADMIN_API_KEY"| MW
    MW --> Auth --> RL --> Cache --> Router
    Router -->|"1st"| OpenAI
    Router -->|"Fallback"| Gemini
    Router -->|"Fallback"| Grok
    Router --> Usage

    Auth -.->|"Validate key & spend"| PG
    Usage -->|"Insert usage_logs"| PG
    RL -.->|"INCR / EXPIRE"| Redis
    Cache -.->|"GET / SETEX"| Redis
    Prom -->|"GET /metrics"| GW
    Graf -->|"PromQL"| Prom
```

---

## 2. AWS Cost-Optimized Infrastructure (Terraform)

Designed to keep `dev` idle/demo costs minimal (~**\$0.026/hr** when running, **\$0** after `terraform destroy`) by eliminating NAT Gateways (-\$32.40/mo), using 100% Fargate Spot (-70% compute), disabling ElastiCache in `dev` (-\$11.50/mo), and bundling Secrets Manager entries.

```mermaid
flowchart TB
    Internet(("Internet"))

    subgraph Bootstrap["Terraform Bootstrap (One-Time)"]
        S3["S3 State Bucket<br/>(AES-256 + Versioning)"]
        DDB["DynamoDB Lock Table<br/>(PAY_PER_REQUEST = $0 idle)"]
        Budget["AWS Budgets Alert<br/>(50% / 80% / 100% email)"]
    end

    subgraph AWS["AWS VPC (2 Availability Zones)"]
        IGW["Internet Gateway"]

        subgraph PubSub["Public Subnets"]
            ALB["Application Load Balancer<br/>HTTP :80 (optional HTTPS :443)<br/>Health check: GET /health"]
            ECS["ECS Fargate Service<br/>dev: 100% FARGATE_SPOT (0.25 vCPU / 512 MiB)<br/>prod: 1 FARGATE base + SPOT burst"]
        end

        subgraph PrivSub["Private Subnets (No Internet Access)"]
            RDS[("RDS PostgreSQL 16<br/>db.t4g.micro (20 GB gp3)<br/>Encrypted, Single-AZ in dev")]
            EC[("ElastiCache Redis 7.1<br/>cache.t4g.micro<br/>(prod only; disabled in dev)")]
        end
    end

    ECR["Amazon ECR<br/>Scan on push + Lifecycle<br/>(keep 5 dev / 10 prod images)"]
    SM["AWS Secrets Manager<br/>1. app-secrets (JSON)<br/>2. db-credentials (JSON)"]
    CW["CloudWatch Logs<br/>/ecs/llm-gateway-dev<br/>(7-day retention)"]

    Internet --> IGW --> ALB
    ALB -->|":8000 (ALB SG)"| ECS
    ECS -->|":5432 (ECS SG only)"| RDS
    ECS -.->|":6379 (prod only)"| EC
    ECS -.->|"Pull image"| ECR
    ECS -.->|"Inject env secrets"| SM
    ECS -->|"awslogs"| CW
```

---

## 3. Jenkins CI/CD Pipeline

Defined in [Jenkinsfile](../Jenkinsfile). Every build runs lint, unit/integration tests with a 95% coverage gate, and a Trivy vulnerability scan before pushing to ECR and rolling out to ECS Fargate.

```mermaid
flowchart LR
    Push["Git Push / Trigger"] --> Checkout["1. Checkout<br/>Compute SHORT_SHA & IMAGE_TAG"]
    Checkout --> Lint["2. Lint<br/>ruff check .<br/>ruff format --check ."]
    Lint --> Test["3. Test & Coverage<br/>pytest --cov<br/>(fails if coverage < 95%)"]
    Test --> Build["4. Build Image<br/>docker build (multi-stage)"]
    Build --> Trivy["5. Trivy Image Scan<br/>Fail on HIGH / CRITICAL<br/>(--ignore-unfixed)"]
    Trivy -->|"main / master<br/>(SKIP_DEPLOY=false)"| ECR["6. Push to ECR<br/>:<sha>-<build> & :latest"]
    ECR --> Deploy["7. Deploy to ECS<br/>Register new task def<br/>update-service + wait stable"]
    Deploy --> Smoke["8. Smoke Check<br/>curl http://<ALB>/health"]
    Smoke --> Clean["Post: JUnit Report<br/>& docker rmi cleanup"]
```
