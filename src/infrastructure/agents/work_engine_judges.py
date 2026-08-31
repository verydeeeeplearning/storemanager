"""엔진에 꽂는 판정자들 (PLAN_61 Phase 3.5).

🔴 **시그니처를 깨지 않는다.** `evaluate_manual_check` 의 소비자는 지금
`ManualCheckEvalResult` **만** 받는다 — `finalize_projection` 이 dict/str 을 `TypeError` 로
거부한다(T3-F5). 그래서 엔진이 그 타입을 계속 내고, 여기서 `Verdict` 로 **감싸기만** 한다.

🔒 **`Manual` 을 import 하지 않는다.** 판정에 필요한 것(매뉴얼·비전·저장소)은 호출자가
`functools.partial` 로 닫아서 `check_id -> ManualCheckEvalResult` 하나로 건넨다.
`test/harness/test_work_plan_supersedes_manual.py` 가 `Manual` 소비자 목록을 고정하고
있고, 그 목록이 늘면 *"새 선언은 `WorkPlan` 이다"* 라는 신호가 죽는다. 판정 경로의 실제
승격은 **Phase 5** 의 몫이다 — 여기서 미리 늘리지 않는다.
"""

from __future__ import annotations

from collections.abc import Callable

from src.application.use_cases.evaluate_manual_check import finalize_projection
from src.application.use_cases.judge_against_standard import (
    JudgeModel,
    judge_against_standard,
)
from src.domain.entities.judge_result import ObservationRecord
from src.domain.entities.manual_check_eval_result import ManualCheckEvalResult
from src.domain.interfaces.ports import GroundingRepositoryPort, WorkflowBinding
from src.domain.value_objects.enums import AutonomyLevel
from src.domain.value_objects.maturity import Maturity
from src.infrastructure.agents.work_engine import Judge, JudgeJob, Verdict

ManualEvaluate = Callable[[str], ManualCheckEvalResult]
"""`check_id -> ManualCheckEvalResult`. 나머지 인자는 호출자가 `partial` 로 닫는다."""


def manual_check_judge(evaluate: ManualEvaluate) -> Judge:
    """이행 판정(EXE-01)을 엔진의 `judge` 노드에 꽂는다.

    ⚠️ 성숙도가 M2 미만이면 `asserted=False` 로 나가고 `route` 가 **사람에게** 보낸다.
    `Verdict` 생성자가 그 반대를 막는다(단정 금지 불변식).
    """

    def judge(job: JudgeJob) -> Verdict:
        result = evaluate(job.occurrence.item_id)
        # 🔒 계약을 여기서도 확인한다. 아래 `finalize_projection` 이 어차피 거부하지만,
        #    그 실패는 *"투사가 안 된다"* 로 보여 **원인을 안 닮는다**.
        if not isinstance(result, ManualCheckEvalResult):
            raise TypeError(
                "manual_check_judge 는 ManualCheckEvalResult 만 소비한다 "
                f"(받은 타입: {type(result).__name__})"
            )
        return Verdict(
            item_id=job.occurrence.item_id,
            status=str(result.status),
            maturity=job.occurrence.maturity,
            asserted=job.occurrence.maturity.may_assert_a_verdict(),
            projection=finalize_projection(result),
        )

    return judge


def standard_check_judge(
    *,
    binding: WorkflowBinding,
    tenant_id: str,
    autonomy_level: AutonomyLevel,
    groundings: GroundingRepositoryPort,
    model_for: Callable[[JudgeJob], JudgeModel],
) -> Judge:
    """기준 판정(Phase 5)을 엔진의 `judge` 노드에 꽂는다 (PLAN_61 Phase 9.4).

    ## 🔴 세 갈래를 **서로 다른 값으로** 적는다

        근거 없음(M0)   관측만 기록  `asserted=False` · status=OBSERVED
        확인 전(M1)     확인 요청    `asserted=False` · status=SIGNAL
        확인됨(M2+)     단정         `asserted=True`  · status=PASS/FAIL/INVALID

    셋을 한 값으로 접으면 *"볼 것이 없었다"* 와 *"기준이 없어 못 봤다"* 와 *"봤고 통과다"*
    가 같은 화면이 된다([[zero-firings-looks-like-idle]]).

    🔒 **게이트웨이는 `job` 에서 온다.** 엔진이 그것을 `JudgeJob` 에 싣는 이유가 있다 —
    `act` 에는 안 싣는다(집행은 판단이 아니다). 여기서 따로 잡아 두면 그 경계가 흐려진다.

    ⚠️ 성숙도는 **판정이 인용한 근거**에서 온다 — 회차(`occurrence.maturity`)가 아니다.
    회차 쪽은 전개·차단이 쓰는 값이고, 판정의 단정 권한은 근거가 정한다.
    """

    def judge(job: JudgeJob) -> Verdict:
        outcome = judge_against_standard(
            binding=binding,
            tenant_id=tenant_id,
            item_id=job.occurrence.item_id,
            observation=job.observation,
            judge=model_for(job),
            autonomy_level=autonomy_level,
            groundings=groundings,
        )
        if isinstance(outcome, ObservationRecord):
            # 🔴 M0 — 이 제품의 **기본 상태**다(기준이 0인 매장이 첫날 켜진다). 여기서
            #    PASS 를 내면 확인받지 않은 통과가 매장의 기록이 된다.
            return Verdict(
                item_id=job.occurrence.item_id,
                status=_OBSERVED_ONLY,
                maturity=Maturity.M0,
                asserted=False,
                projection={
                    "summary_ref": outcome.summary_ref,
                    "note": outcome.note,
                    "signals": dict(outcome.signals),
                },
            )
        return Verdict(
            item_id=job.occurrence.item_id,
            status=outcome.status or _SIGNAL_ONLY,
            maturity=outcome.maturity,
            asserted=outcome.status is not None,
            projection={
                "rationale": outcome.rationale,
                "confidence": outcome.confidence,
                "signal": outcome.signal,
                "escalated": outcome.escalated,
                "grounding_kinds": [str(g.kind) for g in outcome.groundings],
            },
        )

    return judge


_OBSERVED_ONLY = "OBSERVED"
"""M0 — 판정이 아니라 관측이다. 🔒 `PASS` 를 빌리지 않는다."""

_SIGNAL_ONLY = "SIGNAL"
"""M1 — 확인 요청이다. ⚠️ `_route` 가 `FAIL`·`INVALID` 만 집행으로 보내므로 여기 그 값을
쓰면 확인 전 기준이 매장을 움직인다."""
