from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

import pytest
from src.domain.entities.manager_case import (
    CompletionContract,
    CompletionEvidence,
    transition_manager_case,
)
from src.domain.value_objects.manager import CaseLifecycle, EffectCapability
from src.infrastructure.persistence.manager_case_repository import (
    ManagerCaseConflict,
    PostgresManagerCaseRepository,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.manager_case_support import make_case_change

pytestmark = pytest.mark.integration


def test_create_dedupes_open_source_and_persists_event_links(
    seed_tenants, app_conn_factory, pg_admin
):
    tenant_id, store_id = seed_tenants["tenant_a"], seed_tenants["store_a"]
    scope = GucTenantScope(tenant_id)
    repo = PostgresManagerCaseRepository(app_conn_factory)
    opened = make_case_change(tenant_id, store_id)

    created = repo.create(opened, scope, store_id=store_id)
    replay = repo.create(
        make_case_change(
            tenant_id,
            store_id,
            case_id=str(uuid4()),
            source_fingerprint=opened.case.source_fingerprint,
            source_ref=opened.case.source_ref,
        ),
        scope,
        store_id=store_id,
    )

    assert replay.case_id == created.case_id
    assert repo.load(created.case_id, scope, store_id=store_id) == created
    assert len(repo.list_events(created.case_id, scope, store_id=store_id)) == 1
    links = pg_admin.execute(
        "SELECT ref_kind,ref_id FROM manager_case_links WHERE tenant_id=%s AND case_id=%s",
        (tenant_id, created.case_id),
    ).fetchall()
    assert {(row["ref_kind"], row["ref_id"]) for row in links} == {
        ("capability", "exe01:run-1"),
        ("domain", "grant:42"),
        ("run", "run:1"),
        ("evidence", "evidence:source:42"),
    }


def test_compare_and_set_is_atomic_idempotent_and_rejects_stale_event(
    seed_tenants, app_conn_factory
):
    tenant_id, store_id = seed_tenants["tenant_a"], seed_tenants["store_a"]
    scope = GucTenantScope(tenant_id)
    repo = PostgresManagerCaseRepository(app_conn_factory)
    opened = make_case_change(tenant_id, store_id)
    current = repo.create(opened, scope, store_id=store_id)
    transition = transition_manager_case(
        case=current,
        expected_tenant_id=tenant_id,
        expected_store_id=store_id,
        target=CaseLifecycle.ASSESSING,
        event_id=str(uuid4()),
        idempotency_key="case-assessing:1",
        actor_type="agent",
        actor_ref="agent:manager",
        occurred_at=current.updated_at + timedelta(minutes=1),
    )

    updated = repo.compare_and_set(transition, 1, scope, store_id=store_id)
    replay = repo.compare_and_set(transition, 1, scope, store_id=store_id)

    assert updated.version == replay.version == 2
    assert updated.lifecycle is CaseLifecycle.ASSESSING
    event_types = [
        event.event_type for event in repo.list_events(updated.case_id, scope, store_id=store_id)
    ]
    assert event_types == [
        "case.opened",
        "case.lifecycle_transitioned",
    ]

    stale = transition_manager_case(
        case=current,
        expected_tenant_id=tenant_id,
        expected_store_id=store_id,
        target=CaseLifecycle.ASSESSING,
        event_id=str(uuid4()),
        idempotency_key="case-assessing:stale",
        actor_type="agent",
        actor_ref="agent:manager",
        occurred_at=current.updated_at + timedelta(minutes=2),
    )
    with pytest.raises(ManagerCaseConflict, match="version/store"):
        repo.compare_and_set(stale, 1, scope, store_id=store_id)


def test_external_effect_resolution_keeps_receipt_and_completion_evidence(
    seed_tenants, app_conn_factory, pg_admin
):
    tenant_id, store_id = seed_tenants["tenant_a"], seed_tenants["store_a"]
    scope = GucTenantScope(tenant_id)
    repo = PostgresManagerCaseRepository(app_conn_factory)
    current = repo.create(
        make_case_change(
            tenant_id,
            store_id,
            effect_capability=EffectCapability.EXTERNAL_EFFECT,
        ),
        scope,
        store_id=store_id,
    )

    for index, target in enumerate(
        (CaseLifecycle.ASSESSING, CaseLifecycle.PLANNED, CaseLifecycle.EXECUTING),
        start=1,
    ):
        change = transition_manager_case(
            case=current,
            expected_tenant_id=tenant_id,
            expected_store_id=store_id,
            target=target,
            event_id=str(uuid4()),
            idempotency_key=f"case-step:{index}",
            actor_type="agent",
            actor_ref="agent:manager",
            occurred_at=current.updated_at + timedelta(minutes=1),
        )
        current = repo.compare_and_set(
            change,
            current.version,
            scope,
            store_id=store_id,
        )

    resolved = transition_manager_case(
        case=current,
        expected_tenant_id=tenant_id,
        expected_store_id=store_id,
        target=CaseLifecycle.RESOLVED,
        event_id=str(uuid4()),
        idempotency_key="case-resolved:receipt-1",
        actor_type="provider_receipt_projector",
        actor_ref="receipt:provider:1",
        occurred_at=current.updated_at + timedelta(minutes=1),
        receipt_refs=("receipt:provider:1",),
        evidence_refs=("evidence:provider-delivered:1",),
        completion_contract=CompletionContract(
            required_external_receipts=frozenset({"provider_delivered"})
        ),
        completion_evidence=CompletionEvidence(external_receipts=frozenset({"provider_delivered"})),
    )
    final = repo.compare_and_set(
        resolved,
        current.version,
        scope,
        store_id=store_id,
    )

    assert final.lifecycle is CaseLifecycle.RESOLVED
    assert final.receipt_refs == ("receipt:provider:1",)
    assert "evidence:provider-delivered:1" in final.evidence_refs
    with pytest.raises(Exception, match="append-only"):
        pg_admin.execute(
            "UPDATE manager_cases SET receipt_refs='{}',version=version+1 "
            "WHERE tenant_id=%s AND case_id=%s",
            (tenant_id, final.case_id),
        )


def test_accessible_list_and_event_cursor_are_store_scoped_and_stable(
    seed_tenants, app_conn_factory
):
    tenant_id, store_id = seed_tenants["tenant_a"], seed_tenants["store_a"]
    scope = GucTenantScope(tenant_id)
    repo = PostgresManagerCaseRepository(app_conn_factory)
    store_case = repo.create(
        make_case_change(tenant_id, store_id, source_fingerprint="b" * 64),
        scope,
        store_id=store_id,
    )
    tenant_case = repo.create(
        make_case_change(
            tenant_id,
            None,
            source_fingerprint="c" * 64,
            source_ref="grant-source:tenant-wide",
        ),
        scope,
        store_id=None,
    )

    store_only = repo.list_accessible(
        scope,
        store_ids=(store_id,),
        include_tenant_wide=False,
    )
    with_tenant = repo.list_accessible(
        scope,
        store_ids=(store_id,),
        include_tenant_wide=True,
    )

    assert {case.case_id for case in store_only} == {store_case.case_id}
    assert {case.case_id for case in with_tenant} == {
        store_case.case_id,
        tenant_case.case_id,
    }
    assert (
        repo.load_accessible(
            store_case.case_id,
            scope,
            store_ids=(store_id,),
            include_tenant_wide=False,
        ).case_id
        == store_case.case_id
    )
    with pytest.raises(KeyError):
        repo.load_accessible(
            tenant_case.case_id,
            scope,
            store_ids=(store_id,),
            include_tenant_wide=False,
        )

    assessing = transition_manager_case(
        case=store_case,
        expected_tenant_id=tenant_id,
        expected_store_id=store_id,
        target=CaseLifecycle.ASSESSING,
        event_id=str(uuid4()),
        idempotency_key="case-page:assessing",
        actor_type="agent",
        actor_ref="agent:manager",
        occurred_at=store_case.updated_at + timedelta(minutes=1),
    )
    repo.compare_and_set(assessing, 1, scope, store_id=store_id)
    first, cursor = repo.page_events(
        store_case.case_id,
        scope,
        store_id=store_id,
        limit=1,
    )
    second, final_cursor = repo.page_events(
        store_case.case_id,
        scope,
        store_id=store_id,
        after_event_id=cursor,
        limit=1,
    )

    assert len(first) == len(second) == 1
    assert cursor == first[0].event_id
    assert second[0].event_type == "case.lifecycle_transitioned"
    assert final_cursor is None
