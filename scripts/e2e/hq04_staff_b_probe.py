#!/usr/bin/env python3
"""Prepare only HQ04's fixed local B-staff identity after the existing HQ02 store fixture.

No operation declaration, distribution, session or evidence is created here.
Existing conflicting identities are refused rather than moved or overwritten.
"""

from __future__ import annotations

# ruff: noqa: E402 -- executable helper resolves the repository before local imports.
import json
import sys
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.dev.run_local_dev_api import (
    DEV_STAFF_B_ACTOR_ID,
    DEV_STAFF_B_STORE_ID,
    DEV_TENANT_ID,
)
from scripts.e2e.hq02_distribution_probe import STORE_B_ID, _connect

MEMBERSHIP_ID = str(uuid5(NAMESPACE_URL, f"storeos:hq04:staff-b:{DEV_STAFF_B_ACTOR_ID}"))
STAFF_ROW_ID = str(uuid5(NAMESPACE_URL, f"storeos:hq04:staff-row:{DEV_STAFF_B_ACTOR_ID}"))
STAFF_NAME = "HQ04 매장 B 직원"


def _assert_store(cur: Any) -> None:
    if DEV_STAFF_B_STORE_ID != STORE_B_ID:
        raise RuntimeError("HQ04 staff B and HQ02 fixture store differ")
    cur.execute(
        "SELECT tenant_id::text,name FROM stores WHERE id=%s FOR SHARE",
        (DEV_STAFF_B_STORE_ID,),
    )
    row = cur.fetchone()
    if (
        row is None
        or row["tenant_id"] != DEV_TENANT_ID
        or not (row["name"] or "").startswith("E2E-LIVE-")
    ):
        raise RuntimeError("prepare the exact local E2E store B before its staff identity")


def _probe(cur: Any) -> dict[str, str]:
    cur.execute(
        "SELECT tenant_id::text,store_id::text,role FROM users WHERE id=%s", (DEV_STAFF_B_ACTOR_ID,)
    )
    user = cur.fetchone()
    if user != {"tenant_id": DEV_TENANT_ID, "store_id": DEV_STAFF_B_STORE_ID, "role": "staff"}:
        raise RuntimeError("HQ04 staff B user identity collision or incomplete fixture")
    cur.execute(
        "SELECT id::text,tenant_id::text,store_id::text,role,status "
        "FROM tenant_memberships WHERE user_id=%s ORDER BY id",
        (DEV_STAFF_B_ACTOR_ID,),
    )
    if cur.fetchall() != [
        {
            "id": MEMBERSHIP_ID,
            "tenant_id": DEV_TENANT_ID,
            "store_id": DEV_STAFF_B_STORE_ID,
            "role": "staff",
            "status": "active",
        }
    ]:
        raise RuntimeError("HQ04 staff B membership identity collision or incomplete fixture")
    cur.execute(
        "SELECT id::text,name,role FROM staff WHERE tenant_id=%s AND staff_id=%s",
        (DEV_TENANT_ID, DEV_STAFF_B_ACTOR_ID),
    )
    if cur.fetchone() != {"id": STAFF_ROW_ID, "name": STAFF_NAME, "role": "staff"}:
        raise RuntimeError("HQ04 staff B staff identity collision or incomplete fixture")
    return {
        "tenantId": DEV_TENANT_ID,
        "storeId": DEV_STAFF_B_STORE_ID,
        "actorId": DEV_STAFF_B_ACTOR_ID,
        "membershipId": MEMBERSHIP_ID,
        "name": STAFF_NAME,
        "role": "staff",
        "status": "active",
    }


def prepare() -> dict[str, str]:
    # Reuses the tested HQ02 before/after-connection local storeos_live DSN guard.
    with _connect() as conn, conn.transaction(), conn.cursor() as cur:
        _assert_store(cur)
        cur.execute(
            "INSERT INTO users(id,tenant_id,store_id,role) VALUES (%s,%s,%s,'staff') "
            "ON CONFLICT DO NOTHING",
            (DEV_STAFF_B_ACTOR_ID, DEV_TENANT_ID, DEV_STAFF_B_STORE_ID),
        )
        cur.execute(
            "INSERT INTO staff(id,tenant_id,staff_id,name,role,employment_status) "
            "VALUES (%s,%s,%s,%s,'staff','active') ON CONFLICT DO NOTHING",
            (STAFF_ROW_ID, DEV_TENANT_ID, DEV_STAFF_B_ACTOR_ID, STAFF_NAME),
        )
        cur.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,'staff','active') ON CONFLICT DO NOTHING",
            (MEMBERSHIP_ID, DEV_TENANT_ID, DEV_STAFF_B_ACTOR_ID, DEV_STAFF_B_STORE_ID),
        )
        return _probe(cur)


def probe() -> dict[str, str]:
    with _connect() as conn, conn.cursor() as cur:
        _assert_store(cur)
        return _probe(cur)


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in {"prepare", "probe"}:
        raise SystemExit("usage: hq04_staff_b_probe.py prepare|probe")
    print(json.dumps(prepare() if sys.argv[1] == "prepare" else probe(), ensure_ascii=False))
