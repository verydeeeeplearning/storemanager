"""ModelGateway privacy, routing, budget, and audit boundary."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from src.domain.interfaces.ports import (
    AuditSink,
    EmbeddingResult,
    ModelDecision,
    ModelRequest,
    ModelResult,
    ModelUsage,
    PolicySnapshot,
    TokenBudget,
)

_log = logging.getLogger(__name__)

Provider = Callable[[Mapping[str, Any]], "str | tuple[str, ModelUsage]"]
EmbeddingProvider = Callable[
    [Mapping[str, Any]],
    "list[float] | tuple[list[float], ModelUsage]",
]

_SENSITIVE = {"confidential", "restricted"}


@dataclass
class StaticModelGateway:
    provider: Provider
    embedding_provider: EmbeddingProvider | None = None
    audit: list[dict[str, str]] = field(default_factory=list)
    audit_sink: AuditSink | None = None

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
        decision, reason = self._decide(request, policy)
        if decision is ModelDecision.BLOCK:
            self._record({"event": "embed.block", "request": request.request_id, "reason": reason})
            return EmbeddingResult(
                request_id=request.request_id,
                decision=decision,
                vector=None,
                reason=reason,
            )
        if self.embedding_provider is None:
            reason = "embedding provider missing"
            self._record({"event": "embed.block", "request": request.request_id, "reason": reason})
            return EmbeddingResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                vector=None,
                reason=reason,
            )
        raw_payload = (
            self._redact(request.raw_payload)
            if decision is ModelDecision.REDACT_AND_EXECUTE
            else dict(request.raw_payload)
        )
        vector, usage = self._normalize_embedding(self.embedding_provider(raw_payload), request)
        self._check_soft_cap(usage, budget, request)
        self._record({"event": f"embed.{decision.value}", "request": request.request_id})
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
        decision, reason = self._decide(request, policy)
        if decision is ModelDecision.BLOCK:
            self._record({"event": "block", "request": request.request_id, "reason": reason})
            return ModelResult(
                request_id=request.request_id,
                decision=decision,
                output_ref=None,
                reason=reason,
            )

        raw_payload = (
            self._redact(request.raw_payload)
            if decision is ModelDecision.REDACT_AND_EXECUTE
            else dict(request.raw_payload)
        )
        payload = self._with_sampling_envelope(raw_payload, request)
        output_ref, usage = self._normalize(self.provider(payload), request)
        self._check_soft_cap(usage, budget, request)
        self._record({"event": decision.value, "request": request.request_id})
        return ModelResult(
            request_id=request.request_id,
            decision=decision,
            output_ref=output_ref,
            usage=usage,
            reason=reason,
        )

    def _record(self, entry: dict[str, str]) -> None:
        self.audit.append(entry)
        if self.audit_sink is None:
            return
        try:
            self.audit_sink.record(entry)
        except Exception as exc:  # noqa: BLE001
            _log.warning("audit sink record failed and was isolated: %s", exc)

    def _normalize(
        self, raw: str | tuple[str, ModelUsage], request: ModelRequest
    ) -> tuple[str, ModelUsage]:
        if isinstance(raw, tuple):
            output_ref, usage = raw
        else:
            output_ref = raw
            usage = ModelUsage(
                input_tokens=0,
                output_tokens=0,
                model_name=request.identity.model_name or "",
                latency_ms=0,
                estimated_cost_krw=0,
            )
        if not usage.get("model_name"):
            usage = {**usage, "model_name": request.identity.model_name or ""}  # type: ignore[assignment]
        return output_ref, usage

    def _normalize_embedding(
        self,
        raw: list[float] | tuple[list[float], ModelUsage],
        request: ModelRequest,
    ) -> tuple[list[float], ModelUsage]:
        if isinstance(raw, tuple):
            vector, usage = raw
        else:
            vector = raw
            usage = ModelUsage(
                input_tokens=0,
                output_tokens=0,
                model_name=request.identity.model_name or "",
                latency_ms=0,
                estimated_cost_krw=0,
            )
        if not usage.get("model_name"):
            usage = {**usage, "model_name": request.identity.model_name or ""}  # type: ignore[assignment]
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
    def _decide(request: ModelRequest, policy: PolicySnapshot) -> tuple[ModelDecision, str]:
        pd = request.privacy_decision
        if pd is None:
            return ModelDecision.BLOCK, "PrivacyDecision missing; provider call blocked"
        if request.replay_semantics == "byte_deterministic" and request.seed is None:
            return ModelDecision.BLOCK, "byte_deterministic replay requires seed"
        if not set(request.provider_allowlist) & set(policy.provider_allowlist):
            return ModelDecision.BLOCK, "no allowed provider"
        if request.data_class in _SENSITIVE and not pd.allowed_provider_transfer:
            return ModelDecision.REDACT_AND_EXECUTE, "sensitive payload redacted"
        return ModelDecision.EXECUTE, "ok"

    @staticmethod
    def _redact(raw: Mapping[str, Any]) -> dict[str, str]:
        return {key: "[REDACTED]" for key in raw}

    @staticmethod
    def _with_sampling_envelope(
        payload: Mapping[str, Any], request: ModelRequest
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
        out["_model_replay_semantics"] = request.replay_semantics
        return out
