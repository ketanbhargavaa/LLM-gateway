#!/usr/bin/env python3
"""Turn the k6 result files into docs/benchmarks.md.

python scripts/summarize_loadtest.py            # reads loadtest/results/*.json
python scripts/summarize_loadtest.py --results DIR --out FILE
"""

import argparse
import json
import os
import platform
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_FAILED = 0.001  # a run "sustains" its rate if it fails under 0.1% of requests,
MAX_P95_MS = 250  # keeps p95 latency under this,


def load_results(directory: Path) -> list[dict]:
    results = []
    for path in sorted(directory.glob("*.json")):
        try:
            data = json.loads(path.read_text())
        except ValueError:
            continue
        if "scenario" in data and "latency_ms" in data:
            data.setdefault("tag", "")
            if not data["tag"]:
                data["tag"] = path.stem.removeprefix(data["scenario"]).strip("-")
            results.append(data)
    return results


def sustained(result: dict) -> bool:
    """...and keeps up with the requested rate (k6 drops iterations when it cannot)."""
    return (
        (result.get("failed_rate") or 0) < MAX_FAILED
        and result.get("dropped_iterations", 0) == 0
        and result["latency_ms"]["p95"] < MAX_P95_MS
    )


def ms(value) -> str:
    return "n/a" if value is None else f"{value:.1f} ms"


def pct(value) -> str:
    return "n/a" if value is None else f"{value * 100:.3f}%"


def table(headers: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines)


def steady_section(results: list[dict]) -> list[str]:
    out: list[str] = []
    for tag in sorted({r["tag"] for r in results}):
        runs = sorted((r for r in results if r["tag"] == tag), key=lambda r: r["config"]["rate"])
        title = f"Capacity sweep: `{tag}`" if tag else "Capacity sweep"
        rows = [
            [
                f"{r['config']['rate']}/s",
                f"{r['requests_per_second']}/s",
                pct(r["failed_rate"]),
                str(r.get("dropped_iterations", 0)),
                ms(r["latency_ms"]["p50"]),
                ms(r["latency_ms"]["p95"]),
                ms(r["latency_ms"]["p99"]),
                "sustained" if sustained(r) else "saturated",
            ]
            for r in runs
        ]
        out += [
            f"### {title}",
            "",
            table(
                ["Target", "Achieved", "Failed", "Dropped", "p50", "p95", "p99", "Verdict"], rows
            ),
            "",
            f"*Sustained = under {MAX_FAILED * 100:.1f}% errors, no dropped requests, "
            f"p95 under {MAX_P95_MS} ms.*",
            "",
        ]
        ok = [r for r in runs if sustained(r)]
        if ok:
            best = ok[-1]
            out += [
                f"**Highest sustained rate: {best['config']['rate']} req/s** "
                f"(p95 {ms(best['latency_ms']['p95'])}, p99 {ms(best['latency_ms']['p99'])}, "
                f"{pct(best['failed_rate'])} errors).",
                "",
            ]
    return out


def outage_section(results: list[dict]) -> list[str]:
    out = ["## Provider outage", ""]
    rows = []
    for r in sorted(results, key=lambda r: r["tag"]):
        c = r["config"]
        fallback = sum(
            n for name, n in r["served_by"]["providers"].items() if name != "mock-openai"
        )
        rows.append(
            [
                r["tag"] or "-",
                f"{c['rate']}/s for {c['duration']}",
                f"{c['provider']} down {c['break_at']} to {c['heal_at']}",
                str(r["requests"]),
                str(round((r["failed_rate"] or 0) * r["requests"])),
                str(fallback),
                ms(r["latency_ms"]["p95"]),
                ms(r["latency_ms"]["p99"]),
                "PASSED" if r["thresholds_passed"] else "FAILED",
            ]
        )
    out += [
        table(
            [
                "Run",
                "Load",
                "Outage",
                "Requests",
                "Failed",
                "Served by fallback",
                "p95",
                "p99",
                "Thresholds",
            ],
            rows,
        ),
        "",
    ]
    return out


def spike_section(results: list[dict]) -> list[str]:
    out = ["## Traffic spike", ""]
    rows = []
    for r in sorted(results, key=lambda r: r["tag"]):
        c = r["config"]
        rows.append(
            [
                r["tag"] or "-",
                f"{c['baseline_rate']}/s to {c['spike_rate']}/s and back",
                str(r["requests"]),
                pct(r["failed_rate"]),
                str(r.get("dropped_iterations", 0)),
                ms(r["latency_ms"]["p95"]),
                ms(r["latency_ms"]["p99"]),
                "PASSED" if r["thresholds_passed"] else "FAILED",
            ]
        )
    out += [
        table(["Run", "Shape", "Requests", "Failed", "Dropped", "p95", "p99", "Thresholds"], rows),
        "",
    ]
    return out


def render(results: list[dict]) -> str:
    lines = ["# Benchmarks", ""]
    if not results:
        lines += [
            "No load-test results yet. Start the gateway, then run:",
            "",
            "```bash",
            "make loadtest-all",
            "```",
            "",
        ]
        return "\n".join(lines)

    lines += [
        f"Generated {datetime.now(UTC):%Y-%m-%d %H:%M UTC} on "
        f"{platform.system()} {platform.machine()}, {os.cpu_count()} CPU cores, "
        f"Python {platform.python_version()}.",
        "",
        "> **Read this first.** These runs use the **mock providers**, so they measure the "
        "gateway's own overhead (auth, rate limiting, cache, database write, metrics), not real "
        "LLM speed. Real model calls take hundreds of milliseconds to seconds. The load generator "
        "and the services ran on the same machine and shared its CPU, so a dedicated load "
        "generator would show higher numbers.",
        "",
    ]
    by_scenario = {
        s: [r for r in results if r["scenario"] == s] for s in ("steady", "spike", "outage")
    }
    if by_scenario["steady"]:
        lines += ["## Throughput and latency", ""] + steady_section(by_scenario["steady"])
    if by_scenario["outage"]:
        lines += outage_section(by_scenario["outage"])
    if by_scenario["spike"]:
        lines += spike_section(by_scenario["spike"])
    lines += [
        "## Reproduce",
        "",
        "```bash",
        "make up            # or: make run   (gateway in mock mode)",
        "make loadtest-all  # runs every scenario",
        "make loadtest-report",
        "```",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", default=str(ROOT / "loadtest/results"))
    parser.add_argument("--out", default=str(ROOT / "docs/benchmarks.md"))
    args = parser.parse_args()
    results = load_results(Path(args.results))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(render(results))
    print(f"wrote {args.out} from {len(results)} result file(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
