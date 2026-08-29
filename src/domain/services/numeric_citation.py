"""모델이 쓴 문장의 **모든 숫자가 계산된 값인지** 확인한다 (PLAN_60 P5.1 · PLAN_58 3.5).

## 🔴 왜 이것이 봉인 해제의 전제인가

그전까지 답변 문장은 계산된 값 위의 f-string 이었고, 그래서 *"근거 없는 숫자"* 가
**구조적으로** 불가능했다 — 프롬프트가 아니라 구조가 막았다. 모델이 문장을 쓰기
시작하면 그 보장이 사라진다. 이 모듈이 그 자리를 대신한다:

> 모델이 만든 문장에 **우리가 계산하지 않은 숫자가 하나라도** 있으면 그 문장을 버린다.

🔒 **fail-closed 다.** 판정이 애매하면 거절하고 결정론적 문장으로 되돌아간다 —
   잘못 통과시키면 점주가 지어낸 숫자를 **우리 계산으로 읽는다**. 반대 방향의 실패는
   문장이 딱딱해지는 것뿐이다. 두 대가는 비교 대상이 아니다.

## ⚠️ 반올림도 인용이 아니다

`23.4%` 를 `23%` 로 줄이는 것은 친절해 보이지만, 그 순간 화면의 숫자와 대화의 숫자가
갈린다. 점주가 둘을 나란히 볼 때만 드러나는 종류의 불일치라 더 나쁘다. 그래서
**표기 정규화는 하되**(`1,234` = `1234`, `23.0` = `23`) **값은 바꾸지 않는다.**

## 🔒 무엇을 숫자로 보지 않는가

날짜·시각처럼 문장에 자연스럽게 섞이는 것도 전부 숫자로 센다. 예외를 만들면 그 예외가
정확히 지어내기 좋은 자리가 된다 — `8월 29일` 을 허용하면 `8월 30일` 도 통과한다.
대신 **허용 집합을 넓게 만든다**: 결정론적 문장과 근거표에 실제로 실린 값 전부.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - 타입 전용
    from src.domain.entities.assistant import QueryAnswer

__all__ = ["cited_numbers", "numbers_in", "uncited_numbers"]

#: 천단위 쉼표와 소수점을 포함한 숫자 하나. 부호는 보지 않는다 — `-` 는 문장 부호로도
#: 쓰이고, 값의 크기가 인용됐는지가 관심사다.
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _normalize(token: str) -> str:
    """표기 차이를 지운다 — **값은 지우지 않는다**.

    `1,234` → `1234` · `23.0` → `23` · `23.40` → `23.4` · `08` → `8`

    🔴 **앞자리 0 을 안 지우면 날짜가 자기 자신과 안 맞는다**(실측). 근거 요약은
       `2026-08-29` 인데 문장은 `8월 29일` 이라, `08` 과 `8` 이 다른 값이 되어 **옳은
       인용이 지어낸 숫자로 판정**됐다. 검증기가 틀린 쪽으로 엄격하면 기능이 영영 안 뜨고,
       그 증상은 *"모델이 답을 안 쓴다"* 라 원인을 못 짚는다.
    """
    value = token.replace(",", "")
    if "." in value:
        value = value.rstrip("0").rstrip(".")
    integer, _, fraction = value.partition(".")
    integer = integer.lstrip("0") or "0"
    return f"{integer}.{fraction}" if fraction else integer


def numbers_in(text: str) -> tuple[str, ...]:
    """문장에 등장하는 숫자를 **정규화해서** 순서대로."""
    return tuple(_normalize(match.group()) for match in _NUMBER.finditer(text))


def cited_numbers(answer: QueryAnswer) -> frozenset[str]:
    """이 답이 **실제로 계산한** 숫자 전부.

    결정론적 문장과 근거(요약·계산식·표의 모든 칸)에서 모은다. 🔒 표까지 세는 것이
    중요하다 — 점주에게 보여 주는 근거표의 값은 이미 화면에 있고, 모델이 그것을
    문장으로 옮기는 것은 인용이지 창작이 아니다.
    """
    parts: list[str] = [answer.text]
    evidence = answer.evidence
    if evidence is not None:
        parts.append(evidence.summary)
        if evidence.method:
            parts.append(evidence.method)
        for link in evidence.links:
            parts.append(link.label)
        table = evidence.table
        if table is not None:
            parts.extend(column.label for column in table.columns)
            for row in table.rows:
                parts.extend(row)
    return frozenset(number for part in parts for number in numbers_in(part))


def uncited_numbers(text: str, allowed: frozenset[str]) -> tuple[str, ...]:
    """`text` 안에서 **계산되지 않은** 숫자들. 비어 있으면 전부 인용이다.

    ⚠️ 중복은 접는다 — 같은 지어낸 숫자를 두 번 썼다는 사실은 판정을 바꾸지 않는다.
    """
    seen: list[str] = []
    for number in numbers_in(text):
        if number not in allowed and number not in seen:
            seen.append(number)
    return tuple(seen)
