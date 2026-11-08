"""Synthetic legacy return inputs and read-only browser evidence; storeos_live only."""
# ruff: noqa: E402 -- standalone probe adds its repository root before imports.

from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402
from scripts.dev.run_local_dev_api import DEV_ACTOR_ID, DEV_TENANT_ID  # noqa: E402
from scripts.e2e.hq02_distribution_probe import (  # noqa: E402
    _connect,
    _validate_admin_dsn,
)
from scripts.e2e.hq02_distribution_probe import (
    prepare as prepare_accounts,
)
from src.application.use_cases.product_actions import ProductIdentity  # noqa: E402
from src.infrastructure.governance.return_artifact import RETURN_SOURCES  # noqa: E402
from src.infrastructure.governance.store import PostgresGovernanceService  # noqa: E402

APP_DSN = os.environ.get("STOREOS_LIVE_APP_DSN", "postgresql://app:app@127.0.0.1:5433/storeos_live")


def app_connection():
    _validate_admin_dsn(APP_DSN)
    return psycopg.connect(APP_DSN, row_factory=dict_row)


def prepare():
    with _connect() as db:
        exists = db.execute("SELECT 1 FROM tenants WHERE id=%s", (DEV_TENANT_ID,)).fetchone()
    if not exists:
        prepare_accounts()
    store, policy = str(uuid4()), str(uuid4())
    now = datetime.now(UTC)
    with _connect() as db:
        db.execute(
            "INSERT INTO stores(id,tenant_id,name,onboarding_state,map_state) "
            "VALUES(%s,%s,%s,'STORE_ACTIVE','MATCH_CONFIRMED')",
            (store, DEV_TENANT_ID, "E2E-LIVE-반환범위-" + store[:8]),
        )
        db.execute(
            "INSERT INTO inventory_policies(id,tenant_id,store_id,sku,version,unit,"
            "target_cover_days,safety_stock_units,lead_time_days,pack_size,min_order_qty,"
            "supplier_id,freshness_max_hours,idempotency_key,created_by,created_at) "
            "VALUES(%s,%s,%s,'반환 범위 확인 원두',1,'kg',3,1,2,1,1,"
            "'synthetic-supplier',24,%s,%s,%s)",
            (
                policy,
                DEV_TENANT_ID,
                store,
                "return-fixture-" + policy,
                DEV_ACTOR_ID,
                now - timedelta(hours=2),
            ),
        )
    identity = ProductIdentity(DEV_TENANT_ID, DEV_ACTOR_ID, "owner", store)
    service = PostgresGovernanceService(app_connection, _connect)
    old_sources = tuple(s for s in RETURN_SOURCES["inventory"] if s.table != "inventory_policies")
    # Only this synthetic setup process recreates the historical source projection.
    with patch.dict(RETURN_SOURCES, {"inventory": old_sources}):
        item = service.request_store_offboarding(
            identity,
            store_id=store,
            effective_at=now - timedelta(minutes=1),
            return_cutoff_at=now - timedelta(minutes=1),
            return_kinds=("inventory",),
            authority_ref="synthetic://return-before-policy-source",
        )
        service.approve_store_offboarding(identity, item["requestId"])
        service.activate_store_offboarding(identity, item["requestId"])
        artifact = service.prepare_return_artifact(
            identity,
            item["requestId"],
            idempotency_key="legacy-" + store,
        )
        original = service.download_return_artifact(
            identity, item["requestId"], artifact["artifactId"]
        )
        assert hashlib.sha256(original).hexdigest() == artifact["contentSha256"]
    assert artifact["rowCounts"]["inventory"] == 0
    return {
        "storeId": store,
        "requestId": item["requestId"],
        "policyId": policy,
        "artifactId": artifact["artifactId"],
        "originalHash": artifact["contentSha256"],
        "originalManifestDigest": item["manifestDigest"],
        "fixture": (
            "Synthetic input policy and prior-version approved file; "
            "current replacement is performed through the browser."
        ),
    }


def probe(request_id):
    request_id = str(UUID(request_id))
    with _connect() as db:
        db.read_only = True
        old = db.execute(
            "SELECT request_id,status,store_id,manifest_digest,replaced_by_request_id "
            "FROM store_offboarding_requests WHERE tenant_id=%s AND request_id=%s",
            (DEV_TENANT_ID, request_id),
        ).fetchone()
        assert old and old["replaced_by_request_id"]
        new = db.execute(
            "SELECT request_id,status,manifest_digest FROM store_offboarding_requests "
            "WHERE tenant_id=%s AND request_id=%s",
            (DEV_TENANT_ID, old["replaced_by_request_id"]),
        ).fetchone()
        artifacts = db.execute(
            "SELECT request_id,artifact_id,content_sha256 FROM store_return_artifacts "
            "WHERE tenant_id=%s AND request_id=ANY(%s) ORDER BY request_id,version",
            (DEV_TENANT_ID, [old["request_id"], new["request_id"]]),
        ).fetchall()
        models = db.execute("SELECT count(*) AS n FROM model_budget_reservations").fetchone()["n"]
        assert models == 0
        return {
            "old": dict(old),
            "replacement": dict(new),
            "artifacts": artifacts,
            "modelReservations": models,
        }


if __name__ == "__main__":
    assert len(sys.argv) in {2, 3}
    if sys.argv[1] == "prepare" and len(sys.argv) == 2:
        result = prepare()
    elif sys.argv[1] == "probe" and len(sys.argv) == 3:
        result = probe(sys.argv[2])
    else:
        raise SystemExit("expected prepare or probe REQUEST_ID")
    print(json.dumps(result, ensure_ascii=False, default=str))
