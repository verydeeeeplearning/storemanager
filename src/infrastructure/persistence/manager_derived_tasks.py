"""Open a derived task: one witness, one child Case and one scoped service run (PLAN71 R2, RM-02).

An operational run (morning check, native round, scheduled follow-up) that finds work another
feature should do calls this in its own bound session. The owner's current delegation decides, so
no human acceptance record is written or borrowed. Everything that writes shares one transaction in
the lock order parent Case -> store-day gate -> child Case -> witness -> run, wake and binding. A
refused call writes nothing. The database repeats the checks that matter (delegation, the run and
store-day limits, no nesting, the exact Case and hash) in its own triggers, so a wrong application
decision cannot leave a witness behind.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any
from uuid import NAMESPACE_URL, uuid5

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.entities.manager_agent_wakeup import ManagerAgentWakeup, ManagerAgentWakeupKind
from src.domain.entities.manager_case import (
    CaseFreshness,
    ManagerCase,
    ManagerCaseKind,
    open_manager_case,
)
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_derived_task import (
    DERIVED_TASK_CASE_SOURCE_TYPE,
    DerivedTaskRefusal,
    DerivedTaskRequest,
    decide_derived_task,
    derived_case_id,
    derived_origin_hash,
    derived_source_ref,
    derived_task_id,
)
from src.domain.entities.manager_inventory import (
    APPORTION_RECEIVED_STOCK_ACTION,
    REALLOCATE_PENDING_STOCK_ACTION,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict, ManagerWorkScope
from src.domain.entities.source_event_receipt import source_payload_hash
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerRepositoryActor, RunContext
from src.domain.interfaces.ports.manager_derived_tasks import DerivedTaskResult
from src.domain.services.capability_catalog import require_runtime_capability
from src.domain.services.korea_time import kst_date
from src.domain.value_objects.manager import (
    CaseOwnerKind,
    CaseSeverity,
    DataSourceMode,
    DeliveryEvidenceLevel,
    EffectCapability,
    UserAttention,
)
from src.infrastructure.api.authz import require_store_in_scope
from src.infrastructure.persistence.delegation_policy_repository import (
    PostgresDelegationPolicyRepository,
)
from src.infrastructure.persistence.demand_ledger import LedgerWriter
from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
from src.infrastructure.persistence.manager_agent_operational_sources import (
    PostgresManagerAgentOperationalSources,
    bind_operational_actor,
)
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.manager_inventory_goals import freeze_inventory_goal
from src.infrastructure.persistence.standing_delegation import PostgresStandingDelegation
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now
from src.infrastructure.runtime.automation_worker import (
    resolve_platform_service_principal_from_cursor,
)
from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

if TYPE_CHECKING:
    from src.domain.interfaces.ports.manager_derived_tasks import ManagerDerivedTasksPort

_WITNESS = (
    "SELECT t.task_id,t.feature_id,t.work_summary,t.completion_conditions,t.child_case_id,"
    "t.inventory_demand_id,w.run_id FROM agent_manager_derived_tasks t "
    "LEFT JOIN agent_manager_wakeups w "
    "ON w.tenant_id=t.tenant_id AND w.kind='derived_task' AND w.source_id=t.task_id "
    "WHERE t.tenant_id=%s AND t.task_id=%s"
)


class PostgresManagerDerivedTasks:
    def __init__(
        self,
        sources: PostgresManagerAgentOperationalSources,
        runs: PostgresAgentRunFactory,
        *,
        retention_policy_ref: str,
        retention_seconds: int,
        salt_version: str,
        delegation: PostgresStandingDelegation,
    ) -> None:
        if not retention_policy_ref.strip() or not 3600 <= retention_seconds <= 31_536_000:
            raise InvalidValue("derived task requires bounded operational retention")
        self._sources, self._runs = sources, runs
        self._retention_ref, self._retention_seconds = retention_policy_ref, retention_seconds
        self._salt_version = salt_version
        self._delegation = delegation
        self._cases = PostgresManagerCaseRepository(sources._connect)

    @contextmanager
    def command(
        self, context: RunContext, case_id: str
    ) -> Iterator[tuple[Any, ConversationAccess, Any]]:
        """The parent run, its Case and its exact current source, verified in this transaction."""
        access = self._sources.resolve_access(context)
        store_id = context.identity.store_id
        if store_id is None:
            raise PermissionDenied("derived task requires its actual store")
        with self._sources._connect() as conn, conn.transaction():
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                require_store_in_scope(cur, access, store_id)
                # The parent of a round or morning run is locked first, then the Case.
                source = self._sources.validate_in_transaction(
                    cur, access, context, case_id=case_id, lock=True
                )
                row = PostgresManagerAgentMessages._run(
                    cur, context.identity.run_id, access.tenant_id, lock=True
                )
                if row["runtime_identity"] != asdict(context.identity):
                    raise PermissionDenied("derived task context differs from its service run")
                PostgresManagerAgentMessages._require_lease(cur, row, context)
                yield cur, access, source

    def open(
        self, context: RunContext, request: DerivedTaskRequest, tool_call_id: str
    ) -> DerivedTaskResult:
        parent_case_id = context.identity.authority_context.get("manager_case_id")
        if not isinstance(parent_case_id, str) or not parent_case_id:
            raise PermissionDenied("derived task requires its server-bound Case")
        with self.command(context, parent_case_id) as (cur, access, source):
            return self.open_in_transaction(cur, access, source, context, request, tool_call_id)

    def open_in_transaction(  # noqa: PLR0913
        self,
        cur: Any,
        access: ConversationAccess,
        source: Any,
        context: RunContext,
        request: DerivedTaskRequest,
        tool_call_id: str,
    ) -> DerivedTaskResult:
        """Open one task inside the caller's verified command transaction (see `command`).

        A plan adoption opens several tasks and cancels others in one transaction, so it calls this
        instead of `open`. A refusal writes nothing, and the caller decides whether to roll back.
        """
        task_id = derived_task_id(context.identity.tenant_id, context.identity.run_id, tool_call_id)
        cur.execute(_WITNESS, (access.tenant_id, task_id))
        existing = cur.fetchone()
        if existing is not None:
            return self._replay(existing, request)
        now = db_now(cur)
        business_date = kst_date(now)
        store_id = str(context.identity.store_id)
        self._take_store_day_gate(cur, access.tenant_id, store_id, business_date)
        delegation = self._delegation.read(
            cur,
            tenant_id=access.tenant_id,
            store_id=store_id,
            feature_ids=(request.feature_id,),
            now=now,
        ).get(request.feature_id)
        opened_in_run, opened_today = self._opened(
            cur, access.tenant_id, store_id, context.identity.run_id, business_date
        )
        decision = decide_derived_task(
            request,
            parent_source_type=source.current_case.source_type,
            opened_in_run=opened_in_run,
            opened_in_store_today=opened_today,
            delegation=delegation,
        )
        if not decision.opened or decision.delegation is None or decision.action is None:
            return DerivedTaskResult(False, decision.refusal, feature_id=request.feature_id)
        inventory_goal = None
        if request.inventory_demand_id is not None:
            inventory_goal = freeze_inventory_goal(
                cur,
                LedgerWriter(access.tenant_id, store_id, access.actor_id),
                request.inventory_demand_id,
            )
            if inventory_goal is None:
                return DerivedTaskResult(
                    False,
                    DerivedTaskRefusal.INVENTORY_TARGET_UNAVAILABLE,
                    feature_id=request.feature_id,
                )
        require_runtime_capability("mgr01", staged_admission=self._runs._staged_admission)
        principal = resolve_platform_service_principal_from_cursor(cur, access.tenant_id)
        child = self._create_child(
            cur, access, store_id, source.current_case, task_id, request, principal, now
        )
        expires_at = now + timedelta(seconds=self._retention_seconds)
        self._insert_witness(
            cur,
            access=access,
            context=context,
            task_id=task_id,
            tool_call_id=tool_call_id,
            request=request,
            decision=decision,
            child=child,
            ordinal=opened_in_run + 1,
            business_date=business_date,
            now=now,
            expires_at=expires_at,
            inventory_goal=inventory_goal,
        )
        from src.infrastructure.persistence.manager_interaction import (
            initialize_child_task_interaction,
        )

        initialize_child_task_interaction(
            cur,
            access,
            store_id=store_id,
            parent_case_id=source.current_case.case_id,
            child_case_id=child.case_id,
            expires_at=expires_at,
        )
        run_id = self._open_run(
            cur,
            access=access,
            context=context,
            task_id=task_id,
            child=child,
            principal=principal,
            business_date=business_date,
            now=now,
            expires_at=expires_at,
        )
        return DerivedTaskResult(
            True,
            None,
            task_id=task_id,
            child_case_id=child.case_id,
            run_id=run_id,
            feature_id=request.feature_id,
        )

    @staticmethod
    def _replay(existing: Any, request: DerivedTaskRequest) -> DerivedTaskResult:
        if (
            existing["feature_id"] != request.feature_id
            or existing["work_summary"] != request.work_summary
            or tuple(existing["completion_conditions"]) != request.completion_conditions
            or (str(existing["inventory_demand_id"]) if existing["inventory_demand_id"] else None)
            != request.inventory_demand_id
        ):
            raise ManagerContractConflict(
                "this tool call already opened a different task; a changed request needs a new call"
            )
        return DerivedTaskResult(
            True,
            None,
            task_id=str(existing["task_id"]),
            child_case_id=str(existing["child_case_id"]),
            run_id=None if existing["run_id"] is None else str(existing["run_id"]),
            feature_id=existing["feature_id"],
            replayed=True,
        )

    @staticmethod
    def _take_store_day_gate(cur: Any, tenant_id: str, store_id: str, business_date: date) -> None:
        """The same key the witness trigger takes, so the count below cannot go stale."""
        cur.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
            (f"{tenant_id}:derived-task-day:{store_id}:{business_date.isoformat()}",),
        )

    @staticmethod
    def _opened(
        cur: Any, tenant_id: str, store_id: str, run_id: str, business_date: date
    ) -> tuple[int, int]:
        cur.execute(
            "SELECT count(*) FILTER (WHERE parent_run_id=%s) AS in_run, count(*) AS today "
            "FROM agent_manager_derived_tasks WHERE tenant_id=%s AND store_id=%s "
            "AND business_date=%s",
            (run_id, tenant_id, store_id, business_date),
        )
        row = cur.fetchone()
        return int(row["in_run"]), int(row["today"])

    def _create_child(  # noqa: PLR0913
        self,
        cur: Any,
        access: ConversationAccess,
        store_id: str,
        parent: ManagerCase,
        task_id: str,
        request: DerivedTaskRequest,
        principal: Any,
        now: datetime,
    ) -> Any:
        """An agent-owned Case whose available effects match current delegated consumers."""
        effect = EffectCapability.READ_ONLY
        if request.feature_id == "F07" and request.inventory_demand_id is not None:
            policy = PostgresDelegationPolicyRepository.compile_for_effect_from_cursor(
                cur, tenant_id=access.tenant_id, store_id=store_id, feature_id="F07", now=now
            )
            if any(
                action in policy.allowed_a0_actions and action not in policy.forbidden_actions
                for action in (APPORTION_RECEIVED_STOCK_ACTION, REALLOCATE_PENDING_STOCK_ACTION)
            ):
                effect = EffectCapability.INTERNAL_WRITE
        ref = derived_source_ref(task_id)
        change = open_manager_case(
            case_id=derived_case_id(task_id),
            tenant_id=access.tenant_id,
            store_id=store_id,
            kind=ManagerCaseKind.TASK,
            feature_id=request.feature_id,
            primary_capability_id="mgr01",
            contributing_capability_refs=(),
            source_type=DERIVED_TASK_CASE_SOURCE_TYPE,
            source_ref=ref,
            source_fingerprint=source_payload_hash({"derived_task": task_id}),
            goal_ref=parent.goal_ref,
            title=request.work_summary,
            severity=CaseSeverity.INFO,
            user_attention=UserAttention.NONE,
            next_user_action=None,
            owner_kind=CaseOwnerKind.AGENT,
            owner_ref="manager",
            due_at=None,
            next_check_at=None,
            confidence=1.0,
            confidence_basis="delegated_derived_task",
            freshness=CaseFreshness(now, ref, now + timedelta(days=1)),
            delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
            data_source_mode=DataSourceMode.LIVE,
            effect_capability=effect,
            canonical_refs=(parent.goal_ref,),
            run_refs=(),
            approval_refs=(),
            outbox_refs=(),
            receipt_refs=(),
            evidence_refs=(ref,),
            opened_at=now,
            event_id=str(uuid5(NAMESPACE_URL, f"store-os:derived-case-event:{task_id}")),
            idempotency_key=f"derived-case:{task_id}",
            actor_type="platform_service_account",
            actor_ref=principal.principal_id,
        )
        service = ManagerRepositoryActor(
            access.tenant_id,
            principal.principal_id,
            "service",
            f"proactive-credential:{principal.credential_version}",
            now,
            principal.revocation_epoch,
        )
        # The service creates the Case; the owner's binding is restored for everything else.
        self._sources._metadata.bind_in_transaction(
            cur, ManagerWorkScope(access.tenant_id, store_id), service
        )
        created = self._cases.create_in_transaction(
            cur,
            change,
            SimpleNamespace(tenant_id=access.tenant_id),
            store_id=store_id,
        )
        bind_operational_actor(cur, access, store_id, self._sources._metadata)
        return created

    def _insert_witness(  # noqa: PLR0913
        self,
        cur: Any,
        *,
        access: ConversationAccess,
        context: RunContext,
        task_id: str,
        tool_call_id: str,
        request: DerivedTaskRequest,
        decision: Any,
        child: Any,
        ordinal: int,
        business_date: date,
        now: datetime,
        expires_at: datetime,
        inventory_goal: dict[str, Any] | None,
    ) -> None:
        cur.execute(
            "INSERT INTO agent_manager_derived_tasks(tenant_id,task_id,store_id,parent_case_id,"
            "parent_run_id,ordinal,tool_call_ref,feature_id,work_summary,completion_conditions,"
            "delegation_action,delegation_policy_refs,delegation_compiled_digest,child_case_id,"
            "acting_for_actor_id,acting_for_role,business_date,created_at,expires_at,"
            "retention_policy_ref,inventory_demand_id,inventory_target_quantity,"
            "inventory_received_at_open) VALUES "
            "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                access.tenant_id,
                task_id,
                context.identity.store_id,
                context.identity.authority_context["manager_case_id"],
                context.identity.run_id,
                ordinal,
                tool_call_id,
                request.feature_id,
                request.work_summary,
                Jsonb(list(request.completion_conditions)),
                decision.action,
                list(decision.delegation.policy_refs),
                decision.delegation.compiled_digest,
                child.case_id,
                access.actor_id,
                access.role,
                business_date,
                now,
                expires_at,
                self._retention_ref,
                inventory_goal["inventory_demand_id"] if inventory_goal else None,
                inventory_goal["inventory_target_quantity"] if inventory_goal else None,
                inventory_goal["inventory_received_at_open"] if inventory_goal else None,
            ),
        )

    def _open_run(  # noqa: PLR0913
        self,
        cur: Any,
        *,
        access: ConversationAccess,
        context: RunContext,
        task_id: str,
        child: Any,
        principal: Any,
        business_date: date,
        now: datetime,
        expires_at: datetime,
    ) -> str:
        store_id = str(context.identity.store_id)
        origin_hash = derived_origin_hash(
            task_id=task_id, parent_run_id=context.identity.run_id, business_date=business_date
        )
        digest = source_payload_hash(
            {
                "case_id": child.case_id,
                "snapshot_id": None,
                "review_hash": None,
                "source_hash": origin_hash,
                "business_date": business_date.isoformat(),
            }
        )
        wake = ManagerAgentWakeup(
            access.tenant_id,
            ManagerAgentWakeupKind.DERIVED_TASK,
            task_id,
            access.actor_id,
            access.role,
            store_id,
            digest,
            now,
            min(now + timedelta(seconds=self._sources._input_ttl_seconds), expires_at),
            subject_id=child.case_id,
            occurrence_key="once",
        )
        self._runs._create_live_from_cursor(
            cur,
            tenant_id=access.tenant_id,
            run_id=wake.run_id,
            store_id=store_id,
            actor_id=principal.principal_id,
            actor_role="platform_service_account",
            session_id=f"manager-case:{child.case_id}",
            event_id=f"manager-derived_task:{task_id}",
            capability="mgr01",
            idempotency_key=wake.idempotency_key,
            salt_version=self._salt_version,
            auth_type="platform_service_account",
            caller_actor_id=access.actor_id,
            authority_context=self._sources.authority(
                wake, principal, child.version, business_date
            ),
        )
        self._insert_wake(cur, access, wake, child.case_id, store_id, digest)
        self._insert_binding(
            cur, access, wake, child, task_id, store_id, business_date, origin_hash
        )
        return wake.run_id

    @staticmethod
    def _insert_wake(  # noqa: PLR0913
        cur: Any,
        access: ConversationAccess,
        wake: ManagerAgentWakeup,
        child_case_id: str,
        store_id: str,
        digest: str,
    ) -> None:
        cur.execute(
            "INSERT INTO agent_manager_wakeups(tenant_id,kind,source_id,subject_id,occurrence_key,"
            "store_id,acting_for_actor_id,acting_for_role,source_sha256,prepared_at,expires_at,"
            "idempotency_key,run_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                access.tenant_id,
                wake.kind.value,
                wake.source_id,
                child_case_id,
                wake.occurrence_key,
                store_id,
                access.actor_id,
                access.role,
                digest,
                wake.prepared_at,
                wake.expires_at,
                wake.idempotency_key,
                wake.run_id,
            ),
        )

    def _insert_binding(  # noqa: PLR0913
        self,
        cur: Any,
        access: ConversationAccess,
        wake: ManagerAgentWakeup,
        child: Any,
        task_id: str,
        store_id: str,
        business_date: date,
        origin_hash: str,
    ) -> None:
        cur.execute(
            "INSERT INTO agent_manager_case_run_bindings(tenant_id,run_id,case_id,store_id,"
            "derived_task_id,frozen_case_version,business_date,source_payload_sha256,"
            "retention_policy_ref,expires_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                access.tenant_id,
                wake.run_id,
                child.case_id,
                store_id,
                task_id,
                child.version,
                business_date,
                origin_hash,
                self._retention_ref,
                wake.expires_at,
            ),
        )


if TYPE_CHECKING:

    def _derived_tasks_conformance(adapter: PostgresManagerDerivedTasks) -> ManagerDerivedTasksPort:
        return adapter
