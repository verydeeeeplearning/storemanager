from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

import pytest
import scripts.db.contract_runtime_executable_digest as digest_contract
import scripts.db.migrate_storeos as migrations
from scripts.db.migrate_storeos import _reject_untracked_schema, migration_dsn, migration_files
from src.infrastructure.runtime.executable_digest import EXECUTABLE_BUNDLE_FILES


def test_migration_bootstrap_requires_environment_specific_opt_in() -> None:
    with pytest.raises(RuntimeError, match="STOREOS_LOCAL_MIGRATIONS"):
        migration_dsn({"STOREOS_MIGRATION_DSN": "postgresql://local"})
    with pytest.raises(RuntimeError, match="STOREOS_PRODUCTION_MIGRATIONS"):
        migration_dsn(
            {
                "APP_ENV": "prod",
                "STOREOS_LOCAL_MIGRATIONS": "1",
                "STOREOS_MIGRATION_DSN": "postgresql://production",
            }
        )
    assert (
        migration_dsn(
            {
                "APP_ENV": "prod",
                "STOREOS_PRODUCTION_MIGRATIONS": "1",
                "STOREOS_MIGRATION_DSN": "postgresql://production",
            }
        )
        == "postgresql://production"
    )


def test_local_migration_bootstrap_discovers_ordered_sql_files() -> None:
    names = [path.name for path in migration_files()]
    assert names[0] == "0001_init.sql"
    assert names == sorted(names)
    assert "0015_phase2_platform.sql" in names
    assert "0041_soft_memory_subject_authority.sql" in names
    assert "0048_runtime_executable_digest.sql" in names
    assert "0049_hitl_approval_timeout.sql" in names
    assert "0052_policy_snapshot_delegation_v3.sql" in names
    assert "0053_f05_margin_read_model.sql" in names
    assert "0054_f04_attendance_corrections.sql" in names


def test_executable_digest_expand_keeps_v1_writers_and_defers_contract_guards() -> None:
    expand = Path(
        "src/infrastructure/persistence/migrations/0048_runtime_executable_digest.sql"
    ).read_text(encoding="utf-8")
    expand_sql = "\n".join(
        line for line in expand.splitlines() if not line.lstrip().startswith("--")
    )

    assert "snapshot_schema_version IN (1, 2)" in expand_sql
    assert "CONSTRAINT graph_runs_runtime_executable_digest_v2 CHECK" in expand_sql
    assert "ADD COLUMN executable_digest text NULL" in expand_sql
    assert "CREATE TRIGGER" not in expand_sql
    assert "snapshot_schema_version IS DISTINCT FROM 2" in expand_sql
    assert expand_sql.count("NOT VALID") == 2
    assert "\nUPDATE " not in expand_sql
    assert "\nDELETE " not in expand_sql
    assert "\nTRUNCATE " not in expand_sql


def _contract(prefix: str) -> Path:
    matches = [item for item in digest_contract.CONTRACT_FILES if item.name.startswith(prefix)]
    assert len(matches) == 1, (
        f"{prefix} contract 파일을 못 찾았다: {digest_contract.CONTRACT_FILES}"
    )
    return matches[0]


def test_every_contract_file_is_applied_and_lives_outside_migrations() -> None:
    """🔴 **파일 하나를 상수로 박아 두면 새 contract 는 프로덕션에서 영영 안 돈다.**

    예전 스크립트는 `0048` 경로 하나만 들고 있었다. 테스트 fixture 는 `contracts/` 를
    통째로 적용하므로 새 파일을 더해도 **로컬은 초록**이고 배포에서만 조용히 빠진다 —
    그 부재는 오류가 아니라 침묵이다(PLAN_54 C3 Phase 2).
    """

    assert len(digest_contract.CONTRACT_FILES) >= 2, (
        f"contract 열거가 {len(digest_contract.CONTRACT_FILES)}건이다 — glob 이 어긋났나?"
    )
    for item in digest_contract.CONTRACT_FILES:
        assert item.parent.name == "contracts"
        assert item not in migration_files()
    assert list(digest_contract.CONTRACT_FILES) == sorted(digest_contract.CONTRACT_FILES), (
        "cutover 는 앞 파일이 만든 상태를 전제한다 — 정렬 순서로 적용해야 한다"
    )


def test_delegation_v4_contract_cuts_over_after_the_expand_migration() -> None:
    sql = _contract("0087").read_text(encoding="utf-8")

    assert "delegation v4 expand migration is not applied" in sql
    assert "OLD.snapshot_schema_version IN (1, 2, 3)" in sql
    assert "IS DISTINCT FROM 4" in sql
    for key in ("forbidden_actions", "allowed_a0_actions"):
        assert key in sql


def test_executable_digest_contract_is_separate_atomic_and_complete() -> None:
    contract = _contract("0048")
    source = contract.read_text(encoding="utf-8")
    sql = "\n".join(line for line in source.splitlines() if not line.lstrip().startswith("--"))

    assert contract.parent.name == "contracts"
    assert contract not in migration_files()
    assert "LOCK TABLE graph_runs, model_versions" in sql
    assert "IN SHARE ROW EXCLUSIVE MODE" in sql
    assert "graph_runs_runtime_executable_digest_v2" in sql
    assert "attname = 'executable_digest'" in sql
    for trigger in (
        "graph_runs_executable_digest_guard",
        "model_versions_executable_digest_guard",
        "runtime_canary_executable_digest_guard",
        "promotion_proposals_executable_digest_guard",
        "automation_registry_executable_digest_guard",
    ):
        assert f"CREATE TRIGGER {trigger}" in sql
    assert "TG_OP = 'UPDATE'" in sql
    assert "new_value IS NOT DISTINCT FROM old_value" in sql
    assert "NEW.snapshot_schema_version IS DISTINCT FROM 3" in sql
    assert "OLD.snapshot_schema_version IN (1, 2)" in sql
    assert "NEW.runtime_identity IS NOT DISTINCT FROM OLD.runtime_identity" in sql
    assert "NEW.policy_snapshot IS NOT DISTINCT FROM OLD.policy_snapshot" in sql
    assert "NEW.status = 'failed'" in sql
    assert "NEW.termination_reason = 'version_unavailable'" in sql
    assert "'baseline_variant', 'candidate_variant', 'selected_variant'" in sql
    assert "'candidate_bundle', 'known_good_bundle', 'runtime_identity'" in sql
    assert "CREATE TRIGGER deep_agent_executable_digest_guard" in sql
    assert "BEFORE UPDATE ON deep_agent_jobs" in sql
    assert "NEW.error_code = 'version_unavailable'" in sql
    assert "parent_identity ->> 'executable_digest'" in sql
    assert "IS DISTINCT FROM NEW.executable_digest" in sql
    assert "\nUPDATE " not in sql
    assert "\nDELETE " not in sql
    assert "\nTRUNCATE " not in sql


def test_delegation_v3_migration_is_additive_without_authority_backfill() -> None:
    source = Path(
        "src/infrastructure/persistence/migrations/0052_policy_snapshot_delegation_v3.sql"
    ).read_text(encoding="utf-8")
    sql = "\n".join(line for line in source.splitlines() if not line.lstrip().startswith("--"))

    assert "snapshot_schema_version IN (1, 2, 3)" in sql
    assert "CONSTRAINT graph_runs_runtime_delegation_v3 CHECK" in sql
    assert "OLD.snapshot_schema_version IN (1, 2)" in sql
    assert "NEW.snapshot_schema_version IS DISTINCT FROM 3" in sql
    assert "delegation_policy_ref" in sql
    assert "compiled_authorization_digest" in sql
    assert "revocation_epoch" in sql
    assert "\nUPDATE " not in sql
    assert "\nDELETE " not in sql
    assert "\nTRUNCATE " not in sql


def test_f05_margin_read_model_is_additive_versioned_and_fixture_free() -> None:
    source = Path(
        "src/infrastructure/persistence/migrations/0053_f05_margin_read_model.sql"
    ).read_text(encoding="utf-8")
    sql = "\n".join(line for line in source.splitlines() if not line.lstrip().startswith("--"))

    assert "ADD COLUMN effective_from date NOT NULL" in sql
    assert "ADD COLUMN ingested_at timestamptz NOT NULL" in sql
    assert "lower(btrim(source)) <> 'fixture'" in sql
    assert "menu_costs_effective_lookup_idx" in sql
    assert "\nUPDATE " not in sql
    assert "\nDELETE " not in sql
    assert "\nTRUNCATE " not in sql


def test_f04_correction_ledger_is_append_only_rls_scoped_and_a2_bound() -> None:
    source = Path(
        "src/infrastructure/persistence/migrations/0054_f04_attendance_corrections.sql"
    ).read_text(encoding="utf-8")
    sql = "\n".join(line for line in source.splitlines() if not line.lstrip().startswith("--"))

    assert "approval_contract = 'A2'" in sql
    assert "attendance_correction_event_chain" in sql
    assert "BEFORE UPDATE OR DELETE ON attendance_correction_events" in sql
    assert "ALTER TABLE %I FORCE ROW LEVEL SECURITY" in sql
    assert "FOREIGN KEY (tenant_id, store_id, original_attendance_id)" in sql
    assert "A2 attendance correction requires maker-checker review" in sql
    assert "only the employee subject may dispute a correction" in sql
    assert "REVOKE UPDATE,DELETE,TRUNCATE" in sql
    assert sql.count("SECURITY INVOKER") == 2
    assert sql.count("SET search_path = pg_catalog, public, app") == 2


def test_runtime_digest_contract_requires_production_post_drain_opt_in(monkeypatch) -> None:
    with pytest.raises(RuntimeError, match="production-only"):
        digest_contract.contract_dsn(
            {
                "APP_ENV": "dev",
                "STOREOS_PRODUCTION_RUNTIME_DIGEST_CONTRACT": "1",
                "STOREOS_MIGRATION_DSN": "postgresql://admin/db",
            }
        )
    with pytest.raises(RuntimeError, match="after drain"):
        digest_contract.contract_dsn(
            {"APP_ENV": "prod", "STOREOS_MIGRATION_DSN": "postgresql://admin/db"}
        )

    calls: list[tuple[str, tuple[Path, ...]]] = []
    monkeypatch.setattr(
        digest_contract,
        "apply_migrations",
        lambda dsn, files: calls.append((dsn, tuple(files))) or ([files[0].name], []),
    )
    env = {
        "APP_ENV": "production",
        "STOREOS_PRODUCTION_RUNTIME_DIGEST_CONTRACT": "1",
        "STOREOS_MIGRATION_DSN": "postgresql://admin/db",
    }

    assert digest_contract.run_contract(env) == (
        ["0048_runtime_executable_digest_contract.sql"],
        [],
    )
    # 🔒 **전부** 넘긴다. 하나만 넘기면 새 cutover 가 배포에서 조용히 빠진다.
    assert calls == [("postgresql://admin/db", digest_contract.CONTRACT_FILES)]


def test_runtime_digest_contract_entrypoint_is_shipped_and_digest_bound() -> None:
    entrypoint = "scripts/db/contract_runtime_executable_digest.py"
    dockerfile = Path("deploy/api/Dockerfile").read_text(encoding="utf-8")

    assert f"COPY {entrypoint} /app/{entrypoint}" in dockerfile
    assert entrypoint in EXECUTABLE_BUNDLE_FILES


def test_local_migration_bootstrap_does_not_adopt_an_untracked_schema() -> None:
    tracker = Mock()
    tracker.fetchone.return_value = (None,)
    state_schema = Mock()
    state_schema.fetchone.return_value = ("tenants",)
    conn = Mock()
    conn.execute.side_effect = [tracker, state_schema]

    with pytest.raises(RuntimeError, match="untracked Store OS schema"):
        _reject_untracked_schema(conn)


@pytest.mark.parametrize(
    "app_dsn",
    (
        None,
        "user=app password=app",
        "user=app password=Short1!",
        "user=runtime password=StrongAppRuntime-2026!Key",
    ),
)
def test_production_rejects_missing_default_weak_or_wrong_app_credentials_before_migration(
    monkeypatch, app_dsn
) -> None:
    called: list[str] = []
    monkeypatch.setattr(
        migrations,
        "apply_migrations",
        lambda _dsn: called.append("migrate") or ([], []),
    )
    env = {
        "APP_ENV": "prod",
        "STOREOS_PRODUCTION_MIGRATIONS": "1",
        "STOREOS_MIGRATION_DSN": "postgresql://admin/db",
    }
    if app_dsn is not None:
        env["STOREOS_APP_DSN"] = app_dsn

    with pytest.raises(RuntimeError, match="STOREOS_APP_DSN"):
        migrations.run_migrations(env)

    assert called == []


class _RoleResult:
    def __init__(self, row) -> None:
        self._row = row

    def fetchone(self):
        return self._row


class _RoleConnection:
    def __init__(self, existing=None) -> None:
        self.calls: list[tuple[str, object]] = []
        self.existing = existing

    def __enter__(self):
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def execute(self, query: str, params=None):
        self.calls.append((query, params))
        if query.startswith("SELECT 1 FROM pg_roles"):
            return _RoleResult(None if self.existing is None else (1,))
        if query.startswith("SELECT rolsuper") and "FROM pg_roles" in query:
            return _RoleResult(self.existing)
        if query.startswith("SELECT rolsuper"):
            return _RoleResult(
                (False, False, False, False, False, "SCRAM-SHA-256$4096:salt$stored:server")
            )
        return _RoleResult(None)


def test_fresh_production_app_role_is_created_with_scram_and_no_bypass(monkeypatch) -> None:
    import psycopg

    conn = _RoleConnection()
    monkeypatch.setattr(psycopg, "connect", lambda *_a, **_kw: conn)
    password = "StrongAppRuntime-2026!Key"

    migrations.provision_production_app_role("postgresql://admin/db", password)

    assert conn.calls[0][0] == "SET password_encryption = 'scram-sha-256'"
    create = next(call for call in conn.calls if call[0].startswith("CREATE ROLE app"))
    assert "NOSUPERUSER NOBYPASSRLS" in create[0]
    assert "NOCREATEDB NOCREATEROLE NOREPLICATION" in create[0]
    assert f"PASSWORD '{password}'" in create[0]


def test_existing_app_password_can_rotate_under_a_managed_non_superuser(monkeypatch) -> None:
    import psycopg

    class ManagedConnection(_RoleConnection):
        def execute(self, query: str, params=None):
            if query.startswith("ALTER ROLE app") and any(
                attribute in query for attribute in ("SUPERUSER", "BYPASSRLS", "REPLICATION")
            ):
                raise RuntimeError("managed administrator cannot change privileged attributes")
            return super().execute(query, params)

    conn = ManagedConnection(existing=(False, False, False, False, False))
    monkeypatch.setattr(psycopg, "connect", lambda *_a, **_kw: conn)
    migrations.provision_production_app_role("postgresql://admin/db", "StrongAppRuntime-2026!Key")
    alter = next(query for query, _ in conn.calls if query.startswith("ALTER ROLE app"))
    assert "LOGIN PASSWORD" in alter
    assert any("FROM pg_roles" in query for query, _ in conn.calls)
    assert any("FROM pg_authid" in query for query, _ in conn.calls)


@pytest.mark.parametrize("privilege", range(5))
def test_existing_privileged_app_is_rejected_before_password_rotation(
    monkeypatch, privilege
) -> None:
    import psycopg

    flags = [False] * 5
    flags[privilege] = True
    conn = _RoleConnection(existing=tuple(flags))
    monkeypatch.setattr(psycopg, "connect", lambda *_a, **_kw: conn)
    with pytest.raises(RuntimeError, match="app role privilege"):
        migrations.provision_production_app_role(
            "postgresql://admin/db", "StrongAppRuntime-2026!Key"
        )
    assert not any(query.startswith("ALTER ROLE") for query, _ in conn.calls)


def test_production_migration_provisions_only_the_exact_reviewed_lab01_bundle(
    monkeypatch,
) -> None:
    calls: list[object] = []
    bundle = object()
    monkeypatch.setattr(
        migrations,
        "provision_production_app_role",
        lambda dsn, password: calls.append(("role", dsn, password)),
    )
    monkeypatch.setattr(
        migrations,
        "apply_migrations",
        lambda dsn: calls.append(("migrations", dsn)) or (["0037.sql"], []),
    )
    monkeypatch.setattr(
        migrations,
        "load_reviewed_lab01_bundle",
        lambda **kwargs: calls.append(("load-review", kwargs)) or bundle,
    )
    monkeypatch.setattr(
        migrations,
        "provision_production_workspace_role",
        lambda dsn, password: calls.append(("workspace-role", dsn, password)),
    )
    monkeypatch.setattr(
        migrations,
        "provision_reviewed_lab01_rules",
        lambda dsn, loaded: calls.append(("rules", dsn, loaded)),
    )
    env = {
        "APP_ENV": "production",
        "STOREOS_PRODUCTION_MIGRATIONS": "1",
        "STOREOS_MIGRATION_DSN": "postgresql://admin/db",
        "STOREOS_APP_DSN": "user=app password=StrongAppRuntime-2026!Key",
        "STOREOS_WORKSPACE_PROVISIONING_DSN": (
            "user=workspace_bootstrap password=StrongBootstrapRuntime-2026!Key"
        ),
        "LAB01_TRUSTED_REVIEWER_KEYS_JSON": (
            '{"reviewer-key":"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="}'
        ),
    }

    assert migrations.run_migrations(env) == (["0037.sql"], [])
    assert calls == [
        ("role", "postgresql://admin/db", "StrongAppRuntime-2026!Key"),
        ("migrations", "postgresql://admin/db"),
        ("workspace-role", "postgresql://admin/db", "StrongBootstrapRuntime-2026!Key"),
        (
            "load-review",
            {
                "trusted_reviewer_keys": {
                    "reviewer-key": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
                }
            },
        ),
        ("rules", "postgresql://admin/db", bundle),
    ]


@pytest.mark.parametrize(
    "dsn",
    [
        None,
        "user=app password=StrongBootstrapRuntime-2026!Key",
        "user=workspace_bootstrap password=weak",
    ],
)
def test_workspace_credential_is_validated_before_any_production_ddl(monkeypatch, dsn):
    calls = []
    monkeypatch.setattr(migrations, "provision_production_app_role", lambda *_: calls.append("app"))
    monkeypatch.setattr(migrations, "apply_migrations", lambda *_: calls.append("sql"))
    env = {
        "APP_ENV": "prod",
        "STOREOS_PRODUCTION_MIGRATIONS": "1",
        "STOREOS_MIGRATION_DSN": "postgresql://admin/db",
        "STOREOS_APP_DSN": "user=app password=StrongAppRuntime-2026!Key",
    }
    if dsn is not None:
        env["STOREOS_WORKSPACE_PROVISIONING_DSN"] = dsn
    with pytest.raises(RuntimeError, match="STOREOS_WORKSPACE_PROVISIONING_DSN"):
        migrations.run_migrations(env)
    assert calls == []


@pytest.mark.parametrize("unsafe", [None, 0, 1, 2, 3, 4, "membership"])
def test_workspace_login_does_not_activate_a_missing_or_privileged_role(monkeypatch, unsafe):
    import psycopg

    flags = [False] * 5
    if isinstance(unsafe, int):
        flags[unsafe] = True

    class WorkspaceConnection(_RoleConnection):
        def execute(self, query, params=None):
            if query.startswith("SELECT EXISTS"):
                self.calls.append((query, params))
                return _RoleResult((unsafe == "membership",))
            return super().execute(query, params)

    conn = WorkspaceConnection(existing=None if unsafe is None else tuple(flags))
    monkeypatch.setattr(psycopg, "connect", lambda *_args, **_kwargs: conn)
    with pytest.raises(RuntimeError, match="privilege verification"):
        migrations.provision_production_workspace_role("postgresql://admin/db", "synthetic")
    assert not any(query.startswith("ALTER ROLE") for query, _ in conn.calls)


def test_api_image_contains_only_the_lab01_release_evidence_from_docs() -> None:
    dockerfile = Path("deploy/api/Dockerfile").read_text(encoding="utf-8")
    dockerignore = Path(".dockerignore").read_text(encoding="utf-8")

    assert "COPY docs/release/lab01 /app/docs/release/lab01" in dockerfile
    assert "docs/*" in dockerignore
    assert "!docs/release/lab01/**" in dockerignore


def test_api_runtime_uses_pinned_minimal_wolfi_python_as_numeric_non_root() -> None:
    dockerfile = Path("deploy/api/Dockerfile").read_text(encoding="utf-8")

    assert (
        "FROM cgr.dev/chainguard/wolfi-base@sha256:"
        "771146c2dfc880902a185f060c3db5571473c46b267edd98c3119c83068dfb61 "
        "AS runtime"
    ) in dockerfile
    assert "python-3.12=3.12.13-r10" in dockerfile
    assert "tzdata=2026c-r0" in dockerfile
    assert "sqlite-libs=3.54.1-r0" in dockerfile
    assert "import sqlite3, ssl" in dockerfile
    assert "sqlite3.connect(':memory:').execute('SELECT 1')" in dockerfile
    assert "USER 65532:65532" in dockerfile
    assert "RUN useradd" not in dockerfile


def test_eval_gate_trigger_functions_pin_their_search_path() -> None:
    source = Path(
        "src/infrastructure/persistence/migrations/0038_eval_experiment_gate.sql"
    ).read_text(encoding="utf-8")

    # Seven trigger functions and two narrow app writer functions pin a catalog-first
    # search path.  Counting every definition prevents a later helper from silently
    # inheriting a caller-controlled path.
    assert source.count("SET search_path = pg_catalog, public") == 9
    for function_name in (
        "validate_eval_experiment_spec_actor",
        "validate_eval_experiment_review_actor",
        "validate_eval_experiment_evidence_insert",
        "reject_case_insert_into_frozen_eval_dataset",
        "require_new_promotion_experiment_evidence",
        "enforce_promotion_maker_checker",
        "enforce_promotion_proposal_immutability",
    ):
        assert f"REVOKE ALL ON FUNCTION {function_name}() FROM PUBLIC" in source
    assert "REVOKE ALL ON FUNCTION app.insert_eval_experiment_spec(" in source
    assert "REVOKE ALL ON FUNCTION app.insert_eval_experiment_review(" in source
