"""P71-F060/F061: 0353번 이후 마이그레이션이 만드는 표는 분류를 받거나 면제 사유를 적는다.

R4에서 표 네 개가 반환·파기 분류 없이 들어간 일이 있었다(0349~0351, 0352에서 메움).
표마다 센서를 쓰는 방식은 쓰는 것을 잊으면 발화하지 않는다.
이 센서는 표를 만드는 쪽에서 막는다. 0352까지 만든 표 중 분류가 없는 표는 대상이 아니며,
그 분류는 별도 감사 과제다.

면제는 이유를 적어야 한다. 사유 없는 면제, 이미 분류된 표의 면제,
존재하지 않는 표의 면제는 모두 실패다.
"""

from __future__ import annotations

import re
from pathlib import Path

from src.domain.services.governance import ALLOWED_MANIFEST_KINDS
from src.infrastructure.governance import return_artifact, store

_MIGRATIONS = Path(__file__).resolve().parents[2] / "src/infrastructure/persistence/migrations"
_FIRST_CHECKED = 353
_CREATE = re.compile(r"CREATE TABLE (?:IF NOT EXISTS )?(?:public\.)?(\w+)\s*\(")

#: 표 이름 -> 면제 사유. 사유는 반환·파기 대상이 아닌 이유를 구체적으로 적는다.
_EXEMPT: dict[str, str] = {
    "store_workflow_worker_health": (
        "매장과 업무 범위별 worker의 현재 heartbeat와 상태만 갱신하는 표입니다. "
        "업무 원문·대화·실행 결과를 보관하지 않습니다. "
        "복원 시 다시 생성하므로 반환 대상에서 제외합니다."
    ),
}


def _created_since(number: int) -> dict[str, str]:
    found: dict[str, str] = {}
    for path in sorted(_MIGRATIONS.glob("[0-9][0-9][0-9][0-9]_*.sql")):
        if int(path.name[:4]) < number:
            continue
        for table in _CREATE.findall(path.read_text(encoding="utf-8")):
            found[table] = path.name
    return found


def _governed(table: str) -> bool:
    if table in ALLOWED_MANIFEST_KINDS:
        return True
    # 한 종류가 여러 표를 읽는 경우(예: 매출 파일 배치와 행)는 반환 원천 표로 안다.
    sources = {s.table for group in return_artifact.RETURN_SOURCES.values() for s in group}
    return table in sources or table in {entry[1] for entry in store._PURGE_QUERY_BY_KIND.values()}


def test_the_scan_sees_tables_when_started_early_enough() -> None:
    """양성 대조. 0351이 만든 표를 찾지 못하면 아래 검사는 공허하다."""
    assert "attendance_manual_entries" in _created_since(351)
    assert _created_since(351)["attendance_manual_entries"].startswith("0351")


def test_every_new_table_is_governed_or_exempt_with_a_reason() -> None:
    ungoverned = {
        table: name
        for table, name in _created_since(_FIRST_CHECKED).items()
        if not _governed(table) and table not in _EXEMPT
    }
    assert not ungoverned, (
        "새 표가 반환·파기 분류를 받지 못했다. governance.py, store.py, return_artifact.py에 "
        f"종류를 등재하거나 이 파일의 _EXEMPT에 사유를 적는다: {ungoverned}"
    )


def test_exemptions_carry_a_reason_and_name_a_real_unclassified_table() -> None:
    created = _created_since(_FIRST_CHECKED)
    for table, reason in _EXEMPT.items():
        assert len(reason.strip()) >= 10, f"{table}: 면제 사유가 비었다"
        assert table in created, f"{table}: 0353번 이후 마이그레이션에 없는 표다"
        assert not _governed(table), f"{table}: 이미 분류된 표라 면제가 필요 없다"
