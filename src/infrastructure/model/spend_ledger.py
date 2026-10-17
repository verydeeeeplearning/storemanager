"""run 이 없는 모델 호출의 **지출 원장** (PLAN_60 P5.3 · PLAN_66 BUD-01).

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

## 🔒 BUD-01 admission

runless 호출도 provider 전에 tenant·KST 월 공통 원장에 cost를 예약한다. 월 원장의
동시성 잠금은 run 원장과 공유하므로 한 매장의 run이나 대화가 다른 매장의 호출을
초과시킬 수 없다. 예약은 provider 결과가 불명확할 때도 남겨 두며, 회계 실패와
정산 대사는 BUD-02의 범위다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Any

from psycopg.rows import dict_row

from src.domain.interfaces.ports import (
    ModelBudgetReservation,
    ModelRequest,
    ModelUsage,
    PolicySnapshot,
    TokenBudget,
)
from src.domain.value_objects.decision import DECISION_MODEL
from src.infrastructure.model.budget_ledger import InMemoryModelBudgetLedger
from src.infrastructure.model.budget_reconciliation import PostgresModelBudgetReconciliation
from src.infrastructure.model.monthly_budget import (
    reserve_monthly_budget_from_cursor,
    settle_monthly_budget_from_cursor,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger(__name__)

__all__ = ["PostgresRunlessSpendLedger"]


def _booked_model_name(request: ModelRequest) -> str:
    """월 예산 원장에 적을 모델 이름. 비용이 실제로 나가는 모델이다 (P71-DSHADOW).

    텍스트 호출은 판정 모델(`identity.model_name`)이 곧 비용이 나가는 모델이다. Decision 호출은
    판정 모델이 아니라 `gpt-6-luna`로 나가므로 그 이름으로 적는다. 이렇게 하지 않으면 지출 행이
    판정 모델 이름으로 쌓여 모델별 분해가 틀린다(금액은 맞다). 이 이름은 월 합계나 상한 비교에
    쓰이지 않으므로 입장 판정은 바뀌지 않는다. `model_spend_events`는 정산 사용량의 이름을 쓰므로
    이미 `gpt-6-luna`였다.
    """
    if request.model_route == "decision":
        return DECISION_MODEL
    return str(request.identity.model_name)


class PostgresRunlessSpendLedger:
    """`ModelBudgetLedger` 구현 — 판정은 위임하고 **정산만** durable 하게 남긴다."""

    def __init__(self, conn_factory: Callable[[], Any]) -> None:
        self._connect = conn_factory
        self._inner = InMemoryModelBudgetLedger()
        self._reconciliation = PostgresModelBudgetReconciliation(conn_factory)

    def mark_unknown(
        self,
        request: ModelRequest,
        *,
        reason_code: str,
        usage: Mapping[str, Any] | None = None,
    ) -> None:
        """Persist a provider or settlement uncertainty marker for this chat call."""

        self._reconciliation.mark_unknown(
            tenant_id=request.identity.tenant_id,
            source="runless",
            reservation_key=request.request_id,
            reason_code=reason_code,
            usage=usage,
        )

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
        local = self._inner.reserve(
            request,
            policy,
            budget,
            estimator_version=estimator_version,
            estimated_input_tokens=estimated_input_tokens,
            reserved_output_tokens=reserved_output_tokens,
            reserved_cost_krw=reserved_cost_krw,
        )
        if not local.allowed:
            return local
        try:
            with self._connect() as conn, conn.transaction():
                GucTenantScope(request.identity.tenant_id).apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    monthly = reserve_monthly_budget_from_cursor(
                        cur,
                        tenant_id=request.identity.tenant_id,
                        source="runless",
                        reservation_key=request.request_id,
                        request_id=request.request_id,
                        purpose=str(request.purpose),
                        run_id=None,
                        store_id=request.identity.store_id,
                        model_name=_booked_model_name(request),
                        policy=policy,
                        reserved_input_tokens=estimated_input_tokens,
                        reserved_output_tokens=reserved_output_tokens,
                        reserved_cost_krw=reserved_cost_krw,
                    )
        except Exception:  # noqa: BLE001 — pre-provider admission is fail-closed
            self._inner.discard_unsettled(request)
            _log.warning(
                "테넌트 월 예산 원장 조회 실패 — provider 호출을 차단 tenant=%s",
                request.identity.tenant_id,
                exc_info=True,
            )
            return replace(local, allowed=False, reason="tenant monthly model budget unavailable")
        if not monthly.allowed:
            self._inner.discard_unsettled(request)
            return replace(local, allowed=False, reason=monthly.reason)
        return local

    def settle(self, request: ModelRequest, usage: ModelUsage) -> None:
        self._inner.settle(request, usage)
        tenant_id = request.identity.tenant_id
        try:
            with self._connect() as conn, conn.transaction():
                GucTenantScope(tenant_id).apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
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
                    settle_monthly_budget_from_cursor(
                        cur,
                        tenant_id=tenant_id,
                        source="runless",
                        reservation_key=request.request_id,
                        actual_input_tokens=int(usage["input_tokens"]),
                        actual_output_tokens=int(usage["output_tokens"]),
                        actual_cost_krw=int(usage["estimated_cost_krw"]),
                    )
        except Exception as exc:  # noqa: BLE001 — 회계 실패가 사용자의 답변을 막지 않는다
            # 🔴 **돈은 이미 나갔다.** 정산은 provider 호출이 **끝난 뒤**라 비용은 이미
            #    발생했고, 여기서 예외를 올리면 사용자는 답을 못 받는데 요금은 청구된다.
            #    그래서 삼키되 조용하지 않게 — 대가는 대시보드의 월 사용액이 실제보다
            #    작아지는 것이고, 그 사실이 로그에 남는다.
            try:
                self.mark_unknown(
                    request,
                    reason_code="settlement_failed",
                    usage=usage,
                )
            except Exception as marker_exc:  # noqa: BLE001 — preserve answer boundary
                _log.warning(
                    "모델 지출 미확정 표식 기록 실패 tenant=%s — %s",
                    tenant_id,
                    type(marker_exc).__name__,
                )
            _log.warning(
                "모델 지출 기록 실패(응답은 이미 나갔다) tenant=%s — %s",
                tenant_id,
                type(exc).__name__,
            )
