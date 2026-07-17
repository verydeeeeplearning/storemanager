from pathlib import Path

SQL = Path("src/infrastructure/persistence/migrations/0057_approved_action_saga.sql").read_text(
    encoding="utf-8"
)


def test_aggregate_saga_schema_preserves_one_outbox_and_immutable_steps():
    assert "CREATE TABLE approved_action_steps" in SQL
    assert "UNIQUE (tenant_id, approval_request_id, step_index)" in SQL
    assert "UNIQUE (tenant_id, idempotency_key)" in SQL
    assert "approved action step envelope is immutable" in SQL
    assert "UNIQUE (approval_request_id)" not in SQL  # inherited unchanged from outbox
    assert "ALTER TABLE approved_action_steps FORCE ROW LEVEL SECURITY" in SQL


def test_aggregate_saga_schema_has_expiry_cancel_and_claim_indexes():
    assert "execute_before timestamptz" in SQL
    assert "cancel_requested_at timestamptz" in SQL
    assert "aggregate_outbox_claim_expiry_idx" in SQL
    assert "expired_unexecuted" in SQL
    assert "outcome_unknown" in SQL
