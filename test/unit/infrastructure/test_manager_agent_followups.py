"""Real followup mutation rules use server observations and exact stored command receipts."""

from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.domain.entities.manager_agent_attestation import (
    ManagerAgentHumanAttestation,
    manager_completion_contract_hash,
)
from src.domain.entities.manager_case import CompletionContract
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.wakeup_commitment import WakeupCommitment, WakeupStatus, WakeupSubjectKind
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.domain.services.manager_workload_catalog import MANAGER_RESULT_FACTS
from src.domain.value_objects.manager import CaseLifecycle, EffectCapability
from src.infrastructure.persistence.manager_agent_followups import (
    PostgresManagerAgentFollowups,
    _json,
)
from src.infrastructure.persistence.manager_case_repository import _case_values
from test.builders import make_run_context
from test.unit.domain.test_manager_agent_operational_input import NOW, source


class Cursor:
    def execute(self, sql, parameters=()):
        self.sql = sql
        return self

    def fetchone(self):
        if "count(*)" in self.sql:
            return {"n": 0}  # 후속 확인 고리 판정이 세는 최근 예약 수. 이 시험에는 이력이 없다.
        assert "clock_timestamp" in self.sql
        return {"now": NOW}

    def fetchall(self):
        # 후속 확인 고리 판정이 읽는 행동 선택 이력. 이 시험에는 이력이 없다.
        assert "agent_manager_action_choices" in self.sql or "tool_receipts" in self.sql
        return []


class Adapter(PostgresManagerAgentFollowups):
    def __init__(self):
        original = source()
        self.source = replace(
            original,
            current_case=replace(original.current_case, lifecycle=CaseLifecycle.MONITORING),
        )
        self.source = replace(
            self.source,
            current_case=replace(self.source.current_case, case_id=self.source.wakeup.subject_id),
        )
        self.saved = {}
        self.notes = []
        self.commitments = {}
        self.observation = {"coverage": "complete", "missing_inputs": []}
        self._attestations = None
        self._ledger = SimpleNamespace(
            get_in_transaction=lambda cur, tenant, token: self.commitments.get(token),
            _schedule_case=self.schedule,
        )
        self._cases = SimpleNamespace(compare_and_set_in_transaction=self.cas)
        self._work = SimpleNamespace(read_from_cursor=lambda *_args: self.observation)
        self._retention_seconds, self._retention_ref = 86400, "retention:unit"

    @contextmanager
    def _command(self, context, case_id):
        assert case_id == self.source.current_case.case_id
        yield (
            Cursor(),
            ConversationAccess(
                self.source.wakeup.tenant_id,
                self.source.wakeup.acting_for_actor_id,
                frozenset({self.source.wakeup.store_id}),
                role="owner",
            ),
            self.source,
        )

    def _existing(self, cur, context, call_id, args_hash):
        row = self.saved.get(call_id)
        if row is not None and row["args_sha256"] != args_hash:
            from src.domain.entities.manager_responsibility import ManagerContractConflict

            raise ManagerContractConflict("changed call")
        return row

    def _stage(self, cur, context, access, source, **values):
        self.saved[values["call_id"]] = {
            **values,
            "args_sha256": values["args_hash"],
            "result_case": _json(_case_values(values["after"])),
        }

    def _note(self, cur, access, source, receipt_id, kind, text, now):
        self.notes.append((kind, text))

    def _audit(self, *args):
        pass

    def cas(self, cur, change, expected, scope, **kwargs):
        assert expected == self.source.current_case.version
        self.source = replace(self.source, current_case=change.case)
        return change.case

    def schedule(self, cur, case, **values):
        token = self.saved["schedule"]["result_ref"].rsplit(":", 1)[-1]
        promise = WakeupCommitment(
            case.tenant_id,
            token,
            WakeupSubjectKind.MANAGER_CASE,
            case.case_id,
            case.store_id,
            values["purpose"],
            values["due_at"],
            None,
            WakeupStatus.ACTIVE,
            1,
            None,
            values["source_ref"],
            values["reason_code"],
            values["created_by"],
            values["now"],
            None,
        )
        self.commitments[token] = promise
        return promise


def context(adapter):
    value = adapter.source.wakeup
    return make_run_context(
        capability="mgr01",
        tenant_id=value.tenant_id,
        store_id=value.store_id,
        run_id=str(uuid4()),
        actor_role="platform_service_account",
        auth_type="platform_service_account",
        actor_id=str(uuid4()),
        caller_actor_id=value.acting_for_actor_id,
    )


def test_schedule_is_bounded_by_accepted_work_retention_not_short_model_input_ttl():
    adapter = Adapter()
    due = NOW + timedelta(hours=1)
    assert due > adapter.source.wakeup.expires_at
    ctx = context(adapter)
    promise = adapter.schedule_check(ctx, adapter.source.current_case.case_id, due, "schedule")
    assert promise.due_at == adapter.source.current_case.next_check_at == due
    assert (
        adapter.schedule_check(ctx, adapter.source.current_case.case_id, due, "schedule") == promise
    )
    assert len(adapter.saved) == 1


def test_recorded_summary_is_masked_and_does_not_resolve_business_work():
    adapter = Adapter()
    ctx = context(adapter)
    result = adapter.record_result(
        ctx, adapter.source.current_case.case_id, "연락처 010-1234-5678", "result"
    )
    assert result.lifecycle is CaseLifecycle.MONITORING
    assert "010-1234-5678" not in adapter.notes[0][1]
    assert result.version == 2 and adapter.saved["result"]["terminal"] is False
    assert adapter.record_result(ctx, result.case_id, "연락처 010-1234-5678", "result") == result


def test_detected_read_only_result_audits_every_stage_with_one_bounded_receipt():
    adapter = Adapter()
    adapter.source = replace(
        adapter.source,
        current_case=replace(
            adapter.source.current_case,
            lifecycle=CaseLifecycle.DETECTED,
            effect_capability=EffectCapability.READ_ONLY,
            next_check_at=None,
        ),
    )
    seen = []
    original_cas = adapter.cas

    def cas(cur, change, expected, scope, **values):
        seen.append((expected, change.case.lifecycle, change.event.event_id))
        return original_cas(cur, change, expected, scope, **values)

    adapter._cases.compare_and_set_in_transaction = cas
    result = adapter.record_result(
        context(adapter), adapter.source.current_case.case_id, "현재 자료를 확인했습니다.", "result"
    )
    assert [(version, stage) for version, stage, _ in seen] == [
        (1, CaseLifecycle.ASSESSING),
        (2, CaseLifecycle.PLANNED),
        (3, CaseLifecycle.EXECUTING),
        (4, CaseLifecycle.EXECUTING),
    ]
    assert len({event_id for _, _, event_id in seen}) == 4
    assert result.version == 5 and result.next_check_at is None
    assert adapter.saved["result"]["before"].version == 1
    assert adapter.saved["result"]["after"].version == 5
    assert adapter.commitments == {} and len(adapter.notes) == 1


def native_assessment_adapter(**contract_values):
    adapter = Adapter()
    snapshot = adapter.source.accepted_snapshot
    contract = CompletionContract(
        required_facts=frozenset({MANAGER_RESULT_FACTS[adapter.source.feature_id]}),
        **contract_values,
    )
    payload = replace(
        snapshot.reviewed_payload,
        completion_contract=contract,
        tool_arguments={"autonomous_declaration": {"kind": "task"}},
    )
    adapter.source = replace(
        adapter.source,
        accepted_snapshot=replace(snapshot, reviewed_payload=payload),
        current_case=replace(
            adapter.source.current_case,
            lifecycle=CaseLifecycle.DETECTED,
            effect_capability=EffectCapability.PROPOSAL_ONLY,
            next_check_at=None,
        ),
    )
    return adapter


def test_exact_native_assessment_contract_allows_read_stages_without_rewriting_the_effect():
    adapter = native_assessment_adapter(human_attestation_required=True)
    case_id = adapter.source.current_case.case_id
    result = adapter.record_result(context(adapter), case_id, "현재 자료를 확인했습니다.", "result")
    assert result.lifecycle is CaseLifecycle.EXECUTING and result.version == 5
    assert result.effect_capability is EffectCapability.PROPOSAL_ONLY
    assert result.approval_refs == result.outbox_refs == ()
    assert adapter.commitments == {}


@pytest.mark.parametrize(
    "required", ["required_internal_writes", "required_approvals", "required_external_receipts"]
)
def test_a_proposal_with_effect_obligations_does_not_receive_assessment_execution(required):
    adapter = native_assessment_adapter(**{required: frozenset({"real-obligation"})})
    result = adapter.record_result(
        context(adapter), adapter.source.current_case.case_id, "관찰 결과만 기록합니다.", "result"
    )
    assert result.lifecycle is CaseLifecycle.DETECTED and result.version == 2
    assert result.effect_capability is EffectCapability.PROPOSAL_ONLY


def test_same_tool_call_with_a_different_body_conflicts_before_a_second_mutation():
    from src.domain.entities.manager_responsibility import ManagerContractConflict

    adapter = Adapter()
    ctx, case_id = context(adapter), adapter.source.current_case.case_id
    adapter.record_result(ctx, case_id, "첫 결과", "result")
    with pytest.raises(ManagerContractConflict):
        adapter.record_result(ctx, case_id, "다른 결과", "result")
    assert adapter.source.current_case.version == 2


def test_different_sensitive_arguments_conflict_even_when_the_saved_mask_is_identical():
    from src.domain.entities.manager_responsibility import ManagerContractConflict

    adapter = Adapter()
    ctx, case_id = context(adapter), adapter.source.current_case.case_id
    adapter.record_result(ctx, case_id, "연락처 010-1234-5678", "result")
    with pytest.raises(ManagerContractConflict):
        adapter.record_result(ctx, case_id, "연락처 010-9876-5432", "result")
    assert adapter.source.current_case.version == 2 and len(adapter.notes) == 1


def completion_adapter(*, human=False, available=True):
    adapter = Adapter()
    snapshot = adapter.source.accepted_snapshot
    contract = CompletionContract(
        required_facts=frozenset({MANAGER_RESULT_FACTS[adapter.source.feature_id]}),
        human_attestation_required=human,
    )
    snapshot = replace(
        snapshot, reviewed_payload=replace(snapshot.reviewed_payload, completion_contract=contract)
    )
    adapter.source = replace(adapter.source, accepted_snapshot=snapshot)
    if not available:
        adapter.observation = {"coverage": "missing", "missing_inputs": ["source"]}
    return adapter


def test_completion_requires_actual_fresh_source_fact_not_the_model_summary():
    adapter = completion_adapter(available=False)
    with pytest.raises(IllegalTransition):
        adapter.complete_case(context(adapter), adapter.source.current_case.case_id, "complete")
    assert adapter.saved == {}


def test_completion_with_current_server_fact_has_a_terminal_receipt_and_evidence():
    adapter = completion_adapter()
    result = adapter.complete_case(
        context(adapter), adapter.source.current_case.case_id, "complete"
    )
    assert result.lifecycle is CaseLifecycle.RESOLVED
    assert adapter.saved["complete"]["terminal"] is True
    assert result.evidence_refs[-1].startswith("manager-agent-observation:")


def test_human_required_contract_never_treats_source_coverage_as_human_confirmation():
    adapter = completion_adapter(human=True)
    with pytest.raises(IllegalTransition, match="human_attestation"):
        adapter.complete_case(context(adapter), adapter.source.current_case.case_id, "complete")
    assert adapter.saved == {}


@pytest.mark.parametrize("change", ["negative", "version", "hash", "expired"])
def test_wrong_human_confirmation_never_closes_work(change):
    adapter = completion_adapter(human=True)
    snapshot = adapter.source.accepted_snapshot
    token = str(uuid4())
    item = ManagerAgentHumanAttestation(
        token,
        snapshot.scope.tenant_id,
        snapshot.scope.store_id,
        adapter.source.current_case.case_id,
        snapshot.snapshot_id,
        manager_completion_contract_hash(snapshot),
        1,
        True,
        snapshot.accepted_by,
        f"manager-completion-attestation:{token}",
        NOW - timedelta(seconds=1),
        NOW + timedelta(hours=1),
    )
    values = {
        "negative": {"confirmed": False},
        "version": {"case_version": 2},
        "hash": {"contract_hash": "b" * 64},
        "expired": {"expires_at": NOW},
    }
    adapter._attestations = SimpleNamespace(
        read_in_transaction=lambda *args, **kwargs: replace(item, **values[change])
    )
    with pytest.raises(PermissionDenied):
        adapter.complete_case(context(adapter), adapter.source.current_case.case_id, "complete")
    assert adapter.saved == {}


def test_unknown_system_limit_cannot_manufacture_an_automatic_handover():
    adapter = Adapter()
    with pytest.raises(InvalidValue):
        adapter.handover_after_limit(context(adapter), "invented")


def test_due_attention_uses_same_cursor_canonical_control_without_inventing_a_run(monkeypatch):
    adapter = Adapter()
    case = replace(adapter.source.current_case, run_refs=())
    adapter.source = replace(adapter.source, current_case=case)
    access = ConversationAccess(
        case.tenant_id,
        adapter.source.accepted_snapshot.accepted_by,
        frozenset({case.store_id}),
        role="owner",
    )
    actor_id, controls, changes = str(uuid4()), [], []
    original_cas = adapter.cas
    adapter._cases.lock_in_transaction = lambda *args, **kwargs: adapter.source.current_case

    def cas(cur, change, expected, scope, **kwargs):
        changes.append(change)
        return original_cas(cur, change, expected, scope, **kwargs)

    adapter._cases.compare_and_set_in_transaction = cas
    adapter._control = SimpleNamespace(
        **{
            name: lambda *args, _name=name, **kwargs: controls.append(_name)
            for name in ("_cancel_pending_approvals", "_stop_runs", "_cancel_outbox")
        }
    )
    monkeypatch.setattr(
        "src.infrastructure.persistence.manager_agent_followups.require_store_in_scope",
        lambda *args: None,
    )
    monkeypatch.setattr(
        "src.infrastructure.persistence.manager_agent_followups.read_contact_authorities",
        lambda *args: SimpleNamespace(approval_ids=(), run_ids=(), outbox_ids=()),
    )
    monkeypatch.setattr(
        "src.infrastructure.persistence.manager_agent_followups.resolve_platform_service_principal_from_cursor",
        lambda *args: SimpleNamespace(principal_id=actor_id),
    )
    monkeypatch.setattr(
        "src.infrastructure.persistence.manager_agent_case_wakeups.PostgresManagerAgentCaseWakeups._accepted",
        lambda *args: {
            "snapshot_id": adapter.source.accepted_snapshot.snapshot_id,
            "expires_at": adapter.source.accepted_snapshot.expires_at,
        },
    )
    adapter.handover_due_in_transaction(Cursor(), access, case, "attempt_limit")
    assert adapter.source.current_case.lifecycle is CaseLifecycle.NEEDS_TAKEOVER
    assert adapter.source.current_case.run_refs == case.run_refs == ()
    assert adapter.source.current_case.owner_kind is case.owner_kind
    assert changes[-1].event.actor_ref == actor_id
    assert controls == ["_cancel_pending_approvals", "_stop_runs", "_cancel_outbox"]
    with pytest.raises(PermissionDenied):
        adapter.handover_due_in_transaction(Cursor(), access, case, "invented")
