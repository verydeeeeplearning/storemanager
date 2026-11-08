"""Synthetic-only trials reuse the live graph and nodes without a live data reader."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import UTC, date, datetime
from importlib.metadata import version
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from psycopg.types.json import Jsonb

from src.domain.entities.store_workflow import (
    MAX_SHORTAGE_THRESHOLD,
    WorkflowConflict,
    WorkflowDefinition,
)
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import AuthoringIdentity
from src.infrastructure.persistence.store_workflows import PostgresStoreWorkflowRepository
from src.infrastructure.runtime.store_workflow_engine import (
    WorkflowState,
    _uuid,
    compile_workflow,
    describe_step,
    evaluate_workflow_node,
)
from src.infrastructure.runtime.store_workflow_evaluator import synthetic_decider, synthetic_reader

if TYPE_CHECKING:
    from src.domain.interfaces.ports.store_workflow_trials import StoreWorkflowTrialsPort

    def _trial_contract(adapter: PostgresStoreWorkflowTrials) -> StoreWorkflowTrialsPort:
        return adapter


_MARGIN_INPUTS = {"sales_krw", "direct_cost_krw"}
# The standard check needs one more than the largest threshold; trials allow the same headroom.
_MAX_TRIAL_SHORTAGE = 2 * MAX_SHORTAGE_THRESHOLD


def _inputs(value: Any) -> dict[str, Any]:
    keys = set(value) if isinstance(value, dict) else set()
    margin, inventory = _MARGIN_INPUTS <= keys, "shortage_count" in keys
    if (
        not isinstance(value, dict)
        or keys - _MARGIN_INPUTS - {"shortage_count", "incomplete", "stale", "decision"}
        or margin == inventory
        or (inventory and keys & _MARGIN_INPUTS)
    ):
        raise InvalidValue("시험용 매출과 직접 원재료비, 또는 재고 부족 품목 수를 입력해 주세요.")
    for key in _MARGIN_INPUTS & keys:
        if type(value[key]) is not int or not 0 <= value[key] <= 10**12:
            raise InvalidValue("시험 금액은 0~1조 원의 정수로 입력해 주세요.")
    if inventory and (
        type(value["shortage_count"]) is not int
        or not 0 <= value["shortage_count"] <= _MAX_TRIAL_SHORTAGE
    ):
        raise InvalidValue("시험할 부족 품목 수는 0~2,000개의 정수로 입력해 주세요.")
    for key in ("incomplete", "stale"):
        if key in value and type(value[key]) is not bool:
            raise InvalidValue("자료 누락과 오래된 자료 여부는 참/거짓으로 입력해 주세요.")
    if "decision" in value and value["decision"] not in ("yes", "no", "unavailable"):
        raise InvalidValue("시험할 Decision 답은 예, 아니요, 받지 못함 중에서 골라 주세요.")
    normalized = {key: value[key] for key in keys & (_MARGIN_INPUTS | {"shortage_count"})}
    normalized |= {"incomplete": value.get("incomplete", False), "stale": value.get("stale", False)}
    if "decision" in value:
        normalized["decision"] = value["decision"]
    return normalized


def _simulation(value: Any) -> Any:
    """Keep internal verification useful while preventing live grounding receipts."""
    if isinstance(value, list):
        return [_simulation(item) for item in value]
    if isinstance(value, dict):
        return {
            ("simulated_verified" if key == "verified" else key): _simulation(item)
            for key, item in value.items()
            if key
            not in {"answer_claims", "answer_text", "margin_projection", "delivery", "message"}
        }
    return value


def _dto(row: dict[str, Any]) -> dict[str, Any]:
    return {
        **{key: str(row[key]) for key in ("trial_id", "workflow_id", "store_id")},
        **{
            key: row[key]
            for key in (
                "revision",
                "semantic_digest",
                "definition",
                "input_snapshot",
                "runtime",
                "runtime_version",
                "mode",
                "simulation_only",
                "status",
                "steps",
                "simulation_result",
                "error_code",
            )
        },
        "business_date": row["business_date"].isoformat(),
        "created_at": row["created_at"].isoformat(),
    }


class PostgresStoreWorkflowTrials:
    def __init__(
        self,
        conn_factory: Callable[[], Any],
        *,
        assert_current: Callable[[Any], None] | None = None,
    ) -> None:
        self._repository = PostgresStoreWorkflowRepository(
            conn_factory, assert_current=assert_current
        )

    def submit(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str,
        *,
        command_id: str,
        draft_revision: int,
        synthetic_inputs: dict[str, Any],
        business_date: str | date,
        assert_current: Callable[[Any], None] | None = None,
    ) -> dict[str, Any]:
        store_id, workflow_id, command_id = _uuid(store_id), _uuid(workflow_id), _uuid(command_id)
        if type(draft_revision) is not int or draft_revision < 1:
            raise InvalidValue("시험할 업무 버전을 확인해 주세요.")
        inputs = _inputs(synthetic_inputs)
        try:
            day = (
                date.fromisoformat(business_date)
                if isinstance(business_date, str)
                else business_date
            )
            if type(day) is not date:
                raise ValueError
        except (ValueError, TypeError) as exc:
            raise InvalidValue("시험할 영업일을 YYYY-MM-DD로 입력해 주세요.") from exc
        request = {
            "workflow_id": workflow_id,
            "revision": draft_revision,
            "actor_id": identity.actor_id,
            "inputs": inputs,
            "business_date": day.isoformat(),
        }
        digest = hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()
        with self._repository._session(identity, store_id) as cur:
            if assert_current is not None:
                assert_current(cur)
            cur.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                (f"workflow-trial:{identity.tenant_id}:{store_id}:{command_id}",),
            )
            cur.execute(
                "SELECT * FROM store_workflow_trials WHERE tenant_id=%s AND store_id=%s "
                "AND command_id=%s",
                (identity.tenant_id, store_id, command_id),
            )
            prior = cur.fetchone()
            if prior is not None:
                if prior["request_digest"] != digest:
                    raise WorkflowConflict("같은 시험 명령으로 다른 입력을 요청할 수 없습니다.")
                return _dto(prior)
            head = self._repository._head(cur, identity, store_id, workflow_id, lock=True)
            if head["draft_revision"] != draft_revision:
                raise WorkflowConflict("시험할 업무 버전이 바뀌었습니다.")
            definition = WorkflowDefinition.from_dict(head["definition"])
            steps: list[dict[str, Any]] = []
            reader, decider = synthetic_reader(inputs, day), synthetic_decider(inputs)

            def step(node: dict[str, Any], state: WorkflowState) -> dict[str, Any]:
                started = datetime.now(UTC)
                output = evaluate_workflow_node(node, state, day, reader, decider)
                steps.append(
                    {
                        "node_id": node["id"],
                        "node_type": node["type"],
                        "ordinal": len(steps) + 1,
                        "output": _simulation(output),
                        **describe_step(node, output, state),
                        "started_at": started.isoformat(),
                        "finished_at": datetime.now(UTC).isoformat(),
                    }
                )
                return output

            error, result = None, {}
            try:
                state = compile_workflow(definition.to_dict(), step).invoke(
                    {}, {"recursion_limit": 66}
                )
                result = _simulation(state["result"])
                result["message"] = (
                    "합성 자료로 시험한 결과입니다. 실제 가게의 운영 결과가 아닙니다."
                )
            except Exception as exc:
                error = type(exc).__name__
                result = {"reason_codes": [error], "message": "시험 실행을 마치지 못했습니다."}
            if assert_current is not None:
                assert_current(cur)
            cur.execute(
                "INSERT INTO store_workflow_trials(tenant_id,store_id,trial_id,workflow_id,"
                "revision,"
                "semantic_digest,definition,command_id,requested_by,request_digest,business_date,"
                "input_snapshot,runtime,runtime_version,mode,simulation_only,status,steps,"
                "simulation_result,error_code) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,"
                "'langgraph',%s,'deterministic',true,%s,%s,%s,%s) "
                "RETURNING *",
                (
                    identity.tenant_id,
                    store_id,
                    str(uuid4()),
                    workflow_id,
                    draft_revision,
                    definition.semantic_digest,
                    Jsonb(definition.to_dict()),
                    command_id,
                    identity.actor_id,
                    digest,
                    day,
                    Jsonb(inputs),
                    version("langgraph"),
                    "failed" if error else "completed",
                    Jsonb(steps),
                    Jsonb(result),
                    error,
                ),
            )
            return _dto(cur.fetchone())

    def list(
        self, identity: AuthoringIdentity, store_id: str, workflow_id: str
    ) -> list[dict[str, Any]]:
        with self._repository._session(identity, _uuid(store_id)) as cur:
            self._repository._head(cur, identity, store_id, _uuid(workflow_id))
            cur.execute(
                "SELECT * FROM store_workflow_trials WHERE tenant_id=%s AND store_id=%s "
                "AND workflow_id=%s ORDER BY created_at DESC,trial_id LIMIT 100",
                (identity.tenant_id, store_id, workflow_id),
            )
            return [_dto(row) for row in cur.fetchall()]
