"""Standard checks reuse the live node semantics on synthetic data and store nothing."""

from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from src.infrastructure.runtime.store_workflow_engine import (
    Decider,
    Reader,
    WorkflowState,
    compile_workflow,
    evaluate_workflow_node,
)

if TYPE_CHECKING:
    from src.domain.interfaces.ports.store_workflow_evaluator import StoreWorkflowEvaluatorPort

    def _evaluator_contract(adapter: SyntheticWorkflowEvaluator) -> StoreWorkflowEvaluatorPort:
        return adapter


def synthetic_source(inputs: dict[str, Any], day: date) -> dict[str, Any]:
    """Shape synthetic amounts like the finance projection that the read node consumes."""
    sales, cost = inputs["sales_krw"], inputs["direct_cost_krw"]
    stamp = f"{day.isoformat()}T12:00:00+09:00"
    return {
        "projection_as_of": stamp,
        "source_evidence": [
            {
                "source_ref": "synthetic:workflow-trial",
                "watermark": "1",
                "observed_at": stamp,
                "freshness": {"is_stale": inputs["stale"]},
            }
        ],
        "data": {
            "total_sales_krw": sales,
            "total_direct_ingredient_cost_krw": cost,
            "total_direct_cost_margin_krw": sales - cost,
            "direct_cost_margin_rate": (sales - cost) / sales if sales else 0,
            "calculation_status": "incomplete" if inputs["incomplete"] else "complete",
            "totals_scope": "all_priced_sales",
            "input_completeness_ratio": 0 if inputs["incomplete"] else 1,
            "missing_fields": ["synthetic_missing"] if inputs["incomplete"] else [],
        },
    }


def synthetic_inventory_source(inputs: dict[str, Any], day: date) -> dict[str, Any]:
    """Shape a synthetic shortage count like the inventory status read the node consumes."""
    count, stale = inputs["shortage_count"], inputs["stale"]
    stamp = f"{day.isoformat()}T12:00:00+09:00"
    later = (day + timedelta(days=7)).isoformat()

    def item(sku: str, reorder_on: str) -> dict[str, Any]:
        return {
            "sku": sku,
            "snapshot_ref": "synthetic:workflow-trial",
            "observed_at": stamp,
            "unit": "ea",
            "available_quantity": "0" if reorder_on == day.isoformat() else "10",
            "status": "blocked" if stale else "proposal_ready",
            "reorder_on": reorder_on,
            "depletion_on": reorder_on,
            "warnings": ["inventory_stale"] if stale else [],
        }

    items = [item(f"synthetic-{index:04d}", day.isoformat()) for index in range(1, count + 1)]
    state = json.dumps([count, stale, inputs["incomplete"], day.isoformat()])
    return {
        "snapshot": {"id": "synthetic", "observed_at": stamp},
        "projection_business_date": day.isoformat(),
        "catalog_complete": not inputs["incomplete"],
        "truncated": False,
        "state_ref": hashlib.sha256(state.encode()).hexdigest(),
        "items": [*items, item("synthetic-healthy", later)],
    }


def synthetic_reader(inputs: dict[str, Any], day: date) -> Reader:
    def read(kind: str) -> dict[str, Any]:
        if kind == "inventory":
            return synthetic_inventory_source(inputs, day)
        return synthetic_source(inputs, day)

    return read


def synthetic_decider(inputs: dict[str, Any]) -> Decider:
    """Trials and checks never call a model; the synthetic answer stands in for Decision."""
    probability = {"yes": 0.9, "no": 0.1}.get(inputs.get("decision", "yes"))
    return lambda node, state: probability


class SyntheticWorkflowEvaluator:
    def evaluate(
        self,
        definition: dict[str, Any],
        *,
        synthetic_inputs: dict[str, Any],
        business_date: date,
    ) -> dict[str, Any]:
        inputs = {"incomplete": False, "stale": False, **synthetic_inputs}
        branches: dict[str, str] = {}
        reader, decider = synthetic_reader(inputs, business_date), synthetic_decider(inputs)

        def step(node: dict[str, Any], state: WorkflowState) -> dict[str, Any]:
            output = evaluate_workflow_node(node, state, business_date, reader, decider)
            if node["type"] in ("condition", "decide"):
                branches[node["id"]] = output["branch"]
            return output

        state = compile_workflow(definition, step).invoke({}, {"recursion_limit": 66})
        return {"status": state["result"]["status"], "branches": branches, "error_code": None}
