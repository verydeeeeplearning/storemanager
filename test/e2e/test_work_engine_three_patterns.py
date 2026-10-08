"""PLAN_61 Phase 3 — `P1`·`P2`·`P3` 가 **같은 엔진**을 통과한다.

🥇 마지막 단언(`test_all_three_share_one_node_sequence`)이 **Q1 을 코드로 고정한다.**
없으면 *"한 엔진 + 옵션"* 이 계획서의 주장으로만 남고, 다음 사람이 패턴마다 그래프를 하나씩
더 만들어도 아무 센서도 울지 않는다.

노드 아홉은 `plan → gate → observe → compute → judge → route → decide → act → record` 다.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemDefinition,
)
from src.domain.entities.work_plan import Anchor, Recurrence, TriggerKind, WorkPlan
from src.domain.interfaces.ports import ActionRiskTier, Observation
from src.infrastructure.agents.work_engine import NODE_SEQUENCE, ActionBinding, build_work_engine

from test.builders import make_identity, make_policy
from test.fakes import FakeModelGateway, FakeTenantScope

pytestmark = pytest.mark.e2e_loop

_TENANT = "11111111-1111-1111-1111-111111111111"
_STORE = "aaaaaaaa-1111-1111-1111-111111111111"
_TPL = "cccccccc-1111-1111-1111-111111111111"
_NOW = datetime(2026, 8, 31, 3, 0, tzinfo=UTC)  # KST 12:00 — 날짜 경계 밖
_CAPABILITY = "exe01"


def _item(
    item_id: str = "i1",
    *,
    depends_on: tuple[str, ...] = (),
    due_offset_minutes: int = 0,
    standard_text: str | None = "냉장고 온도 5도 이하",
) -> OperationItemDefinition:
    return OperationItemDefinition(
        item_id=item_id,
        label=f"항목 {item_id}",
        required_role="staff",
        due_offset_minutes=due_offset_minutes,
        severity_on_miss="warning",
        evidence_rule=OperationEvidenceRule(allowed_kinds=(EvidenceKind.PHOTO,), minimum_count=1),
        privacy_class="internal",
        depends_on=depends_on,
        standard_text=standard_text,
    )


def _plan(**kw: Any) -> WorkPlan:
    base: dict[str, Any] = {
        "template_id": _TPL,
        "tenant_id": _TENANT,
        "store_id": _STORE,
        "operation_kind": "open",
        "version": 1,
        "effective_from": datetime(2026, 1, 1, tzinfo=UTC),
        "timezone": "Asia/Seoul",
        "calendar_rule": "daily",
        "items": (_item(),),
        "created_by": "owner-1",
    }
    base.update(kw)
    return WorkPlan(**base)


_ACTION = ActionBinding(
    tool_name="work_engine_act",
    category="propose",
    action_risk_tier=ActionRiskTier.R2,
    args_schema_ref="schema:work_engine_act",
    target="work_engine",
)


# ── 주입물 ────────────────────────────────────────────────────────────────────


class _Sensor:
    """관측 하나를 결정론으로 돌려준다."""

    def __init__(self) -> None:
        self.calls = 0

    def observe(self, identity: Any, scope: Any) -> Observation:
        self.calls += 1
        # 관측 신호는 체크포인트 가드의 허용 키(`source`·`row_count`·`data_class`)만 상태에 남는다.
        return Observation(
            capability=_CAPABILITY,
            summary_ref="obs:1",
            signals={"row_count": "10"},
        )


def _sum_tool(observation: Observation) -> dict[str, Any]:
    """🔒 산술은 **여기서만** 난다 — 모델이 아니라 tool 이 낸다(Q3)."""
    return {"total": int(observation.signals["row_count"]) * 4}


class _Policy:
    """`ToolPolicyGateway` 최소 구현 — 결정 종류만 구성한다."""

    def __init__(self, kind: str = "ENQUEUE_OUTBOX_AFTER_APPROVAL") -> None:
        from src.domain.interfaces.ports import ToolDecision

        self.kind = kind
        self.decision = ToolDecision(kind=kind, reason="test")  # type: ignore[arg-type]
        self.authorized: list[Any] = []
        self.recorded: list[Any] = []

    def prepare(self, call: Any, policy: Any) -> Any:
        raise AssertionError("엔진은 prepare 를 쓰지 않는다")

    def authorize(self, call: Any, policy: Any) -> Any:
        self.authorized.append(call)
        return self.decision

    def record_result(self, call: Any, decision: Any, result: Any) -> None:
        self.recorded.append((call, decision, result))


class _ApprovedOutbox:
    """승인 트랜잭션이 만든 outbox 행을 **조회만** 하는 대역 (PLAN_70 4.14).

    엔진에는 쓰기 수단이 없다. 이 대역도 `enqueue` 를 갖지 않고, 누가 무엇을 물었는지만 기록한다.
    """

    def __init__(self, ref: str | None = "outbox-row-1") -> None:
        self.ref = ref
        self.lookups: list[tuple[str, Any]] = []

    def __call__(self, approval_request_id: str, scope: Any) -> str | None:
        self.lookups.append((approval_request_id, scope))
        return self.ref


def _judge(job: Any) -> Any:
    """성숙도를 그대로 싣는 판정 — 실제 판정 본문은 Phase 5 가 채운다."""
    from src.infrastructure.agents.work_engine import Verdict

    return Verdict(
        item_id=job.occurrence.item_id,
        status="PASS",
        maturity=job.occurrence.maturity,
        asserted=job.occurrence.maturity.may_assert_a_verdict(),
        projection={"total": job.computed.get("total")},
    )


def _run(plan: WorkPlan, *, target_date: date | None = None, **ctx: Any) -> dict[str, Any]:
    sensor = _Sensor()
    engine = build_work_engine(
        model_gateway=FakeModelGateway(),
        policy=_Policy(),
        sensors={_CAPABILITY: sensor},
        compute_tools={"sum": _sum_tool},
        judges={_CAPABILITY: _judge},
        approved_outbox=_ApprovedOutbox(),
        checkpointer=InMemorySaver(),
        action=_ACTION,
    )
    context = {
        "plan": plan,
        "identity": make_identity(tenant_id=_TENANT, store_id=_STORE),
        "policy": make_policy(),
        "scope": FakeTenantScope(_TENANT),
        "capability": _CAPABILITY,
        "at": _NOW,
        "target_date": target_date,
        "violated": (),
        "gate_evaluation_sha256": plan.content_sha256,
        "confirmed_items": frozenset(),
        "approval_ref": "approval-1",
    }
    context.update(ctx)
    config = {"configurable": {"thread_id": f"{_TENANT}:{plan.template_id}:{target_date}"}}
    return dict(engine.invoke({}, config, context=context))


# ── P1 · P2 · P3 ─────────────────────────────────────────────────────────────


def test_daily_check_runs_through_the_engine() -> None:
    """`P1`: `recurrence=daily` 선언이 오늘 회차를 만들고 판정까지 간다."""
    state = _run(_plan(recurrence=Recurrence.DAILY))

    assert [o["item_id"] for o in state["occurrences"]] == ["i1"]
    assert state["verdicts"][0]["status"] == "PASS"
    assert state["record_ref"]


def test_deadline_tracking_runs_through_the_engine() -> None:
    """`P2`: `trigger=deadline` + `lead_days` 가 **예고** 회차를 만든다.

    ⚠️ 날짜를 손으로 계산해 박지 않는다 — Phase 2 에서 그 기대값 둘이 틀렸다.
    단언은 *"셋이 나오고 이른 순서다"* 라는 **성질**이다.
    """
    plan = _plan(trigger_kind=TriggerKind.DEADLINE, lead_days=(90, 30, 7))
    state = _run(plan, target_date=date(2026, 12, 1))

    dues = [o["due_at"] for o in state["occurrences"]]
    assert len(dues) == 3, dues
    assert dues == sorted(dues), dues


def test_staged_rollout_runs_through_the_engine() -> None:
    """`P3`: `depends_on` + `anchor=backward` 가 선행-후행 순서를 지킨다."""
    plan = _plan(
        anchor=Anchor.BACKWARD,
        items=(
            _item("permit", due_offset_minutes=-90 * 1440),
            _item("hire", depends_on=("permit",), due_offset_minutes=-30 * 1440),
        ),
    )
    state = _run(plan, target_date=date(2026, 12, 1))

    by_id = {o["item_id"]: o for o in state["occurrences"]}
    assert by_id["permit"]["due_at"] < by_id["hire"]["due_at"]
    assert by_id["hire"]["blocked_by"] == ["permit"], "선행이 안 끝났는데 후행이 열렸다"
    assert by_id["permit"]["blocked_by"] == []


def test_all_three_share_one_node_sequence() -> None:
    """🥇 세 run 의 노드 발화 순서가 **같다** — 엔진이 하나라는 증거(Q1).

    이 단언이 없으면 *"한 엔진 + 옵션"* 은 문서의 주장으로만 남는다.
    """
    p1 = _run(_plan(recurrence=Recurrence.DAILY))
    p2 = _run(
        _plan(trigger_kind=TriggerKind.DEADLINE, lead_days=(90, 30, 7)),
        target_date=date(2026, 12, 1),
    )
    p3 = _run(
        _plan(
            anchor=Anchor.BACKWARD,
            items=(
                _item("permit", due_offset_minutes=-90 * 1440),
                _item("hire", depends_on=("permit",), due_offset_minutes=-30 * 1440),
            ),
        ),
        target_date=date(2026, 12, 1),
    )

    assert p1["node_trace"] == list(NODE_SEQUENCE)
    assert p1["node_trace"] == p2["node_trace"] == p3["node_trace"]


def test_blocking_gate_skips_straight_to_record() -> None:
    """차단은 **분기**지 예외가 아니다 — 기록은 남는다.

    🔒 이 경로만 노드 순서가 다르다. 그래서 위 단언이 *"항상 아홉"* 이 아니라
    *"세 패턴이 같다"* 인 것이다.
    """
    from src.domain.entities.work_plan import WorkGate

    plan = _plan(
        recurrence=Recurrence.DAILY,
        gates=(WorkGate(gate_id="temp_ok", condition="reading_c <= 5", on_violation="block"),),
    )
    state = _run(plan, violated=("temp_ok",))

    assert state["blocked"] is True
    assert state["node_trace"] == ["plan", "gate", "record"]
    assert state["record_ref"], "차단돼도 기록은 남는다"
