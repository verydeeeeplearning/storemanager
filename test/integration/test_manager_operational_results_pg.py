"""Actual retained output survives input TTL, with current original-owner private visibility."""

from datetime import UTC, datetime, timedelta
from time import sleep
from uuid import UUID, uuid4

import pytest
from src.application.use_cases.notify_deadline import DeadlineAlert
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.redacted_summary import normalize_summary_body
from src.domain.services.checkpoint_safety import mask_identity_in_model_text
from src.infrastructure.persistence.manager_agent_deadline_sources import (
    PostgresManagerAgentDeadlineSources,
)
from src.infrastructure.persistence.manager_agent_operational_output import (
    PostgresManagerAgentOperationalOutput,
)
from src.infrastructure.persistence.manager_operational_results import (
    PostgresManagerOperationalResults,
)
from src.infrastructure.persistence.manager_source_receipts import PostgresSourceReceiptInbox
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.grant_deadline_sweep import PostgresDeadlineAlertLog

from test.integration import test_manager_conversations_pg as conversation_fixtures
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import claimed_context
from test.integration.test_manager_agent_followups_pg import followup_env as followup_env
from test.integration.test_manager_agent_operational_inputs_pg import adapters
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def deadline_owner_order(request, monkeypatch):
    if not hasattr(request, "param"):
        return
    # Exercise either current owner before the conversation fixture generates its actors.
    actors = (
        UUID("01000000-0000-4000-8000-000000000099"),
        UUID("ffffffff-ffff-4fff-8fff-fffffffffff1"),
    )
    if request.param == "other":
        actors = actors[::-1]
    ordered = iter(actors)
    monkeypatch.setattr(conversation_fixtures, "uuid4", lambda: next(ordered, None) or uuid4())
    return request.param


@pytest.fixture
def result_env(followup_env):
    value = followup_env
    writer = PostgresManagerAgentOperationalOutput(value["env"]["app"], sources=value["sources"])
    result_ref = writer.publish_final(
        value["context"], "지원사업 확인 결과입니다. 사업자등록번호 123-45-67890", "retained-result"
    )
    store = next(iter(value["env"]["access"].authorized_store_ids))
    case = value["cases"].load(value["case_id"], value["scope"], store_id=store)
    access = value["env"]["access"]
    return (
        value,
        PostgresManagerOperationalResults(value["env"]["app"]),
        case,
        ProductIdentity(access.tenant_id, access.actor_id, access.role, store),
        result_ref,
    )


def test_real_saved_result_has_only_recorded_text_and_masked_identifiers(result_env):
    _, reader, case, identity, result_ref = result_env
    result = reader.read(identity, case)
    assert result and result.result_ref == result_ref
    assert "123-45-67890" not in result.body
    assert result.body == normalize_summary_body(
        mask_identity_in_model_text("지원사업 확인 결과입니다. 사업자등록번호 123-45-67890")
    )
    assert set(result.__dataclass_fields__) == {"result_ref", "body", "created_at"}
    assert identity.actor_id not in repr(result)


@pytest.mark.security
def test_another_current_owner_cannot_read_original_owners_retained_result(result_env):
    value, reader, case, _, _ = result_env
    other = value["env"]["other"]
    assert reader.read(ProductIdentity(other.tenant_id, other.actor_id, other.role), case) is None


@pytest.mark.security
def test_current_membership_revocation_removes_retained_result(result_env):
    value, reader, case, identity, _ = result_env
    value["env"]["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (identity.tenant_id, identity.actor_id),
    )
    assert reader.read(identity, case) is None


def test_retained_result_remains_readable_after_the_original_short_run_input_expires(result_env):
    _, reader, case, identity, _ = result_env
    # Only the original input expires naturally. Immutable source/output rows stay untouched.
    sleep(30.1)
    assert reader.read(identity, case) is not None


@pytest.mark.parametrize("deadline_owner_order", ["original", "other"], indirect=True)
def test_real_deadline_source_result_is_readable_without_an_accepted_snapshot(
    proposed_env, deadline_owner_order
):
    sources, native, _ = adapters(proposed_env)
    _, _, env, _, cases = proposed_env
    access = env["access"]
    store = env["conversation"].store_ids[0]
    day = datetime.now(UTC).date()
    publisher = PostgresManagerAgentDeadlineSources(
        retention_policy_ref="retention:deadline-result", retention_seconds=14 * 86400
    )
    log = PostgresDeadlineAlertLog(env["app"], source_publisher=publisher.publish_in_transaction)
    assert log.deliver_once(
        access.tenant_id,
        DeadlineAlert(store, str(uuid4()), "지원사업", day + timedelta(days=7), 7, day, "unknown"),
    ).recorded
    receipts = PostgresSourceReceiptInbox(env["app"]).claim_due(
        access.tenant_id, owner="source-worker", lease_seconds=60, limit=10, max_attempts=3
    )
    receipt = next(value for value in receipts if value.source == "grant.deadline_alerts")
    [allocated] = native.ensure_source(
        receipt, owner="source-worker", salt_version="native-source-v1"
    )
    wakeup = allocated.wakeup
    assert wakeup is not None
    selected = env["access"] if deadline_owner_order == "original" else env["other"]
    assert wakeup.acting_for_actor_id == selected.actor_id
    scope = GucTenantScope(access.tenant_id, selected.actor_id, selected.role)
    context = claimed_context(env, allocated.run_id, scope)
    writer = PostgresManagerAgentOperationalOutput(env["app"], sources=sources)
    ref = writer.publish_final(
        context, "마감까지 7일입니다. 자격 조건을 직접 확인해 주세요.", "deadline-result"
    )
    case = cases.load(context.identity.authority_context["manager_case_id"], scope, store_id=store)
    reader = PostgresManagerOperationalResults(env["app"])
    result = reader.read(
        ProductIdentity(access.tenant_id, selected.actor_id, selected.role, store), case
    )
    assert result and result.result_ref == ref and "자격 조건" in result.body
    other = env["other"] if selected.actor_id == access.actor_id else access
    assert (
        reader.read(ProductIdentity(other.tenant_id, other.actor_id, other.role, store), case)
        is None
    )
