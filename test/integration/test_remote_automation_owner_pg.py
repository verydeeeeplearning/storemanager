"""A real scheduler-owned graph keeps its actual platform principal."""

import pytest
from src.domain.errors import PermissionDenied
from src.infrastructure.agent_execution.service_scope import ServiceExecutionScope, ServiceIdentity
from src.infrastructure.api.feature_flags import Plan40FeatureFlags
from src.infrastructure.composition.automation_execution import build_automation_execution

from test.integration.test_automation_to_graph_run_pg import _create, _event
from test.integration.test_automation_to_graph_run_pg import (
    automation_runtime as automation_runtime,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def bound(automation_runtime, app_conn_factory):
    tenant, store, automation, _, factory, principal = automation_runtime
    made = _create(_event(tenant, automation), factory, principal)
    identity = ServiceIdentity(tenant, principal.principal_id)
    scope = ServiceExecutionScope(app_conn_factory, tenant, principal.principal_id)
    bundle = build_automation_execution(
        connect=app_conn_factory,
        scope=scope,
        client_for=lambda *_: None,
        signing_key=b"p6b2-synthetic-execution-signing-key",
        flags=Plan40FeatureFlags.from_env({"AGENT_REMOTE_EXECUTION": "1"}),
    )
    return bundle, identity, made.run_id, principal


def test_scheduled_run_keeps_real_service_identity_and_frozen_registration(bound):
    bundle, identity, run_id, principal = bound
    frozen = bundle.owner.source.freeze(identity, run_id)
    assert frozen.actor_id == principal.principal_id
    ctx = bundle.owner.context(frozen)
    assert ctx.identity.actor_role == "platform_service_account"
    assert ctx.identity.authority_context["authority_kind"] == "automation"
    assert bundle.owner.source.payload(frozen)["messages"]


@pytest.mark.security
def test_rotated_service_credential_cannot_continue_an_old_scheduled_run(bound, pg_admin):
    bundle, identity, run_id, principal = bound
    frozen = bundle.owner.source.freeze(identity, run_id)
    pg_admin.execute(
        "UPDATE proactive_service_principals SET credential_version='rotated',"
        "revocation_epoch=revocation_epoch+1,change_reason_ref='audit://p6b2/rotate' "
        "WHERE tenant_id=%s",
        (identity.tenant_id,),
    )
    with pytest.raises(PermissionDenied):
        bundle.owner.source.current(frozen)
