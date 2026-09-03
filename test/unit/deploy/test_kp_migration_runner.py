"""지식 플레인 마이그레이션 러너의 **판단**을 DB 없이 고정한다 (감사 2026-09-03 · §7).

## 🔴 러너가 없던 것이 결함이었다

`kp_migrations/` 4개를 프로덕션에 적용하는 경로가 없었다. 손으로 `psql` 을 치면 어떤
판을 적용했는지 남지 않고, 그 사이 `kp-database-url` 은 AGE 가 없는 Cloud SQL 을 가리키고
있었다. 이 파일은 러너가 **어디에 쓰기 전에 무엇을 거부하는가**를 잰다. 실제 적용은
`storeos-kp-db:local` 컨테이너로 끝까지 돌려 확인했다(2026-09-04 · applied=4 → skipped=4).
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.db import migrate_kp  # noqa: E402


def test_migration_files_are_ordered_and_non_empty() -> None:
    files = migrate_kp.migration_files()
    names = [path.name for path in files]
    assert names == sorted(names), "파일명 순서가 곧 적용 순서다"
    assert names[0].startswith("0001_"), names
    assert len(names) >= 4, f"kp 마이그레이션이 {len(names)}개뿐이다 — 경로가 틀렸을 수 있다"


def test_an_empty_directory_is_refused_not_treated_as_nothing_to_do(tmp_path: Path) -> None:
    """🔴 빈 목록을 '적용할 것 없음' 으로 읽으면 경로 오타가 성공으로 끝난다."""
    with pytest.raises(RuntimeError, match="마이그레이션 파일이 없다"):
        migrate_kp.migration_files(tmp_path)


def test_missing_dsn_names_the_secret() -> None:
    with pytest.raises(RuntimeError, match="kp-database-url"):
        migrate_kp.migration_dsn({})


class _ExtConn:
    def __init__(self, extensions: list[str]) -> None:
        self._extensions = extensions

    def __enter__(self) -> _ExtConn:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def execute(self, query: str, params: Any = None, /) -> _ExtConn:
        assert "pg_extension" in query
        return self

    def fetchall(self) -> list[tuple[str]]:
        return [(name,) for name in self._extensions]


def test_a_target_without_age_is_refused_before_any_write(monkeypatch: pytest.MonkeyPatch) -> None:
    """🔴 Cloud SQL 을 가리키면 여기서 멈춰야 한다. 0001 이 `create_graph` 에서 죽으면 그 전에
    만든 표가 **반쯤 적용된 채** 남는다."""
    import types

    fake_psycopg = types.SimpleNamespace(connect=lambda *_a, **_k: _ExtConn(["plpgsql", "vector"]))
    monkeypatch.setitem(sys.modules, "psycopg", fake_psycopg)
    with pytest.raises(RuntimeError, match="Cloud SQL 은 Apache AGE 를 지원하지 않는다"):
        migrate_kp.assert_knowledge_plane_target("postgresql://x")


def test_a_real_knowledge_plane_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    """🔒 양성 대조. 센서가 정상 대상까지 막으면 쓸 수 없다."""
    import types

    fake_psycopg = types.SimpleNamespace(
        connect=lambda *_a, **_k: _ExtConn(["plpgsql", "vector", "age"])
    )
    monkeypatch.setitem(sys.modules, "psycopg", fake_psycopg)
    migrate_kp.assert_knowledge_plane_target("postgresql://x")


def test_lock_id_does_not_collide_with_the_storeos_runner() -> None:
    """두 러너를 한 DB 에 돌리는 날 서로를 막지 않게 락 값이 다르다."""
    from scripts.db import migrate_storeos

    assert migrate_kp.MIGRATION_LOCK_ID != migrate_storeos.MIGRATION_LOCK_ID
