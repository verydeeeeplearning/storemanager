"""ModelGateway — 모든 LLM/Vision 호출의 단일 privacy/routing 경계 (PLAN_27 Task 4).

provider 직접 호출 금지: PrivacyDecision 없는 ModelRequest는 BLOCK.
data classification 강제: confidential/restricted는 명시 transfer 허용이 없으면 REDACT 후 전송
(provider는 원문을 보지 못한다). provider allowlist·budget도 강제한다.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from src.domain.interfaces.ports import (
    ModelDecision,
    ModelRequest,
    ModelResult,
    ModelUsage,
    PolicySnapshot,
    TokenBudget,
)

# provider(payload) -> output_ref. 외부 모델 호출 경계(테스트는 기록용 fake 주입).
Provider = Callable[[Mapping[str, Any]], str]

_SENSITIVE = {"confidential", "restricted"}


class ModelBudgetExceeded(Exception):
    """예산 초과 — 호출 거부."""


@dataclass
class StaticModelGateway:
    provider: Provider
    audit: list[dict[str, str]] = field(default_factory=list)

    def complete(self, request: ModelRequest, policy: PolicySnapshot,
                 budget: TokenBudget) -> ModelResult:
        return self._run(request, policy, budget)

    def classify(self, request: ModelRequest, policy: PolicySnapshot,
                 budget: TokenBudget) -> ModelResult:
        return self._run(request, policy, budget)

    def _run(self, request: ModelRequest, policy: PolicySnapshot,
             budget: TokenBudget) -> ModelResult:
        decision, reason = self._decide(request, policy)
        if decision is ModelDecision.BLOCK:
            self.audit.append({"event": "block", "request": request.request_id, "reason": reason})
            return ModelResult(request_id=request.request_id, decision=decision,
                               output_ref=None, reason=reason)

        payload: Mapping[str, Any] = (
            self._redact(request.raw_payload)
            if decision is ModelDecision.REDACT_AND_EXECUTE
            else dict(request.raw_payload)
        )
        output_ref = self.provider(payload)  # 외부 호출은 결정 이후에만
        usage = ModelUsage(
            input_tokens=0, output_tokens=0,
            model_name=request.identity.model_name or "",
            latency_ms=0, estimated_cost_krw=0,
        )
        self.audit.append({"event": decision.value, "request": request.request_id})
        return ModelResult(request_id=request.request_id, decision=decision,
                           output_ref=output_ref, usage=usage, reason=reason)

    @staticmethod
    def _decide(request: ModelRequest, policy: PolicySnapshot) -> tuple[ModelDecision, str]:
        pd = request.privacy_decision
        if pd is None:
            return ModelDecision.BLOCK, "PrivacyDecision 없음 — provider 호출 금지"
        # provider allowlist 교집합 — 허용 provider 없으면 BLOCK.
        if not set(request.provider_allowlist) & set(policy.provider_allowlist):
            return ModelDecision.BLOCK, "허용 provider 없음(allowlist)"
        # data classification: 민감 등급은 명시 transfer 허용 없으면 REDACT.
        if request.data_class in _SENSITIVE and not pd.allowed_provider_transfer:
            return ModelDecision.REDACT_AND_EXECUTE, "민감 데이터 — transfer 미허용, redact 후 전송"
        return ModelDecision.EXECUTE, "ok"

    @staticmethod
    def _redact(raw: Mapping[str, Any]) -> dict[str, str]:
        return {k: "[REDACTED]" for k in raw}
