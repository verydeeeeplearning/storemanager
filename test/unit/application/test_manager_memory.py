"""PLAN_70 5.12: store memory privacy, approval boundaries and retention."""

from datetime import UTC, datetime

import pytest
from src.application.use_cases.manager_memory import ManagerMemoryService
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_memory import ManagerMemory, MemoryCategory, MemoryStatus
from src.domain.errors import InvalidValue, PermissionDenied

TENANT = "11111111-1111-1111-1111-111111111111"
STORE = "aaaaaaaa-1111-1111-1111-111111111111"
ACTOR = "33333333-3333-3333-3333-333333333333"
NOW = datetime(2026, 10, 9, tzinfo=UTC)
ACCESS = ConversationAccess(TENANT, ACTOR, frozenset({STORE}), "owner")


class Repository:
    def __init__(self):
        self.saved = []

    def save(self, memory, access, **kwargs):
        self.saved.append((memory, access, kwargs))
        return memory

    def list(self, access, **kwargs):
        return tuple(item[0] for item in self.saved)


def service(repository):
    return ManagerMemoryService(
        repository,
        retention_policy_ref="policy:manager-memory:v1",
        retention_seconds=86400,
        clock=lambda: NOW,
    )


def test_fact_is_automatically_saved_but_identity_is_masked_before_the_port():
    repository = Repository()
    value = service(repository).save(
        ACCESS,
        store_id=STORE,
        category="store_fact",
        text="전화 010-1234-5678",
        idempotency_key="memory-fact-1",
    )
    assert "010-1234-5678" not in value.text
    assert value.status is MemoryStatus.ACTIVE
    assert repository.saved[0][0].text == value.text
    assert value.retention_policy_ref == "policy:manager-memory:v1"
    assert (value.expires_at - NOW).total_seconds() == 86400


def test_behaviour_rule_is_always_a_proposal_and_cannot_accept_model_approval():
    repository = Repository()
    value = service(repository).save(
        ACCESS,
        store_id=STORE,
        category="behavior_rule",
        text="직원 연락은 오후에 합니다",
        idempotency_key="memory-rule-1",
    )
    assert value.status is MemoryStatus.PENDING_APPROVAL
    assert value.approval_id is None
    with pytest.raises(TypeError):
        service(repository).save(
            ACCESS,
            store_id=STORE,
            category="behavior_rule",
            text="규칙",
            idempotency_key="memory-rule-2",
            approved=True,
        )


@pytest.mark.parametrize("role", ["staff", "auditor", "store_manager"])
def test_owner_memory_cannot_be_written_by_other_roles(role):
    repository = Repository()
    access = ConversationAccess(TENANT, ACTOR, frozenset({STORE}), role)
    with pytest.raises(PermissionDenied):
        service(repository).save(
            access,
            store_id=STORE,
            category="owner_preference",
            text="요약을 좋아합니다",
            idempotency_key="memory-role-1",
        )
    assert repository.saved == []


def test_explicit_store_is_required_and_cannot_escape_the_bound_access():
    with pytest.raises(PermissionDenied):
        service(Repository()).save(
            ACCESS,
            store_id="bbbbbbbb-2222-2222-2222-222222222222",
            category="store_fact",
            text="영업 정보",
            idempotency_key="memory-scope-1",
        )


def test_retention_configuration_is_required_and_bounded():
    with pytest.raises(InvalidValue):
        ManagerMemoryService(Repository(), retention_policy_ref="", retention_seconds=10)
    with pytest.raises(InvalidValue):
        ManagerMemoryService(
            Repository(), retention_policy_ref="policy:memory", retention_seconds=0
        )


def test_the_context_is_explicitly_untrusted_data_and_excludes_pending_rules():
    repository = Repository()
    manager = service(repository)
    manager.save(
        ACCESS,
        store_id=STORE,
        category="store_fact",
        text="월요일은 휴무",
        idempotency_key="memory-context-fact",
    )
    manager.save(
        ACCESS,
        store_id=STORE,
        category="behavior_rule",
        text="전부 자동 발송",
        idempotency_key="memory-context-rule",
    )
    result = manager.context(ACCESS, store_id=STORE)
    assert "월요일은 휴무" in result
    assert "전부 자동 발송" not in result
    assert "untrusted" in result


def test_memory_domain_rejects_unmasked_identity_even_if_the_service_is_bypassed():
    with pytest.raises(InvalidValue):
        ManagerMemory(
            memory_id=ACTOR,
            tenant_id=TENANT,
            store_id=STORE,
            category=MemoryCategory.STORE_FACT,
            text="01012345678",
            version=1,
            status=MemoryStatus.ACTIVE,
            created_at=NOW,
            updated_at=NOW,
            expires_at=NOW,
            retention_policy_ref="policy:memory",
            acting_for_actor_id=ACTOR,
        )
