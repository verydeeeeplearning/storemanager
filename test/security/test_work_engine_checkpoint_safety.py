"""PLAN_70 Phase 3 D-01 — 업무 엔진의 체크포인트에 민감정보가 영속되지 않는다.

체크포인트는 durable Postgres 행이다. 업무 엔진 `observe` 노드는 센서가 돌려준
`summary_ref` 와 `signals` 를 상태에 싣고, `PostgresSaver` 가 그 상태를 `checkpoint_blobs`
에 영속한다. 이 값을 거르는 규칙은 `src/domain/services/checkpoint_safety.py` 에 있었지만
PLAN_44 Phase 3 에서 그것을 부르던 `graph_driver.py` 가 지워진 뒤 `src` 호출처가 0건이었다.
그 사이 통합 센서도 0건이었고 도메인 단위 시험만 남아 있었다.

네 시험이 불변식 하나를 고정한다.

  · T1 민감한 `summary_ref` 는 실행을 닫고, 저장소 바이트 어디에도 남지 않는다
  · T2 허용 키 밖의 신호는 상태에서 버려지고, 저장소 바이트에 남지 않는다
  · T3 형식이 틀린 `row_count` 신호는 실행을 닫는다
  · T4 (양성 대조) 운영 센서 모양의 관측은 그대로 통과하고 `compute` 가 `row_count` 를 읽는다

🥇 T4 가 없으면 가드를 너무 세게 걸어 모든 운영 run 이 죽어도 T1~T3 이 초록이다.

D-57 (2026-10-08 사용자 결정) — 관측과 같은 상태에 남는 **판정 모델이 쓴 문장**
(`verdicts[].projection` 의 `rationale`·`signal`)도 같은 방식으로 지킨다. 문장은 ref 가 아니라
자유 텍스트라 관측처럼 닫지 않고(run 이 죽으면 판정이 사라진다) 식별번호만 가린다. 판정 결과
(상태·단정 여부·성숙도)는 그대로다.

  · T5 판정 문장의 식별번호는 저장소 바이트에 남지 않고, 판정 결과는 유지된다
  · T6 (양성 대조) 식별번호가 없는 판정 문장은 그대로 저장된다
  · T7 구간 가림이 못 지우는 식별번호가 든 문장은 통째로 가려진다
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemDefinition,
)
from src.domain.entities.work_plan import Recurrence, WorkPlan
from src.domain.interfaces.ports import ActionRiskTier, Observation, ToolDecision
from src.infrastructure.agents.work_engine import ActionBinding, Judge, Verdict, build_work_engine
from src.infrastructure.composition.parts import observed_row_count

from test.builders import make_identity, make_policy
from test.fakes import FakeTenantScope

pytestmark = pytest.mark.security

_TENANT = "11111111-1111-1111-1111-111111111111"
_STORE = "aaaaaaaa-1111-1111-1111-111111111111"
_TPL = "cccccccc-1111-1111-1111-111111111111"
_NOW = datetime(2026, 8, 31, 3, 0, tzinfo=UTC)
_CAPABILITY = "exe01"
_PHONE = "010-1234-5678"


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
    """주어진 관측을 그대로 돌려준다 — 센서가 무엇을 내든 엔진이 걸러야 한다."""

    def __init__(self, observation: Observation) -> None:
        self._observation = observation

    def observe(self, identity: Any, scope: Any) -> Observation:
        return self._observation


class _Gateway:
    """이 시험의 판정자는 모델을 부르지 않는다. 불리면 시험이 잘못된 것이다."""

    def complete(self, request: Any, policy: Any, budget: Any) -> Any:
        raise AssertionError("체크포인트 안전 시험에서 모델을 부르면 안 된다")

    classify = complete
    embed = complete


class _Policy:
    def prepare(self, call: Any, policy: Any) -> Any:
        raise AssertionError("엔진은 prepare 를 쓰지 않는다")

    def authorize(self, call: Any, policy: Any) -> ToolDecision:
        return ToolDecision(kind="ENQUEUE_OUTBOX_AFTER_APPROVAL", reason="test")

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


def _judge(job: Any) -> Verdict:
    return Verdict(
        item_id=job.occurrence.item_id,
        status="PASS",
        maturity=job.occurrence.maturity,
        asserted=False,
        projection={},
    )


def _engine(observation: Observation, saver: InMemorySaver, judge: Judge = _judge) -> Any:
    return build_work_engine(
        model_gateway=_Gateway(),  # type: ignore[arg-type]
        policy=_Policy(),
        sensors={_CAPABILITY: _Sensor(observation)},
        compute_tools={"observation": observed_row_count},
        judges={_CAPABILITY: judge},
        approved_outbox=_ApprovedOutbox(),
        checkpointer=saver,
        action=_ACTION,
    )


def _context() -> dict[str, Any]:
    return {
        "plan": _plan(),
        "identity": make_identity(tenant_id=_TENANT, store_id=_STORE),
        "policy": make_policy(),
        "scope": FakeTenantScope(_TENANT),
        "capability": _CAPABILITY,
        "at": _NOW,
        "target_date": None,
        "violated": (),
        "confirmed_items": frozenset(),
        "approval_ref": None,
    }


def _config() -> dict[str, Any]:
    return {"configurable": {"thread_id": f"{_TENANT}:{uuid.uuid4()}"}}


def _stored_bytes(saver: InMemorySaver) -> bytes:
    """저장소가 가진 모든 직렬화 바이트를 이어 붙인다 — 체크포인트·채널 값·대기 쓰기 전부."""
    chunks: list[bytes] = []

    def collect(value: Any) -> None:
        if isinstance(value, (bytes, bytearray)):
            chunks.append(bytes(value))
        elif isinstance(value, str):
            chunks.append(value.encode("utf-8"))
        elif isinstance(value, dict):
            for key, item in value.items():
                collect(key)
                collect(item)
        elif isinstance(value, (tuple, list)):
            for item in value:
                collect(item)

    collect(dict(saver.storage))
    collect(dict(saver.blobs))
    collect(dict(saver.writes))
    return b"\x00".join(chunks)


def test_sensitive_summary_ref_never_reaches_the_checkpoint() -> None:
    """T1 — 전화번호가 든 `summary_ref` 는 실행을 닫고, 저장소 바이트에 남지 않는다."""
    saver = InMemorySaver()
    observation = Observation(
        capability=_CAPABILITY, summary_ref=f"summary:{_PHONE}", signals={"row_count": "3"}
    )
    engine = _engine(observation, saver)

    with pytest.raises(ValueError, match="bounded opaque reference"):
        engine.invoke({}, _config(), context=_context())

    assert _PHONE.encode() not in _stored_bytes(saver)


def test_unadmitted_signal_keys_are_dropped_from_checkpoint_state() -> None:
    """T2 — 허용 키 3종(`source`·`row_count`·`data_class`) 밖의 신호는 상태에 못 들어온다."""
    saver = InMemorySaver()
    observation = Observation(
        capability=_CAPABILITY,
        summary_ref=f"sensor:{_CAPABILITY}:{uuid.uuid4()}",
        signals={"source": "state:mon_grants", "row_count": "3", "memo": _PHONE},
    )
    engine = _engine(observation, saver)
    config = _config()

    engine.invoke({}, config, context=_context())

    signals = engine.get_state(config).values["observation"]["signals"]
    assert signals == {"source": "state:mon_grants", "row_count": "3"}
    stored = _stored_bytes(saver)
    assert _PHONE.encode() not in stored
    # 양성 대조: 허용된 값은 실제로 저장소에 있다. 스캔이 비어 있으면 위 단언은 공짜다.
    assert b"state:mon_grants" in stored


@pytest.mark.parametrize("bad_count", ["-1", "1.5", "three", "9" * 10])
def test_invalid_row_count_signal_fails_closed(bad_count: str) -> None:
    """T3 — 형식이 틀린 `row_count` 는 조용히 버려지지 않고 실행을 닫는다."""
    saver = InMemorySaver()
    observation = Observation(
        capability=_CAPABILITY,
        summary_ref=f"sensor:{_CAPABILITY}:{uuid.uuid4()}",
        signals={"source": "state:operation_sessions", "row_count": bad_count},
    )
    engine = _engine(observation, saver)

    with pytest.raises(ValueError, match="row_count"):
        engine.invoke({}, _config(), context=_context())


def test_production_sensor_shaped_observation_still_runs() -> None:
    """T4 (양성 대조) — 운영 센서가 실제로 내는 모양은 가드를 그대로 통과한다.

    `_RepositorySensor._read` 는 `summary_ref=sensor:{capability}:{uuid}` 와
    신호 `source`·`row_count` 만 낸다. 이 모양이 막히면 모든 운영 run 이 죽는다.
    """
    saver = InMemorySaver()
    summary_ref = f"sensor:{_CAPABILITY}:{uuid.uuid4()}"
    observation = Observation(
        capability=_CAPABILITY,
        summary_ref=summary_ref,
        signals={"source": "state:operation_sessions", "row_count": "3"},
    )
    engine = _engine(observation, saver)
    config = _config()

    state = dict(engine.invoke({}, config, context=_context()))

    assert state["observation"]["summary_ref"] == summary_ref
    assert state["observation"]["signals"] == {
        "source": "state:operation_sessions",
        "row_count": "3",
    }
    assert state["computed"] == {"observed_rows": 3}


# ── D-57: 판정 모델이 쓴 문장 ──────────────────────────────────────────────────────

_REDACTED = "[REDACTED]"
_PRODUCTION_OBSERVATION = Observation(
    capability=_CAPABILITY,
    summary_ref=f"sensor:{_CAPABILITY}:{uuid.uuid4()}",
    signals={"source": "state:operation_sessions", "row_count": "3"},
)


def _judge_writing(**projection: Any) -> Judge:
    """모델이 `projection` 에 쓴 문장을 그대로 싣는 판정자 — 판정자가 무엇을 쓰든 엔진이 거른다."""

    def judge(job: Any) -> Verdict:
        return Verdict(
            item_id=job.occurrence.item_id,
            status="FAIL",
            maturity=job.occurrence.maturity,
            asserted=False,
            projection=projection,
        )

    return judge


@pytest.mark.parametrize("key", ["rationale", "signal"])
def test_identity_number_in_a_verdict_sentence_never_reaches_the_checkpoint(key: str) -> None:
    """T5 — 판정 문장의 전화번호는 저장소 바이트에 남지 않고, 판정 결과는 유지된다."""
    saver = InMemorySaver()
    sentence = f"냉장고 온도 점검 사진이 없습니다. 담당자 연락처 {_PHONE} 로 확인하세요."
    judge = _judge_writing(**{key: sentence, "confidence": 0.8, "escalated": False})
    engine = _engine(_PRODUCTION_OBSERVATION, saver, judge)
    config = _config()

    engine.invoke({}, config, context=_context())

    (verdict,) = engine.get_state(config).values["verdicts"]
    assert verdict["status"] == "FAIL"
    assert verdict["item_id"] == "i1"
    assert verdict["asserted"] is False
    assert verdict["projection"]["confidence"] == 0.8
    assert verdict["projection"]["escalated"] is False
    assert _PHONE not in verdict["projection"][key]
    assert "냉장고 온도 점검 사진이 없습니다." in verdict["projection"][key]
    stored = _stored_bytes(saver)
    assert _PHONE.encode() not in stored
    # 양성 대조: 같은 문장의 나머지는 실제로 저장소에 있다. 스캔이 비어 있으면 위 단언은 공짜다.
    assert "냉장고 온도 점검 사진이 없습니다.".encode() in stored


@pytest.mark.parametrize("key", ["rationale", "signal"])
def test_clean_verdict_sentence_is_stored_unchanged(key: str) -> None:
    """T6 (양성 대조) — 식별번호가 없는 문장은 그대로 저장된다.

    이 대조가 없으면 가림을 너무 세게 걸어 모든 판정 문장이 지워져도 T5 가 초록이다.
    """
    saver = InMemorySaver()
    sentence = "냉장고 온도가 5도 이하로 유지되어 통과입니다. 항목 3건 중 2건 확인."
    engine = _engine(_PRODUCTION_OBSERVATION, saver, _judge_writing(**{key: sentence}))
    config = _config()

    engine.invoke({}, config, context=_context())

    (verdict,) = engine.get_state(config).values["verdicts"]
    assert verdict["projection"][key] == sentence
    assert sentence.encode() in _stored_bytes(saver)


def test_unmaskable_identity_number_replaces_the_whole_sentence() -> None:
    """T7 — 하이픈 없는 전화번호처럼 구간 가림이 못 지우는 것은 문장 전체를 가린다."""
    saver = InMemorySaver()
    unmaskable = "01012345678"
    engine = _engine(
        _PRODUCTION_OBSERVATION,
        saver,
        _judge_writing(rationale=f"사진이 없습니다. 연락처 {unmaskable} 확인"),
    )
    config = _config()

    engine.invoke({}, config, context=_context())

    (verdict,) = engine.get_state(config).values["verdicts"]
    assert verdict["projection"]["rationale"] == _REDACTED
    assert unmaskable.encode() not in _stored_bytes(saver)


def test_projection_without_model_sentences_is_untouched() -> None:
    """모델 문장이 없는 투사(이행 판정자의 구조화 값)는 한 글자도 바뀌지 않는다.

    `signal=None` 처럼 문장이 비어 있는 키도 그대로여야 한다 — 가림이 값을 문자열로 바꾸면 안 된다.
    """
    saver = InMemorySaver()
    projection = {"check_id": "c1", "confidence": 0.5, "escalated": True, "signal": None}
    engine = _engine(_PRODUCTION_OBSERVATION, saver, _judge_writing(**projection))
    config = _config()

    engine.invoke({}, config, context=_context())

    (verdict,) = engine.get_state(config).values["verdicts"]
    assert verdict["projection"] == projection
