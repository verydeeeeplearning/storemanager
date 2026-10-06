"""Real envelope/stager code with in-memory cursor; not a PG or default-flow proof."""

from dataclasses import replace
from datetime import timedelta

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.manager_contact_preview import validate_manager_contact_approval_source
from src.infrastructure.kernel.approval_reader import (
    PostgresApprovalStager,
    manager_contact_preview_from_approval,
)
from test.unit.domain.test_manager_contact_preview import NOW, prepare, preview, selected, uid
from test.unit.infrastructure.test_manager_contact_approval_staging import Database, intent, scope


def prepared():
    private = preview()
    current = replace(private.contact, followup_count=1, followup_at=NOW + timedelta(minutes=20))
    return prepare(replace(private, contact=current)), current


def test_v2_parser_accepts_only_exact_typed_versioned_envelope():
    value, _ = prepared()
    envelope = {**intent(), **value.stager_fields()}
    actual = manager_contact_preview_from_approval(envelope, tenant_id=uid(1))
    assert actual == value.public_preview
    assert actual.contact.followup_at == NOW + timedelta(minutes=20)


def test_actual_stager_stores_exact_v2_scope_and_rechecks_same_transaction_guard():
    prepared_value, current = prepared()
    value = {**intent(), **prepared_value.stager_fields()}
    db = Database()

    def guard(cur, run_id, active_scope, public, frozen_intent):
        assert cur is db and run_id == uid(30) and active_scope.tenant_id == uid(1)
        assert frozen_intent == value
        db.events.append(("source_guard", None))
        validate_manager_contact_approval_source(
            public, current_selected=selected(), current_contact=current, at=NOW
        )

    stager = PostgresApprovalStager(db.connect, manager_contact_source_guard=guard)
    assert stager(uid(30), scope(), value) == uid(40)
    assert db.row["manager_contact_preview"] == prepared_value.public_preview.to_payload()
    assert db.row["preview_ref"] == value["preview_ref"]
    assert next(i for i, event in enumerate(db.events) if event[0] == "source_guard") < next(
        i for i, event in enumerate(db.events) if event[0].startswith("INSERT")
    )
    assert stager(uid(30), scope(), value) == uid(40)


@pytest.mark.parametrize(
    "change",
    [
        {"preview_ref": "manager-contact:v1:sha256:" + "f" * 64},
        {"preview_ref": "manager-contact:v3:sha256:" + "f" * 64},
        {"action_preview": "summary missing reviewed followup instant"},
        {"execute_before": (NOW + timedelta(minutes=21)).isoformat()},
        {"store_id": uid(99)},
    ],
)
def test_version_or_scope_change_is_refused_before_connect(change):
    value, _ = prepared()
    db = Database()
    with pytest.raises(InvalidValue):
        PostgresApprovalStager(db.connect, manager_contact_source_guard=lambda *_: None)(
            uid(30), scope(), {**intent(), **value.stager_fields(), **change}
        )
    assert db.connections == 0
