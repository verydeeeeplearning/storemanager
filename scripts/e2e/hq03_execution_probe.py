"""Read-only evidence for the synthetic HQ publication -> two-store execution flow."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.e2e.hq02_distribution_probe import (  # noqa: E402
    STORE_A_ID,
    STORE_B_ID,
    STORE_B_NAME,
    TENANT_ID,
    _connect,
    _json_default,
)


def execution_store_is_test(store_id: str, store_name: str | None) -> bool:
    # The shared reset preserves the seed store by ID, including its existing
    # display name. The second store is the exact HQ02/HQ04 synthetic fixture.
    return store_id == STORE_A_ID or (store_id == STORE_B_ID and store_name == STORE_B_NAME)


def probe(distribution_id: str) -> dict[str, object]:
    distribution_id = str(UUID(distribution_id))
    with _connect() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        cur.execute(
            "SELECT d.template_id::text,d.template_version,p.content_sha256 "
            "FROM declaration_distributions d JOIN operation_templates p "
            "ON p.tenant_id=d.tenant_id AND p.template_id=d.template_id "
            "AND p.version=d.template_version WHERE d.tenant_id=%s AND d.distribution_id=%s",
            (TENANT_ID, distribution_id),
        )
        declaration = cur.fetchone()
        if declaration is None:
            raise RuntimeError("the UI publication has not been persisted")
        cur.execute(
            "SELECT item_id,label FROM operation_template_items WHERE tenant_id=%s "
            "AND template_id=%s AND template_version=%s "
            "ORDER BY declaration_position NULLS LAST,item_id",
            (TENANT_ID, declaration["template_id"], declaration["template_version"]),
        )
        definitions = cur.fetchall()
        cur.execute(
            "SELECT s.session_id::text,s.store_id::text,store.name AS store_name,"
            "s.lifecycle,s.version,s.template_sha256,s.template_version,s.business_date,"
            "s.opened_at,s.due_at,s.closed_at,s.template_snapshot->>'schema_version' "
            "AS snapshot_version FROM operation_sessions s JOIN stores store "
            "ON store.tenant_id=s.tenant_id AND store.id=s.store_id WHERE s.tenant_id=%s "
            "AND s.template_id=%s AND s.template_version=%s ORDER BY s.store_id,s.session_id",
            (TENANT_ID, declaration["template_id"], declaration["template_version"]),
        )
        sessions = cur.fetchall()
        for session in sessions:
            if not execution_store_is_test(session["store_id"], session["store_name"]):
                raise RuntimeError("execution evidence must belong to the synthetic E2E stores")
            scope = (TENANT_ID, session["store_id"], session["session_id"])
            cur.execute(
                "SELECT item_id,assignee_id,status,assignment_generation,override_ref "
                "FROM operation_session_items WHERE tenant_id=%s AND store_id=%s "
                "AND session_id=%s ORDER BY item_id",
                scope,
            )
            session["items"] = cur.fetchall()
            cur.execute(
                "SELECT evidence_id::text,item_id,submitted_by,kind,assignment_generation "
                "FROM operation_item_evidence WHERE tenant_id=%s AND store_id=%s "
                "AND session_id=%s ORDER BY item_id,evidence_id",
                scope,
            )
            session["evidence"] = cur.fetchall()
        return {
            "distributionId": distribution_id,
            "declarationRef": (
                f"template:{declaration['template_id']}@{declaration['template_version']}"
            ),
            "contentSha256": declaration["content_sha256"],
            "declarationItems": definitions,
            "sessions": sessions,
        }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: hq03_execution_probe.py <distribution-id>")
    print(json.dumps(probe(sys.argv[1]), ensure_ascii=False, default=_json_default))
