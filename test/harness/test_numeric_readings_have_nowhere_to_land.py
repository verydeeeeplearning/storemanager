"""점검 항목의 **수치 기록**을 담을 자리가 없다 — 공백을 센서로 등재한다 (PLAN_61 P6.3).

## 🔴 카탈로그가 요구하는 것과 스키마가 받는 것이 다르다

업종 기본값에 `close_fridge_log`(*"냉장고 온도를 적어 주세요"*, `text` 증빙)를 넣은 이유는
**임계값을 기다리지 않고**(D-3) 기록을 모아 `OBSERVED` 근거를 키우려는 것이었다.

그런데 `operation_item_evidence` 에는 **값 컬럼이 없다.** 증빙 내용은 `evidence_ref` 뒤에
있고 표에는 참조와 `content_sha256` 만 남는다. 즉 직원이 *"3.5"* 라고 적어도 그 숫자는
질의할 수 있는 형태로 **아무 데도 남지 않는다.**

⇒ 6.3 의 첫 `OBSERVED` 는 값이 아니라 **시각**(기한 대비 분)으로 간다. 그것은 제품이
이미 쓰는 계열이라 새 배선이 필요 없다.

## 🥇 왜 산문이 아니라 테스트인가

계획서에 *"값 계열은 나중에"* 라고만 적으면, 자리가 생긴 뒤에도 아무도 그 문장을 지우지
않고 다음 사람은 그것을 **현재 상태**로 읽는다. 이 센서는 양방향으로 말한다:

  · 자리가 없는 채로 남으면 → *"아직 값 계열을 못 쓴다"*
  · 컬럼이 생기면          → **빨개진다** → *"이제 쓸 수 있다. 카탈로그의 기록 항목을
    `OBSERVED` 로 잇고 이 파일을 지워라"*

🔒 그리고 **양성 대조**가 함께 있다 — 시각 계열은 실제로 있어야 한다. 없으면 위 단언이
*"이 표들이 아예 없다"* 로도 통과한다.
"""

from __future__ import annotations

import re
from pathlib import Path

_MIGRATIONS = Path(__file__).resolve().parents[2] / "src/infrastructure/persistence/migrations"
_EVIDENCE = "operation_item_evidence"

#: 숫자를 담을 수 있는 컬럼 타입. 🔒 하나라도 생기면 *"적을 자리"* 가 생긴 것이다.
_NUMERIC = re.compile(r"\b(numeric|double\s+precision|real|integer|bigint|smallint)\b", re.I)

#: 🔴 예외. 이것은 **측정값이 아니라 재배정 세대**다 — 관측 계열로 쓸 수 없다.
_NOT_A_READING = frozenset({"assignment_generation"})


def _all_sql() -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted(_MIGRATIONS.glob("*.sql")))


def _evidence_ddl() -> str:
    """`CREATE TABLE` 본문 + 그 표를 겨냥한 모든 `ALTER TABLE`.

    ⚠️ CREATE 만 보면 뒤의 마이그레이션이 더한 컬럼을 놓친다 — 그러면 자리가 생겨도
    이 센서가 조용하다.
    """
    sql = _all_sql()
    create = re.search(rf"CREATE TABLE {_EVIDENCE}\s*\((.*?)\n\);", sql, re.S)
    assert create, f"{_EVIDENCE} 를 만드는 마이그레이션을 못 찾았다"
    alters = re.findall(rf"ALTER TABLE {_EVIDENCE}\b(.*?);", sql, re.S)
    return create.group(1) + "\n" + "\n".join(alters)


def test_there_is_still_nowhere_to_write_a_numeric_reading() -> None:
    """🔴 컬럼이 생기면 **빨개지는 것이 옳다** — 그때가 값 계열을 잇는 때다."""
    columns = [
        line.strip()
        for line in _evidence_ddl().splitlines()
        if _NUMERIC.search(line) and not line.strip().startswith(("CHECK", "--", "CONSTRAINT"))
    ]
    readings = [c for c in columns if c.split()[0].strip('"') not in _NOT_A_READING]

    assert not readings, (
        f"🎉 `{_EVIDENCE}` 에 숫자를 담을 컬럼이 생겼다:\n  " + "\n  ".join(readings) + "\n"
        "→ 업종 기본값의 *기록* 항목(`close_fridge_log`)을 이 계열에 잇고,\n"
        "   `derive_observed` 에 `ObservedMetric` 을 하나 더한 뒤 이 파일을 지워라."
    )


def test_the_timing_series_the_first_observation_uses_does_exist() -> None:
    """🥇 **양성 대조.** 첫 `OBSERVED` 가 서는 두 컬럼은 실재해야 한다.

    없으면 위 단언이 *"점검 표가 아예 없다"* 로도 통과하고, 그러면 6.3 전체가 허공이다.
    """
    sql = _all_sql()
    items = re.search(r"CREATE TABLE operation_session_items\s*\((.*?)\n\);", sql, re.S)
    sessions = re.search(r"CREATE TABLE operation_sessions\s*\((.*?)\n\);", sql, re.S)

    assert items and sessions
    assert "submitted_at timestamptz" in items.group(1), "항목 제출 시각이 없다"
    assert "due_offset_minutes" in items.group(1), "항목 기한 오프셋이 없다"
    assert "due_at timestamptz NOT NULL" in sessions.group(1), "회차 기한이 없다"


def test_the_catalog_still_asks_for_a_reading() -> None:
    """🔒 카탈로그에서 *기록* 항목이 사라지면 이 공백은 **더는 공백이 아니다.**

    그때는 이 파일이 지켜야 할 것이 없으므로, 그 사실도 함께 알려야 한다.
    """
    from src.infrastructure.catalog.industry_defaults import JsonIndustryDefaults

    recording = [
        item
        for item in JsonIndustryDefaults().load("cafe")
        if "text" in item.allowed_evidence_kinds
    ]

    assert recording, (
        "카탈로그에 `text` 기록을 요구하는 항목이 없다 — 값 계열을 기다릴 이유가 사라졌으니"
        " 이 센서를 지우거나, 항목을 되돌려라."
    )
