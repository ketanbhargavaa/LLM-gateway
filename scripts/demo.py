#!/usr/bin/env python3
"""Demo helper for the gateway (standard library only).

  python scripts/demo.py traffic --rps 20 --seconds 120   send steady traffic
  python scripts/demo.py break openai                     make a mock provider fail
  python scripts/demo.py heal openai                      make it healthy again
  python scripts/demo.py status                           show circuit breaker states

Needs the gateway running in mock mode and ADMIN_API_KEY (from the environment or .env).
"""

import argparse
import json
import os
import random
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

CACHEABLE_PROMPTS = [
    "What is a circuit breaker?",
    "Explain rate limiting in one sentence.",
    "Why use a response cache?",
    "What does p95 latency mean?",
    "What is a fallback provider?",
]


def read_dotenv() -> dict[str, str]:
    path = Path(__file__).resolve().parents[1] / ".env"
    values: dict[str, str] = {}
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                values[key.strip()] = value.strip().strip("\"'")
    return values


def admin_key(args) -> str:
    key = args.admin_key or os.environ.get("ADMIN_API_KEY") or read_dotenv().get("ADMIN_API_KEY")
    if not key:
        sys.exit(
            "ADMIN_API_KEY not found. Set it in .env (run `make admin-key`) or pass --admin-key."
        )
    return key


def call(method, url, key, body=None, timeout=30):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Authorization", f"Bearer {key}")
    request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
            return response.status, dict(response.headers), json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            return exc.code, dict(exc.headers), json.loads(raw)
        except ValueError:
            return exc.code, dict(exc.headers), None
    except (urllib.error.URLError, TimeoutError) as exc:
        return 0, {}, {"error": str(exc)}


def cmd_tune(args, failure_rate: float):
    status, _, body = call(
        "PUT",
        f"{args.url}/admin/mock-providers/{args.provider}",
        admin_key(args),
        {"failure_rate": failure_rate},
    )
    if status != 200:
        sys.exit(f"failed ({status}): {body}")
    print(f"{body['name']}: failure_rate={body['failure_rate']}")


def cmd_status(args):
    status, _, body = call("GET", f"{args.url}/providers/status", admin_key(args))
    if status != 200:
        sys.exit(f"failed ({status}): {body}")
    for p in body:
        print(f"{p['name']:<14} {p['state']:<10} consecutive_failures={p['consecutive_failures']}")


def cmd_traffic(args):
    key = args.key
    if not key:
        status, _, body = call(
            "POST",
            f"{args.url}/admin/keys",
            admin_key(args),
            {"name": "demo-traffic", "rate_limit_per_minute": 100_000},
        )
        if status != 201:
            sys.exit(f"could not create a demo key ({status}): {body}")
        key = body["key"]

    workers = max(1, min(args.rps, 50))
    interval = workers / args.rps
    stop = threading.Event()
    lock = threading.Lock()
    window = {"ok": 0, "err": 0, "providers": Counter(), "cache": Counter()}
    total = {"ok": 0, "err": 0, "providers": Counter(), "cache": Counter()}

    def worker():
        while not stop.is_set():
            started = time.perf_counter()
            if random.random() < args.cache_share:  # repeated prompts: these become cache hits
                body = {
                    "temperature": 0,
                    "messages": [{"role": "user", "content": random.choice(CACHEABLE_PROMPTS)}],
                }
            else:
                body = {
                    "messages": [{"role": "user", "content": f"unique question {random.random()}"}]
                }
            status, headers, _ = call("POST", f"{args.url}/v1/chat/completions", key, body)
            lowered = {k.lower(): v for k, v in headers.items()}
            with lock:
                for bucket in (window, total):
                    if status == 200:
                        bucket["ok"] += 1
                        bucket["providers"][lowered.get("x-gateway-provider", "?")] += 1
                        bucket["cache"][lowered.get("x-gateway-cache", "?")] += 1
                    else:
                        bucket["err"] += 1
            stop.wait(max(0.0, interval - (time.perf_counter() - started)))

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(workers)]
    for t in threads:
        t.start()

    print(f"sending ~{args.rps} requests/sec for {args.seconds}s to {args.url} (Ctrl+C to stop)")
    deadline = time.time() + args.seconds
    try:
        while time.time() < deadline:
            time.sleep(min(5, max(0.0, deadline - time.time())))
            with lock:
                n = window["ok"] + window["err"]
                print(
                    f"  {n / 5:5.1f} req/s  ok={window['ok']:<4} errors={window['err']:<3} "
                    f"providers={dict(window['providers'])} cache={dict(window['cache'])}",
                    flush=True,
                )
                window["ok"] = window["err"] = 0
                window["providers"].clear()
                window["cache"].clear()
    except KeyboardInterrupt:
        pass
    stop.set()
    for t in threads:
        t.join(timeout=2)
    print(f"done: ok={total['ok']} errors={total['err']} providers={dict(total['providers'])}")


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--admin-key")
    sub = parser.add_subparsers(dest="command", required=True)

    t = sub.add_parser("traffic", help="send steady traffic")
    t.add_argument("--rps", type=int, default=10)
    t.add_argument("--seconds", type=int, default=120)
    t.add_argument("--cache-share", type=float, default=0.3, help="fraction of cacheable requests")
    t.add_argument("--key", help="client API key; one is created automatically if omitted")
    for name in ("break", "heal"):
        s = sub.add_parser(name)
        s.add_argument("provider", nargs="?", default="openai")
    sub.add_parser("status")

    args = parser.parse_args()
    if args.command == "traffic":
        if args.rps < 1:
            sys.exit("--rps must be at least 1")
        cmd_traffic(args)
    elif args.command == "break":
        cmd_tune(args, 1.0)
    elif args.command == "heal":
        cmd_tune(args, 0.0)
    else:
        cmd_status(args)


if __name__ == "__main__":
    main()
