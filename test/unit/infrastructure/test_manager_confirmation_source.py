import json
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from src.domain.entities.manager_agent_wakeup import ManagerAgentWakeupKind
from src.domain.entities.source_event_receipt import (
    MANAGER_COMPLETION_CONFIRMATION_SOURCE,
    source_payload_hash,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.persistence.manager_agent_attestations import (
    PostgresManagerAgentAttestations,
)
from src.infrastructure.persistence.manager_agent_operational_sources import (
    PostgresManagerAgentOperationalSources,
)
from src.infrastructure.persistence.manager_source_receipts import source_mismatch_in_transaction
from src.infrastructure.persistence.source_event_receipts import confirmation_receipt_payload
from test.unit.domain.test_manager_agent_operational_input import NOW, access, source
from test.unit.domain.test_source_event_receipt import _receipt


class Cursor:
    def __init__(self, *, fail_receipt=False):
        self.proofs, self.receipts, self.calls = [], [], []
        self.row, self.fail_receipt = None, fail_receipt

    def execute(self, sql, params=None):
        self.calls.append((sql, params))
        if sql.startswith("SELECT * FROM agent_manager_human_attestations"):
            self.row = next((p for p in self.proofs if p["idempotency_key"] == params[2]), None)
        elif sql.startswith("INSERT INTO agent_manager_human_attestations"):
            columns = sql.split("(", 1)[1].split(")", 1)[0].split(",")
            self.row = dict(zip(columns, params, strict=True))
            self.proofs.append(self.row)
        elif sql.startswith("INSERT INTO agent_source_event_receipts"):
            if self.fail_receipt:
                raise RuntimeError("source insert failed")
            self.receipts.append(params)
        elif sql.startswith("SELECT source FROM agent_source_event_receipts"):
            self.row = {"source": MANAGER_COMPLETION_CONFIRMATION_SOURCE}

    def fetchone(self):
        return self.row


def producer(monkeypatch, *, role="owner", fail_receipt=False):
    from src.infrastructure.persistence import manager_agent_attestations as module

    value = source()
    snapshot, case = value.accepted_snapshot, value.current_case
    identity = SimpleNamespace(tenant_id=case.tenant_id, actor_id=snapshot.accepted_by, role=role)
    cursor = Cursor(fail_receipt=fail_receipt)

    @contextmanager
    def session(*args):
        count = len(cursor.proofs), len(cursor.receipts)
        try:
            yield cursor
        except Exception:
            del cursor.proofs[count[0] :]
            del cursor.receipts[count[1] :]
            raise

    adapter = PostgresManagerAgentAttestations(lambda: None)
    adapter._access = SimpleNamespace(resolve_human=lambda *_args, **_kw: identity, session=session)
    adapter._cases = SimpleNamespace(lock_in_transaction=lambda *_args, **_kw: case)
    monkeypatch.setattr(adapter, "_snapshot", lambda *_args: snapshot)
    monkeypatch.setattr(module, "db_now", lambda *_args: NOW)
    from src.domain.entities.manager_agent_attestation import manager_completion_contract_hash

    args = dict(
        store_id=case.store_id,
        case_id=case.case_id,
        accepted_snapshot_id=snapshot.snapshot_id,
        contract_hash=manager_completion_contract_hash(snapshot),
        expected_case_version=case.version,
        confirmed=True,
        idempotency_key="confirmed-once",
    )
    return adapter, identity, args, cursor


@pytest.mark.parametrize("role", ["owner", "hq_admin", "store_manager"])
def test_actual_confirmation_insert_publishes_one_exact_source_on_the_same_cursor(
    monkeypatch, role
):
    adapter, identity, args, cursor = producer(monkeypatch, role=role)
    proof = adapter.confirm(identity, **args)
    assert len(cursor.proofs) == len(cursor.receipts) == 1
    receipt = cursor.receipts[0]
    assert receipt[2:5] == (
        proof.store_id,
        MANAGER_COMPLETION_CONFIRMATION_SOURCE,
        proof.attestation_id,
    )
    assert receipt[6] == proof.actor_id
    assert receipt[7] == source_payload_hash(confirmation_receipt_payload(cursor.proofs[0]))
    assert [sql.startswith("INSERT INTO agent_manager_human") for sql, _ in cursor.calls].index(
        True
    ) < next(
        i for i, (sql, _) in enumerate(cursor.calls) if sql.startswith("INSERT INTO agent_source")
    )
    assert adapter.confirm(identity, **args) == proof
    assert len(cursor.receipts) == 1


def test_negative_confirmation_never_publishes_a_new_wakeup(monkeypatch):
    adapter, identity, args, cursor = producer(monkeypatch)
    args["confirmed"] = False
    assert not adapter.confirm(identity, **args).confirmed
    assert len(cursor.proofs) == 1 and cursor.receipts == []


def test_receipt_failure_rolls_back_actual_confirmation_insert(monkeypatch):
    adapter, identity, args, cursor = producer(monkeypatch, fail_receipt=True)
    with pytest.raises(RuntimeError, match="source insert failed"):
        adapter.confirm(identity, **args)
    assert cursor.proofs == cursor.receipts == []


def test_confirmation_payload_is_closed_metadata_and_rejects_negative_authority(monkeypatch):
    adapter, identity, args, cursor = producer(monkeypatch)
    adapter.confirm(identity, **args)
    row = {**cursor.proofs[0], "body": "private text", "recorded_at": datetime.now(UTC)}
    payload = confirmation_receipt_payload(row)
    assert set(payload) == {
        "attestation_id",
        "accepted_snapshot_id",
        "case_id",
        "case_version",
        "store_id",
        "actor_id",
        "actor_role",
        "confirmed",
        "contract_hash",
    }
    with pytest.raises(InvalidValue):
        confirmation_receipt_payload({**row, "confirmed": False})


def test_source_matcher_uses_exact_server_projection_not_model_proof(monkeypatch):
    adapter, identity, args, cursor = producer(monkeypatch)
    proof = adapter.confirm(identity, **args)
    row = {**cursor.proofs[0], "business_date": NOW.date()}
    receipt = _receipt(
        source=MANAGER_COMPLETION_CONFIRMATION_SOURCE,
        source_row_id=proof.attestation_id,
        tenant_id=proof.tenant_id,
        store_id=proof.store_id,
        actor_ref=proof.actor_id,
        business_date=NOW.date(),
        payload=confirmation_receipt_payload(row),
    )
    matcher = SimpleNamespace(
        execute=lambda sql, params: cursor.calls.append((sql, params)), fetchone=lambda: row
    )
    assert source_mismatch_in_transaction(matcher, receipt) is None
    assert "app.manager_completion_confirmation_source" in cursor.calls[-1][0]
    assert (
        source_mismatch_in_transaction(
            matcher, replace(receipt, store_id="aaaaaaaa-1111-1111-1111-111111111112")
        )
        == "source_scope_mismatch"
    )
    assert (
        source_mismatch_in_transaction(
            matcher, replace(receipt, business_date=NOW.date() + timedelta(days=1))
        )
        == "source_scope_mismatch"
    )
    assert (
        source_mismatch_in_transaction(matcher, replace(receipt, payload_hash="0" * 64))
        == "payload_hash_mismatch"
    )
    matcher.fetchone = lambda: None
    assert source_mismatch_in_transaction(matcher, receipt) == "source_row_missing"


@pytest.mark.parametrize("changed_source", [False, True])
def test_locked_confirmation_is_revalidated_as_current_acceptor_before_allocation(
    monkeypatch, changed_source
):
    from src.infrastructure.persistence import manager_agent_case_wakeups as module
    from test.unit.domain.test_source_event_receipt import _claimed

    value = source()
    owner, case = access(value), value.current_case
    receipt = replace(
        _claimed(),
        tenant_id=case.tenant_id,
        store_id=case.store_id,
        source=MANAGER_COMPLETION_CONFIRMATION_SOURCE,
        actor_ref=owner.actor_id,
        business_date=value.business_date,
    )
    actor, checks, allocations = [None], [], []
    target = {
        "case_id": case.case_id,
        "accepted_by": owner.actor_id,
        "acting_for_role": owner.role,
        "owner_kind": "agent",
        "lifecycle": "monitoring",
    }

    class DiscoveryCursor:
        def execute(self, sql, params=None):
            self.sql = sql

        def fetchall(self):
            return [target] if "receipt_targets" in self.sql else [{"case_id": case.case_id}]

        def fetchone(self):
            return receipt

    @contextmanager
    def transaction(*args):
        yield DiscoveryCursor()

    def validate(cur, incoming):
        assert incoming is receipt
        checks.append(actor[0])
        if actor[0] is None:
            return None
        assert actor[0] == owner.actor_id
        return "source_row_missing" if changed_source else None

    monkeypatch.setattr(module, "tenant_transaction", transaction)
    monkeypatch.setattr(module, "source_mismatch_in_transaction", validate)
    monkeypatch.setattr(
        module,
        "resolve_platform_service_principal_from_cursor",
        lambda *args: SimpleNamespace(
            principal_id="service", credential_version="v1", revocation_epoch=1
        ),
    )
    monkeypatch.setattr(module, "db_now", lambda cur: NOW)
    monkeypatch.setattr(module, "_decode_case", lambda row: case)
    monkeypatch.setattr(module, "decode_receipt", lambda row: row)
    monkeypatch.setattr(
        module, "bind_operational_actor", lambda *args: actor.__setitem__(0, owner.actor_id)
    )
    sources = SimpleNamespace(
        _connect=lambda: None,
        _metadata=SimpleNamespace(
            bind_in_transaction=lambda *args: actor.__setitem__(0, "service")
        ),
    )
    adapter = module.PostgresManagerAgentCaseWakeups(sources, SimpleNamespace())
    monkeypatch.setattr(adapter, "_access", lambda *args: owner)
    monkeypatch.setattr(adapter, "_accepted", lambda *args: {"business_date": value.business_date})
    monkeypatch.setattr(
        adapter,
        "_allocate",
        lambda *args, **kwargs: (
            allocations.append(kwargs) or SimpleNamespace(status="created", run_id="run")
        ),
    )
    monkeypatch.setattr(adapter, "_close_receipt", lambda *args, **kwargs: None)
    if changed_source:
        with pytest.raises(PermissionDenied, match="canonical source changed"):
            adapter.ensure_source(receipt, owner=receipt.lease_owner, salt_version="s1")
        assert allocations == []
    else:
        assert (
            len(adapter.ensure_source(receipt, owner=receipt.lease_owner, salt_version="s1")) == 1
        )
        assert len(allocations) == 1
    assert checks == [None, owner.actor_id]


@pytest.mark.parametrize(
    "change", [None, "contract_hash", "latest_negative", "recorded_role_revoked", "expired"]
)
def test_actual_operational_guard_rechecks_exact_latest_human_proof_after_case_lock(
    monkeypatch, change
):
    from src.infrastructure.persistence import manager_agent_attestations as proof_module

    adapter, identity, args, produced = producer(monkeypatch)
    proof = adapter.confirm(identity, **args)
    value = source()
    # The producer fixture creates its own immutable snapshot. Reuse that exact
    # snapshot through the adapter seam rather than fabricate a second authority.
    snapshot = adapter._snapshot(None, None, None)
    wake = replace(
        value.wakeup,
        kind=ManagerAgentWakeupKind.SOURCE_RECEIPT,
        tenant_id=proof.tenant_id,
        store_id=proof.store_id,
        subject_id=proof.case_id,
        acting_for_actor_id=proof.actor_id,
        occurrence_key=None,
    )
    metadata = dict(produced.proofs[0])
    latest = dict(metadata)
    if change == "contract_hash":
        metadata["contract_hash"] = "b" * 64
    elif change == "latest_negative":
        latest["confirmed"] = False
    elif change == "expired":
        latest["expires_at"] = NOW
    calls = []

    def execute(sql, params=None):
        calls.append((sql, params))
        if sql.startswith("SELECT source,source_row_id"):
            cur.row = {
                "source": MANAGER_COMPLETION_CONFIRMATION_SOURCE,
                "source_row_id": proof.attestation_id,
            }
        elif "app.manager_completion_confirmation_source" in sql:
            cur.row = metadata
        elif sql.startswith("SELECT a.*"):
            cur.row = latest
        elif sql.startswith("SELECT 1 FROM tenant_memberships"):
            cur.row = None if change == "recorded_role_revoked" else {"ok": True}
        else:
            raise AssertionError(sql)

    cur = SimpleNamespace(execute=execute, fetchone=lambda: cur.row)
    operational = PostgresManagerAgentOperationalSources(lambda: None, access_resolver=None)
    monkeypatch.setattr(proof_module, "db_now", lambda *_args: NOW)
    if change is None:
        operational._require_confirmation_source(cur, wake, snapshot, finalize_only=False)
        assert calls[-1][0].endswith("FOR SHARE")
        assert calls[-1][1][-1] == proof.store_id
    else:
        with pytest.raises(PermissionDenied):
            operational._require_confirmation_source(cur, wake, snapshot, finalize_only=False)


def test_terminal_source_projection_is_pinned_only_to_the_own_run(monkeypatch):
    adapter, identity, args, produced = producer(monkeypatch)
    proof = adapter.confirm(identity, **args)
    receipt = _receipt(
        source=MANAGER_COMPLETION_CONFIRMATION_SOURCE,
        source_row_id=proof.attestation_id,
        tenant_id=proof.tenant_id,
        store_id=proof.store_id,
        actor_ref=proof.actor_id,
        business_date=NOW.date(),
        payload=confirmation_receipt_payload(produced.proofs[0]),
    )
    calls = []
    metadata = {**produced.proofs[0], "business_date": NOW.date()}
    cur = SimpleNamespace(
        execute=lambda sql, params: calls.append((sql, params)), fetchone=lambda: metadata
    )
    assert source_mismatch_in_transaction(cur, receipt, finalize_run_id="exact-own-run") is None
    assert calls[-1][1] == (proof.tenant_id, proof.attestation_id, "exact-own-run")


def test_model_input_describes_the_verified_current_confirmation_without_actor_authority(
    monkeypatch,
):
    producer_adapter, identity, args, produced = producer(monkeypatch)
    proof = producer_adapter.confirm(identity, **args)
    snapshot = producer_adapter._snapshot(None, None, None)
    context = SimpleNamespace(
        identity=SimpleNamespace(
            tenant_id=proof.tenant_id,
            store_id=proof.store_id,
            authority_context={"manager_case_id": proof.case_id},
        )
    )
    source_value = SimpleNamespace(
        feature_id="F05",
        inventory_objective=None,
        wakeup=SimpleNamespace(
            kind=ManagerAgentWakeupKind.SOURCE_RECEIPT, source_id="server-source"
        ),
        accepted_snapshot=snapshot,
        current_case=producer_adapter._cases.lock_in_transaction(None),
        model_input=lambda: '{"case_id":"bound-case"}',
    )
    calls = []
    operational = PostgresManagerAgentOperationalSources(lambda: None, access_resolver=None)
    operational.resolve_access = lambda ctx: identity
    operational.session = producer_adapter._access.session

    def current(cur, access, ctx, *, case_id, lock):
        assert cur is produced and case_id == proof.case_id and lock is True
        calls.append("current")
        return source_value

    def verified(cur, wake, accepted, *, finalize_only):
        assert cur is produced and accepted is snapshot and not finalize_only
        calls.append("verified-proof")
        return proof

    monkeypatch.setattr(operational, "_validate", current)
    monkeypatch.setattr(operational, "_require_confirmation_source", verified)
    view = json.loads(operational.load_input(context))
    assert calls == ["current", "verified-proof"]
    assert view["source_event"] == MANAGER_COMPLETION_CONFIRMATION_SOURCE
    assert "complete_case" in view["instruction"]
    assert "record_result" in view["instruction"]
    assert "확인받은 업무 버전" in view["instruction"]
    assert view["completion_confirmation"] == {
        "attestation_id": proof.attestation_id,
        "contract_hash": proof.contract_hash,
        "case_version": proof.case_version,
        "confirmed": True,
    }
    assert proof.actor_id not in json.dumps(view)
    assert "owner_response" not in view

    # The actual installed graph runner must deliver the same verified projection
    # to its model, rather than reconstructing an unverified completion claim.
    from test.unit.agents.test_manager_operational_runner import fixture

    runner, claimed, scope, model, *_rest = fixture()
    runner.operational_sources.load_input = lambda context: json.dumps(view)
    assert runner(claimed, scope).done
    delivered = json.loads(next(m.content for m in model.calls[0] if m.type == "system"))
    assert delivered["completion_confirmation"] == view["completion_confirmation"]
