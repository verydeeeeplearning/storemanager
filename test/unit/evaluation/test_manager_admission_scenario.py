from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from src.domain.errors import PermissionDenied
from src.infrastructure.evaluation.application_scenarios import AuthenticatedEvalPrincipal
from src.infrastructure.evaluation.manager_admission_scenario import (
    ManagerAdmissionScenario,
    TrustedManagerAdmissionFixture,
)
from test.unit.evaluation.test_feature_evaluation import candidate, case


def prepared():
    principal = AuthenticatedEvalPrincipal(
        "principal:fixture-owner", "tenant-a", "auth:server-session"
    )
    fixture = TrustedManagerAdmissionFixture(
        principal=principal,
        case=case(),
        candidate=candidate(),
        environment_ref="env:local",
        approval_ref="approval:reviewed-local-executor",
        fixture_refs=case().fixture_refs,
        identity=SimpleNamespace(
            tenant_id="tenant-a", actor_id="actor-a", role="owner", store_id="store-a"
        ),
        context=SimpleNamespace(
            identity=SimpleNamespace(
                tenant_id="tenant-a",
                store_id="store-a",
                run_id="run-a",
                authority_context={
                    "manager_message_id": "message-a",
                    "acting_for_actor_id": "actor-a",
                    "acting_for_role": "owner",
                },
            )
        ),
        message_id="message-a",
        database_name="storeos_plan71_eval_unit",
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )
    adapter = ManagerAdmissionScenario(
        fixture=fixture,
        app_factory=lambda: pytest.fail("unauthenticated DB access"),
        intents=SimpleNamespace(),
        assert_current=lambda context: None,
        drive=lambda: pytest.fail("unauthenticated driver invocation"),
    )
    return adapter, fixture


@pytest.mark.parametrize(
    "change",
    ["principal", "authentication", "tenant", "candidate", "case", "approval", "environment"],
)
def test_forged_or_substituted_binding_is_rejected_before_product_access(change):
    adapter, fixture = prepared()
    args = dict(
        principal=fixture.principal,
        case=fixture.case,
        candidate=fixture.candidate,
        executor_approval_ref=fixture.approval_ref,
        environment_ref=fixture.environment_ref,
    )
    if change in {"principal", "authentication", "tenant"}:
        field = {
            "principal": "principal_ref",
            "authentication": "authentication_ref",
            "tenant": "tenant_id",
        }[change]
        args["principal"] = replace(fixture.principal, **{field: "forged:value"})
    elif change == "candidate":
        args["candidate"] = replace(fixture.candidate, source_tree_digest="b" * 64)
    elif change == "case":
        args["case"] = replace(fixture.case, fixture_ref="fixture:unreviewed")
    else:
        args["executor_approval_ref" if change == "approval" else "environment_ref"] = (
            "forged:value"
        )
    with pytest.raises(PermissionDenied):
        adapter.resolve(**args)


@pytest.mark.parametrize(
    "host,hostaddr,dbname",
    [
        ("remote.example", "", "storeos_plan71_eval_unit"),
        ("127.0.0.1", "203.0.113.1", "storeos_plan71_eval_unit"),
        ("127.0.0.1", "127.0.0.1", "customer_live"),
        ("127.0.0.1", "127.0.0.1", "storeos_plan71_eval_unapproved"),
    ],
)
def test_isolation_rejects_connection_before_any_customer_sql_and_closes(host, hostaddr, dbname):
    _, fixture = prepared()
    closed = []

    class _Connection:
        # psycopg connections close when their `with` block exits; the scenario must
        # use the factory only inside `with` (test_connection_factory_contract).
        info = SimpleNamespace(host=host, hostaddr=hostaddr, dbname=dbname)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            closed.append(True)
            return False

        def execute(self, *args):
            pytest.fail("customer SQL before isolation check")

    conn = _Connection()
    adapter = ManagerAdmissionScenario(
        fixture=fixture,
        app_factory=lambda: conn,
        intents=SimpleNamespace(confirm=lambda *args: pytest.fail("unexpected confirmation")),
        assert_current=lambda context: pytest.fail("unexpected current-run lookup"),
        drive=lambda: pytest.fail("unexpected driver invocation"),
    )
    with pytest.raises(PermissionDenied, match="isolated loopback"):
        adapter.resolve(
            principal=fixture.principal,
            case=fixture.case,
            candidate=fixture.candidate,
            executor_approval_ref=fixture.approval_ref,
            environment_ref=fixture.environment_ref,
        )
    assert closed == [True]


@pytest.mark.parametrize(
    "change",
    [
        "customer",
        "redirect",
        "wrong_role",
        "actual_redirect",
        "actual_database",
        "actual_role",
        "unapproved_name",
        "mixed_endpoints",
        "valid",
    ],
)
def test_migration_preflight_runs_before_inherited_schema_reset(change):
    from test.integration.test_feature_eval_manager_admission_pg import isolated_migration

    database = "customer_live" if change == "unapproved_name" else "storeos_plan71_eval_unit"
    targets = [
        (role, f"postgresql://{role}:password@127.0.0.1:55468/{database}")
        for role in ("postgres", "app", "sandbox_control")
    ]
    if change == "customer":
        targets[1] = ("app", "postgresql://app:password@127.0.0.1:55468/customer_live")
    elif change == "redirect":
        targets[1] = ("app", targets[1][1] + "?hostaddr=203.0.113.1")
    elif change == "wrong_role":
        targets[1] = ("app", targets[1][1].replace("//app:", "//postgres:"))
    events = []

    def connect(dsn, **kwargs):
        role = dsn.split("//", 1)[1].split(":", 1)[0]
        events.append("connect:" + role)
        return SimpleNamespace(
            info=SimpleNamespace(
                host="127.0.0.1",
                dbname="customer_live" if change == "actual_database" else database,
                hostaddr=(
                    "203.0.113.1"
                    if change == "actual_redirect"
                    else "::1"
                    if change == "mixed_endpoints" and role != "postgres"
                    else "127.0.0.1"
                ),
                user="app" if change == "actual_role" else role,
                port=55468,
            ),
            close=lambda: events.append("close:" + role),
            execute=lambda *args: pytest.fail("SQL during isolation check"),
        )

    def migrate():
        events.append("migration-sql")
        yield True

    execution = isolated_migration(database, targets, connect, migrate)
    if change == "valid":
        assert list(execution) == [True]
        assert events == [
            "connect:postgres",
            "close:postgres",
            "connect:app",
            "close:app",
            "connect:sandbox_control",
            "close:sandbox_control",
            "migration-sql",
        ]
    else:
        with pytest.raises(PermissionDenied):
            list(execution)
        assert "migration-sql" not in events
        if change == "mixed_endpoints":
            assert events == [
                "connect:postgres",
                "close:postgres",
                "connect:app",
                "close:app",
                "connect:sandbox_control",
                "close:sandbox_control",
            ]
        else:
            assert events == (
                ["connect:postgres", "close:postgres"]
                if change in {"actual_redirect", "actual_database", "actual_role"}
                else []
            )


@pytest.mark.parametrize("required", [False, True])
def test_profile_fixture_missing_target_never_invokes_inherited_migration(monkeypatch, required):
    from test.integration import test_feature_eval_manager_admission_pg as module

    monkeypatch.delenv("STOREOS_FEATURE_EVAL_DATABASE", raising=False)
    monkeypatch.setenv("STOREOS_REQUIRE_PG", "1" if required else "0")
    monkeypatch.setattr(
        module,
        "psycopg",
        SimpleNamespace(
            connect=lambda *args, **kwargs: pytest.fail("connection before profile validation")
        ),
    )
    monkeypatch.setattr(
        module,
        "pg_support",
        SimpleNamespace(
            _ADMIN_DSN="postgresql://postgres:password@127.0.0.1:55468/customer_live",
            _APP_DSN="postgresql://app:password@127.0.0.1:55468/customer_live",
            _SANDBOX_CONTROL_DSN="postgresql://sandbox_control:password@127.0.0.1:55468/customer_live",
            pg_migrated=SimpleNamespace(__wrapped__=lambda: pytest.fail("unapproved schema reset")),
        ),
    )
    with pytest.raises(PermissionDenied if required else pytest.skip.Exception):
        list(
            module.pg_migrated.__wrapped__(
                SimpleNamespace(
                    getfixturevalue=lambda name: pytest.fail("parent requested before validation"),
                )
            )
        )


@pytest.mark.parametrize("redirect", [False, True])
def test_profile_validates_endpoints_then_requests_the_shared_parent_fixture(monkeypatch, redirect):
    from test.integration import test_feature_eval_manager_admission_pg as module

    database = "storeos_plan71_eval_unit"
    monkeypatch.setenv("STOREOS_FEATURE_EVAL_DATABASE", database)
    events = []

    def parent(name):
        assert name == "pg_migrated"
        events.append("parent-fixture")
        return True

    def connect(dsn, **kwargs):
        role = dsn.split("//", 1)[1].split(":", 1)[0]
        events.append("connect:" + role)
        return SimpleNamespace(
            info=SimpleNamespace(
                host="127.0.0.1",
                hostaddr="203.0.113.1" if redirect else "127.0.0.1",
                port=55570,
                dbname=database,
                user=role,
            ),
            close=lambda: events.append("close:" + role),
        )

    monkeypatch.setattr(module, "psycopg", SimpleNamespace(connect=connect))
    monkeypatch.setattr(
        module,
        "pg_support",
        SimpleNamespace(
            _ADMIN_DSN=f"postgresql://postgres:password@127.0.0.1:55570/{database}",
            _APP_DSN=f"postgresql://app:password@127.0.0.1:55570/{database}",
            _SANDBOX_CONTROL_DSN=f"postgresql://sandbox_control:password@127.0.0.1:55570/{database}",
            pg_migrated=SimpleNamespace(__wrapped__=lambda: pytest.fail("raw duplicate migration")),
        ),
    )
    execution = module.pg_migrated.__wrapped__(SimpleNamespace(getfixturevalue=parent))
    if redirect:
        with pytest.raises(PermissionDenied):
            list(execution)
        assert "parent-fixture" not in events
    else:
        assert list(execution) == [True]
        assert events == [
            "connect:postgres",
            "close:postgres",
            "connect:app",
            "close:app",
            "connect:sandbox_control",
            "close:sandbox_control",
            "parent-fixture",
        ]
