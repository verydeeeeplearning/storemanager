"""Local browser provider substitute; production upload/handler/drain remain real.

Only the external text indexing provider is substituted with a durable local
processed receipt. This is not LightRAG, vendor or production rollout evidence.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402
from scripts.e2e.hq02_distribution_probe import (  # noqa: E402
    ADMIN_DSN,
    TENANT_ID,
    _validate_admin_dsn,
)
from src.infrastructure.app_env import is_prod  # noqa: E402
from src.infrastructure.okf.ingest_handler import build_ingest_handler  # noqa: E402
from src.infrastructure.okf.ingest_worker import drain_ingest_jobs  # noqa: E402
from src.infrastructure.persistence.document_revisions import drain_document_revisions  # noqa: E402
from src.infrastructure.storage.local_file_storage import LocalFileStorage  # noqa: E402


def main() -> int:
    if is_prod() or os.environ.get("STOREOS_DOCUMENT_REVIEW_FIXTURE") != "1":
        raise SystemExit("document review fixture requires explicit non-production activation")
    _validate_admin_dsn(ADMIN_DSN)
    root = Path(os.environ["STOREOS_LOCAL_UPLOAD_DIR"]).resolve()
    if root != Path("/tmp/plan66-documents"):
        raise SystemExit("fixture requires its dedicated local upload directory")

    def connect():
        return psycopg.connect(ADMIN_DSN)

    async def index_text(job, **_):
        with connect() as conn:
            conn.execute(
                "INSERT INTO lightrag_doc_status(workspace,id,status) "
                "VALUES(%s,%s,'processed') ON CONFLICT(workspace,id) "
                "DO UPDATE SET status='processed'",
                (job["workspace"], job["doc_id"]),
            )

    def no_provider(*_, **__):
        raise AssertionError("external providers are outside this local browser fixture")

    with connect() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS lightrag_doc_status("
            "workspace text,id text,status text,PRIMARY KEY(workspace,id))"
        )
        for table, state_column, expected in (
            ("okf_ingest_jobs", "status", "pending"),
            ("document_revision_requests", "state", "pending"),
        ):
            if conn.execute(
                f"SELECT 1 FROM {table} WHERE {state_column}=%s AND tenant_id<>%s",
                (expected, TENANT_ID),
            ).fetchone():
                raise SystemExit("refusing pending jobs outside the synthetic HQ tenant")
    handler = build_ingest_handler(
        storage=LocalFileStorage(root),
        kp_dsn=ADMIN_DSN,
        embedding_func=no_provider,
        llm_model_func=no_provider,
        vision_model_func=no_provider,
        embedding_dim=1,
        ingest_text=index_text,
        build_rag=no_provider,
        kp_conn_factory=connect,
    )
    with connect() as conn:
        ingestion = drain_ingest_jobs(
            conn, ingest=handler, worker_id="hq-document-local", max_jobs=10
        )
        revisions = drain_document_revisions(conn, max_jobs=10)
    print(
        json.dumps(
            {
                "provider": "local-text-index-substitute",
                "ingestion": asdict(ingestion),
                "revision_requests_handled": revisions,
            }
        )
    )
    return 1 if ingestion.failed or ingestion.retryable else 0


if __name__ == "__main__":
    raise SystemExit(main())
