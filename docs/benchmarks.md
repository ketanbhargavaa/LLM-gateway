# Benchmarks

Generated 2026-12-12 12:35 UTC on Darwin arm64, 10 CPU cores, Python 3.14.7.

> **Read this first.** These runs use the **mock providers**, so they measure the gateway's own overhead (auth, rate limiting, cache, database write, metrics), not real LLM speed. Real model calls take hundreds of milliseconds to seconds. The load generator and the services ran on the same machine and shared its CPU, so a dedicated load generator would show higher numbers.

## Throughput and latency

### Capacity sweep: `local`

| Target | Achieved | Failed | Dropped | p50 | p95 | p99 | Verdict |
|---|---|---|---|---|---|---|---|
| 50/s | 49.9/s | 0.000% | 0 | 50.7 ms | 69.5 ms | 72.4 ms | sustained |
| 100/s | 99.7/s | 0.000% | 0 | 47.6 ms | 66.8 ms | 69.3 ms | sustained |
| 200/s | 199.4/s | 0.000% | 0 | 46.5 ms | 66.2 ms | 74.0 ms | sustained |
| 400/s | 397.1/s | 0.000% | 0 | 82.9 ms | 186.7 ms | 212.6 ms | sustained |

*Sustained = under 0.1% errors, no dropped requests, p95 under 250 ms.*

**Highest sustained rate: 400 req/s** (p95 186.7 ms, p99 212.6 ms, 0.000% errors).

## Provider outage

| Run | Load | Outage | Requests | Failed | Served by fallback | p95 | p99 | Thresholds |
|---|---|---|---|---|---|---|---|---|
| local | 100/s for 90s | openai down 30s to 60s | 8999 | 0 | 2063 | 67.1 ms | 70.1 ms | PASSED |

## Traffic spike

| Run | Shape | Requests | Failed | Dropped | p95 | p99 | Thresholds |
|---|---|---|---|---|---|---|---|
| local | 30/s to 150/s and back | 6000 | 0.000% | 0 | 69.5 ms | 74.1 ms | PASSED |

## Reproduce

```bash
make up            # or: make run   (gateway in mock mode)
make loadtest-all  # runs every scenario
make loadtest-report
```
