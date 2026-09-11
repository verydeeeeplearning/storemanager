"""Sealed, bounded state-data returns without retaining another personal-data copy.

Cutoff selects source events. Mutable profile/current rows are explicitly labelled
as preparation-time snapshots, not reconstructed historical states. External
objects, KP indexes and durable framework checkpoint exports require their own
verified adapters and cannot silently become empty successful returns.
"""

from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import PurePosixPath
from typing import Any
from uuid import UUID, uuid4

from psycopg import sql
from psycopg.types.json import Jsonb

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import StoragePort
from src.domain.services.governance import GovernanceConflict
from src.domain.services.knowledge_upload_policy import storage_key_for
from src.domain.services.korea_time import kst_date

MAX_RETURN_ROWS = 10000
MAX_RETURN_BYTES = 16 * 1024 * 1024


@dataclass(frozen=True)
class ReturnSource:
    table: str
    columns: str
    event_time: str | None
    store_column: str = "store_id"
    date_only: bool = False


RETURN_SOURCES: dict[str, tuple[ReturnSource, ...]] = {
    "store_profile": (
        ReturnSource(
            "stores",
            "id,name,biz_type,region,address,annual_revenue_krw,employee_count",
            None,
            "id",
        ),
    ),
    "staff": (
        ReturnSource(
            "tenant_memberships", "id,user_id,store_id,role,status,created_at", "created_at"
        ),
    ),
    "attendance": (
        ReturnSource(
            "attendance_records",
            "id,work_date,staff_id,status,late_minutes,early_minutes,worked_hours,planned_hours,early_leave_reason",
            "work_date",
            date_only=True,
        ),
    ),
    "sales": (
        ReturnSource(
            "sales",
            "id,sold_at,menu_id,qty,amount,units_sold,source,source_row_id,business_date,ingested_at",
            "sold_at",
        ),
    ),
    "inventory": (
        ReturnSource(
            "inventory_items", "id,sku,name,on_hand,unit_cost_krw,updated_at", "updated_at"
        ),
        ReturnSource(
            "inventory_snapshots",
            "id,observed_at,source_mode,source_watermark,lines,created_at",
            "observed_at",
        ),
    ),
    "orders": (
        ReturnSource(
            "orders", "id,item,qty,recommended_at,status,amount_krw,proposal", "recommended_at"
        ),
    ),
    "forecasts": (
        ReturnSource(
            "forecasts",
            "id,type,horizon,value,quality_score,data_source,created_at,payload",
            "created_at",
        ),
    ),
    "campaigns": (
        ReturnSource(
            "campaigns",
            "id,name,kind,status,channel,scheduled_at,segment_id,template_id,message,frequency_cap",
            "scheduled_at",
        ),
    ),
    "reviews": (
        ReturnSource("reviews", "id,platform,body,rating,source_row_id,captured_at", "captured_at"),
        ReturnSource("review_replies", "id,review_id,draft,status,published_at", "published_at"),
    ),
    "operations": (
        ReturnSource(
            "operation_sessions",
            "session_id,operation_kind,business_date,template_id,template_version,template_sha256,template_snapshot,lifecycle,opened_at,due_at,closed_at,version,created_at,updated_at",
            "created_at",
        ),
    ),
    "operation_evidence": (
        ReturnSource(
            "operation_item_evidence",
            "evidence_id,session_id,item_id,assignment_generation,evidence_ref,kind,submitted_by,observed_at,received_at,content_sha256,purpose,consent_ref,retention_until,privacy_class,created_at",
            "observed_at",
        ),
    ),
    "pos_connection": (
        ReturnSource(
            "pos_connections",
            "id,provider,merchant_ref,consent_version,status,connected_at,contract_version,contract_migration_state",
            "connected_at",
        ),
    ),
    "runtime_runs": (
        ReturnSource(
            "graph_runs",
            "run_id,run_version,status,termination_reason,created_at,updated_at,capability,execution_mode,stop_requested_at,stop_reason,workflow_declaration_ref",
            "created_at",
        ),
    ),
    "telemetry": (ReturnSource("telemetry", "id,capability,metric,value,ts", "ts"),),
    "redacted_summaries": (
        ReturnSource(
            "redacted_summaries",
            "id,purpose,body,body_sha256,author_id,author_role,created_at,retention_until",
            "created_at",
        ),
    ),
}


def capture_resource(
    cur: Any, tenant_id: str, store_id: str, cutoff: datetime, kind: str
) -> dict[str, Any]:
    if kind not in RETURN_SOURCES:
        raise GovernanceConflict(f"verified return adapter is unavailable for {kind}")
    rows: list[dict[str, Any]] = []
    selection: dict[str, str] = {}
    for source in RETURN_SOURCES[kind]:
        columns = source.columns.split(",")
        statement = sql.SQL(
            "SELECT {columns} FROM {table} WHERE tenant_id=%s AND {store}=%s"
        ).format(
            columns=sql.SQL(",").join(map(sql.Identifier, columns)),
            table=sql.Identifier(source.table),
            store=sql.Identifier(source.store_column),
        )
        params: list[Any] = [tenant_id, store_id]
        if source.event_time:
            statement += sql.SQL(" AND {}<=%s").format(sql.Identifier(source.event_time))
            params.append(kst_date(cutoff) if source.date_only else cutoff)
            selection[source.table] = source.event_time
        else:
            selection[source.table] = "current_profile_at_preparation"
        statement += sql.SQL(" ORDER BY {} LIMIT %s").format(sql.Identifier(columns[0]))
        params.append(MAX_RETURN_ROWS + 1)
        cur.execute(statement, tuple(params))
        rows.extend({"sourceTable": source.table, **dict(row)} for row in cur.fetchall())
        if len(rows) > MAX_RETURN_ROWS:
            raise InvalidValue("return scope exceeds the bounded row limit; narrow the request")
    return {
        "selectionColumns": selection,
        "valueBasis": "current values observed at preparation; no historical state reconstruction",
        "rows": rows,
    }


def _json_value(value: Any) -> str:
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    if isinstance(value, (date, Decimal, UUID)):
        return str(value)
    raise TypeError(f"unsupported return value: {type(value).__name__}")


def selection_digest(kind: str, rows: list[dict[str, Any]]) -> str:
    keys = {source.table: source.columns.split(",")[0] for source in RETURN_SOURCES.get(kind, ())}
    keys["okf_ingest_jobs"] = "trackId"
    identities = sorted((row["sourceTable"], str(row[keys[row["sourceTable"]]])) for row in rows)
    return hashlib.sha256(json.dumps(identities, separators=(",", ":")).encode()).hexdigest()


def capture_originals(
    cur: Any, request: dict[str, Any], storage: StoragePort | None
) -> dict[str, Any]:
    if storage is None:
        raise GovernanceConflict("verified original-document storage is unavailable")
    tenant, store = str(request["tenant_id"]), str(request["store_id"])
    cur.execute(
        "SELECT track_id,doc_id,storage_key,content_type,content_hash,status,size_bytes "
        "FROM okf_ingest_jobs WHERE tenant_id=%s AND store_id=%s AND created_at<=%s "
        "ORDER BY track_id LIMIT %s",
        (tenant, store, request["return_cutoff_at"], MAX_RETURN_ROWS + 1),
    )
    sources = cur.fetchall()
    if len(sources) > MAX_RETURN_ROWS:
        raise InvalidValue("original return exceeds the bounded row limit")
    rows = []
    total = 0
    for source in sources:
        if source["status"] in {"purge_pending", "purging"}:
            raise GovernanceConflict("original document has an active purge request")
        extension = PurePosixPath(source["storage_key"]).suffix.lstrip(".")
        expected = storage_key_for(
            tenant_id=tenant,
            store_id=store,
            content_hash=source["content_hash"],
            extension=extension,
        )
        if expected != source["storage_key"]:
            raise GovernanceConflict("original document key is outside its verified source scope")
        try:
            content = storage.get(expected)
        except Exception as exc:
            raise GovernanceConflict("original document could not be read") from exc
        if hashlib.sha256(content).hexdigest() != source["content_hash"]:
            raise GovernanceConflict("original document bytes differ from the accepted source")
        encoded = base64.b64encode(content).decode("ascii")
        total += len(encoded)
        if total > MAX_RETURN_BYTES:
            raise InvalidValue("original documents exceed the bounded return size")
        rows.append(
            {
                "sourceTable": "okf_ingest_jobs",
                "trackId": str(source["track_id"]),
                "docId": source["doc_id"],
                "fileName": f"{source['content_hash']}.{extension}",
                "contentType": source["content_type"],
                "contentSha256": source["content_hash"],
                "encoding": "base64",
                "contentBase64": encoded,
            }
        )
    return {
        "selectionColumns": {"okf_ingest_jobs": "created_at"},
        "valueBasis": "verified immutable upload bytes",
        "rows": rows,
    }


def _payload(
    cur: Any,
    request: dict[str, Any],
    generated_at: datetime,
    storage: StoragePort | None = None,
) -> tuple[bytes, dict[str, int]]:
    resources = {
        kind: capture_originals(cur, request, storage)
        if kind == "knowledge_original"
        else capture_resource(
            cur,
            str(request["tenant_id"]),
            str(request["store_id"]),
            request["return_cutoff_at"],
            kind,
        )
        for kind in sorted(request["return_scope"])
    }
    cur.execute(
        "SELECT resource_kind,row_count,selection_digest FROM store_offboarding_manifest_items "
        "WHERE tenant_id=%s AND request_id=%s AND included",
        (request["tenant_id"], request["request_id"]),
    )
    approved = {row["resource_kind"]: row for row in cur.fetchall()}
    if set(resources) != set(approved) or any(
        len(resource["rows"]) != approved[kind]["row_count"]
        or selection_digest(kind, resource["rows"]) != approved[kind]["selection_digest"]
        for kind, resource in resources.items()
    ):
        raise GovernanceConflict(
            "approved return selection changed; create and approve a new request"
        )
    body = {
        "schemaVersion": 1,
        "requestId": str(request["request_id"]),
        "tenantId": str(request["tenant_id"]),
        "storeId": str(request["store_id"]),
        "selectionCutoffAt": request["return_cutoff_at"],
        "preparedAt": generated_at,
        "approvedManifestDigest": request["manifest_digest"],
        "approvedSelectionDigests": {
            kind: row["selection_digest"] for kind, row in approved.items()
        },
        "resources": resources,
        "limitations": [
            "Source event time selects rows; mutable values are observed at preparation.",
            "Selected knowledge originals contain verified bytes. Operation attachment bytes, "
            "external KP indexes and durable framework checkpoints are separate returns.",
            "Rows without a source event timestamp cannot be represented as pre-cutoff events.",
        ],
    }
    data = (
        json.dumps(
            body,
            default=_json_value,
            ensure_ascii=False,
            sort_keys=True,
            allow_nan=False,
            separators=(",", ":"),
        )
        + "\n"
    ).encode("utf-8")
    if len(data) > MAX_RETURN_BYTES:
        raise InvalidValue("return exceeds the bounded file size; narrow the request")
    return data, {kind: len(value["rows"]) for kind, value in resources.items()}


def artifact_metadata(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "artifactId": str(row["artifact_id"]),
        "artifactRef": row["artifact_ref"],
        "version": row["version"],
        "contentSha256": row["content_sha256"],
        "byteCount": row["byte_count"],
        "rowCounts": row["row_counts"],
        "preparedAt": row["generated_at"].isoformat(),
    }


def prepare_return_artifact(
    cur: Any,
    request: dict[str, Any],
    actor_id: str,
    key: str,
    *,
    storage: StoragePort | None = None,
) -> dict[str, Any]:
    if not isinstance(key, str) or not 1 <= len(key.strip()) <= 200:
        raise InvalidValue("return preparation requires a bounded idempotency key")
    tenant, request_id = request["tenant_id"], request["request_id"]
    cur.execute(
        "SELECT * FROM store_return_artifacts WHERE tenant_id=%s AND request_id=%s "
        "AND idempotency_key=%s",
        (tenant, request_id, key),
    )
    previous = cur.fetchone()
    if previous:
        return artifact_metadata(previous)
    prepared_at = datetime.now(UTC)
    data, counts = _payload(cur, request, prepared_at, storage)
    digest = hashlib.sha256(data).hexdigest()
    artifact_id = str(uuid4())
    reference = f"urn:storeos:return:{artifact_id}:{digest}"
    cur.execute(
        "SELECT COALESCE(max(version),0)+1 AS version FROM store_return_artifacts "
        "WHERE tenant_id=%s AND request_id=%s",
        (tenant, request_id),
    )
    version = cur.fetchone()["version"]
    cur.execute(
        "INSERT INTO store_return_artifacts(tenant_id,request_id,artifact_id,version,"
        "idempotency_key,artifact_ref,content_sha256,byte_count,row_counts,"
        "generated_by,generated_at) "
        "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
        (
            tenant,
            request_id,
            artifact_id,
            version,
            key,
            reference,
            digest,
            len(data),
            Jsonb(counts),
            actor_id,
            prepared_at,
        ),
    )
    return artifact_metadata(cur.fetchone())


def download_return_artifact(
    cur: Any, request: dict[str, Any], artifact_id: str, *, storage: StoragePort | None = None
) -> bytes:
    cur.execute(
        "SELECT * FROM store_return_artifacts WHERE tenant_id=%s AND request_id=%s "
        "AND artifact_id=%s",
        (request["tenant_id"], request["request_id"], artifact_id),
    )
    artifact = cur.fetchone()
    if artifact is None:
        raise GovernanceConflict("return artifact was not prepared for this request")
    data, counts = _payload(cur, request, artifact["generated_at"], storage)
    if (
        hashlib.sha256(data).hexdigest() != artifact["content_sha256"]
        or len(data) != artifact["byte_count"]
        or counts != artifact["row_counts"]
    ):
        raise GovernanceConflict("return sources changed; prepare and verify a new artifact")
    return data


def verify_return_reference(
    cur: Any, request: dict[str, Any], reference: str, *, storage: StoragePort | None = None
) -> dict[str, Any]:
    cur.execute(
        "SELECT * FROM store_return_artifacts WHERE tenant_id=%s AND request_id=%s "
        "ORDER BY version DESC LIMIT 1",
        (request["tenant_id"], request["request_id"]),
    )
    artifact = cur.fetchone()
    if artifact is None or artifact["artifact_ref"] != reference:
        raise GovernanceConflict(
            "only the latest server-generated return artifact can be acknowledged"
        )
    download_return_artifact(cur, request, str(artifact["artifact_id"]), storage=storage)
    return artifact_metadata(artifact)
