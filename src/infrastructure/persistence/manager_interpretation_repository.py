"""Immutable private classification with source and actual run fences in one short TX."""

from __future__ import annotations

import json
from dataclasses import asdict, replace
from datetime import UTC, date, datetime
from typing import Any

from psycopg.types.json import Jsonb

from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_intelligence import (
    ManagerIntelligenceInput,
    ManagerInterpretationItem,
)
from src.domain.entities.manager_intent import ManagerIntentKind, intent_json_metadata
from src.domain.entities.manager_interpretation import ManagerInterpretationSnapshot
from src.domain.entities.manager_recurring_intent import ManagerRecurringInterpretationItem
from src.domain.entities.manager_responsibility import ManagerContractConflict, ManagerWorkScope
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import ManagerInterpretationRepositoryPort, RunContext
from src.domain.services.approval_action_policy import ACTIVE_SNAPSHOT_SCHEMA_VERSION
from src.infrastructure.persistence.manager_message_input import PostgresManagerMessageInputSource
from src.infrastructure.persistence.manager_message_processing import (
    PostgresManagerMessageProcessingRepository,
)
from src.infrastructure.persistence.manager_recurring_metadata import decode_recurring_schedule
from src.infrastructure.persistence.wakeup_claim_repository import db_now
from src.infrastructure.runtime.manager_instructions import require_private_interpretation_context


def _payload(snapshot: ManagerInterpretationSnapshot) -> dict[str, Any]:
    raw = asdict(snapshot)
    for item in raw["items"]:
        if item["business_date"] is None:
            del item["business_date"]
    return json.loads(json.dumps(raw, default=intent_json_metadata))


def _decode(raw: dict[str, Any]) -> ManagerInterpretationSnapshot:
    values = dict(raw)
    values["scope"] = ManagerWorkScope(**values["scope"])
    items = []
    for item in values["items"]:
        interpreted = ManagerInterpretationItem(
            ManagerIntentKind(item["kind"]),
            item["workload"],
            item["work_summary"],
            tuple(item["target_refs"]),
            tuple(item["ambiguity_codes"]),
            datetime.fromisoformat(item["due_at"]) if item["due_at"] else None,
            date.fromisoformat(item["business_date"]) if item.get("business_date") else None,
        )
        if "schedule" in item:
            interpreted = ManagerRecurringInterpretationItem(
                kind=interpreted.kind,
                workload=interpreted.workload,
                work_summary=interpreted.work_summary,
                target_refs=interpreted.target_refs,
                ambiguity_codes=interpreted.ambiguity_codes,
                due_at=interpreted.due_at,
                business_date=interpreted.business_date,
                schedule=decode_recurring_schedule(item["schedule"]),
            )
        items.append(interpreted)
    values["items"] = tuple(items)
    for field in ("created_at", "expires_at"):
        values[field] = datetime.fromisoformat(values[field])
    return ManagerInterpretationSnapshot(**values)


def _validate_items(
    value: ManagerIntelligenceInput, items: tuple[ManagerInterpretationItem, ...]
) -> None:
    allowed = {target.reference for target in value.targets}
    if any(not set(item.target_refs) <= allowed for item in items):
        raise PermissionDenied("classification target is outside the verified source")
    if any(item.due_at is not None and item.due_at <= value.now for item in items):
        raise PermissionDenied("classification due date is outside its prepared input")


class PostgresManagerInterpretationRepository(ManagerInterpretationRepositoryPort):
    def __init__(
        self,
        processing: PostgresManagerMessageProcessingRepository,
        inputs: PostgresManagerMessageInputSource,
    ) -> None:
        self._processing, self._inputs = processing, inputs

    def _fence(
        self,
        cur: Any,
        value: ManagerIntelligenceInput,
        context: RunContext,
        access: ConversationAccess,
        now: datetime,
        *,
        allow_completed: bool = False,
    ) -> int:
        require_private_interpretation_context(context)
        identity, authority = context.identity, context.identity.authority_context
        owner = authority.get("manager_processor_owner")
        if (
            not isinstance(owner, str)
            or identity.tenant_id != access.tenant_id
            or identity.tenant_id != value.scope.tenant_id
            or identity.store_id != value.scope.store_id
            or identity.actor_id != access.actor_id
            or identity.actor_id != value.owner_actor_id
            or identity.caller_actor_id != access.actor_id
            or identity.actor_role != access.role
            or identity.auth_type != "on_behalf_of"
            or authority.get("manager_message_id") != value.message_id
            or authority.get("manager_claim_generation") != value.claim_generation
            or authority.get("manager_input_sha256") != value.digest
        ):
            raise PermissionDenied("classification is outside its canonical private input")
        self._inputs.validate_interpretation_in_transaction(
            cur, value, access, processor_owner=owner, now=now
        )
        cur.execute(
            "SELECT run_version FROM graph_runs WHERE tenant_id=%s AND run_id=%s "
            "AND capability='mgr01' AND snapshot_schema_version=%s "
            # A factory run stays 'created' while the tick drives its first step (0142).
            "AND ((status IN ('created','context_loading','planning','running','resuming') "
            "AND run_version=%s AND lease_owner=%s "
            "AND lease_expires_at>clock_timestamp()) OR (%s AND status='completed' "
            "AND termination_reason='completed' AND run_version>=%s "
            "AND lease_owner IS NULL AND lease_expires_at IS NULL)) "
            "AND stop_requested_at IS NULL "
            "AND runtime_identity=%s AND policy_snapshot=%s FOR SHARE",
            (
                access.tenant_id,
                identity.run_id,
                ACTIVE_SNAPSHOT_SCHEMA_VERSION,
                context.run_version,
                context.lease_owner,
                allow_completed,
                context.run_version,
                Jsonb(asdict(identity)),
                Jsonb(asdict(context.policy)),
            ),
        )
        row = cur.fetchone()
        if row is None:
            raise PermissionDenied("classification producer claim or frozen context is stale")
        return int(row["run_version"])

    @staticmethod
    def _get(
        cur: Any, value: ManagerIntelligenceInput, context: RunContext
    ) -> ManagerInterpretationSnapshot | None:
        cur.execute(
            "SELECT payload FROM agent_message_interpretations "
            "WHERE tenant_id=%s AND message_id=%s AND claim_generation=%s",
            (value.scope.tenant_id, value.message_id, value.claim_generation),
        )
        row = cur.fetchone()
        if row is None:
            return None
        saved = _decode(row["payload"])
        if (
            saved.input_sha256 != value.digest
            or saved.producer_run_id != context.identity.run_id
            or saved.scope != value.scope
            or saved.owner_actor_id != value.owner_actor_id
            or saved.conversation_id != value.conversation_id
            or saved.message_id != value.message_id
            or saved.claim_generation != value.claim_generation
            or saved.expires_at != value.expires_at
            or context.run_version is None
            or saved.producer_run_version > context.run_version
        ):
            raise ManagerContractConflict("classification source or producer was rebound")
        _validate_items(value, saved.items)
        return saved

    def get(
        self, value: ManagerIntelligenceInput, context: RunContext, access: ConversationAccess
    ) -> ManagerInterpretationSnapshot | None:
        now = datetime.now(UTC)
        with self._processing._session(access) as cur:
            self._fence(cur, value, context, access, now)
            return self._get(cur, value, context)

    def for_planning(
        self, value: ManagerIntelligenceInput, context: RunContext, access: ConversationAccess
    ) -> ManagerInterpretationSnapshot | None:
        now = datetime.now(UTC)
        with self._processing._session(access) as cur:
            version = self._fence(cur, value, context, access, now, allow_completed=True)
            return self._get(cur, value, replace(context, run_version=version))

    def save(
        self,
        value: ManagerIntelligenceInput,
        items: tuple[ManagerInterpretationItem, ...],
        context: RunContext,
        access: ConversationAccess,
    ) -> ManagerInterpretationSnapshot:
        version = context.run_version
        if type(version) is not int or version < 0 or not context.lease_owner:
            raise PermissionDenied("classification requires its actual producer claim")
        _validate_items(value, items)
        with self._processing._session(access) as cur:
            self._fence(cur, value, context, access, db_now(cur))
            existing = self._get(cur, value, context)
            if existing is not None:
                if existing.items != items:
                    raise ManagerContractConflict("immutable classification was rebound")
                return existing
            # Source/run locks precede the authoritative checkpoint timestamp.
            # The SQL trigger compares both source creation and its upper time
            # bound with this same DB clock; a host drift must not reject live work.
            snapshot = ManagerInterpretationSnapshot(
                value.scope,
                value.conversation_id,
                value.message_id,
                value.owner_actor_id,
                value.claim_generation,
                value.digest,
                context.identity.run_id,
                version,
                items,
                db_now(cur),
                value.expires_at,
            )
            cur.execute(
                "INSERT INTO agent_message_interpretations(tenant_id,conversation_id,message_id,"
                "owner_actor_id,claim_generation,input_sha256,producer_run_id,producer_run_version,"
                "payload,created_at,expires_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    value.scope.tenant_id,
                    value.conversation_id,
                    value.message_id,
                    value.owner_actor_id,
                    value.claim_generation,
                    value.digest,
                    context.identity.run_id,
                    context.run_version,
                    Jsonb(_payload(snapshot)),
                    snapshot.created_at,
                    snapshot.expires_at,
                ),
            )
            return snapshot
