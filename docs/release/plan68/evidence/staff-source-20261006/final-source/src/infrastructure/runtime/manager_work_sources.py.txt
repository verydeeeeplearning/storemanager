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
from src.domain.services.manager_workload_catalog import MANAGER_WORKLOAD_ROUTES
from src.infrastructure.api.feature_entitlements import require_store_feature
from src.infrastructure.api.finance import PostgresFinanceService
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess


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
        self._sources, self._stale_after = expected_grant_sources, source_stale_after

    def read(self, identity: RuntimeIdentity, scope: TenantScope) -> dict[str, Any]:
        human, work_scope, _, _ = self._input(identity, scope)
        actor = self._access.resolve_human(human, scope=work_scope)
        with self._access.session(work_scope, actor) as cur:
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
            },
            ["input:staff_response"] if draft is None or draft["blocking_inputs"] else [],
        )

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
