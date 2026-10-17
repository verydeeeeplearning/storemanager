"""Pure model token cost estimator used by budget/readiness evidence."""

from __future__ import annotations

_USD_TO_KRW = 1400.0

_USD_PER_1M: dict[str, tuple[float, float]] = {
    # Operational resource-budget equivalent, not the hosted endpoint invoice price.
    # A free provider must not disable the production cost circuit breaker.
    "z-ai/glm-5.2": (2.50, 10.00),
    # DeepSeek — PLAN_44 Phase 4. 저가 provider라도 운영 예산 회로차단기를 무력화하지
    # 않도록 실 인보이스가 아닌 **운영 자원예산 등가**로 잡는다(위 주석과 동일 원칙).
    # 🔒 **peak · cache-miss** 요율을 쓴다(공급자 가격표 2026-08-19). 이 파일의 목적은
    #    인보이스 재현이 아니라 **회로차단기**라, 싸게 잡으면 차단기가 늦게 걸린다.
    "deepseek-v4-flash": (0.44, 1.32),
    "deepseek-v4-pro": (1.32, 3.96),
    # ⚠️ 아래 둘은 **레거시 별칭**이다 — 실측(2026-08-19) 결과 둘 다 `deepseek-v4-flash`
    #    로 해소된다. 그래서 요율도 v4-flash 와 같아야 한다. 예전 값(0.28/1.10)은 실제
    #    청구보다 **낮아서** 차단기를 무르게 만들고 있었다.
    # 🔴 비전 — 요율을 **확인하지 못했다**(`GET /models` 는 가격을 주지 않는다).
    #    접두사 최장일치라 이 줄이 없으면 `deepseek-v4-flash` 요율을 조용히 물려받는다.
    #    이 파일은 인보이스가 아니라 **회로차단기**이므로 모르면 비싸게 잡는다.
    "deepseek-v4-flash-vision-exp": (2.50, 10.00),
    "deepseek-chat": (0.44, 1.32),
    "deepseek-reasoner": (0.44, 1.32),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1": (2.00, 8.00),
    "o4-mini": (1.10, 4.40),
    # Decisions API (public beta, 2026-10-10): $0.10 per 1M input tokens; cache reads and
    # writes and output tokens are free. The breaker bills every input token, cached or not.
    "gpt-6-luna": (0.10, 0.0),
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
