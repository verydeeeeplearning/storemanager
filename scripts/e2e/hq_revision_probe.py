"""Account/store-only setup and read-only proof for HQ revision browser acceptance."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.e2e.hq02_distribution_probe import (  # noqa: E402
    OWNER_ACTOR_ID,
    STAFF_ACTOR_ID,
    STORE_A_ID,
    TENANT_ID,
    _connect,
    _json_default,
)
from scripts.e2e.hq02_distribution_probe import (  # noqa: E402
    prepare as prepare_stores,
)
from scripts.e2e.hq04_staff_b_probe import prepare as prepare_staff_b  # noqa: E402

STORE_C_ID = "66666666-6666-4666-8666-666666666633"


def prepare() -> dict:
    with _connect() as conn:
        count = conn.execute("SELECT count(*) AS n FROM operation_templates").fetchone()
        if count is None or count["n"]:
            raise RuntimeError("HQ revision acceptance requires its own fresh local database")
    result = prepare_stores()
    with _connect() as conn:
        conn.execute(
            "INSERT INTO stores(id,tenant_id,name,onboarding_state) "
            "VALUES(%s,%s,'E2E-LIVE-HQ-REV-C','STORE_ACTIVE')",
            (STORE_C_ID, TENANT_ID),
        )
        for actor, store, role in (
            (OWNER_ACTOR_ID, None, "owner"),
            (STAFF_ACTOR_ID, STORE_A_ID, "staff"),
        ):
            conn.execute(
                "INSERT INTO users(id,tenant_id,store_id,role) VALUES(%s,%s,%s,%s) "
                "ON CONFLICT(id) DO NOTHING",
                (actor, TENANT_ID, store, role),
            )
            existing = conn.execute(
                "SELECT tenant_id::text,store_id::text,role FROM users WHERE id=%s", (actor,)
            ).fetchone()
            if existing != {"tenant_id": TENANT_ID, "store_id": store, "role": role}:
                raise RuntimeError("HQ revision fixture user identity conflict")
        conn.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status) "
            "VALUES(%s,%s,%s,'owner','active') ON CONFLICT(id) DO NOTHING",
            (str(uuid5(NAMESPACE_URL, "hq-revision-owner")), TENANT_ID, OWNER_ACTOR_ID),
        )
        owner = conn.execute(
            "SELECT tenant_id::text,user_id,store_id::text,role,status FROM tenant_memberships "
            "WHERE id=%s",
            (str(uuid5(NAMESPACE_URL, "hq-revision-owner")),),
        ).fetchone()
        if owner != {
            "tenant_id": TENANT_ID,
            "user_id": OWNER_ACTOR_ID,
            "store_id": None,
            "role": "owner",
            "status": "active",
        }:
            raise RuntimeError("HQ revision fixture owner membership conflict")
        conn.execute(
            "INSERT INTO staff(id,tenant_id,staff_id,name,role,employment_status) "
            "VALUES(%s,%s,%s,'HQ revision A staff','staff','active')",
            (str(uuid5(NAMESPACE_URL, "hq-revision-staff-a")), TENANT_ID, STAFF_ACTOR_ID),
        )
    result["staffB"] = prepare_staff_b()
    result["storeC"] = {"id": STORE_C_ID, "name": "E2E-LIVE-HQ-REV-C"}
    return result


def probe() -> dict:
    with _connect() as conn, conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        result = {}
        for key, query in {
            "declarations": "SELECT template_id::text,store_id::text,version,content_sha256,"
            "effective_from FROM operation_templates WHERE tenant_id=%s ORDER BY store_id,version",
            "items": "SELECT template_id::text,template_version,item_id,label,standard_text,"
            "declaration_position FROM operation_template_items WHERE tenant_id=%s "
            "ORDER BY template_id,template_version,declaration_position",
            "sessions": "SELECT session_id::text,store_id::text,template_id::text,template_version,"
            "template_sha256,template_snapshot,lifecycle,version FROM operation_sessions "
            "WHERE tenant_id=%s ORDER BY session_id",
            "evidence": "SELECT evidence_id::text,session_id::text,item_id,submitted_by,kind "
            "FROM operation_item_evidence WHERE tenant_id=%s ORDER BY evidence_id",
            "publications": "SELECT draft_id::text,receipt FROM hq_work_plan_publications "
            "WHERE tenant_id=%s ORDER BY draft_id",
            "relationships": "SELECT store_id::text,old_session_id::text,new_session_id::text,"
            "old_declaration_ref,new_declaration_ref,old_content_sha256,new_content_sha256,reason "
            "FROM operation_session_replacements WHERE tenant_id=%s ORDER BY old_session_id",
        }.items():
            result[key] = conn.execute(query, (TENANT_ID,)).fetchall()
        return result


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in {"prepare", "probe"}:
        raise SystemExit("usage: hq_revision_probe.py prepare|probe")
    print(json.dumps(prepare() if sys.argv[1] == "prepare" else probe(), default=_json_default))
