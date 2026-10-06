"""Canonical workload reads -> private versioned evidence -> revalidated model input."""

from __future__ import annotations

import json
from dataclasses import asdict, replace
from datetime import UTC, date, datetime
from typing import Any, cast
from uuid import uuid4

from psycopg.types.json import Jsonb

from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_intelligence import (
    ManagerIntelligenceInput,
    ManagerInterpretationItem,
    ManagerToolOption,
)
from src.domain.entities.manager_intent import ManagerIntentKind, intent_json_metadata
from src.domain.entities.manager_recurring_intent import is_plannable_item
from src.domain.entities.manager_responsibility import ManagerContractConflict, ManagerWorkScope
from src.domain.entities.manager_work_evidence import (
    ManagerWorkEvidenceSnapshot,
    work_evidence_digest,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import (
    ManagerWorkEvidencePort,
    RunContext,
    RuntimeIdentity,
    TenantScope,
)
from src.domain.services.manager_workload_catalog import MANAGER_WORKLOAD_ROUTES
from src.infrastructure.persistence.manager_interpretation_repository import (
    PostgresManagerInterpretationRepository,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now
from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources

_FEATURES = {"staffing": "F03", "margin": "F05", "grants": "F06"}
MANAGER_RESULT_FACTS = {
    "F03": "result:staffing_assessment",
    "F05": "result:margin_assessment",
    "F06": "result:grant_assessment",
}


def _payload(value: ManagerWorkEvidenceSnapshot) -> dict[str, Any]:
    return json.loads(json.dumps(asdict(value), default=intent_json_metadata))


def _decode(raw: dict[str, Any]) -> ManagerWorkEvidenceSnapshot:
    values = dict(raw)
    values["scope"] = ManagerWorkScope(**values["scope"])
    values["business_date"] = (
        date.fromisoformat(values["business_date"]) if values["business_date"] else None
    )
    for name in ("observed_at", "expires_at"):
        values[name] = datetime.fromisoformat(values[name])
    return ManagerWorkEvidenceSnapshot(**values)


def canonical_json(data: object) -> str:
    """Stored projection bytes; a re-read compares against exactly this encoding."""
    return json.dumps(
        data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def source_identity(
    context: RunContext, store_id: str, feature: str, business_date: date | None
) -> RuntimeIdentity:
    authority = {**context.identity.authority_context, "manager_feature_id": feature}
    if business_date is not None:
        authority["manager_business_date"] = business_date.isoformat()
    else:
        authority.pop("manager_business_date", None)
    return replace(context.identity, store_id=store_id, authority_context=authority)


class PostgresManagerWorkEvidence(ManagerWorkEvidencePort):
    def __init__(
        self,
        interpretations: PostgresManagerInterpretationRepository,
        sources: PostgresManagerWorkSources,
    ) -> None:
        self._interpretations, self._sources = interpretations, sources

    def _validate_current_source(
        self,
        cur: Any,
        source: ManagerIntelligenceInput,
        context: RunContext,
        access: ConversationAccess,
    ) -> datetime:
        """Recheck the same bound private source after the last producer run wait."""
        initial_now = db_now(cur)
        self._interpretations._inputs.validate_interpretation_in_transaction(
            cur,
            source,
            access,
            processor_owner=cast(
                str, context.identity.authority_context["manager_processor_owner"]
            ),
            now=initial_now,
        )
        checked_at = db_now(cur)
        if source.expires_at <= checked_at:
            raise PermissionDenied("work evidence private source has expired")
        return checked_at

    @staticmethod
    def _binding(
        evidence: ManagerWorkEvidenceSnapshot, source: ManagerIntelligenceInput, index: int
    ) -> None:
        if (
            evidence.conversation_id != source.conversation_id
            or evidence.message_id != source.message_id
            or evidence.owner_actor_id != source.owner_actor_id
            or evidence.scope.tenant_id != source.scope.tenant_id
            or evidence.claim_generation != source.claim_generation
            or evidence.item_index != index
            or evidence.input_sha256 != source.digest
            or evidence.expires_at != source.expires_at
        ):
            raise PermissionDenied("work evidence differs from its canonical private source")

    def _item(
        self,
        source: ManagerIntelligenceInput,
        context: RunContext,
        access: ConversationAccess,
        index: int,
        *,
        for_planning: bool = False,
    ) -> ManagerInterpretationItem:
        snapshot = (
            self._interpretations.for_planning(source, context, access)
            if for_planning
            else self._interpretations.get(source, context, access)
        )
        if snapshot is None or type(index) is not int or not 0 <= index < len(snapshot.items):
            raise PermissionDenied(
                "work planning requires its current committed classification item"
            )
        return snapshot.items[index]

    @staticmethod
    def _scope(
        source: ManagerIntelligenceInput, item: ManagerInterpretationItem
    ) -> ManagerWorkScope:
        if item.ambiguity_codes or len(item.target_refs) != 1:
            return ManagerWorkScope(source.scope.tenant_id, None)
        target = item.target_refs[0]
        if not target.startswith("store:") or target not in {
            option.reference for option in source.targets
        }:
            raise PermissionDenied("work evidence target differs from its private input")
        return ManagerWorkScope(source.scope.tenant_id, target.removeprefix("store:"))

    def _projection(
        self, source: ManagerIntelligenceInput, context: RunContext, item: ManagerInterpretationItem
    ) -> tuple[ManagerWorkScope, str, str]:
        feature = _FEATURES[item.workload]
        route = MANAGER_WORKLOAD_ROUTES[feature]
        scope = self._scope(source, item)
        if scope.store_id is None:
            data = {
                "schema_version": "manager-work-context.v1",
                "feature_id": feature,
                "business_capability_ref": route.business_capability_ref,
                "coverage": "unknown",
                "data": {"ambiguity_codes": list(item.ambiguity_codes)}
                if item.ambiguity_codes
                else {},
                "missing_inputs": ["input:human_decision"]
                if item.ambiguity_codes and len(item.target_refs) == 1
                else ["input:target"],
            }
        else:
            # Read-only projection uses actual current on-behalf/store/feature authorization.
            # It is not a fabricated frozen planning run and never enters a model or tool gateway.
            identity = source_identity(context, scope.store_id, feature, item.business_date)
            data = self._sources.read(
                identity,
                cast(
                    TenantScope,
                    GucTenantScope(scope.tenant_id, identity.actor_id, identity.actor_role),
                ),
            )
        return scope, feature, canonical_json(data)

    def prepare(
        self,
        source: ManagerIntelligenceInput,
        context: RunContext,
        access: ConversationAccess,
        *,
        item_index: int,
    ) -> ManagerWorkEvidenceSnapshot | None:
        item = self._item(source, context, access, item_index, for_planning=True)
        if item.workload == "unsupported" or (
            item.kind is not ManagerIntentKind.QUESTION and not is_plannable_item(item)
        ):
            return None
        scope, feature, encoded = self._projection(source, context, item)
        now = datetime.now(UTC)
        digest = work_evidence_digest(scope, item.business_date, encoded)
        # Current private claim fences version allocation. Source reads remain outside
        # this short write TX; planning_input independently re-reads source before use.
        with self._interpretations._processing._session(access) as cur:
            version = self._interpretations._fence(
                cur, source, context, access, now, allow_completed=True
            )
            current = self._interpretations._get(cur, source, replace(context, run_version=version))
            if current is None or current.items[item_index] != item:
                raise ManagerContractConflict(
                    "work classification changed during source preparation"
                )
            cur.execute(
                "SELECT payload FROM agent_manager_work_evidence WHERE tenant_id=%s AND "
                "message_id=%s AND claim_generation=%s AND item_index=%s ORDER BY "
                "evidence_version DESC LIMIT 1",
                (source.scope.tenant_id, source.message_id, source.claim_generation, item_index),
            )
            row = cur.fetchone()
            prior = _decode(row["payload"]) if row else None
            checked_at = self._validate_current_source(cur, source, context, access)
            if prior is not None:
                self._binding(prior, source, item_index)
            if prior is not None and prior.source_sha256 == digest:
                return prior
            snapshot = ManagerWorkEvidenceSnapshot(
                str(uuid4()),
                scope,
                source.conversation_id,
                source.message_id,
                source.owner_actor_id,
                source.claim_generation,
                item_index,
                prior.version + 1 if prior else 1,
                source.digest,
                feature,
                item.business_date,
                digest,
                encoded,
                checked_at,
                source.expires_at,
            )
            cur.execute(
                "INSERT INTO "
                "agent_manager_work_evidence(tenant_id,conversation_id,message_id,owner"
                "_actor_id,claim_generation,item_index,evidence_id,evidence_version,sou"
                "rce_sha256,payload,observed_at,expires_at) VALUES (%s,%s,%s,%s,%s,%s,%"
                "s,%s,%s,%s,%s,%s)",
                (
                    scope.tenant_id,
                    source.conversation_id,
                    source.message_id,
                    source.owner_actor_id,
                    source.claim_generation,
                    item_index,
                    snapshot.evidence_id,
                    snapshot.version,
                    digest,
                    Jsonb(_payload(snapshot)),
                    checked_at,
                    snapshot.expires_at,
                ),
            )
            return snapshot

    def planning_input(
        self,
        evidence: ManagerWorkEvidenceSnapshot,
        source: ManagerIntelligenceInput,
        context: RunContext,
        access: ConversationAccess,
    ) -> ManagerIntelligenceInput:
        self._binding(evidence, source, evidence.item_index)
        item = self._item(source, context, access, evidence.item_index, for_planning=True)
        if item.workload not in _FEATURES or (
            item.kind is not ManagerIntentKind.QUESTION and not is_plannable_item(item)
        ):
            raise PermissionDenied("work planning requires the matching supported item owner")
        scope, feature, encoded = self._projection(source, context, item)
        if (scope, feature, item.business_date, encoded, source.digest) != (
            evidence.scope,
            evidence.feature_id,
            evidence.business_date,
            evidence.projection_json,
            evidence.input_sha256,
        ):
            raise ManagerContractConflict("work source changed; prepare a fresh evidence version")
        now = datetime.now(UTC)
        with self._interpretations._processing._session(access) as cur:
            self._interpretations._fence(cur, source, context, access, now, allow_completed=True)
            checked_at = self._validate_current_source(cur, source, context, access)
            cur.execute(
                "SELECT payload FROM agent_manager_work_evidence WHERE tenant_id=%s AND "
                "evidence_id=%s AND expires_at>%s",
                (scope.tenant_id, evidence.evidence_id, checked_at),
            )
            row = cur.fetchone()
            if row is None or _decode(row["payload"]) != evidence:
                raise PermissionDenied("work evidence is outside its private stored binding")
            cur.execute(
                "SELECT max(evidence_version) n FROM agent_manager_work_evidence WHERE "
                "tenant_id=%s AND message_id=%s AND claim_generation=%s AND item_index=%s",
                (scope.tenant_id, source.message_id, source.claim_generation, evidence.item_index),
            )
            if cur.fetchone()["n"] != evidence.version:
                raise ManagerContractConflict("work evidence was superseded")
        data = json.loads(encoded)
        # Source refs/watermarks stay in the immutable snapshot/hash. One bounded
        # aggregate binds to one real basis without inventing independent refs.
        fact = json.dumps(
            {
                **{k: data[k] for k in ("feature_id", "coverage", "missing_inputs")},
                "data": {
                    k: v
                    for k, v in data["data"].items()
                    if k not in {"source_refs", "source_evidence"}
                },
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        facts = ((evidence.reference, fact),)
        if len(fact.encode()) > 2000:
            raise InvalidValue("actual work facts exceed bounded planning input")
        route = MANAGER_WORKLOAD_ROUTES[feature]
        tools: tuple[ManagerToolOption, ...] = ()
        if scope.store_id is not None and "input:date" not in data["missing_inputs"]:
            tools = (ManagerToolOption(route.context_tool, "read"),)
            if route.compute_tool:
                tools += (ManagerToolOption(route.compute_tool, "compute"),)
        return replace(
            source,
            scope=scope,
            text=item.work_summary,
            targets=tuple(
                t
                for t in source.targets
                if scope.store_id is None or t.reference == f"store:{scope.store_id}"
            ),
            basis=(*source.basis, evidence.basis),
            facts=(*source.facts, *facts),
            tools=tools,
            now=evidence.observed_at,
            expected_result_refs=(MANAGER_RESULT_FACTS[feature],),
            expires_at=min(source.expires_at, evidence.expires_at),
        )
