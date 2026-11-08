"""Real, tenant-scoped handlers for canonical capability tools (PLAN_39 M1)."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from src.application.use_cases.collect_scheduling_input import collect_scheduling_input
from src.application.use_cases.generate_schedule import generate_schedule
from src.application.use_cases.judge_manual_check import overlay_manual_check_judgments
from src.application.use_cases.match_and_draft import GrantCandidate, match_and_draft
from src.application.use_cases.notify_attendance import notify_attendance
from src.application.use_cases.okf_retrieval import RetrieveKnowledgeUseCase
from src.domain.entities.attendance import AttendanceRecord, WorkSession
from src.domain.entities.grant import ELIGIBILITY_AXES, Grant, TenantProfile
from src.domain.entities.shift import Availability, StaffingDemand, StaffProfile, TimeWindow
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    DeliveryResult,
    Row,
    RunContext,
    StateRepository,
    TenantScope,
    ToolCallEnvelope,
    ToolDecision,
    ToolResult,
)
from src.domain.services.grant_match import GrantProfileFacts, explain_eligibility
from src.domain.services.manager_workload_catalog import MANAGER_TOOL_NAMES, MANAGER_WORKLOAD_ROUTES
from src.domain.services.safe_model_data import sanitize_model_data, sanitize_model_text
from src.domain.value_objects.attendance import AttendanceStatus

_DRAFT_FIELDS = frozenset({"summary", "eligibility_basis", "next_steps"})
_ADMIN_ROLES = frozenset({"platform", "tenant", "store_mgr"})
_MAX_LOCAL_PROJECTION_BYTES = 12_000
_MAX_OKF_HITS = 8
_LOCAL_PROJECTION_SANITIZER_REF = "ref:tool-projection/sanitizer/local-read-v1"
_OKF_PROJECTION_SCHEMA_REF = "ref:tool-projection/schema/okf-search-v1"
_MANUAL_PROJECTION_SCHEMA_REF = "ref:tool-projection/schema/manual-check-v1"
_LABOR_PROJECTION_SCHEMA_REF = "ref:tool-projection/schema/labor-calculation-v1"
_OPAQUE_REF = re.compile(
    r"^(?:artifact|okf(?:-search)?|payload|state|ref):[A-Za-z0-9_.:/-]{1,240}$"
)
LOCAL_SYNC_TOOL_NAMES = (
    "okf_search",
    "draft_grant_match",
    "check_manual_submission",
    "propose_schedule",
    "notify_attendance",
    "review_labor_calculation",
)


def _canonical(value: Any) -> bytes:
    return json.dumps(
        _plain_json(value),
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode()


def _plain_json(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _plain_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain_json(item) for item in value]
    return value


def _hash(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _exact(value: Mapping[str, Any], required: set[str], optional: set[str] | None = None) -> None:
    keys = set(value)
    allowed = required | (optional or set())
    if not required.issubset(keys) or not keys.issubset(allowed):
        raise InvalidValue(
            f"arguments must contain required={sorted(required)} and only allowed={sorted(allowed)}"
        )


def _text(value: Any, name: str, *, limit: int = 2_000) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise InvalidValue(f"{name} must be a non-empty string <= {limit}")
    return value.strip()


def _model_text(value: Any, name: str, *, limit: int) -> str:
    if not isinstance(value, str):
        raise InvalidValue(f"{name} must be a string")
    try:
        return sanitize_model_text(value, max_bytes=limit)
    except ValueError as exc:
        raise InvalidValue(f"{name} is unsafe for model projection") from exc


def local_read_projection_fits(projection: Mapping[str, Any]) -> bool:
    """Use the execution boundary's exact byte budget when constructing a read page."""
    return len(_canonical(sanitize_model_data(projection))) <= _MAX_LOCAL_PROJECTION_BYTES


def _projected_result(
    call: ToolCallEnvelope,
    *,
    payload_ref: str,
    projection: Mapping[str, Any],
    provenance_refs: tuple[str, ...],
) -> ToolResult:
    try:
        sanitized = sanitize_model_data(projection)
        encoded = _canonical(sanitized)
    except (TypeError, ValueError) as exc:
        raise InvalidValue("local read projection is unsafe") from exc
    if not isinstance(sanitized, Mapping) or len(encoded) > _MAX_LOCAL_PROJECTION_BYTES:
        raise InvalidValue("local read projection exceeds its byte limit")
    if (
        not provenance_refs
        or len(provenance_refs) > 20
        or len(set(provenance_refs)) != len(provenance_refs)
        or not _OPAQUE_REF.fullmatch(payload_ref)
        or any(not _OPAQUE_REF.fullmatch(ref) for ref in provenance_refs)
    ):
        raise InvalidValue("local read projection provenance is invalid")
    return ToolResult(
        call.tool_call_id,
        True,
        payload_ref=payload_ref,
        trusted_projection=dict(sanitized),
        provenance_refs=provenance_refs,
    )


def _items(value: Any, name: str, *, limit: int = 100) -> list[Any]:
    if not isinstance(value, (list, tuple)) or len(value) > limit:
        raise InvalidValue(f"{name} must be an array <= {limit}")
    return list(value)


def _datetime(value: Any, name: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(_text(value, name, limit=40))
    except ValueError as exc:
        raise InvalidValue(f"{name} must be ISO-8601") from exc
    if parsed.tzinfo is not None:
        raise InvalidValue(f"{name} must be store-local without timezone")
    return parsed


def _count_or_none(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _extracted_axes(value: object) -> frozenset[str]:
    """공고에서 요건을 읽었다고 표시된 축. 열이 없거나 비어 있으면 읽지 못한 것이다."""
    if not isinstance(value, list | tuple | set | frozenset):
        return frozenset()
    return frozenset(axis for axis in value if axis in ELIGIBILITY_AXES)


def _first(rows: list[Row], label: str) -> Row:
    if len(rows) != 1:
        raise InvalidValue(f"{label} must resolve to exactly one row")
    return rows[0]


@dataclass
class _GrantDraftRepository:
    inner: StateRepository
    idempotency_key: str
    tool_call_id: str
    input_hash: str

    def query(self, entity: str, filter: Row, scope: TenantScope) -> list[Row]:
        return self.inner.query(entity, filter, scope)

    def insert(self, entity: str, row: Row, scope: TenantScope) -> Row:
        if entity != "grant_applications":
            return self.inner.insert(entity, row, scope)
        draft = row.get("draft")
        return self.inner.insert(
            entity,
            {
                **row,
                "idempotency_key": self.idempotency_key,
                "tool_call_id": self.tool_call_id,
                "input_hash": self.input_hash,
                "preview_hash": _hash(draft),
            },
            scope,
        )


@dataclass
class _QueueNotifyPort:
    repo: StateRepository
    scope: TenantScope
    call: ToolCallEnvelope

    def send(self, target: Any, message: Any, channel: str) -> DeliveryResult:
        if not isinstance(target, Mapping):
            raise InvalidValue("notification target must be a server-loaded user row")
        target_id = _text(target.get("id"), "target.id")
        template_id = (
            str(message.get("type") or "attendance")
            if isinstance(message, Mapping)
            else "attendance"
        )
        key = f"{self.call.idempotency_key}:{target_id}:{channel}"
        existing = self.repo.query("notification_deliveries", {"idempotency_key": key}, self.scope)
        if existing:
            return DeliveryResult(
                status="queued", channel=channel, target_id=target_id, detail=str(existing[0]["id"])
            )
        row = {
            "id": str(uuid5(NAMESPACE_URL, f"storeos:notification:{self.scope.tenant_id}:{key}")),
            "tenant_id": self.scope.tenant_id,
            "channel": channel,
            "template_id": template_id,
            "target_ref": target_id,
            "idempotency_key": key,
            "status": "queued",
        }
        try:
            stored = self.repo.insert("notification_deliveries", row, self.scope)
        except Exception:
            raced = self.repo.query("notification_deliveries", {"idempotency_key": key}, self.scope)
            if not raced:
                raise
            stored = raced[0]
        return DeliveryResult(
            status="queued", channel=channel, target_id=target_id, detail=str(stored["id"])
        )


def _execution_authorized(call: ToolCallEnvelope, decision: ToolDecision | None) -> bool:
    """in-process 어댑터에 닿아도 되는 호출인가 — 인가에 결속한 판정.

    PLAN_44 Phase 3.2a. 종전에 "outbox 범주(notify·commit·propose)는 직접 실행되지 않는다"는
    방어는 `graph_driver._supports_direct_execution`의 **범주 휴리스틱**에만 있었고, 그 파일은
    에이전트 층과 함께 제거된다. 범주가 아니라 게이트웨이 **결정**에 결속해 여기로 옮긴다.

    두 갈래만 통과한다:

    1. `EXECUTE_SYNC` — 게이트웨이가 동기 실행을 인가했다.
    2. `sandbox_execute` + `ENQUEUE_OUTBOX_AFTER_APPROVAL` + **서명된 receipt**
       — 승인 후 집행. `SandboxToolExecutor`가 HMAC로 receipt를 검증하므로 위조 불가다.
       receipt를 검증하는 executor가 있는 유일한 도구라 이 갈래는 sandbox로 한정한다.

    나머지(결정 없음·`DENY`·`STAGE_AND_INTERRUPT`·`DEGRADE`·receipt 없는 `ENQUEUE_OUTBOX`)는
    전부 거부한다. 특히 마지막 경우가 **"enqueue를 실행으로 착각하는" 구멍**을 막는다.
    """
    if decision is None:
        return False
    if decision.kind == "EXECUTE_SYNC":
        return True
    return (
        call.tool_name == "sandbox_execute"
        and decision.kind == "ENQUEUE_OUTBOX_AFTER_APPROVAL"
        and bool(decision.audit_ref)
    )


@dataclass
class ToolExecutionRegistry:
    """Execute model-selected calls only after ToolPolicyGateway authorization.

    ``execute`` intentionally accepts a complete ``ToolCallEnvelope`` so identity,
    arguments, evidence and idempotency are not lost in graph state projection.
    """

    repo: StateRepository
    okf: RetrieveKnowledgeUseCase | None = None
    okf_factory: Callable[[RunContext], RetrieveKnowledgeUseCase | None] | None = None
    sandbox_executor: Any | None = None
    mcp_executor: Any | None = None
    today: Callable[[], date] = date.today
    manager_sources: Any | None = None

    @property
    def supported_tools(self) -> tuple[str, ...]:
        tools: tuple[str, ...] = LOCAL_SYNC_TOOL_NAMES
        if self.manager_sources is not None:
            tools = (*tools, *MANAGER_TOOL_NAMES)
        if self.sandbox_executor is not None:
            tools = (*tools, "sandbox_execute")
        if self.mcp_executor is not None:
            tools = (*tools, *tuple(self.mcp_executor.tool_names))
        return tools

    def execute(
        self,
        call: ToolCallEnvelope,
        scope: TenantScope,
        *,
        context: RunContext | None = None,
        decision: ToolDecision | None = None,
    ) -> ToolResult:
        if call.identity.tenant_id != getattr(scope, "tenant_id", None):
            return ToolResult(call.tool_call_id, False, error="tenant_scope_mismatch")
        if not _execution_authorized(call, decision):
            return ToolResult(call.tool_call_id, False, error="execution_not_authorized")
        if call.tool_name in MANAGER_TOOL_NAMES:
            feature = next(
                r.feature_id
                for r in MANAGER_WORKLOAD_ROUTES.values()
                if call.tool_name in {r.context_tool, r.compute_tool}
            )
            if (
                self.manager_sources is None
                or context is None
                or context.capability != "mgr01"
                or context.identity != call.identity
                or call.arguments
                or context.identity.authority_context.get("manager_feature_id") != feature
            ):
                return ToolResult(
                    call.tool_call_id, False, error="manager_source_binding_unavailable"
                )
            try:
                observation = self.manager_sources.observe(context.identity, scope)
                return _projected_result(
                    call,
                    payload_ref=observation.summary_ref,
                    projection={
                        "schema_version": "manager-work-context.v1",
                        "authority": "scoped_observation_only",
                        "signals": dict(observation.signals),
                        "facts": [
                            {"fact_ref": f.fact_ref, "text": f.text} for f in observation.facts
                        ],
                    },
                    provenance_refs=(
                        observation.summary_ref,
                        "ref:tool-projection/schema/manager-context-v1",
                        _LOCAL_PROJECTION_SANITIZER_REF,
                    ),
                )
            except Exception as exc:
                return ToolResult(call.tool_call_id, False, error=type(exc).__name__)
        if call.tool_name == "sandbox_execute":
            if self.sandbox_executor is None:
                return ToolResult(call.tool_call_id, False, error="sandbox_adapter_unavailable")
            return self.sandbox_executor.execute(call, decision, context, scope)
        if self.mcp_executor is not None and call.tool_name in self.mcp_executor.tool_names:
            return self.mcp_executor.execute(call, decision, context, scope)
        handlers = {
            "draft_grant_match": self._draft_grant_match,
            "propose_schedule": self._propose_schedule,
            "notify_attendance": self._notify_attendance,
        }
        read_handlers = {
            "check_manual_submission": self._check_manual_submission,
            "review_labor_calculation": self._review_labor_calculation,
        }
        if call.tool_name == "okf_search":
            try:
                return self._execute_okf(call, scope, context)
            except (InvalidValue, KeyError, TypeError, ValueError) as exc:
                return ToolResult(
                    call.tool_call_id,
                    False,
                    error=f"{type(exc).__name__}:{str(exc)[:300]}",
                )
        read_handler = read_handlers.get(call.tool_name)
        if read_handler is not None:
            try:
                return read_handler(call, scope)
            except (InvalidValue, KeyError, TypeError, ValueError) as exc:
                return ToolResult(
                    call.tool_call_id,
                    False,
                    error=f"{type(exc).__name__}:{str(exc)[:300]}",
                )
        handler = handlers.get(call.tool_name)
        if handler is None:
            return ToolResult(call.tool_call_id, False, error="unknown_tool")
        try:
            payload_ref = handler(call, scope)
        except (InvalidValue, KeyError, TypeError, ValueError) as exc:
            return ToolResult(
                call.tool_call_id,
                False,
                error=f"{type(exc).__name__}:{str(exc)[:300]}",
            )
        if not payload_ref or payload_ref.startswith("sync:"):
            return ToolResult(call.tool_call_id, False, error="invalid_result_ref")
        return ToolResult(call.tool_call_id, True, payload_ref=payload_ref)

    def _execute_okf(
        self,
        call: ToolCallEnvelope,
        scope: TenantScope,
        context: RunContext | None,
    ) -> ToolResult:
        okf = self.okf
        if okf is None and self.okf_factory is not None and context is not None:
            okf = self.okf_factory(context)
        if okf is None:
            return ToolResult(call.tool_call_id, False, error="okf_adapter_unavailable")
        return self._okf_search(call, scope, okf=okf)

    def _okf_search(
        self,
        call: ToolCallEnvelope,
        scope: TenantScope,
        *,
        okf: RetrieveKnowledgeUseCase | None = None,
    ) -> ToolResult:
        _exact(call.arguments, {"query"}, {"type", "tags"})
        retrieval = okf or self.okf
        if retrieval is None:
            raise InvalidValue("okf adapter unavailable")
        query = _text(call.arguments["query"], "query", limit=500)
        type_filter = call.arguments.get("type")
        if type_filter is not None and not isinstance(type_filter, str):
            raise InvalidValue("type must be string")
        tags_raw = call.arguments.get("tags")
        tags = None
        if tags_raw is not None:
            tags = [_text(item, "tag", limit=100) for item in _items(tags_raw, "tags", limit=20)]
        result = retrieval.retrieve(query, scope, type=type_filter, tags=tags)
        if len(result.results) > _MAX_OKF_HITS:
            raise InvalidValue(f"okf results exceed {_MAX_OKF_HITS} hits")
        hits: list[dict[str, Any]] = []
        citations: list[str] = []
        blocked_count = result.blocked_count
        for item in result.results:
            if (
                item.sensitivity not in {"public", "internal"}
                or item.review_status != "approved"
                or item.trust_level not in {"official", "curated", "tenant_admin"}
            ):
                blocked_count += 1
                continue
            if item.source_type not in {
                "official_api",
                "manual",
                "law_ref",
                "driver_normalized",
            }:
                blocked_count += 1
                continue
            title = _model_text(item.title, "okf.title", limit=300)
            snippet = _model_text(item.snippet, "okf.snippet", limit=1_500)
            citation_ref = f"ref:okf/citation/{_hash(item.citation_ref)}"
            if citation_ref not in citations:
                citations.append(citation_ref)
            hits.append(
                {
                    "concept_ref": f"okf:concept/{_hash(item.concept_id)}",
                    "title": title,
                    "snippet": snippet,
                    "citation_ref": citation_ref,
                    "source_type": item.source_type,
                    "trust_level": item.trust_level,
                    "stale": bool(item.stale),
                    "score": round(float(item.score), 6),
                }
            )
        raw_refs = sorted(item.citation_ref for item in result.results)
        payload_ref = f"okf-search:sha256:{_hash({'query': query, 'citations': raw_refs})}"
        return _projected_result(
            call,
            payload_ref=payload_ref,
            projection={
                "schema_version": "okf-search.v1",
                "authority": "reviewed_data_only",
                "hits": hits,
                "citations": citations,
                "blocked_count": blocked_count,
            },
            provenance_refs=(
                payload_ref,
                _OKF_PROJECTION_SCHEMA_REF,
                _LOCAL_PROJECTION_SANITIZER_REF,
                *citations,
            ),
        )

    def _check_manual_submission(self, call: ToolCallEnvelope, scope: TenantScope) -> ToolResult:
        _exact(call.arguments, {"check_id"})
        check_id = _text(call.arguments["check_id"], "check_id", limit=200)
        filters: Row = {"id": check_id}
        if call.identity.store_id:
            filters["store_id"] = call.identity.store_id
        row = _first(self.repo.query("manual_checks", filters, scope), "manual check")
        # 증빙 행의 `status` 는 제출 상태(`received`)다. 모델에는 지금 판정을 보여 준다.
        row = overlay_manual_check_judgments(
            [row], repo=self.repo, scope=scope, judgment_filters={"manual_check_id": str(row["id"])}
        )[0]
        payload_ref = f"state:manual_checks:{row['id']}"
        check: dict[str, Any] = {
            "check_ref": payload_ref,
            "content_verified": bool(row.get("content_sha256")),
        }
        for field_name, limit in (("manual_id", 200), ("status", 100)):
            if row.get(field_name) is not None:
                check[field_name] = _model_text(row[field_name], field_name, limit=limit)
        for field_name in ("captured_at", "received_at"):
            if row.get(field_name) is not None:
                raw = row[field_name]
                rendered = raw.isoformat() if isinstance(raw, (date, datetime)) else raw
                check[field_name] = _model_text(rendered, field_name, limit=80)
        return _projected_result(
            call,
            payload_ref=payload_ref,
            projection={
                "schema_version": "manual-check.v1",
                "authority": "tenant_scoped_state",
                "check": check,
            },
            provenance_refs=(
                payload_ref,
                _MANUAL_PROJECTION_SCHEMA_REF,
                _LOCAL_PROJECTION_SANITIZER_REF,
            ),
        )

    def _review_labor_calculation(self, call: ToolCallEnvelope, scope: TenantScope) -> ToolResult:
        _exact(call.arguments, {"calculation_id"})
        calculation_id = _text(call.arguments["calculation_id"], "calculation_id", limit=200)
        store_id = _text(call.identity.store_id, "identity.store_id", limit=100)
        row = _first(
            self.repo.query(
                "labor_calcs",
                {"id": calculation_id, "store_id": store_id},
                scope,
            ),
            "labor calculation",
        )
        payload_ref = f"state:labor_calcs:{row['id']}"
        return _projected_result(
            call,
            payload_ref=payload_ref,
            projection={
                "schema_version": "labor-calculation.v1",
                "authority": "tenant_scoped_state",
                "calculation": {
                    "calculation_ref": payload_ref,
                    "gross_recorded": row.get("gross") is not None,
                    "allowances_recorded": bool(row.get("allowances")),
                    "insurance_recorded": bool(row.get("insurance")),
                },
            },
            provenance_refs=(
                payload_ref,
                _LABOR_PROJECTION_SCHEMA_REF,
                _LOCAL_PROJECTION_SANITIZER_REF,
            ),
        )

    def _draft_grant_match(self, call: ToolCallEnvelope, scope: TenantScope) -> str:
        _exact(call.arguments, {"grant_external_id", "draft_fields"})
        store_id = _text(call.identity.store_id, "identity.store_id", limit=100)
        grant_id = _text(call.arguments["grant_external_id"], "grant_external_id", limit=200)
        draft_fields = call.arguments["draft_fields"]
        if not isinstance(draft_fields, Mapping) or set(draft_fields) != _DRAFT_FIELDS:
            raise InvalidValue(f"draft_fields must contain exactly {sorted(_DRAFT_FIELDS)}")
        clean_fields = {name: _text(draft_fields[name], name) for name in sorted(_DRAFT_FIELDS)}
        idempotency = _hash(
            {
                "tenant_id": scope.tenant_id,
                "run_id": call.identity.run_id,
                "tool_name": call.tool_name,
                "grant_external_id": grant_id,
            }
        )
        existing = self.repo.query("grant_applications", {"idempotency_key": idempotency}, scope)
        if existing:
            if existing[0].get("status") != "draft":
                raise InvalidValue("existing grant application is not a reversible draft")
            return f"state:grant_applications:{existing[0]['id']}"

        catalog = _first(
            self.repo.query("grants_catalog", {"external_id": grant_id}, scope),
            "grant catalog item",
        )
        store = _first(self.repo.query("stores", {"id": store_id}, scope), "store profile")
        revenue = store.get("annual_revenue_krw")
        if not isinstance(revenue, int) or isinstance(revenue, bool) or revenue < 0:
            raise InvalidValue("store annual_revenue_krw is required")
        profile = TenantProfile(
            tenant_id=scope.tenant_id,
            biz_type=_text(store.get("biz_type"), "store.biz_type", limit=200),
            region=_text(store.get("region"), "store.region", limit=200),
            annual_revenue_krw=revenue,
            employee_count=store.get("employee_count"),
        )
        grant = Grant(
            external_id=grant_id,
            title=_text(catalog.get("title"), "grant.title", limit=500),
            eligible_biz_types=(str(catalog["biz_type"]),) if catalog.get("biz_type") else (),
            eligible_regions=(str(catalog["region"]),) if catalog.get("region") else (),
            max_revenue_krw=_count_or_none(catalog.get("max_revenue_krw")),
            apply_end=catalog.get("apply_end"),
            source_url=_text(catalog.get("source_url"), "grant.source_url", limit=2_000),
            confidence=float(catalog.get("confidence") or 0),
            min_employee_count=_count_or_none(catalog.get("min_employee_count")),
            max_employee_count=_count_or_none(catalog.get("max_employee_count")),
            extracted_axes=_extracted_axes(catalog.get("requirement_axes_extracted")),
        )
        # 공고에서 요건을 읽지 못한 축은 '제한 없음'이 아니라 '모름'이다. 매장이 4축 모두 공고
        # 안에 든다고 알려진 경우에만 초안을 만든다. 점주의 원문 확인은 점주 화면의 몫이다.
        assessment = explain_eligibility(
            GrantProfileFacts(
                biz_type=profile.biz_type,
                region=profile.region,
                annual_revenue_krw=profile.annual_revenue_krw,
                employee_count=profile.employee_count,
            ),
            grant,
        )
        if assessment.status != "pass":
            raise InvalidValue("grant requirements are not fully read or the store is not eligible")
        input_hash = _hash(
            {
                "grant": grant_id,
                "draft_fields": clean_fields,
                "evidence_refs": sorted(call.evidence_refs),
                "policy_version": call.policy_version,
            }
        )
        wrapped = _GrantDraftRepository(self.repo, idempotency, call.tool_call_id, input_hash)
        try:
            outcome = match_and_draft(
                profile=profile,
                candidates=[GrantCandidate(grant=grant, stale=self._grant_is_stale(catalog))],
                store_id=store_id,
                repo=wrapped,
                scope=scope,
                today=self.today(),
                render_draft=lambda _grant, _profile: {
                    "fields": clean_fields,
                    "evidence_refs": sorted(call.evidence_refs),
                    "input_hash": input_hash,
                },
            )
        except Exception:
            raced = self.repo.query("grant_applications", {"idempotency_key": idempotency}, scope)
            if not raced:
                raise
            return f"state:grant_applications:{raced[0]['id']}"
        if len(outcome.drafted) != 1 or outcome.drafted[0].get("status") != "draft":
            raise InvalidValue("grant is ineligible, stale, or below draft confidence")
        return f"state:grant_applications:{outcome.drafted[0]['id']}"

    def _grant_is_stale(self, row: Row) -> bool:
        ttl = row.get("ttl_days")
        extracted = row.get("extracted_at")
        if not isinstance(ttl, int) or ttl < 0 or extracted is None:
            return True
        if isinstance(extracted, datetime):
            extracted_date = extracted.date()
        else:
            extracted_date = datetime.fromisoformat(str(extracted).replace("Z", "+00:00")).date()
        return self.today() > extracted_date + timedelta(days=ttl)

    def _propose_schedule(self, call: ToolCallEnvelope, scope: TenantScope) -> str:
        _exact(
            call.arguments,
            {"availabilities", "demands", "profiles", "peak_from_pos", "store_rules_loaded"},
        )
        if (
            type(call.arguments["peak_from_pos"]) is not bool
            or type(call.arguments["store_rules_loaded"]) is not bool
        ):
            raise InvalidValue("schedule source flags must be booleans")
        profiles: dict[str, StaffProfile] = {}
        for raw in _items(call.arguments["profiles"], "profiles"):
            if not isinstance(raw, Mapping):
                raise InvalidValue("profile must be an object")
            _exact(raw, {"staff_id"})
            staff_id = _text(raw["staff_id"], "staff_id", limit=100)
            staff_row = _first(self.repo.query("staff", {"staff_id": staff_id}, scope), "staff")
            # 🔴 `hire_date` 를 함께 싣는다 (2026-08-17) — 빠지면 LAB-01 자격 판정이
            #    "입사일 미상" 으로 전원 fail-closed 한다. 도구 경로도 같은 프로필을 쓴다.
            profiles[staff_id] = StaffProfile(
                staff_id,
                is_minor=bool(staff_row.get("is_minor")),
                hire_date=staff_row.get("hire_date"),
            )
        availabilities = tuple(
            self._availability(raw, profiles)
            for raw in _items(call.arguments["availabilities"], "availabilities")
        )
        demands = tuple(self._demand(raw) for raw in _items(call.arguments["demands"], "demands"))
        schedule_input = collect_scheduling_input(
            availabilities=availabilities,
            demands=demands,
            peak_from_pos=call.arguments["peak_from_pos"],
            store_rules_loaded=call.arguments["store_rules_loaded"],
        )
        draft = generate_schedule(scheduling_input=schedule_input, profiles=profiles)
        preview = {
            "shifts": [
                {
                    "shift_id": shift.shift_id,
                    "staff_id": shift.staff_id,
                    "start_at": shift.start_at.isoformat(),
                    "end_at": shift.end_at.isoformat(),
                    "break_minutes": shift.break_minutes,
                }
                for shift in draft.shifts
            ],
            "unfilled": [
                {
                    "start_at": item.window.start_at.isoformat(),
                    "end_at": item.window.end_at.isoformat(),
                    "shortfall": item.shortfall,
                }
                for item in draft.unfilled
            ],
            "autonomy_level": draft.autonomy_level.value,
            # 부족 슬롯이 실제로 채울 수 없는 것인지, 탐색을 한도 안에서 끝내지 못한 것인지
            # 구분한다. 한 번의 탐욕 결과로 불가능을 단정하지 않는다(RM-07).
            "search_outcome": draft.search_outcome.value,
        }
        pending_id = str(
            uuid5(
                NAMESPACE_URL,
                f"storeos:schedule:{scope.tenant_id}:{call.idempotency_key}",
            )
        )
        existing = self.repo.query("pending_writes", {"id": pending_id}, scope)
        if not existing:
            proposal_row: Row = {
                "id": pending_id,
                "tenant_id": scope.tenant_id,
                "kind": "schedule_draft",
                "target": call.identity.store_id or "",
                "diff": {
                    "preview": preview,
                    "preview_hash": _hash(preview),
                    "input_hash": _hash(call.arguments),
                    "tool_call_id": call.tool_call_id,
                },
                "proposer": call.identity.actor_id,
                "rationale": "agent validated schedule draft",
                "status": "staged",
            }
            try:
                self.repo.insert("pending_writes", proposal_row, scope)
            except Exception:
                if not self.repo.query("pending_writes", {"id": pending_id}, scope):
                    raise
        return f"state:pending_writes:{pending_id}"

    @staticmethod
    def _availability(raw: Any, profiles: Mapping[str, StaffProfile]) -> Availability:
        if not isinstance(raw, Mapping):
            raise InvalidValue("availability must be an object")
        _exact(raw, {"staff_id", "windows"})
        staff_id = _text(raw["staff_id"], "staff_id", limit=100)
        if staff_id not in profiles:
            raise InvalidValue("availability staff is not in authoritative profiles")
        windows = tuple(
            ToolExecutionRegistry._window(item)
            for item in _items(raw["windows"], "windows", limit=31)
        )
        return Availability(staff_id=staff_id, windows=windows)

    @staticmethod
    def _window(raw: Any) -> TimeWindow:
        if not isinstance(raw, Mapping):
            raise InvalidValue("time window must be an object")
        _exact(raw, {"start_at", "end_at"})
        return TimeWindow(
            _datetime(raw["start_at"], "start_at"),
            _datetime(raw["end_at"], "end_at"),
        )

    @staticmethod
    def _demand(raw: Any) -> StaffingDemand:
        if not isinstance(raw, Mapping):
            raise InvalidValue("demand must be an object")
        _exact(raw, {"start_at", "end_at", "required_headcount"})
        count = raw["required_headcount"]
        if not isinstance(count, int) or isinstance(count, bool):
            raise InvalidValue("required_headcount must be an integer")
        window = TimeWindow(
            _datetime(raw["start_at"], "start_at"),
            _datetime(raw["end_at"], "end_at"),
        )
        return StaffingDemand(window, count)

    def _notify_attendance(self, call: ToolCallEnvelope, scope: TenantScope) -> str:
        _exact(call.arguments, {"session_id"})
        session_id = _text(call.arguments["session_id"], "session_id", limit=200)
        filters: Row = {"session_id": session_id}
        if call.identity.store_id:
            filters["store_id"] = call.identity.store_id
        row = _first(self.repo.query("work_sessions", filters, scope), "work session")
        planned = None
        if row.get("planned_start") is not None and row.get("planned_end") is not None:
            planned = TimeWindow(row["planned_start"], row["planned_end"])
        session = WorkSession(
            session_id=session_id,
            staff_id=str(row["staff_id"]),
            store_id=str(row["store_id"]),
            work_date=row["work_date"],
            planned=planned,
            actual_in=row.get("actual_in"),
            actual_out=row.get("actual_out"),
            break_minutes=int(row.get("break_minutes") or 0),
            sick_leave=bool(row.get("sick_leave")),
            early_leave_reason=row.get("early_leave_reason"),
            source=str(row.get("source") or "self_report"),
        )
        attendance = _first(
            self.repo.query(
                "attendance_records",
                {"staff_id": session.staff_id, "work_date": session.work_date},
                scope,
            ),
            "attendance record",
        )
        record = AttendanceRecord(
            work_date=attendance["work_date"],
            staff_id=session.staff_id,
            status=AttendanceStatus(str(attendance["status"])),
            late_minutes=int(attendance.get("late_minutes") or 0),
            early_minutes=int(attendance.get("early_minutes") or 0),
            worked_hours=float(attendance.get("worked_hours") or 0),
            planned_hours=float(attendance.get("planned_hours") or 0),
            early_leave_reason=attendance.get("early_leave_reason"),
            rule_ref=str(attendance.get("rule_ref") or ""),
        )
        targets = [
            user
            for user in self.repo.query("users", {"store_id": session.store_id}, scope)
            if str(user.get("role") or "") in _ADMIN_ROLES
        ]
        if not targets:
            raise InvalidValue("attendance notification has no authorized target")
        results = notify_attendance(
            session=session,
            record=record,
            targets=targets,
            notifier=_QueueNotifyPort(self.repo, scope, call),
            channel="app",
        )
        refs = sorted(result.detail or "" for result in results)
        return f"notification-deliveries:sha256:{_hash(refs)}"
