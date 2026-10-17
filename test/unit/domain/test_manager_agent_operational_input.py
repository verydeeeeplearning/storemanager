"""Accepted operations survive private-message expiry, but never current authority loss."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from src.domain.entities.manager_agent_operational_input import (
    ManagerAgentCaseVersionReceipt,
    ManagerAgentOperationalSource,
    receipt_query_date,
    require_owned_case_version,
)
from src.domain.entities.manager_agent_wakeup import ManagerAgentWakeup, ManagerAgentWakeupKind
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_intent_acceptance import ManagerAgentAcceptedIntentSnapshot
from src.domain.errors import PermissionDenied
from src.domain.value_objects.manager import CaseLifecycle, CaseOwnerKind

from test.manager_case_support import make_case_change
from test.unit.domain.test_manager_agent_intent_provenance import snapshot_values

NOW = datetime(2026, 10, 9, 3, tzinfo=UTC)


def source():
    values = snapshot_values()
    payload = values["reviewed_payload"]
    payload = replace(payload, policy=replace(payload.policy, policy_ref="manager-internal-v1"))
    values.update(
        initial_decision_id=None,
        reviewed_payload=payload,
        accepted_at=NOW - timedelta(days=2),
        expires_at=NOW + timedelta(days=14),
    )
    snapshot = ManagerAgentAcceptedIntentSnapshot(**values)
    case = replace(
        make_case_change(
            snapshot.scope.tenant_id,
            snapshot.scope.store_id,
            case_id=snapshot.case_id,
            opened_at=NOW,
        ).case,
        source_type="manager_intent",
        source_ref=f"accepted-intent:{snapshot.snapshot_id}",
        feature_id=payload.feature_id,
        next_check_at=None,
    )
    wake = ManagerAgentWakeup(
        snapshot.scope.tenant_id,
        ManagerAgentWakeupKind.SCHEDULED,
        str(uuid4()),
        snapshot.accepted_by,
        "owner",
        snapshot.scope.store_id,
        "a" * 64,
        NOW,
        NOW + timedelta(minutes=5),
        subject_id=case.case_id,
        occurrence_key="once",
    )
    return ManagerAgentOperationalSource(
        wake,
        case,
        snapshot,
        payload.feature_id,
        date(2026, 10, 5),
        case.source_ref,
        None,
        snapshot.retention_policy_ref,
    )


def access(value):
    return ConversationAccess(
        value.wakeup.tenant_id,
        value.wakeup.acting_for_actor_id,
        frozenset({value.wakeup.store_id}),
        value.wakeup.acting_for_role,
    )


def test_retained_acceptance_has_no_dependency_on_original_conversation():
    value = source()
    value.require_current(access(value), now=NOW)
    assert value.operational_expires_at == value.accepted_snapshot.expires_at
    assert value.operational_expires_at > value.wakeup.expires_at
    text = value.model_input()
    assert value.current_case.case_id in text
    assert "2026-10-05" in text
    for private in (
        value.accepted_snapshot.accepted_by,
        value.accepted_snapshot.producer_run_id,
        value.accepted_snapshot.source_message_tombstone_id,
    ):
        assert private not in text


@pytest.mark.parametrize("change", ["other_owner", "store_revoked", "expired", "human", "closed"])
def test_current_scope_owner_operational_retention_and_case_are_required(change):
    value = source()
    current = access(value)
    if change == "other_owner":
        current = replace(current, actor_id=str(uuid4()))
    elif change == "store_revoked":
        current = replace(current, authorized_store_ids=frozenset())
    elif change == "human":
        value = replace(
            value, current_case=replace(value.current_case, owner_kind=CaseOwnerKind.OWNER)
        )
    elif change == "closed":
        value = replace(
            value, current_case=replace(value.current_case, lifecycle=CaseLifecycle.CANCELLED)
        )
    with pytest.raises(PermissionDenied):
        value.require_current(current, now=value.wakeup.expires_at if change == "expired" else NOW)


def receipt(value, before, after, **changes):
    return replace(
        ManagerAgentCaseVersionReceipt(
            value.wakeup.run_id,
            value.current_case.case_id,
            before,
            after,
            False,
            NOW + timedelta(minutes=5),
        ),
        **changes,
    )


def test_only_exact_contiguous_live_own_receipts_cover_current_case_version():
    value = source()
    receipts = (receipt(value, 1, 2), receipt(value, 2, 4))
    require_owned_case_version(
        value.wakeup.run_id, value.current_case.case_id, 1, 4, receipts, now=NOW
    )
    for chain in (
        receipts[1:],
        (receipts[0], replace(receipts[1], run_id=str(uuid4()))),
        (receipts[0], replace(receipts[1], expires_at=NOW)),
        (*receipts, receipt(value, 2, 3)),
    ):
        with pytest.raises(PermissionDenied):
            require_owned_case_version(
                value.wakeup.run_id, value.current_case.case_id, 1, 4, chain, now=NOW
            )


def test_terminal_receipt_is_finalize_only_and_must_be_last_exact_mutation():
    value = source()
    terminal = receipt(value, 1, 2, terminal=True)
    with pytest.raises(PermissionDenied):
        require_owned_case_version(
            value.wakeup.run_id, value.current_case.case_id, 1, 2, (terminal,), now=NOW
        )
    require_owned_case_version(
        value.wakeup.run_id,
        value.current_case.case_id,
        1,
        2,
        (terminal,),
        now=NOW,
        finalize_only=True,
    )
    with pytest.raises(PermissionDenied):
        require_owned_case_version(
            value.wakeup.run_id,
            value.current_case.case_id,
            1,
            3,
            (terminal, receipt(value, 2, 3)),
            now=NOW,
            finalize_only=True,
        )


def test_staff_reply_keeps_reviewed_query_week_while_finance_requires_exact_business_date():
    monday, thursday = date(2026, 10, 5), date(2026, 10, 8)
    assert receipt_query_date("F03", monday, thursday) == monday
    assert receipt_query_date("F05", monday, monday) == monday
    assert receipt_query_date("F06", None, thursday) == thursday
    with pytest.raises(PermissionDenied):
        receipt_query_date("F05", monday, thursday)


def test_input_window_expiry_keeps_only_retained_terminal_bookkeeping_available():
    value = source()
    now = value.wakeup.expires_at + timedelta(seconds=1)
    value.require_current(access(value), now=now, finalize_only=True)
    with pytest.raises(PermissionDenied):
        value.require_current(access(value), now=now)
