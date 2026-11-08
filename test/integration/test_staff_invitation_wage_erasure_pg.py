"""Invitation wage erasure preserves audit metadata, live hiring terms and atomic deletion."""

from pathlib import Path

import pytest
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.security.test_staff_wage_boundary import (
    _wage_copy_scope,
    _wage_invitation,
    _wage_staff,
)

pytestmark = [pytest.mark.integration, pytest.mark.security]
_MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "src/infrastructure/persistence/migrations"
    / "0373_staff_invitation_wage_erasure.sql"
)


def test_backfill_erases_only_accepted_orphans_and_preserves_other_tenant_same_subject(pg_admin):
    scope = _wage_copy_scope(pg_admin)
    # Simulate a pre-0373 deletion. The surviving other-tenant subject cannot exempt its copy.
    _wage_staff(pg_admin, DB_TENANT_B, "legacy-deleted")
    orphan = _wage_invitation(pg_admin, DB_TENANT_A, DB_STORE_A, "legacy-deleted")
    other_tenant = _wage_invitation(pg_admin, DB_TENANT_B, DB_STORE_B, "legacy-deleted")
    old_revoked = _wage_invitation(pg_admin, DB_TENANT_A, DB_STORE_A)
    pg_admin.execute(
        "UPDATE staff_invitations SET status='revoked' WHERE id=%s", (old_revoked["id"],)
    )
    old_revoked = {**old_revoked, "status": "revoked"}
    # Current staff copies, same-person copies in other stores, pending and revoked terms survive.
    preserved = [*scope["copies"], *scope["preserved"], other_tenant, old_revoked]
    pg_admin.execute(_MIGRATION.read_text(encoding="utf-8"))
    assert pg_admin.execute(
        "SELECT * FROM staff_invitations WHERE id=%s", (orphan["id"],)
    ).fetchone() == {
        **orphan,
        "confirmed_hourly_wage_krw": None,
    }
    for before in preserved:
        assert (
            pg_admin.execute(
                "SELECT * FROM staff_invitations WHERE id=%s", (before["id"],)
            ).fetchone()
            == before
        )
    # Retry is harmless and cannot turn an audit row into a deleted invitation.
    pg_admin.execute(_MIGRATION.read_text(encoding="utf-8"))
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM staff_invitations").fetchone()["n"]
        == len(preserved) + 1
    )


def test_staff_deletion_and_its_invitation_wage_cleanup_roll_back_together(
    pg_admin, app_conn_factory
):
    scope = _wage_copy_scope(pg_admin)
    with pytest.raises(RuntimeError, match="rollback deletion"):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(DB_TENANT_A).apply(conn)
            conn.execute("DELETE FROM staff WHERE id=%s", (scope["target"],))
            assert (
                conn.execute(
                    "SELECT confirmed_hourly_wage_krw FROM staff_invitations WHERE id=%s",
                    (scope["copies"][0]["id"],),
                ).fetchone()[0]
                is None
            )
            raise RuntimeError("rollback deletion")
    assert (
        pg_admin.execute("SELECT id FROM staff WHERE id=%s", (scope["target"],)).fetchone()
        is not None
    )
    for before in [*scope["copies"], *scope["preserved"]]:
        assert (
            pg_admin.execute(
                "SELECT * FROM staff_invitations WHERE id=%s", (before["id"],)
            ).fetchone()
            == before
        )
