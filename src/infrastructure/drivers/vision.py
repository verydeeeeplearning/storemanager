"""Vision 판정 어댑터 — ModelGatewayPort 경유 (PLAN_02 Phase 2 · PLAN_27 ModelGateway).

provider SDK를 직접 호출하지 않는다 — 모든 Vision 호출은 ModelGatewayPort를 경유해
privacy/routing/budget/trace를 단일 통제한다(PLAN_26). 사진+체크리스트 → 판정(status/
confidence). 흐림/누락/낮은 confidence/BLOCK은 invalid로 강등(사람 검토 L3 유도). 결과에
model_name·prompt_version·token_cost·trace_id 메타를 남긴다.
"""
from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, cast

from src.domain.interfaces.ports import (
    ModelDecision,
    ModelGatewayPort,
    ModelRequest,
    PolicySnapshot,
    PrivacyDecision,
    RuntimeIdentity,
    TokenBudget,
)

VisionStatus = Literal["pass", "fail", "invalid"]
OutputDecoder = Callable[[str], Mapping[str, Any]]


@dataclass(frozen=True)
class VisionJudgment:
    status: VisionStatus
    confidence: float
    model_name: str
    prompt_version: str
    token_cost_krw: int
    trace_id: str
    reason: str | None = None


@dataclass
class VisionDriver:
    """체크리스트 사진 판정. gateway만 의존(provider 직접 호출 0)."""

    gateway: ModelGatewayPort
    policy: PolicySnapshot
    budget: TokenBudget
    min_confidence: float = 0.6
    output_decoder: OutputDecoder = field(default=json.loads)

    def evaluate(
        self,
        *,
        identity: RuntimeIdentity,
        checklist: list[str],
        photo_ref: str,
        prompt_ref: str = "vision:checklist:v1",
        data_class: Literal["public", "internal", "confidential", "restricted"] = "confidential",
    ) -> VisionJudgment:
        request = self._build_request(identity, checklist, photo_ref, prompt_ref, data_class)
        result = self.gateway.classify(request, self.policy, self.budget)
        if result.decision is ModelDecision.BLOCK or result.output_ref is None:
            return self._invalid(identity, prompt_ref, result.reason or "gateway BLOCK", cost=0)

        decoded = self.output_decoder(result.output_ref)
        raw_status = str(decoded.get("status", ""))
        confidence = float(decoded.get("confidence", 0) or 0)
        cost = int(result.usage["estimated_cost_krw"])
        model_name = result.usage["model_name"]
        # 흐림/누락/낮은 confidence → invalid(사람 검토로 강등).
        if raw_status not in ("pass", "fail") or confidence < self.min_confidence:
            return VisionJudgment(
                status="invalid", confidence=confidence, model_name=model_name,
                prompt_version=prompt_ref, token_cost_krw=cost, trace_id=identity.trace_id,
                reason=decoded.get("reason") or "low confidence/invalid",
            )
        return VisionJudgment(
            status=cast(VisionStatus, raw_status), confidence=confidence, model_name=model_name,
            prompt_version=prompt_ref, token_cost_krw=cost, trace_id=identity.trace_id,
            reason=decoded.get("reason"),
        )

    def _build_request(
        self, identity: RuntimeIdentity, checklist: list[str], photo_ref: str,
        prompt_ref: str, data_class: str,
    ) -> ModelRequest:
        privacy = PrivacyDecision(
            decision_id=f"pd:{identity.run_id}", request_id=f"vis:{identity.run_id}",
            purpose="manual_check", data_class=cast(Any, data_class),
            allowed_provider_transfer=True,  # Vision은 이미지 전송 필수(consent/legal basis)
            redaction_profile="vision", trace_policy="redacted_trace",
            legal_basis="consent", consent_refs=("consent:staff_photo",),
            policy_version=self.policy.policy_version,
        )
        return ModelRequest(
            request_id=f"vis:{identity.run_id}", identity=identity, purpose="manual_check",
            data_class=cast(Any, data_class), pii_categories=(), consent_refs=privacy.consent_refs,
            legal_basis="consent", redaction_profile="vision", trace_policy="redacted_trace",
            eval_sampling_policy="none", retention_class="short",
            provider_allowlist=self.policy.provider_allowlist, model_policy_version="mp1",
            prompt_ref=prompt_ref, raw_payload={"photo_ref": photo_ref, "checklist": checklist},
            privacy_decision=privacy,
        )

    def _invalid(
        self, identity: RuntimeIdentity, prompt_ref: str, reason: str, *, cost: int
    ) -> VisionJudgment:
        return VisionJudgment(
            status="invalid", confidence=0.0, model_name=identity.model_name or "",
            prompt_version=prompt_ref, token_cost_krw=cost, trace_id=identity.trace_id,
            reason=reason,
        )
