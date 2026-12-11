# LLM Gateway

A production-grade API gateway that sits in front of multiple LLM providers
(OpenAI, Gemini, Grok). Apps call one OpenAI-compatible endpoint; the gateway adds
fallback, a circuit breaker, API keys, rate limits, response caching, and cost tracking.

**Status:** Phase 3 complete (Prometheus metrics, Grafana dashboard, alerts, structured logs, request IDs).

## Quick start (no Docker, no API keys)

Needs Python 3.12+.

```bash
make install
cp .env.example .env
make admin-key                 # prints a key; paste it into .env as ADMIN_API_KEY=...
make test                      # 142 tests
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

## Roadmap

- [x] Phase 0: Repo and local setup
- [x] Phase 1: Core gateway (providers, router, circuit breaker)
- [x] Phase 2: Auth, rate limits, cache, usage tracking
- [x] Phase 3: Observability (Prometheus, Grafana)
- [ ] Phase 4: Testing and load test
- [ ] Phase 5: Terraform on AWS
- [ ] Phase 6: Jenkins CI/CD
- [ ] Phase 7: Docs, demo, showcase
