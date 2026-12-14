# Phase 7: Demo, Showcase & Manual Verification Guide

## 1. 30-Second Outage Demo Script

Record this sequence to demonstrate automatic failover and circuit-breaker recovery with zero failed client requests:

1. **Start the local stack** (Terminal 1):
   ```bash
   cp .env.example .env
   make admin-key   # paste output into .env as ADMIN_API_KEY=...
   make up
   ```
   Open Grafana at `http://localhost:3000` (`admin` / `admin`) — the **LLM Gateway** dashboard loads automatically.

2. **Start steady traffic** (Terminal 2):
   ```bash
   make demo-traffic RPS=20 DURATION=120
   ```

3. **Break the primary provider mid-stream** (Terminal 3):
   ```bash
   make demo-break PROVIDER=openai
   ```
   Watch Grafana:
   - `openai` circuit breaker transitions `closed` → `open` (red) after 3 failures.
   - Traffic shifts seamlessly to `mock-gemini`.
   - `fallbacks/sec` rises while **Success Rate stays at 100%**.

4. **Heal the primary provider** (Terminal 3, ~20–30s later):
   ```bash
   make demo-heal PROVIDER=openai
   ```
   Watch Grafana: after the 30s cooldown, one probe succeeds (`half-open` → `closed`) and traffic returns to `mock-openai`.

5. **Carousel Screenshots to Capture**:
   - Architecture diagram ([docs/architecture.md](architecture.md))
   - Grafana dashboard during normal traffic vs. during provider outage (100% success rate)
   - k6 benchmark summary ([docs/benchmarks.md](benchmarks.md))
   - Terraform cost-optimization breakdown ([infra/terraform/README.md](../infra/terraform/README.md))

> **Tip for GitHub:** Convert your 30s screen recording to a compressed GIF (`docs/demo.gif`, under 5–10 MB) for `README.md`, and keep raw `.mp4`/`.mov` files out of Git (they are ignored in `.gitignore`).

---

## 2. LinkedIn Post Draft

> Most teams integrating LLMs end up rewriting the same boilerplate: retries, provider fallbacks, rate limits, and wondering why their monthly API bill spiked.
>
> I built **LLM Gateway** from scratch — a self-hosted, OpenAI-compatible API gateway (`POST /v1/chat/completions`) in Python/FastAPI with:
> - **Automatic provider failover & circuit breaker** (`OpenAI → Gemini → Grok`)
> - **Per-key rate limiting & exact-match caching** in Redis (with fail-open in-memory fallback)
> - **Micro-dollar cost tracking & monthly budgets** per API key in PostgreSQL
> - **Prometheus + Grafana observability** with unit-tested alert rules (`promtool`)
> - **Cost-optimized AWS Terraform** (ECS Fargate Spot, no NAT Gateway in `dev`, RDS `db.t4g.micro`, bundled Secrets Manager) + **Jenkins CI/CD** with Trivy vulnerability gating
>
> **Measured results (mock providers, local load test with k6):**
> - Sustained **400 req/s** (`p95 = 186.7 ms`, `0.000%` errors)
> - **Outage test:** `100 req/s` for 90s while breaking the primary provider for 30s → **8,999 requests, 0 failed**, 2,063 served by fallback (`p95 = 67.1 ms`)
> - **178 automated tests** with **95%+** branch coverage gate
>
> Repo: https://github.com/ketanbhargavaa/LLM-gateway
>
> #DevOps #Terraform #AWS #FastAPI #LLM #Observability #CICD #Jenkins

---

## 3. Resume Bullets

- **Built a production-grade, OpenAI-compatible LLM Gateway** (FastAPI, PostgreSQL, Redis) with automatic multi-provider fallback (`OpenAI`, `Gemini`, `Grok`), circuit breaking, SHA-256 API key auth, per-key rate limits, exact-match caching, and micro-USD cost tracking.
- **Validated resilience & overhead under k6 load tests**, sustaining **400 req/s** (`p95 = 186.7 ms`, `0%` errors) and surviving a simulated 30s primary-provider outage at `100 req/s` (**8,999 requests, 0 failures**, 2,063 served via fallback) with **178 tests** enforced at a **95%+** coverage gate.
- **Provisioned cost-optimized AWS infrastructure with modular Terraform** (ECS Fargate Spot, ALB, RDS PostgreSQL `db.t4g.micro`, ECR, Secrets Manager, S3/DynamoDB remote state, AWS Budgets), cutting `dev` idle/demo cost by eliminating NAT Gateways and optional ElastiCache (~**\$0.026/hr** active demo cost).
- **Automated CI/CD with Jenkins & Trivy**, running `ruff` lint, `pytest` coverage gates, multi-stage Docker builds, `HIGH`/`CRITICAL` CVE blocking, ECR pushes, and zero-downtime ECS Fargate rollouts with `/health` smoke checks.

---

## 4. Manual End-to-End Verification Checklist

- [ ] `make lint` and `make test-cov` pass locally
- [ ] `make alert-tests` passes Prometheus alert unit tests
- [ ] `make up` starts Gateway, Postgres, Redis, Prometheus, and Grafana with one command
- [ ] Create key (`POST /admin/keys`), send two identical `temperature: 0` requests (`X-Gateway-Cache: MISS` then `HIT`), verify `/v1/usage`
- [ ] Trigger rate limit (`429`) and budget limit (`429 budget_exceeded`)
- [ ] Run `make demo-traffic`, `make demo-break`, `make demo-heal` and confirm Grafana shows 0 client errors
- [ ] `make tf-validate` passes for `bootstrap`, `envs/dev`, and `envs/prod`
- [ ] (Optional AWS live check) `bootstrap` -> `envs/dev` apply -> `curl /health` on ALB -> `terraform destroy`
