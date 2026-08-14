"""도너 집행이 승인 없이는 아무것도 하지 못한다 — C1 접합 센서.

PLAN: PLAN_45 Phase 2 / C1 · PLAN_27 Approval·Outbox Atomicity

도너 `ExecutorPort.execute(store_id, action, detail)`는 **동기·직접 집행** 계약이다.
Store OS는 직접 집행하지 않는다. 이 센서가 접합부의 계약을 고정한다:

1. 효과 0 — 승인 요청만 남는다
2. 도너가 준 `store_id`는 **버려진다**(권위는 frozen identity)
3. payload가 한 글자만 달라도 **다른 승인**이 된다(승인 후 바꿔치기 불가)
4. 영수증 자리에 "집행됐다"는 거짓을 넣지 않는다
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.agents.executor_seam import (
    APPROVAL_RECEIPT_PREFIX,
    ApprovalBoundExecutor,
)

from test.builders import make_run_context


class _Stager:
    """`PostgresApprovalIntentStager` 자리 — 넘어온 intent를 그대로 붙잡는다."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, Any, dict[str, Any]]] = []

    def __call__(self, run_id: str, scope: Any, tool_intent: dict[str, Any]) -> str:
        self.calls.append((run_id, scope, dict(tool_intent)))
        return f"approval-{len(self.calls)}"


def _executor(stager: _Stager, **kw: Any) -> ApprovalBoundExecutor:
    return ApprovalBoundExecutor(
        ctx=make_run_context(), scope=object(), stage_approval=stager, **kw
    )


def test_execute_creates_an_approval_and_performs_no_effect() -> None:
    stager = _Stager()

    receipt = _executor(stager).execute("ignored-store", "공고 게시", "지원금 공고를 올린다")

    assert receipt == f"{APPROVAL_RECEIPT_PREFIX}approval-1"
    assert len(stager.calls) == 1  # 승인 요청 1건이 전부다 — 외부 발신 0


def test_donor_supplied_store_id_is_discarded() -> None:
    """권위는 모델·툴 인자가 아니라 frozen identity에서 온다."""
    stager = _Stager()
    ctx = make_run_context()

    _executor(stager).execute("attacker-store-id", "행동", "내용")

    _, _, intent = stager.calls[0]
    assert intent["store_id"] == (ctx.identity.store_id or "")
    assert "attacker-store-id" not in str(intent)


def test_payload_is_frozen_by_content_hash() -> None:
    """action·detail이 한 글자만 달라도 다른 승인이 된다 — 승인 후 바꿔치기 불가."""
    stager = _Stager()
    executor = _executor(stager)

    executor.execute(None, "행동", "내용")
    executor.execute(None, "행동", "내용")  # 동일 → 동일 결속
    executor.execute(None, "행동", "내용!")  # 한 글자 차이

    first, second, third = (call[2] for call in stager.calls)
    assert first["payload_ref"] == second["payload_ref"]
    assert first["outbox_idempotency_key"] == second["outbox_idempotency_key"]
    assert first["tool_call_id"] == second["tool_call_id"]

    assert third["payload_ref"] != first["payload_ref"]
    assert third["outbox_idempotency_key"] != first["outbox_idempotency_key"]
    assert third["tool_call_id"] != first["tool_call_id"]


def test_intent_binds_commit_category_and_approval_role() -> None:
    """집행은 commit 범주다 — 게이트웨이가 EXECUTE_SYNC을 내주지 않는 등급."""
    stager = _Stager()

    _executor(stager).execute(None, "행동", "내용")

    _, _, intent = stager.calls[0]
    assert intent["category"] == "commit"
    assert intent["tier"] == "R3"
    assert intent["required_approval_role"] == "store_mgr"
    assert intent["job_type"] == "agent_execute"
    assert intent["preview_ref"] and intent["payload_ref"] and intent["outbox_idempotency_key"]


def test_receipt_never_claims_the_action_happened() -> None:
    """영수증은 '무엇을 기다리는지'다 — 모델에게 거짓을 말하지 않는다."""
    stager = _Stager()

    receipt = _executor(stager).execute(None, "행동", "내용")

    assert receipt.startswith(APPROVAL_RECEIPT_PREFIX)
    for lie in ("done", "executed", "완료", "성공", "sent"):
        assert lie not in receipt.lower()


@pytest.mark.parametrize(
    ("action", "detail"),
    [
        ("", "내용"),
        ("행동", ""),
        ("   ", "내용"),
        (None, "내용"),
        (123, "내용"),
        ("행동", "가" * 5_000),
        ("행" * 300, "내용"),
    ],
    ids=["empty_action", "empty_detail", "blank", "none", "int", "long_detail", "long_action"],
)
def test_malformed_intent_fails_closed_before_staging(action: object, detail: object) -> None:
    """형식 위반은 승인 요청을 만들기 **전에** 막는다 — 쓰레기 승인이 검토함에 쌓이지 않는다."""
    stager = _Stager()

    with pytest.raises(InvalidValue):
        _executor(stager).execute(None, action, detail)  # type: ignore[arg-type]

    assert stager.calls == []


# ─────────────────────────────────────────────────────────────────────────────
# C1 — 승인 이후: stage가 아니라 **enqueue** (PLAN_45 Phase 3.4)
#
# 도너 HITL은 승인되면 tool을 **실제로 호출한다**(실측: executor 1회). 그때 seam이 또
# stage하면 승인만 되고 **효과가 outbox로 나가지 않는다** — 승인된 행동이 영원히 실행되지
# 않는 조용한 실패다.
#
# 그래서 seam은 승인 상태를 보고 갈라진다: 미결이면 stage(대기), 승인이면 enqueue.
# ─────────────────────────────────────────────────────────────────────────────


class _Settlement:
    """`approve_and_enqueue_stored` 자리 — 승인 행에서만 payload를 읽는 그 함수."""

    def __init__(self, outbox_id: str = "outbox-1") -> None:
        self.calls: list[str] = []
        self._outbox_id = outbox_id

    def __call__(self, approval_request_id: str, scope: Any) -> str:
        self.calls.append(approval_request_id)
        return self._outbox_id


def _seam_with_settlement(status: str | None, settlement: _Settlement) -> Any:
    from src.infrastructure.agents.executor_seam import ApprovalBoundExecutor

    return ApprovalBoundExecutor(
        ctx=make_run_context(),
        scope=object(),
        stage_approval=lambda _r, _s, _i: "appr-1",
        approval_status=lambda _a, _s: status,
        settle_approved=settlement,
    )


def test_a_pending_approval_still_returns_a_waiting_receipt() -> None:
    """미결이면 예전 그대로 — 대기 중임을 그대로 말한다."""
    from src.infrastructure.agents.executor_seam import APPROVAL_RECEIPT_PREFIX

    settlement = _Settlement()

    receipt = _seam_with_settlement("pending", settlement).execute(None, "공고 게시", "내용")

    assert receipt == f"{APPROVAL_RECEIPT_PREFIX}appr-1"
    assert settlement.calls == []  # 미결은 enqueue하지 않는다


@pytest.mark.security
def test_an_approved_action_is_enqueued_not_staged_again() -> None:
    """🚨 승인된 행동은 outbox로 나간다 — 다시 stage하면 영원히 실행되지 않는다."""
    from src.infrastructure.agents.executor_seam import OUTBOX_RECEIPT_PREFIX

    settlement = _Settlement()

    receipt = _seam_with_settlement("approved", settlement).execute(None, "공고 게시", "내용")

    assert settlement.calls == ["appr-1"]
    assert receipt == f"{OUTBOX_RECEIPT_PREFIX}outbox-1"


@pytest.mark.security
def test_a_rejected_action_is_never_enqueued() -> None:
    """🔒 거부된 행동은 enqueue되지 않는다."""
    from src.domain.errors import PermissionDenied

    settlement = _Settlement()

    with pytest.raises(PermissionDenied, match="rejected"):
        _seam_with_settlement("rejected", settlement).execute(None, "공고 게시", "내용")

    assert settlement.calls == []
