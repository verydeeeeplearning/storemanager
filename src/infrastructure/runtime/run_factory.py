"""Production creation of frozen, canary-assigned agent runs."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.application.automations.create_automation_run import (
    AutomationTriggerEvent,
    CreatedAutomationRun,
    PlatformServicePrincipal,
)
from src.domain.entities.work_plan import Anchor, TriggerKind
from src.domain.errors import BudgetExhausted, InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ActionRiskTier, RuntimeIdentity, WorkflowBinding
from src.domain.services.approval_action_policy import (
    ACTIVE_SNAPSHOT_SCHEMA_VERSION,
)
from src.domain.services.capability_catalog import (
    require_agent_run_capability,
    require_runtime_capability,
    risk_tier_exceeds,
)
from src.domain.services.workflow_pattern import workflow_pattern_for
from src.infrastructure.kernel.run_state_store import _validate_snapshot_bundle
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now
from src.infrastructure.runtime.artifacts import RuntimeArtifactResolver
from src.infrastructure.runtime.automation_worker import (
    resolve_platform_service_principal_from_cursor,
)
from src.infrastructure.runtime.canary import (
    PostgresRuntimeCanaryAllocator,
    RuntimeCanaryAssignment,
    runtime_variant_from_registry,
)
from src.infrastructure.runtime.tenant_quota import reserve_run_quota_from_cursor

_SERVICE_SNAPSHOT_FIELDS = frozenset({"service_credential_version", "service_revocation_epoch"})


def _automation_authority_context_matches(frozen: object, current: Mapping[str, str | int]) -> bool:
    """Keep event identity idempotent while preserving the original credential snapshot."""

    if not isinstance(frozen, dict) or not _SERVICE_SNAPSHOT_FIELDS.issubset(frozen):
        return False
    if not _SERVICE_SNAPSHOT_FIELDS.issubset(current):
        return False
    return {key: value for key, value in frozen.items() if key not in _SERVICE_SNAPSHOT_FIELDS} == {
        key: value for key, value in current.items() if key not in _SERVICE_SNAPSHOT_FIELDS
    }


def _binding_from_cursor(
    cur: Any,
    *,
    automation: Mapping[str, Any],
    store_id: str | None,
) -> WorkflowBinding | None:
    """등록부 행이 선언을 가리키면 결속으로 옮긴다 (PLAN_61 Phase 4.6 완결).

    🔴 **`None` 이 기본이다.** 가리키지 않는 자동화(`exe01`·`mon03` 등 기존 행)는 결속
    없이 도너 그래프로 가야 한다 — 여기서 전부 결속시키면 제품의 모든 자동화가 조용히
    업무 엔진으로 방향을 튼다.

    🔒 **패턴은 선언에서 읽는다.** `automation_registry.trigger_kind`(`schedule|event`)와
    `operation_templates.trigger_kind`(`schedule|deadline|…`)는 **다른 것**을 말한다 —
    전자는 무엇이 자동화를 깨우나, 후자는 선언이 어떤 패턴인가. 겹쳐 읽으면 이벤트
    자동화가 전부 P1 이 되고, 그 오류는 실행이 성공하므로 안 터진다.
    """
    template_id = automation.get("workflow_template_id")
    version = automation.get("workflow_version")
    if template_id is None or version is None:
        # DB CHECK(`automation_registry_workflow_pair`)가 반쪽을 막지만, 그것을 여기서
        # 다시 가정하지 않는다 — 가정이 틀리면 `None` 이 아니라 예외로 드러나야 한다.
        return None
    if store_id is None:
        raise InvalidValue(
            "workflow-bound automation needs a store — a binding must name what it runs about"
        )
    # 🔴 **직접 SELECT 하지 않는다.** `operation_templates_read` 는 매장 역할을 요구하는데
    #    자율 run 의 주체는 platform service account 라 어떤 역할도 없다 — app 역할로 이
    #    표를 읽으면 언제나 0행이고, 0행은 *"선언이 없다"* 와 구별되지 않는다.
    #    `app.f61_declaration_shape` 가 **모양 셋만** 정의자 권한으로 돌려준다(0106).
    #    테넌트는 그 함수 안에서 GUC 로 묶이므로 여기서 넘기지 않는다.
    cur.execute(
        "SELECT trigger_kind, anchor, has_dependencies FROM app.f61_declaration_shape(%s, %s)",
        (str(template_id), int(version)),
    )
    declaration = cur.fetchone()
    if declaration is None:
        raise InvalidValue(
            "automation points at a declaration that does not exist "
            f"(template:{template_id}@{version})"
        )
    try:
        trigger_kind = TriggerKind(str(declaration["trigger_kind"]))
        anchor = Anchor(str(declaration["anchor"]))
    except ValueError as exc:
        raise InvalidValue("declaration trigger/anchor is outside the workflow vocabulary") from exc
    return WorkflowBinding(
        pattern_id=workflow_pattern_for(
            trigger_kind=trigger_kind,
            anchor=anchor,
            has_dependencies=bool(declaration["has_dependencies"]),
        ),
        declaration_ref=f"template:{template_id}@{version}",
        subject_ref=f"store:{store_id}",
    )


@dataclass(frozen=True)
class CreatedAgentRun:
    run_id: str
    status: str
    assignment: str
    variant_ref: str
    model_name: str
    created: bool
    execution_mode: str = "live"
    run_version: int = 0
    lease_owner: str | None = None


class PostgresAgentRunFactory:
    """Create graph run + immutable canary assignment in one transaction.

    Routing is consulted only for a genuinely new deterministic run id.  A retry
    returns the already-frozen identity/assignment even if rollout traffic changed.
    """

    def __init__(
        self,
        conn_factory: Any,
        *,
        policy_provider: Any,
        artifact_resolver: RuntimeArtifactResolver | None = None,
        staged_admission: frozenset[str] = frozenset(),
    ) -> None:
        self._connect = conn_factory
        self._policy_provider = policy_provider
        self._artifacts = artifact_resolver
        # Composition supplies this only outside production (PLAN_68 dev admission).
        self._staged_admission = staged_admission
        self._allocator = PostgresRuntimeCanaryAllocator(
            conn_factory, artifact_resolver=artifact_resolver
        )

    def create(
        self,
        *,
        tenant_id: str,
        store_id: str | None,
        actor_id: str,
        actor_role: str,
        session_id: str,
        capability: str,
        idempotency_key: str,
        salt_version: str,
        authority_context: Mapping[str, str | int] | None = None,
        workflow: WorkflowBinding | None = None,
    ) -> CreatedAgentRun:
        values = {
            "tenant_id": tenant_id,
            "store_id": store_id or "",
            "actor_id": actor_id,
            "actor_role": actor_role,
            "session_id": session_id,
            "capability": capability,
            "idempotency_key": idempotency_key,
            "salt_version": salt_version,
        }
        private_tenant_intake = (
            capability == "mgr01"
            and (authority_context or {}).get("manager_stage") == "interpret"
            and actor_role in {"owner", "hq_admin"}
            and store_id is None
        )
        required = {k: v for k, v in values.items() if k != "store_id" or not private_tenant_intake}
        if any(not value.strip() for value in required.values()):
            raise InvalidValue("agent run identity, capability, and routing salt are required")
        if capability == "mgr01" and workflow is not None:
            raise InvalidValue("private manager intake cannot borrow a business workflow")
        require_runtime_capability(capability, staged_admission=self._staged_admission)
        frozen_authority = dict(authority_context or {})
        if any(
            not isinstance(key, str)
            or not key.strip()
            or not isinstance(value, (str, int))
            or isinstance(value, bool)
            or (isinstance(value, str) and not value.strip())
            for key, value in frozen_authority.items()
        ):
            raise InvalidValue("agent run authority context must contain non-empty scalar bindings")
        run_id = str(uuid5(NAMESPACE_URL, f"store-os:run:{tenant_id}:{idempotency_key}"))
        existing = self._existing(
            tenant_id=tenant_id,
            run_id=run_id,
            store_id=store_id,
            actor_id=actor_id,
            actor_role=actor_role,
            session_id=session_id,
            capability=capability,
            idempotency_key=idempotency_key,
            auth_type="on_behalf_of",
            caller_actor_id=actor_id,
            authority_context=frozen_authority,
        )
        if existing is not None:
            return existing

        scope = GucTenantScope(tenant_id)

        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                return self._create_live_from_cursor(
                    cur,
                    tenant_id=tenant_id,
                    run_id=run_id,
                    store_id=store_id,
                    actor_id=actor_id,
                    actor_role=actor_role,
                    session_id=session_id,
                    event_id=f"event:{run_id}",
                    capability=capability,
                    idempotency_key=idempotency_key,
                    salt_version=salt_version,
                    auth_type="on_behalf_of",
                    caller_actor_id=actor_id,
                    authority_context=frozen_authority,
                    workflow=workflow,
                )

    def create_automation_run(
        self,
        *,
        event: AutomationTriggerEvent,
        principal: PlatformServicePrincipal,
        salt_version: str,
        allow_tenant_wide: bool,
    ) -> CreatedAutomationRun:
        """Create one service-owned run from a locked automation registry row."""

        idempotency_key = f"automation:{event.tenant_id}:{event.automation_id}:{event.event_id}"
        run_id = str(uuid5(NAMESPACE_URL, f"store-os:run:{event.tenant_id}:{idempotency_key}"))
        authority_context: dict[str, str | int] = {
            "authority_kind": "automation",
            "automation_id": event.automation_id,
            "source_event_id": event.event_id,
            "source_payload_ref": event.payload_ref,
            "source_payload_hash": event.payload_hash,
            "service_credential_version": principal.credential_version,
            "service_revocation_epoch": principal.revocation_epoch,
        }
        with self._connect() as conn, conn.transaction():
            GucTenantScope(event.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                current_principal = resolve_platform_service_principal_from_cursor(
                    cur, event.tenant_id
                )
                if current_principal != principal:
                    raise PermissionDenied("platform service identity changed before run creation")
                principal = current_principal
                cur.execute(
                    "SELECT id,store_id,capability,trigger_kind,event_name,"
                    "max_action_risk_tier,enabled,workflow_template_id,workflow_version "
                    "FROM automation_registry "
                    "WHERE tenant_id=%s AND id=%s FOR SHARE",
                    (event.tenant_id, event.automation_id),
                )
                automation = cur.fetchone()
                if automation is None:
                    raise PermissionDenied("automation is unavailable in tenant scope")
                if not automation["enabled"]:
                    raise PermissionDenied("disabled automation cannot create a run")
                if automation["trigger_kind"] != event.trigger_kind or (
                    event.trigger_kind == "event" and automation["event_name"] != event.event_name
                ):
                    raise InvalidValue("automation trigger does not match the event")
                store_id = (
                    str(automation["store_id"]) if automation["store_id"] is not None else None
                )
                if store_id is None and not allow_tenant_wide:
                    raise PermissionDenied("tenant-wide automation is not enabled for this worker")
                capability = str(automation["capability"])
                definition = require_agent_run_capability(capability)
                try:
                    automation_risk = ActionRiskTier(str(automation["max_action_risk_tier"]))
                except ValueError as exc:
                    raise InvalidValue("automation risk tier is invalid") from exc
                if risk_tier_exceeds(automation_risk, definition.max_risk_tier):
                    raise InvalidValue("automation risk exceeds the capability catalog")
                workflow = _binding_from_cursor(cur, automation=automation, store_id=store_id)
                created = self._create_live_from_cursor(
                    cur,
                    tenant_id=event.tenant_id,
                    run_id=run_id,
                    store_id=store_id,
                    actor_id=principal.principal_id,
                    actor_role="platform_service_account",
                    session_id=f"automation:{event.automation_id}:{event.event_id}",
                    event_id=f"automation-event:{event.automation_id}:{event.event_id}",
                    capability=capability,
                    idempotency_key=idempotency_key,
                    salt_version=salt_version,
                    auth_type="platform_service_account",
                    caller_actor_id=None,
                    authority_context=authority_context,
                    require_high_risk_hitl=(automation["max_action_risk_tier"] in {"R3", "R4"}),
                    workflow=workflow,
                )
                if created.created:
                    quota = reserve_run_quota_from_cursor(
                        cur, tenant_id=event.tenant_id, run_id=created.run_id
                    )
                    if not quota.allowed:
                        raise BudgetExhausted("tenant daily run quota is exhausted")
                    cur.execute(
                        "SELECT policy_snapshot->>'snapshot_hash' AS policy_hash "
                        "FROM graph_runs WHERE tenant_id=%s AND run_id=%s",
                        (event.tenant_id, created.run_id),
                    )
                    frozen = cur.fetchone()
                    assert frozen is not None
                    audit_id = str(
                        uuid5(
                            NAMESPACE_URL,
                            f"store-os:audit:automation-run:{event.tenant_id}:{created.run_id}",
                        )
                    )
                    cur.execute(
                        "INSERT INTO audit_log(id,tenant_id,actor_id,action,target,diff_ref) "
                        "VALUES (%s,%s,%s,'automation_run_created',%s,%s)",
                        (
                            audit_id,
                            event.tenant_id,
                            principal.principal_id,
                            created.run_id,
                            json.dumps(
                                {
                                    **authority_context,
                                    "capability": capability,
                                    "store_id": store_id,
                                    "policy_snapshot_hash": frozen["policy_hash"],
                                    "runtime_variant_ref": created.variant_ref,
                                },
                                sort_keys=True,
                                separators=(",", ":"),
                            ),
                        ),
                    )
                return CreatedAutomationRun(
                    run_id=created.run_id,
                    status=created.status,
                    assignment=created.assignment,
                    variant_ref=created.variant_ref,
                    model_name=created.model_name,
                    created=created.created,
                )

    def _create_live_from_cursor(
        self,
        cur: Any,
        *,
        tenant_id: str,
        run_id: str,
        store_id: str | None,
        actor_id: str,
        actor_role: str,
        session_id: str,
        event_id: str,
        capability: str,
        idempotency_key: str,
        salt_version: str,
        auth_type: str,
        caller_actor_id: str | None,
        authority_context: dict[str, str | int],
        require_high_risk_hitl: bool = False,
        workflow: WorkflowBinding | None = None,
    ) -> CreatedAgentRun:
        """🔴 `workflow` 는 **시작 시점에 얼린다** (PLAN_61 Phase 9.4).

        `RunStateStore.create` 는 이 값을 받을 줄 알았지만 **아무도 넘기지 않았다** —
        production 에서 결속을 쓴 run 은 0건이었다([[readers-without-a-writer]]). 이 인자가
        그 반쪽을 채운다.

        🔒 `graph_runs_workflow_triple` CHECK 이 세 칸을 함께 요구한다 — 반쪽은 DB 가 막는다.
        """
        cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (run_id,))
        cur.execute(
            "SELECT status,runtime_identity,capability,store_id FROM graph_runs "
            "WHERE tenant_id=%s AND run_id=%s FOR UPDATE",
            (tenant_id, run_id),
        )
        raced = cur.fetchone()
        if raced is not None:
            return self._validate_existing_row(
                cur,
                row=dict(raced),
                tenant_id=tenant_id,
                run_id=run_id,
                store_id=store_id,
                actor_id=actor_id,
                actor_role=actor_role,
                session_id=session_id,
                capability=capability,
                idempotency_key=idempotency_key,
                auth_type=auth_type,
                caller_actor_id=caller_actor_id,
                authority_context=authority_context,
            )
        assignment = self._allocator.plan_from_cursor(
            cur,
            tenant_id=tenant_id,
            run_id=run_id,
            capability=capability,
            salt_version=salt_version,
        )
        variant = assignment.selected
        identity = RuntimeIdentity(
            tenant_id=tenant_id,
            store_id=store_id,
            actor_id=actor_id,
            actor_role=actor_role,
            session_id=session_id,
            thread_id=f"thread:{tenant_id}:{store_id}:{session_id}",
            run_id=run_id,
            trace_id=f"trace:{run_id}",
            event_id=event_id,
            idempotency_key=idempotency_key,
            graph_version=variant.graph_version,
            executable_digest=variant.executable_digest,
            prompt_version=variant.prompt_version,
            agent_version=variant.agent_version,
            model_name=variant.model_name,
            tool_registry_version=variant.tool_registry_version,
            model_policy_version=variant.model_policy_version,
            policy_version=variant.policy_version,
            okf_commit_sha=variant.okf_commit_sha,
            ruleset_version=variant.ruleset_version,
            auth_type=auth_type,  # type: ignore[arg-type]
            caller_actor_id=caller_actor_id,
            authority_context=authority_context,
        )
        if capability == "mgr01":
            policy = self._policy_provider.snapshot_from_cursor(
                cur, identity, capability=capability, observe_now=db_now
            )
        else:
            policy = self._policy_provider.snapshot_from_cursor(
                cur, identity, capability=capability
            )
        if capability == "mgr01" and authority_context.get("manager_stage") == "plan":
            from src.infrastructure.runtime.manager_instructions import (
                require_manager_preview_policy,
            )

            require_manager_preview_policy(authority_context, policy)
        if require_high_risk_hitl and not all(
            policy.approval_thresholds.get(tier) for tier in ("R3", "R4")
        ):
            raise InvalidValue("platform high-risk run requires frozen human approval policy")
        _validate_snapshot_bundle(
            identity,
            policy,
            tenant_id=tenant_id,
            run_id=run_id,
            store_id=store_id,
        )
        cur.execute(
            "INSERT INTO graph_runs(run_id,tenant_id,store_id,run_version,status,"
            "capability,runtime_identity,policy_snapshot,snapshot_schema_version,"
            "workflow_pattern_id,workflow_declaration_ref,workflow_subject_ref,"
            "workflow_standard_refs) "
            f"VALUES (%s,%s,%s,0,'created',%s,%s,%s,{ACTIVE_SNAPSHOT_SCHEMA_VERSION},"
            "%s,%s,%s,%s) "
            "RETURNING status",
            (
                run_id,
                tenant_id,
                store_id,
                capability,
                Jsonb(asdict(identity)),
                Jsonb(asdict(policy)),
                workflow.pattern_id if workflow else None,
                workflow.declaration_ref if workflow else None,
                workflow.subject_ref if workflow else None,
                list(workflow.standard_refs) if workflow else [],
            ),
        )
        inserted = cur.fetchone()
        assert inserted is not None
        self._insert_assignment(cur, assignment)
        return CreatedAgentRun(
            run_id=run_id,
            status=str(inserted["status"]),
            assignment=assignment.assignment,
            variant_ref=assignment.selected.variant_ref,
            model_name=assignment.selected.model_name,
            created=True,
        )

    def create_shadow_candidate(
        self,
        *,
        tenant_id: str,
        store_id: str,
        capability: str,
        candidate_version: str,
        idempotency_key: str,
        job_id: str,
        worker_id: str,
        deadline_at: datetime,
    ) -> CreatedAgentRun:
        """Freeze a server-owned 0%-traffic candidate run for one golden case.

        The current golden-job lease is the only authority allowed to create or
        reclaim the shadow run.  It is never visible to the normal `/tick` queue.
        """

        values = {
            "tenant_id": tenant_id,
            "store_id": store_id,
            "capability": capability,
            "candidate_version": candidate_version,
            "idempotency_key": idempotency_key,
            "job_id": job_id,
            "worker_id": worker_id,
        }
        if any(not value.strip() for value in values.values()):
            raise InvalidValue("shadow run identity, candidate, and job claim are required")
        require_agent_run_capability(capability)
        if deadline_at.utcoffset() is None:
            raise InvalidValue("shadow run deadline must be timezone-aware")
        run_id = str(uuid5(NAMESPACE_URL, f"store-os:shadow-run:{tenant_id}:{idempotency_key}"))
        lease_owner = f"golden-eval:{job_id}:{worker_id}"
        if len(lease_owner) > 240:
            raise InvalidValue("shadow run lease owner is too long")

        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (run_id,))
                self._assert_golden_job_claim(
                    cur,
                    tenant_id=tenant_id,
                    job_id=job_id,
                    worker_id=worker_id,
                    dataset_capability=capability,
                    candidate_version=candidate_version,
                    deadline_at=deadline_at,
                )
                cur.execute(
                    "SELECT * FROM graph_runs WHERE tenant_id=%s AND run_id=%s FOR UPDATE",
                    (tenant_id, run_id),
                )
                existing = cur.fetchone()
                if existing is not None:
                    return self._claim_existing_shadow(
                        cur,
                        row=dict(existing),
                        tenant_id=tenant_id,
                        run_id=run_id,
                        store_id=store_id,
                        capability=capability,
                        candidate_version=candidate_version,
                        idempotency_key=idempotency_key,
                        lease_owner=lease_owner,
                        deadline_at=deadline_at,
                    )

                cur.execute(
                    "SELECT version,model_name,status,traffic_percent,version_bundle,created_at "
                    "FROM model_versions WHERE tenant_id=%s AND capability=%s "
                    "AND version=%s AND status='candidate' FOR SHARE",
                    (tenant_id, capability, candidate_version),
                )
                candidate_row = cur.fetchone()
                if candidate_row is None:
                    raise InvalidValue("shadow evaluation requires a registered candidate")
                candidate = runtime_variant_from_registry(dict(candidate_row))
                cur.execute(
                    "SELECT version,model_name,status,traffic_percent,version_bundle,created_at "
                    "FROM model_versions WHERE tenant_id=%s AND capability=%s "
                    "AND status='known_good' ORDER BY traffic_percent DESC,created_at DESC,id DESC "
                    "LIMIT 2 FOR SHARE",
                    (tenant_id, capability),
                )
                baselines = cur.fetchall()
                if not baselines:
                    raise InvalidValue("shadow evaluation requires a known-good baseline")
                baseline = runtime_variant_from_registry(dict(baselines[0]))
                if self._artifacts is not None:
                    self._artifacts.require(
                        capability,
                        candidate,
                        artifact_ref=candidate.variant_ref,
                    )
                    self._artifacts.require(
                        capability,
                        baseline,
                        artifact_ref=baseline.variant_ref,
                    )
                if candidate.digest == baseline.digest:
                    raise InvalidValue("shadow candidate must differ from known-good")
                identity = RuntimeIdentity(
                    tenant_id=tenant_id,
                    store_id=store_id,
                    actor_id="system:golden-eval",
                    actor_role="system",
                    session_id=f"golden-eval:{job_id}",
                    thread_id=f"thread:{tenant_id}:{store_id}:golden-eval:{job_id}",
                    run_id=run_id,
                    trace_id=f"trace:{run_id}",
                    event_id=f"event:{run_id}",
                    idempotency_key=idempotency_key,
                    graph_version=candidate.graph_version,
                    executable_digest=candidate.executable_digest,
                    prompt_version=candidate.prompt_version,
                    agent_version=candidate.agent_version,
                    model_name=candidate.model_name,
                    tool_registry_version=candidate.tool_registry_version,
                    model_policy_version=candidate.model_policy_version,
                    policy_version=candidate.policy_version,
                    okf_commit_sha=candidate.okf_commit_sha,
                    ruleset_version=candidate.ruleset_version,
                    auth_type="platform_service_account",
                )
                policy = self._policy_provider.snapshot_from_cursor(
                    cur, identity, capability=capability
                )
                _validate_snapshot_bundle(
                    identity,
                    policy,
                    tenant_id=tenant_id,
                    run_id=run_id,
                    store_id=store_id,
                )
                cur.execute(
                    "INSERT INTO graph_runs(run_id,tenant_id,store_id,run_version,status,"
                    "capability,runtime_identity,policy_snapshot,snapshot_schema_version,"
                    "execution_mode,lease_owner,lease_expires_at) "
                    "VALUES (%s,%s,%s,1,'running',%s,%s,%s,"
                    f"{ACTIVE_SNAPSHOT_SCHEMA_VERSION},'shadow',%s,%s)",
                    (
                        run_id,
                        tenant_id,
                        store_id,
                        capability,
                        Jsonb(asdict(identity)),
                        Jsonb(asdict(policy)),
                        lease_owner,
                        deadline_at,
                    ),
                )
                assignment = RuntimeCanaryAssignment(
                    tenant_id=tenant_id,
                    run_id=run_id,
                    capability=capability,
                    assignment="candidate",
                    bucket=(
                        int.from_bytes(
                            hashlib.sha256(
                                f"{tenant_id}:{run_id}:{capability}:golden-shadow-v1".encode()
                            ).digest()[:8],
                            "big",
                        )
                        % 10_000
                    ),
                    rollout_percent=0,
                    salt_version="golden-shadow-v1",
                    baseline=baseline,
                    candidate=candidate,
                    selected=candidate,
                )
                self._insert_assignment(cur, assignment)
        return CreatedAgentRun(
            run_id=run_id,
            status="running",
            assignment="candidate",
            variant_ref=candidate_version,
            model_name=candidate.model_name,
            created=True,
            execution_mode="shadow",
            run_version=1,
            lease_owner=lease_owner,
        )

    @staticmethod
    def _assert_golden_job_claim(
        cur: Any,
        *,
        tenant_id: str,
        job_id: str,
        worker_id: str,
        dataset_capability: str,
        candidate_version: str,
        deadline_at: datetime,
    ) -> None:
        cur.execute(
            "SELECT capability,candidate_version,deadline_at FROM golden_eval_jobs "
            "WHERE tenant_id=%s AND job_id=%s AND status='running' AND lease_owner=%s "
            "AND lease_expires_at>now() AND deadline_at>now() FOR UPDATE",
            (tenant_id, job_id, worker_id),
        )
        job = cur.fetchone()
        if job is None:
            raise PermissionError("shadow run requires the active golden-job lease")
        if (
            job["capability"] != dataset_capability
            or job["candidate_version"] != candidate_version
            or job["deadline_at"] != deadline_at
        ):
            raise InvalidValue("shadow run request differs from the frozen golden job")

    def _claim_existing_shadow(
        self,
        cur: Any,
        *,
        row: dict[str, Any],
        tenant_id: str,
        run_id: str,
        store_id: str,
        capability: str,
        candidate_version: str,
        idempotency_key: str,
        lease_owner: str,
        deadline_at: datetime,
    ) -> CreatedAgentRun:
        identity = row["runtime_identity"]
        if isinstance(identity, str):
            identity = json.loads(identity)
        if (
            row.get("execution_mode") != "shadow"
            or str(row.get("store_id")) != store_id
            or row.get("capability") != capability
            or identity.get("tenant_id") != tenant_id
            or identity.get("idempotency_key") != idempotency_key
            or identity.get("auth_type") != "platform_service_account"
            or identity.get("actor_id") != "system:golden-eval"
        ):
            raise InvalidValue("shadow run replay changed frozen authority")
        cur.execute(
            "SELECT assignment,selected_variant FROM runtime_canary_assignments "
            "WHERE tenant_id=%s AND run_id=%s",
            (tenant_id, run_id),
        )
        frozen = cur.fetchone()
        if frozen is None:
            raise InvalidValue("shadow run has no frozen candidate assignment")
        selected = frozen["selected_variant"]
        if isinstance(selected, str):
            selected = json.loads(selected)
        if frozen["assignment"] != "candidate" or selected.get("variant_ref") != candidate_version:
            raise InvalidValue("shadow run differs from the requested candidate")
        status = str(row["status"])
        run_version = int(row["run_version"])
        owner = row.get("lease_owner")
        terminal_statuses = {
            "completed",
            "failed",
            "timed_out",
            "budget_exhausted",
            "cancelled",
            "approval_rejected",
            "policy_denied",
            "model_blocked",
            "policy_drift",
        }
        if status not in terminal_statuses:
            if owner != lease_owner:
                cur.execute(
                    "UPDATE graph_runs SET lease_owner=%s,lease_expires_at=%s,"
                    "run_version=run_version+1,updated_at=now() "
                    "WHERE tenant_id=%s AND run_id=%s AND execution_mode='shadow' "
                    "RETURNING run_version",
                    (lease_owner, deadline_at, tenant_id, run_id),
                )
                claimed = cur.fetchone()
                assert claimed is not None
                run_version = int(claimed["run_version"])
            else:
                cur.execute(
                    "UPDATE graph_runs SET lease_expires_at=%s,updated_at=now() "
                    "WHERE tenant_id=%s AND run_id=%s",
                    (deadline_at, tenant_id, run_id),
                )
        return CreatedAgentRun(
            run_id=run_id,
            status=status,
            assignment="candidate",
            variant_ref=candidate_version,
            model_name=str(selected["model_name"]),
            created=False,
            execution_mode="shadow",
            run_version=run_version,
            lease_owner=lease_owner if status == "running" else None,
        )

    def _existing(
        self,
        *,
        tenant_id: str,
        run_id: str,
        store_id: str | None,
        actor_id: str,
        actor_role: str,
        session_id: str,
        capability: str,
        idempotency_key: str,
        auth_type: str,
        caller_actor_id: str | None,
        authority_context: dict[str, str | int],
    ) -> CreatedAgentRun | None:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT status,runtime_identity,capability,store_id,execution_mode "
                    "FROM graph_runs "
                    "WHERE tenant_id=%s AND run_id=%s",
                    (tenant_id, run_id),
                )
                row = cur.fetchone()
                if row is None:
                    return None
                return self._validate_existing_row(
                    cur,
                    row=dict(row),
                    tenant_id=tenant_id,
                    run_id=run_id,
                    store_id=store_id,
                    actor_id=actor_id,
                    actor_role=actor_role,
                    session_id=session_id,
                    capability=capability,
                    idempotency_key=idempotency_key,
                    auth_type=auth_type,
                    caller_actor_id=caller_actor_id,
                    authority_context=authority_context,
                )

    @staticmethod
    def _validate_existing_row(
        cur: Any,
        *,
        row: dict[str, Any],
        tenant_id: str,
        run_id: str,
        store_id: str | None,
        actor_id: str,
        actor_role: str,
        session_id: str,
        capability: str,
        idempotency_key: str,
        auth_type: str,
        caller_actor_id: str | None,
        authority_context: dict[str, str | int],
    ) -> CreatedAgentRun:
        identity = row["runtime_identity"]
        if isinstance(identity, str):
            identity = json.loads(identity)
        existing_context = identity.get("authority_context") or {}
        context_matches = existing_context == authority_context
        if (
            auth_type == "platform_service_account"
            and authority_context.get("authority_kind") == "automation"
        ):
            context_matches = _automation_authority_context_matches(
                existing_context, authority_context
            )
        if (
            (str(row["store_id"]) if row["store_id"] is not None else None) != store_id
            or row["capability"] != capability
            or identity.get("tenant_id") != tenant_id
            or identity.get("actor_id") != actor_id
            or identity.get("actor_role") != actor_role
            or identity.get("session_id") != session_id
            or identity.get("idempotency_key") != idempotency_key
            or identity.get("auth_type") != auth_type
            or identity.get("caller_actor_id") != caller_actor_id
            or not context_matches
        ):
            raise InvalidValue("agent run idempotency key was reused with different authority")
        cur.execute(
            "SELECT assignment,selected_variant FROM runtime_canary_assignments "
            "WHERE tenant_id=%s AND run_id=%s",
            (tenant_id, run_id),
        )
        frozen = cur.fetchone()
        if frozen is None:
            raise InvalidValue("existing agent run has no frozen runtime assignment")
        selected = frozen["selected_variant"]
        if isinstance(selected, str):
            selected = json.loads(selected)
        if any(
            identity.get(field) != selected.get(field)
            for field in (
                "graph_version",
                "executable_digest",
                "prompt_version",
                "agent_version",
                "model_name",
                "tool_registry_version",
                "model_policy_version",
                "policy_version",
                "okf_commit_sha",
                "ruleset_version",
            )
        ):
            raise InvalidValue("existing run identity differs from canary assignment")
        return CreatedAgentRun(
            run_id=run_id,
            status=str(row["status"]),
            assignment=str(frozen["assignment"]),
            variant_ref=str(selected["variant_ref"]),
            model_name=str(selected["model_name"]),
            created=False,
            execution_mode=str(row.get("execution_mode") or "live"),
        )

    @staticmethod
    def _insert_assignment(cur: Any, assignment: RuntimeCanaryAssignment) -> None:
        assignment_id = str(
            uuid5(
                NAMESPACE_URL,
                f"store-os:canary:{assignment.tenant_id}:{assignment.run_id}",
            )
        )
        cur.execute(
            "INSERT INTO runtime_canary_assignments("
            "id,tenant_id,run_id,capability,assignment,bucket,rollout_percent,"
            "salt_version,baseline_variant,candidate_variant,selected_variant,"
            "selected_variant_hash) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                assignment_id,
                assignment.tenant_id,
                assignment.run_id,
                assignment.capability,
                assignment.assignment,
                assignment.bucket,
                assignment.rollout_percent,
                assignment.salt_version,
                Jsonb(asdict(assignment.baseline)),
                Jsonb(asdict(assignment.candidate)) if assignment.candidate is not None else None,
                Jsonb(asdict(assignment.selected)),
                assignment.selected.digest,
            ),
        )
