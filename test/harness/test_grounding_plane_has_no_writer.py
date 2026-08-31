"""PLAN_61 Phase 5.16 Exit — 근거 평면에 **쓰는 쪽이 없다**는 것을 센서로 등재한다.

## 🔴 읽는 쪽만 만들고 쓰는 쪽을 안 만드는 것이 이 레포의 반복 실수다

그때마다 화면은 *"아직 없습니다"* 를 그리고, 그것이 **정상 저하처럼 보인다.**
`[[readers-without-a-writer]]` 는 인가 근거 행에서 그 일이 실제로 일어난 기록이고
(production writer 0건, reader 16곳), `[[zero-firings-looks-like-idle]]` 는 같은 모양이
주기 Job 에서 반복된 기록이다.

## 실측 (2026-08-31, Phase 5 종료 시점)

    work_item_groundings 에 INSERT 하는 production 코드: **0건**

⇒ 이 평면은 **비어 있다.** `judge_against_standard` 는 그 상태를 M0 으로 다루므로 제품이
죽지는 않는다 — 관측만 기록하고 판정하지 않는다. 그것이 설계다.

## 🥇 산문 대신 단언으로 적는 이유

계획서 §10 에 *"쓰는 쪽은 Phase 6"* 이라고만 적으면, Phase 6 이 끝나도 아무도 이 문장을
지우지 않고 다음 사람은 그것을 **현재 상태**로 읽는다. 이 센서는 **양방향으로** 말한다:

  · 0건인 채로 남으면 → *"아직 Phase 6 이 안 왔다"*
  · writer 가 생기면  → **빨개진다** → *"이 파일을 지워라. 그것이 진척의 기록이다"*
"""

from __future__ import annotations

import re
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
_TABLE = "work_item_groundings"
#: 🔒 조립된 SQL 은 grep 이 못 본다([[assembled-paths-erase-the-caller]]). 그래서 표 이름을
#: 언급하는 **모든** 모듈을 세고, 그중 쓰기 동사가 같이 있는 것을 고른다 — 넓게 잡는다.
_WRITE = re.compile(r"\b(INSERT\s+INTO|UPDATE|COPY)\b", re.IGNORECASE)


def _modules_mentioning_the_table() -> dict[str, str]:
    out: dict[str, str] = {}
    for path in _SRC.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if _TABLE in text:
            out[path.relative_to(_SRC.parent).as_posix()] = text
    return out


def test_the_grounding_plane_still_has_no_production_writer() -> None:
    """🔴 **0건이면 평면이 비어 있다.** Phase 6 이 그것을 채운다.

    빨개지면 좋은 일이다 — 쓰는 쪽이 생겼다는 뜻이므로 이 파일을 지우고 대신 그 writer 를
    검증하는 테스트를 만들어라.
    """
    writers = sorted(
        module for module, text in _modules_mentioning_the_table().items() if _WRITE.search(text)
    )

    assert not writers, (
        f"🎉 `{_TABLE}` 에 쓰는 production 코드가 생겼다:\n  "
        + "\n  ".join(writers)
        + f"\n→ 이 센서 파일(`{Path(__file__).name}`)을 **지우고**, 그 writer 가 무엇을 심는지"
        "\n   검증하는 테스트로 대체하라. 특히 `confirmed` 행은 M2 = **차단 권한**이므로"
        "\n   누가 언제 눌렀는지가 실물과 맞는지 재야 한다."
    )


def test_the_reader_side_does_exist() -> None:
    """🥇 **양성 대조.** 위 0건이 *"이 평면 자체가 없다"* 로 통과하는 것을 막는다.

    읽는 쪽(포트·검증기·use case)은 실재해야 한다 — 그래야 *"writer 만 없다"* 가 성립한다.
    """
    from src.domain.interfaces.ports import GroundingRepositoryPort
    from src.domain.services.grounding_scope import verify_groundings

    assert hasattr(GroundingRepositoryPort, "admitted_for")
    assert callable(verify_groundings)

    migration = _SRC / "infrastructure/persistence/migrations/0101_groundings.sql"
    assert migration.exists(), "표를 만드는 마이그레이션이 없다 — 평면이 아예 없는 것이다"
    assert _TABLE in migration.read_text(encoding="utf-8")
