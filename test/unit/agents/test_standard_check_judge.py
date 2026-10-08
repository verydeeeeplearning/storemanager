"""엔진의 `judge` 노드가 **기준 판정**을 부른다 (PLAN_61 Phase 9.4).

Phase 3 은 `manual_check_judge` 하나만 꽂아 뒀다(PLAN_70 Phase 3 D-23 에서 지웠다) — 그것은
EXE-01 이행 판정이고 근거 평면을 보지 않았다. 이 어댑터가 `judge_against_standard` 를
엔진 계약(`JudgeJob -> Verdict`)에 맞춘다.

## 🔴 세 갈래를 **서로 다른 값으로** 적는다

    근거 없음(M0)   → 관측만 기록. `asserted=False`
    확인 전(M1)     → 확인 요청. `asserted=False`
    확인됨(M2+)     → 단정. `asserted=True`

⚠️ 셋을 한 값으로 접으면 *"볼 것이 없었다"* 와 *"기준이 없어 못 봤다"* 와 *"봤고 통과다"*
가 같은 화면이 된다([[zero-firings-looks-like-idle]]).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from src.application.use_cases.judge_against_standard import JudgeDecision
from src.domain.entities.grounding import Grounding, GroundingKind, ObservedMetric
from src.domain.interfaces.ports import Observation, WorkflowBinding
from src.domain.services.grounding_scope import AdmittedGrounds
from src.domain.services.work_plan_expansion import Occurrence
from src.domain.value_objects.enums import AutonomyLevel
from src.domain.value_objects.maturity import Maturity
from src.infrastructure.agents.work_engine import JudgeJob

from test.builders import make_identity, make_policy

_TENANT = "11111111-1111-4111-8111-111111111111"
_STORE = "33333333-3333-4333-8333-333333333333"
_TEMPLATE = "44444444-4444-4444-8444-444444444444"

_BINDING = WorkflowBinding(
    pattern_id="P1",
    declaration_ref=f"template:{_TEMPLATE}@1",
    subject_ref=f"store:{_STORE}",
)
_OBSERVED = Grounding(
    kind=GroundingKind.OBSERVED,
    observed_lo=2.0,
    observed_hi=4.0,
    observed_n=12,
    observed_window_days=30,
    observed_metric=ObservedMetric.MINUTES_FROM_DUE,
)
_CONFIRMED = Grounding(
    kind=GroundingKind.CONFIRMED,
    confirmed_by="owner-1",
    confirmed_at=datetime(2026, 8, 20, 3, 0, tzinfo=UTC),
)


class _Repo:
    def __init__(self, admitted: AdmittedGrounds) -> None:
        self.admitted = admitted
        self.asked: list[tuple[str, str, str]] = []

    def admitted_for(self, *, tenant_id: str, declaration_ref: str, item_id: str) -> Any:
        self.asked.append((tenant_id, declaration_ref, item_id))
        return self.admitted


def _job(item_id: str = "fridge") -> JudgeJob:
    return JudgeJob(
        occurrence=Occurrence(
            item_id=item_id,
            due_at=datetime(2026, 8, 31, 9, 0, tzinfo=UTC),
            blocked_by=(),
            gate_warnings=(),
            maturity=Maturity.M0,
            demoted_gates=(),
        ),
        observation=Observation(capability="exe01", summary_ref="obs:1", signals={"n": "3"}),
        computed={"observed_rows": 3},
        identity=make_identity(tenant_id=_TENANT, store_id=_STORE),
        policy=make_policy(provider_allowlist=("deepseek",)),
        model_gateway=object(),  # type: ignore[arg-type]
    )


def _judge(repo: _Repo, decision: JudgeDecision | None) -> Any:
    from src.infrastructure.agents.work_engine_judges import standard_check_judge

    return standard_check_judge(
        binding=_BINDING,
        tenant_id=_TENANT,
        autonomy_level=AutonomyLevel.L3,
        groundings=repo,
        model_for=lambda _job: lambda _ask: decision,
    )


def test_no_grounds_records_an_observation_instead_of_passing() -> None:
    """🔴 이 제품의 **기본 상태**다 — 기준이 0인 매장이 첫날 켜진다. 여기서 PASS 를 내면
    확인받지 않은 통과가 매장의 기록이 된다."""
    repo = _Repo(AdmittedGrounds())

    verdict = _judge(repo, None)(_job())

    assert verdict.asserted is False
    assert verdict.maturity is Maturity.M0
    assert verdict.status not in {"PASS", "FAIL"}, f"근거 없이 단정했다: {verdict.status}"
    assert verdict.projection.get("summary_ref") == "obs:1"


def test_pre_confirmation_evidence_produces_a_signal_not_a_verdict() -> None:
    """M1 — *"평소와 다른데 맞나요?"* 까지다."""
    repo = _Repo(AdmittedGrounds(observations=(_OBSERVED,)))
    decision = JudgeDecision(
        rationale="평소보다 늦다", confidence=0.7, groundings=(_OBSERVED,), signal="맞나요?"
    )

    verdict = _judge(repo, decision)(_job())

    assert verdict.asserted is False
    assert verdict.maturity is Maturity.M1
    assert verdict.projection["signal"] == "맞나요?"


def test_confirmed_evidence_asserts() -> None:
    """🔒 **양성 대조.** 위 둘이 모든 판정을 비단정으로 만들면 이 제품은 아무 일도 안 한다."""
    repo = _Repo(AdmittedGrounds(confirmations=(_CONFIRMED,)))
    decision = JudgeDecision(
        rationale="기준 벗어남", confidence=0.9, groundings=(_CONFIRMED,), status="FAIL"
    )

    verdict = _judge(repo, decision)(_job())

    assert verdict.asserted is True
    assert verdict.maturity is Maturity.M2
    assert verdict.status == "FAIL"


def test_the_pinned_declaration_is_what_gets_asked_for() -> None:
    """🔒 근거 조회는 **결속이 가리키는 그 버전**으로 한다 — 실행 중 선언이 바뀌어도."""
    repo = _Repo(AdmittedGrounds())

    _judge(repo, None)(_job(item_id="hood"))

    assert repo.asked == [(_TENANT, f"template:{_TEMPLATE}@1", "hood")]
