"""Server-owned dispatch boundary for approval-bound aggregate saga steps."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any, Protocol

from psycopg import Connection
from psycopg.rows import dict_row

from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.approval_action_policy import ACTIVE_SNAPSHOT_SCHEMA_VERSION
from src.domain.services.approval_proposal_identity import (
    AGENT_PROPOSER_ACTOR_ID,
    is_agent_proposer_actor,
)
from src.domain.services.staff_contact_delivery import (
    STAFF_CONTACT_DELIVERY_SCHEMA,
    STAFF_CONTACT_DELIVERY_TOOL,
    STAFF_CONTACT_PREPARE_TOOL,
)
from src.infrastructure.governance.consent import lock_consent_subject
from src.infrastructure.outbox.aggregate_saga import (
    AggregateSagaConflict,
    ClaimedApprovedActionStep,
    PostgresAggregateSagaService,
)
from src.infrastructure.persistence.manager_staff_contact import PostgresManagerStaffContacts

ConnFactory = Callable[[], Connection]
AggregateHandler = Callable[[ClaimedApprovedActionStep, Any], str]


class AggregateDispatchAuthorizationDenied(PermissionError):
    """Current dispatch authority no longer permits the frozen effect."""


class AggregateDispatchDeferred(RuntimeError):
    """The approved effect is held (quiet hours); nothing started and it must stay claimable."""


class AggregateRetryableDispatchError(RuntimeError):
    """The handler proved that no external effect was accepted; retry is safe."""


class AggregatePermanentDispatchError(RuntimeError):
    """The handler proved that no external effect was accepted; retry is forbidden."""


@dataclass(frozen=True)
class AggregateSagaToolSpec:
    """Immutable server-owned binding for one exact child-effect contract."""

    tool_name: str
    tool_schema_hash: str
    risk_tier: str
    handler: AggregateHandler
    consent_purpose: str | None = None
    consent_channel: str | None = None
    policy_tool_name: str | None = None

    def __post_init__(self) -> None:
        for value, field in (
            (self.tool_name, "tool_name"),
            (self.tool_schema_hash, "tool_schema_hash"),
            (self.risk_tier, "risk_tier"),
        ):
            if not value.strip():
                raise ValueError(f"aggregate tool {field} must be non-empty")
        if self.risk_tier not in {"R2", "R3", "R4"}:
            raise ValueError("aggregate tool risk_tier must be R2, R3, or R4")
        if not callable(self.handler):
            raise ValueError("aggregate tool handler must be callable")
        if (self.consent_purpose is None) != (self.consent_channel is None):
            raise ValueError("aggregate consent purpose and channel must be configured together")
        for consent_value in (self.consent_purpose, self.consent_channel):
            if consent_value is not None and not consent_value.strip():
                raise ValueError("aggregate consent fields must be non-empty")
        if self.policy_tool_name is not None and not self.policy_tool_name.strip():
            raise ValueError("aggregate policy tool name must be non-empty")

    @property
    def key(self) -> tuple[str, str, str]:
        return self.tool_name, self.tool_schema_hash, self.risk_tier


class AggregateSagaToolRegistry:
    """Exact-match registry; an absent binding is a permanent fail-closed denial."""

    def __init__(self, specs: Iterable[AggregateSagaToolSpec] = ()) -> None:
        bindings: dict[tuple[str, str, str], AggregateSagaToolSpec] = {}
        for spec in specs:
            if spec.key in bindings:
                raise ValueError("duplicate aggregate saga tool binding")
            bindings[spec.key] = spec
        self._bindings = bindings

    def resolve(self, claim: ClaimedApprovedActionStep) -> AggregateSagaToolSpec | None:
        return self._bindings.get((claim.tool_name, claim.tool_schema_hash, claim.risk_tier))

    def extended(self, specs: Iterable[AggregateSagaToolSpec]) -> AggregateSagaToolRegistry:
        return AggregateSagaToolRegistry((*self._bindings.values(), *specs))

    @property
    def registered_keys(self) -> tuple[tuple[str, str, str], ...]:
        return tuple(sorted(self._bindings))


class AggregateDispatchAuthorizer(Protocol):
    def authorize(
        self,
        claim: ClaimedApprovedActionStep,
        scope: Any,
        spec: AggregateSagaToolSpec,
        *,
        step_row: dict[str, Any],
    ) -> None: ...


@dataclass(frozen=True)
class _BoundAuthorizationGuard:
    authorizer: AggregateDispatchAuthorizer
    claim: ClaimedApprovedActionStep
    scope: Any
    spec: AggregateSagaToolSpec

    def __call__(self, step_row: dict[str, Any]) -> None:
        self.authorizer.authorize(
            self.claim,
            self.scope,
            self.spec,
            step_row=step_row,
        )

    def lock_prefix_in_transaction(self, cur: Any) -> None:
        lock_prefix = getattr(self.authorizer, "lock_prefix_from_cursor", None)
        if callable(lock_prefix):
            lock_prefix(cur, self.claim, self.spec)

    def authorize_in_transaction(self, cur: Any, step_row: dict[str, Any]) -> None:
        authorize_from_cursor = getattr(self.authorizer, "authorize_from_cursor", None)
        if callable(authorize_from_cursor):
            authorize_from_cursor(
                cur,
                self.claim,
                self.scope,
                self.spec,
                step_row=step_row,
            )
            return
        self(step_row)


class PostgresAggregateDispatchAuthorizer:
    """Recheck frozen authority and current safety immediately before dispatch."""

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        manager_contact_owner: PostgresManagerStaffContacts | None = None,
    ) -> None:
        if manager_contact_owner is not None and not isinstance(
            manager_contact_owner, PostgresManagerStaffContacts
        ):
            raise TypeError("contact dispatch requires its concrete current source owner")
        self._connect = conn_factory
        self._contact_owner = manager_contact_owner

    def lock_prefix_from_cursor(
        self, cur: Any, claim: ClaimedApprovedActionStep, spec: AggregateSagaToolSpec
    ) -> None:
        if spec.tool_name == STAFF_CONTACT_DELIVERY_TOOL and self._contact_owner is not None:
            try:
                self._contact_owner.lock_case_for_dispatch_in_transaction(
                    cur, tenant_id=claim.tenant_id, approval_id=claim.approval_request_id
                )
            except (ManagerContractConflict, InvalidValue, PermissionDenied) as exc:
                raise AggregateDispatchAuthorizationDenied(
                    "aggregate_contact_source_unavailable"
                ) from exc

    def authorize(
        self,
        claim: ClaimedApprovedActionStep,
        scope: Any,
        spec: AggregateSagaToolSpec,
        *,
        step_row: dict[str, Any],
    ) -> None:
        if claim.tenant_id != str(scope.tenant_id):
            raise AggregateDispatchAuthorizationDenied("aggregate_tenant_scope_mismatch")
        if (
            str(step_row.get("tool_name")) != spec.tool_name
            or str(step_row.get("tool_schema_hash")) != spec.tool_schema_hash
            or str(step_row.get("risk_tier")) != spec.risk_tier
        ):
            raise AggregateDispatchAuthorizationDenied("aggregate_registry_binding_mismatch")

        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self.lock_prefix_from_cursor(cur, claim, spec)
                self.authorize_from_cursor(
                    cur,
                    claim,
                    scope,
                    spec,
                    step_row=step_row,
                )

    def authorize_from_cursor(
        self,
        cur: Any,
        claim: ClaimedApprovedActionStep,
        scope: Any,
        spec: AggregateSagaToolSpec,
        *,
        step_row: dict[str, Any],
    ) -> None:
        """Authorize under the saga claim transaction's dispatch-start lock."""

        if claim.tenant_id != str(scope.tenant_id):
            raise AggregateDispatchAuthorizationDenied("aggregate_tenant_scope_mismatch")
        if (
            str(step_row.get("tool_name")) != spec.tool_name
            or str(step_row.get("tool_schema_hash")) != spec.tool_schema_hash
            or str(step_row.get("risk_tier")) != spec.risk_tier
        ):
            raise AggregateDispatchAuthorizationDenied("aggregate_registry_binding_mismatch")
        cur.execute(
            "SELECT approval.tenant_id,approval.store_id,approval.requester_actor_id,"
            "approval.auth_type,approval.caller_actor_id,"
            "approval.required_role,approval.action_risk_tier,approval.decided_by,"
            "run.snapshot_schema_version,run.runtime_identity,run.policy_snapshot,"
            "run.capability,policy.allowed_tools,policy.effect_kill_switch,"
            "(approval.manager_contact_preview IS NOT NULL "
            "OR approval.manager_contact_semantic_hash IS NOT NULL "
            "OR COALESCE(approval.preview_ref,'') LIKE 'manager-contact:%%' "
            "OR approval.target_kind='schedule_vacancy_inquire' "
            "OR step.tool_name='manager_vacancy_contact') "
            "AS manager_contact_marked "
            "FROM approval_requests approval JOIN approved_action_steps step "
            "ON step.tenant_id=approval.tenant_id AND step.approval_request_id=approval.id "
            "JOIN outbox ON outbox.tenant_id=step.tenant_id "
            "AND outbox.id=step.aggregate_outbox_id AND outbox.approval_request_id=approval.id "
            "JOIN graph_runs run "
            "ON run.tenant_id=approval.tenant_id AND run.run_id=approval.run_id "
            "JOIN tenant_policies policy ON policy.tenant_id=approval.tenant_id "
            "WHERE approval.tenant_id=%s AND approval.id=%s "
            "AND step.step_id=%s AND step.aggregate_outbox_id=%s "
            "AND outbox.job_type='aggregate_saga' "
            "AND approval.status='approved' AND run.status='completed' "
            "AND run.stop_requested_at IS NULL "
            "FOR SHARE OF approval,run,policy",
            (
                scope.tenant_id,
                claim.approval_request_id,
                claim.step_id,
                claim.aggregate_outbox_id,
            ),
        )
        row = cur.fetchone()
        if row is None:
            raise AggregateDispatchAuthorizationDenied("aggregate_execution_authority_unavailable")
        if row.get("manager_contact_marked") is not False:
            # The only enabled contact effect is the native staff contact. An old inquiry
            # envelope (or any other marked envelope) has no current-source owner and is denied.
            if spec.tool_name != STAFF_CONTACT_DELIVERY_TOOL:
                raise AggregateDispatchAuthorizationDenied(
                    "aggregate_manager_contact_dispatch_not_enabled"
                )
            self._authorize_native_staff_contact(cur, row, claim, spec, step_row)
            return
        self._validate_frozen_and_current_tool(row, claim, spec)
        self._validate_safety_overlay(cur, row, claim, spec)
        self._validate_current_approver(cur, row)
        self._validate_current_requester(cur, row)
        self._validate_consent(cur, claim, spec)

    def _authorize_native_staff_contact(
        self,
        cur: Any,
        row: dict[str, Any],
        claim: ClaimedApprovedActionStep,
        spec: AggregateSagaToolSpec,
        step_row: dict[str, Any],
    ) -> None:
        """Native staff contact: the approval row, its grant and the exact preparation decide.

        The producer run is a service run that completed before the human decision, so the
        automation-registry and frozen-tool checks of resumed graphs do not apply. The tenant
        kill switch, the tool being currently allowed, the revocation overlay, the approver's
        current membership and every source binding are still rechecked here.
        """
        if (
            self._contact_owner is None
            or row.get("manager_contact_marked") is not True
            or spec.tool_schema_hash != STAFF_CONTACT_DELIVERY_SCHEMA
            or spec.risk_tier != "R3"
            or spec.policy_tool_name != STAFF_CONTACT_PREPARE_TOOL
        ):
            raise AggregateDispatchAuthorizationDenied("aggregate_staff_contact_not_enabled")
        if row["snapshot_schema_version"] != ACTIVE_SNAPSHOT_SCHEMA_VERSION:
            raise AggregateDispatchAuthorizationDenied("aggregate_legacy_snapshot_denied")
        current_allowed = row["allowed_tools"]
        if (
            not isinstance(current_allowed, list)
            or STAFF_CONTACT_PREPARE_TOOL not in current_allowed
        ):
            raise AggregateDispatchAuthorizationDenied("aggregate_current_tool_denied")
        if row["effect_kill_switch"] is not False:
            raise AggregateDispatchAuthorizationDenied("aggregate_effect_kill_switch")
        if {"R2": 2, "R3": 3, "R4": 4}.get(str(row["action_risk_tier"]), -1) < 3:
            raise AggregateDispatchAuthorizationDenied("aggregate_approval_risk_mismatch")
        cur.execute("SELECT app.staff_contact_quiet(app.staff_contact_dispatch_now()) AS quiet")
        quiet = cur.fetchone()
        if quiet is not None and quiet["quiet"] and step_row.get("started_at") is None:
            raise AggregateDispatchDeferred("aggregate_staff_contact_quiet_hours")
        try:
            self._contact_owner.validate_dispatch_in_transaction(cur, claim)
        except (ManagerContractConflict, InvalidValue, PermissionDenied) as exc:
            raise AggregateDispatchAuthorizationDenied(
                "aggregate_contact_source_unavailable"
            ) from exc
        self._validate_safety_overlay(cur, row, claim, spec)
        self._validate_current_approver(cur, row)

    @staticmethod
    def _validate_frozen_and_current_tool(
        row: dict[str, Any], claim: Any, spec: AggregateSagaToolSpec
    ) -> None:
        if row["snapshot_schema_version"] != ACTIVE_SNAPSHOT_SCHEMA_VERSION:
            raise AggregateDispatchAuthorizationDenied("aggregate_legacy_snapshot_denied")
        policy_snapshot = row["policy_snapshot"]
        runtime_identity = row["runtime_identity"]
        if not isinstance(policy_snapshot, dict) or not isinstance(runtime_identity, dict):
            raise AggregateDispatchAuthorizationDenied("aggregate_frozen_authority_invalid")
        authority_tool = spec.policy_tool_name or claim.tool_name
        allowed = policy_snapshot.get("allowed_tools")
        if not isinstance(allowed, dict) or allowed.get(authority_tool) != claim.risk_tier:
            raise AggregateDispatchAuthorizationDenied("aggregate_tool_not_frozen")
        current_allowed = row["allowed_tools"]
        if not isinstance(current_allowed, list) or authority_tool not in current_allowed:
            raise AggregateDispatchAuthorizationDenied("aggregate_current_tool_denied")
        if row["effect_kill_switch"] is not False:
            raise AggregateDispatchAuthorizationDenied("aggregate_effect_kill_switch")
        ranks = {"R2": 2, "R3": 3, "R4": 4}
        if ranks.get(str(row["action_risk_tier"]), -1) < ranks[claim.risk_tier]:
            raise AggregateDispatchAuthorizationDenied("aggregate_approval_risk_mismatch")
        actor = str(runtime_identity.get("actor_id") or "")
        requester = str(row["requester_actor_id"])
        auth_type = row.get("auth_type")
        caller = str(row["caller_actor_id"]) if row.get("caller_actor_id") is not None else None
        if not actor or is_agent_proposer_actor(actor):
            raise AggregateDispatchAuthorizationDenied("aggregate_requester_binding_mismatch")
        if auth_type is None and caller is None:
            # Historical immutable envelopes retain their original human/service
            # requester. They do not acquire new agent authorship on replay.
            if requester != actor or requester == AGENT_PROPOSER_ACTOR_ID:
                raise AggregateDispatchAuthorizationDenied("aggregate_requester_binding_mismatch")
        elif auth_type != runtime_identity.get("auth_type"):
            raise AggregateDispatchAuthorizationDenied("aggregate_caller_auth_type_mismatch")
        elif auth_type == "on_behalf_of":
            if (
                caller != actor
                or runtime_identity.get("caller_actor_id") != actor
                or requester not in {actor, AGENT_PROPOSER_ACTOR_ID}
            ):
                raise AggregateDispatchAuthorizationDenied("aggregate_caller_binding_mismatch")
        elif auth_type != "platform_service_account" or caller is not None or requester != actor:
            raise AggregateDispatchAuthorizationDenied("aggregate_service_binding_mismatch")

    @staticmethod
    def _validate_safety_overlay(
        cur: Any,
        row: dict[str, Any],
        claim: Any,
        spec: AggregateSagaToolSpec,
    ) -> None:
        frozen = row["policy_snapshot"].get("revocation_epoch")
        if type(frozen) is not int or frozen < 0:
            raise AggregateDispatchAuthorizationDenied("aggregate_frozen_revocation_invalid")
        # Share the append trigger's advisory-lock key so an epoch insertion and
        # dispatch-start CAS have one deterministic order even when no prior row exists.
        cur.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s || ':delegation-revocation',0))",
            (claim.tenant_id,),
        )
        cur.execute(
            "SELECT revocation_epoch,forbidden_actions "
            "FROM delegation_policy_revocations WHERE tenant_id=%s "
            # Inserts take the same tenant-scoped advisory xact lock above.  The
            # append-only stream grants app SELECT only, so a row lock would both
            # be redundant and incorrectly require UPDATE privilege.
            "ORDER BY revocation_epoch DESC LIMIT 1",
            (claim.tenant_id,),
        )
        latest = cur.fetchone()
        current_epoch = int(latest["revocation_epoch"]) if latest is not None else 0
        forbidden = set(latest["forbidden_actions"]) if latest is not None else set()
        if current_epoch != frozen:
            raise AggregateDispatchAuthorizationDenied("aggregate_safety_revocation_drift")
        if forbidden.intersection(
            {
                "*",
                "aggregate_saga",
                claim.tool_name,
                spec.policy_tool_name or claim.tool_name,
                str(row["capability"]),
            }
        ):
            raise AggregateDispatchAuthorizationDenied("aggregate_action_revoked")

    @classmethod
    def _validate_current_approver(cls, cur: Any, row: dict[str, Any]) -> None:
        decided_by = row["decided_by"]
        if (
            decided_by is None
            or is_agent_proposer_actor(str(decided_by))
            or str(decided_by) == str(row["requester_actor_id"])
        ):
            raise AggregateDispatchAuthorizationDenied("aggregate_human_approver_invalid")
        store_id = str(row["store_id"]) if row["store_id"] is not None else None
        required_role = str(row["required_role"])
        roles: tuple[str, ...]
        if required_role == "tenant":
            roles = ("owner", "hq_admin")
        elif required_role == "store_mgr" and store_id is not None:
            roles = ("owner", "hq_admin", "store_manager")
        else:
            raise AggregateDispatchAuthorizationDenied("aggregate_approval_scope_invalid")
        if not cls._active_membership(
            cur,
            tenant_id=str(row["tenant_id"]),
            actor_id=str(decided_by),
            roles=roles,
            store_id=store_id,
        ):
            raise AggregateDispatchAuthorizationDenied("aggregate_approver_membership_revoked")

    @classmethod
    def _validate_current_requester(cls, cur: Any, row: dict[str, Any]) -> None:
        identity = row["runtime_identity"]
        actor_id = str(identity.get("actor_id", ""))
        auth_type = identity.get("auth_type")
        store_id = str(row["store_id"]) if row["store_id"] is not None else None
        tenant_id = str(row["tenant_id"])
        if auth_type == "on_behalf_of":
            actor_role = str(identity.get("actor_role", ""))
            caller_actor_id = str(identity.get("caller_actor_id", ""))
            if (
                not actor_id
                or caller_actor_id != actor_id
                or actor_role
                not in {
                    "owner",
                    "hq_admin",
                    "store_manager",
                    "staff",
                    "auditor",
                }
            ):
                raise AggregateDispatchAuthorizationDenied("aggregate_requester_authority_invalid")
            if not cls._active_membership(
                cur,
                tenant_id=tenant_id,
                actor_id=actor_id,
                roles=(actor_role,),
                store_id=store_id,
            ):
                raise AggregateDispatchAuthorizationDenied("aggregate_requester_membership_revoked")
            return
        if auth_type != "platform_service_account":
            raise AggregateDispatchAuthorizationDenied("aggregate_auth_type_invalid")
        authority = identity.get("authority_context")
        if not isinstance(authority, dict) or authority.get("authority_kind") != "automation":
            raise AggregateDispatchAuthorizationDenied("aggregate_service_authority_invalid")
        automation_id = authority.get("automation_id")
        if not isinstance(automation_id, str) or not automation_id:
            raise AggregateDispatchAuthorizationDenied("aggregate_service_authority_invalid")
        cur.execute(
            "SELECT 1 FROM automation_registry WHERE tenant_id=%s AND id::text=%s "
            "AND enabled IS TRUE AND capability=%s AND store_id IS NOT DISTINCT FROM %s "
            "FOR SHARE",
            (tenant_id, automation_id, row["capability"], store_id),
        )
        if cur.fetchone() is None:
            raise AggregateDispatchAuthorizationDenied("aggregate_service_authority_revoked")

    @staticmethod
    def _active_membership(
        cur: Any,
        *,
        tenant_id: str,
        actor_id: str,
        roles: tuple[str, ...],
        store_id: str | None,
    ) -> bool:
        cur.execute(
            "SELECT 1 FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
            "AND role=ANY(%s) AND status='active' AND ("
            "role IN ('owner','hq_admin') OR store_id=%s) LIMIT 1 FOR SHARE",
            (tenant_id, actor_id, list(roles), store_id),
        )
        return cur.fetchone() is not None

    @staticmethod
    def _validate_consent(
        cur: Any,
        claim: ClaimedApprovedActionStep,
        spec: AggregateSagaToolSpec,
    ) -> None:
        if spec.consent_purpose is None:
            return
        if spec.consent_channel is None:
            raise AggregateDispatchAuthorizationDenied("aggregate_consent_channel_missing")
        lock_consent_subject(
            cur, claim.tenant_id, claim.target_ref, spec.consent_purpose, spec.consent_channel
        )
        cur.execute(
            "SELECT status FROM current_consent_records WHERE tenant_id=%s AND subject_id=%s "
            "AND purpose=%s AND channel=%s ORDER BY recorded_at DESC,id DESC "
            "LIMIT 1 FOR SHARE",
            (
                claim.tenant_id,
                claim.target_ref,
                spec.consent_purpose,
                spec.consent_channel,
            ),
        )
        consent = cur.fetchone()
        if consent is None or consent["status"] != "granted":
            raise AggregateDispatchAuthorizationDenied("aggregate_consent_revoked")


class AggregateSagaWorker:
    """Bounded dispatcher with explicit before/after-effect crash semantics."""

    def __init__(
        self,
        service: PostgresAggregateSagaService,
        registry: AggregateSagaToolRegistry,
        authorizer: AggregateDispatchAuthorizer,
        *,
        max_steps_per_tick: int = 50,
    ) -> None:
        if type(max_steps_per_tick) is not int or not 1 <= max_steps_per_tick <= 1000:
            raise ValueError("max_steps_per_tick must be between 1 and 1000")
        self._service = service
        self._registry = registry
        self._authorizer = authorizer
        self._max_steps = max_steps_per_tick

    def dispatch(
        self,
        scope: Any,
        *,
        worker_id: str,
        lease_seconds: int = 300,
    ) -> int:
        completed = 0
        for _ in range(self._max_steps):
            claim = self._service.claim_next(
                scope,
                worker_id=worker_id,
                lease_seconds=lease_seconds,
            )
            if claim is None:
                break
            spec = self._registry.resolve(claim)
            if spec is None:
                self._reject(claim, scope, retryable=False)
                continue
            try:
                confirmed = self._service.confirm_dispatch(
                    claim,
                    scope,
                    authorization_guard=_BoundAuthorizationGuard(
                        self._authorizer,
                        claim,
                        scope,
                        spec,
                    ),
                )
            except AggregateDispatchDeferred:
                self._defer(claim, scope)
                continue
            except AggregateDispatchAuthorizationDenied:
                self._reject(claim, scope, retryable=False)
                continue
            except AggregateSagaConflict:
                continue
            except Exception:
                self._reject(claim, scope, retryable=True)
                break
            if not confirmed:
                continue

            try:
                receipt_ref = spec.handler(claim, scope)
            except AggregateRetryableDispatchError:
                self._finish(
                    claim,
                    scope,
                    outcome="failed",
                    receipt_ref=None,
                    retryable=True,
                )
                break
            except AggregatePermanentDispatchError:
                self._finish(
                    claim,
                    scope,
                    outcome="failed",
                    receipt_ref=None,
                    retryable=False,
                )
                continue
            except Exception:
                self._finish(
                    claim,
                    scope,
                    outcome="outcome_unknown",
                    receipt_ref=None,
                )
                continue
            if not isinstance(receipt_ref, str) or not receipt_ref.strip():
                self._finish(
                    claim,
                    scope,
                    outcome="outcome_unknown",
                    receipt_ref=None,
                )
                continue
            if self._finish(
                claim,
                scope,
                outcome="completed",
                receipt_ref=receipt_ref,
            ):
                completed += 1
        return completed

    def _reject(self, claim: Any, scope: Any, *, retryable: bool) -> None:
        try:
            self._service.reject_unstarted(
                claim,
                scope,
                retryable=retryable,
            )
        except AggregateSagaConflict:
            return

    def _defer(self, claim: Any, scope: Any) -> None:
        try:
            self._service.defer_unstarted(claim, scope)
        except AggregateSagaConflict:
            return

    def _finish(self, claim: Any, scope: Any, **kwargs: Any) -> bool:
        try:
            self._service.finish_step(claim, scope, **kwargs)
        except AggregateSagaConflict:
            return False
        return True


__all__ = [
    "AggregateDispatchAuthorizationDenied",
    "AggregateDispatchDeferred",
    "AggregatePermanentDispatchError",
    "AggregateRetryableDispatchError",
    "AggregateSagaToolRegistry",
    "AggregateSagaToolSpec",
    "AggregateSagaWorker",
    "PostgresAggregateDispatchAuthorizer",
]
