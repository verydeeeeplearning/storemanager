"""Version-pinned, read-only LangGraph execution inside the existing manager tool."""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any, TypedDict, cast
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from langgraph.graph import END, START, StateGraph
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.entities.store_workflow import (
    DECISION_REASONS,
    READ_SOURCES,
    WorkflowConflict,
    WorkflowDefinition,
    WorkflowNotFound,
    WorkflowUnavailable,
    withheld_notice,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import AuthoringIdentity
from src.domain.interfaces.ports.runtime_decision import DecisionQuestion, RuntimeDecisionPort
from src.domain.services.decision_routing import (
    DEFAULT_DECISION_THRESHOLDS,
    PredicateRoute,
    predicate_probability,
    route_predicate,
)
from src.domain.services.korea_time import KST
from src.domain.services.margin_explanation import render_margin_claim_text
from src.domain.value_objects.run_state import TERMINAL_STATES
from src.infrastructure.api.finance import PostgresFinanceService
from src.infrastructure.api.internal_operations import PostgresInternalOperationsService
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess


class WorkflowState(TypedDict, total=False):
    source: dict[str, Any]
    source_kind: str
    margin: dict[str, Any]
    shortage: dict[str, Any]
    decision: dict[str, Any]
    verified: bool
    reason_codes: list[str]
    branch: str
    result: dict[str, Any]
    last: str


Reader = Callable[[str], dict[str, Any]]
"""Reads the current source of one kind (`margin` or `inventory`)."""
Decider = Callable[[dict[str, Any], WorkflowState], float | None]
"""Returns the probability that a Decision question is true, or None when unavailable."""
# Decision probabilities only route an in-app branch; the middle band withholds the result.
_THRESHOLDS = DEFAULT_DECISION_THRESHOLDS
_DECISION_QUESTION = "workflow_branch"
_DECISION_PURPOSE = "store_monitor"
_SHORTAGE_DETAIL_LIMIT = 20


def compile_workflow(definition: dict[str, Any], step: Callable[..., dict[str, Any]]) -> Any:
    parsed = WorkflowDefinition.from_dict(definition)
    if not parsed.validation()["valid"]:
        raise InvalidValue("실행할 업무 연결을 먼저 완성해 주세요.")
    graph = StateGraph(WorkflowState)
    for node in parsed.payload["nodes"]:

        def execute(state: WorkflowState, item: dict[str, Any] = node) -> dict[str, Any]:
            return step(item, state)

        graph.add_node(node["id"], execute)
        outgoing = [edge for edge in parsed.payload["edges"] if edge["source"] == node["id"]]
        if node["type"] == "start":
            graph.add_edge(START, node["id"])
        if node["type"] in ("condition", "decide"):
            graph.add_conditional_edges(
                node["id"],
                lambda state: state["branch"],
                {edge["branch"]: edge["target"] for edge in outgoing},
            )
        elif outgoing:
            graph.add_edge(node["id"], outgoing[0]["target"])
        else:
            graph.add_edge(node["id"], END)
    return graph.compile(name="store_margin_workflow")


_TERMINAL = frozenset({"completed", "withheld", "cancelled", "failed"})
_TOTAL_KEYS = (
    "total_sales_krw",
    "total_direct_ingredient_cost_krw",
    "total_direct_cost_margin_krw",
    "direct_cost_margin_rate",
)


def _uuid(value: Any) -> str:
    try:
        return str(UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise InvalidValue("실행 식별자를 확인해 주세요.") from exc


def _source_problems(source: dict[str, Any]) -> list[str]:
    data = source["data"]
    evidence = source.get("source_evidence") or []
    reasons = []
    if not evidence or any(
        item["freshness"]["is_stale"]
        or datetime.fromisoformat(item["observed_at"])
        > datetime.fromisoformat(source["projection_as_of"])
        for item in evidence
    ):
        reasons.append("stale_evidence")
    if (
        data["calculation_status"] != "complete"
        or data["totals_scope"] != "all_priced_sales"
        or data["input_completeness_ratio"] != 1
        or data["missing_fields"]
        or any(data[key] is None for key in _TOTAL_KEYS)
    ):
        reasons.append("incomplete_evidence")
    return reasons


def _source_identity(source: dict[str, Any]) -> list[tuple[str, str]]:
    return sorted((item["source_ref"], item["watermark"]) for item in source["source_evidence"])


def _inventory_problems(source: dict[str, Any]) -> list[str]:
    """Stock rows the inventory read could not price or date make the shortage count unknown."""
    items = source.get("items") or []
    stale = ["inventory_stale" in (item.get("warnings") or []) for item in items]
    reasons = ["stale_evidence"] if any(stale) else []
    if (
        source.get("snapshot") is None
        or not source.get("catalog_complete")
        or source.get("truncated")
        or any(
            item.get("status") != "proposal_ready" and not old
            for item, old in zip(items, stale, strict=True)
        )
    ):
        reasons.append("incomplete_evidence")
    return reasons


def _inventory_shortage(source: dict[str, Any], day: date) -> dict[str, Any]:
    """Items whose reorder date has arrived; the detail list is capped, the count is not.

    Stock is a current snapshot rather than a closed business day, so reorder timing is judged
    on the read's own projection date; the run's business date is only the fallback.
    """
    as_of = date.fromisoformat(source.get("projection_business_date") or day.isoformat())
    short = sorted(
        (
            item
            for item in source.get("items") or []
            if item.get("status") == "proposal_ready"
            and item.get("reorder_on")
            and date.fromisoformat(item["reorder_on"]) <= as_of
        ),
        key=lambda item: item["sku"],
    )
    keys = ("sku", "unit", "available_quantity", "reorder_on", "depletion_on")
    return {
        "count": len(short),
        "as_of": as_of.isoformat(),
        "items": [{key: item.get(key) for key in keys} for item in short[:_SHORTAGE_DETAIL_LIMIT]],
    }


def _json_safe(value: dict[str, Any]) -> dict[str, Any]:
    """Step outputs are stored as JSON; inventory reads carry datetimes and decimals."""
    return cast(
        dict[str, Any],
        json.loads(
            json.dumps(value, default=lambda item: getattr(item, "isoformat", item.__str__)())
        ),
    )


def decision_evidence(state: WorkflowState, day: date) -> str:
    """Evidence text a Decision question may read; only verified-shape facts, no free text."""
    if state.get("source_kind") == "inventory":
        shortage = state["shortage"]
        lines = [
            f"- {item['sku']}: 가용 {item['available_quantity']}{item['unit'] or ''}, "
            f"재주문일 {item['reorder_on']}, 소진 예상일 {item['depletion_on']}"
            for item in shortage["items"]
        ]
        return "\n".join(
            [f"영업일 {day.isoformat()}: 재주문 시점이 된 재고 품목 {shortage['count']}개.", *lines]
        )
    margin = state["margin"]
    return (
        f"영업일 {day.isoformat()}: 매출 {margin['total_sales_krw']}원, "
        f"직접 원재료비 {margin['total_direct_ingredient_cost_krw']}원, "
        f"직접원가 마진 {margin['total_direct_cost_margin_krw']}원, "
        f"마진율 {margin['direct_cost_margin_rate']}."
    )


def _answered(probability: float | None) -> Decider:
    """A Decider that replays an answer obtained before the step's transaction opened."""
    return lambda node, state: probability


def _probability(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return float(value) if 0 <= value <= 1 else None


def _decide(node: dict[str, Any], state: WorkflowState, decider: Decider | None) -> dict[str, Any]:
    reasons = list(state["reason_codes"])
    if reasons:
        # Withheld data cannot be judged; the run is already withheld, so the model is not asked.
        decision = {"node_id": node["id"], "status": "skipped", "probability": None}
        return {"branch": "no", "reason_codes": reasons, "decision": decision}
    try:
        probability = _probability(decider(node, state)) if decider else None
    except Exception:  # noqa: BLE001 - an unavailable Decision withholds the result instead
        probability = None
    route = (
        None
        if probability is None
        else route_predicate(
            probability,
            accept_min=_THRESHOLDS.workflow_yes_min,
            reject_max=_THRESHOLDS.workflow_no_max,
        )
    )
    if route is None:
        status, branch, reasons = "unavailable", "no", ["decision_unavailable"]
    elif route is PredicateRoute.ACCEPT:
        status, branch = "answered", "yes"
    elif route is PredicateRoute.REJECT:
        status, branch = "answered", "no"
    else:
        status, branch, reasons = "uncertain", "no", ["decision_uncertain"]
    decision = {"node_id": node["id"], "status": status, "probability": probability}
    return {"branch": branch, "reason_codes": reasons, "decision": decision}


def _dto(row: dict[str, Any]) -> dict[str, Any]:
    return {
        **{key: str(row[key]) for key in ("run_id", "workflow_id", "store_id")},
        "tenant_id": str(row["tenant_id"]),
        "revision": row["revision"],
        "trigger_kind": row.get("trigger_kind", "manual"),
        "activation_command_id": str(row["activation_command_id"])
        if row.get("activation_command_id")
        else None,
        "scheduled_for_at": row["scheduled_for_at"].isoformat()
        if row.get("scheduled_for_at")
        else None,
        "coalesced_from_at": row["coalesced_from_at"].isoformat()
        if row.get("coalesced_from_at")
        else None,
        "cancellation_epoch": row.get("cancellation_epoch", 0),
        "semantic_digest": row["semantic_digest"],
        "business_date": row["business_date"].isoformat(),
        "status": row["status"],
        "conversation_id": str(row["conversation_id"]) if row["conversation_id"] else None,
        "message_id": str(row["message_id"]) if row["message_id"] else None,
        "agent_run_id": str(row["agent_run_id"]) if row["agent_run_id"] else None,
        "result": row["result"],
        "error_code": row["error_code"],
        "created_at": row["created_at"].isoformat(),
        "updated_at": row["updated_at"].isoformat(),
    }


class _Cancelled(Exception):
    pass


class PostgresStoreWorkflowEngine:
    def __init__(
        self,
        conn_factory: Callable[[], Any],
        *,
        enqueue: Callable[..., dict[str, Any]] | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        decisions: Callable[[Any], RuntimeDecisionPort | None] | None = None,
    ) -> None:
        self._connect = conn_factory
        self._access = PostgresManagerRepositoryAccess(conn_factory)
        self._finance = PostgresFinanceService(conn_factory, clock=clock)
        self._operations = PostgresInternalOperationsService(conn_factory, clock=clock)
        self._enqueue, self._clock = enqueue, clock
        # Supplies the run's Decision port; None (or no port) withholds Decision steps.
        self._decisions = decisions

    def _session(self, identity: AuthoringIdentity, store_id: str) -> Any:
        scope = ManagerWorkScope(identity.tenant_id, store_id)
        actor = self._access.resolve_human(identity, scope=scope)
        return self._access.session(scope, actor)

    @staticmethod
    def _run(cur: Any, identity: AuthoringIdentity, store_id: str, run_id: str) -> dict[str, Any]:
        cur.execute(
            "SELECT * FROM store_workflow_runs WHERE tenant_id=%s AND store_id=%s "
            "AND run_id=%s FOR UPDATE",
            (identity.tenant_id, store_id, run_id),
        )
        row = cur.fetchone()
        if row is None:
            raise WorkflowNotFound("현재 매장에서 업무 실행을 찾을 수 없습니다.")
        return row

    def submit(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_snapshot: dict[str, Any],
        command_id: str,
    ) -> dict[str, Any]:
        store_id, command_id = _uuid(store_id), _uuid(command_id)
        workflow_id = _uuid(workflow_snapshot["workflow_id"])
        requested_revision = workflow_snapshot["draft_revision"]
        if type(requested_revision) is not int or requested_revision < 1:
            raise InvalidValue("실행할 업무 버전을 확인해 주세요.")
        with self._session(identity, store_id) as cur:
            cur.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                (f"workflow-submit:{identity.tenant_id}:{store_id}:{command_id}",),
            )
            cur.execute(
                "SELECT * FROM store_workflow_runs WHERE tenant_id=%s AND store_id=%s "
                "AND command_id=%s",
                (identity.tenant_id, store_id, command_id),
            )
            prior = cur.fetchone()
            if prior is not None:
                if (
                    str(prior["workflow_id"]) != workflow_id
                    or str(prior["requested_by"]) != identity.actor_id
                    or prior["revision"] != requested_revision
                    or prior["semantic_digest"] != workflow_snapshot["semantic_digest"]
                ):
                    raise WorkflowConflict("같은 실행 명령으로 다른 업무를 요청할 수 없습니다.")
                return _dto(prior)
            cur.execute(
                "SELECT state,draft_revision,cancellation_epoch FROM store_workflows "
                "WHERE tenant_id=%s AND store_id=%s AND workflow_id=%s FOR SHARE",
                (identity.tenant_id, store_id, workflow_id),
            )
            head = cur.fetchone()
            if head is None:
                raise WorkflowNotFound("현재 매장에서 업무 방식을 찾을 수 없습니다.")
            if head["draft_revision"] != requested_revision or head["state"] in {
                "paused",
                "stopped",
            }:
                raise WorkflowConflict("실행할 업무 버전 또는 제어 상태가 바뀌었습니다.")
            cur.execute(
                "SELECT definition,semantic_digest FROM store_workflow_revisions "
                "WHERE tenant_id=%s AND store_id=%s AND workflow_id=%s AND revision=%s",
                (identity.tenant_id, store_id, workflow_id, requested_revision),
            )
            revision = cur.fetchone()
            if (
                revision is None
                or revision["semantic_digest"] != workflow_snapshot["semantic_digest"]
            ):
                raise WorkflowConflict("실행할 업무 정의가 바뀌었습니다.")
            definition = WorkflowDefinition.from_dict(revision["definition"])
            if not definition.validation()["valid"]:
                raise InvalidValue("업무 연결을 먼저 완성해 주세요.")
            business_date = self._clock().astimezone(KST).date() - timedelta(days=1)
            return self._insert_run(
                cur,
                identity,
                store_id=store_id,
                workflow_id=workflow_id,
                revision=requested_revision,
                semantic_digest=revision["semantic_digest"],
                command_id=command_id,
                business_date=business_date,
                cancellation_epoch=head["cancellation_epoch"],
            )

    def _insert_run(
        self,
        cur: Any,
        identity: AuthoringIdentity,
        *,
        store_id: str,
        workflow_id: str,
        revision: int,
        semantic_digest: str,
        command_id: str,
        business_date: date,
        cancellation_epoch: int,
        trigger_kind: str = "manual",
        activation_command_id: str | None = None,
        scheduled_for_at: datetime | None = None,
        coalesced_from_at: datetime | None = None,
    ) -> dict[str, Any]:
        if self._enqueue is None:
            raise WorkflowUnavailable("manager_queue_not_configured")
        run_id = str(uuid4())
        cur.execute(
            "INSERT INTO store_workflow_runs(tenant_id,store_id,run_id,workflow_id,revision,"
            "semantic_digest,requested_by,command_id,business_date,cancellation_epoch,"
            "trigger_kind,activation_command_id,scheduled_for_at,coalesced_from_at) "
            "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                identity.tenant_id,
                store_id,
                run_id,
                workflow_id,
                revision,
                semantic_digest,
                identity.actor_id,
                command_id,
                business_date,
                cancellation_epoch,
                trigger_kind,
                activation_command_id,
                scheduled_for_at,
                coalesced_from_at,
            ),
        )
        queued = self._enqueue(cur, identity, store_id, run_id)
        cur.execute(
            "UPDATE store_workflow_runs SET conversation_id=%s,message_id=%s "
            "WHERE tenant_id=%s AND store_id=%s AND run_id=%s",
            (
                _uuid(queued["conversation_id"]),
                _uuid(queued["message_id"]),
                identity.tenant_id,
                store_id,
                run_id,
            ),
        )
        return _dto(self._run(cur, identity, store_id, run_id))

    def submit_scheduled(
        self,
        cur: Any,
        identity: AuthoringIdentity,
        *,
        store_id: str,
        workflow_id: str,
        revision: int,
        activation_command_id: str,
        scheduled_for_at: datetime,
        business_date: date,
        cancellation_epoch: int,
        coalesced_from_at: datetime | None = None,
    ) -> dict[str, Any]:
        """Use the scheduler's locked transaction and immutable activation revision."""
        command_id = str(
            uuid5(
                NAMESPACE_URL,
                f"workflow-schedule:{identity.tenant_id}:{store_id}:{workflow_id}:"
                f"{activation_command_id}:{scheduled_for_at.astimezone(UTC).isoformat()}",
            )
        )
        cur.execute(
            "SELECT * FROM store_workflow_runs WHERE tenant_id=%s AND store_id=%s "
            "AND command_id=%s",
            (identity.tenant_id, store_id, command_id),
        )
        prior = cur.fetchone()
        if prior is not None:
            return _dto(prior)
        cur.execute(
            "SELECT r.definition,r.semantic_digest FROM store_workflow_revisions r "
            "JOIN store_workflow_activations a USING(tenant_id,store_id,workflow_id,revision) "
            "WHERE r.tenant_id=%s AND r.store_id=%s AND r.workflow_id=%s "
            "AND r.revision=%s AND a.command_id=%s AND a.state='active'",
            (identity.tenant_id, store_id, workflow_id, revision, activation_command_id),
        )
        frozen = cur.fetchone()
        if (
            frozen is None
            or not WorkflowDefinition.from_dict(frozen["definition"]).validation()["valid"]
        ):
            raise WorkflowConflict("예약한 업무 버전을 확인할 수 없습니다.")
        return self._insert_run(
            cur,
            identity,
            store_id=store_id,
            workflow_id=workflow_id,
            revision=revision,
            semantic_digest=frozen["semantic_digest"],
            command_id=command_id,
            business_date=business_date,
            cancellation_epoch=cancellation_epoch,
            trigger_kind="schedule",
            activation_command_id=activation_command_id,
            scheduled_for_at=scheduled_for_at,
            coalesced_from_at=coalesced_from_at,
        )

    def runs(
        self, identity: AuthoringIdentity, store_id: str, workflow_id: str
    ) -> list[dict[str, Any]]:
        with self._session(identity, _uuid(store_id)) as cur:
            cur.execute(
                "SELECT * FROM store_workflow_runs WHERE tenant_id=%s AND store_id=%s "
                "AND workflow_id=%s ORDER BY created_at DESC,run_id LIMIT 100",
                (identity.tenant_id, store_id, _uuid(workflow_id)),
            )
            rows = cur.fetchall()
            for row in rows:
                if row["status"] not in _TERMINAL and row["message_id"] is not None:
                    current = self._run(cur, identity, store_id, str(row["run_id"]))
                    if current["status"] in _TERMINAL:
                        row.update(current)
                        continue
                    cur.execute(
                        "SELECT p.status,p.error_code,g.status AS run_status,g.termination_reason "
                        "FROM agent_message_processing p LEFT JOIN agent_manager_wakeups w "
                        "ON w.tenant_id=p.tenant_id AND w.message_id=p.message_id "
                        "LEFT JOIN graph_runs g ON g.tenant_id=w.tenant_id AND g.run_id=w.run_id "
                        "WHERE p.tenant_id=%s AND p.message_id=%s",
                        (identity.tenant_id, row["message_id"]),
                    )
                    processing = cur.fetchone()
                    if processing is not None and (
                        processing["status"] == "failed"
                        or processing["run_status"] in TERMINAL_STATES
                    ):
                        code = (
                            processing["error_code"]
                            or processing["termination_reason"]
                            or "workflow_execution_not_recorded"
                        )
                        cur.execute(
                            "SELECT count(*) AS n FROM store_workflow_run_steps "
                            "WHERE tenant_id=%s AND store_id=%s AND run_id=%s",
                            (identity.tenant_id, store_id, row["run_id"]),
                        )
                        self._finish(
                            cur,
                            current,
                            "failed",
                            {
                                "execution_started": cur.fetchone()["n"] > 0,
                                "reason_codes": [code],
                            },
                            code,
                        )
                        row.update(self._run(cur, identity, store_id, str(row["run_id"])))
            result = [_dto(row) for row in rows]
            for row in result:
                cur.execute(
                    "SELECT node_id,node_type,ordinal,output,started_at,finished_at,status,"
                    "reason_codes,source_refs,branch FROM store_workflow_run_steps "
                    "WHERE tenant_id=%s AND store_id=%s AND run_id=%s ORDER BY ordinal",
                    (identity.tenant_id, store_id, row["run_id"]),
                )
                row["steps"] = [step_dto(step) for step in cur.fetchall()]
            return result

    @staticmethod
    def _identity(context: Any) -> ProductIdentity:
        source = context.identity
        authority = source.authority_context
        if (
            context.capability != "mgr01"
            or source.auth_type != "platform_service_account"
            or source.actor_role != "platform_service_account"
            or not source.store_id
            or authority.get("manager_stage") != "agent"
            or authority.get("acting_for_role") not in {"owner", "hq_admin", "store_manager"}
            or source.caller_actor_id != authority.get("acting_for_actor_id")
        ):
            raise PermissionDenied("workflow execution requires its actual manager message run")
        return ProductIdentity(
            source.tenant_id,
            str(authority["acting_for_actor_id"]),
            cast(Any, authority["acting_for_role"]),
            source.store_id,
        )

    @staticmethod
    def _binding(row: dict[str, Any], context: Any, identity: ProductIdentity) -> None:
        authority = context.identity.authority_context
        if (
            str(row["requested_by"]) != identity.actor_id
            or str(row["message_id"]) != authority.get("manager_message_id")
            or str(row["conversation_id"]) != authority.get("manager_conversation_id")
            or (row["agent_run_id"] and str(row["agent_run_id"]) != context.identity.run_id)
        ):
            raise PermissionDenied("workflow execution differs from its bound manager message")

    @staticmethod
    def _finish(
        cur: Any, row: dict[str, Any], status: str, result: dict[str, Any], code: str | None = None
    ) -> None:
        result = {
            "status": status,
            "business_date": row["business_date"].isoformat(),
            "verified": False,
            **result,
        }
        if status in {"cancelled", "failed"}:
            notice = (
                "업무가 중지되어 이번 실행을 취소했습니다."
                if status == "cancelled"
                else "업무 실행을 마치지 못했습니다. 실행 내역에서 사유를 확인해 주세요."
            )
            result.update(message=notice, answer_text=notice, answer_claims=[])
        cur.execute(
            "UPDATE store_workflow_runs SET status=%s,result=%s,error_code=%s,"
            "updated_at=clock_timestamp() WHERE tenant_id=%s AND store_id=%s AND run_id=%s",
            (status, Jsonb(result), code, row["tenant_id"], row["store_id"], row["run_id"]),
        )

    def _current(self, cur: Any, row: dict[str, Any]) -> bool:
        cur.execute(
            "SELECT state,cancellation_epoch FROM store_workflows "
            "WHERE tenant_id=%s AND store_id=%s "
            "AND workflow_id=%s FOR SHARE",
            (row["tenant_id"], row["store_id"], row["workflow_id"]),
        )
        head = cur.fetchone()
        if (
            head["state"] in {"paused", "stopped"}
            or head["cancellation_epoch"] != row["cancellation_epoch"]
        ):
            self._finish(
                cur, row, "cancelled", {"reason_codes": ["workflow_stopped"]}, "workflow_stopped"
            )
            return False
        if row.get("trigger_kind") == "schedule":
            cur.execute(
                "SELECT 1 FROM store_workflow_activations a JOIN tenant_memberships m "
                "ON m.tenant_id=a.tenant_id AND m.id=a.membership_ref "
                "AND m.user_id=a.actor_id::text "
                "AND m.role=a.acting_for_role AND m.status='active' "
                "WHERE a.tenant_id=%s AND a.store_id=%s AND a.workflow_id=%s "
                "AND a.command_id=%s AND a.revision=%s AND a.actor_id=%s FOR SHARE OF m",
                (
                    row["tenant_id"],
                    row["store_id"],
                    row["workflow_id"],
                    row["activation_command_id"],
                    row["revision"],
                    row["requested_by"],
                ),
            )
            if cur.fetchone() is None:
                self._finish(
                    cur,
                    row,
                    "cancelled",
                    {"reason_codes": ["activation_membership_changed"]},
                    "activation_membership_changed",
                )
                return False
        return True

    def execute(
        self, context: Any, workflow_run_id: str, *, assert_runnable: Callable[[], None]
    ) -> dict[str, Any]:
        identity = self._identity(context)
        store_id, run_id = str(identity.store_id), _uuid(workflow_run_id)
        assert_runnable()
        # A session lock spans the short per-node transactions without blocking owner controls.
        with self._connect() as lock:
            with lock.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT pg_try_advisory_lock(hashtextextended(%s,0)) AS acquired",
                    (f"workflow-run:{identity.tenant_id}:{store_id}:{run_id}",),
                )
                locked = cur.fetchone()["acquired"]
            if not locked:
                raise WorkflowConflict("같은 업무 실행이 이미 진행 중입니다.")
            try:
                return self._execute(context, identity, store_id, run_id, assert_runnable)
            finally:
                lock.execute(
                    "SELECT pg_advisory_unlock(hashtextextended(%s,0))",
                    (f"workflow-run:{identity.tenant_id}:{store_id}:{run_id}",),
                )

    def _execute(
        self,
        context: Any,
        identity: ProductIdentity,
        store_id: str,
        run_id: str,
        assert_runnable: Callable[[], None],
    ) -> dict[str, Any]:
        with self._session(identity, store_id) as cur:
            row = self._run(cur, identity, store_id, run_id)
            self._binding(row, context, identity)
            if row["status"] in _TERMINAL:
                return _dto(row)
            cur.execute(
                "SELECT definition,semantic_digest FROM store_workflow_revisions "
                "WHERE tenant_id=%s AND store_id=%s AND workflow_id=%s AND revision=%s",
                (identity.tenant_id, store_id, row["workflow_id"], row["revision"]),
            )
            revision = cur.fetchone()
            if revision["semantic_digest"] != row["semantic_digest"]:
                raise WorkflowConflict("저장한 실행 버전의 내용이 다릅니다.")
            cur.execute(
                "UPDATE store_workflow_runs SET status='running',agent_run_id=%s,"
                "updated_at=clock_timestamp() WHERE tenant_id=%s AND store_id=%s AND run_id=%s",
                (context.identity.run_id, identity.tenant_id, store_id, run_id),
            )

        def prior_output(cur: Any, node_id: str) -> dict[str, Any] | None:
            cur.execute(
                "SELECT output FROM store_workflow_run_steps WHERE tenant_id=%s AND "
                "store_id=%s AND run_id=%s AND node_id=%s",
                (identity.tenant_id, store_id, run_id, node_id),
            )
            prior = cur.fetchone()
            return None if prior is None else cast(dict[str, Any], prior["output"])

        def step(node: dict[str, Any], state: WorkflowState) -> dict[str, Any]:
            assert_runnable()
            cancelled = False
            decider: Decider | None = None
            if node["type"] == "decide":
                # The model call runs outside any transaction; a recorded answer is never re-asked.
                with self._session(identity, store_id) as cur:
                    current = self._run(cur, identity, store_id, run_id)
                    self._binding(current, context, identity)
                    cancelled = not self._current(cur, current)
                    prior = None if cancelled else prior_output(cur, node["id"])
                if cancelled:
                    raise _Cancelled
                if prior is not None:
                    return prior
                decider = _answered(self._ask(context, run_id, node, state, row["business_date"]))
                assert_runnable()
            with self._session(identity, store_id) as cur:
                current = self._run(cur, identity, store_id, run_id)
                self._binding(current, context, identity)
                if not self._current(cur, current):
                    cancelled = True
                else:
                    prior = prior_output(cur, node["id"])
                    if prior is not None:
                        return prior
                    cur.execute("SELECT clock_timestamp() AS now")
                    started = cur.fetchone()["now"]
                    output = self._node(cur, identity, row["business_date"], node, state, decider)
                    record = describe_step(node, output, state)
                    output = _json_safe(output)
                    cur.execute(
                        "INSERT INTO store_workflow_run_steps(tenant_id,store_id,run_id,node_id,"
                        "node_type,ordinal,output,started_at,finished_at,status,reason_codes,"
                        "source_refs,branch) SELECT %s,%s,%s,%s,%s,count(*)+1,%s,%s,"
                        "clock_timestamp(),%s,%s,%s,%s FROM store_workflow_run_steps "
                        "WHERE tenant_id=%s AND store_id=%s AND run_id=%s",
                        (
                            identity.tenant_id,
                            store_id,
                            run_id,
                            node["id"],
                            node["type"],
                            Jsonb(output),
                            started,
                            record["status"],
                            Jsonb(record["reason_codes"]),
                            Jsonb(record["source_refs"]),
                            record["branch"],
                            identity.tenant_id,
                            store_id,
                            run_id,
                        ),
                    )
            if cancelled:
                raise _Cancelled
            return output

        try:
            state = compile_workflow(revision["definition"], step).invoke(
                {}, {"recursion_limit": 66}
            )
            assert_runnable()
            with self._session(identity, store_id) as cur:
                current = self._run(cur, identity, store_id, run_id)
                self._binding(current, context, identity)
                if self._current(cur, current):
                    # A resumed graph can replay old verification; recheck before publication.
                    verification = self._node(
                        cur, identity, row["business_date"], {"type": "verify"}, state
                    )
                    result = self._node(
                        cur,
                        identity,
                        row["business_date"],
                        {"type": "notify"},
                        cast(WorkflowState, {**state, **verification}),
                    )["result"]
                    self._finish(cur, current, result["status"], result)
                return _dto(self._run(cur, identity, store_id, run_id))
        except _Cancelled:
            with self._session(identity, store_id) as cur:
                return _dto(self._run(cur, identity, store_id, run_id))

    def _node(
        self,
        cur: Any,
        identity: ProductIdentity,
        day: date,
        node: dict[str, Any],
        state: WorkflowState,
        decider: Decider | None = None,
    ) -> dict[str, Any]:
        def read(kind: str) -> dict[str, Any]:
            store_id = str(identity.store_id)
            if kind == "inventory":
                # The same locked reconciliation the inventory screen and manager read use.
                return _json_safe(
                    self._operations.inventory_status_from_cursor(cur, identity, store_id=store_id)
                )
            return self._finance.margins_from_cursor(
                cur, identity, store_id=store_id, business_date=day
            ).model_dump(mode="json")

        return evaluate_workflow_node(node, state, day, read, decider)

    def _ask(
        self, context: Any, run_id: str, node: dict[str, Any], state: WorkflowState, day: date
    ) -> float | None:
        """One Decision call per run step; any unusable answer becomes None (withheld)."""
        port = self._decisions(context) if self._decisions else None
        if port is None or state.get("reason_codes"):
            return None
        try:
            answers = port.decide(
                input=decision_evidence(state, day),
                questions=[
                    DecisionQuestion(
                        kind="predicate",
                        name=_DECISION_QUESTION,
                        instructions=node["parameters"]["question"],
                    )
                ],
                purpose=_DECISION_PURPOSE,
                request_id=str(
                    uuid5(NAMESPACE_URL, f"store-workflow-decision:{run_id}:{node['id']}")
                ),
                timeout_s=_THRESHOLDS.workflow_timeout_s,
            )
        except Exception:  # noqa: BLE001 - the port reports refusals and outages as exceptions
            return None
        return predicate_probability(answers, _DECISION_QUESTION)


def evaluate_workflow_node(
    node: dict[str, Any],
    state: WorkflowState,
    day: date,
    reader: Reader,
    decider: Decider | None = None,
) -> dict[str, Any]:
    """Shared node semantics; trials supply synthetic data and answers without live access."""
    kind = node["type"]
    # Runs recorded before inventory existed carry no source kind and are margin runs.
    source_kind = state.get("source_kind", "margin")
    inventory = source_kind == "inventory"
    if kind == "start":
        return {"last": node["id"]}
    if kind == "read":
        source_kind = READ_SOURCES[node["parameters"]["source"]]
        source = reader(source_kind)
        problems = _inventory_problems if source_kind == "inventory" else _source_problems
        return {"source": source, "source_kind": source_kind, "reason_codes": problems(source)}
    if kind == "calculate":
        if inventory:
            return {"shortage": _inventory_shortage(state["source"], day)}
        return {"margin": {key: state["source"]["data"][key] for key in _TOTAL_KEYS}}
    if kind == "condition":
        parameters = node["parameters"]
        value = not state["reason_codes"]
        if parameters["predicate"] == "amount_below":
            value = value and (
                state["margin"]["total_direct_cost_margin_krw"] < parameters["threshold"]
            )
        elif parameters["predicate"] == "count_above":
            value = value and state["shortage"]["count"] > parameters["threshold"]
        return {"branch": "yes" if value else "no"}
    if kind == "decide":
        return _decide(node, state, decider)
    if kind == "verify":
        latest = reader(source_kind)
        problems = _inventory_problems if inventory else _source_problems
        reasons = list(dict.fromkeys([*state["reason_codes"], *problems(latest)]))
        if inventory:
            changed = latest.get("state_ref") != state["source"].get("state_ref") or (
                _inventory_shortage(latest, day) != state["shortage"]
            )
        else:
            changed = _source_identity(latest) != _source_identity(state["source"]) or any(
                latest["data"][key] != state["margin"][key] for key in _TOTAL_KEYS
            )
        if changed:
            reasons.append("source_changed")
        return {"verified": not reasons, "reason_codes": reasons}
    if kind != "notify":
        raise InvalidValue("지원하지 않는 업무 단계입니다.")
    reasons = state["reason_codes"]
    # A Decision reason added after verification still withholds the published result.
    verified = bool(state.get("verified")) and not reasons
    if inventory:
        return {"result": _inventory_result(state, day, reasons, verified)}
    source_refs = [item["source_ref"] for item in state["source"]["source_evidence"]]
    claims = (
        [
            {
                "claim_key": key,
                "value": state["margin"][field],
                "evidence_ref": f"margin-day:{day.isoformat()}",
            }
            for key, field in (
                ("direct_cost_margin_krw", "total_direct_cost_margin_krw"),
                ("direct_cost_margin_rate", "direct_cost_margin_rate"),
            )
        ]
        if verified
        else []
    )
    notice = withheld_notice("direct_cost_margin", reasons)
    return {
        "result": {
            "status": "completed" if verified else "withheld",
            "business_date": day.isoformat(),
            "verified": verified,
            "reason_codes": reasons,
            "margin": state["margin"] if verified else None,
            "source_refs": source_refs,
            "margin_projection": {
                "schema_version": "manager-work-context.v1",
                "feature_id": "F05",
                "coverage": "complete" if verified else "partial",
                "data": {
                    **state["margin"],
                    "business_date": day.isoformat(),
                    "source_refs": source_refs,
                },
                "missing_inputs": reasons,
            },
            "answer_claims": claims,
            "answer_text": " ".join(
                render_margin_claim_text(claim["claim_key"], claim["value"]) for claim in claims
            )
            if claims
            else notice,
            "delivery": "stored_in_app",
            "external_effect_count": 0,
            "message": (
                f"{day.isoformat()} 직접 원재료비 기준 마진을 원천 자료와 대조했습니다."
                if verified
                else notice
            ),
        }
    }


def _inventory_result(
    state: WorkflowState, day: date, reasons: list[str], verified: bool
) -> dict[str, Any]:
    """Shortages are reported in the app only; ordering stays a separate, approved action."""
    notice = withheld_notice("inventory_shortage", reasons)
    count = state["shortage"]["count"]
    return {
        "result_kind": "inventory_shortage",
        "status": "completed" if verified else "withheld",
        "business_date": day.isoformat(),
        "verified": verified,
        "reason_codes": reasons,
        "margin": None,
        "shortage": state["shortage"] if verified else None,
        "source_refs": _evidence_refs(state["source"]),
        "answer_claims": [],
        "answer_text": f"재주문 시점이 된 재고 품목은 {count}개입니다." if verified else notice,
        "delivery": "stored_in_app",
        "external_effect_count": 0,
        "message": (
            f"{day.isoformat()} 재고 원천 자료와 대조해 재주문 시점이 된 품목을 확인했습니다."
            if verified
            else notice
        ),
    }


def _evidence_refs(source: dict[str, Any] | None) -> list[str]:
    if source is not None and "items" in source:
        return sorted({item["snapshot_ref"] for item in source["items"]})
    return [item["source_ref"] for item in (source or {}).get("source_evidence") or []]


def describe_step(
    node: dict[str, Any], output: dict[str, Any], state: WorkflowState
) -> dict[str, Any]:
    """Timeline summary of one step; the full output stays in the step row."""
    kind = node["type"]
    if kind == "notify":
        result = output["result"]
        return {
            "status": result["status"],
            "reason_codes": list(result["reason_codes"]),
            "source_refs": list(result["source_refs"]),
            "branch": None,
        }
    if kind == "decide":
        decision = output["decision"]
        return {
            "status": "completed" if decision["status"] == "answered" else "withheld",
            "reason_codes": [code for code in output["reason_codes"] if code in DECISION_REASONS],
            "source_refs": [],
            "branch": output["branch"],
        }
    reasons: list[str] = (
        list(output.get("reason_codes") or []) if kind in {"read", "verify"} else []
    )
    withheld = bool(reasons) or (kind == "verify" and not output.get("verified", False))
    sources = (
        _evidence_refs(output.get("source"))
        if kind == "read"
        else _evidence_refs(state.get("source"))
        if kind == "verify"
        else []
    )
    return {
        "status": "withheld" if withheld else "completed",
        "reason_codes": reasons,
        "source_refs": sources,
        "branch": output.get("branch") if kind == "condition" else None,
    }


def step_dto(row: dict[str, Any]) -> dict[str, Any]:
    started, finished = row.get("started_at"), row.get("finished_at")
    return {
        **{key: row[key] for key in ("node_id", "node_type", "ordinal", "output")},
        "status": row.get("status"),
        "reason_codes": row.get("reason_codes") or [],
        "source_refs": row.get("source_refs") or [],
        "branch": row.get("branch"),
        "started_at": started.isoformat() if started else None,
        "finished_at": finished.isoformat() if finished else None,
        "duration_ms": round((finished - started).total_seconds() * 1000)
        if started and finished
        else None,
    }
