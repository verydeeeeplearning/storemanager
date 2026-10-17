"""A responsibility round's recorded result is readable by the acting-for owner, and only by them.

The round child Case is `source_type='manager_native_round'` and its operational run is the wakeup
kind `responsibility_round`. The writer (`record_result`) stored the private output already; the
Case detail reader (`PostgresManagerOperationalResults`) must project it with the same guards as the
other operational sources: original owner only, current membership, retention, exact Case version.
The model is a fixed transcript, so this is wiring evidence, not model quality.
"""

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.redacted_summary import normalize_summary_body
from src.domain.interfaces.ports import ModelToolCall
from src.domain.services.checkpoint_safety import mask_identity_in_model_text
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.manager_operational_results import (
    PostgresManagerOperationalResults,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_manager_agent_composition_pg import (
    checkpoint_schema as checkpoint_schema,
)
from test.integration.test_manager_agent_composition_pg import drive, gateway_for
from test.integration.test_manager_agent_composition_pg import (
    observed_graphs as observed_graphs,
)
from test.integration.test_manager_agent_composition_pg import (
    production as production,
)
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_native_round_graph_pg import (
    REVIEW_BODY,
    accept_through_the_graph,
    finish_the_proposal_run,
    native_services,
    tick_the_round,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def round_result(production):
    value = production[-1]
    services = native_services(production)
    accept_through_the_graph(production)
    finish_the_proposal_run(production)
    _, round_run = tick_the_round(production, services)
    gateway, _ = gateway_for(
        round_run,
        [
            ("", (ModelToolCall("manager_grant_context", {}, "round-read"),)),
            ("", (ModelToolCall("record_result", {"summary": REVIEW_BODY}, "round-record"),)),
            ("", (ModelToolCall("manager_answer", {"text": REVIEW_BODY}, "round-answer"),)),
            (REVIEW_BODY, ()),
        ],
    )
    assert drive(round_run, gateway).done
    [row] = (
        value["admin"].execute("SELECT child_case_id FROM agent_manager_native_rounds").fetchall()
    )
    access = value["access"]
    store = value["conversation"].store_ids[0]
    case = PostgresManagerCaseRepository(value["app"]).load(
        str(row["child_case_id"]), GucTenantScope(access.tenant_id), store_id=store
    )
    assert case.source_type == "manager_native_round"
    identity = ProductIdentity(access.tenant_id, access.actor_id, access.role, store)
    return value, PostgresManagerOperationalResults(value["app"]), case, identity


def test_the_owner_reads_the_result_the_round_recorded(round_result):
    _, reader, case, identity = round_result
    result = reader.read(identity, case)
    assert result is not None
    assert result.body == normalize_summary_body(mask_identity_in_model_text(REVIEW_BODY))


@pytest.mark.security
def test_another_current_owner_cannot_read_the_rounds_private_result(round_result):
    value, reader, case, identity = round_result
    other = value["other"]
    assert (
        reader.read(
            ProductIdentity(other.tenant_id, other.actor_id, other.role, identity.store_id), case
        )
        is None
    )


@pytest.mark.security
def test_revoked_membership_removes_the_rounds_private_result(round_result):
    value, reader, case, identity = round_result
    value["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (identity.tenant_id, identity.actor_id),
    )
    assert reader.read(identity, case) is None


@pytest.mark.security
def test_an_expired_round_no_longer_projects_its_result(round_result):
    value, reader, case, identity = round_result
    assert reader.read(identity, case) is not None
    value["admin"].execute("ALTER TABLE agent_manager_native_rounds DISABLE TRIGGER USER")
    value["admin"].execute(
        "UPDATE agent_manager_native_rounds SET expires_at=clock_timestamp()-interval '1 second'"
    )
    assert reader.read(identity, case) is None
