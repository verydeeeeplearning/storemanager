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
# C1 — 승인 이후: 이미 나간 job을 **가리킨다** (PLAN_45 Phase 3.4)
#
# 도너 HITL은 승인되면 tool을 **실제로 호출한다**(실측: executor 1회). 그때 seam이 또
# `approval:{id}`만 돌려주면 모델은 아직 대기 중이라고 믿는다 — 실제로는 이미 나갔는데.
#
# ⚠️ 그렇다고 여기서 enqueue하면 안 된다. 점주가 `/v1/approvals`를 누른 그 트랜잭션에서
# `PostgresApprovalProcessor._decide`가 승인 CAS·outbox insert·graph_runs 전이를 이미
# 원자적으로 끝냈다. 이 경로에 enqueue 권한을 주려면 승인자 Actor를 들려줘야 하고, 그게
# 곧 에이전트가 자기 행동을 승인하는 구멍이다. 그래서 **조회만** 한다.
# ─────────────────────────────────────────────────────────────────────────────


class _OutboxRef:
    """`PostgresApprovalOutboxRef` 자리 — 승인에 결속된 job id를 읽기만 한다."""

    def __init__(self, outbox_id: str | None = "outbox-1") -> None:
        self.calls: list[str] = []
        self._outbox_id = outbox_id

    def __call__(self, approval_request_id: str, scope: Any) -> str | None:
        self.calls.append(approval_request_id)
        return self._outbox_id


def _seam_with_settlement(status: str | None, outbox_ref: _OutboxRef) -> Any:
    from src.infrastructure.agents.executor_seam import ApprovalBoundExecutor

    return ApprovalBoundExecutor(
        ctx=make_run_context(),
        scope=object(),
        stage_approval=lambda _r, _s, _i: "appr-1",
        approval_status=lambda _a, _s: status,
        outbox_ref=outbox_ref,
    )


def test_a_pending_approval_still_returns_a_waiting_receipt() -> None:
    """미결이면 예전 그대로 — 대기 중임을 그대로 말한다."""
    from src.infrastructure.agents.executor_seam import APPROVAL_RECEIPT_PREFIX

    ref = _OutboxRef()

    receipt = _seam_with_settlement("pending", ref).execute(None, "공고 게시", "내용")

    assert receipt == f"{APPROVAL_RECEIPT_PREFIX}appr-1"
    assert ref.calls == []  # 미결이면 나간 job이 없다 — 찾지도 않는다


def test_an_approved_action_reports_the_outbox_job_it_became() -> None:
    """승인 뒤 재호출은 이미 결속된 outbox job을 가리킨다 — 여전히 대기 중이라 말하지 않는다."""
    from src.infrastructure.agents.executor_seam import OUTBOX_RECEIPT_PREFIX

    ref = _OutboxRef()

    receipt = _seam_with_settlement("approved", ref).execute(None, "공고 게시", "내용")

    assert ref.calls == ["appr-1"]
    assert receipt == f"{OUTBOX_RECEIPT_PREFIX}outbox-1"


@pytest.mark.security
def test_the_seam_never_enqueues_it_only_reads() -> None:
    """🔒 정산 의존은 **읽기 전용 조회 1개**뿐이다 — 승인·enqueue 능력을 들고 있지 않다.

    이 seam이 enqueue하려면 승인자 `Actor`가 필요하고, 에이전트 경로가 승인자를 들고 있는
    순간 "자기 행동을 자기가 승인"하는 경로가 열린다. 그래서 필드 자체를 감시한다 —
    나중에 누가 `settle_approved`류를 다시 넣으면 여기서 걸린다.
    """
    import dataclasses

    from src.infrastructure.agents.executor_seam import ApprovalBoundExecutor

    fields = {f.name for f in dataclasses.fields(ApprovalBoundExecutor)}

    assert "outbox_ref" in fields
    assert not fields & {"settle_approved", "approve_and_enqueue", "approver", "outbox_service"}


@pytest.mark.security
def test_a_rejected_action_is_never_settled() -> None:
    """🔒 거부된 행동은 outbox 참조를 얻지 못한다."""
    from src.domain.errors import PermissionDenied

    ref = _OutboxRef()

    with pytest.raises(PermissionDenied, match="rejected"):
        _seam_with_settlement("rejected", ref).execute(None, "공고 게시", "내용")

    assert ref.calls == []


@pytest.mark.security
def test_approved_without_a_linked_job_fails_instead_of_inventing_a_receipt() -> None:
    """🚨 승인인데 job이 없으면 불변식이 깨진 것 — 성공 영수증을 지어내지 않는다.

    `_decide`가 승인과 enqueue를 한 트랜잭션에서 하므로 이 상태는 있을 수 없다. 그래도
    조용히 `approval:{id}`로 되돌아가면 모델은 "아직 대기 중"이라 믿고 다음 tick에 또
    시도한다 — 진짜 깨진 상태가 무한 재시도로 위장된다.
    """
    from src.infrastructure.agents.executor_seam import ApprovalSettlementBroken

    ref = _OutboxRef(outbox_id=None)

    with pytest.raises(ApprovalSettlementBroken, match="no linked outbox job"):
        _seam_with_settlement("approved", ref).execute(None, "공고 게시", "내용")
