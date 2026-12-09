import json

from app.core.keys import KEY_PREFIX, generate_key, hash_key
from app.core.pricing import Pricing
from app.core.rate_limiter import RateLimiter
from app.core.store import MemoryStore


def test_cost_uses_per_million_prices():
    pricing = Pricing({"model-a": (2.0, 6.0)})
    cost, known = pricing.cost_microusd("model-a", 1000, 500)
    assert known
    assert cost == 1000 * 2 + 500 * 6  # micro-dollars


def test_dated_model_names_match_by_prefix_and_longest_prefix_wins():
    pricing = Pricing({"gpt-x": (1.0, 1.0), "gpt-x-mini": (0.1, 0.1)})
    assert pricing.cost_microusd("gpt-x-mini-2025-01-01", 10, 0) == (1, True)
    assert pricing.cost_microusd("gpt-x-2025-01-01", 10, 0) == (10, True)


def test_unknown_model_costs_zero_and_is_flagged():
    assert Pricing({}).cost_microusd("mystery", 100, 100) == (0, False)


def test_pricing_loads_from_file(tmp_path):
    f = tmp_path / "p.json"
    f.write_text(
        json.dumps({"models": {"m-": {"input_per_million_usd": 3, "output_per_million_usd": 4}}})
    )
    assert Pricing.load(str(f)).cost_microusd("m-1", 1, 1) == (7, True)


def test_missing_pricing_file_is_not_fatal(tmp_path):
    assert Pricing.load(str(tmp_path / "nope.json")).cost_microusd("x", 1, 1) == (0, False)


def test_generated_keys_are_unique_and_hash_is_stable():
    a, b = generate_key(), generate_key()
    assert a != b and a.startswith(KEY_PREFIX)
    assert hash_key(a) == hash_key(a) != hash_key(b)
    assert len(hash_key(a)) == 64


async def test_rate_limiter_window_logic():
    now = [120.0]
    limiter = RateLimiter(MemoryStore(), clock=lambda: now[0])
    results = [await limiter.check(1, 2) for _ in range(3)]
    assert [r.allowed for r in results] == [True, True, False]
    assert [r.remaining for r in results] == [1, 0, 0]
    now[0] = 181.0  # next minute
    assert (await limiter.check(1, 2)).allowed
