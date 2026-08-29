from __future__ import annotations

import inspect

import pytest
from src.application.automations.create_automation_run import (
    AutomationTriggerEvent,
    create_automation_run,
)
from src.domain.services.capability_catalog import AGENT_RUN_CAPABILITY_IDS
from src.infrastructure.api.automation import create_automation_router
from src.infrastructure.runtime.automation_worker import (
    PostgresPlatformServicePrincipalResolver,
)

pytestmark = [pytest.mark.security]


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
    """서버 권위는 tenant_id로만 해소된다 — 호출자가 actor를 고를 수 없다.

    PLAN_44 Phase 3: 종전에는 `build_automation_event_worker`의 **소스 텍스트**로
    "이 resolver를 쓰고 APIRouter가 아니다"까지 단언했다. 그 조립부는 agent run 컴포넌트가
    제거돼 스텁이 됐으므로, 소스 텍스트 단언은 PLAN_45 도너 인수 요구로 이관한다.
    여기서는 **존치 컴포넌트의 계약**만 지킨다 — resolver 시그니처에 caller-supplied
    권위 인자가 끼어들 수 없다는 것.
    """
    resolver_parameters = set(
        inspect.signature(PostgresPlatformServicePrincipalResolver.__call__).parameters
    )

    assert resolver_parameters == {"self", "tenant_id"}


def test_proactive_worker_does_not_activate_pending_sensor_capabilities() -> None:
    assert AGENT_RUN_CAPABILITY_IDS == {"mon03", "exe01", "peo01", "peo02", "lab01"}
    assert {"mon02", "exe02", "int01", "int02", "inc01", "gro01", "gro03"}.isdisjoint(
        AGENT_RUN_CAPABILITY_IDS
    )
