"""cron 표현식 판정 — 순수 도메인 (PLAN_60 P2.7 · 진단 A4).

## 🔴 이 필드는 저장만 되고 **한 번도 읽힌 적이 없다**

`automation_registry.cron_expr` 는 `NOT NULL`(schedule 일 때)이지만 검사는 *"비어 있지
않다"* 뿐이다(`_validate_shape` · `validate_trigger_spec`). 즉 **`"매일 아침"` 도 저장된다.**
읽는 쪽이 없었으니 그동안은 무해했다 — 자동화 스케줄러가 생기는 지금 그것이 바뀐다
([[readers-without-a-writer]] 의 반대편: 쓰는 쪽만 있고 읽는 쪽이 없던 필드).

## 🔒 왜 라이브러리를 안 쓰나

`croniter` 는 설치돼 있지 않고, 이 판정에 필요한 것은 표준 5필드의 **부분집합**이다
(`*` · `n` · `*/n` · `a-b` · `a,b`). 배포 이미지에 의존을 하나 더하는 대신 40줄을
소유한다 — 대신 **파싱 실패를 조용히 넘기지 않는다**(아래).

⚠️ 지원하지 않는 문법(`L` · `W` · `#` · `@yearly` · 7필드 등)은 **거절**한다.
그것을 *"안 맞음"* 으로 접으면 사용자가 넣은 일정이 영원히 발화하지 않으면서 아무도
말하지 않는다 — 그 침묵이 이 레포가 반복해서 겪은 모양이다.

## 🔒 판정 시각은 **서울**이다

배포 워크플로의 Scheduler 도 `--time-zone "Asia/Seoul"` 이고 제품의 하루도 서울이다.
UTC 로 재면 KST 00~09시에만 하루가 밀려 **낮에 확인하면 영원히 정상**으로 보인다
([[timezone-boundary-defects]]).
"""

from __future__ import annotations

from datetime import datetime

from src.domain.errors import InvalidValue

__all__ = ["CRON_FIELD_RANGES", "cron_matches", "parse_cron"]

#: (필드 이름, 최솟값, 최댓값). 순서가 표준 5필드 순서다.
CRON_FIELD_RANGES: tuple[tuple[str, int, int], ...] = (
    ("minute", 0, 59),
    ("hour", 0, 23),
    ("day_of_month", 1, 31),
    ("month", 1, 12),
    ("day_of_week", 0, 6),  # 0=일요일
)


def _parse_field(spec: str, name: str, low: int, high: int) -> frozenset[int]:
    """한 필드를 허용값 집합으로 바꾼다.

    Raises:
        InvalidValue: 지원하지 않는 문법이거나 범위를 벗어날 때.
    """
    allowed: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            raise InvalidValue(f"cron {name} 필드가 비어 있습니다: {spec!r}")
        step = 1
        if "/" in part:
            part, _, step_text = part.partition("/")
            if not step_text.isdigit() or int(step_text) < 1:
                raise InvalidValue(f"cron {name} 의 step 이 잘못됐습니다: {step_text!r}")
            step = int(step_text)
        if part == "*":
            start, end = low, high
        elif "-" in part:
            start_text, _, end_text = part.partition("-")
            if not (start_text.isdigit() and end_text.isdigit()):
                raise InvalidValue(f"cron {name} 의 범위가 잘못됐습니다: {part!r}")
            start, end = int(start_text), int(end_text)
        elif part.isdigit():
            start = end = int(part)
        else:
            # 🔒 `L`·`W`·`#`·요일 이름 등. **조용히 안 맞음으로 접지 않는다.**
            raise InvalidValue(f"cron {name} 에 지원하지 않는 문법이 있습니다: {part!r}")
        if start > end:
            raise InvalidValue(f"cron {name} 범위가 뒤집혔습니다: {part!r}")
        if start < low or end > high:
            raise InvalidValue(f"cron {name} 이 허용 범위({low}-{high})를 벗어났습니다: {part!r}")
        allowed.update(range(start, end + 1, step))
    return frozenset(allowed)


def parse_cron(expr: str) -> tuple[frozenset[int], ...]:
    """5필드 cron 을 필드별 허용값으로 바꾼다.

    Raises:
        InvalidValue: 필드 수가 5가 아니거나 어느 필드든 파싱할 수 없을 때.
    """
    fields = expr.split()
    if len(fields) != len(CRON_FIELD_RANGES):
        raise InvalidValue(
            f"cron 은 5필드여야 합니다(분 시 일 월 요일): {expr!r} — {len(fields)}필드"
        )
    return tuple(
        _parse_field(field, name, low, high)
        for field, (name, low, high) in zip(fields, CRON_FIELD_RANGES, strict=True)
    )


def cron_matches(expr: str, moment: datetime) -> bool:
    """`moment`(분 단위)가 이 표현식에 걸리는가.

    🔒 **호출자가 시간대를 정한다.** 여기서 변환하지 않는다 — 그러면 이 함수가 *"어느
    시각인가"* 와 *"어느 일정인가"* 두 질문에 함께 답하게 되고, 그 둘이 갈리는 경로에서만
    틀린다([[one-field-two-questions]]).

    ⚠️ 표준 cron 은 일(`day_of_month`)과 요일(`day_of_week`)이 **둘 다 지정되면 OR** 다.
    둘 중 하나가 `*` 면 나머지만 본다. 이 규칙을 모르면 `0 9 1 * 1`(1일 **또는** 월요일)이
    *"1일이면서 월요일"* 로 잘못 읽힌다.
    """
    minutes, hours, days, months, weekdays = parse_cron(expr)
    if moment.minute not in minutes or moment.hour not in hours or moment.month not in months:
        return False

    # `datetime.weekday()` 는 월=0 이고 cron 은 일=0 이다.
    weekday = (moment.weekday() + 1) % 7
    day_restricted = len(days) < 31
    weekday_restricted = len(weekdays) < 7
    if day_restricted and weekday_restricted:
        return moment.day in days or weekday in weekdays
    if day_restricted:
        return moment.day in days
    if weekday_restricted:
        return weekday in weekdays
    return True
