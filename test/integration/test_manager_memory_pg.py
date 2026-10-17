"""PLAN_70 A1: actual agent_store, owner approval Inbox, RLS and forgetting."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
from langchain.agents.middleware.types import ModelRequest
from langchain_core.messages import HumanMessage, SystemMessage
from src.application.use_cases.manager_memory import ManagerMemoryService
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_memory import MemoryStatus
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import PermissionDenied
from src.domain.services.approval_proposal_identity import AGENT_PROPOSER_ACTOR_ID
from src.infrastructure.agents.middleware.manager_reference_context import (
    ManagerReferenceContextMiddleware,
)
from src.infrastructure.agents.store_seam import PostgresTenantStore
from src.infrastructure.api.product_approvals import PostgresProductApprovalService
from src.infrastructure.persistence.manager_memory import PostgresManagerMemoryRepository
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.support.models import ScriptedChatModel, final_message

pytestmark = pytest.mark.integration
OWNER = "33333333-3333-3333-3333-333333333333"
MANAGER = "44444444-4444-4444-4444-444444444444"
HQ = "66666666-6666-6666-6666-666666666666"
STORE_A2 = "cccccccc-1111-1111-1111-111111111111"


@pytest.fixture(autouse=True)
def memberships(seed_tenants, pg_admin):
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A2')", (STORE_A2, DB_TENANT_A)
    )
    for tenant in (DB_TENANT_A, DB_TENANT_B):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,NULL,'owner','active')",
            (str(uuid4()), tenant, OWNER),
        )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'store_manager','active')",
        (str(uuid4()), DB_TENANT_A, MANAGER, DB_STORE_A),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,NULL,'hq_admin','active')",
        (str(uuid4()), DB_TENANT_A, HQ),
    )


def access(tenant=DB_TENANT_A, store=DB_STORE_A):
    return ConversationAccess(tenant, OWNER, frozenset({store}), "owner")


def service(factory, clock=None):
    return ManagerMemoryService(
        PostgresManagerMemoryRepository(factory),
        retention_policy_ref="policy:manager-memory:test",
        retention_seconds=3600,
        clock=clock,
    )


def save(
    manager, *, text="월요일 휴무", category="store_fact", key="memory-test-one", store=DB_STORE_A
):
    return manager.save(
        access(store=store), store_id=store, text=text, category=category, idempotency_key=key
    )


def approve(factory, memory, *, actor=OWNER, role="owner", store=DB_STORE_A):
    inbox = PostgresProductApprovalService(factory)
    identity = ProductIdentity(DB_TENANT_A, actor, role, store)
    proposal = next(
        item
        for item in inbox.list_pending(identity)
        if item["id"] == f"proposal:{memory.approval_id}"
    )
    assert proposal["requester_actor_id"] == AGENT_PROPOSER_ACTOR_ID
    assert proposal["action_preview"] == f"매장 행동 규칙 기억: {memory.text}"
    inbox.decide(identity, proposal["id"], "approve", proposal["preview_hash"])


def test_facts_survive_new_repository_instances_and_mask_before_all_persistence(
    app_conn_factory, pg_admin
):
    memory = save(service(app_conn_factory), text="연락 010-1234-5678")
    again = service(app_conn_factory).list(access(), store_id=DB_STORE_A)
    assert again[0].memory_id == memory.memory_id
    assert "010-1234-5678" not in again[0].text
    rows = pg_admin.execute("SELECT value::text AS body FROM agent_store").fetchall()
    assert all("010-1234-5678" not in row["body"] for row in rows)
    audits = pg_admin.execute("SELECT action,diff_ref FROM audit_log").fetchall()
    assert any(row["action"] == "manager.memory.saved" for row in audits)
    assert all("010-1234-5678" not in row["diff_ref"] for row in audits)


@pytest.mark.security
def test_tenant_rls_and_explicit_store_scope_remain_effective(app_conn_factory):
    manager = service(app_conn_factory)
    memory = save(manager)
    second = save(manager, text="다른 매장 기억", key="memory-second-store", store=STORE_A2)
    assert [item.memory_id for item in manager.list(access(), store_id=DB_STORE_A)] == [
        memory.memory_id
    ]
    assert [item.memory_id for item in manager.list(access(store=STORE_A2), store_id=STORE_A2)] == [
        second.memory_id
    ]
    tenant_b = PostgresTenantStore(app_conn_factory, scope=GucTenantScope(DB_TENANT_B))
    assert tenant_b.get(("manager_memory", DB_STORE_A), memory.memory_id) is None
    assert (
        service(app_conn_factory).list(access(DB_TENANT_B, DB_STORE_B), store_id=DB_STORE_B) == ()
    )
    with pytest.raises(PermissionDenied):
        service(app_conn_factory).list(access(DB_TENANT_B, DB_STORE_A), store_id=DB_STORE_A)


@pytest.mark.security
def test_revoked_membership_blocks_reads_and_identical_write_replays(app_conn_factory, pg_admin):
    manager = service(app_conn_factory)
    save(manager)
    pg_admin.execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (DB_TENANT_A, OWNER),
    )
    with pytest.raises(PermissionDenied):
        save(manager)
    with pytest.raises(PermissionDenied):
        manager.context(access(), store_id=DB_STORE_A)


def test_rules_enter_context_only_after_the_actual_owner_inbox_approval(app_conn_factory, pg_admin):
    manager = service(app_conn_factory)
    memory = save(manager, category="behavior_rule", text="직원 연락은 오후에 합니다")
    assert memory.status is MemoryStatus.PENDING_APPROVAL
    assert memory.text not in manager.context(access(), store_id=DB_STORE_A)
    approve(app_conn_factory, memory)
    assert memory.text in manager.context(access(), store_id=DB_STORE_A)
    row = pg_admin.execute(
        "SELECT proposer,actor_id,diff,decided_by FROM pending_writes WHERE id=%s",
        (memory.approval_id,),
    ).fetchone()
    assert row["proposer"] == row["actor_id"] == AGENT_PROPOSER_ACTOR_ID
    assert row["diff"]["acting_for_actor_id"] == row["decided_by"] == OWNER
    assert pg_admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0


@pytest.mark.security
def test_store_manager_and_reserved_agent_cannot_approve_owner_memory(app_conn_factory):
    memory = save(service(app_conn_factory), category="behavior_rule", text="직원 연락은 오후")
    inbox = PostgresProductApprovalService(app_conn_factory)
    assert all(
        item["id"] != f"proposal:{memory.approval_id}"
        for item in inbox.list_pending(
            ProductIdentity(DB_TENANT_A, MANAGER, "store_manager", DB_STORE_A)
        )
    )
    for actor, role in ((MANAGER, "store_manager"), (AGENT_PROPOSER_ACTOR_ID, "owner")):
        for decision in ("approve", "reject"):
            with pytest.raises(PermissionDenied):
                inbox.decide(
                    ProductIdentity(DB_TENANT_A, actor, role, DB_STORE_A),
                    f"proposal:{memory.approval_id}",
                    decision,
                    memory.preview_hash,
                )


def test_hq_can_review_and_approve_behavior_memory(app_conn_factory):
    manager = service(app_conn_factory)
    memory = save(manager, category="behavior_rule", text="HQ도 검토하는 규칙")
    approve(app_conn_factory, memory, actor=HQ, role="hq_admin")
    assert memory.text in manager.context(access(), store_id=DB_STORE_A)


def test_editing_a_rule_requires_new_approval_and_stale_writes_are_rejected(
    app_conn_factory, pg_admin
):
    manager = service(app_conn_factory)
    original = save(manager, category="behavior_rule", text="오후에 연락")
    approve(app_conn_factory, original)
    revised = manager.save(
        access(),
        store_id=DB_STORE_A,
        memory_id=original.memory_id,
        category="behavior_rule",
        text="오전에 연락",
        expected_version=1,
        idempotency_key="memory-rule-edit",
    )
    assert revised.approval_id != original.approval_id
    assert original.text not in manager.context(access(), store_id=DB_STORE_A)
    assert revised.text not in manager.context(access(), store_id=DB_STORE_A)
    assert (
        pg_admin.execute(
            "SELECT 1 FROM pending_writes WHERE id=%s", (original.approval_id,)
        ).fetchone()
        is None
    )
    with pytest.raises(ManagerContractConflict):
        manager.save(
            access(),
            store_id=DB_STORE_A,
            memory_id=original.memory_id,
            category="behavior_rule",
            text="오후 다시",
            expected_version=1,
            idempotency_key="memory-stale-edit",
        )
    with pytest.raises(ManagerContractConflict):
        manager.save(
            access(),
            store_id=DB_STORE_A,
            memory_id=original.memory_id,
            category="store_fact",
            text="행동 규칙을 사실로",
            expected_version=2,
            idempotency_key="memory-category-bypass",
        )
    approve(app_conn_factory, revised)
    assert revised.text in manager.context(access(), store_id=DB_STORE_A)


def test_forgetting_removes_content_and_preview_and_a_replay_never_resurrects_it(
    app_conn_factory, pg_admin
):
    manager = service(app_conn_factory)
    memory = save(manager, category="behavior_rule", text="잊을 고유 내용")
    approve(app_conn_factory, memory)
    forgotten = manager.forget(
        access(),
        store_id=DB_STORE_A,
        memory_id=memory.memory_id,
        expected_version=1,
        idempotency_key="memory-forget",
    )
    assert forgotten.status is MemoryStatus.FORGOTTEN and forgotten.text == ""
    assert manager.list(access(), store_id=DB_STORE_A) == ()
    assert (
        save(manager, category="behavior_rule", text="잊을 고유 내용").status
        is MemoryStatus.FORGOTTEN
    )
    assert (
        pg_admin.execute(
            "SELECT 1 FROM pending_writes WHERE id=%s", (memory.approval_id,)
        ).fetchone()
        is None
    )
    rows = pg_admin.execute("SELECT value::text AS body FROM agent_store").fetchall()
    assert all("잊을 고유 내용" not in row["body"] for row in rows)
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM audit_log WHERE action='manager.memory.forgotten'"
        ).fetchone()["n"]
        == 1
    )


def test_expiry_physically_removes_content_without_current_owner_membership(
    app_conn_factory, pg_admin
):
    memory = save(service(app_conn_factory), category="behavior_rule", text="기한 뒤 파기할 내용")
    pg_admin.execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (DB_TENANT_A, OWNER),
    )
    future = memory.expires_at + timedelta(seconds=1)
    repo = PostgresManagerMemoryRepository(app_conn_factory)
    assert repo.purge_expired_for_tenant(tenant_id=DB_TENANT_A, now=future) == 1
    assert repo.purge_expired_for_tenant(tenant_id=DB_TENANT_A, now=future) == 0
    row = pg_admin.execute(
        "SELECT value FROM agent_store WHERE key=%s", (memory.memory_id,)
    ).fetchone()
    assert row["value"]["text"] == "" and row["value"]["status"] == "forgotten"
    assert (
        pg_admin.execute(
            "SELECT 1 FROM pending_writes WHERE id=%s", (memory.approval_id,)
        ).fetchone()
        is None
    )


def test_same_idempotency_key_rejects_changed_content_without_duplicate_proposal(
    app_conn_factory, pg_admin
):
    manager = service(app_conn_factory)
    first = save(manager, category="behavior_rule", text="원래 내용")
    replay = save(manager, category="behavior_rule", text="원래 내용")
    assert first.memory_id == replay.memory_id and first.approval_id == replay.approval_id
    with pytest.raises(ManagerContractConflict):
        save(manager, category="behavior_rule", text="바뀐 내용")
    assert pg_admin.execute("SELECT count(*) AS n FROM pending_writes").fetchone()["n"] == 1


@pytest.mark.security
def test_approval_of_another_version_or_a_revoked_checker_is_not_context_authority(
    app_conn_factory, pg_admin
):
    manager = service(app_conn_factory)
    memory = save(manager, category="behavior_rule", text="승인된 내용")
    approve(app_conn_factory, memory)
    pg_admin.execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (DB_TENANT_A, OWNER),
    )
    checker = "55555555-5555-5555-5555-555555555555"
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status) "
        "VALUES (%s,%s,%s,'owner','active')",
        (str(uuid4()), DB_TENANT_A, checker),
    )
    new_access = ConversationAccess(DB_TENANT_A, checker, frozenset({DB_STORE_A}), "owner")
    assert memory.text not in manager.context(new_access, store_id=DB_STORE_A)


@pytest.mark.parametrize(
    "condition,expected",
    [
        ("rejected", "rejected"),
        ("checker_revoked", "stale"),
        ("missing_record", "stale"),
    ],
)
def test_reapproval_uses_a_new_version_and_only_applies_after_the_new_owner_decision(
    app_conn_factory,
    pg_admin,
    condition,
    expected,
):
    manager = service(app_conn_factory)
    memory = save(manager, category="behavior_rule", text="다시 검토할 원래 규칙")
    if condition == "rejected":
        PostgresProductApprovalService(app_conn_factory).decide(
            ProductIdentity(DB_TENANT_A, OWNER, "owner", DB_STORE_A),
            f"proposal:{memory.approval_id}",
            "reject",
            memory.preview_hash,
        )
    else:
        approve(app_conn_factory, memory)
        if condition == "checker_revoked":
            pg_admin.execute(
                "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
                (DB_TENANT_A, OWNER),
            )
        else:
            pg_admin.execute("DELETE FROM pending_writes WHERE id=%s", (memory.approval_id,))
    reviewer = ConversationAccess(DB_TENANT_A, HQ, frozenset({DB_STORE_A}), "hq_admin")
    current = manager.list(reviewer, store_id=DB_STORE_A)[0]
    assert current.review_status.value == expected
    assert current.status is MemoryStatus.PENDING_APPROVAL
    assert memory.text not in manager.context(reviewer, store_id=DB_STORE_A)
    revised = manager.save(
        reviewer,
        store_id=DB_STORE_A,
        memory_id=current.memory_id,
        category="behavior_rule",
        text=current.text,
        expected_version=current.version,
        idempotency_key="memory-reapproval-one",
    )
    assert revised.version == 2 and revised.text == memory.text
    assert revised.approval_id != memory.approval_id
    assert revised.preview_hash != memory.preview_hash
    assert revised.review_status.value == "pending"
    assert revised.text not in manager.context(reviewer, store_id=DB_STORE_A)
    approve(app_conn_factory, revised, actor=HQ, role="hq_admin")
    assert manager.list(reviewer, store_id=DB_STORE_A)[0].review_status.value == "approved"
    assert revised.text in manager.context(reviewer, store_id=DB_STORE_A)


@pytest.mark.security
@pytest.mark.parametrize("category", ["store_fact", "behavior_rule"])
@pytest.mark.parametrize("reader", ["list", "context"])
def test_memory_expiring_while_the_read_waits_for_store_lock_is_not_returned(
    app_conn_factory, pg_admin, category, reader
):
    manager = ManagerMemoryService(
        PostgresManagerMemoryRepository(app_conn_factory),
        retention_policy_ref="policy:manager-memory:lock-expiry-test",
        retention_seconds=5,
    )
    memory = save(manager, category=category, text="락 대기 중 만료할 기억")
    if category == "behavior_rule":
        approve(app_conn_factory, memory)
    read_started = Event()
    read_times = []

    def read_clock():
        current = datetime.now(UTC)
        read_times.append(current)
        read_started.set()
        return current

    waiting_manager = service(app_conn_factory, clock=read_clock)
    lock_key = f"manager-memory:{DB_TENANT_A}:{DB_STORE_A}"
    pg_admin.execute("SELECT pg_advisory_lock(hashtextextended(%s,0))", (lock_key,))
    with ThreadPoolExecutor(max_workers=1) as pool:
        try:
            pending = pool.submit(getattr(waiting_manager, reader), access(), store_id=DB_STORE_A)
            assert read_started.wait(timeout=5)
            assert read_times[0] < memory.expires_at
            deadline = monotonic() + 8
            while monotonic() < deadline:
                current = pg_admin.execute("SELECT clock_timestamp() AS at").fetchone()["at"]
                if current >= memory.expires_at:
                    break
                sleep(0.02)
            else:
                pytest.fail("database clock did not reach the memory expiration")
            assert not pending.done(), "the memory read must wait on the actual store lock"
        finally:
            pg_admin.execute("SELECT pg_advisory_unlock(hashtextextended(%s,0))", (lock_key,))
        result = pending.result(timeout=5)
        if reader == "list":
            assert result == ()
        else:
            assert memory.text not in result
        row = pg_admin.execute(
            "SELECT value FROM agent_store WHERE key=%s", (memory.memory_id,)
        ).fetchone()
        assert row["value"]["status"] == "forgotten" and row["value"]["text"] == ""
        if memory.approval_id:
            assert (
                pg_admin.execute(
                    "SELECT 1 FROM pending_writes WHERE id=%s", (memory.approval_id,)
                ).fetchone()
                is None
            )


def next_run_memory_prompt(manager, acc, store_id, question="오늘 영업을 확인해 주세요."):
    """Builds the memory text that a new manager run puts into its model prompt.

    The loader matches the one the composition root installs for owner and hq_admin
    runs (`manager_agent.load_memory`) and the middleware is the real one, so the
    returned text is the actual `<manager_memory>` block of the next model call.
    """
    layer = ManagerReferenceContextMiddleware(
        prepared_at=datetime.now(UTC),
        assert_runnable=lambda: None,
        memory_loader=lambda query: str(manager.context(acc, store_id=store_id, query=query)),
    )
    request = ModelRequest(
        model=ScriptedChatModel(responses=[final_message("ok")], calls=[]),
        messages=[HumanMessage(content=question)],
        system_message=SystemMessage(content="매니저입니다."),
        state={"messages": []},
        runtime=None,
    )
    seen = []
    layer.wrap_model_call(request, lambda value: seen.append(value))
    text = seen[-1].system_message.text
    return text[text.index("<manager_memory>") : text.index("</manager_memory>")]


#: 아래 시험의 기억 세 건과 모두 낱말이 겹치는 질문이다. 기억은 질문으로 고르기 때문이다.
ALL_FACTS_QUESTION = "휴무 날짜와 주차 위치, 보고 방식을 알려줘"


def test_next_run_prompt_has_only_the_corrected_value_and_not_forgotten_or_unapproved_text(
    app_conn_factory,
):
    manager = service(app_conn_factory)
    fact = save(manager, text="월요일 휴무", key="memory-corrected-fact")
    forgotten_fact = save(manager, text="주차는 건물 뒤편", key="memory-forgotten-fact")
    preference = save(
        manager, text="보고는 짧게", category="owner_preference", key="memory-preference"
    )
    rule = save(manager, category="behavior_rule", text="승인된 옛 규칙", key="memory-rule")
    approve(app_conn_factory, rule)
    save(manager, category="behavior_rule", text="승인 전 규칙", key="memory-unapproved-rule")
    before = next_run_memory_prompt(manager, access(), DB_STORE_A, ALL_FACTS_QUESTION)
    for kept in ("월요일 휴무", "주차는 건물 뒤편", "보고는 짧게", "승인된 옛 규칙"):
        assert kept in before
    assert "승인 전 규칙" not in before

    manager.save(
        access(),
        store_id=DB_STORE_A,
        memory_id=fact.memory_id,
        category="store_fact",
        text="화요일 휴무",
        expected_version=fact.version,
        idempotency_key="memory-correct-fact",
    )
    manager.forget(
        access(),
        store_id=DB_STORE_A,
        memory_id=forgotten_fact.memory_id,
        expected_version=forgotten_fact.version,
        idempotency_key="memory-forget-fact",
    )
    manager.save(
        access(),
        store_id=DB_STORE_A,
        memory_id=rule.memory_id,
        category="behavior_rule",
        text="수정한 새 규칙",
        expected_version=rule.version,
        idempotency_key="memory-correct-rule",
    )

    after = next_run_memory_prompt(manager, access(), DB_STORE_A, ALL_FACTS_QUESTION)
    assert "화요일 휴무" in after
    assert preference.text in after
    # The corrected fact keeps only its new value. The forgotten fact is gone. A rule
    # whose new version is not approved yet is neither the old nor the new instruction.
    gone_texts = (
        "월요일 휴무",
        "주차는 건물 뒤편",
        "승인된 옛 규칙",
        "수정한 새 규칙",
        "승인 전 규칙",
    )
    for gone in gone_texts:
        assert gone not in after
    # A forgotten entry must not stay as an empty shell either. The correction keeps one
    # entry with its id, and an unapproved rule has no entry at all.
    assert forgotten_fact.memory_id not in after and rule.memory_id not in after
    assert after.count(fact.memory_id) == 1


def test_a_corrected_rule_enters_the_next_run_prompt_only_after_its_new_approval(
    app_conn_factory,
):
    manager = service(app_conn_factory)
    original = save(manager, category="behavior_rule", text="오후에 연락")
    approve(app_conn_factory, original)
    assert "오후에 연락" in next_run_memory_prompt(manager, access(), DB_STORE_A)
    revised = manager.save(
        access(),
        store_id=DB_STORE_A,
        memory_id=original.memory_id,
        category="behavior_rule",
        text="오전에 연락",
        expected_version=1,
        idempotency_key="memory-rule-edit-prompt",
    )
    pending = next_run_memory_prompt(manager, access(), DB_STORE_A)
    assert "오후에 연락" not in pending and "오전에 연락" not in pending
    approve(app_conn_factory, revised)
    approved = next_run_memory_prompt(manager, access(), DB_STORE_A)
    assert "오전에 연락" in approved and "오후에 연락" not in approved


@pytest.mark.security
def test_one_store_run_prompt_never_carries_the_same_owners_memory_of_another_store(
    app_conn_factory,
):
    manager = service(app_conn_factory)
    a_fact = save(manager, text="가게A 단골 구역", key="memory-a-fact")
    a_rule = save(manager, category="behavior_rule", text="가게A 승인 규칙", key="memory-a-rule")
    approve(app_conn_factory, a_rule)
    b_fact = save(manager, text="가게A2 전용 비밀", key="memory-a2-fact", store=STORE_A2)
    b_rule = save(
        manager,
        category="behavior_rule",
        text="가게A2 승인 규칙",
        key="memory-a2-rule",
        store=STORE_A2,
    )
    approve(app_conn_factory, b_rule, store=STORE_A2)
    # The owner may hold both stores in scope. The run is still bound to a single store.
    both = ConversationAccess(DB_TENANT_A, OWNER, frozenset({DB_STORE_A, STORE_A2}), "owner")

    # 🔒 질문이 두 가게의 기억 낱말을 모두 담는다. 그래야 다른 가게 기억이 빠지는 이유가
    #    '질문과 무관해서'가 아니라 '가게가 달라서'임을 이 시험이 증명한다.
    question = f"{a_fact.text} {a_rule.text} {b_fact.text} {b_rule.text}"
    for acc in (access(), both):
        prompt_a = next_run_memory_prompt(manager, acc, DB_STORE_A, question)
        assert a_fact.text in prompt_a and a_rule.text in prompt_a
        assert b_fact.text not in prompt_a and b_rule.text not in prompt_a
        assert STORE_A2 not in prompt_a
    for acc in (access(store=STORE_A2), both):
        prompt_b = next_run_memory_prompt(manager, acc, STORE_A2, question)
        assert b_fact.text in prompt_b and b_rule.text in prompt_b
        assert a_fact.text not in prompt_b and a_rule.text not in prompt_b
        assert DB_STORE_A not in prompt_b


@pytest.mark.security
def test_one_tenant_run_prompt_never_carries_memory_of_the_owners_other_tenant(
    app_conn_factory,
):
    manager = service(app_conn_factory)
    a_fact = save(manager, text="사업자A 기억", key="memory-tenant-a-prompt")
    b_access = access(DB_TENANT_B, DB_STORE_B)
    b_fact = manager.save(
        b_access,
        store_id=DB_STORE_B,
        text="사업자B 기억",
        category="store_fact",
        idempotency_key="memory-tenant-b-prompt",
    )
    question = f"{a_fact.text} {b_fact.text}"
    prompt_a = next_run_memory_prompt(manager, access(), DB_STORE_A, question)
    prompt_b = next_run_memory_prompt(manager, b_access, DB_STORE_B, question)
    assert a_fact.text in prompt_a and b_fact.text not in prompt_a
    assert b_fact.text in prompt_b and a_fact.text not in prompt_b


def test_the_next_run_prompt_keeps_the_approved_rule_and_leaves_out_unrelated_memory(
    app_conn_factory,
):
    """무관한 기억이 많아도 승인된 규칙은 남고, 관련 없는 사실은 문맥에 들어가지 않는다(RM-04)."""
    manager = service(app_conn_factory)
    rule = save(
        manager, category="behavior_rule", text="직원 연락은 오후에만", key="memory-sel-rule"
    )
    approve(app_conn_factory, rule)
    save(manager, text="라떼 원가는 잔당 1,200원", key="memory-sel-cost")
    for index in range(30):
        save(manager, text=f"무관한 가게 메모 {index} 번 항목", key=f"memory-sel-noise-{index}")

    unrelated = next_run_memory_prompt(manager, access(), DB_STORE_A, "오늘 날씨는 어떤가요")
    assert "직원 연락은 오후에만" in unrelated
    assert "라떼 원가" not in unrelated and "무관한 가게 메모" not in unrelated
    assert '"total_active": 32' in unrelated and "memory_query" in unrelated

    related = next_run_memory_prompt(manager, access(), DB_STORE_A, "라떼 원가를 알려줘")
    assert "직원 연락은 오후에만" in related and "라떼 원가는 잔당 1,200원" in related
    assert "무관한 가게 메모" not in related
