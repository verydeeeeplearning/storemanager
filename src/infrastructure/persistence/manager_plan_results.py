"""Immutable private plan candidate checkpoint, distinct from Decision/accepted work."""

import json
from dataclasses import asdict
from datetime import datetime
from typing import Any

from psycopg.types.json import Jsonb

from src.domain.entities.manager_conversation import ConversationAccess, _require_claim
from src.domain.entities.manager_intelligence import ManagerNextActionCandidate
from src.domain.entities.manager_intent import intent_json_metadata
from src.domain.entities.manager_next_action import NextActionKind
from src.domain.entities.manager_plan_preparation import ManagerPlanPreparation
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import ManagerPlanResultsPort, RunContext
from src.infrastructure.persistence.manager_plan_source import PostgresManagerPlanSource
from src.infrastructure.persistence.wakeup_claim_repository import db_now


def _payload(candidate: ManagerNextActionCandidate) -> dict[str, Any]:
    return json.loads(json.dumps(asdict(candidate), default=intent_json_metadata))


def _decode(raw: dict[str, Any]) -> ManagerNextActionCandidate:
    value = dict(raw)
    value["action_kind"] = NextActionKind(value["action_kind"])
    for name in ("basis_refs", "missing_inputs"):
        value[name] = tuple(value[name])
    value["next_check_at"] = (
        datetime.fromisoformat(value["next_check_at"]) if value["next_check_at"] else None
    )
    return ManagerNextActionCandidate(**value)


class PostgresManagerPlanResults(ManagerPlanResultsPort):
    def __init__(self, source: PostgresManagerPlanSource) -> None:
        self._source = source

    def _claim(
        self,
        cur: Any,
        prepared: ManagerPlanPreparation,
        context: RunContext,
        access: ConversationAccess,
        *,
        allow_completed: bool = False,
    ) -> None:
        now = db_now(cur)
        _, receipt = self._source._preparer._work._interpretations._processing._locked_processing(
            cur, prepared.input.message_id, access, now
        )
        self._source._fence(cur, context, access, allow_completed=allow_completed)
        # The first SQL predicate can be evaluated before its row-lock wait. The
        # same existing predicate is fresh once this transaction holds the lock.
        self._source._fence(cur, context, access, allow_completed=allow_completed)
        now = db_now(cur)
        _require_claim(
            receipt,
            str(context.identity.authority_context["manager_processor_owner"]),
            prepared.input.claim_generation,
            now,
        )
        if prepared.input.expires_at <= now:
            raise PermissionDenied("private plan source retention expired")

    def for_publication(
        self, context: RunContext, access: ConversationAccess
    ) -> tuple[ManagerPlanPreparation, ManagerNextActionCandidate, datetime]:
        prepared = self._source.for_publication(context, access)
        repository = self._source._preparer._work._interpretations
        with repository._processing._session(access) as cur:
            self._claim(cur, prepared, context, access, allow_completed=True)
            candidate = self._get(cur, prepared, context)
            if candidate is None:
                raise PermissionDenied("private plan candidate is unavailable for publication")
            cur.execute(
                "SELECT created_at FROM agent_manager_plan_results "  # Private metadata only.
                "WHERE (tenant_id,run_id)=(%s,%s)",
                (context.identity.tenant_id, context.identity.run_id),
            )
            return prepared, candidate, cur.fetchone()["created_at"]

    @staticmethod
    def _validate(
        prepared: ManagerPlanPreparation, candidate: ManagerNextActionCandidate, context: RunContext
    ) -> None:
        value = prepared.input
        options = {tool.name: tool.kind for tool in value.tools}
        if (
            not set(candidate.basis_refs) <= {basis.evidence_ref for basis in value.basis}
            or candidate.expected_result_ref not in value.expected_result_refs
        ):
            raise PermissionDenied("private plan candidate has unavailable source/result")
        if candidate.action_kind in {NextActionKind.READ, NextActionKind.COMPUTE} and (
            options.get(candidate.tool_name or "") != candidate.action_kind.value
            or candidate.arguments
            or context.policy.allowed_tools.get(candidate.tool_name or "")
            != ("R0" if candidate.action_kind is NextActionKind.READ else "R2")
        ):
            raise PermissionDenied("private plan candidate exceeds its frozen tool options")
        if candidate.next_check_at is not None and candidate.next_check_at <= value.now:
            raise PermissionDenied("private plan recheck time is outside its prepared input")

    @staticmethod
    def _get(
        cur: Any, prepared: ManagerPlanPreparation, context: RunContext
    ) -> ManagerNextActionCandidate | None:
        cur.execute(
            "SELECT * FROM agent_manager_plan_results WHERE tenant_id=%s AND run_id=%s",
            (context.identity.tenant_id, context.identity.run_id),
        )
        row = cur.fetchone()
        if row is None:
            return None
        if (
            row["input_sha256"] != prepared.input.digest
            or row["preview_hash"] != prepared.preview_hash
            or row["producer_run_version"] > context.run_version
        ):
            raise ManagerContractConflict("stored private plan provenance was rebound")
        candidate = _decode(row["payload"])
        PostgresManagerPlanResults._validate(prepared, candidate, context)
        return candidate

    def get(
        self, prepared: ManagerPlanPreparation, context: RunContext, access: ConversationAccess
    ) -> ManagerNextActionCandidate | None:
        if self._source.restore(context, access) != prepared:
            raise ManagerContractConflict("private plan preparation changed")
        repository = self._source._preparer._work._interpretations
        with repository._processing._session(access) as cur:
            self._claim(cur, prepared, context, access)
            return self._get(cur, prepared, context)

    def save(
        self,
        prepared: ManagerPlanPreparation,
        candidate: ManagerNextActionCandidate,
        context: RunContext,
        access: ConversationAccess,
    ) -> ManagerNextActionCandidate:
        self._validate(prepared, candidate, context)
        if self._source.restore(context, access) != prepared:
            raise ManagerContractConflict("private plan preparation changed")
        repository = self._source._preparer._work._interpretations
        with repository._processing._session(access) as cur:
            self._claim(cur, prepared, context, access)
            existing = self._get(cur, prepared, context)
            if existing is not None:
                if existing != candidate:
                    raise ManagerContractConflict("immutable private plan candidate was rebound")
                return existing
            cur.execute(
                "INSERT INTO agent_manager_plan_results(tenant_id,run_id,conversation"
                "_id,message_id,owner_actor_id,claim_generation,input_sha256,preview_"
                "hash,producer_run_version,payload,expires_at) VALUES (%s,%s,%s,%s,%s"
                ",%s,%s,%s,%s,%s,%s)",
                (
                    access.tenant_id,
                    context.identity.run_id,
                    prepared.input.conversation_id,
                    prepared.input.message_id,
                    access.actor_id,
                    prepared.input.claim_generation,
                    prepared.input.digest,
                    prepared.preview_hash,
                    context.run_version,
                    Jsonb(_payload(candidate)),
                    prepared.input.expires_at,
                ),
            )
            return candidate
