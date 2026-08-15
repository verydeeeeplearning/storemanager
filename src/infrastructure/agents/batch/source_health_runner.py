"""소스 헬스 점검 배치 러너 (PLAN_46 Phase 6.2b).

`CheckSourceHealthUseCase`는 "무엇이 멈췄나"만 결정론으로 판정한다. 알림 발화는
바깥의 몫이라고 유스케이스 docstring이 명시한다 — 그 바깥이 여기다.

## 빈 소스 목록을 거절하는 이유

`check(...)`에 빈 목록을 주면 빈 목록이 돌아온다. 그 값은 "위반 없음"과 **글자 그대로
같다**. 소스 등록을 깜빡한 배치가 매일 "이상 없음"을 보고하게 되고, 아무도 감시되지
않는 상태가 GREEN으로 읽힌다. 이 레포에서 반복해 막아온 부류(조용한 낙하)라
여기서 fail-fast 한다.
"""

from __future__ import annotations

from collections.abc import Sequence

from src.application.agents.use_cases.check_source_health import CheckSourceHealthUseCase


def check_source_health(
    use_case: CheckSourceHealthUseCase, source_ids: Sequence[str]
) -> tuple[str, ...]:
    """SLO를 위반한 소스 id. 순서는 입력 순서를 따른다(결정론).

    Raises:
        ValueError: 소스 목록이 비었을 때. 빈 결과가 "이상 없음"으로 오독되는 것을 막는다.
    """
    if not source_ids:
        msg = (
            "점검할 소스가 하나도 등록되지 않았습니다. 빈 목록은 '위반 없음'과 구별되지 "
            "않아 감시 공백이 GREEN으로 읽힙니다 — 소스 레지스트리를 확인하십시오."
        )
        raise ValueError(msg)
    return tuple(use_case.check(list(source_ids)))
