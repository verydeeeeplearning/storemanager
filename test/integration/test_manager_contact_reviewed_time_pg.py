"""Actual app-role public preview persistence/fences; synthetic source only.

No normal product preparation/current source/default dispatch or delivery proof.
The actual current source owner and Case-first lock prefix remain separate.
"""

from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from psycopg.errors import CheckViolation
from psycopg.types.json import Jsonb
from src.domain.services.manager_contact_preview import prepare_manager_contact_stager_preview
from src.domain.value_objects.approval import canonical_payload_hash
from src.infrastructure.kernel.approval_reader import (
    ApprovalStateConflict,
    PostgresApprovalProcessor,
)

from test.integration.test_manager_contact_direct_approval_fence_pg import (
    _canonical_review,
    _seed_marker,
    _snapshot,
    _stage,
)

pytestmark = [pytest.mark.integration, pytest.mark.security]


def review(pg_admin, seed_tenants):
    old = _canonical_review(pg_admin, seed_tenants["tenant_a"], seed_tenants["store_a"])
    contact = replace(
        old.preview.contact,
        followup_count=1,
        followup_at=old.preview.prepared_at + timedelta(minutes=20),
    )
    private = replace(old.preview, contact=contact)
    return prepare_manager_contact_stager_preview(
        preview=private,
        current_selected=private.selected,
        current_contact=contact,
        at=private.prepared_at,
        max_action_preview_chars=4500,
    )


def seed(pg_admin, app_conn_factory, seed_tenants, *, change=None, version=2):
    value = review(pg_admin, seed_tenants)
    payload = deepcopy(value.public_preview.to_payload())
    if change is not None:
        change(payload)
    digest = canonical_payload_hash(payload)
    staged = _seed_marker(
        pg_admin,
        app_conn_factory,
        seed_tenants,
        payload=payload,
        semantic_hash=digest,
        execute_before=value.preview.review_expires_at,
        preview_ref=f"manager-contact:v{version}:sha256:{digest}",
        action_preview=value.action_preview,
    )
    return staged, payload


def test_actual_nonbypass_app_role_stores_exact_public_v2_and_time(
    pg_admin,
    app_conn_factory,
    seed_tenants,
):
    with app_conn_factory() as conn:
        row = conn.execute(
            "SELECT current_user,rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user"
        ).fetchone()
        assert row == ("app", False, False)
    staged, payload = seed(pg_admin, app_conn_factory, seed_tenants)
    stored = _snapshot(app_conn_factory, staged)["approval"]
    assert stored["manager_contact_preview"] == payload
    assert (
        stored["manager_contact_preview"]["contact"]["followup_at"]
        == payload["contact"]["followup_at"]
    )
    assert stored["manager_contact_semantic_hash"] == canonical_payload_hash(payload)
    assert stored["preview_ref"] == f"manager-contact:v2:sha256:{canonical_payload_hash(payload)}"


@pytest.mark.parametrize(
    "change",
    [
        lambda p: p["contact"].pop("followup_at"),
        lambda p: p["contact"].update(followup_at=None),
        lambda p: p["contact"].update(followup_at="2026-02-30T08:00:00+00:00"),
        lambda p: p["contact"].update(followup_at="2026-10-06T08:00:00"),
        lambda p: p["contact"].update(followup_at=p["contact"]["window_start"]),
        lambda p: p["contact"].update(followup_at=p["contact"]["window_end"]),
        lambda p: p["contact"].update(followup_count=0),
        lambda p: p["contact"].update(followup_count=True),
        lambda p: p["contact"].update(private_reason="never persist"),
    ],
)
def test_actual_database_rejects_v2_time_count_or_private_field_corruption(
    pg_admin,
    app_conn_factory,
    seed_tenants,
    change,
):
    with pytest.raises(CheckViolation, match="manager_contact_public_preview"):
        seed(pg_admin, app_conn_factory, seed_tenants, change=change)


def test_v2_cannot_keep_a_v1_envelope_reference(pg_admin, app_conn_factory, seed_tenants):
    with pytest.raises(CheckViolation):
        seed(pg_admin, app_conn_factory, seed_tenants, version=1)


def test_public_reviewed_time_remains_append_only(pg_admin, app_conn_factory, seed_tenants):
    staged, payload = seed(pg_admin, app_conn_factory, seed_tenants)
    before = _snapshot(app_conn_factory, staged)
    payload["contact"]["followup_at"] = (
        datetime.fromisoformat(payload["contact"]["followup_at"]) + timedelta(seconds=1)
    ).isoformat()
    with pytest.raises(CheckViolation, match="immutable"):
        with app_conn_factory() as conn, conn.transaction():
            staged.scope.apply(conn)
            conn.execute(
                "UPDATE approval_requests SET manager_contact_preview=%s WHERE id=%s",
                (Jsonb(payload), staged.approval_id),
            )
    assert _snapshot(app_conn_factory, staged) == before


@pytest.mark.parametrize("callback", [False, True])
def test_v2_shape_never_grants_generic_approval_or_effect_authority(
    pg_admin,
    app_conn_factory,
    seed_tenants,
    callback,
):
    staged, _ = seed(pg_admin, app_conn_factory, seed_tenants)
    before = _snapshot(app_conn_factory, staged)
    calls = []
    with pytest.raises(ApprovalStateConflict, match="manager contact"):
        PostgresApprovalProcessor(app_conn_factory).approve(
            staged.approval_id,
            staged.scope,
            approver=staged.actor,
            approval_guard=(lambda *a: calls.append(a)) if callback else None,
        )
    assert calls == [] and _snapshot(app_conn_factory, staged) == before


def test_old_public_v1_is_unchanged_and_still_closed(pg_admin, app_conn_factory, seed_tenants):
    staged = _stage(pg_admin, app_conn_factory, seed_tenants)
    before = _snapshot(app_conn_factory, staged)
    assert (
        before["approval"]["manager_contact_preview"] == staged.review.public_preview.to_payload()
    )
    assert "followup_at" not in before["approval"]["manager_contact_preview"]["contact"]
    with pytest.raises(ApprovalStateConflict, match="manager contact"):
        PostgresApprovalProcessor(app_conn_factory).approve(
            staged.approval_id, staged.scope, approver=staged.actor
        )
    assert _snapshot(app_conn_factory, staged) == before
