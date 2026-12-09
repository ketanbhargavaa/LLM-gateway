import json
import logging
from pathlib import Path

logger = logging.getLogger("gateway.pricing")


class Pricing:
    """USD price per million tokens, matched by the longest model-name prefix.

    Prices are kept in a JSON file you maintain, not in code, because providers change
    them often. A prefix such as "gpt-4o-mini" also matches dated names like
    "gpt-4o-mini-2024-07-18".
    """

    def __init__(self, prices: dict[str, tuple[float, float]]) -> None:
        self._prices = dict(sorted(prices.items(), key=lambda kv: len(kv[0]), reverse=True))
        self._warned: set[str] = set()

    @classmethod
    def load(cls, path: str) -> "Pricing":
        file = Path(path)
        if not file.exists():
            logger.warning("pricing file %s not found; all costs will be 0", path)
            return cls({})
        data = json.loads(file.read_text())
        return cls(
            {
                prefix: (float(p["input_per_million_usd"]), float(p["output_per_million_usd"]))
                for prefix, p in data.get("models", {}).items()
            }
        )

    def cost_microusd(
        self, model: str, prompt_tokens: int, completion_tokens: int
    ) -> tuple[int, bool]:
        """Return (cost in micro-dollars, whether the model has a known price).

        USD per million tokens equals micro-USD per token, so no scaling is needed.
        """
        for prefix, (price_in, price_out) in self._prices.items():
            if model.startswith(prefix):
                return round(prompt_tokens * price_in + completion_tokens * price_out), True
        if model not in self._warned:
            self._warned.add(model)
            logger.warning("no price configured for model %r; cost recorded as 0", model)
        return 0, False
