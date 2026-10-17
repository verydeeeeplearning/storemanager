"""P71-F024 `SettlementLedgerStore`의 PostgreSQL 구현.

모든 메서드는 한 트랜잭션 안에서 테넌트 범위(RLS GUC)를 적용하고, 같은 트랜잭션에서 역할,
매장 범위, 유료 기능(F05)을 확인한다. 읽기와 쓰기의 역할 집합은 마진 API와 같다.

쓰기는 같은 (매장, 원천 이름)을 어드바이저리 락으로 직렬화한다. 그래서 같은 입금 행을 동시에
두 번 받아도 한 줄만 생기고, 같은 원천의 정산 기간이 겹치는지 확인하는 동안 다른 정산 행이
끼어들지 못한다. 날짜 계산은 하지 않는다. 영업일과 입금일은 도메인이 계산해 넘긴다.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date, datetime
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import (
    LedgerSlice,
    RecordedEntry,
    SettlementActor,
)
from src.domain.value_objects.settlement import (
    DepositEntry,
    EntryKind,
    ExpectedSettlementEntry,
    SettlementEntryConflict,
    SettlementError,
    SettlementRejected,
    StoredDeposit,
    StoredExpectation,
)
from src.infrastructure.api.authz import require_store_in_scope
from src.infrastructure.api.feature_entitlements import require_store_feature
from src.infrastructure.persistence.tenant_scope import GucTenantScope

ConnFactory = Callable[[], Connection]

READ_ROLES = frozenset({"owner", "hq_admin", "store_manager", "auditor"})
WRITE_ROLES = frozenset({"owner", "hq_admin", "store_manager"})
FEATURE = "F05"
MAX_ROWS = 2000

_EXPECTATION_COLUMNS = (
    "id::text AS id, source_label, source_label_key, source_ref, currency, gross_minor, "
    "cancel_minor, fee_minor, amount_minor AS expected_net_minor, period_start_at, "
    "period_end_at, first_business_date, last_business_date, period_aligned, "
    "cutoff_hour, expected_deposit_on"
)
_DEPOSIT_COLUMNS = (
    "id::text AS id, source_label, source_label_key, source_ref, currency, amount_minor, "
    "deposited_at, deposited_on, settles_label_key, settles_ref"
)


def _expectation(row: Mapping[str, Any]) -> StoredExpectation:
    return StoredExpectation(
        id=str(row["id"]),
        source_label=row["source_label"],
        source_label_key=row["source_label_key"],
        source_ref=row["source_ref"],
        currency=row["currency"],
        gross_minor=int(row["gross_minor"]),
        cancel_minor=int(row["cancel_minor"]),
        fee_minor=int(row["fee_minor"]),
        expected_net_minor=int(row["expected_net_minor"]),
        period_start_at=row["period_start_at"],
        period_end_at=row["period_end_at"],
        first_business_date=row["first_business_date"],
        last_business_date=row["last_business_date"],
        period_aligned=bool(row["period_aligned"]),
        cutoff_hour=int(row["cutoff_hour"]),
        expected_deposit_on=row["expected_deposit_on"],
    )


def _deposit(row: Mapping[str, Any]) -> StoredDeposit:
    return StoredDeposit(
        id=str(row["id"]),
        source_label=row["source_label"],
        source_label_key=row["source_label_key"],
        source_ref=row["source_ref"],
        currency=row["currency"],
        amount_minor=int(row["amount_minor"]),
        deposited_at=row["deposited_at"],
        deposited_on=row["deposited_on"],
        settles_label_key=row["settles_label_key"],
        settles_ref=row["settles_ref"],
    )


class PostgresSettlementLedgerStore:
    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def read_business_day_cutoff(self, actor: SettlementActor, *, store_id: str) -> int:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(actor.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._authorize(cur, actor, store_id, write=False)
                cur.execute(
                    "SELECT business_day_cutoff_hour FROM stores WHERE tenant_id=%s AND id=%s",
                    (actor.tenant_id, store_id),
                )
                row = cur.fetchone()
                if row is None:
                    raise PermissionDenied("settlement setting store is unavailable")
                return int(row["business_day_cutoff_hour"])

    def resolve_expected_cutoff(
        self, actor: SettlementActor, *, store_id: str, source_label_key: str, source_ref: str
    ) -> int:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(actor.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._authorize(cur, actor, store_id, write=True)
                cur.execute(
                    "SELECT COALESCE((SELECT cutoff_hour FROM settlement_ledger_entries "
                    "WHERE tenant_id=%s AND store_id=%s AND entry_kind='expected_settlement' "
                    "AND source_label_key=%s AND source_ref=%s), business_day_cutoff_hour) AS hour "
                    "FROM stores WHERE tenant_id=%s AND id=%s",
                    (
                        actor.tenant_id,
                        store_id,
                        source_label_key,
                        source_ref,
                        actor.tenant_id,
                        store_id,
                    ),
                )
                row = cur.fetchone()
                if row is None:
                    raise PermissionDenied("settlement setting store is unavailable")
                return int(row["hour"])

    def set_business_day_cutoff(
        self, actor: SettlementActor, *, store_id: str, cutoff_hour: int, expected_cutoff_hour: int
    ) -> int:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(actor.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._lock(cur, actor, store_id, "business-day-setting")
                self._authorize(cur, actor, store_id, write=True)
                cur.execute(
                    "UPDATE stores SET business_day_cutoff_hour=%s "
                    "WHERE tenant_id=%s AND id=%s AND business_day_cutoff_hour=%s "
                    "RETURNING business_day_cutoff_hour",
                    (cutoff_hour, actor.tenant_id, store_id, expected_cutoff_hour),
                )
                row = cur.fetchone()
                if row is None:
                    raise SettlementEntryConflict()
                return int(row["business_day_cutoff_hour"])

    # -- 공통 ---------------------------------------------------------------------------------

    @staticmethod
    def _identity(actor: SettlementActor) -> ProductIdentity:
        return ProductIdentity(
            actor.tenant_id,
            actor.actor_id,
            actor.role,  # type: ignore[arg-type]
            actor.store_id,
        )

    def _authorize(self, cur: Any, actor: SettlementActor, store_id: str, *, write: bool) -> None:
        allowed = WRITE_ROLES if write else READ_ROLES
        if actor.role not in allowed:
            raise PermissionDenied("settlement ledger requires a finance operations role")
        if actor.store_id is not None and actor.store_id != store_id:
            raise PermissionDenied("store is outside the verified identity scope")
        identity = self._identity(actor)
        require_store_in_scope(cur, identity, store_id)
        require_store_feature(cur, identity, store_id, feature=FEATURE)

    @staticmethod
    def _lock(cur: Any, actor: SettlementActor, store_id: str, source_label_key: str) -> None:
        cur.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
            (f"settlement-ledger:{actor.tenant_id}:{store_id}:{source_label_key}",),
        )

    @staticmethod
    def _existing(
        cur: Any, actor: SettlementActor, store_id: str, kind: EntryKind, label_key: str, ref: str
    ) -> Mapping[str, Any] | None:
        cur.execute(
            "SELECT id::text AS id, content_hash, source_label, source_ref, created_at "
            "FROM settlement_ledger_entries WHERE tenant_id=%s AND store_id=%s AND entry_kind=%s "
            "AND source_label_key=%s AND source_ref=%s",
            (actor.tenant_id, store_id, kind.value, label_key, ref),
        )
        return cur.fetchone()

    @staticmethod
    def _receipt(
        row: Mapping[str, Any], *, kind: EntryKind, store_id: str, content_hash: str
    ) -> RecordedEntry:
        if row["content_hash"] != content_hash:
            raise SettlementEntryConflict()
        return RecordedEntry(
            entry_id=str(row["id"]),
            kind=kind,
            store_id=store_id,
            source_label=row["source_label"],
            source_ref=row["source_ref"],
            created_at=row["created_at"],
            deduplicated=True,
        )

    # -- 쓰기 ---------------------------------------------------------------------------------

    def record_expected(
        self,
        actor: SettlementActor,
        *,
        store_id: str,
        entry: ExpectedSettlementEntry,
        entry_id: str,
        recorded_at: datetime,
    ) -> RecordedEntry:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(actor.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._authorize(cur, actor, store_id, write=True)
                self._lock(cur, actor, store_id, entry.source_label_key)
                found = self._existing(
                    cur, actor, store_id, entry.kind, entry.source_label_key, entry.source_ref
                )
                if found is not None:
                    return self._receipt(
                        found, kind=entry.kind, store_id=store_id, content_hash=entry.content_hash
                    )
                cur.execute(
                    "SELECT 1 FROM settlement_ledger_entries WHERE tenant_id=%s AND store_id=%s "
                    "AND entry_kind=%s AND source_label_key=%s AND period_start_at < %s "
                    "AND period_end_at > %s LIMIT 1",
                    (
                        actor.tenant_id,
                        store_id,
                        entry.kind.value,
                        entry.source_label_key,
                        entry.period_end_at,
                        entry.period_start_at,
                    ),
                )
                if cur.fetchone() is not None:
                    raise SettlementRejected(SettlementError.PERIOD_OVERLAP)
                cur.execute(
                    "INSERT INTO settlement_ledger_entries(id,tenant_id,store_id,entry_kind,"
                    "source_label,source_label_key,source_ref,currency,amount_minor,content_hash,"
                    "gross_minor,cancel_minor,fee_minor,period_start_at,period_end_at,"
                    "first_business_date,last_business_date,period_aligned,cutoff_hour,"
                    "expected_deposit_on,created_by,created_at) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        entry_id,
                        actor.tenant_id,
                        store_id,
                        entry.kind.value,
                        entry.source_label,
                        entry.source_label_key,
                        entry.source_ref,
                        entry.currency,
                        entry.expected_net_minor,
                        entry.content_hash,
                        entry.gross_minor,
                        entry.cancel_minor,
                        entry.fee_minor,
                        entry.period_start_at,
                        entry.period_end_at,
                        entry.first_business_date,
                        entry.last_business_date,
                        entry.period_aligned,
                        entry.cutoff_hour,
                        entry.expected_deposit_on,
                        actor.actor_id,
                        recorded_at,
                    ),
                )
                return RecordedEntry(
                    entry_id=entry_id,
                    kind=entry.kind,
                    store_id=store_id,
                    source_label=entry.source_label,
                    source_ref=entry.source_ref,
                    created_at=recorded_at,
                )

    def record_deposit(
        self,
        actor: SettlementActor,
        *,
        store_id: str,
        entry: DepositEntry,
        entry_id: str,
        recorded_at: datetime,
    ) -> RecordedEntry:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(actor.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._authorize(cur, actor, store_id, write=True)
                self._lock(cur, actor, store_id, entry.source_label_key)
                found = self._existing(
                    cur, actor, store_id, entry.kind, entry.source_label_key, entry.source_ref
                )
                if found is not None:
                    return self._receipt(
                        found, kind=entry.kind, store_id=store_id, content_hash=entry.content_hash
                    )
                if entry.settles_label_key is not None:
                    cur.execute(
                        "SELECT currency FROM settlement_ledger_entries WHERE tenant_id=%s "
                        "AND store_id=%s AND entry_kind=%s AND source_label_key=%s "
                        "AND source_ref=%s",
                        (
                            actor.tenant_id,
                            store_id,
                            EntryKind.EXPECTED_SETTLEMENT.value,
                            entry.settles_label_key,
                            entry.settles_ref,
                        ),
                    )
                    target = cur.fetchone()
                    if target is not None and target["currency"] != entry.currency:
                        raise SettlementRejected(SettlementError.CURRENCY_MISMATCH)
                cur.execute(
                    "INSERT INTO settlement_ledger_entries(id,tenant_id,store_id,entry_kind,"
                    "source_label,source_label_key,source_ref,currency,amount_minor,content_hash,"
                    "deposited_at,deposited_on,settles_label_key,settles_ref,created_by,"
                    "created_at) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        entry_id,
                        actor.tenant_id,
                        store_id,
                        entry.kind.value,
                        entry.source_label,
                        entry.source_label_key,
                        entry.source_ref,
                        entry.currency,
                        entry.amount_minor,
                        entry.content_hash,
                        entry.deposited_at,
                        entry.deposited_on,
                        entry.settles_label_key,
                        entry.settles_ref,
                        actor.actor_id,
                        recorded_at,
                    ),
                )
                return RecordedEntry(
                    entry_id=entry_id,
                    kind=entry.kind,
                    store_id=store_id,
                    source_label=entry.source_label,
                    source_ref=entry.source_ref,
                    created_at=recorded_at,
                )

    # -- 읽기 ---------------------------------------------------------------------------------

    def read_range(
        self, actor: SettlementActor, *, store_id: str, date_from: date, date_to: date
    ) -> LedgerSlice:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(actor.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._authorize(cur, actor, store_id, write=False)
                cur.execute(
                    f"SELECT {_DEPOSIT_COLUMNS} FROM settlement_ledger_entries "
                    "WHERE tenant_id=%s AND store_id=%s AND entry_kind='deposit' "
                    "AND deposited_on BETWEEN %s AND %s ORDER BY deposited_at, id LIMIT %s",
                    (actor.tenant_id, store_id, date_from, date_to, MAX_ROWS),
                )
                dated = {str(row["id"]): _deposit(row) for row in cur.fetchall()}
                refs = sorted(
                    {
                        (d.settles_label_key, d.settles_ref)
                        for d in dated.values()
                        if d.settles_label_key is not None and d.settles_ref is not None
                    }
                )
                cur.execute(
                    f"SELECT {_EXPECTATION_COLUMNS} FROM settlement_ledger_entries "
                    "WHERE tenant_id=%s AND store_id=%s AND entry_kind='expected_settlement' "
                    "AND ((first_business_date <= %s AND last_business_date >= %s) "
                    "OR (source_label_key, source_ref) IN "
                    "(SELECT * FROM unnest(%s::text[], %s::text[]))) "
                    "ORDER BY first_business_date, source_label_key, source_ref LIMIT %s",
                    (
                        actor.tenant_id,
                        store_id,
                        date_to,
                        date_from,
                        [label for label, _ in refs],
                        [ref for _, ref in refs],
                        MAX_ROWS,
                    ),
                )
                expectations = tuple(_expectation(row) for row in cur.fetchall())
                keys = sorted({(e.source_label_key, e.source_ref) for e in expectations})
                linked: dict[str, StoredDeposit] = {}
                if keys:
                    cur.execute(
                        f"SELECT {_DEPOSIT_COLUMNS} FROM settlement_ledger_entries "
                        "WHERE tenant_id=%s AND store_id=%s AND entry_kind='deposit' "
                        "AND (settles_label_key, settles_ref) IN "
                        "(SELECT * FROM unnest(%s::text[], %s::text[])) "
                        "ORDER BY deposited_at, id LIMIT %s",
                        (
                            actor.tenant_id,
                            store_id,
                            [label for label, _ in keys],
                            [ref for _, ref in keys],
                            MAX_ROWS,
                        ),
                    )
                    linked = {str(row["id"]): _deposit(row) for row in cur.fetchall()}
                merged = {**dated, **linked}
                return LedgerSlice(
                    expectations=expectations,
                    deposits=tuple(sorted(merged.values(), key=lambda d: (d.deposited_at, d.id))),
                )


__all__ = ["READ_ROLES", "WRITE_ROLES", "PostgresSettlementLedgerStore"]
