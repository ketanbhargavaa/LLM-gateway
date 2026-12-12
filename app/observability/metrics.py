"""Prometheus metrics.

Deliberately NOT labelled by API key or request ID: every distinct label value creates a new
time series, which can overload Prometheus. Per-key numbers live in the database
(/admin/usage). Every label below has a small, fixed set of values.
"""

from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram
from prometheus_client.core import GaugeMetricFamily
from prometheus_client.gc_collector import GCCollector
from prometheus_client.process_collector import ProcessCollector
from prometheus_client.registry import Collector

if TYPE_CHECKING:
    from app.core.router import Attempt, Router

# Seconds. Dense around typical LLM latencies, wide enough for the 30 s provider timeout.
LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30)
BREAKER_VALUE = {"closed": 0, "half_open": 1, "open": 2}


class _BreakerCollector(Collector):
    """Reads breaker states at scrape time, so the gauge can never go stale."""

    def __init__(self, get_router: Callable[[], "Router | None"]) -> None:
        self._get_router = get_router

    def collect(self) -> Iterable[GaugeMetricFamily]:
        family = GaugeMetricFamily(
            "gateway_circuit_breaker_state",
            "Circuit breaker state per provider: 0=closed, 1=half_open, 2=open",
            labels=["provider"],
        )
        router = self._get_router()
        if router is not None:
            for provider in router.providers:
                state = router.breakers[provider.name].state.value
                family.add_metric([provider.name], BREAKER_VALUE[state])
        yield family


class Metrics:
    def __init__(self, get_router: Callable[[], "Router | None"] = lambda: None) -> None:
        self.registry = CollectorRegistry()
        r = self.registry

        self.http_requests = Counter(
            "gateway_http_requests_total",
            "HTTP requests by method, route template and status code",
            ["method", "route", "status"],
            registry=r,
        )
        self.http_duration = Histogram(
            "gateway_http_request_duration_seconds",
            "HTTP request duration in seconds",
            ["method", "route"],
            buckets=LATENCY_BUCKETS,
            registry=r,
        )
        self.chat_requests = Counter(
            "gateway_chat_requests_total",
            "Chat requests by outcome. provider is the one that answered, or 'none'.",
            ["result", "provider"],
            registry=r,
        )
        self.chat_duration = Histogram(
            "gateway_chat_request_duration_seconds",
            "Chat request duration in seconds, by outcome and answering provider",
            ["result", "provider"],
            buckets=LATENCY_BUCKETS,
            registry=r,
        )
        self.provider_attempts = Counter(
            "gateway_provider_attempts_total",
            "Calls to each provider by outcome: success, failed, timeout, skipped_circuit_open",
            ["provider", "outcome"],
            registry=r,
        )
        self.fallbacks = Counter(
            "gateway_fallbacks_total",
            "Requests answered by a provider other than the first one in PROVIDER_ORDER",
            ["to_provider"],
            registry=r,
        )
        self.tokens = Counter(
            "gateway_tokens_total",
            "Tokens sent to and received from providers (cache hits excluded)",
            ["provider", "type"],
            registry=r,
        )
        self.cost = Counter(
            "gateway_cost_usd_total",
            "Money spent on provider calls, in USD (cache hits excluded)",
            ["provider"],
            registry=r,
        )
        self.rejections = Counter(
            "gateway_rejections_total",
            "Requests refused before reaching a provider: rate_limit or budget_exceeded",
            ["reason"],
            registry=r,
        )
        self.dependency_errors = Counter(
            "gateway_dependency_errors_total",
            "Failures of Redis-backed features that the gateway worked around by failing open",
            ["dependency"],
            registry=r,
        )
        self.info = Gauge(
            "gateway_info", "Build information", ["version", "provider_mode"], registry=r
        )
        r.register(_BreakerCollector(get_router))
        ProcessCollector(registry=r)
        GCCollector(registry=r)

    # --- recording helpers ---
    def observe_http(self, method: str, route: str, status: int, seconds: float) -> None:
        self.http_requests.labels(method, route, str(status)).inc()
        self.http_duration.labels(method, route).observe(seconds)

    def observe_chat(self, result: str, provider: str, seconds: float) -> None:
        self.chat_requests.labels(result, provider).inc()
        self.chat_duration.labels(result, provider).observe(seconds)

    def observe_attempts(self, attempts: "list[Attempt]") -> None:
        for attempt in attempts:
            self.provider_attempts.labels(attempt.provider, attempt.outcome).inc()

    def observe_provider_usage(
        self, provider: str, prompt_tokens: int, completion_tokens: int, cost_microusd: int
    ) -> None:
        self.tokens.labels(provider, "prompt").inc(prompt_tokens)
        self.tokens.labels(provider, "completion").inc(completion_tokens)
        self.cost.labels(provider).inc(cost_microusd / 1_000_000)

    def observe_rejection(self, reason: str) -> None:
        self.rejections.labels(reason).inc()

    def observe_dependency_error(self, dependency: str) -> None:
        self.dependency_errors.labels(dependency).inc()
