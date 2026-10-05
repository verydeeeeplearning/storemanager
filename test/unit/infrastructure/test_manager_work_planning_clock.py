"""Actual work/preparer methods retain original material and recheck a current private source."""

from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
import src.infrastructure.persistence.manager_plan_preparation as preparation_module
import src.infrastructure.persistence.manager_work_evidence as work_module
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_intelligence import (
    ManagerIntelligenceInput,
    ManagerInterpretationItem,
    ManagerTargetOption,
)
from src.domain.entities.manager_intent import ManagerIntentKind
from src.domain.entities.manager_next_action import ManagerActionBasis
from src.domain.entities.manager_responsibility import ManagerContractConflict, ManagerWorkScope
from src.domain.entities.manager_work_evidence import (
    ManagerWorkEvidenceSnapshot,
    work_evidence_digest,
)
from src.domain.errors import PermissionDenied
from src.domain.services.delegation_policy import NO_DELEGATION_POLICY_REF
from src.domain.services.manager_workload_catalog import MANAGER_WORKLOAD_ROUTES
from src.infrastructure.persistence.manager_interpretation_repository import (
    PostgresManagerInterpretationRepository,
)
from src.infrastructure.persistence.manager_plan_preparation import PostgresManagerPlanPreparer
from src.infrastructure.persistence.manager_work_evidence import (
    PostgresManagerWorkEvidence,
    _decode,
    _payload,
    canonical_json,
)
from test.builders import make_run_context
from test.unit.infrastructure.test_manager_policy_clock import (
    DB_TIME,
    ClockCursor,
    delegation,
    freeze_host,
)


class WorkCursor(ClockCursor):
    def __init__(self):
        super().__init__()
        self.evidence = None
        self.run_reads = 0
        self.expire_on_run = None
        self.source_expiry = None
        self.source_checks = []
        self.in_session = False

    def execute(self, sql, params=()):
        super().execute(sql, params)
        if "FROM graph_runs" in sql:
            assert "FOR SHARE" in sql
            self.run_reads += 1
            self.events.append("run_share")
            if self.run_reads == self.expire_on_run:
                self.db_time = self.source_expiry + timedelta(microseconds=1)
                self.events.append("source_expired_during_run_wait")
        elif "INSERT INTO agent_manager_work_evidence" in sql:
            self.evidence = _decode(params[9].obj)
        return self

    def fetchone(self):
        if "FROM graph_runs" in self.last_sql:
            return {"run_version": 1}
        if "FROM agent_manager_work_evidence" in self.last_sql:
            if "max(evidence_version)" in self.last_sql:
                return {"n": self.evidence.version if self.evidence else None}
            if self.evidence is None:
                return None
            if (
                "expires_at>%s" in self.last_sql
                and not self.last_params[2] < self.evidence.expires_at
            ):
                return None
            return {"payload": _payload(self.evidence)}
        if "FROM agent_conversation_messages" in self.last_sql:
            return {"content_id": "77777777-7777-4777-8777-777777777777"}
        return super().fetchone()


def setup_work(*, lifetime=timedelta(minutes=30), kind=ManagerIntentKind.TASK):
    tenant, store, actor, conversation, message = (str(uuid4()) for _ in range(5))
    source = ManagerIntelligenceInput(
        ManagerWorkScope(tenant, None),
        conversation,
        message,
        actor,
        1,
        "마진 자료를 확인해 주세요.",
        (ManagerTargetOption("target:0", f"store:{store}", "Synthetic store"),),
        (
            ManagerActionBasis(
                "source:message", 1, DB_TIME - timedelta(minutes=1), DB_TIME + lifetime
            ),
        ),
        (("source:message", "Canonical synthetic input"),),
        (),
        ("result:margin_assessment",),
        DB_TIME - timedelta(minutes=1),
        DB_TIME + lifetime,
    )
    item = ManagerInterpretationItem(
        kind, "margin", "마진 자료 확인", (f"store:{store}",), (), None, DB_TIME.date()
    )
    access = ConversationAccess(tenant, actor, frozenset({store}), "owner")
    context = make_run_context(
        capability="mgr01",
        tenant_id=tenant,
        store_id=None,
        actor_id=actor,
        actor_role="owner",
        auth_type="on_behalf_of",
        caller_actor_id=actor,
        run_version=1,
        lease_owner="tick-owner",
        authority_context={
            "manager_stage": "interpret",
            "manager_instruction_ref": "manager.intake.v1",
            "manager_message_id": message,
            "manager_claim_generation": 1,
            "manager_input_sha256": source.digest,
            "manager_processor_owner": "processor-owner",
        },
    )
    context = replace(
        context,
        policy=replace(
            context.policy,
            tenant_id=tenant,
            delegation_policy_ref=NO_DELEGATION_POLICY_REF,
            data_classification_policy_ref="manager-dc-v1",
            trace_policy_ref="metrics-only-v1",
        ),
    )
    cursor = WorkCursor()
    cursor.source_expiry = source.expires_at

    @contextmanager
    def session(current):
        assert current == access
        before = cursor.evidence, list(cursor.writes)
        cursor.in_session = True
        try:
            yield cursor
        except BaseException:
            cursor.evidence, cursor.writes = before
            raise
        finally:
            cursor.in_session = False

    def validate(cur, value, current, *, processor_owner, now):
        assert cur is cursor and value == source and current == access
        assert processor_owner == "processor-owner"
        cursor.source_checks.append(cursor.db_time)
        cursor.events.append("source_validated")
        if cursor.db_time >= source.expires_at:
            raise PermissionDenied("synthetic current private source expired")

    interpretations = PostgresManagerInterpretationRepository(
        SimpleNamespace(_session=session),
        SimpleNamespace(validate_interpretation_in_transaction=validate),
    )
    classification = SimpleNamespace(items=(item,))
    interpretations._get = lambda *_args: classification
    projection = {
        "schema_version": "manager-work-context.v1",
        "feature_id": "F05",
        "business_capability_ref": MANAGER_WORKLOAD_ROUTES["F05"].business_capability_ref,
        "coverage": "ready",
        "missing_inputs": [],
        "data": {"sales_krw": 100000},
    }

    def read(_identity, _scope):
        assert not cursor.in_session, "canonical projection must stay outside the write transaction"
        return projection

    work = PostgresManagerWorkEvidence(interpretations, SimpleNamespace(read=read))
    return source, context, access, work, cursor, item, projection


def stored_evidence(source, cursor, item, projection):
    scope = ManagerWorkScope(source.scope.tenant_id, item.target_refs[0].removeprefix("store:"))
    encoded = canonical_json(projection)
    cursor.evidence = ManagerWorkEvidenceSnapshot(
        str(uuid4()),
        scope,
        source.conversation_id,
        source.message_id,
        source.owner_actor_id,
        source.claim_generation,
        0,
        1,
        source.digest,
        "F05",
        item.business_date,
        work_evidence_digest(scope, item.business_date, encoded),
        encoded,
        DB_TIME - timedelta(seconds=1),
        source.expires_at,
    )
    return cursor.evidence


@pytest.mark.parametrize("minutes", [-15, 15])
def test_new_evidence_stamp_is_current_database_time_not_host_time(monkeypatch, minutes):
    source, context, access, work, cursor, _item, _projection = setup_work()
    freeze_host(monkeypatch, work_module, DB_TIME + timedelta(minutes=minutes))
    evidence = work.prepare(source, context, access, item_index=0)
    assert evidence.observed_at == DB_TIME
    assert evidence.expires_at == source.expires_at and evidence.input_sha256 == source.digest
    assert cursor.source_checks[-1] == DB_TIME
    assert cursor.events.index("run_share") < cursor.events.index("db_observed")
    assert cursor.evidence == evidence and len(cursor.writes) == 1


def test_new_evidence_stamp_follows_the_final_source_validator():
    source, context, access, work, cursor, _item, _projection = setup_work()
    validate = work._interpretations._inputs.validate_interpretation_in_transaction

    def advancing_validator(*args, **kwargs):
        validate(*args, **kwargs)
        if cursor.run_reads == 2:
            cursor.db_time += timedelta(seconds=1)
            cursor.events.append("final_source_validator_finished")

    work._interpretations._inputs.validate_interpretation_in_transaction = advancing_validator
    evidence = work.prepare(source, context, access, item_index=0)
    assert evidence.observed_at == DB_TIME + timedelta(seconds=1)
    assert cursor.events[-1] == "db_observed"
    assert evidence.expires_at == source.expires_at and evidence.input_sha256 == source.digest


def test_source_expiring_after_final_validation_cannot_create_evidence():
    source, context, access, work, cursor, _item, _projection = setup_work()
    validate = work._interpretations._inputs.validate_interpretation_in_transaction

    def advancing_validator(*args, **kwargs):
        validate(*args, **kwargs)
        if cursor.run_reads == 2:
            cursor.db_time = source.expires_at

    work._interpretations._inputs.validate_interpretation_in_transaction = advancing_validator
    with pytest.raises(PermissionDenied):
        work.prepare(source, context, access, item_index=0)
    assert cursor.evidence is None and cursor.writes == []


def test_current_evidence_ttl_does_not_expire_with_a_fast_host_clock(monkeypatch):
    source, context, access, work, cursor, item, projection = setup_work(
        lifetime=timedelta(minutes=5)
    )
    evidence = stored_evidence(source, cursor, item, projection)
    freeze_host(monkeypatch, work_module, DB_TIME + timedelta(minutes=15))
    value = work.planning_input(evidence, source, context, access)
    assert value.now == evidence.observed_at and value.expires_at == evidence.expires_at
    assert not cursor.writes
    assert cursor.source_checks[-1] == DB_TIME


@pytest.mark.parametrize("operation", ["new", "prior", "input"])
def test_final_run_wait_expiry_rejects_private_source_even_with_slow_host(monkeypatch, operation):
    source, context, access, work, cursor, item, projection = setup_work(
        lifetime=timedelta(seconds=1)
    )
    original = stored_evidence(source, cursor, item, projection) if operation != "new" else None
    cursor.expire_on_run = 2  # for_planning read, then the actual work operation's run fence
    freeze_host(monkeypatch, work_module, DB_TIME - timedelta(minutes=15))
    with pytest.raises(PermissionDenied, match="private source expired"):
        if operation == "input":
            work.planning_input(original, source, context, access)
        else:
            work.prepare(source, context, access, item_index=0)
    assert cursor.evidence == original and not cursor.writes
    assert cursor.events[-1] == "source_validated"


@pytest.mark.parametrize("minutes", [-15, 15])
def test_same_source_replays_original_evidence_without_retimestamping(monkeypatch, minutes):
    source, context, access, work, cursor, item, projection = setup_work()
    original = stored_evidence(source, cursor, item, projection)
    freeze_host(monkeypatch, work_module, DB_TIME + timedelta(minutes=minutes))
    assert work.prepare(source, context, access, item_index=0) == original
    assert not cursor.writes
    assert cursor.evidence.evidence_id == original.evidence_id
    assert cursor.evidence.observed_at == original.observed_at


@pytest.mark.parametrize("minutes", [-15, 15])
def test_preview_uses_db_effective_policy_but_keeps_original_evidence_time(monkeypatch, minutes):
    source, context, access, work, cursor, item, projection = setup_work()
    evidence = stored_evidence(source, cursor, item, projection)
    policy = delegation(context.identity)
    cursor.policies = (policy,)
    freeze_host(monkeypatch, work_module, DB_TIME + timedelta(minutes=minutes))
    freeze_host(monkeypatch, preparation_module, DB_TIME + timedelta(minutes=minutes))
    prepared = PostgresManagerPlanPreparer(work).prepare(evidence, source, context, access)
    assert prepared.draft.payload.policy.policy_ref == f"delegation-policy:{policy.policy_id}"
    assert cursor.compiled_at == [DB_TIME]
    assert prepared.input.now == prepared.draft.created_at == evidence.observed_at
    assert evidence == cursor.evidence and not cursor.writes


def test_preview_final_run_wait_rechecks_source_before_compiling_or_returning(monkeypatch):
    source, context, access, work, cursor, item, projection = setup_work(
        lifetime=timedelta(seconds=1)
    )
    evidence = stored_evidence(source, cursor, item, projection)
    cursor.expire_on_run = 3  # work's two fences, then preparer's final run fence
    freeze_host(monkeypatch, work_module, DB_TIME - timedelta(minutes=15))
    freeze_host(monkeypatch, preparation_module, DB_TIME - timedelta(minutes=15))
    with pytest.raises(PermissionDenied, match="private source expired"):
        PostgresManagerPlanPreparer(work).prepare(evidence, source, context, access)
    assert not cursor.compiled_at and not cursor.writes and cursor.evidence == evidence


def test_question_preparation_keeps_no_task_preview():
    source, context, access, work, cursor, item, projection = setup_work(
        kind=ManagerIntentKind.QUESTION
    )
    evidence = stored_evidence(source, cursor, item, projection)
    assert PostgresManagerPlanPreparer(work).prepare(evidence, source, context, access) is None
    assert not cursor.compiled_at and not cursor.writes


def test_planning_source_drift_still_requires_fresh_evidence():
    source, context, access, work, cursor, item, projection = setup_work()
    evidence = stored_evidence(source, cursor, item, projection)
    projection["data"]["sales_krw"] = 200000
    with pytest.raises(ManagerContractConflict, match="source changed"):
        work.planning_input(evidence, source, context, access)
    assert cursor.evidence == evidence and not cursor.writes
