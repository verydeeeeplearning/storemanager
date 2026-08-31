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
from src.domain.entities.manual_check_eval_result import ManualCheckEvalResult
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
