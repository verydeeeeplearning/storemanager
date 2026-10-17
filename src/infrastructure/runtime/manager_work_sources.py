"""Read-only, current-authority projections for the three manager workloads.

Finance remains its canonical calculator. Schedule preparation/confirmation,
grant eligibility/dossier lifecycle and source ingestion remain their owners.
These projections are observations, not normalized events or decision authority.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from typing import Any, Literal, cast

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ContextFact, Observation, RuntimeIdentity, TenantScope
from src.domain.services.korea_time import KST
from src.domain.services.manager_workload_catalog import MANAGER_WORKLOAD_ROUTES
from src.infrastructure.api.feature_entitlements import require_store_feature
from src.infrastructure.api.finance import PostgresFinanceService
from src.infrastructure.api.internal_operations import PostgresInternalOperationsService
from src.infrastructure.api.schedules import _self_vacancy_response_state
from src.infrastructure.persistence.demand_ledger import LedgerWriter
from src.infrastructure.persistence.inventory_demand_projection import read_demand_ledger
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.runtime.tool_execution import local_read_projection_fits


class PostgresManagerWorkSources:
    def __init__(
        self,
        conn_factory: Callable[[], Any],
        *,
        expected_grant_sources: tuple[str, ...],
        source_stale_after: timedelta = timedelta(hours=48),
    ) -> None:
        if (
            not expected_grant_sources
            or len(expected_grant_sources) > 20
            or len(set(expected_grant_sources)) != len(expected_grant_sources)
        ):
            raise InvalidValue("manager grant observation requires explicit source coverage")
        if not timedelta(0) < source_stale_after <= timedelta(days=365):
            raise InvalidValue("manager source freshness must be explicitly bounded")
        self._connect = conn_factory
        self._access = PostgresManagerRepositoryAccess(conn_factory)
        self._finance = PostgresFinanceService(conn_factory)
        self._operations = PostgresInternalOperationsService(conn_factory)
        self._sources, self._stale_after = expected_grant_sources, source_stale_after

    def read(self, identity: RuntimeIdentity, scope: TenantScope) -> dict[str, Any]:
        human, work_scope, _, _ = self._input(identity, scope)
        actor = self._access.resolve_human(human, scope=work_scope)
        with self._access.session(work_scope, actor, repeatable_read=True) as cur:
            return self.read_from_cursor(cur, identity, scope)

    @staticmethod
    def _input(
        identity: RuntimeIdentity, scope: TenantScope
    ) -> tuple[ProductIdentity, ManagerWorkScope, str, date | None]:
        if (
            identity.tenant_id != getattr(scope, "tenant_id", None)
            or not identity.store_id
            or identity.auth_type != "on_behalf_of"
            or identity.caller_actor_id != identity.actor_id
            or identity.actor_role not in {"owner", "hq_admin", "store_manager"}
        ):
            raise PermissionDenied("manager source requires current on-behalf store authority")
        feature = identity.authority_context.get("manager_feature_id")
        if not isinstance(feature, str) or feature not in MANAGER_WORKLOAD_ROUTES:
            raise PermissionDenied("manager source requires an explicit workload feature")
        human = ProductIdentity(
            identity.tenant_id,
            identity.actor_id,
            cast(Literal["owner", "hq_admin", "store_manager"], identity.actor_role),
            identity.store_id,
        )
        work_scope = ManagerWorkScope(identity.tenant_id, identity.store_id)
        business_day = identity.authority_context.get("manager_business_date")
        if business_day is not None:
            try:
                day = date.fromisoformat(str(business_day))
            except ValueError:
                raise InvalidValue("manager source date must be canonical ISO date") from None
            if day.isoformat() != business_day:
                raise InvalidValue("manager source date must be canonical ISO date")
        else:
            day = None
        return human, work_scope, feature, day

    def read_from_cursor(
        self, cur: Any, identity: RuntimeIdentity, scope: TenantScope
    ) -> dict[str, Any]:
        human, work_scope, feature, day = self._input(identity, scope)
        assert identity.store_id is not None
        self._access._human_scope(cur.connection, cur, human, work_scope)
        require_store_feature(cur, human, identity.store_id, feature=feature)
        if feature in {"F03", "F05"} and day is None:
            return self._base(feature, "unknown", {}, ["input:date"])
        if feature == "F03":
            assert day is not None
            return self._staffing(cur, identity, day)
        if feature == "F06":
            return self._grants(cur, identity)
        if feature == "F07":
            view = identity.authority_context.get("manager_inventory_view", "stock")
            if view == "demands":
                return self._inventory_demands(cur, human, identity)
            if view != "stock":
                raise InvalidValue("inventory view must be stock or demands")
            return self._inventory(cur, human, identity)
        assert day is not None
        envelope = self._finance.margins_from_cursor(
            cur, human, store_id=str(identity.store_id), business_date=day
        )
        data = envelope.data
        stale = any(
            item.freshness.is_stale or item.observed_at > envelope.projection_as_of
            for item in envelope.source_evidence
        )
        coverage = (
            "unknown"
            if data.direct_cost_margin_rate is None
            else (
                "stale"
                if stale
                else (
                    "complete"
                    if data.calculation_status == "complete"
                    and data.input_completeness_ratio == 1
                    and not data.missing_fields
                    else "partial"
                )
            )
        )
        return self._base(
            feature,
            coverage,
            {
                "business_date": day.isoformat(),
                "calculation_status": data.calculation_status,
                "totals_scope": data.totals_scope,
                "total_sales_krw": data.total_sales_krw,
                "total_direct_ingredient_cost_krw": data.total_direct_ingredient_cost_krw,
                "direct_cost_margin_rate": data.direct_cost_margin_rate,
                "missing_fields": list(data.missing_fields),
                "input_completeness_ratio": data.input_completeness_ratio,
                "included_costs": list(data.included_costs),
                "excluded_costs": list(data.excluded_costs),
                "forbidden_claims": list(data.forbidden_claims),
                "accuracy_warnings": list(data.accuracy_warnings),
                "data_source_mode": envelope.data_source_mode.value,
                "source_refs": [str(s.source_ref) for s in envelope.source_evidence],
                "source_evidence": [
                    {
                        "source_ref": str(item.source_ref),
                        "watermark": item.watermark,
                        "observed_at": item.observed_at.isoformat(),
                        "stale_after": item.freshness.stale_after.isoformat(),
                        "is_stale": item.freshness.is_stale
                        or item.observed_at > envelope.projection_as_of,
                    }
                    for item in envelope.source_evidence
                ],
            },
            ["input:cost_coverage"] if coverage != "complete" else [],
        )

    def _inventory_demands(
        self, cur: Any, human: ProductIdentity, identity: RuntimeIdentity, *, read_limit: int = 3
    ) -> dict[str, Any]:
        assert identity.store_id is not None
        selectors = {
            key: identity.authority_context.get(f"manager_inventory_{key}")
            for key in (
                "sku",
                "demand_id",
                "after_demand_id",
                "after_allocation_id",
                "expected_state_ref",
            )
        }
        if any(value is not None and not isinstance(value, str) for value in selectors.values()):
            raise InvalidValue("inventory demand selectors must be text")
        text_selectors = {key: cast(str | None, value) for key, value in selectors.items()}
        ledger = read_demand_ledger(
            cur,
            LedgerWriter(identity.tenant_id, identity.store_id, human.actor_id),
            limit=read_limit,
            **text_selectors,
        )
        allocation_more = any(item.get("allocations_truncated") for item in ledger["items"])
        missing = (["input:inventory_demand_continuation"] if ledger["truncated"] else []) + (
            ["input:inventory_allocation_continuation"] if allocation_more else []
        )
        if ledger["restart_required"]:
            missing = ["input:inventory_demand_first_page"]
        result = self._base(
            "F07",
            "unknown" if ledger["restart_required"] else "partial" if missing else "complete",
            {
                "demand_ledger": ledger,
                "forbidden_claims": [
                    "provider_ordered",
                    "provider_accepted",
                    "stockout_reduced",
                    "waste_reduced",
                ],
            },
            missing,
        )
        if not local_read_projection_fits(result):
            if read_limit == 1:
                raise InvalidValue("inventory demand exceeds the bounded local read projection")
            return self._inventory_demands(cur, human, identity, read_limit=max(1, read_limit // 2))
        return result

    def _inventory(
        self, cur: Any, human: ProductIdentity, identity: RuntimeIdentity, *, read_limit: int = 50
    ) -> dict[str, Any]:
        assert identity.store_id is not None
        queried_sku = identity.authority_context.get("manager_inventory_sku")
        if queried_sku is not None and not isinstance(queried_sku, str):
            raise InvalidValue("manager inventory sku must be text")
        after_sku = identity.authority_context.get("manager_inventory_after_sku")
        expected_state_ref = identity.authority_context.get("manager_inventory_expected_state_ref")
        if after_sku is not None and not isinstance(after_sku, str):
            raise InvalidValue("manager inventory continuation must be text")
        if expected_state_ref is not None and not isinstance(expected_state_ref, str):
            raise InvalidValue("manager inventory state reference must be text")
        stock = self._operations.inventory_status_from_cursor(
            cur,
            human,
            store_id=identity.store_id,
            sku=queried_sku,
            limit=read_limit,
            after_sku=after_sku,
            expected_state_ref=expected_state_ref,
        )
        snapshot = stock["snapshot"]
        if snapshot is not None:
            snapshot = {
                **snapshot,
                "observed_at": snapshot["observed_at"].astimezone(KST).isoformat(),
            }
        cur.execute(
            "SELECT f.id::text,f.payload,f.created_at,f.quality_score::float8 AS input_quality,"
            "e.id::text AS evaluation_id,e.relative_error::float8 AS forecast_error,"
            "e.actual_units,e.predicted_units,e.absolute_error_units,e.revision "
            "FROM forecasts f LEFT JOIN LATERAL (SELECT id,relative_error,actual_units,"
            "predicted_units,absolute_error_units,"
            "revision FROM forecast_evaluations WHERE tenant_id=f.tenant_id "
            "AND store_id=f.store_id AND forecast_id=f.id "
            "ORDER BY revision DESC LIMIT 1) e ON true "
            "WHERE f.tenant_id=%s AND f.store_id=%s ORDER BY f.created_at DESC,f.id DESC LIMIT 1",
            (identity.tenant_id, identity.store_id),
        )
        forecast = cur.fetchone()
        forecast_data = (
            None
            if forecast is None
            else {
                "forecast_ref": f"state:forecasts:{forecast['id']}",
                "created_at": forecast["created_at"].astimezone(KST).isoformat(),
                "target_start": forecast["payload"].get("target_start"),
                "target_end": forecast["payload"].get("target_end"),
                "horizon_days": forecast["payload"].get("horizon_days"),
                "training_cutoff": forecast["payload"].get("training_cutoff"),
                "evaluation_mode": forecast["payload"].get("evaluation_mode"),
                "model_version": forecast["payload"].get("model_version"),
                "date_coverage": forecast["payload"].get("date_coverage"),
                "input_quality": forecast["input_quality"],
                "input_quality_basis": forecast["payload"].get("quality_basis"),
                "sample_count": forecast["payload"].get("sample_count"),
                "daily_expected_units": forecast["payload"].get("expected_units")
                if forecast["payload"].get("date_coverage") == "all"
                else None,
                "sample_mean_units": forecast["payload"].get("expected_units")
                if forecast["payload"].get("date_coverage") != "all"
                else None,
                "period_expected_units": forecast["payload"].get("order_units"),
                "evaluation_ref": (
                    f"state:forecast_evaluations:{forecast['evaluation_id']}"
                    if forecast["evaluation_id"]
                    else None
                ),
                "period_predicted_units_at_evaluation": forecast["predicted_units"],
                "period_actual_units": forecast["actual_units"],
                "period_absolute_error_units": forecast["absolute_error_units"],
                "period_relative_error": forecast["forecast_error"],
                "error_basis": (
                    "abs(period_predicted_units-period_actual_units)/period_actual_units"
                ),
                "scope": "whole_store_sales_units_not_sku_purchase_quantity",
                "evaluation_revision": forecast["revision"],
            }
        )
        items = stock["items"]
        complete = (
            bool(items)
            and (queried_sku is not None or stock.get("catalog_complete", False))
            and all(item["status"] == "proposal_ready" for item in items)
        )
        model_items = []
        for item in items:
            model_item = {
                key: value
                for key, value in item.items()
                if key not in {"quantity", "formula_inputs"}
            }
            if "formula_inputs" in item:
                formula = item["formula_inputs"]
                model_item["order_calculation"] = {
                    "target_period_demand": formula["target_period_demand"],
                    "safety_stock": formula["safety_stock"],
                    "available_stock_to_use": formula["usable_on_hand"],
                    "recorded_order_balance_quantity": formula["recorded_order_balance_quantity"],
                    "confirmed_pending_quantity": formula["supplier_confirmed_inbound"],
                    "potential_pending_quantity": formula["potential_inbound"],
                    "uncovered_without_potential_inbound": formula[
                        "uncovered_without_potential_inbound"
                    ],
                    "balance_basis": "manual_order_and_supplier_facts_not_allocation_confirmation",
                }
                for key in (
                    "other_period_inbound_quantity",
                    "period_occupied_inbound_quantity",
                    "period_confirmed_inbound_quantity",
                    "period_potential_inbound_quantity",
                ):
                    if key in formula:
                        model_item["order_calculation"][key] = formula[key]
            model_items.append(model_item)
        result = self._base(
            "F07",
            "complete" if complete else "partial" if snapshot else "unknown",
            {
                "inventory": {**stock, "snapshot": snapshot, "items": model_items},
                "forecast": forecast_data,
                "source_refs": sorted({item["snapshot_ref"] for item in items})
                + ([forecast_data["forecast_ref"]] if forecast_data else []),
                "forbidden_claims": [
                    "provider_ordered",
                    "provider_accepted",
                    "stockout_reduced",
                    "waste_reduced",
                ],
            },
            list(
                dict.fromkeys(
                    (["input:inventory_continuation"] if stock.get("truncated", False) else [])
                    + (
                        ["input:inventory_policy"]
                        if any("policy_missing" in item["warnings"] for item in items)
                        else []
                    )
                    + (
                        ["input:inventory_reconciliation"]
                        if not items or any(item["stock_state"] != "complete" for item in items)
                        else []
                    )
                )
            ),
        )
        if not local_read_projection_fits(result):
            if read_limit == 1:
                raise InvalidValue("inventory item exceeds the bounded local read projection")
            return self._inventory(cur, human, identity, read_limit=max(1, read_limit // 2))
        return result

    @staticmethod
    def _base(
        feature: str, coverage: str, data: dict[str, Any], missing: list[str]
    ) -> dict[str, Any]:
        return {
            "schema_version": "manager-work-context.v1",
            "feature_id": feature,
            "business_capability_ref": MANAGER_WORKLOAD_ROUTES[feature].business_capability_ref,
            "coverage": coverage,
            "data": data,
            "missing_inputs": missing,
        }

    def _staffing(self, cur: Any, identity: RuntimeIdentity, day: date) -> dict[str, Any]:
        week = day - timedelta(days=day.weekday())
        cur.execute(
            "SELECT id::text,current_draft_version,confirmed_version,status,updated_at,timezone "
            "FROM schedule_cycles WHERE tenant_id=%s AND store_id=%s AND week_start=%s",
            (identity.tenant_id, identity.store_id, week),
        )
        cycle = cur.fetchone()
        if cycle is None:
            return self._base(
                "F03", "unknown", {"week_start": week.isoformat()}, ["input:staff_response"]
            )
        cur.execute(
            "SELECT jsonb_array_length(uncovered_slots) AS uncovered_count, "
            "jsonb_array_length(hard_violations) AS violation_count,blocking_inputs,payload_hash "
            "FROM schedule_draft_versions WHERE tenant_id=%s AND cycle_id=%s AND version=%s",
            (identity.tenant_id, cycle["id"], cycle["current_draft_version"]),
        )
        draft = cur.fetchone()
        cur.execute(
            "SELECT count(*) AS response_count,max(created_at) AS latest_response_at, "
            "coalesce(sum(version),0) AS response_version_sum "
            "FROM (SELECT DISTINCT ON (staff_id) created_at,version "
            "FROM schedule_availability_versions WHERE tenant_id=%s AND store_id=%s "
            "AND cycle_id=%s ORDER BY staff_id,version DESC) latest",
            (identity.tenant_id, identity.store_id, cycle["id"]),
        )
        responses = cur.fetchone()
        cur.execute(
            "SELECT count(*) AS reply_count,max(a.created_at) AS latest_reply_at,"
            "encode(sha256(convert_to(coalesce(string_agg("
            "a.id::text||':'||a.payload_hash,'|' ORDER BY a.created_at,a.id),''),"
            "'UTF8')),'hex') AS reply_watermark "
            "FROM schedule_vacancy_artifacts a JOIN schedule_vacancies v "
            "ON v.tenant_id=a.tenant_id AND v.id=a.vacancy_id AND v.store_id=a.store_id "
            "WHERE a.tenant_id=%s AND a.store_id=%s "
            "AND a.artifact_kind IN ('candidate_response','withdrawal','employee_objection') "
            "AND timezone(%s,v.shift_start_at)::date BETWEEN %s AND %s",
            (
                identity.tenant_id,
                identity.store_id,
                cycle["timezone"],
                week,
                week + timedelta(days=6),
            ),
        )
        replies = cur.fetchone()
        return self._base(
            "F03",
            "complete" if draft is not None and not draft["blocking_inputs"] else "partial",
            {
                "cycle_ref": f"state:schedule_cycles:{cycle['id']}",
                "week_start": week.isoformat(),
                "status": cycle["status"],
                "current_draft_version": cycle["current_draft_version"],
                "confirmed_version": cycle["confirmed_version"],
                "updated_at": cycle["updated_at"].isoformat(),
                "uncovered_count": draft["uncovered_count"] if draft else None,
                "hard_violation_count": draft["violation_count"] if draft else None,
                "blocking_inputs": list(draft["blocking_inputs"])
                if draft
                else ["staff_availability"],
                "draft_payload_hash": draft["payload_hash"] if draft else None,
                "response_count": responses["response_count"],
                "response_version_sum": int(responses["response_version_sum"]),
                "vacancy_reply_artifact_count": replies["reply_count"],
                "vacancy_reply_watermark": replies["reply_watermark"],
                "latest_vacancy_reply_at": replies["latest_reply_at"].isoformat()
                if replies["latest_reply_at"]
                else None,
                "latest_response_at": responses["latest_response_at"].isoformat()
                if responses["latest_response_at"]
                else None,
                "vacancies": self._staffing_vacancies(cur, identity, cycle["timezone"], week),
            },
            ["input:staff_response"] if draft is None or draft["blocking_inputs"] else [],
        )

    @staticmethod
    def _staffing_vacancies(
        cur: Any, identity: RuntimeIdentity, timezone: str, week: date
    ) -> list[dict[str, Any]]:
        """같은 주의 최신 회신을 정본과 같이 접는다. 직원 신원과 개인 사유는 모델에 주지 않는다."""
        cur.execute(
            "SELECT v.id::text, v.shift_start_at,v.shift_end_at, "
            "(SELECT a.payload->>'response_id' FROM schedule_vacancy_artifacts a "
            "WHERE a.tenant_id=v.tenant_id AND a.store_id=v.store_id AND a.vacancy_id=v.id "
            "AND a.artifact_kind='selection_proposal' ORDER BY a.created_at DESC,a.id DESC "
            "LIMIT 1) AS selected_response_id "
            "FROM schedule_vacancies v WHERE v.tenant_id=%s AND v.store_id=%s "
            "AND timezone(%s,v.shift_start_at)::date BETWEEN %s AND %s "
            "ORDER BY v.shift_start_at,v.id",
            (identity.tenant_id, identity.store_id, timezone, week, week + timedelta(days=6)),
        )
        vacancies = cur.fetchall()
        if not vacancies:
            return []
        cur.execute(
            "SELECT id, vacancy_id::text,subject_staff_id,artifact_kind,created_at, "
            "jsonb_build_object('response',payload->'response',"
            "'available_windows',coalesce(payload->'available_windows','[]'::jsonb)) AS payload "
            "FROM schedule_vacancy_artifacts WHERE tenant_id=%s AND store_id=%s "
            "AND vacancy_id=ANY(%s::uuid[]) "
            "AND artifact_kind IN ('candidate_response','withdrawal') "
            "ORDER BY created_at,id",
            (identity.tenant_id, identity.store_id, [v["id"] for v in vacancies]),
        )
        histories: dict[str, dict[str, list[dict[str, Any]]]] = {}
        for row in cur.fetchall():
            histories.setdefault(row["vacancy_id"], {}).setdefault(
                row["subject_staff_id"], []
            ).append(row)
        result = []
        for vacancy in vacancies:
            responses = []
            for history in histories.get(vacancy["id"], {}).values():
                state, ref, response = _self_vacancy_response_state(history)
                responses.append(
                    {
                        "response_state": state,
                        "response_ref": ref,
                        "latest_event_at": history[-1]["created_at"].isoformat(),
                        "superseded_response_count": max(
                            0,
                            sum(row["artifact_kind"] == "candidate_response" for row in history)
                            - 1,
                        ),
                        "available_windows": response["payload"]["available_windows"]
                        if state == "partially_available" and response is not None
                        else [],
                    }
                )
            selected = (
                f"state:schedule_vacancy_artifacts:{vacancy['selected_response_id']}"
                if vacancy["selected_response_id"]
                else None
            )
            result.append(
                {
                    "vacancy_ref": f"state:schedule_vacancies:{vacancy['id']}",
                    "shift_start_at": vacancy["shift_start_at"].isoformat(),
                    "shift_end_at": vacancy["shift_end_at"].isoformat(),
                    "responses": sorted(
                        responses, key=lambda response: response["response_ref"] or ""
                    ),
                    "selected_response_ref": selected,
                    "selection_current": selected is not None
                    and any(
                        response["response_ref"] == selected
                        and response["response_state"] == "available"
                        for response in responses
                    ),
                    "effect_capability": "PROPOSAL_ONLY",
                }
            )
        return result

    def _grants(self, cur: Any, identity: RuntimeIdentity) -> dict[str, Any]:
        cur.execute(
            "SELECT source_id,last_success_at FROM watch_source_health WHERE source_id=ANY(%s)",
            (list(self._sources),),
        )
        health = {r["source_id"]: r["last_success_at"] for r in cur.fetchall()}
        now = datetime.now(UTC)
        coverage = (
            "unknown"
            if set(health) != set(self._sources)
            else (
                "stale"
                if any(t + self._stale_after <= now or t > now for t in health.values())
                else "complete"
            )
        )
        cur.execute(
            "SELECT count(*) AS catalog_count FROM grants_catalog "
            "WHERE tenant_id IS NULL OR tenant_id=%s",
            (identity.tenant_id,),
        )
        count = cur.fetchone()["catalog_count"]
        cur.execute(
            "SELECT state,count(*) AS count FROM grant_dossier_cases "
            "WHERE tenant_id=%s AND store_id=%s AND retention_until>now() "
            "GROUP BY state ORDER BY state",
            (identity.tenant_id, identity.store_id),
        )
        states = {r["state"]: r["count"] for r in cur.fetchall()}
        return self._base(
            "F06",
            coverage,
            {
                "catalog_count": count,
                "eligibility_status": "not_evaluated",
                "retained_dossier_states": states,
                "source_health": {
                    s: health[s].isoformat() if s in health else None for s in self._sources
                },
            },
            ["input:grant_source"] if coverage != "complete" else [],
        )

    def observe(self, identity: RuntimeIdentity, scope: TenantScope) -> Observation:
        data = self.read(identity, scope)
        encoded = json.dumps(
            data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        )
        scoped = f"{identity.tenant_id}\0{identity.store_id}\0{encoded}".encode()
        ref = f"state:manager-work-context:{sha256(scoped).hexdigest()}"
        return Observation(
            "mgr01",
            ref,
            {"feature_id": data["feature_id"], "coverage": data["coverage"]},
            (ContextFact(ref, encoded, ref, "confidential", "reviewed", False),),
        )
