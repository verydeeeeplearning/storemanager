"""PLAN_70 browser support cannot seed the protected old demo or a hosted DB."""

import sqlite3
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from scripts.dev import manager_plan70_demo as demo
from scripts.dev.manager_plan70_demo import (
    SECOND_STORE_ID,
    Plan70DemoGateway,
    build_plan70_demo_app,
    configure_plan70_demo,
    guard_plan70_dsn,
    seed_plan70_demo,
)
from scripts.dev.run_local_dev_api import DEV_ACTOR_ID, DEV_STORE_ID, DEV_TENANT_ID
from src.domain.errors import PermissionDenied
from src.infrastructure.runtime.automation_provisioning import service_principal_id

APP = "postgresql://app:app@127.0.0.1:55468/storeos_dev_plan70_e2e"
ADMIN = APP.replace("app:app", "postgres:postgres")


@pytest.fixture
def principal_database():
    canonical = service_principal_id(DEV_TENANT_ID)

    def record(principal_id=canonical, **changes):
        return (
            dict(
                tenant_id=DEV_TENANT_ID,
                principal_id=principal_id,
                credential_version="plan70-local-synthetic-v1",
                revocation_epoch=0,
                active=True,
                audit_principal_id=principal_id,
                audit_credential_version="plan70-local-synthetic-v1",
                audit_revocation_epoch=0,
                audit_action="provisioned",
                human_membership=False,
            )
            | changes
        )

    class Database:
        principal = None
        human_ids = set()
        statements = []
        current = None

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def cursor(self, **kwargs):
            return self

        def execute(self, sql, params=()):
            self.statements.append((sql, params))
            if "FROM tenant_memberships" in sql:
                self.current = {"exists": 1} if params[1] in self.human_ids else None
            elif sql.startswith("INSERT INTO proactive_service_principals"):
                assert "ON CONFLICT (tenant_id) DO NOTHING" in sql
                if self.principal is None:
                    self.principal = record(params[1])
            elif "app.lock_proactive_service_principal" in sql:
                self.current = self.principal
            return self

        def fetchone(self):
            return self.current

    return Database(), record


def test_absent_principal_is_canonical_and_seed_relies_on_real_audit_trigger(principal_database):
    db, _ = principal_database
    assert demo._ensure_plan70_principal(db) == service_principal_id(DEV_TENANT_ID)
    assert db.principal["active"] and db.principal["revocation_epoch"] == 0
    assert any("app.lock_proactive_service_principal" in sql for sql, _ in db.statements)
    assert not any(
        "INSERT INTO proactive_service_principal_audit" in sql for sql, _ in db.statements
    )
    assert not any("UPDATE proactive_service_principals" in sql for sql, _ in db.statements)


def test_existing_active_principal_is_reused_without_rotation_or_replacement(principal_database):
    db, record = principal_database
    existing = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
    db.principal = record(existing)
    before = dict(db.principal)
    assert demo._ensure_plan70_principal(db) == existing
    assert db.principal == before
    assert not any("UPDATE" in sql or "DELETE" in sql for sql, _ in db.statements)


@pytest.mark.parametrize("change", ["revoked", "audit_mismatch", "human_collision"])
def test_existing_unusable_principal_is_never_repaired_or_reactivated(principal_database, change):
    db, record = principal_database
    db.principal = record()
    if change == "revoked":
        db.principal.update(active=False, audit_action="revoked")
    elif change == "audit_mismatch":
        db.principal["audit_credential_version"] = "different"
    else:
        db.human_ids.add(db.principal["principal_id"])
    before = dict(db.principal)
    with pytest.raises(PermissionDenied):
        demo._ensure_plan70_principal(db)
    assert db.principal == before
    assert not any("UPDATE" in sql or "DELETE" in sql for sql, _ in db.statements)


def test_absent_canonical_id_with_human_membership_is_refused_before_insert(principal_database):
    db, _ = principal_database
    db.human_ids.add(service_principal_id(DEV_TENANT_ID))
    with pytest.raises(PermissionDenied):
        demo._ensure_plan70_principal(db)
    assert db.principal is None
    assert not any(sql.startswith("INSERT") for sql, _ in db.statements)


@pytest.mark.parametrize(
    "dsn",
    [
        APP.replace("plan70", "plan68"),
        APP.replace("127.0.0.1", "db.example.com"),
        APP.replace("storeos_dev_plan70_e2e", "storeos_k05"),
        APP + "?options=-csearch_path=other",
        APP + "#other",
    ],
)
def test_only_the_new_exact_loopback_database_is_allowed(dsn):
    with pytest.raises(SystemExit):
        guard_plan70_dsn(dsn, env={"APP_ENV": "dev"})


def test_profile_normalization_cannot_inherit_another_maintenance_database():
    target = {
        "APP_ENV": "dev",
        "DATABASE_URL": APP,
        "STOREOS_SERVICE_DSN": ADMIN,
        "PGSERVICE": "hosted",
        "PGOPTIONS": "-csearch_path=other",
    }
    configure_plan70_demo(target)
    assert target["STOREOS_APP_DSN"] == APP
    assert target["MANAGER_MESSAGE_MAINTENANCE_DSN"] == ADMIN
    assert "PGSERVICE" not in target and "PGOPTIONS" not in target
    assert target["MANAGER_AGENT_ENABLED"] == "1"


def test_native_rounds_open_for_the_api_and_tick_children_unless_explicitly_closed():
    opened = {"APP_ENV": "dev", "DATABASE_URL": APP, "STOREOS_SERVICE_DSN": ADMIN}
    configure_plan70_demo(opened)
    assert opened["MANAGER_NATIVE_ROUNDS_ENABLED"] == "1"
    blank = {**opened, "MANAGER_NATIVE_ROUNDS_ENABLED": "  "}
    configure_plan70_demo(blank)
    assert blank["MANAGER_NATIVE_ROUNDS_ENABLED"] == "1"
    closed = {**opened, "MANAGER_NATIVE_ROUNDS_ENABLED": "0"}
    configure_plan70_demo(closed)
    assert closed["MANAGER_NATIVE_ROUNDS_ENABLED"] == "0"


def test_enabling_the_demo_profile_also_opens_native_rounds_for_the_tick_child():
    from scripts.dev.run_manager_demo import enable_manager_demo

    target = {"APP_ENV": "dev", "DATABASE_URL": APP, "STOREOS_SERVICE_DSN": ADMIN}
    enable_manager_demo(target)
    assert target["MANAGER_NATIVE_ROUNDS_ENABLED"] == "1"


def test_old_demo_profile_keeps_native_rounds_closed():
    from scripts.dev.run_manager_demo import enable_manager_demo

    app = APP.replace("plan70", "plan68")
    target = {
        "APP_ENV": "dev",
        "DATABASE_URL": app,
        "STOREOS_SERVICE_DSN": ADMIN.replace("plan70", "plan68"),
    }
    enable_manager_demo(target)
    assert "MANAGER_NATIVE_ROUNDS_ENABLED" not in target


def test_wrong_service_scope_is_rejected_before_any_environment_change():
    target = {
        "APP_ENV": "dev",
        "DATABASE_URL": APP,
        "STOREOS_SERVICE_DSN": ADMIN.replace("plan70", "plan68"),
    }
    before = dict(target)
    with pytest.raises(SystemExit):
        configure_plan70_demo(target)
    assert target == before


def test_production_rejects_profile_and_fixed_gateway_before_connecting():
    with pytest.raises(RuntimeError):
        configure_plan70_demo({"APP_ENV": "prod", "DATABASE_URL": APP})
    with pytest.raises(RuntimeError):
        Plan70DemoGateway({"APP_ENV": "prod"})


def test_old_protected_database_is_refused_before_a_seed_connection(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "scripts.dev.manager_plan70_demo.connect_plan70", lambda dsn: calls.append(dsn)
    )
    with pytest.raises(SystemExit):
        seed_plan70_demo(ADMIN.replace("plan70", "plan68"))
    assert calls == []


def test_native_profile_turns_the_manager_agent_on():
    from scripts.dev.run_manager_demo import enable_manager_demo

    target = {"APP_ENV": "dev", "DATABASE_URL": APP, "STOREOS_SERVICE_DSN": ADMIN}
    enable_manager_demo(target)
    assert target["MANAGER_AGENT_ENABLED"] == "1"


def test_seed_contains_only_two_owned_synthetic_stores_and_never_resets(monkeypatch):
    statements = []
    principals = []

    class Database:
        rowcount = 0

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def transaction(self):
            return self

        def cursor(self):
            return self

        def execute(self, sql, params=()):
            statements.append((sql, params))
            return self

        def fetchone(self):
            return (True,)

    monkeypatch.setattr("scripts.dev.manager_plan70_demo.connect_plan70", lambda dsn: Database())
    monkeypatch.setattr(
        demo,
        "_ensure_plan70_principal",
        lambda conn: principals.append(conn) or service_principal_id(DEV_TENANT_ID),
    )
    result = seed_plan70_demo(ADMIN)
    stores = [params for sql, params in statements if sql.startswith("INSERT INTO stores(")]
    memberships = [
        params for sql, params in statements if sql.startswith("INSERT INTO tenant_memberships(")
    ]
    assert len(stores) == len(memberships) == 2
    assert {params[0] for params in stores} == {DEV_STORE_ID, SECOND_STORE_ID}
    assert all(params[1] == DEV_TENANT_ID for params in stores)
    assert all(params[1:3] == (DEV_TENANT_ID, DEV_ACTOR_ID) for params in memberships)
    assert not any(
        any(word in sql for word in ("TRUNCATE", "DROP", "DELETE", "signing_keys"))
        for sql, _ in statements
    )
    assert result["database"] == "storeos_dev_plan70_e2e"
    assert len(principals) == 1
    assert result["service_principal_id"] == service_principal_id(DEV_TENANT_ID)


def test_missing_standard_owner_fixture_is_rejected_before_any_seed_write(monkeypatch):
    statements = []

    class Database:
        rowcount = 0

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def transaction(self):
            return self

        def cursor(self):
            return self

        def execute(self, sql, params=()):
            statements.append((sql, params))
            return self

        def fetchone(self):
            return (False,)

    monkeypatch.setattr("scripts.dev.manager_plan70_demo.connect_plan70", lambda dsn: Database())
    with pytest.raises(SystemExit, match="표준 개발"):
        seed_plan70_demo(ADMIN)
    assert statements and all(sql.startswith("SELECT") for sql, _ in statements)


@pytest.mark.parametrize(
    "member_store,member_tenant,member_actor,role,status,allowed",
    [
        (None, DEV_TENANT_ID, DEV_ACTOR_ID, "owner", "active", True),
        (DEV_STORE_ID, DEV_TENANT_ID, DEV_ACTOR_ID, "owner", "active", True),
        (SECOND_STORE_ID, DEV_TENANT_ID, DEV_ACTOR_ID, "owner", "active", False),
        (None, "another-tenant", DEV_ACTOR_ID, "owner", "active", False),
        (None, DEV_TENANT_ID, "another-owner", "owner", "active", False),
        (None, DEV_TENANT_ID, DEV_ACTOR_ID, "store_manager", "active", False),
        (None, DEV_TENANT_ID, DEV_ACTOR_ID, "owner", "revoked", False),
    ],
    ids=[
        "tenant-wide",
        "first-store",
        "other-store",
        "other-tenant",
        "other-actor",
        "role",
        "revoked",
    ],
)
def test_standard_active_owner_bootstrap_scope(
    monkeypatch, member_store, member_tenant, member_actor, role, status, allowed
):
    # Execute the relational prerequisite query instead of preselecting a fake
    # boolean. PostgreSQL-only synthetic writes are recorded without execution.
    db = sqlite3.connect(":memory:")
    db.executescript(
        "CREATE TABLE tenants(id TEXT); CREATE TABLE stores(id TEXT,tenant_id TEXT);"
        "CREATE TABLE tenant_memberships(tenant_id TEXT,store_id TEXT,user_id TEXT,"
        "role TEXT,status TEXT);"
        "CREATE TABLE users(id TEXT,tenant_id TEXT,role TEXT);"
    )
    db.execute("INSERT INTO tenants VALUES (?)", (DEV_TENANT_ID,))
    db.execute("INSERT INTO stores VALUES (?,?)", (DEV_STORE_ID, DEV_TENANT_ID))
    db.execute(
        "INSERT INTO tenant_memberships VALUES (?,?,?,?,?)",
        (member_tenant, member_store, member_actor, role, status),
    )
    writes = []
    principals = []

    class Database:
        rowcount = 0

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def transaction(self):
            return self

        def cursor(self):
            return self

        def execute(self, sql, params=()):
            if sql.startswith("SELECT"):
                self.result = db.execute(sql.replace("%s", "?"), params).fetchone()
            else:
                writes.append(sql)
            return self

        def fetchone(self):
            return self.result

    monkeypatch.setattr("scripts.dev.manager_plan70_demo.connect_plan70", lambda dsn: Database())
    monkeypatch.setattr(
        demo,
        "_ensure_plan70_principal",
        lambda conn: principals.append(conn) or service_principal_id(DEV_TENANT_ID),
    )
    try:
        if allowed:
            assert seed_plan70_demo(ADMIN)["database"] == "storeos_dev_plan70_e2e"
            assert writes
            assert len(principals) == 1
        else:
            with pytest.raises(SystemExit, match="표준 개발"):
                seed_plan70_demo(ADMIN)
            assert writes == []
            assert principals == []
    finally:
        db.close()


def test_seed_cli_routes_new_database_without_legacy_seed(monkeypatch):
    from scripts.seed import seed_manager_demo as entrypoint

    called = []
    monkeypatch.setattr(
        "scripts.dev.manager_plan70_demo.seed_plan70_demo",
        lambda dsn: called.append(dsn) or {"store_ids": [DEV_STORE_ID, SECOND_STORE_ID]},
    )

    def forbid_legacy(*args):
        raise AssertionError("PLAN70 must not enter the old signed pipeline seed")

    monkeypatch.setattr(entrypoint, "seed_manager_demo", forbid_legacy)
    monkeypatch.setattr(entrypoint, "_require_local_dev_database", forbid_legacy)
    assert entrypoint.main([ADMIN]) == 0
    assert called == [ADMIN]


def test_demo_api_injects_the_actual_memory_and_approval_services(monkeypatch):
    import src.infrastructure.api.main as api
    from scripts.dev import run_local_dev_api
    from src.infrastructure.api.product_approvals import PostgresProductApprovalService
    from src.infrastructure.composition import parts
    from src.infrastructure.persistence.manager_staff_contact import PostgresManagerStaffContacts

    for name, value in {
        "APP_ENV": "dev",
        "DATABASE_URL": APP,
        "STOREOS_SERVICE_DSN": ADMIN,
    }.items():
        monkeypatch.setenv(name, value)
    marker = object()
    monkeypatch.setattr(parts, "build_manager_memory_service", lambda factory: marker)
    monkeypatch.setattr(api, "create_app", lambda **kwargs: kwargs)
    monkeypatch.setattr(run_local_dev_api, "build_local_dev_invitation_acceptance", lambda: None)
    built = build_plan70_demo_app()
    assert built["manager_memory_service"] is marker
    assert isinstance(built["product_approval_service"], PostgresProductApprovalService)
    # 직원 연락 승인(PLAN70 7.4)은 이 소유자가 있어야 승인함이 검토하고 결정할 수 있다.
    contact_owner = built["product_approval_service"]._manager_contact_owner
    assert isinstance(contact_owner, PostgresManagerStaffContacts)
    assert "manager_message_processing_ready" not in built


def request(messages):
    return SimpleNamespace(
        request_id="native-1",
        raw_payload={"messages": messages},
        tool_schemas=tuple(
            {"function": {"name": name}} for name in ("manager_answer", "manager_propose_intents")
        ),
    )


def test_native_fixed_gateway_proposes_then_publishes_then_stops():
    gateway = Plan70DemoGateway({"APP_ENV": "dev"})
    first = gateway.complete(
        request([{"role": "user", "content": "오늘 마진 확인해 주세요"}]), None, None
    )
    assert first.tool_calls[0].name == "manager_propose_intents"
    assert "고정 모델 시연:" in first.tool_calls[0].arguments["items"][0]["work_summary"]
    second = gateway.complete(
        request(
            [
                {"role": "user", "content": "오늘 마진 확인해 주세요"},
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": first.tool_calls[0].call_id,
                            "tool": "manager_propose_intents",
                            "arguments": "{}",
                        }
                    ],
                },
                {"role": "tool", "tool_call_id": first.tool_calls[0].call_id, "content": "{}"},
            ]
        ),
        None,
        None,
    )
    assert second.tool_calls[0].name == "manager_answer"
    final = gateway.complete(
        request(
            [
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": second.tool_calls[0].call_id,
                            "tool": "manager_answer",
                            "arguments": "{}",
                        }
                    ],
                },
                {"role": "tool", "tool_call_id": second.tool_calls[0].call_id, "content": "{}"},
            ]
        ),
        None,
        None,
    )
    assert final.tool_calls == () and final.output_ref


def test_native_fixed_gateway_supplies_the_explicit_synthetic_goal_review():
    gateway = Plan70DemoGateway({"APP_ENV": "dev"})
    response = gateway.complete(
        request([{"role": "user", "content": "묶음 목표로 상품별 마진을 확인해 주세요"}]),
        None,
        None,
    )
    [call] = response.tool_calls
    assert call.name == "manager_propose_intents"
    assert call.arguments["goal_title"] == "고정 모델 시연: 상품별 마진 준비 목표"
    assert len(call.arguments["items"]) == 2
    assert all(item["completion_conditions"] for item in call.arguments["items"])
    assert all(item["feature_id"] == "F05" for item in call.arguments["items"])


def test_owner_question_scenario_proposes_exact_future_check_then_operational_question():
    from types import SimpleNamespace

    gateway = demo.Plan70DemoGateway({"APP_ENV": "dev"})

    def request(messages, names):
        return SimpleNamespace(
            request_id="synthetic-owner-question",
            raw_payload={"messages": messages},
            tool_schemas=tuple({"function": {"name": name}} for name in names),
        )

    before = datetime.now(UTC)
    proposal = gateway.complete(
        request(
            [{"role": "user", "content": "[owner-question test]"}],
            ("manager_answer", "manager_propose_intents"),
        ),
        None,
        None,
    )
    [call] = proposal.tool_calls
    assert call.name == "manager_propose_intents"
    [item] = call.arguments["items"]
    assert item["kind"] == "check" and item["feature_id"] == "F06"
    assert "[owner-question" in item["work_summary"]
    assert (datetime.fromisoformat(item["due_at"]) - before).total_seconds() >= 14
    question = gateway.complete(
        request(
            [{"role": "system", "content": item["work_summary"]}],
            ("manager_answer", "ask_owner", "handover"),
        ),
        None,
        None,
    )
    [call] = question.tool_calls
    assert call.name == "ask_owner" and call.arguments["conflicting_instructions"] is True
    assert "case_id" not in call.arguments
