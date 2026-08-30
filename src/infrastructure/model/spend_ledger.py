"""run 이 없는 모델 호출의 **지출 원장** (PLAN_60 P5.3 · 진단 §12.2-3).

## 🔴 무엇이 비어 있었나

`monthly_model_budget_krw` 는 이름이 월간인데 쓰임은 **호출당 상한**이었다 —
`postgres_policy_provider` 가 `min(max_cost_krw, monthly_cap)` 으로 접는 것이 전부이고,
테넌트의 기간 지출을 합산하는 질의는 **0건**이었다. 대시보드 응답의
`model_budget_usage_krw` 는 **하드코딩된 `None`** 이었고, 그 블록(`tenant_policy_quota`)을
읽는 **화면은 아예 없었다** — 양쪽이 동시에 비어 있어 어느 쪽도 이상해 보이지 않았다.

⚠️ 진단은 그 공백을 *"**대화 경로** 지출이 안 쌓인다"* 로 좁게 적었다. 실측하면 run 경로도
안 쌓였다 — `model_budget_reservations` 에 행은 남지만 아무도 그것을 월 단위로 합산하지
않았다. 이름이 반대를 가정하게 만든다.

## 🔒 왜 새 어댑터인가 — `PostgresModelBudgetLedger` 를 못 쓴다

그것은 `graph_runs` 의 **살아 있는 리스**를 요구한다(`run claim mismatch`). 대화 한 번은
run 이 아니라 그 요구를 만족시킬 수 없고, 만족시키려고 질문마다 `graph_runs` 행을 만들면
브리핑의 *"자동 처리 중"* 이 질문 수만큼 올라간다.

## 🔒 검사는 위임한다 — 규칙을 복제하지 않는다

`reserve` 의 판정(상한 유효성·정책 핀 일치·중복)은 `InMemoryModelBudgetLedger` 가 이미
정확히 한다. 여기서 다시 쓰면 **정본이 둘**이 되고, 갈리는 날의 증상은 *"어떤 호출만
예산 판정이 다르다"* 뿐이라 출처를 되짚을 수 없다([[sync-list-cannot-count-itself]]).
이 어댑터가 더하는 것은 **정산의 durable 기록** 하나다.

## ⚠️ 이것은 회계이지 집행이 아니다

지출이 쌓이는 것과 **넘으면 막는 것**은 다른 일이다. 월 누적으로 막는 자리는 아직 없고
(지금 막는 것은 `max_runs_per_day` 하나), 그 부재는
`test/unit/test_monthly_budget_accounting.py` 가 등재한다. 여기서 조용히
집행까지 하는 척하지 않는다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from src.domain.interfaces.ports import (
    ModelBudgetReservation,
    ModelRequest,
    ModelUsage,
    PolicySnapshot,
    TokenBudget,
)
from src.infrastructure.model.budget_ledger import InMemoryModelBudgetLedger
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger(__name__)

__all__ = ["PostgresRunlessSpendLedger"]


class PostgresRunlessSpendLedger:
    """`ModelBudgetLedger` 구현 — 판정은 위임하고 **정산만** durable 하게 남긴다."""

    def __init__(self, conn_factory: Callable[[], Any]) -> None:
        self._connect = conn_factory
        self._inner = InMemoryModelBudgetLedger()

    def reserve(
        self,
        request: ModelRequest,
        policy: PolicySnapshot,
        budget: TokenBudget,
        *,
        estimator_version: str,
        estimated_input_tokens: int,
        reserved_output_tokens: int,
        reserved_cost_krw: int,
    ) -> ModelBudgetReservation:
        return self._inner.reserve(
            request,
            policy,
            budget,
            estimator_version=estimator_version,
            estimated_input_tokens=estimated_input_tokens,
            reserved_output_tokens=reserved_output_tokens,
            reserved_cost_krw=reserved_cost_krw,
        )

    def settle(self, request: ModelRequest, usage: ModelUsage) -> None:
        self._inner.settle(request, usage)
        tenant_id = request.identity.tenant_id
        try:
            with self._connect() as conn, conn.transaction():
                GucTenantScope(tenant_id).apply(conn)
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO model_spend_events("
                        "tenant_id, request_id, purpose, model_name, "
                        "input_tokens, output_tokens, cost_krw) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s) "
                        # 🔒 재시도가 지출을 두 배로 만들지 않는다. 제약이 규율을 대신한다.
                        "ON CONFLICT (tenant_id, request_id) DO NOTHING",
                        (
                            tenant_id,
                            request.request_id,
                            str(request.purpose),
                            str(usage["model_name"]),
                            int(usage["input_tokens"]),
                            int(usage["output_tokens"]),
                            int(usage["estimated_cost_krw"]),
                        ),
                    )
        except Exception as exc:  # noqa: BLE001 — 회계 실패가 사용자의 답변을 막지 않는다
            # 🔴 **돈은 이미 나갔다.** 정산은 provider 호출이 **끝난 뒤**라 비용은 이미
            #    발생했고, 여기서 예외를 올리면 사용자는 답을 못 받는데 요금은 청구된다.
            #    그래서 삼키되 조용하지 않게 — 대가는 대시보드의 월 사용액이 실제보다
            #    작아지는 것이고, 그 사실이 로그에 남는다.
            _log.warning(
                "모델 지출 기록 실패(응답은 이미 나갔다) tenant=%s — %s",
                tenant_id,
                type(exc).__name__,
            )
