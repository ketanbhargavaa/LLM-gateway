# LLM Gateway

A production-grade API gateway that sits in front of multiple LLM providers
(OpenAI, Gemini, Grok). Apps call one OpenAI-compatible endpoint; the gateway adds
fallback, a circuit breaker, API keys, rate limits, response caching, and cost tracking.

**Status:** Phase 2 complete (auth, rate limits, cache, usage and cost tracking, migrations).

## Quick start (no Docker, no API keys)

Needs Python 3.12+.

```bash
make install
cp .env.example .env
make admin-key                 # prints a key; paste it into .env as ADMIN_API_KEY=...
make test                      # 106 tests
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
| `GET /health` | none | Liveness |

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
- The live provider adapters and the Docker setup have not been run against real services yet.

## Commands

| Command | What it does |
|---|---|
| `make install` | Create the virtual environment and install dependencies |
| `make migrate` | Apply database migrations |
| `make run` | Migrate, then start the server with auto-reload |
| `make test` / `make lint` / `make fmt` | Tests, lint check, auto-fix |
| `make admin-key` | Generate a random admin key |
| `make up` / `make down` | Start or stop the Docker stack |

## Roadmap

- [x] Phase 0: Repo and local setup
- [x] Phase 1: Core gateway (providers, router, circuit breaker)
- [x] Phase 2: Auth, rate limits, cache, usage tracking
- [ ] Phase 3: Observability (Prometheus, Grafana)
- [ ] Phase 4: Testing and load test
- [ ] Phase 5: Terraform on AWS
- [ ] Phase 6: Jenkins CI/CD
- [ ] Phase 7: Docs, demo, showcase
