from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.security
ROOT = Path(__file__).resolve().parents[2]


def test_api_and_runtime_do_not_import_host_execution_backends() -> None:
    roots = (
        ROOT / "src/infrastructure/api",
        ROOT / "src/infrastructure/runtime",
    )
    forbidden_imports = {"subprocess", "pty"}
    forbidden_symbols = {"LocalShellBackend", "FilesystemBackend", "LocalShell"}
    for base in roots:
        for path in base.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    assert not forbidden_imports.intersection(
                        alias.name.split(".", 1)[0] for alias in node.names
                    ), path
                if isinstance(node, ast.ImportFrom):
                    assert (node.module or "").split(".", 1)[0] not in forbidden_imports, path
                    imported = {alias.name for alias in node.names}
                    assert not forbidden_symbols.intersection(imported), path


def test_sandbox_migration_forces_rls_and_has_reference_only_outputs() -> None:
    sql = (
        ROOT
        / "src/infrastructure/persistence/migrations/0034_mcp_sandbox_audit.sql"
    ).read_text(encoding="utf-8")
    assert "ALTER TABLE sandbox_executions FORCE ROW LEVEL SECURITY" in sql
    assert "tenant_id = app.current_tenant_id()" in sql
    assert "output_refs jsonb" in sql
    assert "credential_ref_hashes jsonb" in sql
    assert "stdout text" not in sql.lower()
    assert "stderr text" not in sql.lower()
    assert "secret text" not in sql.lower()


def test_sandbox_exactly_once_migration_enforces_lease_and_exact_replay() -> None:
    sql = (
        ROOT
        / "src/infrastructure/persistence/migrations/0040_sandbox_exactly_once.sql"
    ).read_text(encoding="utf-8")
    assert "request_digest text" in sql
    assert "lease_owner uuid" in sql
    assert "terminal_result jsonb" in sql
    assert "sandbox active lease cannot be stolen" in sql
    assert "sandbox terminal evidence is immutable" in sql
    assert "sandbox terminal transition requires teardown evidence" in sql
