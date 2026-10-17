"""단일 문서 파기는 출처 기록을 남기며, 검토된 매장·테넌트 파기는 해당 기록을 지웁니다."""

from dataclasses import replace
from typing import Any

import psycopg
import pytest
from src.domain.errors import IllegalTransition

from test.conftest import DB_STORE_A
from test.integration.test_document_revision_lifecycle_pg import revision_setup as revision_setup
from test.integration.test_document_source_withdrawal_pg import purge
from test.integration.test_governance_lifecycle_pg import _identity
from test.integration.test_governance_lifecycle_pg import governance as governance

pytestmark = pytest.mark.integration
KIND = "standard_source_withdrawals"


def _plan(governance: Any, store_id: str | None, *, held: bool = False) -> Any:
    return governance.plan_purge(
        replace(_identity(), store_id=None),
        scope_kind="store" if store_id else "tenant",
        store_id=store_id,
        legal_hold_state="held" if held else "clear",
        legal_hold_ref="review://withdrawal-retention",
        resource_kinds=[KIND],
        authority_ref="contract://withdrawal-purge",
    )


def _execute(governance: Any, plan: Any) -> Any:
    governance.approve_purge(
        replace(_identity(), store_id=None),
        plan["requestId"],
        manifest_digest=plan["manifestDigest"],
        approval_ref="approval://withdrawal-exact-manifest",
    )
    return governance.execute_purge(replace(_identity(), store_id=None), plan["requestId"])


def test_store_purge_removes_only_its_source_records(
    revision_setup: Any, governance: Any, pg_admin: Any, admin_conn_factory: Any
) -> None:
    identity, plan, service, document, old, _ = revision_setup
    pg_admin.execute(
        "UPDATE okf_ingest_jobs SET store_id=%s WHERE track_id=%s", (DB_STORE_A, old[0])
    )
    purge(admin_conn_factory, pg_admin, old[0])
    assert len(service.withdrawn_sources(identity)) == 2
    mine = pg_admin.execute("SELECT id FROM standard_source_withdrawals").fetchall()
    original = pg_admin.execute("SELECT * FROM standard_source_withdrawals LIMIT 1").fetchone()
    shared, manifest = document({0: "공통 근거"})
    service.link_source(
        identity,
        template_id=plan.template_id,
        template_version=1,
        item_id="fridge_temp",
        track_id=shared,
        page_idx=0,
        manifest_digest=manifest.digest,
    )
    purge(admin_conn_factory, pg_admin, shared)
    request = _plan(governance, DB_STORE_A)
    assert {item["resourceRef"] for item in request["items"]} == {str(row["id"]) for row in mine}
    result = _execute(governance, request)
    assert result["counts"]["completed"] == 2
    remaining = service.withdrawn_sources(identity)
    assert len(remaining) == 1 and remaining[0]["manifestDigest"] == manifest.digest
    assert governance.reconcile_purge(_identity(), request["requestId"])["counts"]["completed"] == 2
    with pytest.raises(psycopg.Error, match="previously purged"):
        pg_admin.execute(
            psycopg.sql.SQL("INSERT INTO standard_source_withdrawals ({}) VALUES ({})").format(
                psycopg.sql.SQL(",").join(map(psycopg.sql.Identifier, original)),
                psycopg.sql.SQL(",").join(psycopg.sql.Placeholder() for _ in original),
            ),
            list(original.values()),
        )


def test_tenant_purge_includes_shared_sources(
    revision_setup: Any, governance: Any, pg_admin: Any, admin_conn_factory: Any
) -> None:
    identity, _, service, _, old, _ = revision_setup
    purge(admin_conn_factory, pg_admin, old[0])
    request = _plan(governance, None)
    assert len(request["items"]) == 2
    assert _execute(governance, request)["counts"]["completed"] == 2
    assert service.withdrawn_sources(identity) == ()


def test_legal_hold_preserves_source_records(
    revision_setup: Any, governance: Any, pg_admin: Any, admin_conn_factory: Any
) -> None:
    _, _, _, _, old, _ = revision_setup
    purge(admin_conn_factory, pg_admin, old[0])
    request = _plan(governance, None, held=True)
    with pytest.raises(IllegalTransition, match="clear legal-hold"):
        _execute(governance, request)
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM standard_source_withdrawals").fetchone()["n"]
        == 2
    )
