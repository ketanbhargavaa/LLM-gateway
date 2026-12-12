#!/usr/bin/env python3
"""Generate the Grafana dashboard JSON.

Edit the panels here and run `python scripts/build_dashboard.py`, instead of hand-editing
the large JSON file. Output: infra/monitoring/grafana/dashboards/gateway.json
"""

import json
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "infra/monitoring/grafana/dashboards/gateway.json"
DS = {"type": "prometheus", "uid": "prometheus"}
CHAT = 'route="/v1/chat/completions"'

_id = 0


def _next_id() -> int:
    global _id
    _id += 1
    return _id


def target(expr: str, legend: str = "", ref: str = "A") -> dict:
    return {"datasource": DS, "expr": expr, "legendFormat": legend, "refId": ref}


def stat(title, expr, x, w=4, unit="short", decimals=None, thresholds=None, desc=""):
    steps = thresholds or [{"color": "blue", "value": None}]
    defaults = {
        "unit": unit,
        "color": {"mode": "thresholds"},
        "thresholds": {"mode": "absolute", "steps": steps},
    }
    if decimals is not None:
        defaults["decimals"] = decimals
    return {
        "id": _next_id(),
        "type": "stat",
        "title": title,
        "description": desc,
        "datasource": DS,
        "gridPos": {"x": x, "y": 0, "w": w, "h": 4},
        "targets": [target(expr)],
        "fieldConfig": {"defaults": defaults, "overrides": []},
        "options": {
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
            "colorMode": "value",
            "graphMode": "area",
            "textMode": "auto",
        },
    }


def timeseries(title, targets, x, y, w=12, h=9, unit="short", stack=False, desc="", min_zero=True):
    custom = {
        "lineWidth": 2,
        "fillOpacity": 20 if stack else 8,
        "showPoints": "never",
        "stacking": {"mode": "normal" if stack else "none", "group": "A"},
    }
    defaults = {"unit": unit, "custom": custom, "color": {"mode": "palette-classic"}}
    if min_zero:
        defaults["min"] = 0
    return {
        "id": _next_id(),
        "type": "timeseries",
        "title": title,
        "description": desc,
        "datasource": DS,
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "targets": targets,
        "fieldConfig": {"defaults": defaults, "overrides": []},
        "options": {
            "legend": {"displayMode": "list", "placement": "bottom", "showLegend": True},
            "tooltip": {"mode": "multi", "sort": "desc"},
        },
    }


def breaker_timeline(x, y, w=12, h=9):
    # Range mappings (not exact-value mappings): they match however the number arrives.
    # The thresholds are kept as a fallback in case a future Grafana ignores the mappings.
    def band(low, high, text, color, index):
        return {
            "type": "range",
            "options": {
                "from": low,
                "to": high,
                "result": {"text": text, "color": color, "index": index},
            },
        }

    mappings = [
        band(-0.5, 0.5, "Closed", "green", 0),
        band(0.5, 1.5, "Half-open", "yellow", 1),
        band(1.5, 2.5, "Open", "red", 2),
    ]
    steps = [
        {"color": "green", "value": None},
        {"color": "yellow", "value": 0.5},
        {"color": "red", "value": 1.5},
    ]
    return {
        "id": _next_id(),
        "type": "state-timeline",
        "title": "Circuit breaker state",
        "datasource": DS,
        "description": (
            "Closed = healthy. Open = the provider is being skipped. Half-open = testing recovery."
        ),
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "targets": [target("gateway_circuit_breaker_state", "{{provider}}")],
        "fieldConfig": {
            "defaults": {
                "mappings": mappings,
                # NOT "thresholds": with that mode this panel replaces the values with threshold
                # labels ("< 0.500") and ignores the value mappings. Colours come from the mappings.
                "color": {"mode": "fixed", "fixedColor": "green"},
                "thresholds": {"mode": "absolute", "steps": steps},
                "custom": {"fillOpacity": 80, "lineWidth": 0},
            },
            "overrides": [],
        },
        "options": {
            "mergeValues": True,
            "showValue": "auto",
            "rowHeight": 0.8,
            "legend": {"showLegend": False},
            "tooltip": {"mode": "single"},
        },
    }


def quantile(q: float) -> str:
    return (
        f"histogram_quantile({q}, sum by (le) "
        '(rate(gateway_chat_request_duration_seconds_bucket{result="success"}[1m])))'
    )


GREEN_RED = [
    {"color": "red", "value": None},
    {"color": "yellow", "value": 0.95},
    {"color": "green", "value": 0.99},
]
LATENCY = [
    {"color": "green", "value": None},
    {"color": "yellow", "value": 1},
    {"color": "red", "value": 5},
]

panels = [
    stat(
        "Requests / sec",
        f"sum(rate(gateway_http_requests_total{{{CHAT}}}[1m])) or vector(0)",
        0,
        unit="reqps",
        decimals=1,
    ),
    stat(
        "Success rate",
        f'(sum(rate(gateway_http_requests_total{{{CHAT},status!~"5.."}}[1m])) / '
        f"sum(rate(gateway_http_requests_total{{{CHAT}}}[1m]))) or vector(1)",
        4,
        unit="percentunit",
        decimals=1,
        thresholds=GREEN_RED,
        desc=(
            "Share of chat requests that did not return a 5xx error. "
            "Fallbacks keep this high during a provider outage."
        ),
    ),
    stat(
        "p95 latency", f"{quantile(0.95)} or vector(0)", 8, unit="s", decimals=3, thresholds=LATENCY
    ),
    stat(
        "Cache hit ratio",
        '(sum(rate(gateway_chat_requests_total{result="cache_hit"}[5m])) / '
        "sum(rate(gateway_chat_requests_total[5m]))) or vector(0)",
        12,
        unit="percentunit",
        decimals=0,
    ),
    stat(
        "Fallbacks / sec",
        "sum(rate(gateway_fallbacks_total[1m])) or vector(0)",
        16,
        unit="reqps",
        decimals=2,
        thresholds=[{"color": "green", "value": None}, {"color": "yellow", "value": 0.01}],
        desc="Requests answered by a provider other than the first one in PROVIDER_ORDER.",
    ),
    stat(
        "Spend (last hour)",
        "sum(increase(gateway_cost_usd_total[1h])) or vector(0)",
        20,
        unit="currencyUSD",
        decimals=6,
    ),
    breaker_timeline(0, 4),
    timeseries(
        "Requests / sec by provider",
        [target("sum by (provider) (rate(gateway_chat_requests_total[1m]))", "{{provider}}")],
        12,
        4,
        unit="reqps",
        stack=True,
        desc=(
            "Which provider is answering. cache = served from cache; none = every provider failed."
        ),
    ),
    timeseries(
        "Latency percentiles (successful requests)",
        [
            target(quantile(0.5), "p50", "A"),
            target(quantile(0.95), "p95", "B"),
            target(quantile(0.99), "p99", "C"),
        ],
        0,
        13,
        unit="s",
    ),
    timeseries(
        "Provider attempts by outcome",
        [
            target(
                "sum by (provider, outcome) (rate(gateway_provider_attempts_total[1m]))",
                "{{provider}} {{outcome}}",
            )
        ],
        12,
        13,
        unit="reqps",
        stack=True,
        desc=(
            "failed and timeout are real errors. "
            "skipped_circuit_open means the breaker kept traffic away."
        ),
    ),
    timeseries(
        "HTTP status codes (chat endpoint)",
        [
            target(
                f"sum by (status) (rate(gateway_http_requests_total{{{CHAT}}}[1m]))", "{{status}}"
            )
        ],
        0,
        22,
        w=8,
        h=8,
        unit="reqps",
        stack=True,
    ),
    timeseries(
        "Tokens / minute",
        [target("sum by (provider) (rate(gateway_tokens_total[1m])) * 60", "{{provider}}")],
        8,
        22,
        w=8,
        h=8,
    ),
    timeseries(
        "Rejected requests / sec",
        [target("sum by (reason) (rate(gateway_rejections_total[1m]))", "{{reason}}")],
        16,
        22,
        w=8,
        h=8,
        unit="reqps",
        desc="Refused before reaching a provider: rate limit or monthly budget.",
    ),
]

dashboard = {
    "uid": "llm-gateway",
    "title": "LLM Gateway",
    "tags": ["llm", "gateway"],
    "timezone": "browser",
    "schemaVersion": 39,
    "version": 1,
    "editable": True,
    "refresh": "5s",
    "time": {"from": "now-5m", "to": "now"},
    "graphTooltip": 1,
    "panels": panels,
    "templating": {"list": []},
    "annotations": {"list": []},
}

if __name__ == "__main__":
    OUT.write_text(json.dumps(dashboard, indent=2) + "\n")
    print(f"wrote {OUT} ({len(panels)} panels)")
