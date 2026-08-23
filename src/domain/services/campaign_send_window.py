"""캠페인 **발송 가능 시간대** 단일 출처 (PLAN_54 C7 Phase 6 · PLAN_14 guardrail).

## 🔴 무엇이 있었나 (실측 2026-08-23)

같은 규칙이 **두 곳에 따로** 있었다:

- 쓰기(`CampaignPlanBody.preview_is_exact_and_non_dispatching`)는 인라인 리터럴
  `if local_hour < 8 or local_hour >= 21` 로 막았다.
- 읽기(`GRO-03` 기회 조회)는 규칙을 아예 쓰지 않고 **`quiet_hours_blocked=False` 를
  손으로 실었다.** 도메인에 `quiet_hours_blocked` 분기가 있는데도 production 에서는
  **한 번도 발화할 수 없었다.**

이 레포가 이미 적어 둔 교훈 그대로다 — *"옵션 인자를 안 넘기면 '미설정' 이 아니라
**동작**이 된다"*. 여기서 그 동작은 **관대한 쪽**(막지 않음)이었다.

🔒 야간 발송 금지는 PLAN_14 가 명시한 guardrail 이고 정보통신망법이 근거다. 규칙이
   두 벌이면 한쪽만 고쳐질 때 **읽기는 열려 있는데 쓰기만 막히는** 상태가 되고, 화면은
   그 차이를 설명하지 못한다.
"""

from __future__ import annotations

#: 지역 시 기준 **발송 허용** 시간대. 이 밖은 전부 야간(금지)이다.
#:
#: ⚠️ 숫자를 여기 말고 다른 곳에 다시 적지 마라. 두 벌이 되는 순간 읽기와 쓰기가
#:    서로 다른 시간을 막게 된다 — 그 상태를 실제로 겪었다.
CAMPAIGN_SEND_START_HOUR = 8
CAMPAIGN_SEND_END_HOUR = 21

#: 기회 조회가 제안하는 **후보 시간대**. 지금은 정책으로 고정돼 있다.
#:
#: 🔒 문자열이 정본이고 아래 파서가 그것을 읽는다 — 창을 바꾸면 판정이 따라 바뀐다.
#:    예전에는 이 값이 DTO 의 `Literal` 기본값으로만 존재했고, 판정은 그것을 보지 않았다.
CAMPAIGN_CANDIDATE_WINDOW = "14:00-17:00 Asia/Seoul"


def hour_is_quiet(hour: int) -> bool:
    """지역 시 `hour` 가 **야간(발송 금지)** 인가."""

    return not CAMPAIGN_SEND_START_HOUR <= hour < CAMPAIGN_SEND_END_HOUR


def parse_send_window(window: str) -> tuple[int, int, str]:
    """`"HH:MM-HH:MM Zone"` → `(시작 시, 끝 시, 지역명)`.

    🔒 모양이 어긋나면 **예외**다. 조용히 기본값으로 떨어지면 창을 잘못 적은 순간
       판정이 *"막지 않음"* 으로 넘어간다 — 이 파일이 없애려는 바로 그 실패다.
    """

    span, _, zone = window.partition(" ")
    start, _, end = span.partition("-")
    if not zone or not start or not end:
        raise ValueError(f"send window must look like 'HH:MM-HH:MM Zone': {window!r}")
    return (_hour(start, window), _hour(end, window), zone)


def _hour(value: str, window: str) -> int:
    head, _, tail = value.partition(":")
    if not head.isdigit() or not tail.isdigit():
        raise ValueError(f"send window must look like 'HH:MM-HH:MM Zone': {window!r}")
    hour, minute = int(head), int(tail)
    if not 0 <= hour <= 24 or not 0 <= minute < 60:
        raise ValueError(f"send window hour is out of range: {window!r}")
    # 🔒 `14:30` 은 14시대에 **속한다**. 분을 올림하면 허용 경계에서 한 시간이 사라진다.
    return hour


def window_is_quiet_hours_blocked(window: str) -> bool:
    """후보 시간대가 **한 시각이라도** 야간에 걸치면 막힌 것으로 본다.

    🔒 부분적으로 걸치는 창을 통과시키지 않는다. 통과시키면 "허용된 창" 안에서
       금지된 시각으로 발송안이 만들어지고, 그 위반은 쓰기 검증에서야 드러난다 —
       점주가 다 써 놓은 뒤에.
    """

    start, end, _ = parse_send_window(window)
    if start >= end:
        # 자정을 넘는 창은 반드시 야간을 지난다.
        return True
    return any(hour_is_quiet(hour) for hour in range(start, end))


__all__ = [
    "CAMPAIGN_CANDIDATE_WINDOW",
    "CAMPAIGN_SEND_END_HOUR",
    "CAMPAIGN_SEND_START_HOUR",
    "hour_is_quiet",
    "parse_send_window",
    "window_is_quiet_hours_blocked",
]
