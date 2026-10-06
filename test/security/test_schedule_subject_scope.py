import ast
from pathlib import Path

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import PermissionDenied
from src.infrastructure.api.schedules import PostgresScheduleService

pytestmark = [pytest.mark.security]


def test_schedule_employee_mutations_are_self_subject_only() -> None:
    api = Path("src/infrastructure/api/schedules.py").read_text(encoding="utf-8")
    migration = Path(
        "src/infrastructure/persistence/migrations/0063_f03_coordination_contracts.sql"
    ).read_text(encoding="utf-8")

    assert "employee self endpoint requires the staff role" in api
    assert "identity.actor_id" in api.split("def put_availability", 1)[1]
    assert "identity.actor_id" in api.split("def submit_vacancy_response", 1)[1]
    assert "identity.actor_id" in api.split("def create_vacancy_objection", 1)[1]
    assert "created_by = staff_id" in migration
    assert "actor_id = subject_staff_id AND actor_role = 'staff'" in migration


def test_schedule_surface_has_no_direct_confirm_or_notify_binding() -> None:
    api = Path("src/infrastructure/api/schedules.py").read_text(encoding="utf-8")
    registry = Path("src/infrastructure/runtime/tool_execution.py").read_text(encoding="utf-8")

    assert "from src.application.use_cases.confirm_schedule import" not in api
    assert "NotifyPort" not in api
    local_tools = registry.split("LOCAL_SYNC_TOOL_NAMES = (", 1)[1].split(")", 1)[0]
    assert "schedule_confirm" not in local_tools
    assert "INSERT INTO outbox" not in api


def test_staff_self_read_rejects_a_verified_different_store_before_querying() -> None:
    class NoQuery:
        def execute(self, *_args, **_kwargs) -> None:
            raise AssertionError("cross-store staff scope must fail before querying")

    with pytest.raises(PermissionDenied, match="verified store scope"):
        PostgresScheduleService._self_access(
            NoQuery(),
            ProductIdentity("tenant-a", "staff-a", "staff", "store-b"),
            "store-a",
        )


def test_vacancy_self_read_is_separate_and_subject_filtered() -> None:
    api = Path("src/infrastructure/api/schedules.py").read_text(encoding="utf-8")
    service = next(
        node
        for node in ast.parse(api).body
        if isinstance(node, ast.ClassDef) and node.name == "PostgresScheduleService"
    )
    methods = {node.name: node for node in service.body if isinstance(node, ast.FunctionDef)}
    self_read = ast.get_source_segment(api, methods["vacancy_self_status"])
    relation = ast.get_source_segment(api, methods["_self_vacancy_relation"])
    assert self_read is not None and relation is not None

    assert '"/v1/vacancies/{vacancy_id}/me"' in api
    assert "subject_staff_id=%s" in self_read
    assert "self._self_vacancy_relation(cur, identity, vacancy)" in self_read
    assert "(identity.tenant_id, vacancy_id, identity.actor_id)" in self_read
    assert 'self._self_access(cur, identity, str(vacancy["store_id"]))' in relation
    assert "app.schedule_vacancy_own_candidate(%s::uuid,%s::uuid)" in relation
    assert "SELECT id,payload,payload_hash" not in relation
    privacy = Path(
        "src/infrastructure/persistence/migrations/0167_schedule_artifact_staff_privacy.sql"
    ).read_text(encoding="utf-8")
    assert "candidate.item->>'staff_id'=app.current_actor_id()" in privacy
    assert "app.schedule_current_employee(vacancy.tenant_id,vacancy.store_id)" in privacy
    assert "AS RESTRICTIVE FOR SELECT TO app,authenticated" in privacy
    assert 'str(vacancy["staff_id"]) == identity.actor_id' in relation
    assert "if not affected and candidate is None:" in relation
    assert "staff may read or change only related schedule vacancies" in relation
