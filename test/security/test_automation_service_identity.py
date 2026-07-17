from __future__ import annotations

import inspect

from src.application.automations.create_automation_run import (
    AutomationTriggerEvent,
    create_automation_run,
)
from src.domain.services.capability_catalog import AGENT_RUN_CAPABILITY_IDS
from src.infrastructure.api.automation import create_automation_router
from src.infrastructure.composition import build_automation_event_worker
from src.infrastructure.runtime.automation_worker import (
    PostgresPlatformServicePrincipalResolver,
)


def test_server_only_automation_boundary_has_no_caller_selected_authority() -> None:
    event_fields = set(AutomationTriggerEvent.__dataclass_fields__)
    parameters = set(inspect.signature(create_automation_run).parameters)

    assert not event_fields.intersection(
        {"actor_id", "actor_role", "auth_type", "capability", "policy_version"}
    )
    assert not parameters.intersection(
        {"actor_id", "actor_role", "auth_type", "capability", "policy_version"}
    )


def test_trusted_automation_run_creation_is_not_an_http_route() -> None:
    router = create_automation_router(identity_resolver=None, service=None)
    paths = {route.path for route in router.routes}

    assert "/v1/automations/{automation_id}/events" in paths
    assert all("run" not in path for path in paths)


def test_private_worker_resolves_only_tenant_keyed_server_authority() -> None:
    resolver_parameters = set(
        inspect.signature(PostgresPlatformServicePrincipalResolver.__call__).parameters
    )
    builder_source = inspect.getsource(build_automation_event_worker)

    assert resolver_parameters == {"self", "tenant_id"}
    assert "PostgresPlatformServicePrincipalResolver" in builder_source
    assert "AutomationEventWorker" in builder_source
    assert "APIRouter" not in builder_source


def test_proactive_worker_does_not_activate_pending_sensor_capabilities() -> None:
    assert AGENT_RUN_CAPABILITY_IDS == {"mon03", "exe01", "peo01", "peo02", "lab01"}
    assert {"mon02", "exe02", "int01", "int02", "inc01", "gro01", "gro03"}.isdisjoint(
        AGENT_RUN_CAPABILITY_IDS
    )
