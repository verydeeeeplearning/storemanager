"""Local HQ authoring browser proof helper; no draft/template/session is seeded."""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
# The executable file must also work without PYTHONPATH, like other local probes.
from scripts.dev.run_local_dev_api import DEV_ACTOR_ID, DEV_STORE_ID, DEV_TENANT_ID  # noqa: E402
from src.application.use_cases.resolve_work_plan import resolve_work_plan  # noqa: E402
from src.infrastructure.persistence.tenant_scope import GucTenantScope  # noqa: E402
from src.infrastructure.persistence.work_plan_repository import (  # noqa: E402
    PostgresWorkPlanRepository,
)

ADMIN = "postgresql://postgres:postgres@127.0.0.1:5433/storeos_live"
APP = "postgresql://app:app@127.0.0.1:5433/storeos_live"
B = "66666666-6666-4666-8666-666666666602"

if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "prepare":
    with psycopg.connect(ADMIN, row_factory=dict_row) as conn:
        conn.execute(
            "INSERT INTO stores(id,tenant_id,name,onboarding_state,map_search_attempted_at) "
            "VALUES(%s,%s,'E2E-LIVE-HQ-B','STORE_DRAFT',now()) ON CONFLICT(id) DO NOTHING",
            (B, DEV_TENANT_ID),
        )
        row = conn.execute(
            "SELECT count(*) AS n FROM operation_templates "
            "WHERE tenant_id=%s AND operation_kind='open'",
            (DEV_TENANT_ID,),
        ).fetchone()
        if row is None or row["n"] != 0:
            raise RuntimeError(
                "HQ browser proof requires an empty open-standard scope; "
                "run the dedicated HQ suite with its reset first"
            )
    print(json.dumps({"tenantId": DEV_TENANT_ID, "storeA": DEV_STORE_ID, "storeB": B}))
elif __name__ == "__main__" and len(sys.argv) == 3 and sys.argv[1] == "probe":
    draft_id = str(UUID(sys.argv[2]))
    with psycopg.connect(ADMIN, row_factory=dict_row) as conn:
        publication = conn.execute(
            "SELECT template_id::text,template_version,content_sha256,receipt "
            "FROM hq_work_plan_publications WHERE tenant_id=%s AND draft_id=%s",
            (DEV_TENANT_ID, draft_id),
        ).fetchone()
        if publication is None:
            raise RuntimeError("UI publication did not produce a durable receipt")
        count_row = conn.execute(
            "SELECT count(*) AS n FROM hq_work_plan_publications "
            "WHERE tenant_id=%s AND draft_id=%s",
            (DEV_TENANT_ID, draft_id),
        ).fetchone()
        if count_row is None:
            raise RuntimeError("publication count could not be read")
        count = count_row["n"]

    def scoped_connection():
        connection = psycopg.connect(APP)
        GucTenantScope(DEV_TENANT_ID, actor_id=DEV_ACTOR_ID, actor_role="owner").apply(connection)
        return connection

    repo = PostgresWorkPlanRepository(scoped_connection)
    effective = []
    for store in (DEV_STORE_ID, B):
        resolved = resolve_work_plan(
            repo=repo,
            tenant_id=DEV_TENANT_ID,
            store_id=store,
            operation_kind="open",
            at=datetime.now(UTC),
        )
        effective.append(
            {
                "storeId": store,
                "layer": resolved.layer.value if resolved else None,
                "contentSha256": resolved.plan.content_sha256 if resolved else None,
            }
        )
    print(
        json.dumps(
            {"publicationCount": count, "publication": publication, "effective": effective},
            ensure_ascii=False,
        )
    )
elif __name__ == "__main__":
    raise SystemExit("prepare or probe required")
