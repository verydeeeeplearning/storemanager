"""Frozen-run model routing without weakening the ModelGateway boundary."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from threading import RLock

from src.domain.interfaces.ports import (
    AuditSink,
    EmbeddingResult,
    ModelDecision,
    ModelGatewayPort,
    ModelRequest,
    ModelResult,
    PolicySnapshot,
    TokenBudget,
)


@dataclass
class FrozenModelGatewayRouter:
    """Route text calls by the model frozen into ``RuntimeIdentity``.

    A deployment allowlist is deliberately independent from the tenant policy.  A
    model must be allowed by both before a provider object can be constructed.  The
    selected per-model gateway still performs the full privacy, policy, budget and
    audit checks, so routing never becomes an alternate provider boundary.
    """

    allowed_text_models: frozenset[str]
    text_gateway_factory: Callable[[str], ModelGatewayPort]
    embedding_gateway: ModelGatewayPort
    audit_sink: AuditSink | None = None
    audit_required: bool = False
    _gateways: dict[str, ModelGatewayPort] = field(default_factory=dict, init=False)
    _lock: RLock = field(default_factory=RLock, init=False, repr=False)

    def complete(
        self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget
    ) -> ModelResult:
        gateway = self._text_gateway(request)
        if gateway is None:
            return self._blocked(request)
        return gateway.complete(request, policy, budget)

    def classify(
        self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget
    ) -> ModelResult:
        gateway = self._text_gateway(request)
        if gateway is None:
            return self._blocked(request)
        return gateway.classify(request, policy, budget)

    def embed(
        self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget
    ) -> EmbeddingResult:
        # Embedding routing remains owned by its separately configured gateway.
        return self.embedding_gateway.embed(request, policy, budget)

    def _text_gateway(self, request: ModelRequest) -> ModelGatewayPort | None:
        model = request.identity.model_name
        if not model or model not in self.allowed_text_models:
            return None
        with self._lock:
            gateway = self._gateways.get(model)
            if gateway is None:
                gateway = self.text_gateway_factory(model)
                self._gateways[model] = gateway
            return gateway

    def _blocked(self, request: ModelRequest) -> ModelResult:
        reason = "frozen model is not deployed in DEEPSEEK_ALLOWED_MODELS"
        if self.audit_sink is not None:
            try:
                self.audit_sink.record(
                    {
                        "event": "route.block",
                        "request": request.request_id,
                        "tenant_id": request.identity.tenant_id,
                        "actor_id": request.identity.actor_id,
                        "model_name": request.identity.model_name or "",
                        "decision": ModelDecision.BLOCK.value,
                        "reason": reason,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                if self.audit_required:
                    raise RuntimeError("required model route audit persistence failed") from exc
        return ModelResult(
            request_id=request.request_id,
            decision=ModelDecision.BLOCK,
            output_ref=None,
            reason=reason,
        )
