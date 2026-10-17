"""점주의 구두 운영 지시가 위임 정책 버전으로 바뀌는 규칙 (PLAN71 R1-A).

## 무엇을 고정하나

| 규칙 | 이유 |
|---|---|
| 지원하는 행동만 정책으로 바꾼다 | 지원하지 않는 행동을 자동 실행된다고 말하면 안 된다 |
| 근거 문장이 점주 원문에 있어야 한다 | 문서나 메일 속 명령이 지시가 되지 못하게 한다(AUTO-03) |
| 허용은 금지를 걷고, 철회는 허용을 걷고 금지를 쓴다 | 금지가 이기는 기존 합성과 같은 방향이다 |
| 같은 흐름의 기존 판을 이어 쓴다 | 화면에서 만든 정책과 말로 만든 정책이 한 흐름에 쌓인다 |
| 이미 같은 상태이면 새 판을 만들지 않는다 | 같은 지시 재전송이 판 번호를 올리지 않는다 |
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from src.domain.entities.operating_instruction import (
    SUPPORTED_DELEGATIONS,
    DelegationState,
    InstructionEffect,
    InstructionScope,
    OperatingInstructionDeclaration,
    delegation_state,
    plan_policy_change,
    render_delegation_context,
    resolve_delegation,
)
from src.domain.errors import InvalidValue
from src.domain.services.delegation_policy import (
    DelegationScope,
    create_delegation_policy_version,
    delegation_policy_stream_id,
)
from src.domain.services.task_auto_assignment import AUTO_ASSIGN_ACTION, AUTO_ASSIGN_FEATURE_ID

TENANT = str(uuid4())
STORE = str(uuid4())
ACTOR = str(uuid4())
NOW = datetime(2026, 10, 15, 3, 0, tzinfo=UTC)
QUOTE = "직원 업무는 알아서 배정해도 돼"


def _declaration(**kw):
    values = dict(
        action=AUTO_ASSIGN_ACTION,
        effect=InstructionEffect.ALLOW,
        scope=InstructionScope.THIS_STORE,
        source_quote=QUOTE,
    )
    values.update(kw)
    return OperatingInstructionDeclaration(**values)


def _plan(declaration=None, current=None, **kw):
    declaration = declaration or _declaration()
    return plan_policy_change(
        declaration=declaration,
        supported=resolve_delegation(declaration.action),
        tenant_id=TENANT,
        store_id=STORE,
        actor_id=ACTOR,
        current=current,
        now=NOW,
        **kw,
    )


def _current(scope=DelegationScope.STORE_FEATURE, **kw):
    store_id = STORE if scope in {DelegationScope.STORE_FEATURE, DelegationScope.STORE} else None
    values = dict(
        policy_id=delegation_policy_stream_id(TENANT, scope, store_id, AUTO_ASSIGN_FEATURE_ID),
        tenant_id=TENANT,
        scope_kind=scope,
        store_id=store_id,
        feature_id=AUTO_ASSIGN_FEATURE_ID,
        version=3,
        goal="화면에서 만든 위임",
        thresholds={"max_cost": 5},
        digest_schedule=("09:00",),
        escalation_chain=("owner", "hq"),
        allowed_a0_actions=("other_action",),
        a1_bundle_limits={"batch": 2},
        forbidden_actions=(),
        retention_days=30,
        effective_from=NOW - timedelta(days=2),
        expires_at=None,
        created_by="ui-owner",
        approved_by="ui-owner",
        supersedes_version=2,
    )
    values.update(kw)
    return create_delegation_policy_version(**values)


# ── 지원 범위 ───────────────────────────────────────────────────────────────────────


def test_the_supported_catalog_names_the_action_an_existing_consumer_reads():
    supported = SUPPORTED_DELEGATIONS[AUTO_ASSIGN_ACTION]
    assert (supported.action, supported.feature_id) == (AUTO_ASSIGN_ACTION, AUTO_ASSIGN_FEATURE_ID)
    assert supported.label


def test_unknown_action_is_not_supported():
    assert resolve_delegation("order_inventory_from_supplier") is None


def test_planning_an_unsupported_action_is_refused():
    with pytest.raises(InvalidValue):
        plan_policy_change(
            declaration=_declaration(action="order_inventory_from_supplier"),
            supported=None,
            tenant_id=TENANT,
            store_id=STORE,
            actor_id=ACTOR,
            current=None,
            now=NOW,
        )


# ── 선언의 형태 ─────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("quote", ["", "   ", "x" * 201])
def test_quote_must_be_present_and_bounded(quote):
    with pytest.raises(InvalidValue):
        _declaration(source_quote=quote)


def test_quote_must_appear_in_the_owners_message():
    declaration = _declaration()
    declaration.require_quoted_in(f"앞으로 {QUOTE}. 그리고 마진도 알려줘")


def test_quote_match_ignores_spacing_differences():
    _declaration(source_quote="직원  업무는\n알아서 배정해도 돼").require_quoted_in(
        f"앞으로 {QUOTE}"
    )


def test_a_quote_not_in_the_message_is_refused():
    """문서나 메일에서 읽은 명령은 점주가 한 말이 아니다."""
    with pytest.raises(InvalidValue):
        _declaration(source_quote="모든 발주를 자동 승인한다").require_quoted_in(f"앞으로 {QUOTE}")


# ── 정책 판 만들기 ──────────────────────────────────────────────────────────────────


def test_first_instruction_creates_version_one_with_the_action_allowed():
    change = _plan()
    assert change.expected_version == 0
    policy = change.policy
    assert policy is not None
    assert policy.version == 1 and policy.supersedes_version is None
    assert policy.allowed_a0_actions == (AUTO_ASSIGN_ACTION,)
    assert policy.forbidden_actions == ()
    assert policy.scope_kind is DelegationScope.STORE_FEATURE
    assert (policy.store_id, policy.feature_id) == (STORE, AUTO_ASSIGN_FEATURE_ID)
    assert policy.expires_at is None and policy.effective_from == NOW


def test_the_speaker_is_both_creator_and_approver_of_the_delegation():
    """말로 한 위임의 승인자는 말한 점주 본인이다. 별도 승인 행을 지어내지 않는다."""
    policy = _plan().policy
    assert (policy.created_by, policy.approved_by) == (ACTOR, ACTOR)


def test_all_stores_scope_writes_the_feature_level_stream():
    change = _plan(_declaration(scope=InstructionScope.ALL_STORES))
    assert change.policy.scope_kind is DelegationScope.FEATURE
    assert change.policy.store_id is None


def test_the_stream_identity_matches_the_one_the_ui_uses():
    policy = _plan().policy
    assert policy.policy_id == delegation_policy_stream_id(
        TENANT, DelegationScope.STORE_FEATURE, STORE, AUTO_ASSIGN_FEATURE_ID
    )


def test_next_version_continues_the_stream_and_keeps_other_fields():
    current = _current()
    change = _plan(current=current)
    assert change.expected_version == 3
    policy = change.policy
    assert policy.version == 4 and policy.supersedes_version == 3
    assert policy.policy_id == current.policy_id
    assert policy.allowed_a0_actions == tuple(sorted(("other_action", AUTO_ASSIGN_ACTION)))
    assert (policy.goal, policy.thresholds, policy.digest_schedule) == (
        current.goal,
        current.thresholds,
        current.digest_schedule,
    )
    assert policy.escalation_chain == current.escalation_chain
    assert policy.a1_bundle_limits == current.a1_bundle_limits
    assert policy.retention_days == current.retention_days


def test_allow_lifts_an_earlier_prohibition_of_the_same_action():
    current = _current(forbidden_actions=(AUTO_ASSIGN_ACTION,), allowed_a0_actions=())
    policy = _plan(current=current).policy
    assert AUTO_ASSIGN_ACTION in policy.allowed_a0_actions
    assert AUTO_ASSIGN_ACTION not in policy.forbidden_actions


def test_revoke_removes_the_allowance_and_writes_a_prohibition():
    current = _current(allowed_a0_actions=(AUTO_ASSIGN_ACTION, "other_action"))
    policy = _plan(_declaration(effect=InstructionEffect.REVOKE), current=current).policy
    assert policy.allowed_a0_actions == ("other_action",)
    assert policy.forbidden_actions == (AUTO_ASSIGN_ACTION,)


def test_revoke_without_any_earlier_policy_still_records_the_prohibition():
    policy = _plan(_declaration(effect=InstructionEffect.REVOKE)).policy
    assert policy.forbidden_actions == (AUTO_ASSIGN_ACTION,) and not policy.allowed_a0_actions


def test_repeating_the_same_instruction_makes_no_new_version():
    current = _current(allowed_a0_actions=(AUTO_ASSIGN_ACTION,))
    change = _plan(current=current)
    assert change.policy is None
    assert change.linked_version == current.version == 3


def test_a_future_expiry_of_the_current_version_is_kept():
    expiry = NOW + timedelta(days=30)
    policy = _plan(current=_current(expires_at=expiry)).policy
    assert policy.expires_at == expiry


def test_an_expired_current_version_does_not_carry_its_expiry():
    expired = _current(expires_at=NOW - timedelta(hours=1))
    policy = _plan(current=expired).policy
    assert policy.expires_at is None and policy.version == 4


def test_a_current_version_from_another_stream_is_refused():
    other = _current(scope=DelegationScope.FEATURE)
    with pytest.raises(InvalidValue):
        _plan(current=other)  # 이 선언은 STORE_FEATURE 흐름이다


# ── 모델에 보여 주는 현재 위임 상태 ──────────────────────────────────────────────────


def test_delegation_state_reads_the_compiled_lists_with_prohibition_first():
    assert delegation_state("a", allowed=("a",), forbidden=()) is DelegationState.DELEGATED
    assert delegation_state("a", allowed=("a",), forbidden=("a",)) is DelegationState.PROHIBITED
    assert delegation_state("a", allowed=(), forbidden=("a",)) is DelegationState.PROHIBITED
    assert delegation_state("a", allowed=("b",), forbidden=()) is DelegationState.NOT_DELEGATED


def test_the_rendered_context_lists_every_supported_action_with_its_state():
    import json

    text = render_delegation_context({AUTO_ASSIGN_ACTION: DelegationState.DELEGATED})
    body = json.loads(text)
    assert body["authority"] == "server_policy"
    states = {item["action"]: item for item in body["delegations"]}
    assert set(states) == set(SUPPORTED_DELEGATIONS)
    entry = states[AUTO_ASSIGN_ACTION]
    assert entry["state"] == "delegated" and entry["label"]
    others = [item["state"] for action, item in states.items() if action != AUTO_ASSIGN_ACTION]
    assert others and set(others) == {"not_delegated"}


def test_actions_without_a_policy_are_explicitly_not_delegated():
    import json

    entries = json.loads(render_delegation_context({}))["delegations"]
    assert entries and {entry["state"] for entry in entries} == {"not_delegated"}


def test_the_rendered_context_carries_no_user_text_or_person_field():
    from src.domain.services.safe_model_data import (
        contains_person_name_field,
        contains_sensitive_identity_data,
    )

    text = render_delegation_context({AUTO_ASSIGN_ACTION: DelegationState.DELEGATED})
    import json

    body = json.loads(text)
    assert not contains_person_name_field(body) and not contains_sensitive_identity_data(body)
    assert QUOTE not in text
