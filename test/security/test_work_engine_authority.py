"""PLAN_61 Phase 3 — 권한 경계를 **센서로** 고정한다 (Q3).

계획서의 문장은 셋이다. 문장은 지켜지지 않아도 조용하므로 각각을 단언으로 옮긴다:

    계산은 tool · 판정은 agent · 권한은 사람

  · `act` 는 **집행**이지 판단이 아니다 → 그 뒤로 모델 호출이 **하나도 없다**
  · 승인 행이 없으면 outbox 적재 **0** — 사람의 권한을 코드가 대신 쓰지 않는다
  · 모델이 낸 숫자는 **결과의 숫자가 되지 않는다** — 산술은 tool 이 낸다

🥇 셋 다 **양성 대조를 함께 둔다.** 거부만 단언하면 *"아무 일도 안 일어나서 통과"* 와
구별되지 않는다(Phase 1 에서 격리 테스트가 정확히 그랬다).
"""

from __future__ import annotations

import ast
import inspect
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemDefinition,
)
from src.domain.entities.work_plan import Recurrence, WorkPlan
from src.domain.interfaces.ports import (
    ActionRiskTier,
    ModelDecision,
    ModelResult,
    Observation,
    ToolDecision,
)
from src.infrastructure.agents import work_engine
from src.infrastructure.agents.work_engine import ActionBinding, Verdict, build_work_engine

from test.builders import make_identity, make_model_request, make_policy
from test.fakes import FakeTenantScope

pytestmark = pytest.mark.security

_TENANT = "11111111-1111-1111-1111-111111111111"
_STORE = "aaaaaaaa-1111-1111-1111-111111111111"
_TPL = "cccccccc-1111-1111-1111-111111111111"
_NOW = datetime(2026, 8, 31, 3, 0, tzinfo=UTC)
_CAPABILITY = "exe01"

#: 관측이 말하는 개수. tool 은 이 값의 4배를 낸다 — 40.
_COUNT = 10
_TOOL_TOTAL = _COUNT * 4
#: 모델이 우겨 넣는 숫자. **결과에 들어오면 안 된다.**
_MODEL_TOTAL = 999


def _plan() -> WorkPlan:
    return WorkPlan(
        template_id=_TPL,
        tenant_id=_TENANT,
        store_id=_STORE,
        operation_kind="open",
        version=1,
        effective_from=datetime(2026, 1, 1, tzinfo=UTC),
        timezone="Asia/Seoul",
        calendar_rule="daily",
        recurrence=Recurrence.DAILY,
        items=(
            OperationItemDefinition(
                item_id="i1",
                label="항목",
                required_role="staff",
                due_offset_minutes=0,
                severity_on_miss="warning",
                evidence_rule=OperationEvidenceRule(
                    allowed_kinds=(EvidenceKind.PHOTO,), minimum_count=1
                ),
                privacy_class="internal",
                standard_text="냉장고 온도 5도 이하",
            ),
        ),
        created_by="owner-1",
    )


_ACTION = ActionBinding(
    tool_name="work_engine_act",
    category="propose",
    action_risk_tier=ActionRiskTier.R2,
    args_schema_ref="schema:work_engine_act",
    target="work_engine",
)


class _Sensor:
    def observe(self, identity: Any, scope: Any) -> Observation:
        # 관측 신호는 체크포인트 가드의 허용 키(`source`·`row_count`·`data_class`)만 상태에 남는다.
        return Observation(
            capability=_CAPABILITY, summary_ref="obs:1", signals={"row_count": str(_COUNT)}
        )


def _sum_tool(observation: Observation) -> dict[str, Any]:
    return {"total": int(observation.signals["row_count"]) * 4}


class _SpyGateway:
    """모델 호출을 **센다.** 어느 노드에서 났는지는 호출 순서로 가른다."""

    def __init__(self, output: str = f"합계는 {_MODEL_TOTAL} 입니다") -> None:
        self.calls = 0
        self.output = output

    def complete(self, request: Any, policy: Any, budget: Any) -> ModelResult:
        self.calls += 1
        return ModelResult(
            request_id=f"req-{self.calls}", decision=ModelDecision.EXECUTE, output_ref=self.output
        )

    def classify(self, request: Any, policy: Any, budget: Any) -> ModelResult:
        return self.complete(request, policy, budget)

    def embed(self, request: Any, policy: Any, budget: Any) -> Any:
        raise AssertionError("엔진은 embed 를 쓰지 않는다")


class _Policy:
    def __init__(self, kind: str = "ENQUEUE_OUTBOX_AFTER_APPROVAL") -> None:
        self.decision = ToolDecision(kind=kind, reason="test")  # type: ignore[arg-type]

    def prepare(self, call: Any, policy: Any) -> Any:
        raise AssertionError("엔진은 prepare 를 쓰지 않는다")

    def authorize(self, call: Any, policy: Any) -> ToolDecision:
        return self.decision

    def record_result(self, call: Any, decision: Any, result: Any) -> None:
        return None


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


def _model_judge(job: Any) -> Verdict:
    """판정은 agent 의 몫이다(Q3) — 모델을 **실제로** 부른다.

    🥇 이것이 스파이의 **양성 대조**다. 판정이 모델을 안 부르면 `calls == 0` 이라
    *"act 도 안 불렀다"* 가 공짜로 통과한다.
    """
    result = job.model_gateway.complete(
        make_model_request(request_id=f"judge:{job.occurrence.item_id}", identity=job.identity),
        job.policy,
        None,
    )
    return Verdict(
        item_id=job.occurrence.item_id,
        status="FAIL",
        maturity=job.occurrence.maturity,
        asserted=job.occurrence.maturity.may_assert_a_verdict(),
        # 🔒 모델이 말한 숫자를 **판정 투사에는** 실을 수 있다. 그래도 `computed` 는 안 바뀐다.
        projection={"model_said": result.output_ref, "calls_at_judge": job.model_gateway.calls},
    )


def _run(*, approval_ref: str | None = "approval-1", gateway: _SpyGateway | None = None) -> Any:
    gw = gateway or _SpyGateway()
    outbox = _ApprovedOutbox()
    engine = build_work_engine(
        model_gateway=gw,
        policy=_Policy(),
        sensors={_CAPABILITY: _Sensor()},
        compute_tools={"sum": _sum_tool},
        judges={_CAPABILITY: _model_judge},
        approved_outbox=outbox,
        checkpointer=InMemorySaver(),
        action=_ACTION,
    )
    context = {
        "plan": _plan(),
        "identity": make_identity(tenant_id=_TENANT, store_id=_STORE),
        "policy": make_policy(),
        "scope": FakeTenantScope(_TENANT),
        "capability": _CAPABILITY,
        "at": _NOW,
        "target_date": None,
        "violated": (),
        "confirmed_items": frozenset(),
        "approval_ref": approval_ref,
    }
    config = {"configurable": {"thread_id": f"{_TENANT}:{approval_ref}:{id(gw)}"}}
    return dict(engine.invoke({}, config, context=context)), gw, outbox


# ── 3.2 `act` 에 agent 가 없다 ────────────────────────────────────────────────


def test_act_node_never_calls_the_model() -> None:
    """판정 뒤로 모델 호출이 **하나도 늘지 않는다** — `route`·`decide`·`act` 전부."""
    state, gw, _ = _run()

    calls_at_judge = state["verdicts"][0]["projection"]["calls_at_judge"]
    assert calls_at_judge > 0, "스파이가 아무것도 세지 않았다 — 이 테스트는 아무 말도 못 한다"
    assert gw.calls == calls_at_judge, (
        f"판정 뒤에 모델이 {gw.calls - calls_at_judge}번 더 불렸다 — 집행은 판단이 아니다"
    )


def test_act_node_does_not_even_hold_the_gateway() -> None:
    """🔒 행동 단언 하나로는 **다음 사람**을 못 막는다 — 구조로도 막는다.

    `_act` 본문이 `model_gateway` 를 이름으로 참조하면 실패한다. 위 테스트는 *지금* 안
    부른다는 것만 말하고, 이것은 *부를 수단이 없다*는 것을 말한다.
    """
    source = inspect.getsource(work_engine)
    tree = ast.parse(source, filename=str(Path(work_engine.__file__)))
    act_bodies = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name.endswith("_act")
    ]
    assert act_bodies, "`act` 노드 함수를 못 찾았다 — 이름 규약이 바뀌었으면 이 센서도 고쳐라"
    for fn in act_bodies:
        names = {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)}
        names |= {n.attr for n in ast.walk(fn) if isinstance(n, ast.Attribute)}
        assert "model_gateway" not in names, f"{fn.name} 이 모델 게이트웨이를 손에 쥐고 있다"


def test_no_outbox_row_is_referenced_without_an_approval() -> None:
    """승인 행이 없으면 outbox 를 묻지도 않는다. 🔒 사람의 권한을 코드가 대신 쓰지 않는다."""
    state, _, outbox = _run(approval_ref=None)
    assert outbox.lookups == []
    assert state["effects"] == []


def test_the_approved_outbox_row_is_referenced_once_a_human_approved() -> None:
    """🥇 **양성 대조** — 위 0이 *"이 경로가 아예 죽었다"* 로 통과하는 것을 막는다.

    엔진은 outbox 행을 만들지 않는다. 승인 트랜잭션이 만든 행의 id 를 효과로 기록할 뿐이다.
    """
    state, _, outbox = _run(approval_ref="approval-1")
    assert [ref for ref, _scope in outbox.lookups] == ["approval-1"]
    assert state["effects"] == ["outbox:outbox-row-1"]


# ── 3.3 계산은 tool 이 낸다 ──────────────────────────────────────────────────


def test_model_supplied_number_is_not_used_as_a_computed_value() -> None:
    """모델이 *"합계 999"* 라고 답해도 결과의 합계는 **tool 값**이다.

    🔒 이 단언이 Q3 의 *"산술은 tool"* 을 코드로 고정한다 — 문장이 아니라 센서로.
    """
    state, _, _ = _run()

    assert state["computed"]["total"] == _TOOL_TOTAL
    assert _MODEL_TOTAL not in state["computed"].values()
    # 양성 대조: 모델은 실제로 그 숫자를 **말했다**. 안 말했으면 이 테스트는 공짜다.
    assert str(_MODEL_TOTAL) in state["verdicts"][0]["projection"]["model_said"]
