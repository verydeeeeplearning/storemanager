"""PLAN_61 Phase 3.5 — 기존 이행 판정이 **엔진 안에서** 그대로 돈다.

🔴 이 Phase 의 위험은 *"엔진을 만들면서 판정 계약이 바뀌는 것"* 이다. 지금 소비자는
`ManualCheckEvalResult` **만** 받는다(`finalize_projection` 이 dict/str 을 `TypeError` 로
거부한다). 엔진을 통과해도 그 타입과 투사 키가 그대로여야 한다.

여기에 성숙도 불변식의 **양쪽**을 함께 고정한다: M2 는 단정하고, M1 은 단정하지 못한다.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from functools import partial
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from src.application.use_cases.evaluate_manual_check import (
    evaluate_manual_check,
    finalize_projection,
)
from src.domain.entities.manual import ChecklistItem, Manual
from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemDefinition,
)
from src.domain.entities.work_plan import Recurrence, WorkPlan
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    ActionRiskTier,
    Observation,
    TokenBudget,
    ToolDecision,
)
from src.domain.value_objects.enums import AutonomyLevel
from src.domain.value_objects.manual_eval import ItemResult
from src.domain.value_objects.maturity import Maturity
from src.infrastructure.agents.work_engine import ActionBinding, Verdict, build_work_engine
from src.infrastructure.agents.work_engine_judges import manual_check_judge
from src.infrastructure.drivers.vision import VisionDriver
from src.infrastructure.model.gateway import StaticModelGateway

from test.builders import make_identity, make_model_usage, make_policy
from test.fakes import (
    FakeModelGateway,
    FakeTenantScope,
    InMemoryPhotoStorage,
    InMemoryRenderedResultStore,
    PassthroughImageSanitizer,
)

pytestmark = pytest.mark.e2e_loop

_TENANT = "11111111-1111-1111-1111-111111111111"
_STORE = "aaaaaaaa-1111-1111-1111-111111111111"
_TPL = "cccccccc-1111-1111-1111-111111111111"
_NOW = datetime(2026, 8, 31, 3, 0, tzinfo=UTC)
_CAPABILITY = "exe01"


def _provider(payload: dict[str, Any]) -> tuple[str, Any]:
    return json.dumps({"status": "pass", "confidence": 0.9}), make_model_usage()


def _vision() -> VisionDriver:
    return VisionDriver(
        storage=InMemoryPhotoStorage(),
        sanitizer=PassthroughImageSanitizer(),
        gateway=StaticModelGateway(
            provider=_provider,
            provider_name="anthropic",
            model_name="claude",
            vision_capable=True,  # 이 fake 는 사진을 본다
        ),
        policy=make_policy(tenant_id=_TENANT),
        budget=TokenBudget(max_input_tokens=1000, max_output_tokens=1000, max_cost_krw=1000),
        data_class="public",
    )


def _manual() -> Manual:
    return Manual(
        id="m1",
        tenant_id=_TENANT,
        space="주방",
        slot="마감",
        items=(ChecklistItem("i1", "가스 잠금", required=True),),
    )


def _item(*, provisional: bool = False) -> OperationItemDefinition:
    return OperationItemDefinition(
        item_id="i1",
        label="가스 잠금",
        required_role="staff",
        due_offset_minutes=0,
        severity_on_miss="critical",
        evidence_rule=OperationEvidenceRule(allowed_kinds=(EvidenceKind.PHOTO,), minimum_count=1),
        privacy_class="internal",
        standard_text="가스 밸브가 잠겨 있다",
        provisional=provisional,
        default_source="industry:cafe" if provisional else None,
    )


def _plan(*, provisional: bool = False) -> WorkPlan:
    return WorkPlan(
        template_id=_TPL,
        tenant_id=_TENANT,
        store_id=_STORE,
        operation_kind="close",
        version=1,
        effective_from=datetime(2026, 1, 1, tzinfo=UTC),
        timezone="Asia/Seoul",
        calendar_rule="daily",
        recurrence=Recurrence.DAILY,
        items=(_item(provisional=provisional),),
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
        return Observation(capability=_CAPABILITY, summary_ref="obs:1", signals={})


class _Policy:
    def prepare(self, call: Any, policy: Any) -> Any:
        raise AssertionError("엔진은 prepare 를 쓰지 않는다")

    def authorize(self, call: Any, policy: Any) -> ToolDecision:
        return ToolDecision(kind="DENY", reason="test")

    def record_result(self, call: Any, decision: Any, result: Any) -> None:
        return None


class _Outbox:
    def __init__(self) -> None:
        self.jobs: list[Any] = []

    def enqueue(self, job: Any, idempotency_key: str) -> None:
        self.jobs.append(job)


def _run(*, provisional: bool = False) -> dict[str, Any]:
    identity = make_identity(tenant_id=_TENANT, store_id=_STORE, run_id="r-engine")
    evaluate = partial(
        evaluate_manual_check,
        manual=_manual(),
        item_results=(ItemResult("i1", True),),
        photo_ref="good.jpg",
        identity=identity,
        vision=_vision(),
        autonomy_level=AutonomyLevel.L3,
        rendered_store=InMemoryRenderedResultStore(),
        scope=FakeTenantScope(_TENANT),
    )
    engine = build_work_engine(
        model_gateway=FakeModelGateway(),
        policy=_Policy(),
        sensors={_CAPABILITY: _Sensor()},
        compute_tools={},
        judges={_CAPABILITY: manual_check_judge(lambda check_id: evaluate(check_id=check_id))},
        outbox=_Outbox(),
        checkpointer=InMemorySaver(),
        action=_ACTION,
    )
    context = {
        "plan": _plan(provisional=provisional),
        "identity": identity,
        "policy": make_policy(tenant_id=_TENANT),
        "scope": FakeTenantScope(_TENANT),
        "capability": _CAPABILITY,
        "at": _NOW,
        "target_date": None,
        "violated": (),
        "confirmed_items": frozenset(),
        "approval_ref": None,
    }
    config = {"configurable": {"thread_id": f"{_TENANT}:manual:{provisional}"}}
    return dict(engine.invoke({}, config, context=context))


def test_manual_check_keeps_its_result_contract_inside_the_engine() -> None:
    """엔진을 통과해도 투사 키가 그대로다 — `finalize_projection` 의 다섯이다."""
    state = _run()

    projection = state["verdicts"][0]["projection"]
    assert set(projection) == {"check_id", "status", "confidence", "escalated", "grader_rounds"}
    assert projection["status"] == "PASS"
    assert state["verdicts"][0]["asserted"] is True, "사람이 쓴 기준(M2)은 단정한다"


def test_provisional_standard_does_not_assert_and_goes_to_a_human() -> None:
    """🔴 업종 기본값(M1)은 **단정하지 않는다** — 그리고 사람에게 간다(Q4·Q5)."""
    state = _run(provisional=True)

    verdict = state["verdicts"][0]
    assert verdict["maturity"] == int(Maturity.M1)
    assert verdict["asserted"] is False
    assert state["route"] == "human", "확인받지 않은 기준이 자동 조치를 내면 안 된다"
    # 🔴 "할 일 없음" 과 "사람이 봐야 함" 을 같은 값으로 적으면 기다리는 run 이 완료로 보인다.
    assert state["decision"] == "NEEDS_HUMAN"
    assert state["effects"] == []


def test_asserting_below_m2_is_refused_by_the_constructor() -> None:
    """🔒 불변식이지 지침이 아니다 — 판정자를 하나 더 만드는 사람은 주석을 안 읽는다."""
    with pytest.raises(InvalidValue):
        Verdict(item_id="i1", status="PASS", maturity=Maturity.M1, asserted=True, projection={})


def test_a_non_result_judgment_is_refused_before_the_projection() -> None:
    """🥇 계약 위반을 **판정 자리에서** 잡는다.

    `finalize_projection` 도 어차피 거부하지만 그 실패는 *"투사가 안 된다"* 로 보여
    원인을 안 닮는다 — 진짜 원인은 *"판정자가 다른 타입을 냈다"* 이다.
    """
    judge = manual_check_judge(lambda check_id: {"status": "PASS"})  # type: ignore[arg-type,return-value]
    job = type(
        "J", (), {"occurrence": type("O", (), {"item_id": "i1", "maturity": Maturity.M2})()}
    )()
    with pytest.raises(TypeError, match="ManualCheckEvalResult"):
        judge(job)  # type: ignore[arg-type]


def test_finalize_projection_still_refuses_a_dict() -> None:
    """🥇 **양성 대조** — 위 계약이 살아 있다는 것을 원본 쪽에서도 확인한다."""
    with pytest.raises(TypeError):
        finalize_projection({"status": "PASS"})  # type: ignore[arg-type]
