"""테스트 격리 목록이 **실제 스키마를 빠짐없이 덮는가** — PLAN_57 Phase 2 가는 길에 발견.

## 🔴 무엇이 위험한가

`test/conftest.py` 의 `_DB_TABLES` 는 매 테스트 전에 *더럽혀진 표만* 찾아 비운다.
그 목록에 없는 표는 **비워지지 않는다** — 그리고 그 실패는 이 표를 쓴 테스트가 아니라
**나중에 도는 무관한 테스트**에서 나타난다. `conftest.py` 머리말이 그 그림을 이렇게 적어 뒀다:

    .EFEFF.....FFFEEEFEEFEFEFE.....FFFFFFFF...F.F.....E....  [ 14%]

⇒ **코드 결함과 구별되지 않는다.**

## 🥇 목록을 사람이 세지 않는다

새 표를 만들 때 `_DB_TABLES` 에 한 줄 더하는 것은 **잊기 쉽고, 잊어도 그 순간에는
아무 일도 일어나지 않는다.** 이 레포는 손으로 적은 목록이 조용히 낡는 것을 이미 여러 번
겪었다([[sync-list-cannot-count-itself]] · [[register-gaps-as-sensors]]).

그래서 **카탈로그에서 읽어 대조**한다. 목록은 코드 안에 있고 진실은 DB 안에 있으니,
둘을 맞대는 것이 유일하게 믿을 수 있는 검사다.

⚠️ 이 파일을 만들게 된 계기: `manual_check_judgments` 를 추가하면서 목록에 넣는 것을
   **하마터면 잊을 뻔했다.** 잊었으면 판정 행이 다음 테스트로 새고, 그 실패는
   판정과 무관한 어딘가에서 났을 것이다.
"""

from __future__ import annotations

from typing import Any

import pytest

from test.conftest import _DB_TABLES

pytestmark = pytest.mark.integration

#: 격리에서 **일부러** 빼는 표. 비우면 안 되는 것만 등재한다.
#:
#: 🔒 목록이 아니라 **이유**를 적는다 — 다음 사람이 *"이건 왜 없지"* 를 여기서 답 받는다.
_INTENTIONALLY_NOT_TRUNCATED: dict[str, str] = {
    # 마이그레이션 러너가 자기 상태를 적는 표가 있다면 여기에 온다. 지금은 없다.
}


def _real_tables(pg_admin: Any) -> set[str]:
    rows = pg_admin.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname='public' "
        # LightRAG 는 라이브러리가 **런타임에** 만든다 — 실 인입을 돌린 기계에만 있어서
        # 목록에 넣으면 CI 와 로컬이 갈린다([[ambient-state-makes-local-green-lie]]).
        "AND tablename NOT LIKE 'lightrag[_]%'"
    ).fetchall()
    return {row["tablename"] for row in rows}


def test_every_table_is_either_isolated_or_explicitly_exempt(pg_admin: Any) -> None:
    real = _real_tables(pg_admin)
    # 🥇 양성 대조 — 카탈로그가 비면 아래 차집합은 전부 공허하다.
    assert len(real) > 50, f"스키마에서 표를 {len(real)}개밖에 못 찾았다 — 질의가 빗나갔다"

    missing = real - set(_DB_TABLES) - set(_INTENTIONALLY_NOT_TRUNCATED)
    assert missing == set(), (
        f"테스트 격리 목록에 없는 표: {sorted(missing)}\n"
        "  → `test/conftest.py` 의 `_DB_TABLES` 에 더하거나, 비우면 안 되는 표라면\n"
        "     `_INTENTIONALLY_NOT_TRUNCATED` 에 **이유와 함께** 등재하라.\n"
        "  ⚠️ 빠뜨리면 그 표의 행이 다음 테스트로 새고, 실패는 무관한 곳에서 난다."
    )


def test_the_isolation_list_has_no_ghosts(pg_admin: Any) -> None:
    """🔒 **반대 방향도 고정한다.** 이름만 남고 표가 사라지면 그 항목은 영원히 0건을
    비우면서 목록을 길어 보이게 한다 — 리셋의 열린-상태 목록에 있던 `leased` 가 정확히
    그 모양이었다([[sync-list-cannot-count-itself]] 두 번째 얼굴).
    """
    ghosts = set(_DB_TABLES) - _real_tables(pg_admin)
    assert ghosts == set(), (
        f"`_DB_TABLES` 에만 있고 스키마에는 없는 이름: {sorted(ghosts)} — 지워라."
    )
