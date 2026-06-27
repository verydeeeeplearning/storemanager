"""ModelGateway — 모든 LLM/Vision 호출의 단일 privacy/routing 경계 (PLAN_27 Task 4).

provider 직접 호출 금지: PrivacyDecision 없는 ModelRequest는 BLOCK.
data classification 강제: confidential/restricted는 명시 transfer 허용이 없으면 REDACT 후 전송
(provider는 원문을 보지 못한다). provider allowlist를 강제한다.

budget(감사 F-E 정정): 게이트웨이는 토큰 단위 *pre-block*을 하지 않는다 — 실제 누적 budget
강제는 run 레벨(application.kernel.run_agent_loop → evaluate_budget)이 ModelUsage 집계로 한다.
게이트웨이는 (1) provider가 반환한 실 ModelUsage(토큰·비용·지연)를 ModelResult에 전달하고,
(2) 단일 호출 비용이 budget.warning_threshold_pct를 넘으면 soft-cap 경보를 로깅한다.
"""
from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from src.domain.interfaces.ports import (
    AuditSink,
    ModelDecision,
    ModelRequest,
    ModelResult,
    ModelUsage,
    PolicySnapshot,
    TokenBudget,
)

_log = logging.getLogger(__name__)

# provider(payload) -> output_ref 또는 (output_ref, ModelUsage).
# 실 provider는 (text, usage)로 토큰/비용/지연을 계측해 반환하고, 단순/테스트 fake는 str만
# 반환할 수 있다(하위호환). gateway가 _normalize로 둘을 흡수한다(감사 F-A).
Provider = Callable[[Mapping[str, Any]], "str | tuple[str, ModelUsage]"]

_SENSITIVE = {"confidential", "restricted"}


@dataclass
class StaticModelGateway:
    provider: Provider
    audit: list[dict[str, str]] = field(default_factory=list)
    audit_sink: AuditSink | None = None

    def _record(self, entry: dict[str, str]) -> None:
        """결정을 인메모리 list + (있으면) durable sink에 기록. sink 실패는 격리(모델콜 비중단)."""
        self.audit.append(entry)
        if self.audit_sink is not None:
            try:
                self.audit_sink.record(entry)
            except Exception as exc:  # noqa: BLE001 — audit sink 장애가 본 호출을 깨면 안 됨
                _log.warning("audit sink 기록 실패(격리): %s", exc)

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
            self._record({"event": "block", "request": request.request_id, "reason": reason})
            return ModelResult(request_id=request.request_id, decision=decision,
                               output_ref=None, reason=reason)

        payload: Mapping[str, Any] = (
            self._redact(request.raw_payload)
            if decision is ModelDecision.REDACT_AND_EXECUTE
            else dict(request.raw_payload)
        )
        output_ref, usage = self._normalize(self.provider(payload), request)  # 결정 이후에만
        self._check_soft_cap(usage, budget, request)
        self._record({"event": decision.value, "request": request.request_id})
        return ModelResult(request_id=request.request_id, decision=decision,
                           output_ref=output_ref, usage=usage, reason=reason)

    def _normalize(
        self, raw: str | tuple[str, ModelUsage], request: ModelRequest
    ) -> tuple[str, ModelUsage]:
        """provider 반환을 (output_ref, ModelUsage)로 정규화(감사 F-A).

        실 provider는 (text, usage)를, legacy/테스트 fake는 str만 반환한다. str이면 usage를
        0으로 채우되 model_name은 identity에서 가져온다. usage에 model_name이 비면 보강.
        """
        if isinstance(raw, tuple):
            output_ref, usage = raw
        else:
            output_ref, usage = raw, ModelUsage(
                input_tokens=0, output_tokens=0,
                model_name=request.identity.model_name or "",
                latency_ms=0, estimated_cost_krw=0,
            )
        if not usage.get("model_name"):
            usage = {**usage, "model_name": request.identity.model_name or ""}  # type: ignore[assignment]
        return output_ref, usage

    @staticmethod
    def _check_soft_cap(usage: ModelUsage, budget: TokenBudget, request: ModelRequest) -> None:
        """단일 호출 비용이 budget soft-cap(warning_threshold_pct)을 넘으면 경보 로깅(은닉 금지).

        하드 차단은 하지 않는다(run 레벨 evaluate_budget 책임). 임계 미설정이면 no-op.
        """
        pct = budget.warning_threshold_pct
        if pct is None or budget.max_cost_krw <= 0:
            return
        threshold = budget.max_cost_krw * pct / 100.0
        if usage["estimated_cost_krw"] >= threshold:
            _log.warning(
                "ModelGateway soft-cap 경보: request=%s 비용=%dKRW ≥ 임계 %.0fKRW(%d%% of %dKRW)",
                request.request_id, usage["estimated_cost_krw"], threshold, pct,
                budget.max_cost_krw,
            )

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
