"""Tenant-scoped PostgreSQL repository for PLAN_42 customer cases."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from psycopg import Connection
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row

from src.domain.entities.customer_case import (
    CustomerCase,
    CustomerCaseSensitivity,
    CustomerCaseState,
    CustomerCaseType,
    CustomerInteraction,
    CustomerResolution,
    CustomerResolutionCode,
    InteractionDirection,
    ManualPublishAttestation,
    ManualResponseKind,
    ProviderPublishReceipt,
    ProviderReceiptState,
    ResponseDraftVersion,
)
from src.domain.errors import CrossTenantAccess
from src.domain.value_objects.manager import CaseOwnerKind, CaseSeverity

ConnFactory = Callable[[], Connection]


class CustomerCaseConflict(RuntimeError):
    """The expected version, exact external id, or append-only history conflicted."""


_CASE_COLUMNS = (
    "case_id",
    "tenant_id",
    "store_id",
    "case_type",
    "customer_subject_ref",
    "order_or_reservation_refs",
    "source_refs",
    "channel_refs",
    "severity",
    "sensitivity",
    "sla_due_at",
    "state",
    "owner_kind",
    "owner_ref",
    "reopen_signal_refs",
    "connector_ref",
    "feature_id",
    "capability_id",
    "version",
    "opened_at",
    "updated_at",
)
_INSERT_CASE = (
    f"INSERT INTO customer_cases({','.join(_CASE_COLUMNS)}) VALUES "
    f"({','.join('%s' for _ in _CASE_COLUMNS)})"
)
_MUTABLE_COLUMNS = (
    "customer_subject_ref",
    "order_or_reservation_refs",
    "source_refs",
    "channel_refs",
    "severity",
    "sensitivity",
    "sla_due_at",
    "state",
    "owner_kind",
    "owner_ref",
    "reopen_signal_refs",
    "version",
    "updated_at",
)
_UPDATE_CASE = (
    "UPDATE customer_cases SET "
    + ",".join(f"{column}=%s" for column in _MUTABLE_COLUMNS)
    + " WHERE tenant_id=%s AND store_id=%s AND case_id=%s AND version=%s RETURNING case_id"
)


def _case_values(case: CustomerCase) -> dict[str, Any]:
    return {
        "case_id": case.case_id,
        "tenant_id": case.tenant_id,
        "store_id": case.store_id,
        "case_type": case.case_type.value,
        "customer_subject_ref": case.customer_subject_ref,
        "order_or_reservation_refs": list(case.order_or_reservation_refs),
        "source_refs": list(case.source_refs),
        "channel_refs": list(case.channel_refs),
        "severity": case.severity.value,
        "sensitivity": case.sensitivity.value,
        "sla_due_at": case.sla_due_at,
        "state": case.state.value,
        "owner_kind": case.owner_kind.value,
        "owner_ref": case.owner_ref,
        "reopen_signal_refs": list(case.reopen_signal_refs),
        "connector_ref": case.connector_ref,
        "feature_id": case.feature_id,
        "capability_id": case.capability_id,
        "version": case.version,
        "opened_at": case.opened_at,
        "updated_at": case.updated_at,
    }


def _interaction_values(case: CustomerCase, item: CustomerInteraction) -> tuple[Any, ...]:
    return (
        case.tenant_id,
        case.store_id,
        case.case_id,
        item.interaction_ref,
        item.direction.value,
        item.channel,
        item.occurred_at,
        item.redacted_body_ref,
        item.source_ref,
        item.external_message_id,
        item.manual_attestation_ref,
    )


def _draft_values(case: CustomerCase, item: ResponseDraftVersion) -> tuple[Any, ...]:
    return (
        case.tenant_id,
        case.store_id,
        case.case_id,
        item.draft_ref,
        item.version,
        item.channel,
        item.brand_voice_version,
        item.body_ref,
        list(item.factual_claim_refs),
        list(item.policy_warnings),
        item.model_or_rule_version,
        item.created_by,
        item.created_at,
        item.preview_hash,
    )


def _attestation_values(case: CustomerCase, item: ManualPublishAttestation) -> tuple[Any, ...]:
    return (
        case.tenant_id,
        case.store_id,
        case.case_id,
        item.channel,
        item.published_by,
        item.published_at,
        item.external_reference,
        item.draft_version,
        item.action.value,
        item.manual,
    )


def _receipt_values(case: CustomerCase, item: ProviderPublishReceipt) -> tuple[Any, ...]:
    return (
        case.tenant_id,
        case.store_id,
        case.case_id,
        item.receipt_ref,
        item.provider,
        item.state.value,
        item.occurred_at,
        item.draft_version,
    )


def _resolution_values(case: CustomerCase, item: CustomerResolution) -> tuple[Any, ...]:
    return (
        case.tenant_id,
        case.store_id,
        case.case_id,
        item.code.value,
        item.human_attestation_ref,
        item.resolved_by,
        item.resolved_at,
        item.follow_up_at,
    )


def _is_prefix(current: tuple[Any, ...], desired: tuple[Any, ...]) -> bool:
    return len(desired) >= len(current) and desired[: len(current)] == current


class PostgresCustomerCaseRepository:
    """Persist one safe aggregate; restricted raw quarantine refs are write-only."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    @staticmethod
    def _assert_scope(case: CustomerCase, scope: Any, store_id: str) -> None:
        if case.tenant_id != scope.tenant_id or case.store_id != store_id:
            raise CrossTenantAccess("customer case tenant/store scope mismatch")

    @staticmethod
    def _find_external(
        cur: Any, *, tenant_id: str, store_id: str, channel: str, external_id: str
    ) -> str | None:
        cur.execute(
            "SELECT case_id::text FROM customer_case_interactions "
            "WHERE tenant_id=%s AND store_id=%s AND channel=%s AND external_message_id=%s",
            (tenant_id, store_id, channel, external_id),
        )
        row = cur.fetchone()
        return None if row is None else row["case_id"]

    @staticmethod
    def _dedupe(existing: CustomerCase, attempted: CustomerCase) -> CustomerCase:
        old, new = existing.interactions[0], attempted.interactions[0]
        if not all(
            (
                existing.case_type is attempted.case_type,
                old.channel == new.channel,
                old.source_ref == new.source_ref,
                old.external_message_id == new.external_message_id,
                old.redacted_body_ref == new.redacted_body_ref,
            )
        ):
            raise CustomerCaseConflict("external message replay changed its binding")
        return existing

    @staticmethod
    def _insert_children(
        cur: Any,
        case: CustomerCase,
        *,
        interactions: tuple[CustomerInteraction, ...],
        drafts: tuple[ResponseDraftVersion, ...],
        attestations: tuple[ManualPublishAttestation, ...],
        receipts: tuple[ProviderPublishReceipt, ...],
        resolutions: tuple[CustomerResolution, ...],
        raw_quarantine_ref: str | None = None,
    ) -> None:
        for interaction in interactions:
            cur.execute(
                "INSERT INTO customer_case_interactions(tenant_id,store_id,case_id,"
                "interaction_ref,direction,channel,occurred_at,redacted_body_ref,source_ref,"
                "external_message_id,manual_attestation_ref) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                _interaction_values(case, interaction),
            )
        for draft in drafts:
            cur.execute(
                "INSERT INTO customer_case_drafts(tenant_id,store_id,case_id,draft_ref,"
                "version,channel,brand_voice_version,body_ref,factual_claim_refs,"
                "policy_warnings,model_or_rule_version,created_by,created_at,preview_hash) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                _draft_values(case, draft),
            )
        for attestation in attestations:
            cur.execute(
                "INSERT INTO customer_case_manual_attestations(tenant_id,store_id,case_id,"
                "channel,published_by,published_at,external_reference,draft_version,action,manual) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                _attestation_values(case, attestation),
            )
        for receipt in receipts:
            cur.execute(
                "INSERT INTO customer_case_provider_receipts(tenant_id,store_id,case_id,"
                "receipt_ref,provider,state,occurred_at,draft_version) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                _receipt_values(case, receipt),
            )
        for resolution in resolutions:
            cur.execute(
                "INSERT INTO customer_case_resolutions(tenant_id,store_id,case_id,code,"
                "human_attestation_ref,resolved_by,resolved_at,follow_up_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                _resolution_values(case, resolution),
            )
        if raw_quarantine_ref is not None:
            if len(interactions) != 1:
                raise CustomerCaseConflict("raw quarantine ref requires one new interaction")
            cur.execute(
                "INSERT INTO customer_case_quarantine_refs(tenant_id,store_id,case_id,"
                "interaction_ref,quarantine_ref) VALUES (%s,%s,%s,%s,%s)",
                (
                    case.tenant_id,
                    case.store_id,
                    case.case_id,
                    interactions[0].interaction_ref,
                    raw_quarantine_ref,
                ),
            )

    @staticmethod
    def _load_cur(cur: Any, case_id: str, tenant_id: str, store_id: str) -> CustomerCase:
        cur.execute(
            "SELECT * FROM customer_cases WHERE tenant_id=%s AND store_id=%s AND case_id=%s",
            (tenant_id, store_id, case_id),
        )
        row = cur.fetchone()
        if row is None:
            raise KeyError(case_id)
        key = (tenant_id, store_id, case_id)
        cur.execute(
            "SELECT * FROM customer_case_interactions WHERE tenant_id=%s AND store_id=%s "
            "AND case_id=%s ORDER BY occurred_at,interaction_ref",
            key,
        )
        interactions = tuple(
            CustomerInteraction(
                interaction_ref=item["interaction_ref"],
                direction=InteractionDirection(item["direction"]),
                channel=item["channel"],
                occurred_at=item["occurred_at"],
                redacted_body_ref=item["redacted_body_ref"],
                source_ref=item["source_ref"],
                external_message_id=item["external_message_id"],
                manual_attestation_ref=item["manual_attestation_ref"],
            )
            for item in cur.fetchall()
        )
        cur.execute(
            "SELECT * FROM customer_case_drafts WHERE tenant_id=%s AND store_id=%s "
            "AND case_id=%s ORDER BY version",
            key,
        )
        drafts = tuple(
            ResponseDraftVersion(
                draft_ref=item["draft_ref"],
                version=item["version"],
                channel=item["channel"],
                brand_voice_version=item["brand_voice_version"],
                body_ref=item["body_ref"],
                factual_claim_refs=tuple(item["factual_claim_refs"]),
                policy_warnings=tuple(item["policy_warnings"]),
                model_or_rule_version=item["model_or_rule_version"],
                created_by=item["created_by"],
                created_at=item["created_at"],
                preview_hash=item["preview_hash"],
            )
            for item in cur.fetchall()
        )
        cur.execute(
            "SELECT * FROM customer_case_manual_attestations WHERE tenant_id=%s "
            "AND store_id=%s AND case_id=%s ORDER BY published_at,external_reference",
            key,
        )
        attestations = tuple(
            ManualPublishAttestation(
                channel=item["channel"],
                published_by=item["published_by"],
                published_at=item["published_at"],
                external_reference=item["external_reference"],
                draft_version=item["draft_version"],
                action=ManualResponseKind(item["action"]),
                manual=item["manual"],
            )
            for item in cur.fetchall()
        )
        cur.execute(
            "SELECT * FROM customer_case_provider_receipts WHERE tenant_id=%s AND store_id=%s "
            "AND case_id=%s ORDER BY occurred_at,receipt_ref",
            key,
        )
        receipts = tuple(
            ProviderPublishReceipt(
                receipt_ref=item["receipt_ref"],
                provider=item["provider"],
                state=ProviderReceiptState(item["state"]),
                occurred_at=item["occurred_at"],
                draft_version=item["draft_version"],
            )
            for item in cur.fetchall()
        )
        cur.execute(
            "SELECT * FROM customer_case_resolutions WHERE tenant_id=%s AND store_id=%s "
            "AND case_id=%s ORDER BY resolved_at,human_attestation_ref",
            key,
        )
        resolutions = tuple(
            CustomerResolution(
                code=CustomerResolutionCode(item["code"]),
                human_attestation_ref=item["human_attestation_ref"],
                resolved_by=item["resolved_by"],
                resolved_at=item["resolved_at"],
                follow_up_at=item["follow_up_at"],
            )
            for item in cur.fetchall()
        )
        return CustomerCase(
            case_id=str(row["case_id"]),
            tenant_id=str(row["tenant_id"]),
            store_id=str(row["store_id"]),
            case_type=CustomerCaseType(row["case_type"]),
            customer_subject_ref=row["customer_subject_ref"],
            order_or_reservation_refs=tuple(row["order_or_reservation_refs"]),
            source_refs=tuple(row["source_refs"]),
            channel_refs=tuple(row["channel_refs"]),
            severity=CaseSeverity(row["severity"]),
            sensitivity=CustomerCaseSensitivity(row["sensitivity"]),
            sla_due_at=row["sla_due_at"],
            state=CustomerCaseState(row["state"]),
            owner_kind=CaseOwnerKind(row["owner_kind"]),
            owner_ref=row["owner_ref"],
            interactions=interactions,
            drafts=drafts,
            manual_publish_attestations=attestations,
            provider_receipts=receipts,
            resolutions=resolutions,
            reopen_signal_refs=tuple(row["reopen_signal_refs"]),
            connector_ref=row["connector_ref"],
            feature_id=row["feature_id"],
            capability_id=row["capability_id"],
            version=row["version"],
            opened_at=row["opened_at"],
            updated_at=row["updated_at"],
        )

    def load(self, case_id: str, scope: Any, *, store_id: str) -> CustomerCase:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                return self._load_cur(cur, case_id, scope.tenant_id, store_id)

    def list(
        self,
        scope: Any,
        *,
        store_id: str,
        state: CustomerCaseState | None = None,
        limit: int = 100,
    ) -> tuple[CustomerCase, ...]:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT case_id::text FROM customer_cases WHERE tenant_id=%s AND store_id=%s "
                    "AND (%s::text IS NULL OR state=%s) ORDER BY sla_due_at,case_id LIMIT %s",
                    (
                        scope.tenant_id,
                        store_id,
                        state.value if state else None,
                        state.value if state else None,
                        limit,
                    ),
                )
                case_ids = [item["case_id"] for item in cur.fetchall()]
                return tuple(
                    self._load_cur(cur, case_id, scope.tenant_id, store_id) for case_id in case_ids
                )

    def create(
        self,
        case: CustomerCase,
        scope: Any,
        *,
        store_id: str,
        raw_quarantine_ref: str | None = None,
    ) -> CustomerCase:
        self._assert_scope(case, scope, store_id)
        first = case.interactions[0]
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    if first.external_message_id is not None:
                        existing = self._find_external(
                            cur,
                            tenant_id=scope.tenant_id,
                            store_id=store_id,
                            channel=first.channel,
                            external_id=first.external_message_id,
                        )
                        if existing is not None:
                            return self._dedupe(
                                self._load_cur(cur, existing, scope.tenant_id, store_id),
                                case,
                            )
                    values = _case_values(case)
                    cur.execute(_INSERT_CASE, tuple(values[column] for column in _CASE_COLUMNS))
                    self._insert_children(
                        cur,
                        case,
                        interactions=case.interactions,
                        drafts=case.drafts,
                        attestations=case.manual_publish_attestations,
                        receipts=case.provider_receipts,
                        resolutions=case.resolutions,
                        raw_quarantine_ref=raw_quarantine_ref,
                    )
                    return case
        except UniqueViolation as exc:
            if (
                exc.diag.constraint_name != "customer_case_external_message_exact_unique"
                or first.external_message_id is None
            ):
                raise CustomerCaseConflict("customer case identity already exists") from exc
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    existing = self._find_external(
                        cur,
                        tenant_id=scope.tenant_id,
                        store_id=store_id,
                        channel=first.channel,
                        external_id=first.external_message_id,
                    )
                    if existing is None:
                        raise CustomerCaseConflict(
                            "external message id belongs to another store scope"
                        ) from exc
                    return self._dedupe(
                        self._load_cur(cur, existing, scope.tenant_id, store_id), case
                    )

    def _compare_and_set_in_cursor(
        self,
        cur: Any,
        desired: CustomerCase,
        expected_version: int,
        scope: Any,
        *,
        store_id: str,
        raw_quarantine_ref: str | None = None,
    ) -> CustomerCase:
        cur.execute(
            "SELECT version FROM customer_cases WHERE tenant_id=%s AND store_id=%s "
            "AND case_id=%s FOR UPDATE",
            (scope.tenant_id, store_id, desired.case_id),
        )
        row = cur.fetchone()
        if row is None:
            raise KeyError(desired.case_id)
        if row["version"] != expected_version:
            raise CustomerCaseConflict("customer case version/store conflict")
        current = self._load_cur(cur, desired.case_id, scope.tenant_id, store_id)
        histories = (
            (current.interactions, desired.interactions),
            (current.drafts, desired.drafts),
            (
                current.manual_publish_attestations,
                desired.manual_publish_attestations,
            ),
            (current.provider_receipts, desired.provider_receipts),
            (current.resolutions, desired.resolutions),
        )
        if any(not _is_prefix(old, new) for old, new in histories):
            raise CustomerCaseConflict("customer case evidence is append-only")
        new_interactions = desired.interactions[len(current.interactions) :]
        self._insert_children(
            cur,
            desired,
            interactions=new_interactions,
            drafts=desired.drafts[len(current.drafts) :],
            attestations=desired.manual_publish_attestations[
                len(current.manual_publish_attestations) :
            ],
            receipts=desired.provider_receipts[len(current.provider_receipts) :],
            resolutions=desired.resolutions[len(current.resolutions) :],
            raw_quarantine_ref=raw_quarantine_ref,
        )
        values = _case_values(desired)
        cur.execute(
            _UPDATE_CASE,
            tuple(values[column] for column in _MUTABLE_COLUMNS)
            + (
                scope.tenant_id,
                store_id,
                desired.case_id,
                expected_version,
            ),
        )
        if cur.fetchone() is None:
            raise CustomerCaseConflict("customer case version/store conflict")
        return desired

    def compare_and_set_in_transaction(
        self,
        cur: Any,
        desired: CustomerCase,
        expected_version: int,
        scope: Any,
        *,
        store_id: str,
        raw_quarantine_ref: str | None = None,
    ) -> CustomerCase:
        """Apply one state inside the caller's transaction.

        The caller owns commit and rollback, so a source-state change and the manager Case
        transition that follows it become durable together or not at all.
        """

        self._assert_scope(desired, scope, store_id)
        try:
            return self._compare_and_set_in_cursor(
                cur,
                desired,
                expected_version,
                scope,
                store_id=store_id,
                raw_quarantine_ref=raw_quarantine_ref,
            )
        except UniqueViolation as exc:
            raise CustomerCaseConflict("customer case evidence already exists") from exc

    def compare_and_set_steps(
        self,
        steps: tuple[CustomerCase, ...],
        expected_version: int,
        scope: Any,
        *,
        store_id: str,
        raw_quarantine_ref: str | None = None,
    ) -> CustomerCase:
        """Apply consecutive states in one transaction; the DB trigger allows +1 per update."""

        if not steps:
            raise CustomerCaseConflict("customer case update requires at least one step")
        for step in steps:
            self._assert_scope(step, scope, store_id)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    version = expected_version
                    stored = steps[0]
                    for index, step in enumerate(steps):
                        stored = self._compare_and_set_in_cursor(
                            cur,
                            step,
                            version,
                            scope,
                            store_id=store_id,
                            raw_quarantine_ref=raw_quarantine_ref if index == 0 else None,
                        )
                        version = step.version
                    return stored
        except UniqueViolation as exc:
            raise CustomerCaseConflict("customer case evidence already exists") from exc

    def compare_and_set(
        self,
        desired: CustomerCase,
        expected_version: int,
        scope: Any,
        *,
        store_id: str,
        raw_quarantine_ref: str | None = None,
    ) -> CustomerCase:
        return self.compare_and_set_steps(
            (desired,),
            expected_version,
            scope,
            store_id=store_id,
            raw_quarantine_ref=raw_quarantine_ref,
        )


__all__ = ["CustomerCaseConflict", "PostgresCustomerCaseRepository"]
