"""런타임 장애 신호를 방출한다 (PLAN_62 Phase 4 · `.infra` W0~W4).

## 🔴 이름을 **한 곳**에서 정한다

로그 기반 지표는 문자열로 로그를 거른다. 그 문자열이 방출하는 쪽과 거르는 쪽 두 곳에
손으로 적혀 있으면, 한쪽만 바뀌는 순간 지표가 **0을 보고한다.** 그리고 0은 이 배치에서
정상값이라 아무 신호도 나지 않는다([[zero-firings-looks-like-idle]]).

🔒 그래서 이벤트 이름은 아래 상수가 정본이고, Terraform 의 필터가 그것과 같은지는
`test/unit/deploy/test_observability_filters_match_emitters.py` 가 양방향으로 강제한다.

## 🔴 성공 신호가 여기 있는 이유

계획서의 성공 기준은 *"`/tick` 이 멈추면 15분 안에 Issue"* 다. 그런데 **멈춘 tick 은 아무
로그도 내지 않는다.** 실패를 세는 지표는 정의상 그것을 못 잡는다: 발화 0건과 한가함이
같은 그림이기 때문이다.

🥇 그래서 성공 회차마다 `tick_completed` 를 남기고, 알림은 그 지표의 **부재**에 건다.
이름 하나를 더 두는 대신, 신호 어휘가 한 파일에 모여 있어야 Terraform 필터와의 대조가
성립한다. 그것이 이 모듈에 성공 신호가 함께 사는 이유다.

## 🔒 방출은 **커밋 뒤**다

DLQ 신호를 트랜잭션 안에서 방출하면, 그 트랜잭션이 롤백될 때 존재하지 않는 DLQ 적재를
보고하게 된다. 반환값은 배달 증거가 아니다([[true-return-value-is-not-delivery]]).
Phase 5 가 이 신호를 GitHub Issue 로 승격시키므로, 재현되지 않는 유령 이슈는 신호가 아예
없는 것보다 나쁘다. 그래서 이 모듈의 함수들은 **쓰기가 확정된 뒤에만** 불린다.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

#: 자율 실행 루프 한 회차가 오류를 안고 끝났다.
TICK_FAILED = "tick_failed"

#: 자율 실행 루프 한 회차가 정상으로 끝났다. 🔒 **부재 알림의 입력**이다.
TICK_COMPLETED = "tick_completed"

#: outbox 항목이 최종 실패로 넘어갔다. 재시도가 남아 있지 않다.
OUTBOX_DEAD_LETTER = "outbox_dead_letter"

#: 발생을 **세는** 지표가 거르는 이벤트.
FAILURE_EVENTS: frozenset[str] = frozenset({TICK_FAILED, OUTBOX_DEAD_LETTER})

#: 부재를 **감시하는** 지표가 거르는 이벤트.
HEARTBEAT_EVENTS: frozenset[str] = frozenset({TICK_COMPLETED})

#: 지표가 거르는 이벤트 전체. Terraform 필터와 대조하는 정본이다.
RUNTIME_EVENTS: frozenset[str] = FAILURE_EVENTS | HEARTBEAT_EVENTS


def emit_tick_failure(
    logger: logging.Logger,
    *,
    errors: Sequence[object],
    driver_kind: str | None = None,
) -> None:
    """자율 루프 회차 실패를 남긴다.

    ⚠️ 오류 **개수**만 싣는다. 오류 본문에는 테넌트 데이터가 섞일 수 있고, 이 로그는
    Phase 5 에서 레포 밖으로 나간다. 본문이 필요하면 트레이스에서 본다.
    """
    logger.error(
        "tick finished with errors count=%d",
        len(errors),
        extra={
            "event": TICK_FAILED,
            "status": "error",
            "attempt": len(errors),
            **({"capability": driver_kind} if driver_kind else {}),
        },
    )


def emit_tick_completed(
    logger: logging.Logger,
    *,
    driver_kind: str | None = None,
) -> None:
    """자율 루프 회차 성공을 남긴다.

    🔴 **이 줄이 없으면 멈춘 tick 을 감지할 수 없다.** 부재 알림은 감시할 신호가 있어야
    성립한다. 성공 회차가 조용하면 "정상"과 "죽음"이 같은 그림이 된다.

    ⚠️ 매분 한 줄이다. `LOG_LEVEL=INFO` 기준으로 하루 1,440줄이고, 그것이 부재 감지의
    비용이다.
    """
    logger.info(
        "tick completed",
        extra={
            "event": TICK_COMPLETED,
            "status": "ok",
            **({"capability": driver_kind} if driver_kind else {}),
        },
    )


def emit_outbox_dead_letter(
    logger: logging.Logger,
    *,
    tenant_id: str,
    reason: str,
) -> None:
    """outbox 항목의 최종 실패를 남긴다.

    🔒 **커밋 뒤에만 부른다.** 호출자가 쓰기 성공을 확인한 다음에 부른다.

    ⚠️ `reason` 은 우리가 정한 짧은 코드다. 예외 메시지를 그대로 넣지 않는다.
    """
    logger.error(
        "outbox entry moved to dead letter reason=%s",
        reason,
        extra={
            "event": OUTBOX_DEAD_LETTER,
            "tenant_id": tenant_id,
            "status": reason,
            "queue": "outbox",
        },
    )
