import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("summarize", ROOT / "scripts/summarize_loadtest.py")
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)


def steady(rate, achieved=None, p95=5.0, failed=0.0, dropped=0, tag="local"):
    return {
        "scenario": "steady",
        "tag": tag,
        "config": {"rate": rate, "duration": "20s"},
        "requests": rate * 20,
        "requests_per_second": achieved or float(rate),
        "failed_rate": failed,
        "dropped_iterations": dropped,
        "latency_ms": {"p50": 3.0, "p90": 4.0, "p95": p95, "p99": p95 * 2, "max": 99.0},
        "served_by": {"providers": {"mock-openai": rate * 20}, "cache": {}},
        "thresholds_passed": True,
    }


def test_a_run_is_sustained_only_if_it_keeps_up_stays_fast_and_has_no_errors():
    assert report.sustained(steady(100))
    assert not report.sustained(steady(100, dropped=5))  # could not keep up
    assert not report.sustained(steady(100, failed=0.01))  # too many errors
    assert not report.sustained(steady(100, p95=900.0))  # too slow


def test_highest_sustained_rate_is_reported_per_setup():
    runs = [steady(50), steady(100), steady(200, dropped=300, p95=4000), steady(100, tag="other")]
    text = report.render(runs)
    assert "Highest sustained rate: 100 req/s" in text
    assert "saturated" in text
    assert "`local`" in text and "`other`" in text  # one table per setup


def test_empty_report_explains_how_to_run_the_tests():
    assert "make loadtest-all" in report.render([])


def test_report_includes_outage_and_spike_sections():
    outage = {
        **steady(100),
        "scenario": "outage",
        "config": {
            "rate": 100,
            "duration": "90s",
            "break_at": "30s",
            "heal_at": "60s",
            "provider": "openai",
        },
        "requests": 9000,
        "served_by": {"providers": {"mock-openai": 6900, "mock-gemini": 2100}, "cache": {}},
    }
    spike = {**steady(30), "scenario": "spike", "config": {"baseline_rate": 30, "spike_rate": 150}}
    text = report.render([steady(50), outage, spike])
    assert "## Provider outage" in text and "2100" in text
    assert "## Traffic spike" in text and "30/s to 150/s" in text
    assert "mock providers" in text  # the honesty note about what is being measured


def test_results_are_loaded_from_files_and_junk_is_ignored(tmp_path):
    (tmp_path / "steady-local-50.json").write_text(json.dumps(steady(50, tag="")))
    (tmp_path / "broken.json").write_text("{not json")
    (tmp_path / "other.json").write_text(json.dumps({"hello": "world"}))
    results = report.load_results(tmp_path)
    assert len(results) == 1
    assert results[0]["tag"] == "local-50"  # recovered from the file name when missing


def test_cli_writes_the_markdown_file(tmp_path, monkeypatch):
    (tmp_path / "steady-local-50.json").write_text(json.dumps(steady(50)))
    out = tmp_path / "out" / "benchmarks.md"
    monkeypatch.setattr("sys.argv", ["x", "--results", str(tmp_path), "--out", str(out)])
    assert report.main() == 0
    assert "Throughput and latency" in out.read_text()
