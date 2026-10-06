"""Real classification/source owners for explicit unsupported and missing-input results."""

import json
from dataclasses import replace
from typing import Any, cast

from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_intelligence import (
    ManagerIntelligenceInput,
    ManagerInterpretationItem,
    ManagerMissingInput,
)
from src.domain.entities.manager_intent import ManagerIntentKind
from src.domain.entities.manager_message_item_result import (
    ItemResultDisposition,
    ItemResultReason,
    ManagerMessageItemResult,
)
from src.domain.entities.manager_recurring_intent import is_plannable_item
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.entities.manager_work_evidence import ManagerWorkEvidenceSnapshot
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import ManagerMessageItemResultsPort, RunContext, TenantScope
from src.infrastructure.persistence.manager_work_evidence import (
    PostgresManagerWorkEvidence,
    _decode,
    canonical_json,
    source_identity,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now

_CASE_KINDS = frozenset({ManagerIntentKind.CHANGE, ManagerIntentKind.STOP})


def _target_required(item: ManagerInterpretationItem) -> bool:
    """Same rule as app.require_manager_message_item_result(); change both together."""
    return len(item.target_refs) != 1 or (
        item.kind in _CASE_KINDS and not any(ref.startswith("case:") for ref in item.target_refs)
    )


class PostgresManagerMessageItemResults(ManagerMessageItemResultsPort):
    def __init__(self, work: PostgresManagerWorkEvidence) -> None:
        self._work = work

    def resolve(
        self,
        source: ManagerIntelligenceInput,
        context: RunContext,
        access: ConversationAccess,
        *,
        item_index: int,
    ) -> ManagerMessageItemResult | None:
        item = self._work._item(source, context, access, item_index, for_planning=True)
        disposition: ItemResultDisposition = "clarification"
        reason: ItemResultReason = "details_required"
        missing: tuple[ManagerMissingInput, ...] = ("input:human_decision",)
        evidence: ManagerWorkEvidenceSnapshot | None = None
        if item.workload == "unsupported":
            disposition, reason, missing = "unsupported", "unsupported", ()
        elif _target_required(item):
            reason, missing = "target_required", ("input:target",)
        elif item.ambiguity_codes:
            pass
        elif is_plannable_item(item):
            return None  # A planned task belongs to the plan owner, not to an item result.
        elif item.kind is ManagerIntentKind.QUESTION and item.target_refs[0].startswith("store:"):
            prepared = self._work.prepare(source, context, access, item_index=item_index)
            if prepared is None:
                raise PermissionDenied("question source evidence is unavailable")
            inputs = json.loads(prepared.projection_json)["missing_inputs"]
            if inputs:
                evidence, reason, missing = prepared, "evidence_required", tuple(inputs)
            else:
                # The factual answer owner is not wired yet (K03). Close this item only.
                disposition, reason, missing = "unsupported", "owner_not_wired", ()
        else:
            # Menu/staff/case questions and confident responsibility, change and stop items have
            # no owner yet. Closing them explicitly frees the rest of the message (M1 gate).
            disposition, reason, missing = "unsupported", "owner_not_wired", ()
        repo = self._work._interpretations
        with repo._processing._session(access) as cur:
            version = repo._fence(cur, source, context, access, db_now(cur), allow_completed=True)
            current = repo._get(cur, source, replace(context, run_version=version))
            if (
                current is None
                or item_index >= len(current.items)
                or current.items[item_index] != item
            ):
                raise PermissionDenied("item result classification changed before preparation")
            now = db_now(cur)
            result = ManagerMessageItemResult(
                source.scope.tenant_id,
                source.conversation_id,
                source.message_id,
                source.owner_actor_id,
                source.claim_generation,
                item_index,
                item.kind,
                item.workload,
                disposition,
                reason,
                missing,
                (*source.basis, evidence.basis) if evidence else source.basis,
                source.digest,
                context.identity.run_id,
                cast(int, context.run_version),
                evidence.evidence_id if evidence else None,
                now,
                source.expires_at,
            )
            self.validate_in_transaction(cur, result, source, context, access)
        return result

    def validate_in_transaction(
        self,
        cur: Any,
        result: ManagerMessageItemResult,
        source: ManagerIntelligenceInput,
        context: RunContext,
        access: ConversationAccess,
    ) -> None:
        repo = self._work._interpretations
        version = repo._fence(cur, source, context, access, db_now(cur), allow_completed=True)
        current = repo._get(cur, source, replace(context, run_version=version))
        if current is None or result.item_index >= len(current.items):
            raise PermissionDenied("item result classification is unavailable")
        checked_at = db_now(cur)
        if result.created_at > checked_at or checked_at >= source.expires_at:
            raise PermissionDenied("item result private retention is stale")
        item = current.items[result.item_index]
        if (
            (
                result.tenant_id,
                result.conversation_id,
                result.message_id,
                result.owner_actor_id,
                result.claim_generation,
                result.input_sha256,
                result.producer_run_id,
                result.expires_at,
            )
            != (
                source.scope.tenant_id,
                source.conversation_id,
                source.message_id,
                source.owner_actor_id,
                source.claim_generation,
                source.digest,
                context.identity.run_id,
                source.expires_at,
            )
            or result.kind != item.kind
            or result.workload != item.workload
            or result.producer_run_version > version
            or result.created_at < current.created_at
        ):
            raise PermissionDenied("item result private source was rebound")
        if result.evidence_id is None:
            if result.basis != source.basis or (
                result.reason_code == "target_required"
                and not _target_required(item)
                or result.reason_code == "details_required"
                and not item.ambiguity_codes
                or result.reason_code == "owner_not_wired"
                and (
                    is_plannable_item(item)
                    or item.workload == "unsupported"
                    or _target_required(item)
                    or item.ambiguity_codes
                )
            ):
                raise PermissionDenied(
                    "item clarification reason differs from actual classification"
                )
            return
        cur.execute(
            "SELECT evidence_id,payload FROM agent_manager_work_evidence "
            "WHERE tenant_id=%s AND message_id=%s AND claim_generation=%s AND item_index=%s "
            "ORDER BY evidence_version DESC LIMIT 1",
            (source.scope.tenant_id, source.message_id, source.claim_generation, result.item_index),
        )
        row = cur.fetchone()
        if (
            row is None
            or str(row["evidence_id"]) != result.evidence_id
            or item.kind is not ManagerIntentKind.QUESTION
        ):
            raise ManagerContractConflict("item question evidence was superseded")
        evidence = _decode(row["payload"])
        self._work._binding(evidence, source, result.item_index)
        if evidence.scope.store_id is None:
            _, _, encoded = self._work._projection(source, context, item)
        else:
            identity = source_identity(
                context, evidence.scope.store_id, evidence.feature_id, evidence.business_date
            )
            encoded = canonical_json(
                self._work._sources.read_from_cursor(
                    cur,
                    identity,
                    cast(
                        TenantScope, GucTenantScope(access.tenant_id, access.actor_id, access.role)
                    ),
                )
            )
        if (
            encoded != evidence.projection_json
            or tuple(json.loads(encoded)["missing_inputs"]) != result.missing_inputs
            or result.basis != (*source.basis, evidence.basis)
        ):
            raise ManagerContractConflict("item question data changed before publication")
