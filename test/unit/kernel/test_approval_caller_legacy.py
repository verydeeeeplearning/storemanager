"""Old immutable envelopes stay unchanged when new callers replay their receipt.

This DB-free fixture represents columns added as NULL during a migration. It does
not assert that a real published envelope may be edited to construct that fixture.
"""

from copy import deepcopy

import pytest
from src.domain.services.approval_action_policy import ACTIVE_SNAPSHOT_SCHEMA_VERSION
from src.infrastructure.kernel.approval_reader import ApprovalStateConflict, PostgresApprovalStager
from test.unit.infrastructure.test_manager_contact_approval_staging import Database, scope, uid

_AGENT = "b6d8da0e-6bea-533c-a9d9-65b19d2fd797"


class _LegacyFixture(Database):
    def execute(self, sql, params=None):
        if sql.startswith("SELECT store_id") and "FROM graph_runs" in sql:
            self.events.append((sql, params))
            self.result = {
                "store_id": uid(2),
                "snapshot_schema_version": ACTIVE_SNAPSHOT_SCHEMA_VERSION,
                "runtime_identity": {
                    "actor_id": uid(12),
                    "actor_role": "owner",
                    "auth_type": "on_behalf_of",
                    "caller_actor_id": uid(12),
                },
            }
            return
        super().execute(sql, params)
        if sql.startswith("INSERT INTO approval_requests") and self.row is not None:
            # Model the INSERT return columns exactly, without upgrading an old row.
            if "auth_type" not in self.row:
                self.row["auth_type"] = params.get("auth_type")
                self.row["caller_actor_id"] = params.get("caller_actor_id")


def _fixture(status):
    db = _LegacyFixture()
    value = {
        "tool_name": "synthetic_execution",
        "category": "commit",
        "tier": "R3",
        "preview_ref": "preview:legacy",
        "payload_ref": "payload:legacy",
        "job_type": "capability_act",
        "outbox_idempotency_key": "act:legacy",
        "required_approval_role": "store_mgr",
        "requester_actor_id": uid(12),
        "caller_actor_id": uid(12),
        "auth_type": "on_behalf_of",
        "tool_call_id": uid(31),
        "store_id": uid(2),
        "idempotency_key": "legacy-action",
    }
    receipt = PostgresApprovalStager(db.connect)(uid(30), scope(), value)
    db.row.update(auth_type=None, caller_actor_id=None, status=status)
    db.events.clear()
    return db, value, receipt


@pytest.mark.parametrize("status", ["pending", "approved", "rejected", "expired"])
def test_new_agent_proposer_can_read_the_same_legacy_receipt_without_upgrading_it(status):
    db, value, receipt = _fixture(status)
    before = deepcopy(db.row)
    assert (
        PostgresApprovalStager(db.connect)(
            uid(30), scope(), {**value, "requester_actor_id": _AGENT}
        )
        == receipt
    )
    assert db.row == before
    assert not any(
        sql.startswith("UPDATE") or sql.startswith("INSERT INTO audit_log") for sql, _ in db.events
    )


def test_legacy_receipt_does_not_allow_new_payload_under_the_old_approval_key():
    db, value, _ = _fixture("approved")
    before = deepcopy(db.row)
    with pytest.raises(ApprovalStateConflict, match="immutable"):
        PostgresApprovalStager(db.connect)(
            uid(30),
            scope(),
            {**value, "requester_actor_id": _AGENT, "payload_ref": "payload:changed"},
        )
    assert db.row == before
