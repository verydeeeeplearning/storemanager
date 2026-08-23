"""재배정 대상 id 의 **출처** (PLAN_54 C5 Phase 3).

## 🔴 내가 만들 뻔한 버그 (2026-08-23)

점검 항목을 다른 사람에게 넘기는 화면을 만들면서, 대상을 **구성원 명부**
(`/api/members`, C4 Phase 6)에서 고르게 하려고 했다. 그런데 두 값은 서로 다르다:

  · 명부의 `id`      = `tenant_memberships.id` — **멤버십 행 id**
  · 항목의 `assigneeId` = `staff.staff_id` = 인증 주체 id

그대로 뒀으면 두 가지가 **조용히** 틀렸을 것이다:

  1. 담당자 이름 대조(`members.find(m => m.id === item.assigneeId)`)가 영원히 빗나가
     모든 항목이 "담당 배정됨" 으로만 보인다 — 오류는 나지 않는다.
  2. 재배정이 **존재하지 않는 담당자**를 심는다. 백엔드는 문자열을 받으므로 통과하고,
     그 항목은 그 뒤로 아무의 목록에도 나타나지 않는다.

## 🔒 그리고 고치는 방향이 privacy 단언과 부딪힌다

명부에 actor id 를 실으면 맞출 수는 있다. 그러나 C4 Phase 6 이
*"응답에 인증 `actor_id` 를 싣지 않는다"* 를 단언으로 고정해 뒀다 — 명부가 계정 식별자
목록이 되는 것을 막으려는 것이다. 화면 하나 편하자고 그 경계를 내가 무르면 안 된다.

⇒ 그래서 재배정 대상은 **이 점검에 이미 배정된 사람들**로 좁혔다. 그 id 는 세션 응답이
   이미 싣고 있으므로 새 노출이 없다. 대신 *점검 밖 직원에게는 넘길 수 없다* 는 공백이
   생겼고, 화면이 그것을 직접 말한다.

이 파일은 그 결정이 **조용히 뒤집히지 않게** 한다.
"""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_SCREEN = _ROOT / "web" / "components" / "InspectionSession.tsx"
_CONTROL_PLANE = _ROOT / "src" / "infrastructure" / "api" / "control_plane.py"

_LINE_COMMENT = re.compile(r"//[^\n]*")
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)


def _code(path: Path) -> str:
    """주석을 걷어낸 본문.

    🔴 처음엔 원문 그대로 검사했다가 **내 설명문에 걸려 빨개졌다** — 이 화면의 주석이
       `/api/members` 를 인용하며 *"그렇게 하려다 버그를 발견했다"* 고 적고 있기
       때문이다. 설명은 대상 안에 산다. 문자열 센서는 주석을 먼저 걷어내야 한다
       ([[grep-shaped-conclusions]] 다섯 번째 형태).
    """

    return _LINE_COMMENT.sub("", _BLOCK_COMMENT.sub("", path.read_text(encoding="utf-8")))


def test_the_reassign_screen_does_not_take_ids_from_the_roster() -> None:
    """🔴 명부 id 와 담당자 id 는 다른 값이다 — 섞으면 조용히 틀린다."""

    source = _code(_SCREEN)

    # 🔒 양성 대조 — 주석 제거가 본문까지 지우지 않았다.
    assert "InspectionSession" in source, "주석 제거가 본문을 삼켰다"

    assert "/api/members" not in source, (
        "재배정 화면이 명부를 다시 부른다. 명부의 `id` 는 멤버십 행 id 이고 담당자 id 는 "
        "인증 주체 id 다 — 섞으면 이름 대조가 빗나가고 없는 담당자가 심긴다. 정말로 "
        "명부에서 고르려면 먼저 명부가 담당자 id 를 싣도록 계약을 넓혀야 하고, 그것은 "
        "C4 Phase 6 의 privacy 단언을 다시 여는 결정이다."
    )
    # 🔒 양성 대조 — 화면이 실제로 재배정을 하고 있다. 위 단언이 "재배정 기능이 사라져서"
    #    통과하는 것이 아님을 보인다.
    assert "reassign" in source, "재배정 자체가 사라졌다 — 위 단언이 공허해졌다"


def test_the_roster_still_refuses_to_ship_actor_ids() -> None:
    """🔒 위 우회를 **성립하게 하는 전제**를 함께 고정한다.

    명부가 actor id 를 싣기 시작하면 위 제약의 근거가 사라진다. 그때는 이 검사가 빨개져서
    *"이제 명부에서 골라도 되는가"* 를 의식적으로 정하게 만든다.
    """

    source = _CONTROL_PLANE.read_text(encoding="utf-8")
    body = source[
        source.index("def list_members") : source.index("def create_control_plane_router")
    ]

    returned_keys = set(re.findall(r'^\s*"([a-z_]+)":', body, re.M))

    assert returned_keys, "명부 응답 필드 추출이 죽었다 — 센서가 대상을 잃었다"
    assert "user_id" not in returned_keys, (
        f"명부가 인증 주체 id 를 싣기 시작했다: {sorted(returned_keys)}. 그러면 재배정을 "
        f"명부에서 고를 수 있게 되지만, 명부가 계정 식별자 목록이 된다는 뜻이기도 하다 — "
        f"둘 다 의식하고 정해라."
    )


def test_the_screen_says_what_it_cannot_do() -> None:
    """⬜ **등재된 공백** — 못 하는 일을 화면이 말한다.

    점검 밖 직원에게 넘기는 기능은 없다. 화면에 그 문장이 없으면 점주는 선택지가 왜 적은지
    모른 채 찾아 헤맨다([[ui-capability-vs-backend-authority]] 의 반대 방향 실수).
    """

    source = _code(_SCREEN)

    assert "다른 직원에게 넘기는" in source, (
        "재배정 범위가 좁다는 사실을 화면이 더 이상 말하지 않는다. 범위를 넓혔다면 이 검사를 "
        "지우고, 그대로라면 문구를 되살려라."
    )
