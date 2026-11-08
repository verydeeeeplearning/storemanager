"""P71-F024 `SettlementLedgerStore`의 PostgreSQL 구현.

모든 메서드는 한 트랜잭션 안에서 테넌트 범위(RLS GUC)를 적용하고, 같은 트랜잭션에서 역할,
매장 범위, 유료 기능(F05)을 확인한다. 읽기와 쓰기의 역할 집합은 마진 API와 같다.

쓰기는 같은 매장을 어드바이저리 락으로 직렬화한다. 그래서 같은 입금 행을 동시에
두 번 받아도 한 줄만 생기고, 같은 원천의 정산 기간이 겹치는지 확인하는 동안 다른 정산 행이
끼어들지 못한다. 날짜 계산은 하지 않는다. 영업일과 입금일은 도메인이 계산해 넘긴다.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import asdict
from datetime import date, datetime
from typing import Any

from psycopg import Connection, sql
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
    StoredCorrection,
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
# shortcut: 조회별 2,000행을 넘으면 거절하며, 큰 원장을 지원할 때 페이지 조회로 확장한다.
MAX_ROWS = 2000
_ACTIVE = (
    " AND NOT is_void AND NOT EXISTS (SELECT 1 FROM settlement_ledger_entries successor "
    "WHERE successor.replaces_entry_id=settlement_ledger_entries.id) "
)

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


def _complete_rows(cur: Any) -> list[Mapping[str, Any]]:
    rows = cur.fetchall()
    if len(rows) > MAX_ROWS:
        raise SettlementRejected(SettlementError.READ_LIMIT_EXCEEDED)
    return rows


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
                    "AND source_label_key=%s AND source_ref=%s AND replaces_entry_id IS NULL), "
                    "business_day_cutoff_hour) AS hour "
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
                self._lock(cur, actor, store_id)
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
    def _lock(cur: Any, actor: SettlementActor, store_id: str) -> None:
        cur.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
            (f"settlement-ledger:{actor.tenant_id}:{store_id}",),
        )

    @staticmethod
    def _existing(
        cur: Any, actor: SettlementActor, store_id: str, kind: EntryKind, label_key: str, ref: str
    ) -> Mapping[str, Any] | None:
        cur.execute(
            "SELECT id::text AS id, content_hash, source_label, source_ref, created_at "
            "FROM settlement_ledger_entries WHERE tenant_id=%s AND store_id=%s AND entry_kind=%s "
            "AND source_label_key=%s AND source_ref=%s AND replaces_entry_id IS NULL",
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

    @staticmethod
    def _values(entry: ExpectedSettlementEntry | DepositEntry) -> dict[str, Any]:
        values = asdict(entry)
        values["entry_kind"] = values.pop("kind").value
        if isinstance(entry, ExpectedSettlementEntry):
            values["amount_minor"] = values.pop("expected_net_minor")
        else:
            values.pop("settles_label")
        return values

    @staticmethod
    def _insert(cur: Any, values: Mapping[str, Any]) -> RecordedEntry:
        # 열 이름은 내부 값 객체나 DB 원본에서만 얻고 식별자로 인용한다.
        cur.execute(
            sql.SQL("INSERT INTO settlement_ledger_entries ({}) VALUES ({})").format(
                sql.SQL(",").join(map(sql.Identifier, values)),
                sql.SQL(",").join(sql.Placeholder() for _ in values),
            ),
            tuple(values.values()),
        )
        return RecordedEntry(
            entry_id=str(values["id"]),
            kind=EntryKind(values["entry_kind"]),
            store_id=str(values["store_id"]),
            source_label=values["source_label"],
            source_ref=values["source_ref"],
            created_at=values["created_at"],
        )

    @staticmethod
    def _validate_effective(cur: Any, values: Mapping[str, Any]) -> None:
        tenant, store = values["tenant_id"], values["store_id"]
        target = values.get("replaces_entry_id")
        if values["entry_kind"] == EntryKind.EXPECTED_SETTLEMENT.value:
            cur.execute(
                "SELECT 1 FROM settlement_ledger_entries WHERE tenant_id=%s AND store_id=%s "
                "AND entry_kind='expected_settlement' AND source_label_key=%s "
                "AND period_start_at < %s AND period_end_at > %s AND id IS DISTINCT FROM %s "
                + _ACTIVE
                + "LIMIT 1",
                (
                    tenant,
                    store,
                    values["source_label_key"],
                    values["period_end_at"],
                    values["period_start_at"],
                    target,
                ),
            )
            if cur.fetchone() is not None:
                raise SettlementRejected(SettlementError.PERIOD_OVERLAP)
        elif values.get("settles_label_key") is not None:
            cur.execute(
                "SELECT currency FROM settlement_ledger_entries WHERE tenant_id=%s "
                "AND store_id=%s AND entry_kind='expected_settlement' "
                "AND source_label_key=%s AND source_ref=%s " + _ACTIVE,
                (tenant, store, values["settles_label_key"], values["settles_ref"]),
            )
            target_row = cur.fetchone()
            if target_row is not None and target_row["currency"] != values["currency"]:
                raise SettlementRejected(SettlementError.CURRENCY_MISMATCH)

    def _record(
        self,
        actor: SettlementActor,
        *,
        store_id: str,
        entry: ExpectedSettlementEntry | DepositEntry,
        entry_id: str,
        recorded_at: datetime,
    ) -> RecordedEntry:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(actor.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._authorize(cur, actor, store_id, write=True)
                self._lock(cur, actor, store_id)
                found = self._existing(
                    cur, actor, store_id, entry.kind, entry.source_label_key, entry.source_ref
                )
                if found is not None:
                    return self._receipt(
                        found, kind=entry.kind, store_id=store_id, content_hash=entry.content_hash
                    )
                values = self._values(entry) | {
                    "id": entry_id,
                    "tenant_id": actor.tenant_id,
                    "store_id": store_id,
                    "created_by": actor.actor_id,
                    "created_at": recorded_at,
                }
                self._validate_effective(cur, values)
                return self._insert(cur, values)

    def record_expected(
        self,
        actor: SettlementActor,
        *,
        store_id: str,
        entry: ExpectedSettlementEntry,
        entry_id: str,
        recorded_at: datetime,
    ) -> RecordedEntry:
        return self._record(
            actor, store_id=store_id, entry=entry, entry_id=entry_id, recorded_at=recorded_at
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
        return self._record(
            actor, store_id=store_id, entry=entry, entry_id=entry_id, recorded_at=recorded_at
        )

    def correct_entry(
        self,
        actor: SettlementActor,
        *,
        store_id: str,
        target_entry_id: str,
        reason: str,
        replacement: ExpectedSettlementEntry | DepositEntry | None,
        entry_id: str,
        recorded_at: datetime,
    ) -> RecordedEntry:
        digest = hashlib.sha256(
            json.dumps(
                [target_entry_id, reason, replacement.content_hash if replacement else None],
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
        with self._connect() as conn, conn.transaction():
            GucTenantScope(actor.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._authorize(cur, actor, store_id, write=True)
                self._lock(cur, actor, store_id)
                cur.execute(
                    "SELECT * FROM settlement_ledger_entries "
                    "WHERE tenant_id=%s AND store_id=%s AND id=%s",
                    (actor.tenant_id, store_id, target_entry_id),
                )
                target = cur.fetchone()
                if target is None:
                    raise PermissionDenied("settlement correction target is unavailable")
                if target["is_void"]:
                    raise SettlementEntryConflict()
                cur.execute(
                    "SELECT * FROM settlement_ledger_entries WHERE replaces_entry_id=%s",
                    (target_entry_id,),
                )
                found = cur.fetchone()
                if found is not None:
                    return self._receipt(
                        found,
                        kind=EntryKind(found["entry_kind"]),
                        store_id=store_id,
                        content_hash=digest,
                    )
                values = dict(target) if replacement is None else self._values(replacement)
                for key in (
                    "entry_kind",
                    "source_label_key",
                    "source_ref",
                    "currency",
                    "cutoff_hour",
                ):
                    if values.get(key) != target.get(key):
                        raise SettlementRejected(SettlementError.INVALID_CORRECTION)
                values.update(
                    id=entry_id,
                    tenant_id=actor.tenant_id,
                    store_id=store_id,
                    replaces_entry_id=target_entry_id,
                    correction_reason=reason,
                    is_void=replacement is None,
                    content_hash=digest,
                    created_by=actor.actor_id,
                    created_at=recorded_at,
                )
                if replacement is not None:
                    self._validate_effective(cur, values)
                return self._insert(cur, values)

    # -- 읽기 ---------------------------------------------------------------------------------

    def read_range(
        self, actor: SettlementActor, *, store_id: str, date_from: date, date_to: date
    ) -> LedgerSlice:
        with self._connect() as conn, conn.transaction():
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            GucTenantScope(actor.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._authorize(cur, actor, store_id, write=False)
                cur.execute(
                    f"SELECT {_DEPOSIT_COLUMNS} FROM settlement_ledger_entries "
                    "WHERE tenant_id=%s AND store_id=%s AND entry_kind='deposit' "
                    + _ACTIVE
                    + "AND deposited_on BETWEEN %s AND %s ORDER BY deposited_at, id LIMIT %s",
                    (actor.tenant_id, store_id, date_from, date_to, MAX_ROWS + 1),
                )
                dated = {str(row["id"]): _deposit(row) for row in _complete_rows(cur)}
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
                    + _ACTIVE
                    + "AND ((first_business_date <= %s AND last_business_date >= %s) "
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
                        MAX_ROWS + 1,
                    ),
                )
                expectations = tuple(_expectation(row) for row in _complete_rows(cur))
                keys = sorted({(e.source_label_key, e.source_ref) for e in expectations})
                linked: dict[str, StoredDeposit] = {}
                if keys:
                    cur.execute(
                        f"SELECT {_DEPOSIT_COLUMNS} FROM settlement_ledger_entries "
                        "WHERE tenant_id=%s AND store_id=%s AND entry_kind='deposit' "
                        + _ACTIVE
                        + "AND (settles_label_key, settles_ref) IN "
                        "(SELECT * FROM unnest(%s::text[], %s::text[])) "
                        "ORDER BY deposited_at, id LIMIT %s",
                        (
                            actor.tenant_id,
                            store_id,
                            [label for label, _ in keys],
                            [ref for _, ref in keys],
                            MAX_ROWS + 1,
                        ),
                    )
                    linked = {str(row["id"]): _deposit(row) for row in _complete_rows(cur)}
                merged = {**dated, **linked}
                cur.execute(
                    "SELECT c.id::text AS entry_id, c.replaces_entry_id::text, c.entry_kind, "
                    "c.source_label, c.source_ref, c.currency, c.amount_minor, "
                    "p.amount_minor AS previous_amount_minor, c.correction_reason AS reason, "
                    "c.is_void, c.created_by, c.created_at FROM settlement_ledger_entries c "
                    "JOIN settlement_ledger_entries p ON p.id=c.replaces_entry_id "
                    "WHERE c.tenant_id=%s AND c.store_id=%s AND ("
                    "c.deposited_on BETWEEN %s AND %s OR p.deposited_on BETWEEN %s AND %s "
                    "OR (c.first_business_date <= %s AND c.last_business_date >= %s) "
                    "OR (p.first_business_date <= %s AND p.last_business_date >= %s) "
                    "OR (c.settles_label_key,c.settles_ref) IN "
                    "(SELECT * FROM unnest(%s::text[],%s::text[]))) "
                    "ORDER BY c.created_at,c.id LIMIT %s",
                    (
                        actor.tenant_id,
                        store_id,
                        date_from,
                        date_to,
                        date_from,
                        date_to,
                        date_to,
                        date_from,
                        date_to,
                        date_from,
                        [label for label, _ in keys],
                        [ref for _, ref in keys],
                        MAX_ROWS + 1,
                    ),
                )
                corrections = tuple(StoredCorrection(**row) for row in _complete_rows(cur))
                return LedgerSlice(
                    corrections=corrections,
                    expectations=expectations,
                    deposits=tuple(sorted(merged.values(), key=lambda d: (d.deposited_at, d.id))),
                )


__all__ = ["READ_ROLES", "WRITE_ROLES", "PostgresSettlementLedgerStore"]
