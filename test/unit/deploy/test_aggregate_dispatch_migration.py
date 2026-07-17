from pathlib import Path

SQL = Path(
    "src/infrastructure/persistence/migrations/0065_aggregate_effect_kill_switch.sql"
).read_text(encoding="utf-8")


def test_aggregate_effect_kill_switch_is_additive_and_deny_only() -> None:
    assert "ADD COLUMN effect_kill_switch boolean NOT NULL DEFAULT false" in SQL
    assert "false grants no tool or connector authority" in SQL


def test_revocation_epoch_remains_single_sourced_by_append_only_stream() -> None:
    assert "ADD COLUMN revocation_epoch" not in SQL
    assert "delegation_policy_revocations" in SQL
