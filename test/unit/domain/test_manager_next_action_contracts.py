"""PLAN_68 K01: a model proposal is bounded, versioned evidence, not authority."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from src.domain.entities import manager_next_action as action_contracts
from src.domain.entities.manager_next_action import (
    ManagerActionAdmission,
    ManagerActionBasis,
    ManagerNextAction,
    NextActionKind,
    NextActionSubjectKind,
    validate_manager_next_action_selection,
)
from src.domain.entities.manager_responsibility import (
    ManagerContractConflict,
    ManagerWorkScope,
    ResponsibilityPolicyBinding,
)
from src.domain.errors import CrossTenantAccess, InvalidValue, PermissionDenied

NOW = datetime(2026, 10, 3, 9, tzinfo=UTC)
TENANT = "11111111-1111-4111-8111-111111111111"
STORE = "22222222-2222-4222-8222-222222222222"
SUBJECT = "33333333-3333-4333-8333-333333333333"
DECISION = "44444444-4444-4444-8444-444444444444"
SCOPE = ManagerWorkScope(TENANT, STORE)
POLICY = ResponsibilityPolicyBinding("policy:current", 2, "a" * 64)
BASIS = ManagerActionBasis("evidence:margin", 3, NOW, NOW + timedelta(hours=1))


def _action(**changes):
    values = dict(
        decision_id=DECISION,
        scope=SCOPE,
        subject_kind=NextActionSubjectKind.CASE,
        subject_id=SUBJECT,
        subject_version=4,
        decision_version=1,
        stop_epoch=2,
        action_kind=NextActionKind.READ,
        capability_ref="mgr01",
        business_capability_ref="mon02",
        basis=(BASIS,),
        policy=POLICY,
        compiled_authorization_digest="sha256:" + "a" * 64,
        toolset_digest="b" * 64,
        runtime_artifact_ref="artifact:manager-margin-v1",
        producer_run_id="55555555-5555-4555-8555-555555555555",
        producer_run_version=3,
        model_ref="model:pinned-1",
        prompt_ref="prompt:margin-v1",
        executable_digest="sha256:" + "c" * 64,
        created_at=NOW + timedelta(minutes=1),
        expected_result_ref="expected:coverage",
        reason_code="coverage_check",
        confidence_basis="input coverage evidence",
        tool_name="manager_margin_evidence",
        arguments_ref="args:margin-period-1",
        arguments_hash="d" * 64,
    )
    values.update(changes)
    return ManagerNextAction(**values)


def test_manager_planning_runtime_is_distinct_from_its_business_owner():
    action = _action(business_capability_ref="mon02")
    assert action.capability_ref == "mgr01"
    assert action.business_capability == "mon02"
    with pytest.raises(InvalidValue):
        _action(business_capability_ref="lab01")
    with pytest.raises(InvalidValue):
        _action(capability_ref="mon03", business_capability_ref="mon02")


def test_legacy_decision_metadata_and_digest_do_not_gain_a_null_business_field():
    from src.infrastructure.persistence.manager_decision_repository import _decode, _payload

    action = _action(capability_ref="mon03", business_capability_ref=None)
    payload = _payload(action)
    assert "business_capability_ref" not in payload
    assert _decode(payload) == action and action.business_capability == "mon03"


def _select(action, **changes):
    args = dict(
        action=action,
        scope=SCOPE,
        subject_kind=NextActionSubjectKind.CASE,
        subject_id=SUBJECT,
        subject_version=4,
        stop_epoch=2,
        policy=POLICY,
        compiled_authorization_digest="sha256:" + "a" * 64,
        toolset_digest="b" * 64,
        runtime_artifact_ref="artifact:manager-margin-v1",
        executable_digest="sha256:" + "c" * 64,
        model_ref="model:pinned-1",
        prompt_ref="prompt:margin-v1",
        allowed_tool_names=frozenset({"manager_margin_evidence"}),
        current_basis=(BASIS,),
        admission=ManagerActionAdmission.ALLOWED,
        at=NOW + timedelta(minutes=2),
        for_dispatch=True,
    )
    args.update(changes)
    return validate_manager_next_action_selection(**args)


def test_current_read_proposal_can_be_selected_without_claiming_completion():
    action = _action()
    _select(action)
    assert action.action_kind is NextActionKind.READ
    assert not hasattr(action, "business_completed")


@pytest.mark.parametrize("changes", [{"producer_run_id": ""}, {"producer_run_version": -1}])
def test_decision_requires_canonical_producer_run_provenance_shape(changes):
    with pytest.raises(InvalidValue):
        _action(**changes)


@pytest.mark.parametrize(
    "changes",
    [
        {"runtime_artifact_ref": "artifact:manager-margin-v2"},
        {"executable_digest": "sha256:" + "e" * 64},
        {"model_ref": "model:pinned-2"},
        {"prompt_ref": "prompt:margin-v2"},
    ],
)
def test_next_action_is_fenced_by_actual_current_deployment_bindings(changes):
    with pytest.raises(ManagerContractConflict):
        _select(_action(), **changes)


def test_any_compiled_policy_layer_or_safety_overlay_change_invalidates_the_decision():
    with pytest.raises(ManagerContractConflict):
        _select(_action(), compiled_authorization_digest="sha256:" + "f" * 64)


def test_new_relevant_canonical_fact_rejects_the_old_decision_even_if_old_facts_are_fresh():
    new_fact = replace(BASIS, evidence_ref="evidence:new-source-event", version=1)
    with pytest.raises(ManagerContractConflict):
        _select(_action(), current_basis=(BASIS, new_fact))
    _select(_action(basis=(BASIS, new_fact)), current_basis=(new_fact, BASIS))


@pytest.mark.parametrize(
    "changes",
    [
        {"runtime_artifact_ref": ""},
        {"executable_digest": "c" * 64},
        {"model_ref": ""},
        {"prompt_ref": ""},
        {"compiled_authorization_digest": "a" * 64},
        {"compiled_authorization_digest": "sha256:" + "A" * 64},
        {"compiled_authorization_digest": True},
    ],
)
def test_current_deployment_bindings_must_use_their_canonical_shapes(changes):
    with pytest.raises(InvalidValue):
        _select(_action(), **changes)


@pytest.mark.parametrize(
    "changes",
    [
        {"subject_version": 5},
        {"stop_epoch": 3},
        {"toolset_digest": "e" * 64},
        {"current_basis": (replace(BASIS, version=4),)},
        {"current_basis": ()},
        {"policy": ResponsibilityPolicyBinding("policy:current", 3, "e" * 64)},
    ],
)
def test_stale_context_rejects_the_saved_model_decision(changes):
    with pytest.raises(ManagerContractConflict):
        _select(_action(), **changes)


def test_scope_and_tool_authorization_cannot_be_inferred_from_model_output():
    with pytest.raises(CrossTenantAccess):
        _select(_action(), scope=ManagerWorkScope(STORE, STORE))
    with pytest.raises(PermissionDenied, match="tool"):
        _select(_action(), allowed_tool_names=frozenset())


def test_expired_or_future_basis_cannot_be_selected():
    with pytest.raises(ManagerContractConflict, match="fresh"):
        _select(_action(), at=BASIS.stale_after)
    with pytest.raises(InvalidValue):
        _action(created_at=NOW - timedelta(seconds=1))


def test_intent_draft_is_reviewable_but_never_dispatchable():
    action = _action(subject_kind=NextActionSubjectKind.INTENT_DRAFT)
    _select(action, subject_kind=NextActionSubjectKind.INTENT_DRAFT, for_dispatch=False)
    with pytest.raises(PermissionDenied, match="draft"):
        _select(action, subject_kind=NextActionSubjectKind.INTENT_DRAFT)


def test_wait_and_recheck_require_conditions_and_do_not_carry_execution_tools():
    without_tool = dict(tool_name=None, arguments_ref=None, arguments_hash=None)
    with pytest.raises(InvalidValue, match="wait"):
        _action(action_kind=NextActionKind.WAIT, **without_tool)
    wait = _action(
        action_kind=NextActionKind.WAIT,
        wait_condition_ref="condition:missing-sales-arrived",
        **without_tool,
    )
    _select(wait)
    with pytest.raises(InvalidValue, match="next_check"):
        _action(action_kind=NextActionKind.RECHECK, next_check_at=NOW, **without_tool)
    check = _action(
        action_kind=NextActionKind.RECHECK,
        next_check_at=NOW + timedelta(hours=1),
        **without_tool,
    )
    assert not hasattr(check, "wakeup_ref")  # Candidate time is not a registered promise.


def test_proposal_and_completion_candidate_do_not_execute_or_mark_success():
    for kind in (NextActionKind.PROPOSE_ACTION, NextActionKind.COMPLETION_CANDIDATE):
        with pytest.raises(InvalidValue, match="tool"):
            _action(action_kind=kind)
        candidate = _action(
            action_kind=kind, tool_name=None, arguments_ref=None, arguments_hash=None
        )
        _select(candidate)
        assert candidate.action_kind is kind


@pytest.mark.parametrize(
    "changes",
    [
        {"basis": ()},
        {"basis": (BASIS, BASIS)},
        {"decision_version": True},
        {"subject_version": 0},
        {"stop_epoch": -1},
        {"arguments_hash": None},
        {"tool_name": None},
        {"created_at": NOW.replace(tzinfo=None)},
        {"supersedes_decision_id": DECISION},
        {"action_kind": "read"},
        {"capability_ref": "not a capability"},
    ],
)
def test_invalid_decisions_fail_before_reaching_a_repository(changes):
    with pytest.raises(InvalidValue):
        _action(**changes)


def test_unknown_basis_versions_and_invalid_freshness_fail():
    with pytest.raises(InvalidValue):
        replace(BASIS, version=0)
    with pytest.raises(InvalidValue):
        replace(BASIS, stale_after=NOW)
    with pytest.raises(InvalidValue):
        replace(BASIS, observed_at=NOW.replace(tzinfo=None))


@pytest.mark.parametrize(
    "changes",
    [
        {"allowed_tool_names": "manager_margin_evidence"},
        {"current_basis": {"evidence:margin": 3}},
        {"current_basis": (BASIS, BASIS)},
        {"current_basis": ("unverified source",)},
        {"admission": "allowed"},
        {"policy": None},
        {"toolset_digest": "invalid"},
        {"for_dispatch": 1},
    ],
)
def test_selection_context_is_validated_before_authorization(changes):
    with pytest.raises(InvalidValue):
        _select(_action(), **changes)


def test_executable_digest_is_a_canonical_bundle_ref_not_a_bare_content_hash():
    action = _action()
    assert action.executable_digest == "sha256:" + "c" * 64
    assert action.toolset_digest == "b" * 64
    assert action.arguments_hash == "d" * 64
    for changes in (
        {"toolset_digest": "sha256:" + "b" * 64},
        {"arguments_hash": "sha256:" + "d" * 64},
    ):
        with pytest.raises(InvalidValue):
            _action(**changes)


@pytest.mark.parametrize(
    "digest",
    ["c" * 64, "sha256:" + "C" * 64, "sha256:" + "c" * 63, "sha512:" + "c" * 64],
)
def test_invalid_executable_bundle_reference_is_rejected(digest):
    with pytest.raises(InvalidValue, match="executable_digest"):
        _action(executable_digest=digest)


@pytest.mark.parametrize("admission_name", ["BLOCKED", "RECONCILIATION_ONLY"])
def test_current_stopped_subject_cannot_dispatch_even_when_version_and_epoch_match(admission_name):
    admission = getattr(action_contracts.ManagerActionAdmission, admission_name)
    action = _action(subject_kind=NextActionSubjectKind.RESPONSIBILITY)
    with pytest.raises(PermissionDenied, match="admission"):
        _select(
            action,
            subject_kind=NextActionSubjectKind.RESPONSIBILITY,
            admission=admission,
        )


def test_model_cannot_extend_canonical_basis_expiry_without_changing_its_version():
    forged = replace(BASIS, stale_after=BASIS.stale_after + timedelta(days=30))
    with pytest.raises(ManagerContractConflict, match="basis"):
        _select(_action(basis=(forged,)), at=BASIS.stale_after + timedelta(minutes=1))


def test_model_cannot_rewrite_canonical_observation_time_with_same_ref_and_version():
    forged = replace(BASIS, observed_at=BASIS.observed_at - timedelta(days=1))
    with pytest.raises(ManagerContractConflict, match="basis"):
        _select(_action(basis=(forged,)))
