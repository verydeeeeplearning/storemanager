"""Apply Store OS state-plane migrations once per local database volume."""

from __future__ import annotations

import hashlib
import os
import string
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.db.migration_compatibility import FUNCTION_OWNERS, execution_sql  # noqa: E402
from src.infrastructure.app_env import is_prod  # noqa: E402
from src.infrastructure.persistence.lab01_rules import (  # noqa: E402
    lab01_trusted_reviewer_keys,
    load_reviewed_lab01_bundle,
    provision_reviewed_lab01_rules,
)

MIGRATIONS_DIR = ROOT / "src/infrastructure/persistence/migrations"
MIGRATION_LOCK_ID = 7_120_260_713
_FUNCTION_OWNERS = FUNCTION_OWNERS


def production_app_password(env: Mapping[str, str] = os.environ) -> str:
    """Validate the runtime role credential before any production migration runs."""
    return _production_role_password(env, "STOREOS_APP_DSN", "app")


def production_workspace_password(env: Mapping[str, str] = os.environ) -> str:
    return _production_role_password(
        env, "STOREOS_WORKSPACE_PROVISIONING_DSN", "workspace_bootstrap"
    )


def _production_role_password(env: Mapping[str, str], key: str, role: str) -> str:
    dsn = env.get(key)
    if not dsn:
        raise RuntimeError(f"{key} is required for production migration")
    from psycopg.conninfo import conninfo_to_dict

    try:
        credentials = conninfo_to_dict(dsn)
    except Exception:  # psycopg deliberately owns all supported DSN formats
        raise RuntimeError(f"{key} is invalid") from None
    if credentials.get("user") != role:
        raise RuntimeError(f"{key} username must be exactly {role}")
    password = credentials.get("password", "")
    if not isinstance(password, str):
        raise RuntimeError(f"{key} password must be text")
    classes = (
        any(char.islower() for char in password),
        any(char.isupper() for char in password),
        any(char.isdigit() for char in password),
        any(char in string.punctuation for char in password),
    )
    if (
        len(password) < 24
        or not all(classes)
        or password.casefold() in {"app", "password", "postgres", "storeos"}
    ):
        raise RuntimeError(f"{key} requires a strong non-default password")
    return password


def provision_production_app_role(admin_dsn: str, password: str) -> None:
    """Create or rotate the non-bypass runtime role with a SCRAM verifier."""
    import psycopg
    from psycopg import sql

    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute("SET password_encryption = 'scram-sha-256'")
        existing = conn.execute(
            "SELECT rolsuper,rolbypassrls,rolcreatedb,rolcreaterole,rolreplication "
            "FROM pg_roles WHERE rolname = 'app'"
        ).fetchone()
        if existing is None:
            conn.execute(
                sql.SQL(
                    "CREATE ROLE app LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB "
                    "NOCREATEROLE NOREPLICATION PASSWORD {}"
                )
                .format(sql.Literal(password))
                .as_string()
            )
        else:
            if any(bool(value) for value in existing):
                raise RuntimeError("production app role privilege verification failed")
            # Managed PostgreSQL administrators cannot restate SUPERUSER,
            # REPLICATION or BYPASSRLS attributes, even to keep them disabled.
            # Verify those attributes first, then rotate only the credential.
            conn.execute(
                sql.SQL("ALTER ROLE app LOGIN PASSWORD {}")
                .format(sql.Literal(password))
                .as_string()
            )
        role = conn.execute(
            "SELECT rolsuper,rolbypassrls,rolcreatedb,rolcreaterole,rolreplication,"
            "rolpassword FROM pg_authid WHERE rolname = 'app'"
        ).fetchone()
        if role is None or any(bool(value) for value in role[:5]):
            raise RuntimeError("production app role privilege verification failed")
        if not str(role[5]).startswith("SCRAM-SHA-256$"):
            raise RuntimeError("production app role is not using a SCRAM verifier")


def provision_production_workspace_role(admin_dsn: str, password: str) -> None:
    """Activate the migrated signup-only login without inherited admin privileges."""
    import psycopg
    from psycopg import sql

    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        role = conn.execute(
            "SELECT rolsuper,rolbypassrls,rolcreatedb,rolcreaterole,rolreplication "
            "FROM pg_roles WHERE rolname='workspace_bootstrap'"
        ).fetchone()
        inherited = conn.execute(
            "SELECT EXISTS(SELECT 1 FROM pg_auth_members "
            "WHERE member=to_regrole('workspace_bootstrap'))"
        ).fetchone()
        if role is None or any(role) or inherited != (False,):
            raise RuntimeError("workspace bootstrap role privilege verification failed")
        conn.execute("SET password_encryption = 'scram-sha-256'")
        conn.execute(
            sql.SQL("ALTER ROLE workspace_bootstrap LOGIN PASSWORD {}")
            .format(sql.Literal(password))
            .as_string()
        )
        verifier = conn.execute(
            "SELECT rolsuper,rolbypassrls,rolcreatedb,rolcreaterole,rolreplication,rolpassword "
            "FROM pg_authid WHERE rolname='workspace_bootstrap'"
        ).fetchone()
        if verifier is None or any(verifier[:5]):
            raise RuntimeError("workspace bootstrap role privilege verification failed")
        if not str(verifier[5]).startswith("SCRAM-SHA-256$"):
            raise RuntimeError("workspace bootstrap role is not using a SCRAM verifier")


def migration_dsn(env: Mapping[str, str] = os.environ) -> str:
    """Return a migration DSN only after an environment-specific explicit opt-in.

    Production uses a dedicated Cloud Run Job identity. The API revision never sets
    either opt-in, so application startup cannot mutate schema.
    """
    production = is_prod(env)
    authorization = "STOREOS_PRODUCTION_MIGRATIONS" if production else "STOREOS_LOCAL_MIGRATIONS"
    if env.get(authorization) != "1":
        raise RuntimeError(f"set {authorization}=1 to apply migrations")
    dsn = env.get("STOREOS_MIGRATION_DSN")
    if not dsn:
        raise RuntimeError("STOREOS_MIGRATION_DSN is required for migration")
    return dsn


def migration_files(directory: Path = MIGRATIONS_DIR) -> list[Path]:
    return sorted(path for path in directory.glob("*.sql") if path.is_file())


def _reject_untracked_schema(conn: Any) -> None:
    """Do not guess a legacy schema's migration history or overwrite its data."""
    tracker = conn.execute("SELECT to_regclass('storeos_meta.schema_migrations')").fetchone()[0]
    state_schema = conn.execute("SELECT to_regclass('public.tenants')").fetchone()[0]
    if state_schema and not tracker:
        raise RuntimeError(
            "untracked Store OS schema detected; preserve it or reset the local volume "
            "before bootstrap"
        )


def _grant_function_owner_create(conn: Any) -> tuple[str, ...]:
    """Lease schema CREATE only within the current atomic migration transaction."""
    from psycopg import sql
    from psycopg.pq import TransactionStatus

    if conn.info.transaction_status != TransactionStatus.INTRANS:
        raise RuntimeError("function owner grants require a migration transaction")
    rows = conn.execute(
        "SELECT r.rolname,r.rolcanlogin,r.rolsuper,r.rolbypassrls,r.rolcreatedb,"
        "r.rolcreaterole,r.rolreplication,"
        "CASE WHEN n.oid IS NULL THEN NULL ELSE has_schema_privilege(r.oid,n.oid,'CREATE') END "
        "FROM pg_roles r LEFT JOIN pg_namespace n ON n.nspname='app' "
        "WHERE r.rolname=ANY(%s) ORDER BY r.rolname",
        (list(_FUNCTION_OWNERS),),
    ).fetchall()
    # Validate the entire set before changing any privilege.
    if any(row[0] not in _FUNCTION_OWNERS or any(row[1:7]) for row in rows):
        raise RuntimeError("restricted function owner has unexpected privileges")
    added = tuple(row[0] for row in rows if row[7] is False)
    for role in added:
        conn.execute(
            sql.SQL("GRANT CREATE ON SCHEMA app TO {}").format(sql.Identifier(role)).as_string()
        )
    return added


def _revoke_function_owner_create(conn: Any, roles: tuple[str, ...]) -> None:
    from psycopg import sql

    for role in roles:
        conn.execute(
            sql.SQL("REVOKE CREATE ON SCHEMA app FROM {}").format(sql.Identifier(role)).as_string()
        )


def apply_migrations(dsn: str, files: Sequence[Path] | None = None) -> tuple[list[str], list[str]]:
    """Apply unseen SQL files atomically and reject edited migration history."""
    import psycopg

    applied: list[str] = []
    skipped: list[str] = []
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (MIGRATION_LOCK_ID,))
        try:
            _reject_untracked_schema(conn)
            conn.execute("CREATE SCHEMA IF NOT EXISTS storeos_meta")
            conn.execute("REVOKE ALL ON SCHEMA storeos_meta FROM PUBLIC")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS storeos_meta.schema_migrations (
                    filename text PRIMARY KEY,
                    checksum text NOT NULL,
                    applied_at timestamptz NOT NULL DEFAULT now()
                )
                """
            )
            conn.execute(
                "ALTER TABLE storeos_meta.schema_migrations "
                "ADD COLUMN IF NOT EXISTS execution_checksum text"
            )
            for path in files if files is not None else migration_files():
                source = path.read_bytes()
                checksum = hashlib.sha256(source).hexdigest()
                effective = execution_sql(path.name, source)
                execution_checksum = hashlib.sha256(effective.encode("utf-8")).hexdigest()
                row = conn.execute(
                    "SELECT checksum,execution_checksum FROM storeos_meta.schema_migrations "
                    "WHERE filename = %s",
                    (path.name,),
                ).fetchone()
                if row:
                    if row[0] != checksum:
                        raise RuntimeError(f"migration checksum changed: {path.name}")
                    if row[1] is not None and row[1] != execution_checksum:
                        raise RuntimeError(f"migration execution checksum changed: {path.name}")
                    skipped.append(path.name)
                    continue
                try:
                    with conn.transaction():
                        added_grants = _grant_function_owner_create(conn)
                        conn.execute(effective)
                        _revoke_function_owner_create(conn, added_grants)
                        conn.execute(
                            "INSERT INTO storeos_meta.schema_migrations "
                            "(filename, checksum, execution_checksum) VALUES (%s, %s, %s)",
                            (path.name, checksum, execution_checksum),
                        )
                except Exception as exc:
                    exc.add_note(f"Store OS migration: {path.name}")
                    raise
                applied.append(path.name)
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (MIGRATION_LOCK_ID,))
    return applied, skipped


def run_migrations(env: Mapping[str, str] = os.environ) -> tuple[list[str], list[str]]:
    from src.infrastructure.deployment_scope import deployment_scope

    scope = deployment_scope(env)
    dsn = migration_dsn(env)
    production = is_prod(env)
    if production:
        app_password = production_app_password(env)
        workspace_password = production_workspace_password(env)
        provision_production_app_role(dsn, app_password)
    result = apply_migrations(dsn)
    if production:
        provision_production_workspace_role(dsn, workspace_password)
        if scope == "full":
            provision_reviewed_lab01_rules(
                dsn,
                load_reviewed_lab01_bundle(trusted_reviewer_keys=lab01_trusted_reviewer_keys(env)),
            )
    return result


def main() -> None:
    applied, skipped = run_migrations()
    print(f"storeos migrations: applied={len(applied)} skipped={len(skipped)}")


if __name__ == "__main__":
    main()
