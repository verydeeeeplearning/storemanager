"""P71-F050/F051 `SalesImportStore`의 PostgreSQL 구현.

모든 메서드는 한 트랜잭션 안에서 테넌트 범위(RLS GUC)를 적용하고, 같은 트랜잭션에서 역할,
매장 범위, 유료 기능(F05)을 확인한다. 읽기와 쓰기의 역할 집합은 마진 API와 같다.

확정(`commit_batch`)은 `sales`, 배치(원본 바이트 포함), 행 결과를 한 트랜잭션에 쓴다.
같은 매장·원천 이름·파일 해시는 한 번만 확정되며, 동시에 같은 파일을 확정해도 어드바이저리
락으로 직렬화하므로 `sales` 행이 두 번 생기지 않는다.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any
from uuid import uuid4

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports.sales_import import (
    ROW_APPLIED,
    ROW_INVALID,
    ROW_SKIPPED_EXISTING,
    BatchDetail,
    BatchRowView,
    BatchSummary,
    BatchToCommit,
    ExistingSalesState,
    SalesImportActor,
)
from src.domain.services.korea_time import KST
from src.domain.services.sales_source_reconciliation import POS_SOURCE_VALUES
from src.infrastructure.api.authz import require_store_in_scope
from src.infrastructure.api.feature_entitlements import require_store_feature
from src.infrastructure.persistence.tenant_scope import GucTenantScope

ConnFactory = Callable[[], Connection]

READ_ROLES = frozenset({"owner", "hq_admin", "store_manager", "auditor"})
WRITE_ROLES = frozenset({"owner", "hq_admin", "store_manager"})
FEATURE = "F05"

_BATCH_COLUMNS = (
    "id::text AS batch_id, store_id::text AS store_id, source_label, format_key, format_status, "
    "basis, file_sha256, byte_size, encoding, identity_basis, row_total, row_applied, "
    "row_skipped_existing, row_invalid, accepted_invalid_rows, created_by, created_at"
)


def _summary(row: Mapping[str, Any], *, deduplicated: bool = False) -> BatchSummary:
    return BatchSummary(
        batch_id=str(row["batch_id"]),
        store_id=str(row["store_id"]),
        source_label=row["source_label"],
        format_key=row["format_key"],
        format_status=row["format_status"],
        basis=row["basis"],
        file_sha256=row["file_sha256"],
        byte_size=int(row["byte_size"]),
        encoding=row["encoding"],
        identity_basis=row["identity_basis"],
        row_total=int(row["row_total"]),
        row_applied=int(row["row_applied"]),
        row_skipped_existing=int(row["row_skipped_existing"]),
        row_invalid=int(row["row_invalid"]),
        accepted_invalid_rows=bool(row["accepted_invalid_rows"]),
        created_by=row["created_by"],
        created_at=row["created_at"],
        deduplicated=deduplicated,
    )


class PostgresSalesImportStore:
    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    # -- 공통 ---------------------------------------------------------------------------------

    @staticmethod
    def _identity(actor: SalesImportActor) -> ProductIdentity:
        return ProductIdentity(
            actor.tenant_id,
            actor.actor_id,
            actor.role,  # type: ignore[arg-type]
            actor.store_id,
        )

    def _authorize(self, cur: Any, actor: SalesImportActor, store_id: str, *, write: bool) -> None:
        allowed = WRITE_ROLES if write else READ_ROLES
        if actor.role not in allowed:
            raise PermissionDenied("sales import requires a finance operations role")
        if actor.store_id is not None and actor.store_id != store_id:
            raise PermissionDenied("store is outside the verified identity scope")
        identity = self._identity(actor)
        require_store_in_scope(cur, identity, store_id)
        require_store_feature(cur, identity, store_id, feature=FEATURE)

    # -- 읽기 ---------------------------------------------------------------------------------

    def lookup_existing(
        self,
        actor: SalesImportActor,
        *,
        store_id: str,
        keys: Sequence[str],
        pairs: Sequence[tuple[str, str]],
    ) -> ExistingSalesState:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(actor.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._authorize(cur, actor, store_id, write=True)
                existing: frozenset[str] = frozenset()
                if keys:
                    cur.execute(
                        "SELECT idempotency_key FROM sales WHERE tenant_id=%s AND store_id=%s "
                        "AND idempotency_key = ANY(%s)",
                        (actor.tenant_id, store_id, list(keys)),
                    )
                    existing = frozenset(str(row["idempotency_key"]) for row in cur.fetchall())
                other: frozenset[tuple[str, str]] = frozenset()
                if pairs:
                    cur.execute(
                        "SELECT DISTINCT s.business_date::text AS day, s.menu_id AS menu "
                        "FROM sales s JOIN unnest(%s::date[], %s::text[]) AS p(day, menu) "
                        "ON s.business_date = p.day AND s.menu_id = p.menu "
                        "WHERE s.tenant_id=%s AND s.store_id=%s AND s.source <> 'csv'",
                        (
                            [date.fromisoformat(day) for day, _ in pairs],
                            [menu for _, menu in pairs],
                            actor.tenant_id,
                            store_id,
                        ),
                    )
                    other = frozenset((str(row["day"]), str(row["menu"])) for row in cur.fetchall())
                return ExistingSalesState(existing_keys=existing, other_source_pairs=other)

    def find_batch(
        self, actor: SalesImportActor, *, store_id: str, file_sha256: str, label_key: str
    ) -> BatchSummary | None:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(actor.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._authorize(cur, actor, store_id, write=True)
                return self._find(cur, actor, store_id, file_sha256, label_key)

    @staticmethod
    def _find(
        cur: Any, actor: SalesImportActor, store_id: str, file_sha256: str, label_key: str
    ) -> BatchSummary | None:
        cur.execute(
            f"SELECT {_BATCH_COLUMNS} FROM sales_file_import_batches "
            "WHERE tenant_id=%s AND store_id=%s AND file_sha256=%s AND source_label_key=%s",
            (actor.tenant_id, store_id, file_sha256, label_key),
        )
        row = cur.fetchone()
        return None if row is None else _summary(row)

    def list_batches(
        self, actor: SalesImportActor, *, store_id: str, limit: int
    ) -> list[BatchSummary]:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(actor.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._authorize(cur, actor, store_id, write=False)
                cur.execute(
                    f"SELECT {_BATCH_COLUMNS} FROM sales_file_import_batches "
                    "WHERE tenant_id=%s AND store_id=%s ORDER BY created_at DESC, id DESC LIMIT %s",
                    (actor.tenant_id, store_id, limit),
                )
                return [_summary(row) for row in cur.fetchall()]

    def get_batch(self, actor: SalesImportActor, *, batch_id: str) -> BatchDetail | None:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(actor.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    f"SELECT {_BATCH_COLUMNS} FROM sales_file_import_batches "
                    "WHERE tenant_id=%s AND id=%s",
                    (actor.tenant_id, batch_id),
                )
                found = cur.fetchone()
                if found is None:
                    return None
                summary = _summary(found)
                self._authorize(cur, actor, summary.store_id, write=False)
                cur.execute(
                    "SELECT row_no, business_date::text AS business_date, menu_id, units_sold, "
                    "amount_krw, status, error_codes FROM sales_file_import_rows "
                    "WHERE tenant_id=%s AND batch_id=%s ORDER BY row_no",
                    (actor.tenant_id, batch_id),
                )
                rows = tuple(
                    BatchRowView(
                        row_no=int(row["row_no"]),
                        business_date=row["business_date"],
                        menu_id=row["menu_id"],
                        units_sold=row["units_sold"],
                        amount_krw=None if row["amount_krw"] is None else int(row["amount_krw"]),
                        status=row["status"],
                        error_codes=tuple(row["error_codes"] or ()),
                    )
                    for row in cur.fetchall()
                )
                return BatchDetail(summary=summary, rows=rows)

    def sales_rows_for_range(
        self, actor: SalesImportActor, *, store_id: str, date_from: date, date_to: date
    ) -> list[Mapping[str, Any]]:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(actor.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._authorize(cur, actor, store_id, write=False)
                # 격리된 POS 행 판정은 마진 계산의 `_read_inputs`와 같은 규칙이다.
                cur.execute(
                    "SELECT s.id::text AS id, s.menu_id, s.units_sold, s.qty, s.amount, s.source, "
                    "COALESCE(s.business_date, timezone('Asia/Seoul', s.sold_at)::date) "
                    "AS business_date, ("
                    "lower(COALESCE(s.source,'')) = ANY(%s::text[]) "
                    "AND EXISTS (SELECT 1 FROM pos_webhook_events AS marker "
                    "WHERE marker.tenant_id=s.tenant_id AND marker.store_id=s.store_id "
                    "AND lower(marker.provider)=lower(s.source) "
                    "AND marker.payload_ref=s.raw_payload_ref "
                    "AND COALESCE(marker.downstream_status,'pending') <> 'ready')"
                    ") AS pos_quality_blocked FROM sales AS s WHERE s.tenant_id=%s "
                    "AND s.store_id=%s AND COALESCE(s.business_date, "
                    "timezone('Asia/Seoul', s.sold_at)::date) BETWEEN %s AND %s "
                    "ORDER BY s.ingested_at, s.id",
                    (sorted(POS_SOURCE_VALUES), actor.tenant_id, store_id, date_from, date_to),
                )
                return [dict(row) for row in cur.fetchall()]

    # -- 쓰기 ---------------------------------------------------------------------------------

    def commit_batch(
        self, actor: SalesImportActor, *, store_id: str, batch: BatchToCommit
    ) -> BatchSummary:
        preview = batch.preview
        with self._connect() as conn, conn.transaction():
            GucTenantScope(actor.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._authorize(cur, actor, store_id, write=True)
                cur.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                    (
                        f"sales-import:{actor.tenant_id}:{store_id}:"
                        f"{preview.file_sha256}:{preview.source_label_key}",
                    ),
                )
                previous = self._find(
                    cur, actor, store_id, preview.file_sha256, preview.source_label_key
                )
                if previous is not None:
                    return _with_dedup(previous)

                valid = [row for row in preview.rows if row.is_valid]
                sale_ids = self._insert_sales(cur, actor, store_id, batch, valid)
                row_status: dict[int, tuple[str, str | None]] = {}
                for row in preview.rows:
                    if not row.is_valid:
                        row_status[row.row_no] = (ROW_INVALID, None)
                    elif row.idempotency_key in sale_ids:
                        row_status[row.row_no] = (ROW_APPLIED, sale_ids[row.idempotency_key])
                    else:
                        row_status[row.row_no] = (ROW_SKIPPED_EXISTING, None)
                counts = {
                    key: sum(1 for status, _ in row_status.values() if status == key)
                    for key in (ROW_APPLIED, ROW_SKIPPED_EXISTING, ROW_INVALID)
                }
                cur.execute(
                    "INSERT INTO sales_file_import_batches("
                    "id,tenant_id,store_id,source_label,source_label_key,format_key,format_status,"
                    "basis,column_mapping,identity_basis,encoding,file_sha256,byte_size,"
                    "original_file,approval_digest,row_total,row_applied,row_skipped_existing,"
                    "row_invalid,accepted_invalid_rows,created_by,created_at) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        batch.batch_id,
                        actor.tenant_id,
                        store_id,
                        preview.source_label,
                        preview.source_label_key,
                        preview.format_key,
                        str(preview.format_status),
                        str(preview.basis),
                        Jsonb(preview.mapping),
                        preview.identity_basis,
                        preview.encoding,
                        preview.file_sha256,
                        preview.byte_size,
                        batch.original_bytes,
                        preview.approval_digest,
                        len(preview.rows),
                        counts[ROW_APPLIED],
                        counts[ROW_SKIPPED_EXISTING],
                        counts[ROW_INVALID],
                        batch.accepted_invalid_rows,
                        actor.actor_id,
                        batch.committed_at,
                    ),
                )
                cur.executemany(
                    "INSERT INTO sales_file_import_rows("
                    "tenant_id,store_id,batch_id,row_no,source_row_id,business_date,menu_id,"
                    "units_sold,amount_krw,idempotency_key,status,error_codes,sale_id,created_at) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    [
                        (
                            actor.tenant_id,
                            store_id,
                            batch.batch_id,
                            row.row_no,
                            row.source_row_id,
                            None
                            if row.business_date is None
                            else date.fromisoformat(row.business_date),
                            row.menu_id,
                            row.units_sold,
                            row.amount_krw,
                            row.idempotency_key,
                            row_status[row.row_no][0],
                            list(row.error_codes),
                            row_status[row.row_no][1],
                            batch.committed_at,
                        )
                        for row in preview.rows
                    ],
                )
                found = self._find(
                    cur, actor, store_id, preview.file_sha256, preview.source_label_key
                )
                assert found is not None
                return found

    @staticmethod
    def _insert_sales(
        cur: Any,
        actor: SalesImportActor,
        store_id: str,
        batch: BatchToCommit,
        valid: Sequence[Any],
    ) -> dict[str, str]:
        """새로 들어간 행의 {idempotency_key: sale_id}. 이미 있는 키는 건너뛴다."""

        if not valid:
            return {}
        ids = [str(uuid4()) for _ in valid]
        sold_at = [
            datetime.combine(date.fromisoformat(row.business_date), time.min, tzinfo=KST)
            for row in valid
        ]
        cur.execute(
            "INSERT INTO sales(id,tenant_id,store_id,sold_at,menu_id,qty,units_sold,amount,"
            "source,source_row_id,business_date,ingested_at,idempotency_key) "
            "SELECT t.id,%s,%s,t.sold_at,t.menu,t.units,t.units,t.amount,'csv',t.srid,t.bdate,%s,"
            "t.ikey FROM unnest(%s::uuid[],%s::timestamptz[],%s::text[],%s::int[],%s::numeric[],"
            "%s::text[],%s::date[],%s::text[]) AS t(id,sold_at,menu,units,amount,srid,bdate,ikey) "
            "ON CONFLICT DO NOTHING RETURNING idempotency_key, id::text AS id",
            (
                actor.tenant_id,
                store_id,
                batch.committed_at,
                ids,
                sold_at,
                [row.menu_id for row in valid],
                [row.units_sold for row in valid],
                [None if row.amount_krw is None else Decimal(row.amount_krw) for row in valid],
                [row.idempotency_key.removeprefix("file-import:") for row in valid],
                [date.fromisoformat(row.business_date) for row in valid],
                [row.idempotency_key for row in valid],
            ),
        )
        return {str(row["idempotency_key"]): str(row["id"]) for row in cur.fetchall()}


def _with_dedup(summary: BatchSummary) -> BatchSummary:
    return replace(summary, deduplicated=True)


__all__ = ["READ_ROLES", "WRITE_ROLES", "PostgresSalesImportStore"]
