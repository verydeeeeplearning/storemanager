"""Actual approval adapters with an in-memory cursor; no database or effect execution."""

import copy
from contextlib import nullcontext
from dataclasses import replace
from datetime import datetime
from types import SimpleNamespace

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.manager_contact_preview import validate_manager_contact_approval_source
from src.infrastructure.api.product_approvals import PostgresProductApprovalService
from src.infrastructure.kernel.approval_reader import ApprovalStateConflict, PostgresApprovalStager
from test.unit.domain.test_manager_contact_preview import NOW, contact, prepare, selected, uid


class Database:
    def __init__(self):
        self.events = []
        self.row = None
        self.result = None
        self.runs = []
        self.proposals = [{"id": "proposal:legacy", "kind": "proposal"}]
        self.connections = 0
        self.rowcount = 1

    def connect(self):
        self.connections += 1
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def transaction(self):
        return nullcontext()

    def cursor(self, **_):
        return self

    def execute(self, sql, params=None):
        self.events.append((sql, params))
        if sql.startswith(
            "SELECT store_id,runtime_identity,snapshot_schema_version FROM graph_runs"
        ):
            self.result = {
                "store_id": uid(2),
                "runtime_identity": None,
                "snapshot_schema_version": 1,
            }
        elif sql.startswith("SELECT status, requester_actor_id"):
            assert (
                "manager_contact_preview" in sql
                and "manager_contact_semantic_hash" in sql
                and "action_preview" in sql
            )
            self.result = self.row
        elif sql.startswith("SELECT status, store_id FROM graph_runs"):
            self.result = {"status": "waiting_approval", "store_id": uid(2)}
        elif sql.startswith("INSERT INTO outbox"):
            self.result = {
                "id": uid(60),
                "idempotency_key": params[2],
                "job_type": params[3],
                "payload_ref": params[4],
                "aggregate_payload_hash": params[5],
                "execute_before": params[6],
            }
        elif sql.startswith("INSERT INTO approval_requests"):
            if self.row is None:
                values = dict(params)
                self.row = {
                    "id": uid(40),
                    "run_id": values["r"],
                    "store_id": values["store_id"],
                    "tool_call_id": values["tool_call_id"],
                    "requester_actor_id": values["requester"],
                    "auth_type": values["auth_type"],
                    "caller_actor_id": values["caller_actor_id"],
                    "required_role": values["required_role"],
                    "action_risk_tier": values["tier"],
                    "target_kind": values["tk"],
                    "target_id": values["tid"],
                    "action_hash": values["ah"],
                    "preview_hash": values["ph"],
                    "preview_ref": values["preview_ref"],
                    "payload_ref": values["payload_ref"],
                    "payload_hash": values["payload_hash"],
                    "outbox_job_type": values["outbox_job_type"],
                    "outbox_idempotency_key": values["outbox_idempotency_key"],
                    "execute_before": datetime.fromisoformat(values["execute_before"])
                    if values["execute_before"]
                    else None,
                    "aggregate_steps": None,
                    "aggregate_payload_hash": values["aggregate_payload_hash"],
                    "action_preview": values["action_preview"],
                    "status": "pending",
                    "execution_expired": False,
                    "manager_contact_preview": values.get("manager_contact_preview"),
                    "manager_contact_semantic_hash": values.get("manager_contact_semantic_hash"),
                }
                for key in ("manager_contact_preview",):
                    item = self.row[key]
                    if item is not None:
                        self.row[key] = copy.deepcopy(item.obj)
                self.result = self.row
            else:
                self.result = None
        elif sql.startswith("SELECT * FROM approval_requests"):
            self.result = self.row
        elif "FROM pending_writes" in sql:
            self.result = self.proposals
        elif "FROM approval_requests approval" in sql:
            self.result = self.runs

    def fetchone(self):
        return self.result

    def fetchall(self):
        return copy.deepcopy(self.result)


def intent():
    return {
        **prepare().stager_fields(),
        "tool_name": "synthetic_contact",
        "payload_ref": "test:source",
        "job_type": "capability_act",
        "requester_actor_id": uid(12),
        "tool_call_id": uid(31),
        "auth_type": "platform_service_account",
    }


def scope():
    return SimpleNamespace(tenant_id=uid(1), apply=lambda conn: None)


def source_guard(db):
    def check(cur, run_id, current_scope, value, current_intent):
        assert cur is db and run_id == uid(30) and current_scope.tenant_id == uid(1)
        assert current_intent["requester_actor_id"] == uid(12)
        db.events.append(("source_guard", None))
        validate_manager_contact_approval_source(
            value, current_selected=selected(), current_contact=contact(), at=NOW
        )

    return check


def test_contact_staging_refuses_without_configured_current_source_guard():
    db = Database()
    with pytest.raises((PermissionDenied, ValueError)):
        PostgresApprovalStager(db.connect)(uid(30), scope(), intent())
    assert db.connections == 0 and db.row is None


def test_real_stager_binds_public_payload_and_calls_guard_inside_insert_transaction():
    db = Database()
    value = intent()
    result = PostgresApprovalStager(db.connect, manager_contact_source_guard=source_guard(db))(
        uid(30), scope(), value
    )
    assert result == uid(40)
    assert db.row["manager_contact_preview"] == value["manager_contact_preview"]
    assert db.row["manager_contact_semantic_hash"] == value["manager_contact_semantic_hash"]
    assert "confidence_basis" not in str(db.row["manager_contact_preview"])
    assert [event[0].split("(")[0] for event in db.events].index("source_guard") < next(
        i for i, event in enumerate(db.events) if event[0].startswith("INSERT")
    )
    again = PostgresApprovalStager(db.connect, manager_contact_source_guard=source_guard(db))(
        uid(30), scope(), value
    )
    assert again == result


@pytest.mark.parametrize(
    "change",
    [
        {"manager_contact_preview": None},
        {"manager_contact_semantic_hash": None},
        {"manager_contact_semantic_hash": "f" * 64},
        {"preview_ref": "test:changed"},
        {"action_preview": "different message"},
        {"store_id": uid(99)},
        {"execute_before": "2026-10-05T09:31:00+00:00"},
    ],
)
def test_contact_stager_refuses_changed_or_partial_public_binding_before_connect(change):
    db = Database()
    with pytest.raises((PermissionDenied, InvalidValue, ManagerContractConflict)):
        PostgresApprovalStager(db.connect, manager_contact_source_guard=source_guard(db))(
            uid(30), scope(), {**intent(), **change}
        )
    assert db.connections == 0


@pytest.mark.parametrize("column", ["manager_contact_preview", "manager_contact_semantic_hash"])
def test_contact_replay_requires_exact_stored_typed_payload_and_hash(column):
    db = Database()
    stager = PostgresApprovalStager(db.connect, manager_contact_source_guard=source_guard(db))
    stager(uid(30), scope(), intent())
    db.row[column] = {} if column.endswith("preview") else "f" * 64
    with pytest.raises(ApprovalStateConflict):
        stager(uid(30), scope(), intent())


def identity():
    return ProductIdentity(actor_id=uid(50), tenant_id=uid(1), store_id=uid(2), role="owner")


def queue(db, monkeypatch, guard=None):
    monkeypatch.setattr(
        PostgresProductApprovalService,
        "_active_store_scope",
        staticmethod(lambda cur, current_identity: (False, (uid(2),))),
    )
    kwargs = {} if guard is None else {"manager_contact_review_guard": guard}
    return PostgresProductApprovalService(db.connect, **kwargs).list_pending(identity())


def rows(db):
    fields = prepare().stager_fields()
    legacy = {
        "id": "approval:legacy",
        "kind": "run",
        "action_preview": "Legacy",
        "manager_contact_preview": None,
        "manager_contact_semantic_hash": None,
        "execute_before": None,
    }
    typed = {
        "id": "approval:contact",
        "kind": "run",
        "source": "runtime_approval",
        "store_id": uid(2),
        "store_name": "합성 매장",
        "target_kind": "synthetic_contact",
        "required_role": "tenant",
        "created_at": NOW,
        "preview_hash": "a" * 64,
        "requester_actor_id": uid(12),
        "status": "pending",
        "target_id": uid(30),
        **fields,
    }
    db.runs = [legacy, typed]
    return fields


def test_queue_without_contact_guard_keeps_unavailable_contact_and_unchanged_legacy(monkeypatch):
    db = Database()
    fields = rows(db)
    result = queue(db, monkeypatch)
    assert result[:-1] == [
        *db.proposals,
        {"id": "approval:legacy", "kind": "run", "action_preview": "Legacy"},
    ]
    assert result[-1] == {
        "id": "approval:contact",
        "kind": "run",
        "source": "runtime_approval",
        "store_name": "합성 매장",
        "target_kind": "synthetic_contact",
        "required_role": "tenant",
        "created_at": NOW,
        "preview_hash": "a" * 64,
        "review_state": "unavailable",
        "action_preview": "연락 요청의 현재 근거를 확인하지 못했습니다.",
        "manager_contact_preview": None,
        "manager_contact_semantic_hash": None,
        "preview_ref": fields["preview_ref"],
    }
    assert contact().message not in str(result[-1]) and uid(12) not in str(result[-1])


def test_queue_projects_public_contact_and_expiry_only_after_current_reviewer_guard(monkeypatch):
    db = Database()
    fields = rows(db)
    seen = []

    def guard(cur, reviewer, value):
        assert cur is db and reviewer == identity()
        validate_manager_contact_approval_source(
            value, current_selected=selected(), current_contact=contact(), at=NOW
        )
        seen.append(value)

    result = queue(db, monkeypatch, guard)
    assert len(seen) == 1
    projected = result[-1]
    assert projected["manager_contact_preview"] == fields["manager_contact_preview"]
    assert projected["manager_contact_semantic_hash"] == fields["manager_contact_semantic_hash"]
    assert projected["execute_before"] == fields["execute_before"]
    assert projected["review_state"] == "ready"


def test_source_acl_refusal_redacts_contact_without_hiding_unrelated_items(monkeypatch):
    db = Database()
    rows(db)

    def deny(*_):
        raise PermissionDenied("private source is outside reviewer scope")

    result = queue(db, monkeypatch, deny)
    assert len(result) == 3 and result[-1]["review_state"] == "unavailable"
    assert "private source is outside reviewer scope" not in str(result)
    assert result[-1]["manager_contact_preview"] is None


def decision_service(db, monkeypatch, guard=None):
    monkeypatch.setattr(
        PostgresProductApprovalService,
        "_active_store_scope",
        staticmethod(lambda cur, current_identity: (False, (uid(2),))),
    )
    return PostgresProductApprovalService(db.connect, manager_contact_review_guard=guard)


def staged(db):
    PostgresApprovalStager(db.connect, manager_contact_source_guard=source_guard(db))(
        uid(30), scope(), intent()
    )
    db.events.clear()


def test_contact_approve_without_current_source_guard_refuses_before_outbox(monkeypatch):
    db = Database()
    staged(db)
    with pytest.raises(ApprovalStateConflict, match="manager contact"):
        decision_service(db, monkeypatch).decide(
            identity(), "approval:" + uid(40), "approve", db.row["preview_hash"]
        )
    assert not any(
        sql.startswith("UPDATE") or sql.startswith("INSERT INTO outbox") for sql, _ in db.events
    )


def test_interim_contact_approve_stays_closed_even_with_injected_private_source_guard(monkeypatch):
    db = Database()
    staged(db)
    seen = []

    def guard(cur, reviewer, value):
        assert cur is db and reviewer == identity()
        assert any("FOR UPDATE" in sql and "FROM approval_requests" in sql for sql, _ in db.events)
        validate_manager_contact_approval_source(
            value, current_selected=selected(), current_contact=contact(), at=NOW
        )
        seen.append(value)

    with pytest.raises(ApprovalStateConflict, match="manager contact"):
        decision_service(db, monkeypatch, guard).decide(
            identity(), "approval:" + uid(40), "approve", db.row["preview_hash"]
        )
    assert seen == []
    assert not any(
        sql.startswith("UPDATE") or sql.startswith("INSERT INTO outbox") for sql, _ in db.events
    )


def test_interim_contact_barrier_precedes_late_private_source_callback_and_any_cas(monkeypatch):
    db = Database()
    staged(db)
    seen = []

    def guard(cur, reviewer, value):
        seen.append(value)
        validate_manager_contact_approval_source(
            value,
            current_selected=replace(selected(), head_version=4),
            current_contact=contact(),
            at=NOW,
        )

    with pytest.raises(ApprovalStateConflict) as raised:
        decision_service(db, monkeypatch, guard).decide(
            identity(), "approval:" + uid(40), "approve", db.row["preview_hash"]
        )
    # Actual source/Case-first wiring is still pending; do not activate a late lock.
    assert seen == [] and raised.value.__cause__ is None
    assert not any(
        sql.startswith("UPDATE") or sql.startswith("INSERT INTO outbox") for sql, _ in db.events
    )


def test_contact_reject_does_not_require_fresh_source_or_contact_guard(monkeypatch):
    db = Database()
    staged(db)

    def stale(*_):
        raise ManagerContractConflict("stale source")

    decision_service(db, monkeypatch, stale).decide(
        identity(), "approval:" + uid(40), "reject", db.row["preview_hash"]
    )
    assert any(
        sql.startswith("UPDATE approval_requests") and params[0] == "rejected"
        for sql, params in db.events
    )
    assert not any(sql.startswith("INSERT INTO outbox") for sql, _ in db.events)


def test_contact_reject_keeps_existing_expected_hash_guard(monkeypatch):
    db = Database()
    staged(db)
    with pytest.raises(ApprovalStateConflict):
        decision_service(db, monkeypatch).decide(
            identity(), "approval:" + uid(40), "reject", "f" * 64
        )
    assert not any(sql.startswith("UPDATE") for sql, _ in db.events)


def test_legacy_null_contact_columns_keep_original_head_preview_hash_bytes():
    # Captured by executing the unmodified HEAD stager against this same cursor.
    value = intent()
    value.pop("manager_contact_preview")
    value.pop("manager_contact_semantic_hash")
    value.update(preview_ref="legacy:review", action_preview="Legacy")
    db = Database()
    stager = PostgresApprovalStager(db.connect)
    stager(uid(30), scope(), value)
    assert (
        db.row["preview_hash"] == "a5d82cff284a2ac83953e5d168d0543b6c87e06fd0c181c2607dfd450cca4301"
    )
    assert db.row["manager_contact_preview"] is None
    assert stager(uid(30), scope(), value) == uid(40)


def test_actual_stager_outer_hash_binds_private_digest_even_when_contact_text_is_equal():
    db = Database()
    PostgresApprovalStager(db.connect, manager_contact_source_guard=source_guard(db))(
        uid(30), scope(), intent()
    )
    first_hash = db.row["preview_hash"]
    from test.unit.domain.test_manager_contact_preview import decision, preview

    changed_selected = replace(
        selected(), decision=replace(decision(), confidence_basis="different private source")
    )
    changed = prepare(replace(preview(), selected=changed_selected))
    second = Database()
    value = {**intent(), **changed.stager_fields()}

    def guard(cur, run_id, current_scope, public, current_intent):
        validate_manager_contact_approval_source(
            public, current_selected=changed_selected, current_contact=contact(), at=NOW
        )

    PostgresApprovalStager(second.connect, manager_contact_source_guard=guard)(
        uid(30), scope(), value
    )
    assert db.row["action_preview"] == second.row["action_preview"]
    assert first_hash != second.row["preview_hash"]
    assert second.row["preview_hash"] != value["manager_contact_semantic_hash"]


def test_current_source_guard_denial_prevents_stager_insert():
    db = Database()

    def deny(*_):
        raise PermissionDenied("configured sender has no current membership")

    with pytest.raises(PermissionDenied):
        PostgresApprovalStager(db.connect, manager_contact_source_guard=deny)(
            uid(30), scope(), intent()
        )
    assert db.row is None and not any(sql.startswith("INSERT") for sql, _ in db.events)


def test_malformed_stored_contact_hash_never_reaches_reviewer_guard(monkeypatch):
    db = Database()
    rows(db)
    db.runs[-1]["manager_contact_semantic_hash"] = "f" * 64

    def guard(*_):
        pytest.fail("tampered contact must be refused before source guard")

    result = queue(db, monkeypatch, guard)
    assert len(result) == 3 and result[-1]["review_state"] == "unavailable"
    assert result[-1]["manager_contact_preview"] is None


def test_reviewer_membership_refusal_precedes_contact_projection(monkeypatch):
    db = Database()
    rows(db)

    def no_membership(*_):
        raise PermissionDenied("inactive reviewer membership")

    monkeypatch.setattr(
        PostgresProductApprovalService, "_active_store_scope", staticmethod(no_membership)
    )
    with pytest.raises(PermissionDenied):
        PostgresProductApprovalService(
            db.connect, manager_contact_review_guard=lambda *_: None
        ).list_pending(identity())


@pytest.mark.parametrize("status", ["approved", "rejected", "expired", "cancelled"])
def test_terminal_contact_exact_receipt_replay_does_not_require_current_source_freshness(status):
    db = Database()
    staged(db)
    db.row["status"] = status
    before = copy.deepcopy(db.row)

    def expired_source(*_):
        pytest.fail("an immutable terminal receipt must not request a fresh source grant")

    assert PostgresApprovalStager(db.connect, manager_contact_source_guard=expired_source)(
        uid(30), scope(), intent()
    ) == uid(40)
    assert db.row == before
    assert not any(sql.startswith("INSERT") or sql.startswith("UPDATE") for sql, _ in db.events)


def test_terminal_contact_receipt_replay_cannot_change_immutable_public_scope():
    db = Database()
    staged(db)
    db.row["status"] = "approved"
    db.row["manager_contact_semantic_hash"] = "f" * 64
    with pytest.raises(ApprovalStateConflict):
        PostgresApprovalStager(db.connect, manager_contact_source_guard=lambda *_: None)(
            uid(30), scope(), intent()
        )
    assert not any(sql.startswith("INSERT") or sql.startswith("UPDATE") for sql, _ in db.events)


def test_pending_contact_receipt_still_requires_current_source_guard():
    db = Database()
    staged(db)

    def stale(*_):
        raise ManagerContractConflict("pending source expired")

    with pytest.raises(ManagerContractConflict):
        PostgresApprovalStager(db.connect, manager_contact_source_guard=stale)(
            uid(30), scope(), intent()
        )
    assert not any(sql.startswith("INSERT") or sql.startswith("UPDATE") for sql, _ in db.events)


@pytest.mark.parametrize(
    "ref",
    [
        "raw:private-source@example.com",
        "manager-contact:v1:sha256:" + "F" * 64,
        "manager-contact:v1:sha256:" + "a" * 64 + ":private",
        None,
        {"private_ref": "secret"},
    ],
)
def test_unavailable_projection_nulls_suspicious_preview_refs_and_drops_all_raw_scope(
    ref, monkeypatch
):
    db = Database()
    rows(db)
    db.runs[-1].update(
        preview_ref=ref,
        raw_private_reason="source owner access denied",
        action_preview="Private email private@example.com",
        arbitrary_private_field={"recipient": uid(10)},
    )
    result = queue(db, monkeypatch)[-1]
    assert result["review_state"] == "unavailable" and result["preview_ref"] is None
    assert (
        result["manager_contact_preview"] is None
        and result["manager_contact_semantic_hash"] is None
    )
    serialized = str(result)
    for private in (
        "private@example.com",
        "source owner access denied",
        "secret",
        uid(10),
        contact().message,
        "arbitrary_private_field",
        "requester_actor_id",
        "execute_before",
    ):
        assert private not in serialized


@pytest.mark.parametrize(
    "error",
    [
        PermissionDenied("private ACL explanation"),
        ManagerContractConflict("private stale basis metadata"),
        InvalidValue("private malformed source"),
    ],
)
def test_unavailable_guard_failures_have_one_generic_projection_without_reason_detail(
    error, monkeypatch
):
    db = Database()
    rows(db)

    def refuse(*_):
        raise error

    result = queue(db, monkeypatch, refuse)[-1]
    assert result["review_state"] == "unavailable"
    assert result["action_preview"] == "연락 요청의 현재 근거를 확인하지 못했습니다."
    assert str(error) not in str(result)


def test_unavailable_contact_is_still_rejectable_with_same_current_role_and_preview_hash(
    monkeypatch,
):
    db = Database()
    staged(db)
    db.runs = [
        {
            **db.row,
            "id": "approval:" + uid(40),
            "kind": "run",
            "source": "runtime_approval",
            "store_name": "합성 매장",
            "created_at": NOW,
        }
    ]
    row = queue(db, monkeypatch)[-1]
    assert row["review_state"] == "unavailable"
    service = decision_service(db, monkeypatch)
    with pytest.raises(ApprovalStateConflict, match="manager contact"):
        service.decide(identity(), row["id"], "approve", row["preview_hash"])
    service.decide(identity(), row["id"], "reject", row["preview_hash"])
    assert any(
        sql.startswith("UPDATE approval_requests") and params[0] == "rejected"
        for sql, params in db.events
    )
    assert not any(sql.startswith("INSERT INTO outbox") for sql, _ in db.events)


@pytest.mark.parametrize(
    "error",
    [
        ManagerContractConflict("private stale source private@example.com"),
        PermissionDenied("private current membership private@example.com"),
        InvalidValue("private invalid source private@example.com"),
    ],
)
def test_interim_approval_api_refuses_contact_without_calling_injected_source_guard(
    error, monkeypatch
):
    from fastapi.testclient import TestClient
    from src.infrastructure.api.main import create_app

    db = Database()
    staged(db)
    seen = []

    def deny(*_):
        seen.append(error)
        raise error

    service = decision_service(db, monkeypatch, deny)
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=lambda token: identity(),
        product_approval_service=service,
    )
    with TestClient(app) as client:
        response = client.post(
            "/v1/approvals/approval:" + uid(40) + "/decision",
            headers={"Authorization": "Bearer verified-synthetic"},
            json={"decision": "approve", "expectedPreviewHash": db.row["preview_hash"]},
        )
    assert seen == []
    assert response.status_code == 409
    assert response.json() == {"status": "approval_state_conflict"}
    assert "private@example.com" not in response.text and str(error) not in response.text
    assert not any(
        sql.startswith("UPDATE") or sql.startswith("INSERT INTO outbox") for sql, _ in db.events
    )


def test_contact_reject_api_never_calls_stale_source_guard(monkeypatch):
    from fastapi.testclient import TestClient
    from src.infrastructure.api.main import create_app

    db = Database()
    staged(db)

    def stale(*_):
        pytest.fail("reject is independent of source freshness")

    service = decision_service(db, monkeypatch, stale)
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=lambda token: identity(),
        product_approval_service=service,
    )
    with TestClient(app) as client:
        response = client.post(
            "/v1/approvals/approval:" + uid(40) + "/decision",
            headers={"Authorization": "Bearer verified-synthetic"},
            json={"decision": "reject", "expectedPreviewHash": db.row["preview_hash"]},
        )
    assert response.status_code == 200
    assert not any(sql.startswith("INSERT INTO outbox") for sql, _ in db.events)
