"""Private human family CAS; existing initial-v1 publication/acceptance remain owners."""

from __future__ import annotations

import hmac
import json
from dataclasses import asdict, replace
from datetime import datetime
from hashlib import sha256
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4, uuid5

from psycopg.errors import InsufficientPrivilege
from psycopg.types.json import Jsonb

from src.domain.entities.manager_conversation import (
    ConversationAccess,
    ConversationMessage,
    MessageProcessingReceipt,
    MessageProcessingStatus,
)
from src.domain.entities.manager_intent import (
    ManagerIntentDraft,
    intent_json_metadata,
    intent_payload,
    intent_preview_hash,
)
from src.domain.entities.manager_intent_family import (
    IntentFamilyState,
    ManagerIntentCorrectionReceipt,
    ManagerIntentCorrectionRequest,
    ManagerIntentFamily,
    ManagerIntentFamilyAdoption,
    ManagerIntentFamilyAdoptionReceipt,
    ManagerIntentSourceWitness,
    adopt_intent_candidate,
    canonical_correction_body,
    correction_request_hash,
    family_preview_hash,
    require_family_access,
    require_family_candidate,
    require_family_head,
    require_family_reservation,
)
from src.domain.entities.manager_responsibility import (
    ManagerContractConflict,
    ManagerWorkScope,
    ResponsibilityPolicyBinding,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerRepositoryActor
from src.infrastructure.persistence.manager_event_repository import lock_manager_correlation
from src.infrastructure.persistence.wakeup_claim_repository import db_now

if TYPE_CHECKING:
    from src.domain.interfaces.ports import ManagerIntentFamilyRepositoryPort
    from src.infrastructure.persistence.manager_decision_repository import (
        PostgresManagerDecisionRepository,
    )
    from src.infrastructure.persistence.manager_intent_acceptance_repository import (
        PostgresManagerIntentAcceptanceRepository,
    )
    from src.infrastructure.persistence.manager_intent_repository import (
        PostgresManagerIntentRepository,
    )

    def _repository_contract(
        adapter: PostgresManagerIntentFamilyRepository,
    ) -> ManagerIntentFamilyRepositoryPort:
        return adapter


def _json(value: Any) -> dict[str, Any]:
    return json.loads(json.dumps(asdict(value), default=intent_json_metadata))


def _key(value: str) -> None:
    if not isinstance(value, str) or not 1 <= len(value) <= 200 or not value.strip():
        raise InvalidValue("family command needs a bounded idempotency key")


def fence_intent_families(
    cur: Any,
    access: ConversationAccess,
    decisions: PostgresManagerDecisionRepository,
    actor: ManagerRepositoryActor | None = None,
) -> ManagerRepositoryActor:
    """Same membership/binding/advisory order as the existing human confirm fence."""
    if actor is None:
        cur.execute(
            "SELECT id::text,statement_timestamp() now FROM tenant_memberships "
            "WHERE tenant_id=%s AND user_id=%s AND role=%s AND status='active' "
            "ORDER BY id LIMIT 1 FOR SHARE",
            (access.tenant_id, access.actor_id, access.role),
        )
        row = cur.fetchone()
        if row is None:
            raise PermissionDenied("human family membership is unavailable")
        actor = ManagerRepositoryActor(
            access.tenant_id, access.actor_id, "human", f"membership:{row['id']}", row["now"], 0
        )
    decisions._access.bind_in_transaction(
        cur,
        ManagerWorkScope(access.tenant_id, next(iter(sorted(access.authorized_store_ids)), None)),
        actor,
    )
    cur.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
        (f"{access.tenant_id}:intent-confirm",),
    )
    return actor


def _write(
    cur: Any, decisions: PostgresManagerDecisionRepository, operation: str, body: dict[str, Any]
) -> Any:
    """Use the existing same-transaction repository validation proof, never approval."""
    key = decisions._validation_keys.get(body["payload"]["scope"]["tenant_id"])
    if key is None:
        raise PermissionDenied("family repository validation key is unavailable")
    cur.execute("SELECT app.manager_decision_envelope(%s,%s) envelope", (operation, Jsonb(body)))
    proof = hmac.new(key, cur.fetchone()["envelope"].encode(), sha256).hexdigest()
    function = {
        "reserve_intent_correction": "app.reserve_manager_intent_correction",
        "link_intent_candidate": "app.link_manager_intent_candidate",
        "adopt_intent_candidate": "app.adopt_manager_intent_candidate",
    }[operation]
    cur.execute(f"SELECT {function}(%s,%s) result", (Jsonb(body), proof))
    return cur.fetchone()["result"]


def _source(cur: Any, tenant: str, message: str) -> ManagerIntentSourceWitness:
    # The signed SQL writer locks and rechecks the exact source before commit.
    # app can read private witnesses but cannot UPDATE immutable source rows.
    cur.execute(
        "SELECT m.message_id,m.content_id,m.content_sha256,m.sequence,c.expires_at "
        "FROM agent_conversation_messages m JOIN agent_conversation_contents c "
        "ON c.tenant_id=m.tenant_id AND c.content_id=m.content_id "
        "WHERE m.tenant_id=%s AND m.message_id=%s AND m.role='user'",
        (tenant, message),
    )
    row = cur.fetchone()
    if row is None:
        raise PermissionDenied("private correction source is unavailable")
    return ManagerIntentSourceWitness(
        str(row["message_id"]),
        f"private-conversation:{row['content_id']}",
        row["content_sha256"],
        row["sequence"],
        row["expires_at"],
    )


def _witness(raw: dict[str, Any]) -> ManagerIntentSourceWitness:
    value = dict(raw)
    value["expires_at"] = datetime.fromisoformat(value["expires_at"])
    return ManagerIntentSourceWitness(**value)


def _family(row: dict[str, Any]) -> ManagerIntentFamily:
    from src.infrastructure.persistence.manager_intent_repository import _decode

    return ManagerIntentFamily(
        str(row["family_id"]),
        str(row["tenant_id"]),
        str(row["owner_actor_id"]),
        str(row["conversation_id"]),
        tuple(row["store_ids"]),
        _decode(row["original_payload"]),
        _witness(row["original_source"]),
        row["logical_version"],
        str(row["head_intent_id"]),
        row["head_preview_hash"],
        row["created_at"],
        row["expires_at"],
        IntentFamilyState(row["state"]),
    )


def _family_for_intent(cur: Any, tenant: str, intent: str) -> ManagerIntentFamily | None:
    # Writers already hold intent-confirm before the conversation. SQL enforces
    # that fence and locks the family; app has no family UPDATE permission.
    cur.execute(
        "SELECT f.* FROM agent_intent_families f JOIN agent_intent_family_candidates c "
        "ON c.tenant_id=f.tenant_id AND c.family_id=f.family_id "
        "WHERE c.tenant_id=%s AND c.intent_id=%s",
        (tenant, intent),
    )
    row = cur.fetchone()
    return _family(row) if row else None


def _draft(cur: Any, tenant: str, intent: str) -> ManagerIntentDraft | None:
    from src.infrastructure.persistence.manager_intent_repository import _decode

    cur.execute(
        "SELECT r.payload FROM agent_intent_drafts i JOIN agent_intent_revisions r "
        "ON r.tenant_id=i.tenant_id AND r.intent_id=i.intent_id "
        "AND r.draft_version=i.current_version "
        "WHERE i.tenant_id=%s AND i.intent_id=%s",
        (tenant, intent),
    )
    row = cur.fetchone()
    return _decode(row["payload"]) if row else None


def guard_family_head(
    cur: Any, access: ConversationAccess, intent_id: str, preview_hash: str
) -> None:
    """Only new confirm/dismiss calls this; operational replay bypasses private head checks."""
    try:
        cur.execute(
            "SELECT app.require_current_intent_family_head(%s,%s,%s)",
            (access.tenant_id, intent_id, preview_hash),
        )
    except InsufficientPrivilege as exc:
        # Confirm's item savepoint rolls back the SQL error before converting it
        # to NEEDS_REVIEW. Direct SQL still receives the failclosed SQLSTATE.
        raise ManagerContractConflict(
            "selected private family review is no longer current"
        ) from exc


def check_family_publication(
    cur: Any,
    access: ConversationAccess,
    drafts: tuple[ManagerIntentDraft, ...],
    *,
    source_message_id: str,
    item_count: int,
    replay: bool,
) -> dict[str, Any] | None:
    cur.execute(
        "SELECT * FROM agent_intent_correction_reservations WHERE tenant_id=%s "
        "AND source_message_id=%s",
        (access.tenant_id, source_message_id),
    )
    reservation = cur.fetchone()
    if reservation is None:
        return None
    if len(drafts) != 1 or item_count != 1 or drafts[0].item_index != 0:
        raise ManagerContractConflict("a correction must publish exactly one TASK candidate")
    candidate = drafts[0]
    if replay:
        cur.execute(
            "SELECT preview_hash,source_message_id FROM agent_intent_family_candidates "
            "WHERE tenant_id=%s AND family_id=%s AND intent_id=%s",
            (access.tenant_id, reservation["family_id"], candidate.intent_id),
        )
        link = cur.fetchone()
        if (
            link is None
            or link["preview_hash"] != intent_preview_hash(candidate)
            or str(link["source_message_id"]) != source_message_id
        ):
            raise ManagerContractConflict("published correction family link was rebound")
        return reservation
    family = _family_for_intent(cur, access.tenant_id, str(reservation["expected_head_intent_id"]))
    if family is None or family.family_id != str(reservation["family_id"]):
        raise ManagerContractConflict("correction family is unavailable")
    original_source = _source(cur, access.tenant_id, family.original.source_message_id)
    source = _source(cur, access.tenant_id, source_message_id)
    now = db_now(cur)
    require_family_reservation(
        family,
        expected_logical_version=reservation["expected_logical_version"],
        expected_head_intent_id=str(reservation["expected_head_intent_id"]),
        expected_head_preview_hash=reservation["expected_head_preview_hash"],
        expected_family_preview_hash=reservation["family_preview_hash"],
    )
    if original_source != family.original_source or source != _witness(
        reservation["source_witness"]
    ):
        raise ManagerContractConflict("reserved correction head/source changed")
    require_family_candidate(family, candidate, source, access, now=now)
    return reservation


def link_family_publication(
    cur: Any,
    access: ConversationAccess,
    drafts: tuple[ManagerIntentDraft, ...],
    reservation: dict[str, Any] | None,
    decisions: PostgresManagerDecisionRepository,
) -> None:
    if reservation is None:
        return
    candidate = drafts[0]
    _write(
        cur,
        decisions,
        "link_intent_candidate",
        {
            "payload": {
                "scope": asdict(candidate.payload.scope),
                "family_id": str(reservation["family_id"]),
                "reservation_id": str(reservation["reservation_id"]),
                "intent_id": candidate.intent_id,
                "preview_hash": intent_preview_hash(candidate),
                "actual_version": candidate.version,
            }
        },
    )


class PostgresManagerIntentFamilyRepository:
    def __init__(
        self,
        intents: PostgresManagerIntentRepository,
        *,
        acceptance: PostgresManagerIntentAcceptanceRepository | None = None,
    ) -> None:
        self._intents, self._processing, self._decisions = (
            intents,
            intents._processing,
            intents._decisions,
        )
        self._acceptance = acceptance

    def _current_review(self, cur: Any, draft: ManagerIntentDraft, *, basis: bool) -> None:
        """Reuse actual policy/source validation; this selects no decision or approval."""
        from src.infrastructure.persistence.manager_decision_repository import _decode

        if self._acceptance is None:
            raise PermissionDenied("family selection requires its actual current review validator")
        self._acceptance._targets(cur, draft.payload.scope, draft.payload.target_refs)
        lock_manager_correlation(cur, draft.payload.scope, f"intent_draft:{draft.intent_id}")
        cur.execute(
            "SELECT a.payload FROM agent_intent_publication_items p JOIN agent_action_decisions a "
            "ON a.tenant_id=p.tenant_id AND a.decision_id=p.initial_decision_id "
            "WHERE p.tenant_id=%s AND p.intent_id=%s",
            (draft.payload.scope.tenant_id, draft.intent_id),
        )
        row = cur.fetchone()
        if row is None:
            raise ManagerContractConflict("candidate initial publication is unavailable")
        initial = _decode(row["payload"])
        if basis:
            self._acceptance._basis(cur, draft, initial, db_now(cur))
        identity, _ = self._decisions._producer(cur, initial)
        current, binding = self._decisions.review_binding(
            cur, identity, draft.payload.scope, draft.payload.feature_id, initial.capability_ref
        )
        if (
            draft.payload.policy
            != ResponsibilityPolicyBinding(
                current.delegation_policy_ref,
                current.delegation_policy_version,
                current.delegation_policy_hash,
            )
            or draft.payload.compiled_authorization_digest != current.compiled_authorization_digest
            or (initial.runtime_artifact_ref, initial.toolset_digest, initial.executable_digest)
            != (binding.runtime_artifact_ref, binding.toolset_digest, binding.executable_digest)
        ):
            raise ManagerContractConflict("candidate current policy or runtime review changed")
        if basis:
            # Reentrant locks are already held; validate freshness with the time
            # after producer/policy/source waits, rather than the first pre-read.
            self._acceptance._basis(cur, draft, initial, db_now(cur))

    def get(
        self, intent_id: str, access: ConversationAccess, *, now: datetime
    ) -> ManagerIntentFamily | None:
        with self._processing._session(access) as cur:
            # Never lock family before its conversation.
            draft = _draft(cur, access.tenant_id, intent_id)
            if draft is None:
                return None
            self._processing._load(cur, draft.conversation_id, access, now=db_now(cur))
            family = _family_for_intent(cur, access.tenant_id, intent_id)
            if family:
                require_family_access(family, access, db_now(cur))
            return family

    def prepare_correction(
        self,
        request: ManagerIntentCorrectionRequest,
        access: ConversationAccess,
        *,
        idempotency_key: str,
        now: datetime,
    ) -> ManagerIntentCorrectionReceipt:
        _key(idempotency_key)
        if not isinstance(request, ManagerIntentCorrectionRequest):
            raise InvalidValue("correction needs a typed complete private request")
        digest = correction_request_hash(request)
        with self._processing._session(access) as cur:
            actor = fence_intent_families(cur, access, self._decisions)
            original = _draft(cur, access.tenant_id, request.original_intent_id)
            if original is None:
                raise PermissionDenied("original private intent is unavailable")
            conversation = self._processing._load(
                cur, original.conversation_id, access, now=db_now(cur), lock=True, write=True
            )
            family = _family_for_intent(cur, access.tenant_id, original.intent_id)
            original_source = _source(cur, access.tenant_id, original.source_message_id)
            current_time = db_now(cur)
            if family is None:
                family = ManagerIntentFamily(
                    str(uuid5(UUID(original.intent_id), "private-intent-family")),
                    access.tenant_id,
                    access.actor_id,
                    original.conversation_id,
                    conversation.store_ids,
                    original,
                    original_source,
                    1,
                    original.intent_id,
                    intent_preview_hash(original),
                    current_time,
                    min(original.expires_at, original_source.expires_at, conversation.expires_at),
                )
            require_family_access(family, access, current_time)
            if (
                family.original.intent_id != original.intent_id
                or original_source != family.original_source
            ):
                raise ManagerContractConflict("correction original source/family was rebound")
            cur.execute(
                "SELECT * FROM agent_intent_correction_reservations WHERE tenant_id=%s "
                "AND owner_actor_id=%s AND idempotency_key=%s",
                (access.tenant_id, access.actor_id, idempotency_key),
            )
            replay = cur.fetchone()
            if replay:
                if replay["request_hash"] != digest or str(replay["family_id"]) != family.family_id:
                    raise ManagerContractConflict("correction key was rebound")
                saved_source = _source(cur, access.tenant_id, str(replay["source_message_id"]))
                if (
                    saved_source != _witness(replay["source_witness"])
                    or current_time >= saved_source.expires_at
                ):
                    raise PermissionDenied("correction replay source is unavailable")
                return ManagerIntentCorrectionReceipt(
                    family,
                    str(replay["reservation_id"]),
                    saved_source,
                    replay["conversation_version"],
                )
            require_family_head(
                family, request.expected_head_intent_id, request.expected_head_preview_hash
            )
            if (
                family.logical_version != request.expected_logical_version
                or conversation.version != request.expected_conversation_version
                or request.store_id != original.payload.scope.store_id
                or request.target_refs != original.payload.target_refs
            ):
                raise ManagerContractConflict("correction scope/head/conversation changed")
            self._decisions._access.bind_in_transaction(cur, original.payload.scope, actor)
            self._current_review(cur, original, basis=False)
            current_time = db_now(cur)
            require_family_access(family, access, current_time)
            content = self._processing._prepare(
                cur,
                replace(conversation, expires_at=family.expires_at),
                canonical_correction_body(request),
                current_time,
            )
            message_id = str(uuid4())
            message = ConversationMessage(
                access.tenant_id,
                conversation.conversation_id,
                message_id,
                request.client_message_id,
                conversation.last_sequence + 1,
                "user",
                content,
                current_time,
            )
            processing = MessageProcessingReceipt(
                access.tenant_id,
                conversation.conversation_id,
                message_id,
                MessageProcessingStatus.PENDING,
                current_time,
            )
            append_receipt = self._processing._append(
                cur,
                conversation,
                message,
                processing,
                access,
                expected_version=conversation.version,
                idempotency_key="k08c:" + sha256(idempotency_key.encode()).hexdigest(),
                request_hash=digest,
                binding=digest,
                now=current_time,
            )
            source = _source(cur, access.tenant_id, message_id)
            reservation_id = str(uuid4())
            body = {
                "payload": {
                    "scope": asdict(original.payload.scope),
                    "family": _json(family),
                    "original_payload": intent_payload(original),
                    "family_preview_hash": family_preview_hash(family),
                    "reservation_id": reservation_id,
                    "source_witness": _json(source),
                    "idempotency_key": idempotency_key,
                    "request_hash": digest,
                    "conversation_version": append_receipt.conversation_version,
                }
            }
            _write(cur, self._decisions, "reserve_intent_correction", body)
            return ManagerIntentCorrectionReceipt(
                family, reservation_id, source, append_receipt.conversation_version
            )

    def adopt(
        self,
        request: ManagerIntentFamilyAdoption,
        access: ConversationAccess,
        *,
        idempotency_key: str,
        now: datetime,
    ) -> ManagerIntentFamilyAdoptionReceipt:
        _key(idempotency_key)
        if not isinstance(request, ManagerIntentFamilyAdoption):
            raise InvalidValue("adoption needs a typed exact selection")
        digest = sha256(
            json.dumps(asdict(request), sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        with self._processing._session(access) as cur:
            actor = fence_intent_families(cur, access, self._decisions)
            cur.execute(
                "SELECT conversation_id FROM agent_intent_families "
                "WHERE tenant_id=%s AND family_id=%s",
                (access.tenant_id, request.family_id),
            )
            row = cur.fetchone()
            if row is None:
                raise PermissionDenied("private intent family is unavailable")
            self._processing._load(
                cur, str(row["conversation_id"]), access, now=db_now(cur), lock=True, write=True
            )
            family = _family_for_intent(cur, access.tenant_id, request.candidate_intent_id)
            if family is None or family.family_id != request.family_id:
                raise PermissionDenied("selected candidate is not in this private family")
            original_source = _source(cur, access.tenant_id, family.original.source_message_id)
            candidate = _draft(cur, access.tenant_id, request.candidate_intent_id)
            if candidate is None:
                raise PermissionDenied("private correction candidate is unavailable")
            source = _source(cur, access.tenant_id, candidate.source_message_id)
            current_time = db_now(cur)
            require_family_access(family, access, current_time)
            if original_source != family.original_source:
                raise ManagerContractConflict("original source witness changed")
            cur.execute(
                "SELECT receipt FROM agent_intent_family_adoptions WHERE tenant_id=%s "
                "AND owner_actor_id=%s AND idempotency_key=%s",
                (access.tenant_id, access.actor_id, idempotency_key),
            )
            replay = cur.fetchone()
            if replay:
                saved_receipt = dict(replay["receipt"])
                if saved_receipt["request_hash"] != digest:
                    raise ManagerContractConflict("adoption key was rebound")
                saved_receipt["adopted_at"] = datetime.fromisoformat(saved_receipt["adopted_at"])
                return ManagerIntentFamilyAdoptionReceipt(**saved_receipt)
            cur.execute(
                "SELECT z.* FROM agent_intent_family_candidates c "
                "JOIN agent_intent_correction_reservations z "
                "ON z.tenant_id=c.tenant_id AND z.reservation_id=c.reservation_id "
                "WHERE c.tenant_id=%s AND c.intent_id=%s",
                (access.tenant_id, candidate.intent_id),
            )
            reservation = cur.fetchone()
            if reservation is None:
                raise ManagerContractConflict("candidate has no current correction preparation")
            require_family_reservation(
                family,
                expected_logical_version=reservation["expected_logical_version"],
                expected_head_intent_id=str(reservation["expected_head_intent_id"]),
                expected_head_preview_hash=reservation["expected_head_preview_hash"],
                expected_family_preview_hash=reservation["family_preview_hash"],
            )
            selected = adopt_intent_candidate(
                family=family,
                candidate=candidate,
                source=source,
                access=access,
                request=request,
                now=current_time,
            )
            self._decisions._access.bind_in_transaction(cur, candidate.payload.scope, actor)
            self._current_review(cur, candidate, basis=True)
            current_time = db_now(cur)
            selected = adopt_intent_candidate(
                family=family,
                candidate=candidate,
                source=source,
                access=access,
                request=request,
                now=current_time,
            )
            receipt = ManagerIntentFamilyAdoptionReceipt(
                str(uuid4()),
                family.family_id,
                selected.logical_version,
                candidate.intent_id,
                intent_preview_hash(candidate),
                digest,
                current_time,
            )
            _write(
                cur,
                self._decisions,
                "adopt_intent_candidate",
                {
                    "payload": {
                        "scope": asdict(candidate.payload.scope),
                        "request": asdict(request),
                        "receipt": _json(receipt),
                        "idempotency_key": idempotency_key,
                        "next_preview_hash": family_preview_hash(selected),
                        "expires_at": selected.expires_at.isoformat(),
                    }
                },
            )
            return receipt
