"""점검 사진 판정 계약 — PLAN_57 Phase 2.

## 🔴 왜 도메인에 두는가

`manual_checks` 는 **감사 대상 증빙**이다. 그래서 `receive_manual_photo` 가
*"insert만 한다(append-only, 진단 §D-3)"* 라고 못박아 뒀다. 그런데 판정을 붙이려면
어딘가에 상태가 흘러야 한다 — `status` 를 UPDATE 하면 그 계약이 깨진다.

⇒ 판정은 **별도의 append-only 로그**이고, 어느 판정이 어느 판정을 뒤따를 수 있는지는
   **도메인이 소유한다**. 라우트가 그것을 각자 판단하면 두 번째 소비자가 생기는 날
   두 곳이 갈린다([[upsert-tests-half-the-code]]).

## 🔒 무엇이 불변식인가

| 현재 | 갈 수 있는 곳 | 왜 |
|---|---|---|
| `received`(제출됨) | `PASS`·`INVALID`·`FAIL` | 첫 판정 |
| `INVALID`(재확인) | `PASS`·`FAIL` | 재확인의 **요점**이 다시 보는 것이다 |
| `PASS`·`FAIL` | 없음 | **되돌림 금지** — 판정이 끝난 증빙을 다시 흔들지 않는다 |

⚠️ `received` 로 **돌아가는 길은 없다**. 제출은 사실이고 판정은 그 위에 쌓인다.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from src.domain.errors import IllegalTransition, InvalidValue
from src.domain.value_objects.manual_check import (
    MANUAL_CHECK_JUDGMENT_TRANSITIONS,
    ManualCheckJudgment,
    ManualCheckStatus,
    coerce_manual_check_judgment,
    judge_manual_check,
)

_REPO_ROOT = Path(__file__).resolve().parents[3]


def test_a_submitted_check_can_receive_any_first_judgment() -> None:
    for judgment in ManualCheckJudgment:
        assert judge_manual_check(ManualCheckStatus.RECEIVED.value, judgment.value) == judgment


def test_a_recheck_is_the_whole_point_so_invalid_can_still_move() -> None:
    """🔒 `INVALID` 는 *"다시 보라"* 는 뜻이다 — 거기서 못 움직이면 그 말이 거짓이 된다."""
    assert judge_manual_check("INVALID", "PASS") is ManualCheckJudgment.PASS
    assert judge_manual_check("INVALID", "FAIL") is ManualCheckJudgment.FAIL


@pytest.mark.parametrize("settled", ["PASS", "FAIL"])
@pytest.mark.parametrize("target", ["PASS", "INVALID", "FAIL"])
def test_a_settled_judgment_does_not_move_again(settled: str, target: str) -> None:
    """🔒 되돌림 금지. 같은 값으로 다시 찍는 것도 막는다 — 그것이 허용되면 판정 로그가
    같은 사실을 여러 줄로 말하게 되고, *"몇 번 판정했나"* 가 화면에 새어 나온다.

    🥇 **전이 오류**로 터진다(`IllegalTransition`) — 어휘는 옳고 시점이 틀린 것이다.
       `InvalidValue` 로 뭉치면 호출자가 *"오타"* 와 *"이미 끝났다"* 를 구별해 안내할 수 없다.
    """
    with pytest.raises(IllegalTransition):
        judge_manual_check(settled, target)


def test_you_cannot_walk_back_to_submitted() -> None:
    """⚠️ 제출은 사실이다. 판정으로 그것을 지울 수 없다.

    🔒 `received` 는 **판정 어휘가 아니다** — 그래서 전이 이전에 `InvalidValue` 로 걸린다.
    """
    with pytest.raises(InvalidValue):
        judge_manual_check("INVALID", ManualCheckStatus.RECEIVED.value)


@pytest.mark.parametrize("unknown", ["", "pass", "ok", "통과", "PENDING", "received "])
def test_an_unknown_judgment_is_refused_not_coerced(unknown: str) -> None:
    """🔴 모르는 값을 조용히 통과로 접지 않는다.

    화면 쪽에서 이미 같은 결함을 봤다 — 파서가 라벨을 넣고 소비자가 코드를 기대해
    **모든 행이 `확인 필요`** 가 됐다([[empty-table-hides-a-false-green]]).
    어휘가 갈리는 자리는 **거부**가 정답이다.
    """
    with pytest.raises(InvalidValue):
        coerce_manual_check_judgment(unknown)


def test_the_transition_table_is_derived_not_hand_listed() -> None:
    """🥇 표를 손으로 적으면 새 판정이 생길 때 조용히 빠진다.

    이 레포에서 이미 겪었다 — 리셋의 열린-상태 목록에 **존재하지 않는 값**이 있었고
    진짜 상태 다섯이 빠져 있었다([[sync-list-cannot-count-itself]]).
    그래서 여기서는 *"모든 판정이 표의 어딘가에 나온다"* 를 단언한다.
    """
    reachable = {
        value for targets in MANUAL_CHECK_JUDGMENT_TRANSITIONS.values() for value in targets
    }
    assert reachable == set(ManualCheckJudgment)
    # 🥇 양성 대조 — 출발점이 비면 위 단언은 공허하다.
    assert ManualCheckStatus.RECEIVED.value in MANUAL_CHECK_JUDGMENT_TRANSITIONS
    # 🔒 종착 판정은 표에 **키로 존재하되 비어 있다** — 키가 아예 없으면 "모르는 상태"와
    #    "더 갈 곳이 없는 상태"가 같은 모양이 된다.
    assert MANUAL_CHECK_JUDGMENT_TRANSITIONS["PASS"] == frozenset()
    assert MANUAL_CHECK_JUDGMENT_TRANSITIONS["FAIL"] == frozenset()


def test_the_judgment_vocabulary_matches_what_the_screen_renders() -> None:
    """🔒 경계를 넘는 어휘는 **양쪽에 닿는 곳**에서 고정한다.

    화면(`web/lib/ops-deep.ts`)의 `CHECK_JUDGMENT_LABEL` 이 이 셋을 번역한다. 하나가
    늘거나 이름이 바뀌면 화면은 **오류가 아니라 `확인 필요`** 로 조용히 떨어진다 —
    렌더는 성공하고 색도 나오므로 웹 스위트가 그것을 결함으로 세지 않는다
    ([[sensor-cannot-reach-across-the-boundary]]).

    🔴 **처음엔 이 테스트가 파이썬 쪽만 고정했다.** `== {"PASS","INVALID","FAIL"}` 라고
       손으로 적어 두고 *"화면과 맞춘다"* 고 주석을 달았는데, 그 문장은 **TS 파일을 한 번도
       읽지 않았다.** 약속을 적기 전에 **닿는가**를 먼저 물어야 한다. 파이썬은 그 파일을
       읽을 수 있으므로 여기가 양쪽에 닿는 자리다.
    """
    source = (_REPO_ROOT / "web" / "lib" / "ops-deep.ts").read_text(encoding="utf-8")
    block = re.search(r"export const CHECK_JUDGMENT_LABEL = \{(.*?)\} as const;", source, re.DOTALL)
    assert block is not None, "화면의 판정 라벨 표를 못 찾았다 — 이름이 바뀌었나?"
    screen = set(re.findall(r"^\s*([A-Z_]+):", block.group(1), re.MULTILINE))

    # 🥇 양성 대조 — 아무것도 못 골랐으면 아래 비교는 공허하다.
    assert screen, "화면 쪽 판정 어휘를 하나도 못 골랐다 — 정규식이 빗나갔다"
    domain = sorted(judgment.value for judgment in ManualCheckJudgment)
    assert screen == set(domain), (
        f"도메인과 화면의 판정 어휘가 갈렸다 — 도메인 {domain} vs 화면 {sorted(screen)}. "
        "화면은 모르는 값을 `확인 필요` 로 조용히 떨어뜨린다."
    )


def test_an_unknown_starting_state_is_a_vocabulary_error_not_a_transition_error() -> None:
    """🥇 **두 실패를 가른다.** 상류가 모르는 상태를 보낸 것과, 상태는 옳은데 갈 수 없는
    것은 서로 다른 사실이고 사용자에게 하는 말도 다르다."""
    with pytest.raises(InvalidValue):
        judge_manual_check("판정대기", "PASS")
    with pytest.raises(IllegalTransition):
        judge_manual_check("PASS", "FAIL")


def test_no_judgment_can_be_applied_twice_to_one_evidence() -> None:
    """🔒 **웹 화면의 멱등키가 이 사실 위에 서 있다.**

    `web/components/ManualCheckJudge.tsx` 는 판정 멱등키를 `judge-<증빙>-<판정>` 으로
    만든다 — 난수가 아니라 **행동의 이름**이라야 재시도와 두 번째 행동이 구별되기
    때문이다. 그것이 옳으려면 *"한 증빙에 같은 판정이 두 번 붙는 일이 없다"* 가 참이어야
    한다. 지금 전이표에서는 참이다(`received → INVALID → PASS|FAIL` 이 유일한 다단
    경로다).

    ⚠️ 누가 `INVALID → INVALID` 같은 변을 열면 그 전제가 조용히 깨진다. 그때 증상은
       *"두 번째 재확인 버튼을 눌러도 아무 일이 없다"* 이고 — 유니크 제약이 조용히
       먹으므로 — **오류도 안 난다.** 원인이 증상을 전혀 닮지 않는다. 그래서 여기서
       전이 그래프를 실제로 걸어 본다([[sync-list-cannot-count-itself]]).

    🥇 목록을 손으로 적지 않고 **모든 경로를 탐색**한다. 표가 커져도 이 검사는 따라온다.
    """
    start = ManualCheckStatus.RECEIVED.value
    repeats: list[tuple[str, ...]] = []
    frontier: list[tuple[str, tuple[str, ...]]] = [(start, ())]
    seen_paths = 0
    while frontier:
        state, applied = frontier.pop()
        seen_paths += 1
        assert seen_paths < 1000, "전이 그래프에 순환이 있다 — 탐색이 끝나지 않는다"
        for judgment in sorted(MANUAL_CHECK_JUDGMENT_TRANSITIONS.get(state, frozenset())):
            value = judgment.value
            if value in applied:
                repeats.append((*applied, value))
                continue
            frontier.append((value, (*applied, value)))

    # 🥇 양성 대조 — 아무 경로도 안 걸었으면 위 단언은 공허하다. 최소한
    #    `received → INVALID → PASS` 는 걸어야 한다(경로 노드 3개 이상).
    assert seen_paths >= 3, f"전이 그래프를 걷지 못했다 (방문 {seen_paths})"
    assert repeats == [], (
        "같은 판정이 한 증빙에 두 번 붙을 수 있는 경로가 생겼다: "
        + " · ".join(" → ".join(path) for path in repeats)
        + ". `ManualCheckJudge.tsx` 의 멱등키 `judge-<증빙>-<판정>` 이 그 두 번째를 "
        "조용히 삼킨다 — 키를 바꾸거나 전이표를 되돌려라."
    )
