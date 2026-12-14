# LLM Gateway

A production-grade API gateway that sits in front of multiple LLM providers
(OpenAI, Gemini, Grok). Apps call one OpenAI-compatible endpoint; the gateway adds
fallback, a circuit breaker, API keys, rate limits, response caching, and cost tracking.

**Status:** All build phases (Phases 0–7) are complete. 178 tests pass with a 95%+ branch coverage gate; local k6 benchmarks are recorded in [docs/benchmarks.md](docs/benchmarks.md).

## Architecture

```mermaid
flowchart LR
    Client["Client Apps<br/>(OpenAI-compatible)"] --> GW["LLM Gateway<br/>(FastAPI + Uvicorn)"]
    GW --> Auth["Auth + Limits<br/>(Postgres + Redis)"]
    GW --> Cache["Exact Cache<br/>(Redis / In-Memory)"]
    GW --> Router["Router + Circuit Breaker<br/>(OpenAI -> Gemini -> Grok)"]
    GW --> Usage["Usage + Cost Log<br/>(Micro-USD in Postgres)"]
    Prom["Prometheus + Alerts"] -->|"/metrics"| GW
    Graf["Grafana Dashboard"] --> Prom
```

Full diagrams for the **Application Flow**, **AWS Cost-Optimized Infrastructure (Terraform)**, and **Jenkins CI/CD Pipeline** are in [docs/architecture.md](docs/architecture.md).

## Quick start (no Docker, no API keys)

Needs Python 3.12+.

```bash
make install
cp .env.example .env
make admin-key                 # prints a key; paste it into .env as ADMIN_API_KEY=...
make test                      # 178 tests
make run                       # applies migrations, then serves http://localhost:8000/docs
```

Create a client API key (the key is shown once, so save it):

```bash
curl -s localhost:8000/admin/keys -H "Authorization: Bearer $ADMIN_API_KEY" \
  -H "Content-Type: application/json" -d '{"name":"my-app","rate_limit_per_minute":60}'
```

Call the gateway with it:

```bash
curl -si localhost:8000/v1/chat/completions -H "Authorization: Bearer gw-..." \
  -H "Content-Type: application/json" \
  -d '{"temperature":0,"messages":[{"role":"user","content":"hello"}]}'
```

Run it twice: the second response has `X-Gateway-Cache: HIT`.

## Full stack with Docker (Postgres + Redis)

```bash
# Docker Desktop must be running; ADMIN_API_KEY must be set in .env
make up
```

## Endpoints

| Endpoint | Auth | Purpose |
|---|---|---|
| `POST /v1/chat/completions` | client key | OpenAI-compatible chat |
| `GET /v1/usage` | client key | Your requests, tokens, cost and remaining budget this month |
| `POST /admin/keys` | admin key | Create a key (rate limit, optional monthly budget in USD) |
| `GET /admin/keys` | admin key | List keys (never shows secrets) |
| `DELETE /admin/keys/{id}` | admin key | Revoke a key |
| `GET /admin/usage` | admin key | Usage of every key this month |
| `GET /providers/status` | admin key | Circuit-breaker state of each provider |
| `PUT /admin/mock-providers/{name}` | admin key | Break or heal a mock provider at runtime (mock mode; drives the demo) |
| `GET /admin/mock-providers` | admin key | Current failure rate and latency of the mock providers |
| `GET /metrics` | none (see note) | Prometheus scrape endpoint |
| `GET /health` | none | Liveness |

> `/metrics` is unauthenticated, as is normal for Prometheus, and is only reachable on the Docker
> network and `localhost` here. When deploying (Phase 5), block it from the public internet at the
> load balancer.

## Testing

```bash
make test         # 178 tests in a few seconds; needs no services
make test-cov     # adds a coverage report and fails the build below 95% (currently 99%)
make test-real    # the whole suite against real PostgreSQL and Redis (needs Docker)
```

- **Unit and API tests** cover routing, the circuit breaker, auth, rate limits, cache, budgets,
  metrics, logging, request IDs, and the failure paths (provider crashes, corrupt cache entries,
  an unreachable Redis).
- **Real services.** `make test-real` uses throwaway Postgres and Redis containers on separate
  ports. The tests refuse to run against a database whose name does not contain `test`.
- **Concurrency tests** check that the rate limiter lets exactly the limit through under 300
  simultaneous requests, that only one probe reaches a recovering provider, that no request is
  lost or double-counted across the database, metrics and request IDs, and that Redis counters
  stay atomic.
- **Alert rules** have their own unit tests (`make alert-tests`).

## Load testing

Load tests use [k6](https://k6.io) and are in `loadtest/`. They need the gateway running in mock
mode and `ADMIN_API_KEY` in `.env`.

```bash
make up                    # gateway + Postgres + Redis (or: make run)
# In another terminal:
make loadtest-all          # runs every scenario, writes docs/benchmarks.md, exits non-zero if any threshold fails
# If Compose reports a stale/missing network:
make reset-stack
```

| Scenario | What it proves |
|---|---|
| `steady.js` | Latency and errors at a fixed request rate. `make loadtest-sweep` repeats it at 50, 100, 200 and 400 requests/s to find where the gateway saturates |
| `spike.js` | A sudden 5x traffic jump, then recovery |
| `outage.js` | Steady traffic while the primary provider is broken and healed. **Passes only if no client request fails** and the fallback really served traffic |

k6 runs in Docker by default. With a native install (`brew install k6`) add `NATIVE=1`. Results
are written to `docs/benchmarks.md` by `make loadtest-report`. The report states what was
measured: mock providers mean it shows the **gateway's own overhead**, not LLM speed, and the load
generator shares the machine's CPU. Use your own results when you quote numbers.

## Observability

```bash
make up                      # gateway + Postgres + Redis + Prometheus + Grafana
```

- Grafana: http://localhost:3000 (user `admin`, password `admin` locally). The **LLM Gateway**
  dashboard opens automatically.
- Prometheus: http://localhost:9090 (graphs, targets, and the alert rules under *Alerts*).
- Raw metrics: http://localhost:8000/metrics

**Dashboard panels:** requests/sec, success rate, p95 latency, cache hit ratio, fallbacks/sec,
spend, circuit-breaker state per provider, requests by provider, latency percentiles, provider
attempts by outcome, HTTP status codes, tokens/minute, rejected requests.

**Alerts** (`infra/monitoring/prometheus/alerts.yml`): GatewayDown, ProviderCircuitOpen,
AllProvidersUnavailable, HighErrorRate, HighLatencyP95, HighFallbackRate. They appear in
Prometheus and Grafana; sending them to email or Slack needs Alertmanager (not included yet).
Run the alert unit tests with `make alert-tests`.

**Logs** are one JSON object per line with a `request_id`. Send your own `X-Request-ID`
(8-64 letters, digits, `.`, `_`, `-`) or one is generated; it comes back in the response header.
Prompts and replies are never logged, only metadata (provider, tokens, cost, status). Use
`LOG_FORMAT=text` for readable local output.

**Metric design.** No metric is labelled by API key or request ID, because every distinct label
value creates a new time series and can overload Prometheus. Per-key detail is in the database
(`/admin/usage`). Cache hits appear as their own `cache` provider so they never look like a real
provider answering.

### The outage demo (30 seconds to record)

Terminal 1: `make up` and open the dashboard. Then in terminal 2 (after `make install`):

```bash
make demo-traffic RPS=20 DURATION=180   # steady traffic; creates its own API key
make demo-break PROVIDER=openai         # in a third terminal: the primary starts failing
make demo-heal PROVIDER=openai          # ...and later recovers
```

Watch the breaker turn red, traffic shift to `mock-gemini`, fallbacks rise, and the success rate
stay at 100%. After healing, the breaker goes half-open, then closed. In a test run of this
scenario, 3,000 requests produced 0 client errors while OpenAI was down for about 85 seconds.

## How it works

1. **Auth.** `Authorization: Bearer <key>`. Keys are random 256-bit values; only a SHA-256 hash
   is stored, so a database leak does not reveal usable keys.
2. **Rate limit.** Fixed one-minute window per key, counted in Redis (or in memory without
   `REDIS_URL`). Responses carry `X-RateLimit-*` headers; over the limit returns `429` with
   `Retry-After`.
3. **Budget.** If a key has a monthly budget and has spent it, requests return `429
   budget_exceeded`. The request that crosses the line is allowed, so a key can overshoot by one
   request.
4. **Cache.** Exact-match, per key. By default only `temperature: 0` requests are cached
   (`CACHE_MODE=deterministic`), because caching random output changes behaviour. Header:
   `X-Gateway-Cache: HIT | MISS | BYPASS`. Cache hits cost nothing and are still logged.
5. **Routing.** Providers are tried in `PROVIDER_ORDER`. Provider-side failures fall back to the
   next provider and count against that provider's circuit breaker (see Phase 1 notes below).
6. **Usage.** Every request, including cache hits and failures, is written to `usage_logs` with
   tokens, cost, provider, and latency. Cost comes from `pricing.json` (edit it for the models
   you use; unknown models are recorded as cost 0 with a warning).

### Design decisions

- **Fail open.** If Redis is down, rate limiting and caching are skipped and requests still work.
  Availability is preferred over strictness here; the error is logged.
- **Money as integers.** Costs are stored as micro-dollars, so there is no float rounding drift.
- **Client fields pass through.** `top_p`, `tools`, roles like `developer` and `tool`, and
  list-style content are forwarded to the provider unchanged.
- **Separate admin key.** Admin endpoints use `ADMIN_API_KEY` from the environment and are
  disabled while it is unset.

### Phase 1 notes (routing)

A client-side error (400, 422) is returned immediately and does not trip the breaker. After
`BREAKER_FAILURE_THRESHOLD` consecutive provider failures a provider is skipped for
`BREAKER_COOLDOWN_SECONDS`, then one probe request tests recovery. Each provider uses its own
configured model; the client's `model` field is not forwarded yet. Streaming is not supported yet.

### Outage demo

```bash
MOCK_PRIMARY_FAILURE_RATE=1.0 make run
```

Every request still succeeds (served by `mock-gemini`); after 3 failures `mock-openai` shows
`"state": "open"` in `/providers/status`.

## Known limitations

- **The budget can be overshot under concurrency.** The budget is checked before a request and
  spend is recorded after it, so simultaneous requests can all pass the check. Measured with a
  budget of exactly one request: 5 simultaneous requests were all served, and 50 simultaneous
  requests served 15 (the size of the database connection pool). Closing this needs an atomic
  reservation, for example a spend counter in Redis.
- **A burst can reach a failing provider before the breaker opens.** Requests already in flight
  are not stopped, so a failing provider can be called more than `BREAKER_FAILURE_THRESHOLD`
  times. Every client still gets an answer from the fallback.
- **Rate limiting and caching fail open.** If Redis is down, requests are still served, but
  limits and cache stop working. The failures are counted in `gateway_dependency_errors_total` and
  raise the `DependencyErrors` alert.
- **Capacity is bounded by one process.** On a single shared CPU core the gateway sustained about
  100 requests/s cleanly and saturated near 170-190. Running more workers (`uvicorn --workers N`)
  needs Redis so limits are shared, and has not been load tested.

- The fixed rate-limit window allows up to 2x the limit across a minute boundary.
- Without `REDIS_URL`, limits, cache, and circuit-breaker state are per process.
- The budget check reads the database on every request; a Redis-cached running total would be
  faster at high volume.
- The live provider adapters and the Docker setup (including the Grafana dashboard rendering) have
  not been run against real services yet.
- Alerts are not delivered anywhere yet (no Alertmanager).
- The breaker gauge shows `open` until the next request after the cooldown, because the breaker
  only moves to half-open when a request arrives.
- Alert rates use 5-minute windows, so `HighFallbackRate` stays active for a few minutes after a
  provider recovers.

## Commands

| Command | What it does |
|---|---|
| `make install` | Create the virtual environment and install dependencies |
| `make migrate` | Apply database migrations |
| `make run` | Migrate, then start the server with auto-reload |
| `make test` / `make lint` / `make fmt` | Tests, lint check, auto-fix |
| `make admin-key` | Generate a random admin key |
| `make demo-traffic` / `demo-break` / `demo-heal` / `demo-status` | Observability demo helpers |
| `make dashboard` | Regenerate the Grafana dashboard JSON from `scripts/build_dashboard.py` |
| `make alert-tests` | Unit-test the Prometheus alert rules |
| `make up` / `make down` | Start or stop the Docker stack |

## Measured Results (Local k6, Mock Providers)

See [docs/benchmarks.md](docs/benchmarks.md) for full details and reproduction commands.

| Scenario | Load | Requests | Failed | p95 Latency | Notes |
|---|---|---|---|---|---|
| Capacity sweep | `400 req/s` (`397.1/s` achieved) | — | `0.000%` | `186.7 ms` | Highest sustained rate (`0` dropped) |
| Provider outage | `100 req/s` for `90s` | `8,999` | `0` | `67.1 ms` | `openai` down `30s–60s`; `2,063` served by fallback |
| Traffic spike | `30/s → 150/s → 30/s` | `6,000` | `0.000%` | `69.5 ms` | `0` dropped requests |

## AWS Infrastructure & Cost Breakdown

Terraform modules live in [infra/terraform/](infra/terraform/README.md) (`bootstrap`, `network`, `registry`, `database`, `secrets`, `compute`, `envs/dev`, `envs/prod`).

| Component | `dev` (Cost-Optimized) | Monthly (24/7) | Cost-Saving Choice |
|---|---|---|---|
| **ECS Fargate** | `FARGATE_SPOT`, `0.25 vCPU / 512 MiB`, 1 task | ~\$2.20 | 100% Spot (-70% vs on-demand); `desired_count=0` pauses compute |
| **NAT Gateway** | Disabled | \$0.00 | ECS in public subnets with strict SG (saves ~\$32.40/mo) |
| **RDS PostgreSQL 16** | `db.t4g.micro`, Single-AZ, 20 GB `gp3` | \$0 (Free Tier) / ~\$11.50 | `skip_final_snapshot=true`, `backup_retention_period=0` in `dev` |
| **ElastiCache Redis** | Disabled (`enable_redis=false`) | \$0.00 | Uses built-in in-memory store in `dev` (saves ~\$11.50/mo) |
| **ALB + Secrets** | 1 ALB + 2 bundled JSON secrets | ~\$17.00 | Bundled JSON secrets (2 secrets instead of 5) + AWS Budgets alert |
| **Total (`dev`)** | **~\$0.026/hr** during demos | **~\$19/mo** (Free Tier) | Run `terraform destroy` after demos for **\$0** idle cost |

## CI/CD Pipeline (Jenkins)

The [Jenkinsfile](Jenkinsfile) automates linting, testing, vulnerability scanning, and ECS Fargate deployment:

1. **Lint** — `ruff check .` and `ruff format --check .`.
2. **Test & Coverage** — `pytest` with branch coverage (`fail_under = 95` in `pyproject.toml`) and JUnit reporting.
3. **Build Image** — Multi-stage Docker build (`Dockerfile`, non-root user).
4. **Trivy Image Scan** — Scans the built image and **fails the build** on `HIGH` or `CRITICAL` vulnerabilities with available fixes (`--exit-code 1 --ignore-unfixed`).
5. **Push to ECR** — Tags with `<short-sha>-<build>` and `latest`, then pushes to ECR (on `main`/`master` when `SKIP_DEPLOY` is false).
6. **Deploy to ECS & Smoke Check** — Registers a new ECS task definition revision with the new image, updates the Fargate service, waits for stability, and verifies `GET /health` on the ALB.

**Required Jenkins setup:**
- Plugins: *Pipeline*, *Docker Pipeline*, *CloudBees AWS Credentials* (`aws-credentials` credential ID with ECR + ECS + ELBv2 permissions).
- Tools on agent: Python 3.12+, Docker, AWS CLI v2 (`trivy` binary optional — falls back to `aquasec/trivy` container).

## Roadmap

- [x] Phase 0: Repo and local setup
- [x] Phase 1: Core gateway (providers, router, circuit breaker)
- [x] Phase 2: Auth, rate limits, cache, usage tracking
- [x] Phase 3: Observability (Prometheus, Grafana)
- [x] Phase 4: Testing and load test (implementation complete; final benchmark runs/report pending)
- [x] Phase 5: Terraform on AWS
- [x] Phase 6: Jenkins CI/CD
- [x] Phase 7: Docs, demo, showcase

Demo script, LinkedIn post, resume bullets, and manual verification checklist: [docs/showcase.md](docs/showcase.md).
