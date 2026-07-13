"""Pure model token cost estimator used by budget/readiness evidence."""

from __future__ import annotations

_USD_TO_KRW = 1400.0

_USD_PER_1M: dict[str, tuple[float, float]] = {
    # Operational resource-budget equivalent, not the hosted endpoint invoice price.
    # A free provider must not disable the production cost circuit breaker.
    "z-ai/glm-5.2": (2.50, 10.00),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1": (2.00, 8.00),
    "o4-mini": (1.10, 4.40),
    "text-embedding-3-small": (0.02, 0.0),
    "text-embedding-3-large": (0.13, 0.0),
}

_DEFAULT_USD_PER_1M: tuple[float, float] = (2.50, 10.00)


def _rate_for(model: str) -> tuple[float, float]:
    best: tuple[float, float] | None = None
    best_len = -1
    for prefix, rate in _USD_PER_1M.items():
        if model.startswith(prefix) and len(prefix) > best_len:
            best, best_len = rate, len(prefix)
    return best if best is not None else _DEFAULT_USD_PER_1M


def estimate_cost_krw(model: str, input_tokens: int, output_tokens: int) -> int:
    in_tok = max(0, input_tokens)
    out_tok = max(0, output_tokens)
    in_usd, out_usd = _rate_for(model)
    cost_usd = (in_tok * in_usd + out_tok * out_usd) / 1_000_000.0
    return max(1, round(cost_usd * _USD_TO_KRW)) if cost_usd > 0 else 0
