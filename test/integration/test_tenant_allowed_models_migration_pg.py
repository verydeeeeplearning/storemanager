"""레거시 모델 별칭 마이그레이션 — **실 Postgres 로** 확인한다 (PLAN_52 Phase 4).

## 🔴 왜 텍스트 대조로는 부족한가

이 마이그레이션은 스키마가 아니라 **데이터**를 바꾼다. SQL 문자열에 무엇이 적혀 있는지가
아니라 *"기존 행이 실제로 어떻게 바뀌는가"* 가 계약이다. 그리고 가장 위험한 실패는
"안 바뀌는 것"이 아니라 **"너무 많이 바뀌는 것"** — 운영자가 손으로 넣은 모델이 조용히
사라지는 것이다. 그건 문자열 검사로 절대 안 잡힌다.

⚠️ `pg_migrated` 는 세션 시작에 전 마이그레이션을 이미 적용한다. 데이터 마이그레이션은
그때 대상 행이 없으므로, 여기서는 **레거시 행을 심은 뒤 이 파일만 다시 실행**해 본다.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

pytestmark = [pytest.mark.integration]

MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "src/infrastructure/persistence/migrations/0085_tenant_allowed_models_canonical.sql"
)


def _seed_tenant(conn: Any, tenant_id: str, models: list[str]) -> None:
    conn.execute(
        "INSERT INTO tenants (id, name) VALUES (%s, %s) ON CONFLICT (id) DO NOTHING",
        (tenant_id, f"t-{tenant_id[:8]}"),
    )
    conn.execute(
        "INSERT INTO tenant_policies (tenant_id, allowed_models, allowed_tools) "
        "VALUES (%s, %s, %s) "
        "ON CONFLICT (tenant_id) DO UPDATE SET allowed_models = EXCLUDED.allowed_models",
        (tenant_id, json.dumps(models), json.dumps([])),
    )


def _models(conn: Any, tenant_id: str) -> list[str]:
    row = conn.execute(
        "SELECT allowed_models FROM tenant_policies WHERE tenant_id = %s", (tenant_id,)
    ).fetchone()
    assert row is not None
    value = row["allowed_models"] if isinstance(row, dict) else row[0]
    return list(value)


def _run_migration(conn: Any) -> None:
    conn.execute(MIGRATION.read_text(encoding="utf-8"))


_LEGACY = "11111111-0000-0000-0000-000000000001"
_MIXED = "11111111-0000-0000-0000-000000000002"
_CLEAN = "11111111-0000-0000-0000-000000000003"


def test_a_legacy_alias_becomes_the_canonical_id(pg_admin: Any) -> None:
    """🚨 **정본 RED** — 이 행을 든 테넌트는 모든 run 이 거부된다."""
    _seed_tenant(pg_admin, _LEGACY, ["deepseek-chat"])

    _run_migration(pg_admin)

    assert _models(pg_admin, _LEGACY) == ["deepseek-v4-flash"]


def test_operator_chosen_models_survive(pg_admin: Any) -> None:
    """🔒 **가장 위험한 실패** — 전체를 덮어쓰면 손으로 넣은 모델이 말없이 사라진다."""
    _seed_tenant(pg_admin, _MIXED, ["deepseek-reasoner", "deepseek-v4-pro", "gpt-4o"])

    _run_migration(pg_admin)

    assert set(_models(pg_admin, _MIXED)) == {"deepseek-v4-flash", "deepseek-v4-pro", "gpt-4o"}


def test_a_row_without_aliases_is_left_untouched(pg_admin: Any) -> None:
    """별칭이 없는 행은 글자 하나 안 바뀐다 — 마이그레이션이 남의 행을 만지지 않는다.

    ⚠️ **정렬된 값을 쓰면 이 테스트가 아무것도 검사하지 못한다.** 마이그레이션의 재작성
    경로가 `DISTINCT … ORDER BY 1` 이라 결과가 정렬돼 나오는데, 원본이 이미 정렬돼 있으면
    *"안 건드렸다"* 와 *"건드렸는데 같은 값이 나왔다"* 가 구별되지 않는다. 실제로 `WHERE`
    절을 통째로 지우는 뮤테이션이 **통과**해서 알았다. 그래서 **일부러 뒤집힌 순서**를
    쓴다 — 재작성되면 순서가 바뀌므로 그때 빨개진다.
    """
    original = ["gpt-4o", "deepseek-v4-flash"]  # 🔒 정렬 역순 — 재작성 여부의 지문
    _seed_tenant(pg_admin, _CLEAN, original)

    _run_migration(pg_admin)

    assert _models(pg_admin, _CLEAN) == original


def test_both_aliases_collapsing_do_not_duplicate(pg_admin: Any) -> None:
    """두 별칭이 같은 정식 ID 로 가면 목록에 **한 번만** 남아야 한다."""
    tenant = "11111111-0000-0000-0000-000000000004"
    _seed_tenant(pg_admin, tenant, ["deepseek-chat", "deepseek-reasoner"])

    _run_migration(pg_admin)

    assert _models(pg_admin, tenant) == ["deepseek-v4-flash"]


def test_running_it_twice_changes_nothing(pg_admin: Any) -> None:
    """멱등 — 배포가 마이그레이션을 재실행해도 안전해야 한다."""
    tenant = "11111111-0000-0000-0000-000000000005"
    _seed_tenant(pg_admin, tenant, ["deepseek-chat", "gpt-4o"])

    _run_migration(pg_admin)
    once = _models(pg_admin, tenant)
    _run_migration(pg_admin)

    assert _models(pg_admin, tenant) == once
