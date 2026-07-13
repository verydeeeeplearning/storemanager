"""ModelGateway privacy, routing, budget, and audit boundary."""

from __future__ import annotations

import hashlib
import logging
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    AuditSink,
    EmbeddingResult,
    ModelBudgetLedger,
    ModelDecision,
    ModelRequest,
    ModelResult,
    ModelUsage,
    PolicySnapshot,
    TokenBudget,
)
from src.domain.services.agent_decision import parse_agent_decision
from src.domain.services.model_token_estimator import estimate_input_tokens
from src.infrastructure.model.budget_ledger import InMemoryModelBudgetLedger
from src.infrastructure.model.pricing import estimate_cost_krw

_log = logging.getLogger(__name__)

Provider = Callable[[Mapping[str, Any]], "str | tuple[str, ModelUsage]"]
EmbeddingProvider = Callable[
    [Mapping[str, Any]],
    "list[float] | tuple[list[float], ModelUsage]",
]

_DATA_CLASSES = {"public", "internal", "confidential", "restricted"}
_SENSITIVE = {"confidential", "restricted"}
_REDACTION_PROFILES = {
    "none",
    "default",
    "vision",
    "okf_embedding",
    "okf_ingest",
    "redact-contact-v1",
    "redact-staff-v1",
    "redact-image-ref-v1",
    "redact-customer-v1",
    "redact-business-v1",
    "redact-tax-v1",
    "redact-secret-v1",
}
_PII_CATEGORIES = {
    "address",
    "credential_secret",
    "customer_id",
    "email",
    "national_id",
    "personal_name",
    "phone",
    "staff_id",
    "staff_photo",
    "tax_document",
}
_ALWAYS_SENSITIVE_FIELDS = {
    "api_key",
    "authorization",
    "cookie",
    "credential",
    "credentials",
    "password",
    "private_key",
    "secret",
    "session_token",
    "access_token",
    "refresh_token",
}
_CONTACT_FIELDS = {"phone", "email", "address", "owner_name", "personal_name"}
_ROW_SENSITIVE_FIELDS = {
    "DCM-001": _CONTACT_FIELDS,
    "DCM-002": _CONTACT_FIELDS
    | {
        "availability_note",
        "availability_notes",
        "employee_id",
        "employee_name",
        "prompt",
        "preference",
        "preferences",
        "staff_id",
        "staff_name",
    },
    "DCM-004": _CONTACT_FIELDS
    | {"customer_id", "customer_name", "message_text", "review_author"},
    "DCM-005": {
        "account_number",
        "bom",
        "cost",
        "margin",
        "revenue",
        "sales",
    },
}
_PROFILE_SENSITIVE_FIELDS = {
    "okf_embedding": {"text"},
    "okf_ingest": {"image_data"},
    "vision": {"image_data"},
    "redact-image-ref-v1": {"image_data", "image_url", "signed_url"},
}
_VALUE_REDACTIONS = (
    (
        re.compile(r"(?<![\w.+-])[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}(?![\w.-])"),
        "[REDACTED:email]",
    ),
    (
        re.compile(r"(?<!\d)01[016789](?:[-\s]?\d{3,4})(?:[-\s]?\d{0,4})?(?!\d)"),
        "[REDACTED:phone]",
    ),
    (
        re.compile(r"(?<!\d)\d{6}-?[1-8]\d{6}(?!\d)"),
        "[REDACTED:national_id]",
    ),
    (
        re.compile(r"(?i)\b(?:bearer\s+|nvapi-|sk-)[A-Za-z0-9._=/-]{8,}\b"),
        "[REDACTED:secret]",
    ),
)
_DCM_ROWS: dict[str, tuple[str, str, str | None]] = {
    "DCM-000": ("public", "allow", None),
    "DCM-001": ("internal", "allow_redacted", None),
    "DCM-002": ("confidential", "allow_redacted", None),
    "DCM-003": ("restricted", "deny", "staff_photo"),
    "DCM-004": ("confidential", "allow_redacted", None),
    "DCM-005": ("confidential", "allow_redacted", None),
    "DCM-006": ("restricted", "deny", "tax_document"),
    "DCM-007": ("restricted", "deny", "credential_secret"),
    "DCM-008": ("internal", "allow", None),
}
_DCM_REGISTRIES = {"dc1": _DCM_ROWS, "static-dc": _DCM_ROWS}


@dataclass
class StaticModelGateway:
    provider: Provider
    embedding_provider: EmbeddingProvider | None = None
    provider_name: str | None = None
    embedding_provider_name: str | None = None
    model_name: str | None = None
    embedding_model_name: str | None = None
    audit: list[dict[str, str]] = field(default_factory=list)
    audit_sink: AuditSink | None = None
    audit_required: bool = False
    budget_ledger: ModelBudgetLedger = field(default_factory=InMemoryModelBudgetLedger)

    def complete(
        self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget
    ) -> ModelResult:
        return self._run(request, policy, budget)

    def classify(
        self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget
    ) -> ModelResult:
        return self._run(request, policy, budget)

    def embed(
        self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget
    ) -> EmbeddingResult:
        decision, reason = self._decide(
            request,
            policy,
            self.embedding_provider_name,
            self.embedding_model_name,
            model_route="embedding",
        )
        if decision is ModelDecision.BLOCK:
            self._record_event("embed.block", request, decision=decision, reason=reason)
            return EmbeddingResult(
                request_id=request.request_id,
                decision=decision,
                vector=None,
                reason=reason,
            )
        if self.embedding_provider is None:
            reason = "embedding provider missing"
            self._record_event(
                "embed.block", request, decision=ModelDecision.BLOCK, reason=reason
            )
            return EmbeddingResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                vector=None,
                reason=reason,
            )
        raw_payload = (
            self._redact(request.raw_payload, request)
            if decision is ModelDecision.REDACT_AND_EXECUTE
            else dict(request.raw_payload)
        )
        admission_reason, estimator_version, estimated_input, reserved_output, reserved_cost = (
            self._admission(
                raw_payload,
                request,
                budget,
                self.embedding_model_name,
                embedding=True,
            )
        )
        if admission_reason is not None:
            self._record_event(
                "embed.block",
                request,
                decision=ModelDecision.BLOCK,
                reason=admission_reason,
                estimator_version=estimator_version,
                reserved_input_tokens=estimated_input,
                reserved_output_tokens=reserved_output,
                reserved_cost_krw=reserved_cost,
            )
            return EmbeddingResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                vector=None,
                reason=admission_reason,
            )
        reservation = self.budget_ledger.reserve(
            request,
            policy,
            budget,
            estimator_version=estimator_version,
            estimated_input_tokens=estimated_input,
            reserved_output_tokens=reserved_output,
            reserved_cost_krw=reserved_cost,
        )
        if not reservation.allowed:
            reason = reservation.reason or "model budget reservation denied"
            self._record_event(
                "embed.block",
                request,
                decision=ModelDecision.BLOCK,
                reason=reason,
                estimator_version=estimator_version,
                reserved_input_tokens=estimated_input,
                reserved_output_tokens=reserved_output,
                reserved_cost_krw=reserved_cost,
            )
            return EmbeddingResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                vector=None,
                reason=reason,
            )
        try:
            vector, usage = self._normalize_embedding(self.embedding_provider(raw_payload))
        except (TypeError, ValueError):
            reason = "embedding provider did not return measured usage"
            self._record_event(
                "embed.block",
                request,
                decision=ModelDecision.BLOCK,
                reason=reason,
                usage_status="missing",
                estimator_version=estimator_version,
                reserved_input_tokens=estimated_input,
                reserved_output_tokens=reserved_output,
                reserved_cost_krw=reserved_cost,
            )
            return EmbeddingResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                vector=None,
                reason=reason,
            )
        usage_reason = self._usage_validation_reason(
            usage, request, self.embedding_model_name, embedding=True
        )
        if usage_reason is not None:
            self._record_event(
                "embed.block",
                request,
                decision=ModelDecision.BLOCK,
                reason=usage_reason,
                usage_status="invalid",
                estimator_version=estimator_version,
                reserved_input_tokens=estimated_input,
                reserved_output_tokens=reserved_output,
                reserved_cost_krw=reserved_cost,
            )
            return EmbeddingResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                vector=None,
                usage=usage,
                reason=usage_reason,
            )
        self.budget_ledger.settle(request, usage)
        usage_reason = self._usage_budget_reason(usage, budget)
        if usage_reason is not None:
            self._record_event(
                "embed.block",
                request,
                decision=ModelDecision.BLOCK,
                reason=usage_reason,
                usage=usage,
                estimator_version=estimator_version,
                reserved_input_tokens=estimated_input,
                reserved_output_tokens=reserved_output,
                reserved_cost_krw=reserved_cost,
            )
            return EmbeddingResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                vector=None,
                usage=usage,
                reason=usage_reason,
            )
        self._check_soft_cap(usage, budget, request)
        self._record_event(
            f"embed.{decision.value}",
            request,
            decision=decision,
            usage=usage,
            estimator_version=estimator_version,
            reserved_input_tokens=estimated_input,
            reserved_output_tokens=reserved_output,
            reserved_cost_krw=reserved_cost,
        )
        return EmbeddingResult(
            request_id=request.request_id,
            decision=decision,
            vector=tuple(vector),
            usage=usage,
            reason=reason,
        )

    def _run(
        self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget
    ) -> ModelResult:
        decision, reason = self._decide(
            request,
            policy,
            self.provider_name,
            self.model_name,
            model_route="identity",
        )
        if decision is ModelDecision.BLOCK:
            self._record_event("block", request, decision=decision, reason=reason)
            return ModelResult(
                request_id=request.request_id,
                decision=decision,
                output_ref=None,
                reason=reason,
            )

        raw_payload = (
            self._redact(request.raw_payload, request)
            if decision is ModelDecision.REDACT_AND_EXECUTE
            else dict(request.raw_payload)
        )
        admission_reason, estimator_version, estimated_input, reserved_output, reserved_cost = (
            self._admission(raw_payload, request, budget, self.model_name, embedding=False)
        )
        if admission_reason is not None:
            self._record_event(
                "block",
                request,
                decision=ModelDecision.BLOCK,
                reason=admission_reason,
                estimator_version=estimator_version,
                reserved_input_tokens=estimated_input,
                reserved_output_tokens=reserved_output,
                reserved_cost_krw=reserved_cost,
            )
            return ModelResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                output_ref=None,
                reason=admission_reason,
            )
        reservation = self.budget_ledger.reserve(
            request,
            policy,
            budget,
            estimator_version=estimator_version,
            estimated_input_tokens=estimated_input,
            reserved_output_tokens=reserved_output,
            reserved_cost_krw=reserved_cost,
        )
        if not reservation.allowed:
            reason = reservation.reason or "model budget reservation denied"
            self._record_event(
                "block",
                request,
                decision=ModelDecision.BLOCK,
                reason=reason,
                estimator_version=estimator_version,
                reserved_input_tokens=estimated_input,
                reserved_output_tokens=reserved_output,
                reserved_cost_krw=reserved_cost,
            )
            return ModelResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                output_ref=None,
                reason=reason,
            )
        payload = self._with_sampling_envelope(raw_payload, request, budget)
        try:
            output_ref, usage = self._normalize(self.provider(payload))
        except (TypeError, ValueError):
            reason = "provider did not return measured usage"
            self._record_event(
                "block",
                request,
                decision=ModelDecision.BLOCK,
                reason=reason,
                usage_status="missing",
                estimator_version=estimator_version,
                reserved_input_tokens=estimated_input,
                reserved_output_tokens=reserved_output,
                reserved_cost_krw=reserved_cost,
            )
            return ModelResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                output_ref=None,
                reason=reason,
            )
        usage_reason = self._usage_validation_reason(
            usage, request, self.model_name, embedding=False
        )
        if usage_reason is not None:
            self._record_event(
                "block",
                request,
                decision=ModelDecision.BLOCK,
                reason=usage_reason,
                usage_status="invalid",
                estimator_version=estimator_version,
                reserved_input_tokens=estimated_input,
                reserved_output_tokens=reserved_output,
                reserved_cost_krw=reserved_cost,
            )
            return ModelResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                output_ref=None,
                usage=usage,
                reason=usage_reason,
            )
        self.budget_ledger.settle(request, usage)
        usage_reason = self._usage_budget_reason(usage, budget)
        if usage_reason is not None:
            self._record_event(
                "block",
                request,
                decision=ModelDecision.BLOCK,
                reason=usage_reason,
                usage=usage,
                estimator_version=estimator_version,
                reserved_input_tokens=estimated_input,
                reserved_output_tokens=reserved_output,
                reserved_cost_krw=reserved_cost,
            )
            return ModelResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                output_ref=None,
                usage=usage,
                reason=usage_reason,
            )
        structured_output = None
        durable_output_ref = output_ref
        if request.output_schema_ref is not None:
            if request.output_schema_ref != "agent-decision.v1":
                schema_reason = f"unsupported output schema: {request.output_schema_ref}"
                self._record_event(
                    "output.block",
                    request,
                    decision=ModelDecision.BLOCK,
                    reason=schema_reason,
                    usage=usage,
                    estimator_version=estimator_version,
                    reserved_input_tokens=estimated_input,
                    reserved_output_tokens=reserved_output,
                    reserved_cost_krw=reserved_cost,
                )
                return ModelResult(
                    request_id=request.request_id,
                    decision=ModelDecision.BLOCK,
                    output_ref=None,
                    usage=usage,
                    reason=schema_reason,
                )
            try:
                structured_output = parse_agent_decision(output_ref)
            except InvalidValue as exc:
                schema_reason = f"invalid agent decision: {exc}"
                self._record_event(
                    "output.block",
                    request,
                    decision=ModelDecision.BLOCK,
                    reason=schema_reason,
                    usage=usage,
                    estimator_version=estimator_version,
                    reserved_input_tokens=estimated_input,
                    reserved_output_tokens=reserved_output,
                    reserved_cost_krw=reserved_cost,
                )
                return ModelResult(
                    request_id=request.request_id,
                    decision=ModelDecision.BLOCK,
                    output_ref=None,
                    usage=usage,
                    reason=schema_reason,
                )
            durable_output_ref = "sha256:" + hashlib.sha256(
                output_ref.encode("utf-8")
            ).hexdigest()
        self._check_soft_cap(usage, budget, request)
        self._record_event(
            decision.value,
            request,
            decision=decision,
            usage=usage,
            estimator_version=estimator_version,
            reserved_input_tokens=estimated_input,
            reserved_output_tokens=reserved_output,
            reserved_cost_krw=reserved_cost,
        )
        return ModelResult(
            request_id=request.request_id,
            decision=decision,
            output_ref=durable_output_ref,
            structured_output=structured_output,
            usage=usage,
            reason=reason,
        )

    def _record_event(
        self,
        event: str,
        request: ModelRequest,
        *,
        decision: ModelDecision,
        reason: str | None = None,
        usage: ModelUsage | None = None,
        usage_status: str | None = None,
        estimator_version: str = "",
        reserved_input_tokens: int = 0,
        reserved_output_tokens: int = 0,
        reserved_cost_krw: int = 0,
    ) -> None:
        entry = {
            "event": event,
            "request": request.request_id,
            "tenant_id": request.identity.tenant_id,
            "actor_id": request.identity.actor_id,
            "run_id": request.identity.run_id,
            "decision": decision.value,
            "data_class": request.data_class,
            "redaction_profile": request.redaction_profile,
        }
        if reason:
            entry["reason"] = reason
        if estimator_version:
            entry.update(
                {
                    "estimator_version": estimator_version,
                    "reserved_input_tokens": str(reserved_input_tokens),
                    "reserved_output_tokens": str(reserved_output_tokens),
                    "reserved_cost_krw": str(reserved_cost_krw),
                }
            )
        if usage is not None:
            entry.update(
                {
                    "usage_status": "measured",
                    "input_tokens": str(usage["input_tokens"]),
                    "output_tokens": str(usage["output_tokens"]),
                    "model_name": usage["model_name"],
                    "latency_ms": str(usage["latency_ms"]),
                    "estimated_cost_krw": str(usage["estimated_cost_krw"]),
                    "input_estimation_error": str(
                        usage["input_tokens"] - reserved_input_tokens
                    ),
                }
            )
        elif usage_status:
            entry["usage_status"] = usage_status
        self._record(entry)

    def _record(self, entry: dict[str, str]) -> None:
        self.audit.append(entry)
        if self.audit_sink is None:
            return
        try:
            self.audit_sink.record(entry)
        except Exception as exc:  # noqa: BLE001
            if self.audit_required:
                raise RuntimeError("required model audit persistence failed") from exc
            _log.warning("audit sink record failed and was isolated: %s", exc)

    def _normalize(self, raw: str | tuple[str, ModelUsage]) -> tuple[str, ModelUsage]:
        if not isinstance(raw, tuple) or len(raw) != 2:
            raise ValueError("measured provider result required")
        output_ref, usage = raw
        if not isinstance(output_ref, str) or not isinstance(usage, dict):
            raise TypeError("invalid measured provider result")
        return output_ref, usage

    def _normalize_embedding(
        self,
        raw: list[float] | tuple[list[float], ModelUsage],
    ) -> tuple[list[float], ModelUsage]:
        if not isinstance(raw, tuple) or len(raw) != 2:
            raise ValueError("measured embedding result required")
        vector, usage = raw
        if not isinstance(vector, list) or not isinstance(usage, dict):
            raise TypeError("invalid measured embedding result")
        return vector, usage

    @staticmethod
    def _check_soft_cap(
        usage: ModelUsage, budget: TokenBudget, request: ModelRequest
    ) -> None:
        pct = budget.warning_threshold_pct
        if pct is None or budget.max_cost_krw <= 0:
            return
        threshold = budget.max_cost_krw * pct / 100.0
        if usage["estimated_cost_krw"] >= threshold:
            _log.warning(
                "ModelGateway soft-cap warning: request=%s cost=%dKRW threshold=%.0fKRW",
                request.request_id,
                usage["estimated_cost_krw"],
                threshold,
            )

    @staticmethod
    def _decide(
        request: ModelRequest,
        policy: PolicySnapshot,
        selected_provider: str | None = None,
        selected_model: str | None = None,
        *,
        model_route: str = "identity",
    ) -> tuple[ModelDecision, str]:
        pd = request.privacy_decision
        if pd is None:
            return ModelDecision.BLOCK, "PrivacyDecision missing; provider call blocked"
        if request.identity.tenant_id != policy.tenant_id:
            return ModelDecision.BLOCK, "request and policy tenant mismatch"
        if not (
            request.identity.model_policy_version
            == request.model_policy_version
            == policy.model_policy_version
        ):
            return ModelDecision.BLOCK, "model policy version mismatch"
        if not (
            request.identity.policy_version == policy.policy_version == pd.policy_version
        ):
            return ModelDecision.BLOCK, "policy version mismatch"
        if request.data_class not in _DATA_CLASSES:
            return ModelDecision.BLOCK, "unknown data class"
        if (
            pd.request_id,
            pd.purpose,
            pd.data_class,
            pd.redaction_profile,
            pd.trace_policy,
            pd.legal_basis,
            pd.consent_refs,
        ) != (
            request.request_id,
            request.purpose,
            request.data_class,
            request.redaction_profile,
            request.trace_policy,
            request.legal_basis,
            request.consent_refs,
        ):
            return ModelDecision.BLOCK, "PrivacyDecision does not bind to ModelRequest"
        if request.redaction_profile not in _REDACTION_PROFILES:
            return ModelDecision.BLOCK, "unsupported redaction profile"
        if any(category not in _PII_CATEGORIES for category in request.pii_categories):
            return ModelDecision.BLOCK, "unsupported PII category"
        legal_basis = request.legal_basis.strip().lower()
        if not legal_basis:
            return ModelDecision.BLOCK, "legal basis missing"
        if "consent" in legal_basis and not request.consent_refs:
            return ModelDecision.BLOCK, "consent legal basis requires consent refs"
        if pd.data_classification_policy_ref != policy.data_classification_policy_ref:
            return ModelDecision.BLOCK, "data classification policy mismatch"
        rows = _DCM_REGISTRIES.get(policy.data_classification_policy_ref)
        if rows is None:
            return ModelDecision.BLOCK, "unsupported data classification policy"
        row = rows.get(pd.data_classification_row_id)
        if row is None or row[0] != request.data_class:
            return ModelDecision.BLOCK, "data classification row mismatch"
        if pd.data_classification_row_id == "DCM-008":
            return ModelDecision.BLOCK, "trace metadata row cannot authorize model payloads"
        if row[1] == "deny":
            return ModelDecision.BLOCK, "data classification denies model transfer"
        if row[1] == "allow_redacted" and request.redaction_profile == "none":
            return ModelDecision.BLOCK, "classification requires a redaction profile"
        if request.data_class == "restricted":
            return ModelDecision.BLOCK, "restricted data requires an explicit allow row"
        identity_model = request.identity.model_name
        if not identity_model or identity_model not in policy.allowed_models:
            return ModelDecision.BLOCK, "identity model not allowed"
        if request.model_route != model_route:
            return ModelDecision.BLOCK, "model route mismatch"
        if request.replay_semantics == "byte_deterministic" and request.seed is None:
            return ModelDecision.BLOCK, "byte_deterministic replay requires seed"
        if request.output_schema_ref not in (None, "agent-decision.v1"):
            return ModelDecision.BLOCK, "unsupported output schema"
        if not set(request.provider_allowlist) & set(policy.provider_allowlist):
            return ModelDecision.BLOCK, "no allowed provider"
        if not selected_provider:
            return ModelDecision.BLOCK, "selected provider missing"
        if (
            selected_provider not in request.provider_allowlist
            or selected_provider not in policy.provider_allowlist
        ):
            return ModelDecision.BLOCK, f"provider {selected_provider} not allowed"
        if not selected_model:
            return ModelDecision.BLOCK, "selected model missing"
        if model_route == "identity":
            if selected_model != identity_model or selected_model not in policy.allowed_models:
                return ModelDecision.BLOCK, f"model {selected_model} not allowed"
        elif model_route == "embedding":
            if not policy.embedding_provider or not policy.embedding_model:
                return ModelDecision.BLOCK, "embedding route missing from frozen policy"
            if selected_provider != policy.embedding_provider:
                return ModelDecision.BLOCK, "embedding provider differs from frozen policy"
            if selected_model != policy.embedding_model:
                return ModelDecision.BLOCK, "embedding model differs from frozen policy"
        else:
            return ModelDecision.BLOCK, "unsupported model route"
        row_category = row[2]
        if row_category is not None and row_category not in request.pii_categories:
            return ModelDecision.BLOCK, "data classification category mismatch"
        if request.data_class in _SENSITIVE and pd.allowed_provider_transfer:
            return ModelDecision.BLOCK, "sensitive raw provider transfer is not authorized"
        if row[1] == "allow_redacted":
            return ModelDecision.REDACT_AND_EXECUTE, "classification requires redaction"
        if not pd.allowed_provider_transfer:
            return ModelDecision.REDACT_AND_EXECUTE, "sensitive payload redacted"
        return ModelDecision.EXECUTE, "ok"

    @staticmethod
    def _admission(
        payload: Mapping[str, Any],
        request: ModelRequest,
        budget: TokenBudget,
        selected_model: str | None,
        *,
        embedding: bool,
    ) -> tuple[str | None, str, int, int, int]:
        if not StaticModelGateway._has_model_input(payload):
            return "model input missing", "", 0, 0, 0
        if budget.max_input_tokens <= 0 or budget.max_cost_krw <= 0:
            return "input and cost budget must be positive", "", 0, 0, 0
        if not embedding and budget.max_output_tokens <= 0:
            return "output budget must be positive", "", 0, 0, 0
        try:
            estimator_version, estimated_input = estimate_input_tokens(payload)
        except (TypeError, ValueError):
            return "model input is not serializable", "", 0, 0, 0
        if not estimator_version:
            return "input token estimator unavailable", "", 0, 0, 0
        if estimated_input > budget.max_input_tokens:
            return "input token budget admission failed", estimator_version, estimated_input, 0, 0
        requested_output = 0 if embedding else budget.max_output_tokens
        model = selected_model or request.identity.model_name
        if not model:
            return "selected model missing", estimator_version, estimated_input, requested_output, 0
        worst_case_cost = estimate_cost_krw(model, estimated_input, requested_output)
        if worst_case_cost > budget.max_cost_krw:
            return (
                "cost budget admission failed",
                estimator_version,
                estimated_input,
                requested_output,
                worst_case_cost,
            )
        return None, estimator_version, estimated_input, requested_output, worst_case_cost

    @staticmethod
    def _usage_validation_reason(
        usage: ModelUsage,
        request: ModelRequest,
        selected_model: str | None,
        *,
        embedding: bool,
    ) -> str | None:
        required = (
            "input_tokens",
            "output_tokens",
            "model_name",
            "latency_ms",
            "estimated_cost_krw",
        )
        if any(name not in usage for name in required):
            return "provider usage is incomplete"
        if not isinstance(usage["model_name"], str) or not usage["model_name"]:
            return "provider usage model missing"
        for name in ("input_tokens", "output_tokens", "latency_ms", "estimated_cost_krw"):
            value = usage[name]  # type: ignore[literal-required]
            if type(value) is not int or value < 0:
                return "provider usage contains invalid counters"
        expected_model = selected_model or request.identity.model_name
        if expected_model and usage["model_name"] != expected_model:
            return "provider usage model mismatch"
        if embedding and usage["output_tokens"] != 0:
            return "embedding provider reported output tokens"
        return None

    @staticmethod
    def _usage_budget_reason(usage: ModelUsage, budget: TokenBudget) -> str | None:
        if usage["input_tokens"] > budget.max_input_tokens:
            return "actual input usage exceeded budget"
        if usage["output_tokens"] > budget.max_output_tokens:
            return "actual output usage exceeded budget"
        if usage["estimated_cost_krw"] > budget.max_cost_krw:
            return "actual cost exceeded budget"
        return None

    @staticmethod
    def _has_model_input(payload: Mapping[str, Any]) -> bool:
        messages = payload.get("messages")
        if isinstance(messages, list) and bool(messages):
            return True
        return any(payload.get(key) not in (None, "", [], {}) for key in (
            "prompt",
            "text",
            "input",
            "image_data",
        ))

    @classmethod
    def _redact(cls, raw: Mapping[str, Any], request: ModelRequest) -> dict[str, Any]:
        privacy = request.privacy_decision
        assert privacy is not None  # _decide blocks before this boundary
        row_id = privacy.data_classification_row_id
        sensitive_fields = (
            _ALWAYS_SENSITIVE_FIELDS
            | _ROW_SENSITIVE_FIELDS.get(row_id, set())
            | _PROFILE_SENSITIVE_FIELDS.get(request.redaction_profile, set())
        )
        return {
            str(key): cls._redact_value(value, str(key), sensitive_fields)
            for key, value in raw.items()
        }

    @classmethod
    def _redact_value(
        cls, value: Any, field_name: str, sensitive_fields: set[str]
    ) -> Any:
        normalized = re.sub(r"[^a-z0-9]+", "_", field_name.lower()).strip("_")
        segments = set(normalized.split("_"))
        if normalized in sensitive_fields or any(
            field in segments for field in sensitive_fields if "_" not in field
        ):
            return "[REDACTED]"
        if isinstance(value, Mapping):
            return {
                str(key): cls._redact_value(item, str(key), sensitive_fields)
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [cls._redact_value(item, field_name, sensitive_fields) for item in value]
        if isinstance(value, tuple):
            return tuple(cls._redact_value(item, field_name, sensitive_fields) for item in value)
        if isinstance(value, bytes):
            return "[REDACTED]"
        if isinstance(value, str):
            for pattern, replacement in _VALUE_REDACTIONS:
                value = pattern.sub(replacement, value)
        return value

    @staticmethod
    def _with_sampling_envelope(
        payload: Mapping[str, Any], request: ModelRequest, budget: TokenBudget
    ) -> dict[str, Any]:
        out = {
            key: value
            for key, value in payload.items()
            if not str(key).startswith("_model_")
        }
        if request.temperature is not None:
            out["_model_temperature"] = request.temperature
        if request.top_p is not None:
            out["_model_top_p"] = request.top_p
        if request.seed is not None:
            out["_model_seed"] = request.seed
        if budget.max_output_tokens > 0:
            out["_model_max_tokens"] = budget.max_output_tokens
        out["_model_replay_semantics"] = request.replay_semantics
        return out
