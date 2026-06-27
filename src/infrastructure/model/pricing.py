"""모델 단가표 — ModelUsage.estimated_cost_krw 산출 (감사 F-A 보강).

provider가 응답의 토큰 사용량을 KRW 비용으로 환산하는 단일 출처. 단가는 공개 가격(USD/1M
tokens)을 보수적 환율(USD→KRW)로 환산한 근사치이며, 정확 단가·환율 확정은 PLAN_00 C4 cost
게이트(운영 중 결정)에서 갱신한다. 미등록 모델은 보수적 기본 단가로 추정한다(0으로 떨어지지
않게 — cost 게이트가 거짓 0을 보지 않도록).
"""

from __future__ import annotations

# USD→KRW 환산 환율(보수적). 운영 확정 전 잠정값(PLAN_00 C4).
_USD_TO_KRW = 1400.0

# 모델 prefix → (input USD/1M, output USD/1M). 공개가 기준 근사.
_USD_PER_1M: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1": (2.00, 8.00),
    "o4-mini": (1.10, 4.40),
    "text-embedding-3-small": (0.02, 0.0),
    "text-embedding-3-large": (0.13, 0.0),
}

# 미등록 모델 보수적 기본(과소추정 방지 — cost 게이트가 거짓 0을 보지 않게).
_DEFAULT_USD_PER_1M: tuple[float, float] = (2.50, 10.00)


def _rate_for(model: str) -> tuple[float, float]:
    """모델명에 대한 (input, output) USD/1M 단가. 가장 긴 prefix 매칭."""
    best: tuple[float, float] | None = None
    best_len = -1
    for prefix, rate in _USD_PER_1M.items():
        if model.startswith(prefix) and len(prefix) > best_len:
            best, best_len = rate, len(prefix)
    return best if best is not None else _DEFAULT_USD_PER_1M


def estimate_cost_krw(model: str, input_tokens: int, output_tokens: int) -> int:
    """토큰 사용량을 KRW 비용으로 환산(정수 반올림). 음수 입력은 0으로 클램프.

    ⚠️ per-call 정수 반올림이라 단발 저비용 호출(예: gpt-4o-mini 수백 토큰)은 0 KRW로
    떨어진다. **누적 비용 강제**(run 레벨)는 per-call KRW를 합산하지 말고 토큰을 합산해
    총량으로 환산해야 sub-KRW 손실이 없다(감사 F-A 누적 정밀도 주의).
    """
    in_tok = max(0, input_tokens)
    out_tok = max(0, output_tokens)
    in_usd, out_usd = _rate_for(model)
    cost_usd = (in_tok * in_usd + out_tok * out_usd) / 1_000_000.0
    return round(cost_usd * _USD_TO_KRW)
