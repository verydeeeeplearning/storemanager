from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_case import CaseChange
from src.infrastructure.api.manager import PostgresManagerService
from src.infrastructure.api.manager_contracts import (
    CaseMutationDTO,
    CasePlanRevisionMutationDTO,
    CaseResumeMonitoringMutationDTO,
)
from src.infrastructure.outbox.worker import OutboxService
from src.infrastructure.persistence.manager_case_repository import (
    PostgresManagerCaseRepository,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.manager_case_support import make_case_change

pytestmark = [pytest.mark.integration, pytest.mark.security]


def test_cross_tenant_manager_cannot_cancel_linked_authority(
    pg_admin, app_conn_factory, seed_tenants
):
    outbox = OutboxService(app_conn_factory)
    scope_a = GucTenantScope(seed_tenants["tenant_a"])
    outbox_id = outbox.enqueue(
        idempotency_key="cross-tenant-case-control",
        job_type="notify",
        payload_ref="payload:tenant-a",
        scope=scope_a,
    )
    assert outbox_id is not None
    opened = make_case_change(
        seed_tenants["tenant_a"],
        seed_tenants["store_a"],
        source_fingerprint="6" * 64,
    )
    case = PostgresManagerCaseRepository(app_conn_factory).create(
        CaseChange(
            case=replace(
                opened.case,
                run_refs=(),
                outbox_refs=(f"outbox:{outbox_id}",),
            ),
            event=opened.event,
        ),
        scope_a,
        store_id=seed_tenants["store_a"],
    )
    actor_b = str(uuid4())
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'owner','active')",
        (
            str(uuid4()),
            seed_tenants["tenant_b"],
            actor_b,
            seed_tenants["store_b"],
        ),
    )

    with pytest.raises(KeyError):
        PostgresManagerService(app_conn_factory).control_case(
            ProductIdentity(
                seed_tenants["tenant_b"],
                actor_b,
                "owner",
                seed_tenants["store_b"],
            ),
            case.case_id,
            command="stop",
            mutation=CaseMutationDTO(
                expected_case_version=1,
                idempotency_key="cross-tenant-stop",
                actor_intent="stop another tenant's work",
                client_observed_at=datetime.now(UTC),
            ),
        )

    foreign_identity = ProductIdentity(
        seed_tenants["tenant_b"],
        actor_b,
        "owner",
        seed_tenants["store_b"],
    )
    service = PostgresManagerService(app_conn_factory)
    with pytest.raises(KeyError):
        service.revise_case_plan(
            foreign_identity,
            case.case_id,
            CasePlanRevisionMutationDTO(
                expected_case_version=1,
                idempotency_key="cross-tenant-revise",
                actor_intent="revise another tenant's plan",
                client_observed_at=datetime.now(UTC),
                superseded_plan_ref="plan:case:v1",
                replacement_plan_ref="plan:case:v2",
            ),
        )
    with pytest.raises(KeyError):
        service.resume_case_monitoring(
            foreign_identity,
            case.case_id,
            CaseResumeMonitoringMutationDTO(
                expected_case_version=1,
                idempotency_key="cross-tenant-resume",
                actor_intent="resume another tenant's monitoring",
                client_observed_at=datetime.now(UTC),
                monitoring_ref="monitoring:case:foreign",
                next_check_at=datetime.now(UTC) + timedelta(minutes=30),
            ),
        )

    assert outbox.status_of(outbox_id, scope_a) == "pending"
    unchanged = PostgresManagerCaseRepository(app_conn_factory).load(
        case.case_id,
        scope_a,
        store_id=seed_tenants["store_a"],
    )
    assert unchanged.version == 1
