"""Human confirm owns operational snapshots and actual Case/selected-plan handoff."""

from __future__ import annotations

import json
from dataclasses import asdict, replace
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Any, cast
from uuid import UUID, uuid5

from src.domain.entities.manager_case import CaseFreshness, ManagerCaseKind, open_manager_case
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_events import ManagerEvent, ManagerEventType
from src.domain.entities.manager_intent import (
    ManagerIntentKind,
    intent_json_metadata,
    intent_preview_hash,
    validate_intent_dismissal,
    validate_intent_review,
)
from src.domain.entities.manager_intent_acceptance import (
    IntentAcceptanceStatus,
    ManagerAcceptedIntentSnapshot,
    ManagerIntentAcceptedReview,
    ManagerIntentCommandReceipt,
    ManagerIntentDismissal,
    ManagerIntentDismissRequest,
    ManagerIntentItemOutcome,
    ManagerIntentReview,
    ManagerIntentReviewItem,
)
from src.domain.entities.manager_next_action import (
    ManagerActionBasis,
    NextActionKind,
    NextActionSubjectKind,
)
from src.domain.entities.manager_recurring_acceptance import ManagerRecurringItemOutcome
from src.domain.entities.manager_recurring_intent import ManagerRecurringIntentPayload
from src.domain.entities.manager_responsibility import (
    ManagerContractConflict,
    ManagerWorkScope,
    ResponsibilityPolicyBinding,
)
from src.domain.entities.manager_work_evidence import (
    ManagerWorkEvidenceSnapshot,
    work_evidence_digest,
)
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.domain.interfaces.ports import (
    ManagerIntentAcceptancePort,
    ManagerRepositoryActor,
    TenantScope,
)
from src.domain.value_objects.manager import (
    CaseOwnerKind,
    CaseSeverity,
    DataSourceMode,
    DeliveryEvidenceLevel,
    EffectCapability,
    UserAttention,
)
from src.infrastructure.kernel.policy_hook import TOOL_SCHEMAS, StaticToolPolicyGateway
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.manager_decision_repository import _decode as decode_decision
from src.infrastructure.persistence.manager_decision_repository import decision_digest
from src.infrastructure.persistence.manager_event_repository import lock_manager_correlation
from src.infrastructure.persistence.manager_intent_family_repository import (
    fence_intent_families,
    guard_family_head,
)
from src.infrastructure.persistence.manager_intent_repository import (
    PostgresManagerIntentRepository,
    decode_intent_payload,
)
from src.infrastructure.persistence.manager_intent_repository import (
    _decode as decode_intent_draft,
)
from src.infrastructure.persistence.manager_work_evidence import _decode as decode_work_evidence
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources


def _json(value: Any) -> dict[str, Any]:
    return json.loads(json.dumps(asdict(value), default=intent_json_metadata))


def _receipt(raw: dict[str, Any]) -> ManagerIntentCommandReceipt:
    values = dict(raw)
    values["created_at"] = datetime.fromisoformat(values["created_at"])
    outcomes = []
    for item in values["outcomes"]:
        o = dict(item)
        o["status"] = IntentAcceptanceStatus(o["status"])
        if o["accepted_at"]:
            o["accepted_at"] = datetime.fromisoformat(o["accepted_at"])
        outcome_type = (
            ManagerRecurringItemOutcome if "responsibility_id" in o else ManagerIntentItemOutcome
        )
        outcomes.append(outcome_type(**o))
    values["outcomes"] = tuple(outcomes)
    return ManagerIntentCommandReceipt(**values)


def decode_accepted_snapshot(raw: dict[str, Any]) -> ManagerAcceptedIntentSnapshot:
    p = dict(raw)
    p["scope"] = ManagerWorkScope(**p["scope"])
    p["reviewed_payload"] = decode_intent_payload(p["reviewed_payload"])
    for field in ("accepted_at", "expires_at"):
        p[field] = datetime.fromisoformat(p[field])
    return ManagerAcceptedIntentSnapshot(**p)


def _dismissal(row: dict[str, Any]) -> ManagerIntentDismissal:
    return ManagerIntentDismissal(
        dismissal_id=str(row["dismissal_id"]),
        tenant_id=str(row["tenant_id"]),
        actor_id=str(row["owner_actor_id"]),
        intent_id=str(row["intent_id"]),
        draft_version=row["draft_version"],
        idempotency_key=row["idempotency_key"],
        request_hash=row["request_hash"],
        dismissed_at=row["dismissed_at"],
    )


def _bounded_key(key: str, operation: str) -> None:
    if not isinstance(key, str) or not 1 <= len(key) <= 200 or not key.strip():
        raise InvalidValue(f"{operation} requires a bounded idempotency key")


class PostgresManagerIntentAcceptanceRepository(ManagerIntentAcceptancePort):
    def __init__(
        self,
        intents: PostgresManagerIntentRepository,
        cases: PostgresManagerCaseRepository,
        *,
        retention_policy_ref: str,
        retention_seconds: int,
        manager_sources: PostgresManagerWorkSources | None = None,
        responsibilities_enabled: bool = False,
    ) -> None:
        if (
            not retention_policy_ref.strip()
            or type(retention_seconds) is not int
            or not 0 < retention_seconds <= 31536000
        ):
            raise InvalidValue("operational acceptance requires explicit bounded retention")
        self._intents, self._cases, self._decisions = intents, cases, intents._decisions
        self._retention_policy, self._retention_seconds = retention_policy_ref, retention_seconds
        self._manager_sources = manager_sources
        if type(responsibilities_enabled) is not bool:
            raise InvalidValue("responsibility acceptance needs an explicit feature flag")
        self._responsibilities_enabled = responsibilities_enabled

    def accepted_reviews(
        self,
        items: tuple[ManagerIntentReviewItem, ...],
        access: ConversationAccess,
    ) -> tuple[ManagerIntentAcceptedReview, ...]:
        if (
            not isinstance(items, tuple)
            or len(items) > 20
            or any(not isinstance(item, ManagerIntentReviewItem) for item in items)
        ):
            raise InvalidValue("acceptance restore requires bounded typed private reviews")
        if len({item.draft.intent_id for item in items}) != len(items):
            raise InvalidValue("acceptance restore requires unique private reviews")
        if not items:
            return ()
        restored = []
        with self._intents._processing._session(access) as cur:
            actor = self._actor(cur, access)
            cur.execute("SELECT statement_timestamp() now")
            now = cur.fetchone()["now"]
            for item in items:
                draft = item.draft
                if draft.owner_actor_id != access.actor_id or (
                    draft.payload.scope.tenant_id != access.tenant_id
                ):
                    raise PermissionDenied("private accepted review is unavailable")
                self._intents._processing._load(cur, draft.conversation_id, access, now=now)
                cur.execute(
                    "SELECT r.payload FROM agent_intent_drafts i JOIN agent_intent_revisions r "
                    "ON r.tenant_id=i.tenant_id AND r.intent_id=i.intent_id "
                    "AND r.draft_version=i.current_version WHERE i.tenant_id=%s "
                    "AND i.intent_id=%s AND i.owner_actor_id=%s AND i.source_message_id=%s",
                    (access.tenant_id, draft.intent_id, access.actor_id, draft.source_message_id),
                )
                current = cur.fetchone()
                if current is None or decode_intent_draft(current["payload"]) != draft:
                    raise ManagerContractConflict("private review changed during restore")
                # The owner helper runs as the existing decision writer and still
                # enforces manager repository RLS. Bind current human authority from
                # the canonical private draft before that lookup, never from a saved
                # snapshot's unverified scope. Accepted operational work is store-bound.
                scope = draft.payload.scope
                if scope.store_id is None:
                    continue
                self._decisions._access.bind_in_transaction(cur, scope, actor)
                if isinstance(draft.payload, ManagerRecurringIntentPayload):
                    accepted_parent = self._parent_accepted_review(cur, draft, access, actor)
                    if accepted_parent is not None:
                        restored.append(accepted_parent)
                    continue
                cur.execute(
                    "SELECT * FROM app.manager_acceptance_owner_lookup(%s,%s,%s)",
                    (access.tenant_id, draft.intent_id, draft.version),
                )
                saved = cur.fetchone()
                if saved is None:
                    continue
                if str(saved["store_id"]) != scope.store_id:
                    raise ManagerContractConflict("accepted private review changed store")
                cur.execute(
                    "SELECT payload FROM agent_accepted_intent_snapshots "
                    "WHERE tenant_id=%s AND snapshot_id=%s",
                    (access.tenant_id, saved["snapshot_id"]),
                )
                row = cur.fetchone()
                if row is None:
                    continue
                snapshot = decode_accepted_snapshot(row["payload"])
                if (
                    snapshot.accepted_by != access.actor_id
                    or snapshot.scope != draft.payload.scope
                    or snapshot.source_message_tombstone_id != draft.source_message_id
                    or snapshot.review_hash != intent_preview_hash(draft)
                    or snapshot.reviewed_payload != draft.payload
                ):
                    raise ManagerContractConflict("accepted private review was rebound")
                cur.execute(
                    "SELECT response FROM agent_intent_commands "
                    "WHERE tenant_id=%s AND actor_id=%s AND command_receipt_id=%s",
                    (access.tenant_id, access.actor_id, snapshot.command_receipt_id),
                )
                command = cur.fetchone()
                if command is None:
                    raise ManagerContractConflict("original acceptance receipt is unavailable")
                receipt = _receipt(command["response"])
                if (
                    receipt.command_receipt_id != snapshot.command_receipt_id
                    or receipt.tenant_id != access.tenant_id
                    or receipt.actor_id != access.actor_id
                ):
                    raise ManagerContractConflict("original acceptance receipt was rebound")
                cur.execute(
                    "SELECT decision_id FROM agent_accepted_intent_links WHERE tenant_id=%s "
                    "AND command_receipt_id=%s AND snapshot_id=%s AND case_id=%s",
                    (
                        access.tenant_id,
                        snapshot.command_receipt_id,
                        snapshot.snapshot_id,
                        snapshot.case_id,
                    ),
                )
                links = cur.fetchall()
                if len(links) != 1:
                    raise ManagerContractConflict("original accepted Case link is unavailable")
                # Snapshot.initial_decision_id binds the private draft producer.
                # The immutable original receipt/link binds the accepted Case action,
                # which remains distinct from a later selected head.
                accepted_decision_id = str(links[0]["decision_id"])
                matches = [
                    outcome
                    for outcome in receipt.outcomes
                    if (
                        outcome.intent_id == draft.intent_id
                        and outcome.draft_version == draft.version
                        and outcome.snapshot_id == snapshot.snapshot_id
                        and outcome.case_id == snapshot.case_id
                        and outcome.decision_id == accepted_decision_id
                        and outcome.accepted_at == snapshot.accepted_at
                    )
                ]
                if len(matches) != 1:
                    raise ManagerContractConflict("original acceptance outcome is unavailable")
                # Observe both private and operational expiry after all receipt/scope
                # reads. The original provenance stays immutable; expired operational
                # snapshots are omitted rather than refreshed by a read.
                cur.execute("SELECT clock_timestamp() now")
                checked_at = cur.fetchone()["now"]
                self._intents._processing._load(cur, draft.conversation_id, access, now=checked_at)
                if snapshot.expires_at > checked_at:
                    restored.append(
                        ManagerIntentAcceptedReview(receipt.command_receipt_id, matches[0])
                    )
        return tuple(restored)

    def snapshot(
        self, snapshot_id: str, *, scope: ManagerWorkScope, actor: ManagerRepositoryActor
    ) -> ManagerAcceptedIntentSnapshot | None:
        with self._decisions._access.session(scope, actor) as cur:
            cur.execute(
                "SELECT payload FROM agent_accepted_intent_snapshots "
                "WHERE tenant_id=%s AND snapshot_id=%s AND store_id=%s",
                (scope.tenant_id, snapshot_id, scope.store_id),
            )
            row = cur.fetchone()
            return decode_accepted_snapshot(row["payload"]) if row else None

    @staticmethod
    def _actor(cur: Any, access: ConversationAccess) -> ManagerRepositoryActor:
        cur.execute(
            "SELECT id::text,statement_timestamp() now FROM tenant_memberships "
            "WHERE tenant_id=%s AND user_id=%s AND role=%s AND status='active' "
            "ORDER BY id LIMIT 1 FOR SHARE",
            (access.tenant_id, access.actor_id, access.role),
        )
        m = cur.fetchone()
        if m is None:
            raise PermissionDenied("human confirm membership is unavailable")
        return ManagerRepositoryActor(
            access.tenant_id, access.actor_id, "human", f"membership:{m['id']}", m["now"], 0
        )

    def _restore(
        self, cur: Any, receipt: ManagerIntentCommandReceipt, actor: ManagerRepositoryActor
    ) -> None:
        for outcome in receipt.outcomes:
            if outcome.status is IntentAcceptanceStatus.ACCEPTED:
                helper = (
                    "manager_responsibility_acceptance_lookup"
                    if isinstance(outcome, ManagerRecurringItemOutcome)
                    else "manager_acceptance_owner_lookup"
                )
                cur.execute(
                    f"SELECT * FROM app.{helper}(%s,%s,%s)",
                    (actor.tenant_id, outcome.intent_id, outcome.draft_version),
                )
                h = cur.fetchone()
                if h is None or str(h["snapshot_id"]) != outcome.snapshot_id:
                    raise ManagerContractConflict(
                        "accepted provenance is expired or requires renewed review"
                    )
                self._decisions._access.bind_in_transaction(
                    cur, ManagerWorkScope(actor.tenant_id, str(h["store_id"])), actor
                )

    @staticmethod
    def _targets(cur: Any, scope: ManagerWorkScope, refs: tuple[str, ...]) -> None:
        for ref in refs:
            kind, _, key = ref.partition(":")
            if kind == "store":
                if key != scope.store_id:
                    raise ManagerContractConflict("resolved store target differs")
                cur.execute(
                    "SELECT 1 FROM stores WHERE tenant_id=%s AND id=%s FOR SHARE",
                    (scope.tenant_id, key),
                )
            elif kind == "menu":
                cur.execute(
                    "SELECT 1 FROM menu_costs WHERE tenant_id=%s "
                    "AND id=%s AND store_id=%s FOR SHARE",
                    (scope.tenant_id, key, scope.store_id),
                )
            elif kind == "staff":
                cur.execute(
                    "SELECT 1 FROM staff s JOIN tenant_memberships m "
                    "ON m.tenant_id=s.tenant_id AND m.user_id=s.staff_id "
                    "WHERE s.tenant_id=%s AND s.id=%s AND s.employment_status='employed' "
                    "AND m.store_id=%s AND m.role='staff' AND m.status='active' FOR SHARE OF s,m",
                    (scope.tenant_id, key, scope.store_id),
                )
            elif kind == "case":
                cur.execute(
                    "SELECT 1 FROM manager_cases WHERE tenant_id=%s "
                    "AND case_id=%s AND store_id=%s FOR SHARE",
                    (scope.tenant_id, key, scope.store_id),
                )
            else:
                raise ManagerContractConflict("target has no canonical owner")
            if cur.fetchone() is None:
                raise ManagerContractConflict("resolved target is unavailable")

    def confirm(
        self,
        reviews: tuple[ManagerIntentReview, ...],
        access: ConversationAccess,
        *,
        idempotency_key: str,
    ) -> ManagerIntentCommandReceipt:
        if (
            not isinstance(reviews, tuple)
            or not 1 <= len(reviews) <= 20
            or len({r.intent_id for r in reviews}) != len(reviews)
        ):
            raise InvalidValue("confirm requires bounded unique item reviews")
        _bounded_key(idempotency_key, "confirm")
        request_hash = sha256(
            json.dumps([asdict(r) for r in reviews], sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        with self._intents._processing._session(access) as cur:
            actor = self._fence(cur, access)
            cur.execute(
                "SELECT * FROM agent_intent_commands "
                "WHERE tenant_id=%s AND actor_id=%s AND idempotency_key=%s",
                (access.tenant_id, access.actor_id, idempotency_key),
            )
            replay = cur.fetchone()
            if replay:
                if replay["request_hash"] != request_hash:
                    raise ManagerContractConflict("confirm key was rebound")
                receipt = _receipt(replay["response"])
                self._restore(cur, receipt, actor)
                return receipt
            cur.execute("SELECT statement_timestamp() now")
            now = cur.fetchone()["now"]
            receipt_id = str(
                uuid5(UUID(access.tenant_id), f"intent-command:{access.actor_id}:{idempotency_key}")
            )
            outcomes: list[ManagerIntentItemOutcome] = []
            outcome: ManagerIntentItemOutcome
            signing_store = None
            for index, review in enumerate(reviews):
                if self._responsibilities_enabled:
                    parent_prior = self._parent_prior(cur, review, access, actor)
                    if parent_prior is not None:
                        outcome, parent_scope = parent_prior
                        signing_store = signing_store or parent_scope.store_id
                        outcomes.append(outcome)
                        self._link(cur, access.tenant_id, receipt_id, index, outcome)
                        continue
                cur.execute(
                    "SELECT * FROM app.manager_acceptance_owner_lookup(%s,%s,%s)",
                    (access.tenant_id, review.intent_id, review.draft_version),
                )
                prior = cur.fetchone()
                if prior:
                    scope = ManagerWorkScope(access.tenant_id, str(prior["store_id"]))
                    self._decisions._access.bind_in_transaction(cur, scope, actor)
                    cur.execute(
                        "SELECT payload FROM agent_accepted_intent_snapshots "
                        "WHERE tenant_id=%s AND snapshot_id=%s",
                        (access.tenant_id, prior["snapshot_id"]),
                    )
                    saved = decode_accepted_snapshot(cur.fetchone()["payload"])
                    if (
                        saved.review_hash != review.preview_hash
                        or review.expected_version != saved.draft_version
                        or review.resolved_target_refs != saved.reviewed_payload.target_refs
                    ):
                        raise ManagerContractConflict("accepted review was rebound")
                    cur.execute(
                        "SELECT decision_id FROM agent_accepted_intent_links "
                        "WHERE tenant_id=%s AND snapshot_id=%s ORDER BY command_receipt_id LIMIT 1",
                        (access.tenant_id, saved.snapshot_id),
                    )
                    decision_id = str(cur.fetchone()["decision_id"])
                    outcome = ManagerIntentItemOutcome(
                        review.intent_id,
                        review.draft_version,
                        IntentAcceptanceStatus.ACCEPTED,
                        None,
                        saved.snapshot_id,
                        saved.case_id,
                        decision_id,
                        saved.accepted_at,
                    )
                    outcomes.append(outcome)
                    signing_store = signing_store or scope.store_id
                    self._link(cur, access.tenant_id, receipt_id, index, outcome)
                    continue
                cur.execute(
                    "SELECT conversation_id FROM agent_intent_drafts "
                    "WHERE tenant_id=%s AND intent_id=%s",
                    (access.tenant_id, review.intent_id),
                )
                private = cur.fetchone()
                if private is None:
                    raise PermissionDenied("private intent review is unavailable")
                self._intents._processing._load(
                    cur, str(private["conversation_id"]), access, now=now, lock=True, write=True
                )
                draft = self._intents.get(review.intent_id, access, now=now)
                if draft is None:
                    raise PermissionDenied("private intent review is unavailable")
                signing_store = signing_store or draft.payload.scope.store_id
                cur.execute(
                    "SELECT 1 FROM agent_intent_dismissals WHERE tenant_id=%s AND intent_id=%s",
                    (access.tenant_id, review.intent_id),
                )
                if cur.fetchone():
                    outcomes.append(
                        ManagerIntentItemOutcome(
                            review.intent_id,
                            review.draft_version,
                            IntentAcceptanceStatus.NEEDS_REVIEW,
                            "intent_dismissed",
                        )
                    )
                    continue
                try:
                    with cur.connection.transaction():
                        outcome = self._accept_item(
                            cur, draft, review, access, actor, receipt_id, now
                        )
                        self._link(cur, access.tenant_id, receipt_id, index, outcome)
                except (ManagerContractConflict, IllegalTransition, InvalidValue):
                    status = (
                        IntentAcceptanceStatus.UNSUPPORTED
                        if draft.payload.kind is not ManagerIntentKind.TASK
                        and draft.payload.kind is not ManagerIntentKind.QUESTION
                        and not (
                            self._responsibilities_enabled
                            and isinstance(draft.payload, ManagerRecurringIntentPayload)
                        )
                        else IntentAcceptanceStatus.NEEDS_REVIEW
                    )
                    code = (
                        "unsupported_intent_kind"
                        if status is IntentAcceptanceStatus.UNSUPPORTED
                        else "review_required"
                    )
                    outcome = ManagerIntentItemOutcome(
                        review.intent_id, review.draft_version, status, code
                    )
                outcomes.append(outcome)
            if signing_store is None:
                signing_store = next(iter(sorted(access.authorized_store_ids)), None)
            signing_scope = ManagerWorkScope(access.tenant_id, signing_store)
            self._decisions._access.bind_in_transaction(cur, signing_scope, actor)
            receipt = ManagerIntentCommandReceipt(
                receipt_id,
                access.tenant_id,
                access.actor_id,
                idempotency_key,
                request_hash,
                now,
                tuple(outcomes),
            )
            self._decisions._commit(
                cur,
                "confirm_command",
                {"payload": {"scope": asdict(signing_scope)}, "response": _json(receipt)},
            )
            return receipt

    def _parent_accepted_review(
        self, cur: Any, draft: Any, access: ConversationAccess, actor: ManagerRepositoryActor
    ) -> ManagerIntentAcceptedReview | None:
        from src.infrastructure.persistence.manager_recurring_acceptance_owner import (
            decode_parent_snapshot,
        )

        review = ManagerIntentReview(
            draft.intent_id,
            draft.version,
            draft.version,
            intent_preview_hash(draft),
            draft.payload.target_refs,
        )
        saved = self._parent_prior(cur, review, access, actor)
        if saved is None:
            return None
        original, scope = saved
        cur.execute(
            "SELECT payload FROM agent_accepted_responsibility_snapshots "
            "WHERE tenant_id=%s AND snapshot_id=%s",
            (access.tenant_id, original.snapshot_id),
        )
        row = cur.fetchone()
        if row is None:
            return None
        snapshot = decode_parent_snapshot(row["payload"])
        if (
            snapshot.scope != scope
            or snapshot.scope != draft.payload.scope
            or snapshot.source_message_tombstone_id != draft.source_message_id
            or snapshot.accepted_by != access.actor_id
            or snapshot.reviewed_payload != draft.payload
        ):
            raise ManagerContractConflict("accepted parent private review was rebound")
        cur.execute(
            "SELECT response FROM agent_intent_commands WHERE tenant_id=%s "
            "AND actor_id=%s AND command_receipt_id=%s",
            (access.tenant_id, access.actor_id, snapshot.command_receipt_id),
        )
        row = cur.fetchone()
        if row is None:
            raise ManagerContractConflict("original parent acceptance receipt is unavailable")
        receipt = _receipt(row["response"])
        if (
            receipt.tenant_id != access.tenant_id
            or receipt.actor_id != access.actor_id
            or receipt.command_receipt_id != snapshot.command_receipt_id
            or len([item for item in receipt.outcomes if item == original]) != 1
        ):
            raise ManagerContractConflict("original parent receipt was rebound")
        cur.execute("SELECT clock_timestamp() now")
        checked_at = cur.fetchone()["now"]
        self._intents._processing._load(cur, draft.conversation_id, access, now=checked_at)
        if snapshot.expires_at <= checked_at:
            return None
        return ManagerIntentAcceptedReview(receipt.command_receipt_id, original)

    def _parent_prior(
        self,
        cur: Any,
        review: ManagerIntentReview,
        access: ConversationAccess,
        actor: ManagerRepositoryActor,
    ) -> tuple[ManagerRecurringItemOutcome, ManagerWorkScope] | None:
        from src.infrastructure.persistence.manager_recurring_acceptance_owner import (
            decode_parent_snapshot,
        )

        cur.execute(
            "SELECT * FROM app.manager_responsibility_acceptance_lookup(%s,%s,%s)",
            (access.tenant_id, review.intent_id, review.draft_version),
        )
        prior = cur.fetchone()
        if prior is None:
            return None
        scope = ManagerWorkScope(access.tenant_id, str(prior["store_id"]))
        self._decisions._access.bind_in_transaction(cur, scope, actor)
        cur.execute(
            "SELECT payload FROM agent_accepted_responsibility_snapshots "
            "WHERE tenant_id=%s AND snapshot_id=%s",
            (access.tenant_id, prior["snapshot_id"]),
        )
        row = cur.fetchone()
        if row is None:
            raise ManagerContractConflict("accepted responsibility provenance is unavailable")
        snapshot = decode_parent_snapshot(row["payload"])
        if (
            snapshot.accepted_by != access.actor_id
            or snapshot.review_hash != review.preview_hash
            or review.expected_version != snapshot.draft_version
            or review.resolved_target_refs != snapshot.reviewed_payload.target_refs
        ):
            raise ManagerContractConflict("accepted responsibility review was rebound")
        cur.execute(
            "SELECT decision_id FROM agent_accepted_responsibility_links "
            "WHERE tenant_id=%s AND snapshot_id=%s AND command_receipt_id=%s",
            (access.tenant_id, snapshot.snapshot_id, snapshot.command_receipt_id),
        )
        links = cur.fetchall()
        if len(links) != 1:
            raise ManagerContractConflict("original parent acceptance decision is unavailable")
        return ManagerRecurringItemOutcome(
            intent_id=snapshot.intent_id,
            draft_version=snapshot.draft_version,
            status=IntentAcceptanceStatus.ACCEPTED,
            reason_code=None,
            snapshot_id=snapshot.snapshot_id,
            case_id=None,
            decision_id=str(links[0]["decision_id"]),
            accepted_at=snapshot.accepted_at,
            responsibility_id=snapshot.responsibility_id,
        ), scope

    def _fence(self, cur: Any, access: ConversationAccess) -> ManagerRepositoryActor:
        actor = self._actor(cur, access)
        return fence_intent_families(cur, access, self._decisions, actor)

    def dismiss(
        self,
        request: ManagerIntentDismissRequest,
        access: ConversationAccess,
        *,
        idempotency_key: str,
    ) -> ManagerIntentDismissal:
        if not isinstance(request, ManagerIntentDismissRequest):
            raise InvalidValue("dismiss requires one typed exact review")
        _bounded_key(idempotency_key, "dismiss")
        request_hash = sha256(
            json.dumps(asdict(request), sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        tenant = access.tenant_id
        with self._intents._processing._session(access) as cur:
            actor = self._fence(cur, access)
            cur.execute(
                "SELECT * FROM agent_intent_dismissals "
                "WHERE tenant_id=%s AND owner_actor_id=%s AND idempotency_key=%s",
                (tenant, access.actor_id, idempotency_key),
            )
            replay = cur.fetchone()
            if replay:
                if replay["request_hash"] != request_hash:
                    raise ManagerContractConflict("dismiss key was rebound")
                return _dismissal(replay)
            cur.execute(
                "SELECT conversation_id FROM agent_intent_drafts "
                "WHERE tenant_id=%s AND intent_id=%s",
                (tenant, request.intent_id),
            )
            private = cur.fetchone()
            if private is None:
                raise PermissionDenied("private intent review is unavailable")
            cur.execute("SELECT statement_timestamp() now")
            now = cur.fetchone()["now"]
            self._intents._processing._load(
                cur, str(private["conversation_id"]), access, now=now, lock=True, write=True
            )
            draft = self._intents._current(cur, tenant, request.intent_id)
            validate_intent_dismissal(
                draft,
                access=access,
                expected_version=request.expected_version,
                preview_hash=request.preview_hash,
                now=now,
            )
            if request.draft_version != draft.version:
                raise ManagerContractConflict("intent dismissal version is stale")
            if draft.payload.scope.store_id is not None:
                self._decisions._access.bind_in_transaction(cur, draft.payload.scope, actor)
            cur.execute(
                "SELECT 1 FROM app.manager_acceptance_owner_lookup(%s,%s,%s)",
                (tenant, request.intent_id, draft.version),
            )
            if cur.fetchone():
                raise IllegalTransition("accepted intent cannot be dismissed")
            cur.execute(
                "SELECT * FROM agent_intent_dismissals WHERE tenant_id=%s AND intent_id=%s",
                (tenant, request.intent_id),
            )
            existing = cur.fetchone()
            if existing:
                # A second press with a new key converges on the first dismissal.
                return _dismissal(existing)
            guard_family_head(cur, access, draft.intent_id, request.preview_hash)
            dismissal_name = f"intent-dismissal:{access.actor_id}:{idempotency_key}"
            dismissal_id = uuid5(UUID(tenant), dismissal_name)
            cur.execute(
                "INSERT INTO agent_intent_dismissals(tenant_id,intent_id,draft_version,"
                "preview_hash,owner_actor_id,dismissal_id,idempotency_key,request_hash) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
                (
                    tenant,
                    request.intent_id,
                    draft.version,
                    request.preview_hash,
                    access.actor_id,
                    str(dismissal_id),
                    idempotency_key,
                    request_hash,
                ),
            )
            return _dismissal(cur.fetchone())

    @staticmethod
    def _link(
        cur: Any, tenant: str, receipt: str, index: int, outcome: ManagerIntentItemOutcome
    ) -> None:
        if outcome.status is not IntentAcceptanceStatus.ACCEPTED:
            return
        if isinstance(outcome, ManagerRecurringItemOutcome):
            cur.execute(
                "INSERT INTO agent_accepted_responsibility_links(tenant_id,command_receipt_id,"
                "outcome_index,snapshot_id,responsibility_id,decision_id) "
                "VALUES (%s,%s,%s,%s,%s,%s)",
                (
                    tenant,
                    receipt,
                    index,
                    outcome.snapshot_id,
                    outcome.responsibility_id,
                    outcome.decision_id,
                ),
            )
            return
        cur.execute(
            "INSERT INTO agent_accepted_intent_links(tenant_id,command_receipt_id,"
            "outcome_index,snapshot_id,case_id,decision_id) VALUES (%s,%s,%s,%s,%s,%s)",
            (tenant, receipt, index, outcome.snapshot_id, outcome.case_id, outcome.decision_id),
        )

    def _accept_item(
        self,
        cur: Any,
        draft: Any,
        review: ManagerIntentReview,
        access: ConversationAccess,
        actor: ManagerRepositoryActor,
        receipt_id: str,
        now: datetime,
    ) -> ManagerIntentItemOutcome:
        validate_intent_review(
            draft,
            access=access,
            expected_version=review.expected_version,
            preview_hash=review.preview_hash,
            resolved_target_refs=review.resolved_target_refs,
            now=now,
        )
        if review.draft_version != draft.version:
            raise ManagerContractConflict("draft version changed")
        # Inside the existing item SAVEPOINT and before correlation/run/policy
        # locks. Operational receipt/accepted-prior replay never reaches here.
        guard_family_head(cur, access, draft.intent_id, review.preview_hash)
        recurring = self._responsibilities_enabled and isinstance(
            draft.payload, ManagerRecurringIntentPayload
        )
        if draft.payload.kind is not ManagerIntentKind.TASK and not recurring:
            raise InvalidValue("intent kind requires its canonical lifecycle owner")
        scope = draft.payload.scope
        self._decisions._access.bind_in_transaction(cur, scope, actor)
        self._targets(cur, scope, review.resolved_target_refs)
        lock_manager_correlation(cur, scope, f"intent_draft:{draft.intent_id}")
        cur.execute(
            "SELECT d.* FROM agent_intent_publication_items item JOIN agent_action_decisions d "
            "ON d.tenant_id=item.tenant_id AND d.decision_id=item.initial_decision_id "
            "WHERE item.tenant_id=%s AND item.intent_id=%s",
            (scope.tenant_id, draft.intent_id),
        )
        initial_row = cur.fetchone()
        if initial_row is None:
            raise ManagerContractConflict("initial plan is unavailable")
        initial = decode_decision(initial_row["payload"])
        self._basis(cur, draft, initial, now)
        if initial.tool_name is not None:
            arguments = draft.payload.tool_arguments
            schema = TOOL_SCHEMAS.get(f"schema:{initial.tool_name}")
            if arguments is None or schema is None:
                raise ManagerContractConflict("initial arguments require preparation")
            try:
                StaticToolPolicyGateway._validate_arguments(arguments, schema)
            except (TypeError, ValueError) as exc:
                raise ManagerContractConflict(
                    "reviewed arguments violate the current schema"
                ) from exc
            argument_digest = sha256(
                json.dumps(
                    arguments, sort_keys=True, separators=(",", ":"), allow_nan=False
                ).encode()
            ).hexdigest()
            if argument_digest != initial.arguments_hash:
                raise ManagerContractConflict("reviewed arguments differ from initial plan")
        identity, _ = self._decisions._producer(cur, initial)
        current, binding = self._decisions.review_binding(
            cur, identity, scope, draft.payload.feature_id, initial.capability_ref
        )
        if (
            draft.payload.policy
            != ResponsibilityPolicyBinding(
                current.delegation_policy_ref,
                current.delegation_policy_version,
                current.delegation_policy_hash,
            )
            or draft.payload.compiled_authorization_digest != current.compiled_authorization_digest
        ):
            raise ManagerContractConflict("review policy changed")
        if (initial.runtime_artifact_ref, initial.toolset_digest, initial.executable_digest) != (
            binding.runtime_artifact_ref,
            binding.toolset_digest,
            binding.executable_digest,
        ):
            raise ManagerContractConflict("initial runtime changed")
        if recurring:
            from src.infrastructure.persistence.manager_recurring_acceptance_owner import (
                accept_parent,
            )

            return accept_parent(self, cur, draft, review, access, actor, receipt_id, initial, now)
        cur.execute(
            "SELECT * FROM app.manager_current_source_basis(%s,%s,%s)",
            (scope.tenant_id, scope.store_id, f"intent_draft:{draft.intent_id}"),
        )
        business_basis = []
        for source in cur.fetchall():
            business_basis.append(
                ManagerActionBasis(
                    f"manager-event:{source['event_id']}",
                    source["aggregate_version"],
                    source["observed_at"],
                    min(
                        source["expires_at"],
                        source["observed_at"]
                        + timedelta(seconds=self._decisions._freshness_seconds),
                    ),
                )
            )
        snapshot_id = str(
            uuid5(UUID(scope.tenant_id), f"accepted-intent:{draft.intent_id}:v{draft.version}")
        )
        case_id = str(
            uuid5(UUID(scope.tenant_id), f"accepted-intent-case:{draft.intent_id}:v{draft.version}")
        )
        expiry = now + timedelta(seconds=self._retention_seconds)
        snapshot = ManagerAcceptedIntentSnapshot(
            snapshot_id,
            scope,
            access.actor_id,
            receipt_id,
            draft.intent_id,
            draft.version,
            draft.item_index,
            draft.source_message_id,
            review.preview_hash,
            initial.decision_id,
            initial.producer_run_id,
            initial.producer_run_version,
            case_id,
            now,
            expiry,
            self._retention_policy,
            draft.payload,
        )
        ref = f"accepted-intent:{snapshot_id}"
        change = open_manager_case(
            case_id=case_id,
            tenant_id=scope.tenant_id,
            store_id=scope.store_id,
            kind=ManagerCaseKind.TASK,
            feature_id=draft.payload.feature_id,
            primary_capability_id=draft.payload.capability_ref,
            contributing_capability_refs=(),
            source_type="manager_intent",
            source_ref=ref,
            source_fingerprint=sha256(ref.encode()).hexdigest(),
            goal_ref=ref,
            title="맡긴 업무",
            severity=CaseSeverity.NORMAL,
            user_attention=UserAttention.NONE,
            next_user_action=None,
            owner_kind=CaseOwnerKind.AGENT,
            owner_ref="manager",
            due_at=draft.payload.due_at,
            next_check_at=None,
            confidence=1.0,
            confidence_basis="human_reviewed_goal",
            freshness=CaseFreshness(now, ref, expiry),
            delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
            data_source_mode=DataSourceMode.USER_INPUT,
            effect_capability=EffectCapability.PROPOSAL_ONLY,
            canonical_refs=(ref,),
            run_refs=(),
            approval_refs=(),
            outbox_refs=(),
            # Human acceptance is an internal command receipt, never provider delivery.
            receipt_refs=(),
            evidence_refs=(ref, f"intent-command:{receipt_id}"),
            opened_at=now,
            event_id=str(uuid5(UUID(case_id), "opened")),
            idempotency_key=ref,
            actor_type="product_user",
            actor_ref=access.actor_id,
        )
        case = self._cases.create_in_transaction(
            cur, change, GucTenantScope(scope.tenant_id), store_id=scope.store_id
        )
        self._decisions._commit(cur, "accept_intent", {"payload": _json(snapshot)})
        decision_id = str(uuid5(UUID(snapshot_id), "case-decision"))
        action = replace(
            initial,
            decision_id=decision_id,
            subject_kind=NextActionSubjectKind.CASE,
            subject_id=case.case_id,
            subject_version=case.version,
            decision_version=1,
            created_at=now,
            producer_handoff_ref=snapshot_id,
            supersedes_decision_id=initial.decision_id,
            confidence_basis="reviewed_initial_plan",
            expected_result_ref=ref + ":result",
            basis=(
                ManagerActionBasis(
                    f"manager-case:{case_id}",
                    case.version,
                    case.freshness.observed_at,
                    case.freshness.stale_after,
                ),
                ManagerActionBasis(f"manager-accepted-intent:{snapshot_id}", 1, now, expiry),
            )
            + tuple(business_basis),
            arguments_ref=ref + ":arguments" if initial.arguments_ref is not None else None,
            wait_condition_ref=ref + ":wait"
            if initial.action_kind is NextActionKind.WAIT
            else None,
        )

        def audit(operation: str) -> ManagerEvent:
            return ManagerEvent(
                str(uuid5(UUID(decision_id), operation)),
                scope,
                "manager.intents",
                f"{snapshot_id}:{operation}",
                ManagerEventType.DECISION_ACCEPTED,
                1,
                f"decision:{decision_id}",
                1,
                f"intent-command:{receipt_id}",
                f"case:{case_id}",
                "product_user",
                access.actor_id,
                f"decision:{decision_id}",
                decision_digest(action),
                (ref,),
                now,
                now,
                action.policy.policy_ref,
            )

        self._decisions.append_in_transaction(cur, action, actor=actor, event=audit("append"))
        self._decisions.select_in_transaction(
            cur,
            action,
            actor=actor,
            expected_head_version=0,
            expected_subject_version=1,
            expected_stop_epoch=0,
            event=audit("select"),
        )
        return ManagerIntentItemOutcome(
            draft.intent_id,
            draft.version,
            IntentAcceptanceStatus.ACCEPTED,
            None,
            snapshot_id,
            case_id,
            decision_id,
            now,
        )

    def _basis(self, cur: Any, draft: Any, initial: Any, now: datetime) -> None:
        cur.execute(
            "SELECT m.message_id,m.sequence,m.created_at,c.expires_at "
            "FROM agent_conversation_messages m JOIN agent_conversation_contents c "
            "ON c.tenant_id=m.tenant_id AND c.content_id=m.content_id "
            "WHERE m.tenant_id=%s AND m.conversation_id=%s AND m.message_id=%s",
            (draft.payload.scope.tenant_id, draft.conversation_id, draft.source_message_id),
        )
        message = cur.fetchone()
        cur.execute(
            "SELECT * FROM app.manager_current_source_basis(%s,%s,%s)",
            (
                draft.payload.scope.tenant_id,
                draft.payload.scope.store_id,
                f"intent_draft:{draft.intent_id}",
            ),
        )
        current = {f"manager-event:{r['event_id']}": r for r in cur.fetchall()}
        if initial.capability_ref == "mgr01":
            evidence = self._manager_basis(cur, draft, initial)
            current[evidence.reference] = {
                "aggregate_version": evidence.version,
                "observed_at": evidence.observed_at,
                "expires_at": evidence.expires_at,
            }
        expected = {f"manager-message:{draft.source_message_id}", *current.keys()}
        if message is None or {b.evidence_ref for b in initial.basis} != expected:
            raise ManagerContractConflict("complete current review basis changed")
        for b in initial.basis:
            if b.evidence_ref.startswith("manager-message:"):
                version, observed, expires = (
                    message["sequence"],
                    message["created_at"],
                    message["expires_at"],
                )
            else:
                row = current[b.evidence_ref]
                version, observed, expires = (
                    row["aggregate_version"],
                    row["observed_at"],
                    row["expires_at"],
                )
            maximum = min(expires, observed + timedelta(seconds=self._decisions._freshness_seconds))
            if (
                b.version != version
                or b.observed_at != observed
                or b.stale_after > maximum
                or not observed <= now < b.stale_after
            ):
                raise ManagerContractConflict("review basis owner/version/freshness changed")

    def _manager_basis(self, cur: Any, draft: Any, initial: Any) -> ManagerWorkEvidenceSnapshot:
        if self._manager_sources is None:
            raise PermissionDenied("manager acceptance requires its actual current source reader")
        identity, _ = self._decisions._producer(cur, initial)
        authority = identity.authority_context
        cur.execute(
            "SELECT payload FROM agent_manager_work_evidence WHERE tenant_id=%s AND evidence_id=%s",
            (draft.payload.scope.tenant_id, authority.get("manager_evidence_id")),
        )
        row = cur.fetchone()
        if row is None:
            raise ManagerContractConflict("review work evidence is unavailable")
        evidence = decode_work_evidence(row["payload"])
        if (
            evidence.scope != draft.payload.scope
            or evidence.feature_id != draft.payload.feature_id
            or evidence.owner_actor_id != draft.owner_actor_id
            or evidence.conversation_id != draft.conversation_id
            or evidence.message_id != draft.source_message_id
            or evidence.item_index != draft.item_index
            or evidence.claim_generation != draft.source_claim_generation
            or evidence.input_sha256 != authority.get("manager_source_input_sha256")
            or evidence.version != authority.get("manager_evidence_version")
            or evidence.source_sha256 != authority.get("manager_evidence_sha256")
        ):
            raise ManagerContractConflict("review work evidence was rebound")
        cur.execute(
            "SELECT max(evidence_version) n FROM agent_manager_work_evidence "
            "WHERE tenant_id=%s AND message_id=%s AND claim_generation=%s AND item_index=%s",
            (
                evidence.scope.tenant_id,
                evidence.message_id,
                evidence.claim_generation,
                evidence.item_index,
            ),
        )
        if cur.fetchone()["n"] != evidence.version:
            raise ManagerContractConflict("review work evidence was superseded")
        projection = self._manager_sources.read_from_cursor(
            cur,
            identity,
            cast(
                TenantScope,
                GucTenantScope(
                    identity.tenant_id,
                    identity.actor_id,
                    identity.actor_role,
                ),
            ),
        )
        encoded = json.dumps(
            projection, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        )
        if (
            encoded != evidence.projection_json
            or work_evidence_digest(evidence.scope, evidence.business_date, encoded)
            != evidence.source_sha256
        ):
            raise ManagerContractConflict("review current work source changed")
        return evidence
