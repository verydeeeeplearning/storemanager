"""Case-locked durable selections after tool policy admission, before the real handler."""

from collections.abc import Callable, Mapping
from dataclasses import asdict
from datetime import date
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid5

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.application.run_context import RunContextResolver
from src.domain.entities.manager_agent_action_choice import (
    MANAGER_ACTION_KINDS,
    MANAGER_BUSINESS_TOOL_NAMES,
    ManagerAgentActionChoiceOutcome,
    ManagerAgentActionSignature,
    action_choice_token,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import RunContext
from src.domain.services.manager_action_repetition import (
    MAX_SAME_ACTION_REPEATS,
    is_repeated_action,
)
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.api.authz import require_store_in_scope
from src.infrastructure.kernel.policy_hook import TOOL_SCHEMAS, TOOL_SPECS, StaticToolPolicyGateway
from src.infrastructure.persistence.manager_agent_followups import (
    PostgresManagerAgentFollowups,
    _digest,
)
from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now


def _outcome(row: Any) -> ManagerAgentActionChoiceOutcome:
    return ManagerAgentActionChoiceOutcome(
        str(row["choice_id"]),
        row["handed_over"],
        row["result_ref"],
        row["result_case_version"],
    )


class PostgresManagerAgentActionChoices:
    def __init__(
        self, conn_factory: Callable[[], Any], *, followups: PostgresManagerAgentFollowups
    ) -> None:
        self._connect, self._followups = conn_factory, followups

    @staticmethod
    def _arguments(
        context: RunContext, tool_name: str, arguments: Mapping[str, Any]
    ) -> dict[str, Any]:
        if (
            tool_name not in MANAGER_BUSINESS_TOOL_NAMES
            or tool_name not in context.policy.allowed_tools
            or tool_name in context.policy.forbidden_actions
        ):
            raise PermissionDenied("business choice is outside the frozen tool policy")
        if context.policy.allowed_tools[tool_name] != TOOL_SPECS[tool_name].action_risk_tier.value:
            raise PermissionDenied("business choice risk differs from its canonical frozen tool")
        schema = TOOL_SCHEMAS.get(f"schema:{tool_name}")
        if schema is None:
            raise PermissionDenied("business choice has no canonical tool schema")
        try:
            StaticToolPolicyGateway._validate_arguments(arguments, schema)
        except (ValueError, TypeError) as exc:
            raise InvalidValue(
                "business choice arguments differ from their canonical schema"
            ) from exc
        return dict(arguments)

    @staticmethod
    def _frozen_policy(cur: Any, context: RunContext) -> None:
        row = PostgresManagerAgentMessages._run(
            cur, context.identity.run_id, context.identity.tenant_id
        )
        frozen = PostgresManagerAgentMessages._context(row)
        control = RunContextResolver._control_from_policy(
            frozen.policy, "mgr01", reference_only=True
        )
        if frozen.policy != context.policy or control != context.control:
            raise PermissionDenied("business choice cannot replace its frozen policy/control")

    def choose(
        self,
        context: RunContext,
        *,
        tool_name: str,
        selection_id: str,
        tool_call_id: str,
        arguments: Mapping[str, Any],
    ) -> ManagerAgentActionChoiceOutcome:
        action_choice_token(selection_id, "selection_id")
        action_choice_token(tool_call_id, "tool_call_id")
        args = self._arguments(context, tool_name, arguments)
        case_id = context.identity.authority_context.get("manager_case_id")
        if not isinstance(case_id, str):
            raise PermissionDenied("business choice requires its current bound operational Case")
        choice_id = str(
            uuid5(UUID(context.identity.run_id), f"business-choice:{selection_id}:{tool_call_id}")
        )
        request_hash = _digest({"tool_name": tool_name, "arguments": args})
        terminal_replay = self._terminal_replay(
            context, case_id, selection_id, tool_call_id, request_hash
        )
        if terminal_replay is not None:
            return terminal_replay
        with self._followups._command(context, case_id) as (cur, access, source):
            self._frozen_policy(cur, context)
            cur.execute(
                "SELECT * FROM agent_manager_action_choices WHERE tenant_id=%s AND run_id=%s "
                "AND selection_id=%s AND tool_call_id=%s",
                (access.tenant_id, context.identity.run_id, selection_id, tool_call_id),
            )
            prior = cur.fetchone()
            if prior is not None:
                if prior["request_hash"] != request_hash or prior["expires_at"] <= db_now(cur):
                    raise ManagerContractConflict("business selection replay changed or expired")
                return _outcome(prior)
            projection = self._followups.preflight_action_in_transaction(
                cur,
                context,
                access,
                source,
                tool_name=tool_name,
                arguments=args,
                witness_id=choice_id,
            )
            raw_day = args.get("business_date")
            day = date.fromisoformat(raw_day) if raw_day is not None else source.business_date
            wait_condition = f"{projection['coverage']}:{day.isoformat() if day else 'none'}"
            if tool_name == "manager_inventory_context":
                data = projection.get("data", {})
                observed = data.get("demand_ledger", data.get("inventory", {}))
                # A different page or a changed source is progress, even at equal coverage.
                basis = _digest({"selectors": args, "state_ref": observed.get("state_ref")})
                wait_condition += f":{basis}"
            signature = ManagerAgentActionSignature(
                tool_name,
                MANAGER_ACTION_KINDS[tool_name],
                wait_condition,
                tuple(sorted(set(projection["missing_inputs"]))),
            )
            signature_hash = _digest(asdict(signature))
            cur.execute(
                "SELECT signature_hash FROM agent_manager_action_choices WHERE tenant_id=%s "
                "AND case_id=%s AND expires_at>clock_timestamp() ORDER BY sequence DESC LIMIT %s",
                (access.tenant_id, case_id, MAX_SAME_ACTION_REPEATS),
            )
            repeated = is_repeated_action(
                [r["signature_hash"] for r in cur.fetchall()], signature_hash
            )
            now = db_now(cur)
            result_ref, version, terminal_id = None, None, None
            if repeated:
                terminal_id, _, _ = self._followups.repeated_action_handover_key(
                    context, case_id, selection_id=selection_id, tool_call_id=tool_call_id
                )
                result_ref = f"manager-agent-handover:{terminal_id}"
                version = source.current_case.version + (
                    2 if source.current_case.lifecycle is CaseLifecycle.DETECTED else 1
                )
            cur.execute(
                "INSERT INTO agent_manager_action_choices(tenant_id,choice_id,store_id,case_id,"
                "run_id,"
                "selection_id,tool_call_id,tool_name,acting_for_actor_id,acting_for_role,case_version,"
                "signature,signature_hash,request_hash,handed_over,handover_receipt_id,result_ref,"
                "result_case_version,producer_run_version,producer_lease_owner,created_at,"
                "expires_at,retention_policy_ref) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    access.tenant_id,
                    choice_id,
                    source.current_case.store_id,
                    case_id,
                    context.identity.run_id,
                    selection_id,
                    tool_call_id,
                    tool_name,
                    access.actor_id,
                    access.role,
                    source.current_case.version,
                    Jsonb(asdict(signature)),
                    signature_hash,
                    request_hash,
                    repeated,
                    terminal_id,
                    result_ref,
                    version,
                    context.run_version,
                    context.lease_owner,
                    now,
                    source.operational_expires_at,
                    source.retention_policy_ref,
                ),
            )
            if repeated:
                receipt = self._followups.handover_repeated_action_in_transaction(
                    cur,
                    context,
                    access,
                    source,
                    selection_id=selection_id,
                    tool_call_id=tool_call_id,
                )
                if (
                    receipt.receipt_id != terminal_id
                    or receipt.result_ref != result_ref
                    or receipt.after_version != version
                ):
                    raise PermissionDenied(
                        "business handover did not commit its exact choice result"
                    )
            return ManagerAgentActionChoiceOutcome(choice_id, repeated, result_ref, version)

    def _terminal_replay(
        self,
        context: RunContext,
        case_id: str,
        selection_id: str,
        tool_call_id: str,
        request_hash: str,
    ) -> ManagerAgentActionChoiceOutcome | None:
        """A lost third-choice response can only return its exact committed terminal receipt."""
        access = self._followups._sources.resolve_access(context)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                if context.identity.store_id is None:
                    raise PermissionDenied("business selection requires its current store")
                require_store_in_scope(cur, access, context.identity.store_id)
                cur.execute(
                    "SELECT * FROM agent_manager_action_choices WHERE tenant_id=%s AND run_id=%s "
                    "AND selection_id=%s AND tool_call_id=%s AND handed_over",
                    (access.tenant_id, context.identity.run_id, selection_id, tool_call_id),
                )
                prior = cur.fetchone()
                if prior is None:
                    return None
                receipt = self._followups.terminal_receipt_in_transaction(cur, access, context)
                self._frozen_policy(cur, context)
                if (
                    receipt is None
                    or receipt.receipt_id != str(prior["handover_receipt_id"])
                    or receipt.case_id != case_id
                    or receipt.after_version != prior["result_case_version"]
                    or receipt.result_ref != prior["result_ref"]
                    or not receipt.own_run_stop
                    or prior["expires_at"] <= db_now(cur)
                ):
                    raise PermissionDenied(
                        "terminal business replay requires its current exact producer proof"
                    )
                if prior["request_hash"] != request_hash:
                    raise ManagerContractConflict("terminal business replay changed its arguments")
                return _outcome(prior)


if TYPE_CHECKING:
    from src.domain.interfaces.ports import ManagerAgentActionChoicesPort

    def _choices_satisfy_port(
        value: PostgresManagerAgentActionChoices,
    ) -> ManagerAgentActionChoicesPort:
        return value
