"""Normal frozen run factory to immutable contact link and actual queue admission.

Only registered model/artifact pins are synthetic; no graph run/Case/head is inserted.
This does not prove approval, delivery, parent responsibility or real model quality.
"""

from uuid import uuid4

import pytest
from psycopg.errors import CheckViolation, InsufficientPrivilege
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.infrastructure.kernel.policy_hook import StaticToolRegistry
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
from src.infrastructure.runtime.artifacts import (
    RuntimeArtifactResolver,
    parse_runtime_artifact_manifest,
)
from src.infrastructure.runtime.product_workflow_gateway import PostgresProductWorkflowGateway
from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

from test.integration.test_manager_contact_preparation_pg import effect_counts, prepare, repository
from test.integration.test_manager_contact_preparation_pg import inquiry as inquiry
from test.integration.test_manager_contact_source_transaction_pg import _stop
from test.integration.test_manager_contact_source_transaction_pg import (
    contact_source as contact_source,
)
from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import BUNDLE, MODEL
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker

pytestmark = [pytest.mark.integration, pytest.mark.security]


@pytest.fixture
def linked_inquiry(inquiry):
    item = inquiry
    item.preparation = prepare(item)
    item.admin.execute(
        "INSERT INTO model_versions(id,tenant_id,capability,version,status,traffic_percent,"
        "version_bundle,model_name) VALUES (%s,%s,'peo01','contact-test-v1',"
        "'known_good',100,%s,%s)",
        (str(uuid4()), item.owner.tenant_id, Jsonb(BUNDLE), MODEL),
    )
    artifacts = RuntimeArtifactResolver(
        parse_runtime_artifact_manifest(
            {
                "schema_version": 2,
                "deployment_id": "synthetic-contact-link",
                "artifacts": [
                    {
                        "artifact_ref": "contact-test-v1",
                        "capability": "peo01",
                        "model_name": MODEL,
                        **BUNDLE,
                    }
                ],
            }
        )
    )
    item.gateway = PostgresProductWorkflowGateway(
        PostgresAgentRunFactory(
            item.source.env["app"],
            policy_provider=PostgresPolicyProvider(
                item.source.env["app"], registry=StaticToolRegistry()
            ),
            artifact_resolver=artifacts,
        ),
        salt_version="synthetic-contact-link",
    )
    item.queue = PostgresRunQueue(item.source.env["app"])
    item.scope = GucTenantScope(item.owner.tenant_id)
    return item


def authority(item):
    return {
        "authority_kind": "product_preparation",
        "preparation_kind": "f03_vacancy_contact",
        "preparation_id": str(item.preparation["id"]),
        "aggregate_payload_hash": item.preparation["aggregate_payload_hash"],
        "manager_contact_semantic_hash": item.preparation["manager_contact_semantic_hash"],
        "case_id": item.source.case_id,
    }


def create_run(item, *, changes=None, key="contact:orphan"):
    context = authority(item)
    context.update(changes or {})
    return item.gateway.create_product_workflow(
        item.owner,
        capability="peo01",
        store_id=item.owner.store_id,
        session_id=key,
        idempotency_key=key,
        authority_context=context,
    )


def attach(item):
    return repository(item).attach_runtime(
        item.owner, preparation_id=str(item.preparation["id"]), runtime_gateway=item.gateway
    )


def test_normal_factory_link_is_claimed_by_actual_queue_without_creating_an_effect(linked_inquiry):
    item = linked_inquiry
    before = effect_counts(item)
    linked = attach(item)
    assert linked["preparation_id"] == item.preparation["id"]
    row = item.admin.execute(
        "SELECT runtime_identity FROM graph_runs WHERE run_id=%s", (linked["run_id"],)
    ).fetchone()
    assert row["runtime_identity"]["authority_context"] == authority(item)
    assert row["runtime_identity"]["actor_id"] == item.owner.actor_id
    claims = item.queue.claim_due("contact-link:normal", item.scope, limit=1)
    assert len(claims) == 1 and claims[0].run_id == str(linked["run_id"])
    assert effect_counts(item) == before


def test_restart_and_same_preparation_recover_one_normal_run_and_link(linked_inquiry):
    first = attach(linked_inquiry)
    assert attach(linked_inquiry) == first
    assert (
        linked_inquiry.admin.execute(
            "SELECT count(*) AS n FROM manager_vacancy_contact_runtime_links"
        ).fetchone()["n"]
        == 1
    )
    assert (
        linked_inquiry.admin.execute(
            "SELECT count(*) AS n FROM graph_runs WHERE capability='peo01'"
        ).fetchone()["n"]
        == 1
    )


def test_a_real_prepared_run_without_immutable_link_is_not_claimable(linked_inquiry):
    created = create_run(linked_inquiry)
    assert created["created"]
    assert (
        linked_inquiry.queue.claim_due("contact-link:orphan", linked_inquiry.scope, limit=10) == ()
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"preparation_kind": "f03_schedule_approval"},
        {"aggregate_payload_hash": "b" * 64},
        {"manager_contact_semantic_hash": "b" * 64},
        {"case_id": "99999999-9999-4999-8999-999999999999"},
    ],
)
def test_app_cannot_link_a_normal_run_with_changed_frozen_authority(linked_inquiry, changes):
    item = linked_inquiry
    created = create_run(item, changes=changes)
    with (
        item.source.env["app"]() as conn,
        conn.transaction(),
        conn.cursor(row_factory=dict_row) as cur,
    ):
        item.scope.apply(conn)
        with pytest.raises(CheckViolation):
            cur.execute(
                "INSERT INTO manager_vacancy_contact_runtime_links(tenant_id,store_id,"
                "preparation_id,run_id,aggregate_payload_hash,manager_contact_semantic_hash) "
                "VALUES (%s,%s,%s,%s,%s,%s)",
                (
                    item.owner.tenant_id,
                    item.owner.store_id,
                    item.preparation["id"],
                    created["run_id"],
                    item.preparation["aggregate_payload_hash"],
                    item.preparation["manager_contact_semantic_hash"],
                ),
            )
    assert item.queue.claim_due("contact-link:changed", item.scope, limit=10) == ()


def test_stop_before_link_blocks_new_run_creation(linked_inquiry):
    item = linked_inquiry
    assert _stop(item.source).status_code == 200
    before = item.admin.execute("SELECT count(*) AS n FROM graph_runs").fetchone()["n"]
    with pytest.raises(ManagerContractConflict):
        attach(item)
    assert item.admin.execute("SELECT count(*) AS n FROM graph_runs").fetchone()["n"] == before


def test_stop_after_link_makes_the_old_preparation_unclaimable(linked_inquiry):
    attach(linked_inquiry)
    assert _stop(linked_inquiry.source).status_code == 200
    assert (
        linked_inquiry.queue.claim_due("contact-link:stopped", linked_inquiry.scope, limit=10) == ()
    )


def test_exact_runtime_link_is_append_only_under_actual_app_role(linked_inquiry):
    linked = attach(linked_inquiry)
    for sql in [
        "UPDATE manager_vacancy_contact_runtime_links "
        "SET aggregate_payload_hash=%s WHERE run_id=%s",
        "DELETE FROM manager_vacancy_contact_runtime_links WHERE run_id=%s",
    ]:
        with (
            linked_inquiry.source.env["app"]() as conn,
            conn.transaction(),
            conn.cursor(row_factory=dict_row) as cur,
        ):
            linked_inquiry.scope.apply(conn)
            with pytest.raises((CheckViolation, InsufficientPrivilege)):
                cur.execute(
                    sql,
                    ("b" * 64, linked["run_id"])
                    if sql.startswith("UPDATE")
                    else (linked["run_id"],),
                )


def test_stop_in_factory_link_gap_keeps_the_actual_orphan_unclaimable(linked_inquiry):
    item = linked_inquiry
    created = []

    class StopInGap:
        def create_product_workflow(self, *args, **kwargs):
            result = item.gateway.create_product_workflow(*args, **kwargs)
            created.append(result)
            response = _stop(item.source)
            assert response.status_code == 200, response.text
            return result

    with pytest.raises(ManagerContractConflict):
        repository(item).attach_runtime(
            item.owner, preparation_id=str(item.preparation["id"]), runtime_gateway=StopInGap()
        )
    assert len(created) == 1 and created[0]["created"]
    assert (
        item.admin.execute(
            "SELECT count(*) AS n FROM manager_vacancy_contact_runtime_links"
        ).fetchone()["n"]
        == 0
    )
    assert item.queue.claim_due("contact-link:stop-gap", item.scope, limit=10) == ()
    assert item.admin.execute("SELECT count(*) AS n FROM approval_requests").fetchone()["n"] == 0
    assert item.admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0
