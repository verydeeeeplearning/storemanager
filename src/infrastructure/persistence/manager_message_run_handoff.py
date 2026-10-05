"""Recover the same frozen interpretation request across allocation/link crash boundaries."""

from dataclasses import replace
from datetime import UTC, datetime
from typing import Any, cast

from src.application.run_context import RunContextResolver
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_intelligence import ManagerIntelligenceInput
from src.domain.entities.manager_intent import ManagerIntentKind
from src.domain.entities.manager_interpretation import ManagerMessageContinuation
from src.domain.entities.manager_responsibility import ManagerContractConflict, ManagerWorkScope
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerMessageRunHandoffPort, TenantScope
from src.domain.value_objects.run_state import TERMINAL_STATES
from src.infrastructure.persistence.manager_message_input import PostgresManagerMessageInputSource
from src.infrastructure.persistence.manager_plan_preparation import PostgresManagerPlanPreparer
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.manager_run_producer import PostgresManagerRunProducer


class PostgresManagerMessageRunHandoff(ManagerMessageRunHandoffPort):
    def __init__(
        self,
        inputs: PostgresManagerMessageInputSource,
        producer: PostgresManagerRunProducer,
        *,
        references: RunContextResolver | None = None,
        preparer: PostgresManagerPlanPreparer | None = None,
    ) -> None:
        self._inputs, self._producer = inputs, producer
        self._references, self._preparer = references, preparer

    @staticmethod
    def _get(cur: Any, value: ManagerIntelligenceInput) -> Any:
        cur.execute(
            "SELECT * FROM agent_manager_message_run_requests WHERE tenant_id=%s "
            "AND message_id=%s AND claim_generation=%s FOR UPDATE",
            (value.scope.tenant_id, value.message_id, value.claim_generation),
        )
        return cur.fetchone()

    def prepare(
        self,
        message_id: str,
        access: ConversationAccess,
        *,
        owner: str,
        generation: int,
        now: datetime,
    ) -> ManagerIntelligenceInput:
        with self._inputs._processing._session(access) as cur:
            snapshot = self._inputs.load_claimed_in_transaction(
                cur, message_id, access, processor_owner=owner, generation=generation, now=now
            )
            stores = snapshot.conversation.store_ids
            if access.role in {"owner", "hq_admin"}:
                store_id = None
            elif len(stores) == 1:
                store_id = stores[0]
            else:
                raise PermissionDenied("manager interpretation requires its actual actor scope")
            value = snapshot.interpretation_input(
                scope=ManagerWorkScope(access.tenant_id, store_id)
            )
            row = self._get(cur, value)
            if row is not None:
                if (
                    str(row["owner_actor_id"]) != access.actor_id
                    or row["actor_role"] != access.role
                    or row["processor_owner"] != owner
                    or row["store_id"] is not None
                    and str(row["store_id"]) != store_id
                    or (row["store_id"] is None) != (store_id is None)
                    or row["expires_at"] > snapshot.expires_at
                    or not row["prepared_at"] <= snapshot.loaded_at < row["expires_at"]
                ):
                    raise ManagerContractConflict(
                        "frozen message run request is outside current source"
                    )
                value = replace(
                    snapshot, loaded_at=row["prepared_at"], expires_at=row["expires_at"]
                ).interpretation_input(scope=value.scope)
                if value.digest != row["input_sha256"]:
                    raise ManagerContractConflict("frozen message run request source changed")
                return value
            cur.execute(
                "INSERT INTO agent_manager_message_run_requests(tenant_id,message_id,"
                "conversation_id,owner_actor_id,actor_role,processor_owner,claim_generation,"
                "store_id,input_sha256,prepared_at,expires_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    access.tenant_id,
                    message_id,
                    value.conversation_id,
                    access.actor_id,
                    access.role,
                    owner,
                    generation,
                    store_id,
                    value.digest,
                    value.now,
                    value.expires_at,
                ),
            )
            return value

    def _link(
        self, value: ManagerIntelligenceInput, run_id: str, access: ConversationAccess, owner: str
    ) -> str:
        with self._inputs._processing._session(access) as cur:
            self._inputs.validate_interpretation_in_transaction(
                cur, value, access, processor_owner=owner, now=datetime.now(UTC)
            )
            row = self._get(cur, value)
            if row is None or row["input_sha256"] != value.digest:
                raise ManagerContractConflict("frozen message run request disappeared")
            if row["run_id"] is not None:
                if str(row["run_id"]) != run_id:
                    raise ManagerContractConflict("message run link is immutable")
                return run_id
            cur.execute(
                "UPDATE agent_manager_message_run_requests SET run_id=%s "
                "WHERE tenant_id=%s AND message_id=%s AND claim_generation=%s",
                (run_id, value.scope.tenant_id, value.message_id, value.claim_generation),
            )
            return run_id

    def ensure(
        self,
        message_id: str,
        access: ConversationAccess,
        *,
        owner: str,
        generation: int,
        salt_version: str,
    ) -> str:
        value = self.prepare(
            message_id, access, owner=owner, generation=generation, now=datetime.now(UTC)
        )
        with self._inputs._processing._session(access) as cur:
            self._inputs.validate_interpretation_in_transaction(
                cur, value, access, processor_owner=owner, now=datetime.now(UTC)
            )
            row = self._get(cur, value)
            if row["run_id"] is not None:
                return str(row["run_id"])
        run = self._producer.create_interpretation(
            value, access, processor_owner=owner, salt_version=salt_version
        )
        return self._link(value, run.run_id, access, owner)

    def advance(
        self,
        message_id: str,
        access: ConversationAccess,
        *,
        owner: str,
        generation: int,
        salt_version: str,
    ) -> ManagerMessageContinuation:
        value = self.prepare(
            message_id, access, owner=owner, generation=generation, now=datetime.now(UTC)
        )
        with self._inputs._processing._session(access) as cur:
            self._inputs.validate_interpretation_in_transaction(
                cur, value, access, processor_owner=owner, now=datetime.now(UTC)
            )
            request = self._get(cur, value)
            if request is None or request["run_id"] is None:
                raise PermissionDenied("continuation requires its committed interpretation link")
            run_id = str(request["run_id"])
            cur.execute(
                "SELECT status,termination_reason,stop_requested_at FROM graph_runs "
                "WHERE tenant_id=%s AND run_id=%s AND capability='mgr01' FOR SHARE",
                (access.tenant_id, run_id),
            )
            row = cur.fetchone()
            if row is None:
                raise PermissionDenied("linked interpretation run is unavailable")
            if row["stop_requested_at"] is not None or (
                row["status"] in TERMINAL_STATES
                and (row["status"], row["termination_reason"]) != ("completed", "completed")
            ):
                return ManagerMessageContinuation("failed")
            if row["status"] != "completed":
                return ManagerMessageContinuation("waiting")
        if self._references is None or self._preparer is None:
            raise InvalidValue("completed message continuation dependencies are unavailable")
        scope = cast(TenantScope, GucTenantScope(access.tenant_id, access.actor_id, access.role))
        context = self._references.resolve_reference(run_id, scope)
        restored = self._producer.restore_interpretation(context, access)
        if restored != value:
            raise PermissionDenied("linked interpretation differs from its frozen message request")
        work = self._preparer._work
        classification = work._interpretations.for_planning(value, context, access)
        if classification is None:
            raise PermissionDenied("completed interpretation has no committed classification")
        runs, pending = [], []
        for index, item in enumerate(classification.items):
            if item.kind is not ManagerIntentKind.TASK or item.workload == "unsupported":
                pending.append(index)
                continue
            evidence = work.prepare(value, context, access, item_index=index)
            if evidence is None:
                raise PermissionDenied("supported task has no current work evidence")
            prepared = self._preparer.prepare(evidence, value, context, access)
            if prepared is None:
                pending.append(index)
                continue
            run = self._producer.create_plan(
                prepared, evidence, value, context, access, work=work, salt_version=salt_version
            )
            runs.append((index, run.run_id))
        # Allocation owns its own transactions. Do not return an apparently valid
        # batch if private source/claim was revoked during the final allocation.
        work._interpretations.for_planning(value, context, access)
        return ManagerMessageContinuation(
            "items_pending" if pending else "plans_requested", tuple(runs), tuple(pending)
        )
