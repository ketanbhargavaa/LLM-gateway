"""Keep the dashboard and alert rules in sync with the metrics the code really exposes."""

import importlib.util
import json
import re
from pathlib import Path

import yaml

from app.observability.metrics import Metrics

ROOT = Path(__file__).resolve().parents[2]
DASHBOARD = ROOT / "infra/monitoring/grafana/dashboards/gateway.json"
ALERTS = ROOT / "infra/monitoring/prometheus/alerts.yml"


def _generator():
    spec = importlib.util.spec_from_file_location(
        "build_dashboard", ROOT / "scripts/build_dashboard.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _known_metric_names() -> set[str]:
    names: set[str] = set()
    for family in Metrics().registry.collect():
        for suffix in ("", "_total", "_bucket", "_count", "_sum"):
            names.add(family.name + suffix)
    return names


def _gateway_metrics_in(expr: str) -> set[str]:
    return set(re.findall(r"\bgateway_[a-z0-9_]+", expr))


def test_dashboard_json_is_up_to_date_with_the_generator():
    expected = json.dumps(_generator().dashboard, indent=2) + "\n"
    assert DASHBOARD.read_text() == expected, "run `make dashboard` and commit the result"


def test_dashboard_panels_are_well_formed():
    panels = json.loads(DASHBOARD.read_text())["panels"]
    ids = [p["id"] for p in panels]
    assert len(ids) == len(set(ids))
    for p in panels:
        grid = p["gridPos"]
        assert grid["x"] + grid["w"] <= 24, p["title"]
        assert p["datasource"]["uid"] == "prometheus"
        assert p["targets"], p["title"]


def test_dashboard_only_queries_metrics_that_exist():
    known = _known_metric_names()
    panels = json.loads(DASHBOARD.read_text())["panels"]
    for panel in panels:
        for target in panel["targets"]:
            missing = _gateway_metrics_in(target["expr"]) - known
            assert not missing, f"{panel['title']} uses unknown metrics {missing}"


def test_alert_rules_only_use_metrics_that_exist():
    known = _known_metric_names()
    rules = yaml.safe_load(ALERTS.read_text())["groups"][0]["rules"]
    assert len(rules) >= 6
    for rule in rules:
        missing = _gateway_metrics_in(rule["expr"]) - known
        assert not missing, f"{rule['alert']} uses unknown metrics {missing}"


def test_breaker_panel_maps_every_state_and_has_fallback_colours():
    panel = next(
        p for p in json.loads(DASHBOARD.read_text())["panels"] if p["type"] == "state-timeline"
    )
    defaults = panel["fieldConfig"]["defaults"]
    texts = {m["options"]["result"]["text"] for m in defaults["mappings"]}
    assert texts == {"Closed", "Half-open", "Open"}
    assert [s["color"] for s in defaults["thresholds"]["steps"]] == ["green", "yellow", "red"]


def test_breaker_panel_does_not_colour_by_thresholds():
    # In a state-timeline panel, colour mode "thresholds" hides the value mappings
    # (the bars show "< 0.500" instead of "Closed").
    panel = next(
        p for p in json.loads(DASHBOARD.read_text())["panels"] if p["type"] == "state-timeline"
    )
    assert panel["fieldConfig"]["defaults"]["color"]["mode"] != "thresholds"
