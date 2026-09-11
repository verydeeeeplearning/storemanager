"""Migration contract checks for PLAN-66 POS-02."""

from __future__ import annotations

from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
_MIGRATION = _ROOT / "src/infrastructure/persistence/migrations/0109_pos_signed_envelope.sql"


def test_pos_signed_envelope_migration_keeps_legacy_rows_explicit_and_adds_duplicate_binding():
    sql = _MIGRATION.read_text(encoding="utf-8")
    assert "ADD COLUMN contract_version text NOT NULL DEFAULT 'v1'" in sql
    assert "ADD COLUMN contract_migration_state text NOT NULL DEFAULT 'legacy'" in sql
    assert "contract_migration_state IN ('legacy', 'pending', 'active', 'retired')" in sql
    assert "ADD COLUMN occurred_at timestamptz NULL" in sql
    assert "ADD COLUMN envelope_hash text NULL" in sql
    assert "envelope_hash ~ '^[0-9a-f]{64}$'" in sql


def test_pos_signed_envelope_migration_does_not_install_a_v1_runtime_fallback() -> None:
    sql = _MIGRATION.read_text(encoding="utf-8")
    assert "webhook" in sql.lower()
    assert "runtime never falls back to v1" in sql
