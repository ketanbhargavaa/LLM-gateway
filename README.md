# LLM Gateway

A production-grade API gateway that sits in front of multiple LLM providers
(OpenAI, Gemini, Grok) and adds fallback, caching, rate limits, cost tracking
and observability.

**Status:** Phase 1 complete (providers, router with fallback, circuit breaker, `/v1/chat/completions`).

## Quick start

```bash
# Local (needs Python 3.12+; no need to activate the venv)
make install
make test
make run            # http://localhost:8000/docs

# Docker (Docker Desktop must be running)
make up
curl http://localhost:8000/health
```

## Try it (no API keys needed)

```bash
make run
curl -s http://localhost:8000/v1/chat/completions -H "Content-Type: application/json" \
  -d '{"model":"auto","messages":[{"role":"user","content":"hello"}]}' -i
```

The `X-Gateway-Provider` response header shows which provider answered.

### Outage demo

Simulate the primary provider going down, then watch the gateway fall back and the
circuit breaker open:

```bash
MOCK_PRIMARY_FAILURE_RATE=1.0 make run     # in one terminal
for i in 1 2 3 4 5; do curl -si localhost:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"hi"}]}' | grep -i x-gateway; done
curl -s localhost:8000/providers/status
```

Every request still succeeds (served by `mock-gemini`), and after 3 failures
`mock-openai` shows `"state": "open"` and stops being called until the cooldown ends.

## How it works

- `POST /v1/chat/completions` accepts the OpenAI request format.
- The router tries providers in `PROVIDER_ORDER`. A provider-side failure (timeout, 5xx,
  429, bad key) counts against that provider's circuit breaker and the next provider is tried.
- A client-side error (400, 422...) is returned immediately: another provider would reject it too.
- After `BREAKER_FAILURE_THRESHOLD` consecutive failures a provider is skipped for
  `BREAKER_COOLDOWN_SECONDS`, then one probe request tests whether it has recovered.
- Each provider uses its own configured model; the client's `model` field is accepted but
  not forwarded yet (model aliases come in a later phase).
- OpenAI, Gemini and Grok share one adapter because all three expose an OpenAI-compatible API.
- Streaming is not supported yet.

## Commands

| Command     | What it does                    |
|-------------|---------------------------------|
| `make test` | Run the test suite              |
| `make lint` | Ruff lint and format check      |
| `make fmt`  | Auto-fix lint and format issues |

## Roadmap

- [x] Phase 0: Repo and local setup
- [x] Phase 1: Core gateway (providers, router, circuit breaker)
- [ ] Phase 2: Auth, rate limits, cache, usage tracking
- [ ] Phase 3: Observability (Prometheus, Grafana)
- [ ] Phase 4: Testing and load test
- [ ] Phase 5: Terraform on AWS
- [ ] Phase 6: Jenkins CI/CD
- [ ] Phase 7: Docs, demo, showcase
