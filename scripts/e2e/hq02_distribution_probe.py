#!/usr/bin/env python3
"""HQ02 browser verification helper.

This helper is intentionally narrow:
- prepare inserts only tenant/store/membership rows needed for browser auth/scope.
- it never inserts declaration publications, targets, or acknowledgement receipts.
- revoke/restore mutates only the seeded staff membership status for the revocation branch.
- probe is read-only and checks the publication created through the HQ01 browser UI.
"""

from __future__ import annotations

# ruff: noqa: I001, E402 -- executable probe inserts repo root before importing scripts.dev.

import json
import os
import sys
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.dev.run_local_dev_api import (
    DEV_ACTOR_ID as OWNER_ACTOR_ID,
    DEV_INVITEE_ACTOR_ID as STAFF_ACTOR_ID,
    DEV_MANAGER_ACTOR_ID as MANAGER_ACTOR_ID,
    DEV_STORE_ID as STORE_A_ID,
    DEV_TENANT_ID as TENANT_ID,
)

STORE_A_NAME = "E2E-LIVE-본점"
STORE_B_ID = "66666666-6666-4666-8666-666666666622"
STORE_B_NAME = "E2E-LIVE-HQ02-B"


def _membership_id(actor_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"storeos:hq02-browser:{actor_id}:{STORE_A_ID}"))


STAFF_MEMBERSHIP_ID = _membership_id(STAFF_ACTOR_ID)
MANAGER_MEMBERSHIP_ID = _membership_id(MANAGER_ACTOR_ID)

ADMIN_DSN = os.environ.get(
    "STOREOS_HQ02_ADMIN_DSN",
    os.environ.get(
        "STOREOS_ADMIN_DATABASE_URL",
        "postgresql://postgres:postgres@127.0.0.1:5433/storeos_live",
    ),
)
_LOCAL_DSN_HOSTS = {"127.0.0.1", "localhost", ""}
_REQUIRED_DB = "storeos_live"


def _json_default(value: Any) -> str:
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, uuid.UUID):
        return str(value)
    return str(value)


def _emit(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, default=_json_default, sort_keys=True))


def _required_row(cur: psycopg.Cursor[Any]) -> dict[str, Any]:
    row = cur.fetchone()
    if not isinstance(row, dict):
        raise RuntimeError("HQ02 local probe expected a database row")
    return row


def _validate_admin_dsn(dsn: str) -> None:
    try:
        parsed = conninfo_to_dict(dsn)
    except Exception as exc:
        raise SystemExit(
            "Refusing HQ02 browser helper because STOREOS_HQ02_ADMIN_DSN is not parseable"
        ) from exc
    dbname = parsed.get("dbname") or ""
    host = parsed.get("host") or ""
    if dbname != _REQUIRED_DB or host not in _LOCAL_DSN_HOSTS:
        raise SystemExit(
            "Refusing HQ02 browser helper before connect against "
            f"{host}/{dbname}; expected local {_REQUIRED_DB}"
        )


def _connect() -> psycopg.Connection[Any]:
    _validate_admin_dsn(ADMIN_DSN)
    conn = psycopg.connect(ADMIN_DSN, row_factory=dict_row)
    dbname = conn.info.dbname
    host = conn.info.host or ""
    if dbname != _REQUIRED_DB or host not in _LOCAL_DSN_HOSTS:
        conn.close()
        raise SystemExit(
            "Refusing HQ02 browser helper after connect against "
            f"{host}/{dbname}; expected local {_REQUIRED_DB}"
        )
    return conn


@dataclass(frozen=True)
class SeedResult:
    tenantId: str
    ownerActorId: str
    staffActorId: str
    managerActorId: str
    storeA: dict[str, str]
    storeB: dict[str, str]
    runTag: str


def prepare() -> dict[str, Any]:
    run_tag = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
    with _connect() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO tenants(id, name) VALUES (%s, %s) ON CONFLICT (id) DO NOTHING",
                (TENANT_ID, "E2E Live Tenant"),
            )
            cur.execute(
                """
                INSERT INTO stores(
                  id, tenant_id, name, address, onboarding_state, map_search_attempted_at
                )
                VALUES (%s, %s, %s, %s, 'STORE_ACTIVE', now())
                ON CONFLICT (id) DO UPDATE
                SET tenant_id = EXCLUDED.tenant_id,
                    address = COALESCE(stores.address, EXCLUDED.address),
                    onboarding_state = 'STORE_ACTIVE',
                    map_search_attempted_at = COALESCE(stores.map_search_attempted_at, now())
                """,
                (STORE_A_ID, TENANT_ID, STORE_A_NAME, f"{STORE_A_NAME} 테스트 주소"),
            )
            cur.execute(
                """
                INSERT INTO stores(
                  id, tenant_id, name, address, onboarding_state, map_search_attempted_at
                )
                VALUES (%s, %s, %s, %s, 'STORE_ACTIVE', now())
                ON CONFLICT (id) DO UPDATE
                SET tenant_id = EXCLUDED.tenant_id,
                    name = EXCLUDED.name,
                    address = EXCLUDED.address,
                    onboarding_state = 'STORE_ACTIVE',
                    map_search_attempted_at = COALESCE(stores.map_search_attempted_at, now())
                """,
                (STORE_B_ID, TENANT_ID, STORE_B_NAME, f"{STORE_B_NAME} 테스트 주소"),
            )
            cur.execute(
                "SELECT name FROM stores WHERE tenant_id = %s AND id = %s",
                (TENANT_ID, STORE_A_ID),
            )
            store_a_name = _required_row(cur)["name"] or STORE_A_NAME
            cur.execute(
                """
                INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status)
                VALUES (%s, %s, %s, %s, 'staff', 'active')
                ON CONFLICT (id) DO UPDATE
                SET tenant_id = EXCLUDED.tenant_id,
                    user_id = EXCLUDED.user_id,
                    store_id = EXCLUDED.store_id,
                    role = 'staff',
                    status = 'active'
                """,
                (STAFF_MEMBERSHIP_ID, TENANT_ID, STAFF_ACTOR_ID, STORE_A_ID),
            )
            cur.execute(
                """
                INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status)
                VALUES (%s, %s, %s, %s, 'store_manager', 'active')
                ON CONFLICT (id) DO UPDATE
                SET tenant_id = EXCLUDED.tenant_id,
                    user_id = EXCLUDED.user_id,
                    store_id = EXCLUDED.store_id,
                    role = 'store_manager',
                    status = 'active'
                """,
                (MANAGER_MEMBERSHIP_ID, TENANT_ID, MANAGER_ACTOR_ID, STORE_A_ID),
            )
        conn.commit()

    return SeedResult(
        tenantId=TENANT_ID,
        ownerActorId=OWNER_ACTOR_ID,
        staffActorId=STAFF_ACTOR_ID,
        managerActorId=MANAGER_ACTOR_ID,
        storeA={"id": STORE_A_ID, "name": store_a_name},
        storeB={"id": STORE_B_ID, "name": STORE_B_NAME},
        runTag=run_tag,
    ).__dict__


def _receipt(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {
        "receiptId": str(row["receipt_id"]),
        "distributionId": str(row["distribution_id"]),
        "storeId": str(row["store_id"]),
        "actorId": str(row["actor_id"]),
        "actorRole": row["actor_role"],
        "membershipId": str(row["membership_id"]),
        "membershipStoreId": (
            str(row["membership_store_id"]) if row["membership_store_id"] is not None else None
        ),
        "scope": "distribution_receipt",
        "contentSha256": row["content_sha256"],
        "confirmedAt": row["confirmed_at"],
    }


def probe(distribution_id: str) -> dict[str, Any]:
    with _connect() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT d.distribution_id,
                       d.template_id,
                       d.template_version,
                       d.effective_from,
                       d.distributed_at,
                       tpl.operation_kind,
                       tpl.store_id AS declaration_store_id,
                       tpl.content_sha256
                FROM declaration_distributions d
                JOIN operation_templates tpl
                  ON tpl.tenant_id = d.tenant_id
                 AND tpl.template_id = d.template_id
                 AND tpl.version = d.template_version
                WHERE d.tenant_id = %s AND d.distribution_id = %s
                """,
                (TENANT_ID, distribution_id),
            )
            header = cur.fetchone()
            if header is None:
                raise SystemExit(f"distribution not found: {distribution_id}")

            cur.execute(
                """
                SELECT t.store_id,
                       t.reached_at,
                       COUNT(a.receipt_id)::int AS confirmation_count
                FROM declaration_distribution_targets t
                LEFT JOIN declaration_acknowledgements a
                  ON a.tenant_id = t.tenant_id
                 AND a.distribution_id = t.distribution_id
                 AND a.store_id = t.store_id
                WHERE t.tenant_id = %s AND t.distribution_id = %s
                GROUP BY t.store_id, t.reached_at
                ORDER BY t.store_id
                """,
                (TENANT_ID, distribution_id),
            )
            target_rows = list(cur.fetchall())

            targets: list[dict[str, Any]] = []
            for target in target_rows:
                store_id = str(target["store_id"])
                cur.execute(
                    """
                    SELECT *
                    FROM declaration_acknowledgements
                    WHERE tenant_id = %s AND distribution_id = %s AND store_id = %s
                    ORDER BY confirmed_at ASC, receipt_id ASC
                    LIMIT 1
                    """,
                    (TENANT_ID, distribution_id, store_id),
                )
                first_receipt = _receipt(cur.fetchone())
                cur.execute(
                    """
                    SELECT *
                    FROM declaration_acknowledgements
                    WHERE tenant_id = %s
                      AND distribution_id = %s
                      AND store_id = %s
                      AND actor_id = %s
                    ORDER BY confirmed_at ASC, receipt_id ASC
                    LIMIT 1
                    """,
                    (TENANT_ID, distribution_id, store_id, STAFF_ACTOR_ID),
                )
                staff_receipt = _receipt(cur.fetchone())
                cur.execute(
                    """
                    SELECT *
                    FROM declaration_acknowledgements
                    WHERE tenant_id = %s
                      AND distribution_id = %s
                      AND store_id = %s
                      AND actor_id = %s
                    ORDER BY confirmed_at ASC, receipt_id ASC
                    LIMIT 1
                    """,
                    (TENANT_ID, distribution_id, store_id, MANAGER_ACTOR_ID),
                )
                manager_receipt = _receipt(cur.fetchone())
                confirmation_count = int(target["confirmation_count"])
                if confirmation_count:
                    state = "confirmed"
                elif target["reached_at"] is not None:
                    state = "legacy_unattributed"
                else:
                    state = "unconfirmed"
                targets.append(
                    {
                        "storeId": store_id,
                        "receiptState": state,
                        "confirmationCount": confirmation_count,
                        "firstReceipt": first_receipt,
                        "myStaffReceipt": staff_receipt,
                        "myManagerReceipt": manager_receipt,
                    }
                )

            cur.execute(
                """
                SELECT COUNT(*)::int AS count
                FROM declaration_acknowledgements
                WHERE tenant_id = %s AND distribution_id = %s
                """,
                (TENANT_ID, distribution_id),
            )
            receipt_count = int(_required_row(cur)["count"])

            cur.execute(
                """
                SELECT COUNT(*)::int AS count
                FROM operation_sessions
                WHERE tenant_id = %s
                  AND template_id = %s
                  AND template_version = %s
                """,
                (TENANT_ID, header["template_id"], header["template_version"]),
            )
            operation_session_count = int(_required_row(cur)["count"])

            cur.execute(
                """
                SELECT COUNT(*)::int AS count
                FROM standard_confirmations
                WHERE tenant_id = %s
                  AND template_id = %s
                  AND template_version = %s
                """,
                (TENANT_ID, header["template_id"], header["template_version"]),
            )
            standard_confirmation_count = int(_required_row(cur)["count"])

    confirmed = sum(1 for target in targets if target["confirmationCount"] > 0)
    return {
        "distributionId": str(header["distribution_id"]),
        "contentSha256": header["content_sha256"],
        "operationKind": header["operation_kind"],
        "declarationStoreId": (
            str(header["declaration_store_id"])
            if header["declaration_store_id"] is not None
            else None
        ),
        "effectiveFrom": header["effective_from"],
        "distributedAt": header["distributed_at"],
        "targets": targets,
        "receiptCount": receipt_count,
        "confirmedStores": confirmed,
        "unconfirmedStores": len(targets) - confirmed,
        "operationSessionCount": operation_session_count,
        "standardConfirmationCount": standard_confirmation_count,
    }


def set_staff_status(status: str) -> dict[str, Any]:
    with _connect() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE tenant_memberships
                SET status = %s, store_id = %s, role = 'staff'
                WHERE id = %s AND tenant_id = %s AND user_id = %s
                RETURNING id, tenant_id, user_id, store_id, role, status
                """,
                (status, STORE_A_ID, STAFF_MEMBERSHIP_ID, TENANT_ID, STAFF_ACTOR_ID),
            )
            row = cur.fetchone()
            if row is None:
                raise SystemExit("HQ02 staff membership missing; run prepare first")
        conn.commit()
    return {key: str(value) for key, value in row.items()}


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        raise SystemExit(
            "usage: hq02_distribution_probe.py "
            "prepare|probe|revoke-staff|restore-staff [distribution_id]"
        )

    command = argv[1]
    if command == "prepare":
        _emit(prepare())
        return 0
    if command == "probe":
        if len(argv) != 3:
            raise SystemExit("probe requires distribution_id")
        _emit(probe(argv[2]))
        return 0
    if command == "revoke-staff":
        _emit(set_staff_status("revoked"))
        return 0
    if command == "restore-staff":
        _emit(set_staff_status("active"))
        return 0
    raise SystemExit(f"unknown command: {command}")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
