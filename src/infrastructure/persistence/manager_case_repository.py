"""PostgreSQL/RLS persistence for durable ManagerCase coordination state."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.entities.manager_case import (
    CaseChange,
    CaseEvent,
    CaseFreshness,
    ManagerCase,
    ManagerCaseKind,
    NextUserAction,
)
from src.domain.errors import CrossTenantAccess
from src.domain.interfaces.ports import ActionRiskTier
from src.domain.services.capability_catalog import require_capability
from src.domain.value_objects.approval import ApprovalContract
from src.domain.value_objects.manager import (
    CaseLifecycle,
    CaseOwnerKind,
    CaseSeverity,
    DataSourceMode,
    DeliveryEvidenceLevel,
    EffectCapability,
    NextActionKind,
    UserAttention,
)

ConnFactory = Callable[[], Connection]


class ManagerCaseConflict(RuntimeError):
    """A source replay, event binding, or optimistic version no longer matches."""


_CASE_COLUMNS = (
    "case_id",
    "tenant_id",
    "store_id",
    "kind",
    "feature_id",
    "primary_capability_id",
    "contributing_capability_refs",
    "source_type",
    "source_ref",
    "source_fingerprint",
    "goal_ref",
    "title",
    "severity",
    "user_attention",
    "next_user_action",
    "owner_kind",
    "owner_ref",
    "due_at",
    "next_check_at",
    "confidence",
    "confidence_basis",
    "freshness",
    "delivery_evidence_level",
    "data_source_mode",
    "effect_capability",
    "canonical_refs",
    "run_refs",
    "approval_refs",
    "outbox_refs",
    "receipt_refs",
    "evidence_refs",
    "lifecycle",
    "version",
    "opened_at",
    "updated_at",
    "resolved_at",
)
_INSERT_CASE = (
    f"INSERT INTO manager_cases({','.join(_CASE_COLUMNS)}) VALUES "
    f"({','.join('%s' for _ in _CASE_COLUMNS)}) ON CONFLICT DO NOTHING RETURNING *"
)
_UPDATE_COLUMNS = _CASE_COLUMNS[1:]
_UPDATE_CASE = (
    "UPDATE manager_cases SET "
    + ",".join(f"{column}=%s" for column in _UPDATE_COLUMNS)
    + " WHERE tenant_id=%s AND case_id=%s AND store_id IS NOT DISTINCT FROM %s "
    "AND version=%s RETURNING *"
)
_EVENT_COLUMNS = (
    "event_id",
    "tenant_id",
    "store_id",
    "case_id",
    "event_type",
    "actor_type",
    "actor_ref",
    "source_type",
    "source_ref",
    "occurred_at",
    "ingested_at",
    "idempotency_key",
    "payload_ref",
    "payload_hash",
    "evidence_refs",
    "runtime_identity_ref",
    "policy_snapshot_ref",
    "redaction_profile",
)
_INSERT_EVENT = (
    f"INSERT INTO manager_case_events({','.join(_EVENT_COLUMNS)}) VALUES "
    f"({','.join('%s' for _ in _EVENT_COLUMNS)}) "
    "ON CONFLICT DO NOTHING RETURNING event_id"
)


def _action_json(action: NextUserAction | None) -> Jsonb | None:
    if action is None:
        return None
    return Jsonb(
        {
            "kind": action.kind.value,
            "label": action.label,
            "choices": list(action.choices),
            "required_role": action.required_role,
            "risk_tier": action.risk_tier.value,
            "approval_contract": action.approval_contract.value,
            "preview_hash": action.preview_hash,
            "expires_at": action.expires_at.isoformat() if action.expires_at else None,
            "inaction_behavior": action.inaction_behavior,
        }
    )


def _freshness_json(freshness: CaseFreshness) -> Jsonb:
    return Jsonb(
        {
            "observed_at": freshness.observed_at.isoformat(),
            "source_watermark": freshness.source_watermark,
            "stale_after": freshness.stale_after.isoformat(),
            "stale_reason": freshness.stale_reason,
        }
    )


def _case_values(case: ManagerCase) -> dict[str, Any]:
    return {
        "case_id": case.case_id,
        "tenant_id": case.tenant_id,
        "store_id": case.store_id,
        "kind": case.kind.value,
        "feature_id": case.feature_id,
        "primary_capability_id": case.primary_capability_id,
        "contributing_capability_refs": list(case.contributing_capability_refs),
        "source_type": case.source_type,
        "source_ref": case.source_ref,
        "source_fingerprint": case.source_fingerprint,
        "goal_ref": case.goal_ref,
        "title": case.title,
        "severity": case.severity.value,
        "user_attention": case.user_attention.value,
        "next_user_action": _action_json(case.next_user_action),
        "owner_kind": case.owner_kind.value,
        "owner_ref": case.owner_ref,
        "due_at": case.due_at,
        "next_check_at": case.next_check_at,
        "confidence": case.confidence,
        "confidence_basis": case.confidence_basis,
        "freshness": _freshness_json(case.freshness),
        "delivery_evidence_level": case.delivery_evidence_level.value,
        "data_source_mode": case.data_source_mode.value,
        "effect_capability": case.effect_capability.value,
        "canonical_refs": list(case.canonical_refs),
        "run_refs": list(case.run_refs),
        "approval_refs": list(case.approval_refs),
        "outbox_refs": list(case.outbox_refs),
        "receipt_refs": list(case.receipt_refs),
        "evidence_refs": list(case.evidence_refs),
        "lifecycle": case.lifecycle.value,
        "version": case.version,
        "opened_at": case.opened_at,
        "updated_at": case.updated_at,
        "resolved_at": case.resolved_at,
    }


def _event_values(event: CaseEvent) -> tuple[Any, ...]:
    values = {
        "event_id": event.event_id,
        "tenant_id": event.tenant_id,
        "store_id": event.store_id,
        "case_id": event.case_id,
        "event_type": event.event_type,
        "actor_type": event.actor_type,
        "actor_ref": event.actor_ref,
        "source_type": event.source_type,
        "source_ref": event.source_ref,
        "occurred_at": event.occurred_at,
        "ingested_at": event.ingested_at,
        "idempotency_key": event.idempotency_key,
        "payload_ref": event.payload_ref,
        "payload_hash": event.payload_hash,
        "evidence_refs": list(event.evidence_refs),
        "runtime_identity_ref": event.runtime_identity_ref,
        "policy_snapshot_ref": event.policy_snapshot_ref,
        "redaction_profile": event.redaction_profile,
    }
    return tuple(values[column] for column in _EVENT_COLUMNS)


def _parse_datetime(value: str | datetime | None) -> datetime | None:
    if value is None or isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value)


def _decode_action(raw: Any) -> NextUserAction | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ManagerCaseConflict("stored next_user_action is not an object")
    return NextUserAction(
        kind=NextActionKind(raw["kind"]),
        label=raw["label"],
        choices=tuple(raw["choices"]),
        required_role=raw["required_role"],
        risk_tier=ActionRiskTier(raw["risk_tier"]),
        approval_contract=ApprovalContract(raw["approval_contract"]),
        preview_hash=raw.get("preview_hash"),
        expires_at=_parse_datetime(raw.get("expires_at")),
        inaction_behavior=raw["inaction_behavior"],
    )


def _decode_freshness(raw: Any) -> CaseFreshness:
    if not isinstance(raw, dict):
        raise ManagerCaseConflict("stored freshness is not an object")
    observed_at = _parse_datetime(raw.get("observed_at"))
    stale_after = _parse_datetime(raw.get("stale_after"))
    if observed_at is None or stale_after is None:
        raise ManagerCaseConflict("stored freshness timestamps are missing")
    return CaseFreshness(
        observed_at=observed_at,
        source_watermark=raw["source_watermark"],
        stale_after=stale_after,
        stale_reason=raw.get("stale_reason"),
    )


def _decode_case(row: dict[str, Any]) -> ManagerCase:
    return ManagerCase(
        case_id=str(row["case_id"]),
        tenant_id=str(row["tenant_id"]),
        store_id=str(row["store_id"]) if row["store_id"] is not None else None,
        kind=ManagerCaseKind(row["kind"]),
        feature_id=row["feature_id"],
        primary_capability_id=row["primary_capability_id"],
        contributing_capability_refs=tuple(row["contributing_capability_refs"]),
        source_type=row["source_type"],
        source_ref=row["source_ref"],
        source_fingerprint=row["source_fingerprint"],
        goal_ref=row["goal_ref"],
        title=row["title"],
        severity=CaseSeverity(row["severity"]),
        user_attention=UserAttention(row["user_attention"]),
        next_user_action=_decode_action(row["next_user_action"]),
        owner_kind=CaseOwnerKind(row["owner_kind"]),
        owner_ref=row["owner_ref"],
        due_at=row["due_at"],
        next_check_at=row["next_check_at"],
        confidence=float(row["confidence"]),
        confidence_basis=row["confidence_basis"],
        freshness=_decode_freshness(row["freshness"]),
        delivery_evidence_level=DeliveryEvidenceLevel(row["delivery_evidence_level"]),
        data_source_mode=DataSourceMode(row["data_source_mode"]),
        effect_capability=EffectCapability(row["effect_capability"]),
        canonical_refs=tuple(row["canonical_refs"]),
        run_refs=tuple(row["run_refs"]),
        approval_refs=tuple(row["approval_refs"]),
        outbox_refs=tuple(row["outbox_refs"]),
        receipt_refs=tuple(row["receipt_refs"]),
        evidence_refs=tuple(row["evidence_refs"]),
        lifecycle=CaseLifecycle(row["lifecycle"]),
        version=row["version"],
        opened_at=row["opened_at"],
        updated_at=row["updated_at"],
        resolved_at=row["resolved_at"],
    )


def _decode_event(row: dict[str, Any]) -> CaseEvent:
    return CaseEvent(
        event_id=str(row["event_id"]),
        case_id=str(row["case_id"]),
        tenant_id=str(row["tenant_id"]),
        store_id=str(row["store_id"]) if row["store_id"] is not None else None,
        event_type=row["event_type"],
        actor_type=row["actor_type"],
        actor_ref=row["actor_ref"],
        source_type=row["source_type"],
        source_ref=row["source_ref"],
        occurred_at=row["occurred_at"],
        ingested_at=row["ingested_at"],
        idempotency_key=row["idempotency_key"],
        payload_ref=row["payload_ref"],
        payload_hash=row["payload_hash"],
        evidence_refs=tuple(row["evidence_refs"]),
        runtime_identity_ref=row["runtime_identity_ref"],
        policy_snapshot_ref=row["policy_snapshot_ref"],
        redaction_profile=row["redaction_profile"],
    )


def _validate_catalog(case: ManagerCase) -> None:
    primary = require_capability(case.primary_capability_id)
    if case.feature_id not in primary.feature_ids:
        raise ManagerCaseConflict("primary capability does not own feature")
    for ref in case.contributing_capability_refs:
        require_capability(ref.partition(":")[0])


def _validate_scope(case: ManagerCase, scope: Any, store_id: str | None) -> None:
    if case.tenant_id != str(scope.tenant_id) or case.store_id != store_id:
        raise CrossTenantAccess("manager case tenant/store scope mismatch")
    _validate_catalog(case)


def _dedupe_binding_matches(existing: ManagerCase, attempted: ManagerCase) -> bool:
    return all(
        (
            existing.store_id == attempted.store_id,
            existing.kind is attempted.kind,
            existing.feature_id == attempted.feature_id,
            existing.primary_capability_id == attempted.primary_capability_id,
            existing.source_type == attempted.source_type,
            existing.source_ref == attempted.source_ref,
            existing.source_fingerprint == attempted.source_fingerprint,
            existing.effect_capability is attempted.effect_capability,
        )
    )


def _links(case: ManagerCase) -> tuple[tuple[str, str], ...]:
    pairs: list[tuple[str, str]] = []
    for kind, refs in (
        ("capability", case.contributing_capability_refs),
        ("domain", case.canonical_refs),
        ("run", case.run_refs),
        ("approval", case.approval_refs),
        ("outbox", case.outbox_refs),
        ("receipt", case.receipt_refs),
        ("evidence", case.evidence_refs),
    ):
        pairs.extend((kind, ref) for ref in refs)
    return tuple(pairs)


class PostgresManagerCaseRepository:
    """Atomic snapshot/event repository with explicit tenant and store scope."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def create(self, change: CaseChange, scope: Any, *, store_id: str | None) -> ManagerCase:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                return self.create_in_transaction(cur, change, scope, store_id=store_id)

    def create_in_transaction(
        self, cur: Any, change: CaseChange, scope: Any, *, store_id: str | None
    ) -> ManagerCase:
        """Create/replay snapshot, event and links while the caller retains its locks."""
        _validate_scope(change.case, scope, store_id)
        values = _case_values(change.case)
        cur.execute(_INSERT_CASE, tuple(values[column] for column in _CASE_COLUMNS))
        inserted = cur.fetchone()
        if inserted is not None:
            self._insert_event(cur, change.event)
            self._insert_links(cur, change.case)
            return _decode_case(inserted)

        cur.execute(
            "SELECT * FROM manager_cases WHERE tenant_id=%s "
            "AND source_fingerprint=%s AND lifecycle NOT IN ('resolved','cancelled')",
            (scope.tenant_id, change.case.source_fingerprint),
        )
        existing = cur.fetchone()
        if existing is None:
            cur.execute(
                "SELECT * FROM manager_cases WHERE tenant_id=%s AND case_id=%s",
                (scope.tenant_id, change.case.case_id),
            )
            existing = cur.fetchone()
        if existing is None:
            raise ManagerCaseConflict("manager case insert conflicted without a replay row")
        decoded = _decode_case(existing)
        if not _dedupe_binding_matches(decoded, change.case):
            raise ManagerCaseConflict("source fingerprint replay changed its binding")
        return decoded

    def load(
        self,
        case_id: str,
        scope: Any,
        *,
        store_id: str | None,
    ) -> ManagerCase:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                row = self._select_case(cur, case_id, scope.tenant_id, store_id)
        if row is None:
            raise KeyError(case_id)
        case = _decode_case(row)
        _validate_scope(case, scope, store_id)
        return case

    def list_accessible(
        self,
        scope: Any,
        *,
        store_ids: tuple[str, ...],
        include_tenant_wide: bool,
        feature_id: str | None = None,
        lifecycle: CaseLifecycle | None = None,
        limit: int = 100,
    ) -> tuple[ManagerCase, ...]:
        """List only cases inside a membership-derived store scope."""

        if not 1 <= limit <= 200:
            raise ValueError("manager case limit must be between 1 and 200")
        clauses = [
            "tenant_id=%s",
            "(store_id=ANY(%s::uuid[]) OR (%s AND store_id IS NULL))",
        ]
        params: list[Any] = [scope.tenant_id, list(store_ids), include_tenant_wide]
        if feature_id is not None:
            clauses.append("feature_id=%s")
            params.append(feature_id)
        if lifecycle is not None:
            clauses.append("lifecycle=%s")
            params.append(lifecycle.value)
        params.append(limit)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM manager_cases WHERE "
                    + " AND ".join(clauses)
                    + " ORDER BY updated_at DESC,case_id DESC LIMIT %s",
                    params,
                )
                rows = cur.fetchall()
        return tuple(_decode_case(row) for row in rows)

    def count_auto_closed(
        self,
        scope: Any,
        *,
        store_ids: tuple[str, ...],
        include_tenant_wide: bool,
        resolved_from: datetime,
        resolved_until: datetime,
    ) -> int:
        """*"사람 판단 없이 시스템이 끝낸 일"* 의 개수 (PLAN_53 Phase 2).

        🔒 **`list_accessible` 를 재사용하지 않는 것이 이 메서드의 요점이다.** 그쪽은
           `ORDER BY updated_at DESC LIMIT 200` 이라, 그 위에서 세면 사건이 200건을 넘는
           순간 **조용히 잘린다.** 잘린 집계는 그냥 작은 숫자라서 실패로 보이지 않고,
           스위트는 영원히 조용하다. 그래서 `COUNT(*)` 를 따로 돌린다.
           `test_briefing_auto_closed_pg.py` 가 250건을 심어 이것을 실증한다.

        🔒 **기간 인자에 기본값을 두지 않는다.** 기본값을 두면 호출자가 안 넘겼을 때
           그것이 "미설정" 이 아니라 **동작**이 된다 — 조용히 엉뚱한 창을 세게 된다.

        ⚠️ `WHERE` 절은 도메인 `is_auto_closed` 를 그대로 옮긴 것이다. 정의의 정본은
           **도메인 쪽**이고, 통합 테스트가 둘의 일치를 실 DB 로 고정한다.
        """
        clauses = [
            "tenant_id=%s",
            "(store_id=ANY(%s::uuid[]) OR (%s AND store_id IS NULL))",
            # ── 도메인 `is_auto_closed` 의 4개 조건 ──────────────────────────
            "lifecycle='resolved'",
            "cardinality(approval_refs)=0",
            "user_attention='none'",
            "next_user_action IS NULL",
            # ── "오늘" 반열린 구간: 자정 종결이 두 날에 겹쳐 세어지지 않는다 ──
            "resolved_at >= %s",
            "resolved_at < %s",
        ]
        params: list[Any] = [
            scope.tenant_id,
            list(store_ids),
            include_tenant_wide,
            resolved_from,
            resolved_until,
        ]
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT count(*) FROM manager_cases WHERE " + " AND ".join(clauses),
                    params,
                )
                row = cur.fetchone()
        return int(row[0]) if row else 0

    def load_accessible(
        self,
        case_id: str,
        scope: Any,
        *,
        store_ids: tuple[str, ...],
        include_tenant_wide: bool,
    ) -> ManagerCase:
        """Resolve a case id without accepting caller-owned tenant/store scope."""

        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM manager_cases WHERE tenant_id=%s AND case_id=%s "
                    "AND (store_id=ANY(%s::uuid[]) OR (%s AND store_id IS NULL))",
                    (scope.tenant_id, case_id, list(store_ids), include_tenant_wide),
                )
                row = cur.fetchone()
        if row is None:
            raise KeyError(case_id)
        return _decode_case(row)

    def compare_and_set(
        self,
        change: CaseChange,
        expected_version: int,
        scope: Any,
        *,
        store_id: str | None,
        before: Callable[[Any, ManagerCase], object] | None = None,
        then: Callable[[Any, ManagerCase], object] | None = None,
    ) -> ManagerCase:
        """`then` 은 같은 트랜잭션에서 갱신된 업무로 실행된다. 실패하면 업무 변경도 되돌린다."""

        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                if before is not None:
                    current = self.lock_in_transaction(
                        cur, change.case.case_id, scope, store_id=store_id
                    )
                    # Historical exact event replay retains its original semantics.
                    # Only a new command evaluates the live action proposal fence.
                    if current.version == expected_version:
                        before(cur, current)
                updated = self.compare_and_set_in_transaction(
                    cur,
                    change,
                    expected_version,
                    scope,
                    store_id=store_id,
                )
                if then is not None:
                    then(cur, updated)
                return updated

    def lock_in_transaction(
        self,
        cur: Any,
        case_id: str,
        scope: Any,
        *,
        store_id: str | None,
    ) -> ManagerCase:
        cur.execute(
            "SELECT * FROM manager_cases WHERE tenant_id=%s AND case_id=%s "
            "AND store_id IS NOT DISTINCT FROM %s FOR UPDATE",
            (scope.tenant_id, case_id, store_id),
        )
        row = cur.fetchone()
        if row is None:
            raise KeyError(case_id)
        case = _decode_case(row)
        _validate_scope(case, scope, store_id)
        return case

    def compare_and_set_in_transaction(
        self,
        cur: Any,
        change: CaseChange,
        expected_version: int,
        scope: Any,
        *,
        store_id: str | None,
    ) -> ManagerCase:
        """Apply snapshot, append-only event, and links in the caller's transaction."""

        _validate_scope(change.case, scope, store_id)
        if expected_version < 1 or change.case.version != expected_version + 1:
            raise ManagerCaseConflict("next case version must equal expected_version + 1")
        values = _case_values(change.case)
        params = tuple(values[column] for column in _UPDATE_COLUMNS) + (
            scope.tenant_id,
            change.case.case_id,
            store_id,
            expected_version,
        )
        cur.execute(_UPDATE_CASE, params)
        updated = cur.fetchone()
        if updated is None:
            if self._event_was_applied(cur, change.event):
                replay = self._select_case(
                    cur,
                    change.case.case_id,
                    scope.tenant_id,
                    store_id,
                )
                if replay is not None:
                    return _decode_case(replay)
            raise ManagerCaseConflict("manager case version/store conflict")
        self._insert_event(cur, change.event)
        self._insert_links(cur, change.case)
        return _decode_case(updated)

    def list_events(
        self,
        case_id: str,
        scope: Any,
        *,
        store_id: str | None,
    ) -> tuple[CaseEvent, ...]:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                if self._select_case(cur, case_id, scope.tenant_id, store_id) is None:
                    raise KeyError(case_id)
                cur.execute(
                    "SELECT * FROM manager_case_events WHERE tenant_id=%s AND case_id=%s "
                    "AND store_id IS NOT DISTINCT FROM %s ORDER BY occurred_at,event_id",
                    (scope.tenant_id, case_id, store_id),
                )
                rows = cur.fetchall()
        return tuple(_decode_event(row) for row in rows)

    def page_events(
        self,
        case_id: str,
        scope: Any,
        *,
        store_id: str | None,
        after_event_id: str | None = None,
        limit: int = 50,
    ) -> tuple[tuple[CaseEvent, ...], str | None]:
        """Return a stable occurred-at/event-id page and an opaque next cursor."""

        if not 1 <= limit <= 100:
            raise ValueError("manager case event limit must be between 1 and 100")
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                if self._select_case(cur, case_id, scope.tenant_id, store_id) is None:
                    raise KeyError(case_id)
                params: list[Any] = [scope.tenant_id, case_id, store_id]
                cursor_clause = ""
                if after_event_id is not None:
                    cur.execute(
                        "SELECT occurred_at,event_id FROM manager_case_events "
                        "WHERE tenant_id=%s AND case_id=%s "
                        "AND store_id IS NOT DISTINCT FROM %s AND event_id=%s",
                        (scope.tenant_id, case_id, store_id, after_event_id),
                    )
                    cursor = cur.fetchone()
                    if cursor is None:
                        raise ManagerCaseConflict("event cursor does not belong to case")
                    cursor_clause = " AND (occurred_at,event_id)>(%s,%s)"
                    params.extend((cursor["occurred_at"], cursor["event_id"]))
                params.append(limit + 1)
                cur.execute(
                    "SELECT * FROM manager_case_events WHERE tenant_id=%s AND case_id=%s "
                    "AND store_id IS NOT DISTINCT FROM %s"
                    + cursor_clause
                    + " ORDER BY occurred_at,event_id LIMIT %s",
                    params,
                )
                rows = cur.fetchall()
        page = tuple(_decode_event(row) for row in rows[:limit])
        next_cursor = page[-1].event_id if len(rows) > limit and page else None
        return page, next_cursor

    @staticmethod
    def _select_case(
        cur: Any,
        case_id: str,
        tenant_id: str,
        store_id: str | None,
    ) -> dict[str, Any] | None:
        cur.execute(
            "SELECT * FROM manager_cases WHERE tenant_id=%s AND case_id=%s "
            "AND store_id IS NOT DISTINCT FROM %s",
            (tenant_id, case_id, store_id),
        )
        return cur.fetchone()

    @staticmethod
    def _insert_event(cur: Any, event: CaseEvent) -> None:
        cur.execute(_INSERT_EVENT, _event_values(event))
        if cur.fetchone() is not None:
            return
        if not PostgresManagerCaseRepository._event_was_applied(cur, event):
            raise ManagerCaseConflict("event idempotency key was rebound")

    @staticmethod
    def _event_was_applied(cur: Any, event: CaseEvent) -> bool:
        cur.execute(
            "SELECT event_id,case_id,payload_hash,idempotency_key "
            "FROM manager_case_events WHERE tenant_id=%s "
            "AND (event_id=%s OR idempotency_key=%s)",
            (event.tenant_id, event.event_id, event.idempotency_key),
        )
        rows = cur.fetchall()
        return len(rows) == 1 and all(
            (
                str(rows[0]["event_id"]) == event.event_id,
                str(rows[0]["case_id"]) == event.case_id,
                rows[0]["payload_hash"] == event.payload_hash,
                rows[0]["idempotency_key"] == event.idempotency_key,
            )
        )

    @staticmethod
    def _insert_links(cur: Any, case: ManagerCase) -> None:
        pairs = _links(case)
        if not pairs:
            return
        cur.executemany(
            "INSERT INTO manager_case_links(tenant_id,store_id,case_id,ref_kind,ref_id) "
            "VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            ((case.tenant_id, case.store_id, case.case_id, kind, ref) for kind, ref in pairs),
        )


__all__ = ["ManagerCaseConflict", "PostgresManagerCaseRepository"]
