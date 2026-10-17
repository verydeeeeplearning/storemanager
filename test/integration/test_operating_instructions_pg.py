"""점주의 구두 지시가 실제 DB에서 위임 정책 판과 감사 기록으로 함께 저장된다 (PLAN71 R1-A).

## 무엇을 확인하나

- 허용 지시가 정책 판 하나와 감사 기록 하나를 만들고, 기존 소비 경로가 읽는 합성 결과에 나타난다.
- 같은 호출, 같은 메시지의 되풀이, 새 run의 재처리가 판을 두 번 쌓지 않는다.
- 점주가 하지 않은 말(원문에 없는 인용), 지원하지 않는 행동, 권한 없는 역할은 정책을 바꾸지 못한다.
- 감사 기록 쓰기가 실패하면 정책 판도 남지 않는다(한 트랜잭션).
- 화면이 만든 판 위에 이어 쌓이고, 철회는 허용을 걷고 금지를 쓴다.
"""

from dataclasses import asdict, replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.entities.operating_instruction import (
    InstructionEffect,
    InstructionOutcome,
    InstructionScope,
    OperatingInstructionDeclaration,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.delegation_policy import (
    DelegationScope,
    create_delegation_policy_version,
    delegation_policy_stream_id,
)
from src.domain.services.manager_agent_policy import compile_manager_internal_authority
from src.domain.services.manager_workload_catalog import MANAGER_AGENT_TOOL_NAMES
from src.domain.services.task_auto_assignment import AUTO_ASSIGN_ACTION, AUTO_ASSIGN_FEATURE_ID
from src.infrastructure.kernel.policy_hook import TOOL_SPECS
from src.infrastructure.persistence.delegation_policy_repository import (
    PostgresDelegationPolicyRepository,
)
from src.infrastructure.persistence.operating_instructions import (
    AUDIT_ACTION,
    PostgresOperatingInstructions,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.builders import make_policy
from test.integration.test_manager_agent_publication_pg import live_context
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups

pytestmark = pytest.mark.integration

#: 시험용 점주 메시지의 본문이다(`build_conversation_env`가 정한다). 인용은 이 안의 문장이다.
QUOTE = "메뉴 원가를 확인해 주세요"


@pytest.fixture
def recorded_env(wakeups, env, monkeypatch):
    specs = [TOOL_SPECS[name] for name in MANAGER_AGENT_TOOL_NAMES]

    def policy(_cursor, identity, **_kwargs):
        authority = compile_manager_internal_authority(identity, specs)
        return make_policy(
            tenant_id=env["access"].tenant_id,
            allowed_tools={spec.name: spec.action_risk_tier.value for spec in specs},
            budget_caps={
                "max_turns": 40,
                "step_budget": 400,
                "max_input_tokens": 20_000,
                "max_output_tokens": 20_000,
                "max_cost_krw": 10_000,
                "max_no_progress_turns": 20,
                "max_repeated_tool_calls": 30,
            },
            **asdict(authority),
        )

    monkeypatch.setattr(wakeups._runs._policy_provider, "snapshot_from_cursor", policy)
    ctx = live_context(wakeups, env)
    return PostgresOperatingInstructions(wakeups), ctx, env


def declaration(**changes):
    values = dict(
        action=AUTO_ASSIGN_ACTION,
        effect=InstructionEffect.ALLOW,
        scope=InstructionScope.THIS_STORE,
        source_quote=QUOTE,
    )
    values.update(changes)
    return OperatingInstructionDeclaration(**values)


def record(value, *, call_id="call-one", **changes):
    recorder, ctx, env = value
    return recorder.record(
        ctx,
        changes.pop("access", env["access"]),
        declaration=changes.pop("declaration", declaration()),
        tool_call_id=call_id,
    )


def store_of(env):
    return env["seeds"]["store_a"]


def count(env, table, where="true"):
    # 표 이름과 조건은 시험이 정한 상수이며 모델이나 요청 값이 아니다.
    return env["admin"].execute(f"SELECT count(*) n FROM {table} WHERE {where}").fetchone()["n"]


def compiled(env, *, store=True):
    return PostgresDelegationPolicyRepository(env["app"]).compile(
        tenant_id=env["access"].tenant_id,
        store_id=store_of(env) if store else None,
        feature_id=AUTO_ASSIGN_FEATURE_ID,
        now=datetime.now(UTC),
        scope=GucTenantScope(env["access"].tenant_id),
    )


def audit_rows(env):
    return (
        env["admin"]
        .execute(
            "SELECT id::text AS id, actor_id::text AS actor_id, target, diff_ref FROM audit_log "
            "WHERE action=%s",
            (AUDIT_ACTION,),
        )
        .fetchall()
    )


def test_an_allow_instruction_becomes_one_policy_version_and_one_audit_record(recorded_env):
    _, ctx, env = recorded_env
    receipt = record(recorded_env)
    assert receipt.outcome is InstructionOutcome.APPLIED and receipt.policy_version == 1
    assert not receipt.replayed and receipt.label
    assert AUTO_ASSIGN_ACTION in compiled(env).allowed_a0_actions
    [row] = audit_rows(env)
    assert row["id"] == receipt.instruction_id and row["actor_id"] == env["access"].actor_id
    assert row["target"] == env["message"].message_id
    assert QUOTE in row["diff_ref"] and ctx.identity.run_id in row["diff_ref"]
    version = (
        env["admin"]
        .execute(
            "SELECT created_by, approved_by, scope_kind, store_id::text AS store_id "
            "FROM delegation_policy_versions"
        )
        .fetchone()
    )
    assert version["created_by"] == version["approved_by"] == env["access"].actor_id
    assert (version["scope_kind"], version["store_id"]) == ("STORE_FEATURE", store_of(env))


def test_the_same_call_is_replayed_without_a_new_version(recorded_env):
    _, _, env = recorded_env
    first = record(recorded_env)
    again = record(recorded_env)
    assert again.replayed and again.instruction_id == first.instruction_id
    assert (count(env, "delegation_policy_versions"), len(audit_rows(env))) == (1, 1)


def test_a_new_run_reprocessing_the_same_message_adds_nothing(recorded_env):
    _, _, env = recorded_env
    first = record(recorded_env, call_id="call-one")
    again = record(recorded_env, call_id="call-from-another-run")
    assert again.replayed and again.instruction_id == first.instruction_id
    assert count(env, "delegation_policy_versions") == 1


def test_a_different_statement_for_the_same_action_in_one_message_conflicts(recorded_env):
    _, _, env = recorded_env
    record(recorded_env)
    with pytest.raises(ManagerContractConflict):
        record(recorded_env, declaration=declaration(effect=InstructionEffect.REVOKE))
    assert count(env, "delegation_policy_versions") == 1


def test_words_the_owner_did_not_say_change_nothing(recorded_env):
    _, _, env = recorded_env
    with pytest.raises(InvalidValue):
        record(recorded_env, declaration=declaration(source_quote="모든 발주를 자동 승인한다"))
    assert (count(env, "delegation_policy_versions"), len(audit_rows(env))) == (0, 0)


def test_an_unsupported_action_is_recorded_but_never_becomes_a_policy(recorded_env):
    _, _, env = recorded_env
    receipt = record(recorded_env, declaration=declaration(action="order_from_supplier"))
    assert receipt.outcome is InstructionOutcome.UNSUPPORTED
    assert receipt.policy_version is None and receipt.label is None
    assert count(env, "delegation_policy_versions") == 0
    assert AUTO_ASSIGN_ACTION not in compiled(env).allowed_a0_actions
    [row] = audit_rows(env)
    assert '"outcome":"unsupported"' in row["diff_ref"]


@pytest.mark.parametrize("role", ["store_manager", "staff", "auditor"])
def test_a_role_that_cannot_delegate_changes_nothing(recorded_env, role):
    _, _, env = recorded_env
    with pytest.raises(PermissionDenied):
        record(recorded_env, access=replace(env["access"], role=role))
    assert (count(env, "delegation_policy_versions"), len(audit_rows(env))) == (0, 0)


def test_a_store_outside_the_speakers_access_changes_nothing(recorded_env):
    _, _, env = recorded_env
    narrowed = replace(env["access"], authorized_store_ids=frozenset({str(uuid4())}))
    with pytest.raises(PermissionDenied):
        record(recorded_env, access=narrowed)
    assert count(env, "delegation_policy_versions") == 0


def test_a_failed_audit_write_leaves_no_policy_version_behind(recorded_env):
    """두 쓰기는 한 트랜잭션이다. 감사 기록이 실패하면 정책 판도 남지 않는다."""
    _, _, env = recorded_env
    first = record(recorded_env)
    # 같은 id의 다른 종류 기록으로 바꿔 두 번째 지시의 감사 쓰기가 기본 키 충돌로 실패하게 한다.
    # 첫 번째 지시와 달리 철회라서 정책 판 쓰기가 먼저 성공한 뒤에 충돌한다.
    env["admin"].execute(
        "UPDATE audit_log SET action='other.event' WHERE id=%s", (first.instruction_id,)
    )
    with pytest.raises(ManagerContractConflict):
        record(recorded_env, declaration=declaration(effect=InstructionEffect.REVOKE), call_id="x")
    assert count(env, "delegation_policy_versions") == 1
    assert AUTO_ASSIGN_ACTION in compiled(env).allowed_a0_actions


def test_all_stores_scope_writes_the_feature_level_stream(recorded_env):
    _, _, env = recorded_env
    record(recorded_env, declaration=declaration(scope=InstructionScope.ALL_STORES))
    row = (
        env["admin"]
        .execute("SELECT scope_kind, store_id FROM delegation_policy_versions")
        .fetchone()
    )
    assert (row["scope_kind"], row["store_id"]) == ("FEATURE", None)
    assert AUTO_ASSIGN_ACTION in compiled(env, store=False).allowed_a0_actions
    assert AUTO_ASSIGN_ACTION in compiled(env).allowed_a0_actions


def test_a_revoke_continues_the_stream_the_screen_started(recorded_env):
    """화면이 만든 판 위에 말로 한 철회가 이어 쌓이고, 다른 허용은 남는다."""
    _, _, env = recorded_env
    tenant, store = env["access"].tenant_id, store_of(env)
    screen = create_delegation_policy_version(
        policy_id=delegation_policy_stream_id(
            tenant, DelegationScope.STORE_FEATURE, store, AUTO_ASSIGN_FEATURE_ID
        ),
        tenant_id=tenant,
        scope_kind=DelegationScope.STORE_FEATURE,
        store_id=store,
        feature_id=AUTO_ASSIGN_FEATURE_ID,
        version=1,
        goal="화면에서 만든 위임",
        thresholds=None,
        digest_schedule=(),
        escalation_chain=("owner",),
        allowed_a0_actions=(AUTO_ASSIGN_ACTION, "other_action"),
        a1_bundle_limits=None,
        forbidden_actions=(),
        retention_days=None,
        effective_from=datetime.now(UTC),
        expires_at=None,
        created_by=env["access"].actor_id,
        approved_by=env["access"].actor_id,
        supersedes_version=None,
    )
    PostgresDelegationPolicyRepository(env["app"]).create_version(
        screen,
        expected_version=0,
        idempotency_key="screen-created-v1",
        request_hash="c" * 64,
        scope=GucTenantScope(tenant),
    )
    receipt = record(recorded_env, declaration=declaration(effect=InstructionEffect.REVOKE))
    assert receipt.policy_version == 2
    policy = compiled(env)
    assert AUTO_ASSIGN_ACTION not in policy.allowed_a0_actions
    assert AUTO_ASSIGN_ACTION in policy.forbidden_actions
    assert "other_action" in policy.allowed_a0_actions
    assert count(env, "delegation_policy_versions") == 2


def test_repeating_an_allow_that_already_holds_links_the_current_version(recorded_env):
    """말해 준 것과 같은 상태이면 새 판을 만들지 않고 기존 판에 연결한다."""
    _, _, env = recorded_env
    record(recorded_env)
    env["admin"].execute("DELETE FROM audit_log WHERE action=%s", (AUDIT_ACTION,))
    receipt = record(recorded_env, call_id="again")
    assert receipt.policy_version == 1 and not receipt.replayed
    assert count(env, "delegation_policy_versions") == 1


# ── 모델에 보이는 현재 위임 상태 ─────────────────────────────────────────────────────


def state_of(loader, env):
    import json

    body = json.loads(loader.context(env["access"], store_id=store_of(env)))
    return body["delegations"][0]["state"]


def test_the_current_delegation_state_follows_the_policy_for_every_worker(recorded_env):
    """말로 한 위임이 곧바로 보이고, 새 worker(새 읽기 객체)도 같은 값을 읽는다(AUTO-05)."""
    from src.infrastructure.persistence.operating_instructions import PostgresCurrentDelegations

    _, _, env = recorded_env
    loader = PostgresCurrentDelegations(PostgresDelegationPolicyRepository(env["app"]))
    assert state_of(loader, env) == "not_delegated"
    record(recorded_env)
    assert state_of(loader, env) == "delegated"
    fresh = PostgresCurrentDelegations(PostgresDelegationPolicyRepository(env["app"]))
    assert state_of(fresh, env) == "delegated"


def test_a_later_prohibition_is_what_the_next_model_call_sees(recorded_env):
    from src.infrastructure.persistence.operating_instructions import PostgresCurrentDelegations

    _, _, env = recorded_env
    loader = PostgresCurrentDelegations(PostgresDelegationPolicyRepository(env["app"]))
    record(recorded_env)
    tenant, store = env["access"].tenant_id, store_of(env)
    prohibit = create_delegation_policy_version(
        policy_id=delegation_policy_stream_id(
            tenant, DelegationScope.STORE_FEATURE, store, AUTO_ASSIGN_FEATURE_ID
        ),
        tenant_id=tenant,
        scope_kind=DelegationScope.STORE_FEATURE,
        store_id=store,
        feature_id=AUTO_ASSIGN_FEATURE_ID,
        version=2,
        goal="화면에서 거둔 위임",
        thresholds=None,
        digest_schedule=(),
        escalation_chain=("owner",),
        allowed_a0_actions=(),
        a1_bundle_limits=None,
        forbidden_actions=(AUTO_ASSIGN_ACTION,),
        retention_days=None,
        effective_from=datetime.now(UTC),
        expires_at=None,
        created_by=env["access"].actor_id,
        approved_by=env["access"].actor_id,
        supersedes_version=1,
    )
    PostgresDelegationPolicyRepository(env["app"]).create_version(
        prohibit,
        expected_version=1,
        idempotency_key="screen-prohibit-v2",
        request_hash="d" * 64,
        scope=GucTenantScope(tenant),
    )
    assert state_of(loader, env) == "prohibited"


@pytest.mark.parametrize("role", ["store_manager", "staff", "auditor"])
def test_the_delegation_state_is_not_shown_to_roles_that_cannot_delegate(recorded_env, role):
    from src.infrastructure.persistence.operating_instructions import PostgresCurrentDelegations

    _, _, env = recorded_env
    loader = PostgresCurrentDelegations(PostgresDelegationPolicyRepository(env["app"]))
    with pytest.raises(PermissionDenied):
        loader.context(replace(env["access"], role=role), store_id=store_of(env))


def test_the_delegation_state_of_a_store_outside_the_speakers_access_is_refused(recorded_env):
    from src.infrastructure.persistence.operating_instructions import PostgresCurrentDelegations

    _, _, env = recorded_env
    loader = PostgresCurrentDelegations(PostgresDelegationPolicyRepository(env["app"]))
    with pytest.raises(PermissionDenied):
        loader.context(env["access"], store_id=str(uuid4()))


# ── 점주가 설정 화면에서 같은 내용을 확인한다 ────────────────────────────────────────


def test_the_settings_api_shows_what_the_owner_said(recorded_env):
    """도구가 '설정 화면에서 확인할 수 있다'고 안내하므로 그 화면의 API가 실제로 보여 준다."""
    from src.application.use_cases.product_actions import ProductIdentity
    from src.infrastructure.api.manager import PostgresManagerService

    _, _, env = recorded_env
    record(recorded_env)
    identity = ProductIdentity(env["access"].tenant_id, env["access"].actor_id, "owner")
    listing = PostgresManagerService(env["app"]).policies(
        identity, store_id=store_of(env), feature_id=AUTO_ASSIGN_FEATURE_ID
    )
    assert [(v.version, v.goal) for v in listing.versions] == [(1, "점주 구두 위임")]
    assert AUTO_ASSIGN_ACTION in listing.versions[0].allowed_a0_actions
    assert AUTO_ASSIGN_ACTION in listing.effective[0].allowed_a0_actions


# ── SEAM-01: 말로 한 위임이 실제 배정 경로의 근거가 된다 ─────────────────────────────────

SEAM_STAFF = "seam-staff-a"
SEAM_DUE = datetime(2026, 8, 25, 9, 0, tzinfo=UTC)


def test_a_spoken_delegation_is_the_basis_of_the_real_assignment_and_a_later_prohibition_stops_it(
    recorded_env,
):
    """점주의 말을 기록하는 실제 경로와 일감을 만드는 실제 경로를 한 시험에서 잇는다(SEAM-01).

    철회 순서 시험은 정책 판을 직접 쓰므로 말을 기록하는 경로를 지나지 않는다. 이 시험은
    말 → 정책 판 → 실제 배정 → 뒤이은 금지 → 배정 거절까지 같은 제품 경로로 확인한다.
    같은 메시지에서 허용을 뒤집는 말은 충돌로 거부되므로, 철회는 정책 판을 이어 쓰는 경로를 쓴다.
    """
    from src.application.use_cases.product_actions import ProductIdentity
    from src.infrastructure.api.operations import PostgresOperationsService

    _, _, env = recorded_env
    tenant, store = env["access"].tenant_id, store_of(env)
    env["admin"].execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'staff','active')",
        (str(uuid4()), tenant, SEAM_STAFF, store),
    )
    env["admin"].execute(
        "INSERT INTO work_sessions(id,tenant_id,store_id,session_id,staff_id,work_date,"
        "planned_start,planned_end,source) VALUES (%s,%s,%s,'session-seam',%s,'2026-08-25',"
        "'2026-08-25T06:00:00Z','2026-08-25T12:00:00Z','schedule')",
        (str(uuid4()), tenant, store, SEAM_STAFF),
    )
    service = PostgresOperationsService(env["app"])
    owner = ProductIdentity(tenant, env["access"].actor_id, "owner", store)

    def assign():
        return service.auto_assign_staff_task(
            owner, store_id=store, title="마감 점검", due_at=SEAM_DUE
        )

    before = assign()
    assert before["status"] == "refused" and before["refusal"] == "policy_absent"

    record(recorded_env)
    after = assign()
    assert after["status"] == "assigned" and after["item"]["assignee_id"] == SEAM_STAFF
    assert count(env, "staff_tasks") == 1

    prohibit = create_delegation_policy_version(
        policy_id=delegation_policy_stream_id(
            tenant, DelegationScope.STORE_FEATURE, store, AUTO_ASSIGN_FEATURE_ID
        ),
        tenant_id=tenant,
        scope_kind=DelegationScope.STORE_FEATURE,
        store_id=store,
        feature_id=AUTO_ASSIGN_FEATURE_ID,
        version=2,
        goal="뒤이어 거둔 위임",
        thresholds=None,
        digest_schedule=(),
        escalation_chain=("owner",),
        allowed_a0_actions=(),
        a1_bundle_limits=None,
        forbidden_actions=(AUTO_ASSIGN_ACTION,),
        retention_days=None,
        effective_from=datetime.now(UTC),
        expires_at=None,
        created_by=env["access"].actor_id,
        approved_by=env["access"].actor_id,
        supersedes_version=1,
    )
    PostgresDelegationPolicyRepository(env["app"]).create_version(
        prohibit,
        expected_version=1,
        idempotency_key="seam-prohibit-v2",
        request_hash="e" * 64,
        scope=GucTenantScope(tenant),
    )
    stopped = assign()
    assert stopped["status"] == "refused" and stopped["refusal"] == "policy_forbids"
    assert count(env, "staff_tasks") == 1, "금지 뒤에는 새 일감이 생기면 안 된다"
