# LLM Gateway

A production-grade API gateway that sits in front of multiple LLM providers
(OpenAI, Gemini, Grok) and adds fallback, caching, rate limits, cost tracking
and observability.

**Status:** Phase 0 complete (project skeleton, Docker, `/health`).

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

## Commands

| Command     | What it does                    |
|-------------|---------------------------------|
| `make test` | Run the test suite              |
| `make lint` | Ruff lint and format check      |
| `make fmt`  | Auto-fix lint and format issues |

## Roadmap

- [x] Phase 0: Repo and local setup
- [ ] Phase 1: Core gateway (providers, router, circuit breaker)
- [ ] Phase 2: Auth, rate limits, cache, usage tracking
- [ ] Phase 3: Observability (Prometheus, Grafana)
- [ ] Phase 4: Testing and load test
- [ ] Phase 5: Terraform on AWS
- [ ] Phase 6: Jenkins CI/CD
- [ ] Phase 7: Docs, demo, showcase
