"""Consent BFF handlers -> actual FastAPI HTTP -> PostgreSQL, without a browser.

Only verified-session and cookie bindings are replaced in the Node test. Consent
commands and reads cross HTTP; initial fixtures contain no consent records.
"""

from __future__ import annotations

from hashlib import sha256
from typing import Any
from uuid import uuid4

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.control_plane import PostgresControlPlaneService
from src.infrastructure.api.main import create_app

from test.conftest import DB_TENANT_A
from test.integration.test_next_bff_fastapi_pg import (
    _OWNER,
    _STORE,
    _require_pnpm,
    _run_node_spec,
    _seed_owner,
    _serve,
)

pytestmark = pytest.mark.integration

_PURPOSES = ("service_terms", "privacy_collection", "age_14_or_over")


def test_consent_commands_cross_real_bff_http_and_pg(app_conn_factory: Any, pg_admin: Any) -> None:
    pnpm = _require_pnpm()
    _seed_owner(pg_admin)
    for purpose in _PURPOSES:
        digest = sha256(f"synthetic consent BFF proof:{purpose}".encode()).hexdigest()
        pg_admin.execute(
            "INSERT INTO consent_term_revisions(id,tenant_id,purpose,channel,version,"
            "content_digest,source_ref,approval_ref,approval_state,approved_by,approved_at) "
            "VALUES (%s,%s,%s,'web','bff-proof-v1',%s,%s,'synthetic-only-approval',"
            "'approved','synthetic-test-operator',now()-interval '1 day')",
            (
                uuid4(),
                DB_TENANT_A,
                purpose,
                digest,
                f"https://example.invalid/consent-bff/{purpose}",
            ),
        )
    assert pg_admin.execute("SELECT count(*) AS n FROM consent_records").fetchone()["n"] == 0
    assert pg_admin.execute("SELECT count(*) AS n FROM consent_event_history").fetchone()["n"] == 0
    identities = {"bff-owner-token": ProductIdentity(DB_TENANT_A, _OWNER, "owner", _STORE)}
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=lambda token: identities[token],
        control_plane_service=PostgresControlPlaneService(app_conn_factory),
    )
    with _serve(app) as api_url:
        completed = _run_node_spec(
            pnpm,
            "test-support/consent.pg.integration.test.ts",
            {
                "STOREOS_BFF_CONSENT_INTEGRATION": "1",
                "STOREOS_BFF_LIVE_API_URL": api_url,
                "STOREOS_BFF_LIVE_TENANT_ID": DB_TENANT_A,
                "STOREOS_BFF_LIVE_ACTOR_ID": _OWNER,
            },
        )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert (
        "preserves consent commands and closes the real gate after revocation" in completed.stdout
    )

    rows = pg_admin.execute(
        "SELECT event_id,event_type,subject_id,purpose,event_sequence,idempotency_key,"
        "content_digest FROM consent_event_history WHERE tenant_id=%s "
        "ORDER BY event_sequence",
        (DB_TENANT_A,),
    ).fetchall()
    assert [row["event_type"] for row in rows] == ["granted", "granted", "granted", "revoked"]
    assert all(row["subject_id"] == _OWNER for row in rows)
    assert len({row["idempotency_key"] for row in rows}) == 4
    assert len({row["event_sequence"] for row in rows}) == 4
    revoked = rows[-1]
    assert revoked["purpose"] == "service_terms"
    assert revoked["content_digest"] == rows[0]["content_digest"]
    current = pg_admin.execute(
        "SELECT status,event_id FROM consent_current_projection WHERE tenant_id=%s "
        "AND subject_id=%s AND purpose='service_terms' AND channel='web'",
        (DB_TENANT_A, _OWNER),
    ).fetchone()
    assert current == {"status": "revoked", "event_id": revoked["event_id"]}
