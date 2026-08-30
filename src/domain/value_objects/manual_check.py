"""점검 사진(`manual_checks`)의 제출 상태와 판정 — PLAN_57 Phase 2.

## 🔴 왜 판정이 별도 개념인가

`manual_checks` 는 감사 대상 증빙이라 **append-only** 다
(`application/use_cases/receive_manual_photo.py` 가 그 계약을 적어 뒀다).
그런데 판정(통과·재확인·미이행)은 나중에, 다른 사람이, 여러 번 붙을 수 있다.
증빙 행을 UPDATE 해서 판정을 적으면 그 계약이 깨지고 *"원래 무엇이 제출됐나"* 가 사라진다.

⇒ 증빙은 그대로 두고 **판정을 append-only 로그로 쌓는다**. 이 모듈은 그 로그의
   *어휘*와 *전이 규칙*을 소유한다 — 저장은 infrastructure, 판단은 여기다.

## 🔒 어휘를 여기서 못박는 이유

화면(`web/lib/ops-deep.ts`의 `CHECK_JUDGMENT_LABEL`)이 이 셋을 번역한다. 어휘가 갈리면
화면은 **오류가 아니라 `확인 필요`** 로 조용히 떨어진다 — 실제로 그 결함을 겪었다
(파서가 라벨을 넣고 소비자가 코드를 기대했다). 그러니 모르는 값은 **거부**한다.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType

from src.domain.errors import IllegalTransition, InvalidValue


class ManualCheckStatus(StrEnum):
    """제출 자체의 상태. 판정이 붙기 전의 출발점."""

    RECEIVED = "received"


class ManualCheckJudgment(StrEnum):
    """사람이 내리는 판정 셋.

    🔒 `INVALID` 는 *"판단 불가"* 가 아니라 **"다시 보라"** 다 — 통과로 접지 않는 것이
       요점이므로 여기서 다시 움직일 수 있어야 한다(전이표 참조).
    """

    PASS = "PASS"
    INVALID = "INVALID"
    FAIL = "FAIL"


#: 어디서 어디로 갈 수 있는가.
#:
#: 🥇 **표를 손으로 나열하지 않는다.** 판정이 하나 늘면 `received` 행과 `INVALID` 행이
#:    자동으로 그것을 포함한다. 이 레포는 손으로 적은 상태 목록에 **존재하지 않는 값**이
#:    들어 있고 진짜 값 다섯이 빠져 있던 것을 겪었다([[sync-list-cannot-count-itself]]).
#:
#: 🔒 종착 판정(`PASS`·`FAIL`)도 **키로는 존재한다** — 키가 없으면 *"모르는 상태"* 와
#:    *"더 갈 곳이 없는 상태"* 가 같은 모양이 되어 오류 메시지가 원인을 못 가린다.
MANUAL_CHECK_JUDGMENT_TRANSITIONS: Mapping[str, frozenset[ManualCheckJudgment]] = MappingProxyType(
    {
        ManualCheckStatus.RECEIVED.value: frozenset(ManualCheckJudgment),
        # 재확인은 다시 본다 — 자기 자신으로는 가지 않는다(같은 사실을 두 줄로 적지 않는다).
        ManualCheckJudgment.INVALID.value: frozenset(
            {ManualCheckJudgment.PASS, ManualCheckJudgment.FAIL}
        ),
        ManualCheckJudgment.PASS.value: frozenset(),
        ManualCheckJudgment.FAIL.value: frozenset(),
    }
)


def coerce_manual_check_judgment(value: str) -> ManualCheckJudgment:
    """문자열 → 판정. 모르는 값은 **거부한다**(통과로 접지 않는다).

    ⚠️ 공백을 다듬지 않는다. `"received "` 같은 값이 흘러들어 오는 것은 상류의 결함이고,
       여기서 조용히 고쳐 주면 그 결함이 이 경계에서 사라져 영영 안 보인다.
    """
    try:
        return ManualCheckJudgment(value)
    except ValueError as exc:
        allowed = ", ".join(item.value for item in ManualCheckJudgment)
        raise InvalidValue(f"모르는 점검 판정: {value!r} (허용: {allowed})") from exc


def judge_manual_check(current: str, judgment: str) -> ManualCheckJudgment:
    """`current` 상태의 점검에 `judgment` 를 붙일 수 있는지 판단하고, 판정을 돌려준다.

    🔒 되돌림 금지 — 이미 `PASS`/`FAIL` 로 끝난 증빙은 다시 흔들지 않는다. 같은 값으로
       다시 찍는 것도 막는다: 허용하면 판정 로그가 같은 사실을 여러 줄로 말하게 되고,
       *"몇 번 판정했나"* 가 화면에 새어 나온다.
    """
    target = coerce_manual_check_judgment(judgment)
    allowed = MANUAL_CHECK_JUDGMENT_TRANSITIONS.get(current)
    if allowed is None:
        # 🔒 **어휘 오류**다 — 모르는 상태에서 출발했다는 것은 상류가 깨졌다는 뜻이다.
        known = ", ".join(sorted(MANUAL_CHECK_JUDGMENT_TRANSITIONS))
        raise InvalidValue(f"모르는 점검 상태: {current!r} (허용: {known})")
    if target not in allowed:
        # 🔒 **전이 오류**다 — 값은 알지만 지금 거기로 갈 수 없다. 둘을 같은 예외로
        #    뭉치면 호출자가 *"오타"* 와 *"이미 판정이 끝났다"* 를 구별해 안내할 수 없다.
        raise IllegalTransition(
            f"{current!r} 에서 {target.value!r} 로 갈 수 없다 "
            f"(가능: {sorted(item.value for item in allowed) or '없음 — 이미 판정이 끝났다'})"
        )
    return target


def available_manual_check_judgments(current: str) -> tuple[str, ...]:
    """`current` 상태에서 **지금 붙일 수 있는** 판정. 모르는 상태면 빈 튜플.

    🔒 화면이 이것을 짐작하면 안 된다. 이 레포는 *"모든 동의에 철회 버튼을 달았는데
       백엔드는 본인만 허용해 100% 실패하는 버튼"* 을 이미 겪었다
       ([[ui-capability-vs-backend-authority]]). 그래서 봉투가 이 목록을 실어 보내고
       화면은 **받은 것만** 그린다.

    ⚠️ 모르는 상태에 예외를 던지지 않는다 — 이 함수는 *"무엇을 그릴까"* 에 답하는
       자리이고, 그릴 것이 없다는 답이 정상이다. 거부는 실제로 판정할 때 한다.
    """
    return tuple(
        judgment.value
        for judgment in ManualCheckJudgment
        if judgment in MANUAL_CHECK_JUDGMENT_TRANSITIONS.get(current, frozenset())
    )
