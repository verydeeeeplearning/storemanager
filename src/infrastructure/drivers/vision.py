"""Vision 판정 어댑터 — ModelGatewayPort 경유 (PLAN_02 Phase 2 · PLAN_27 ModelGateway).

provider SDK를 직접 호출하지 않는다 — 모든 Vision 호출은 ModelGatewayPort를 경유해
privacy/routing/budget/trace를 단일 통제한다(PLAN_26). 사진+체크리스트 → 판정(status/
confidence). 흐림/누락/낮은 confidence/BLOCK은 invalid로 강등(사람 검토 L3 유도). 결과에
model_name·prompt_version·token_cost·trace_id 메타를 남긴다.
"""

from __future__ import annotations

import hashlib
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
from src.domain.value_objects.driver_data import VisionJudgment, VisionStatus

OutputDecoder = Callable[[str], Mapping[str, Any]]


@dataclass
class VisionDriver:
    """체크리스트 사진 판정. gateway만 의존(provider 직접 호출 0)."""

    gateway: ModelGatewayPort
    policy: PolicySnapshot
    budget: TokenBudget
    min_confidence: float = 0.6
    output_decoder: OutputDecoder = field(default=json.loads)
    data_class: Literal["public", "internal", "confidential", "restricted"] = "restricted"
    # 원문 전송 허용 — 하드코딩 금지(9A sec-vision). 사진 판정은 본질상 이미지 전송이 필요해
    # 기본 True지만 필드로 노출해 redacted-eval 모드 등으로 override 가능. 전송 근거는 consent
    # (legal_basis='consent', consent_refs)로 제한한다.
    # ⚠️ 한계(architect 9B): 이 드라이버는 photo_ref(문자열 참조)만 전달하고 실 이미지 바이트를
    # 다루지 않으므로 PillowImageSanitizer가 **여기 배선돼 있지 않다**. EXIF/GPS 바이트 정화는
    # ref→bytes 해소 지점(provider/storage 어댑터)의 잔여 과제다(인입 vision은 vision_gateway에
    # sanitizer 배선 완료). 직원 사진(PII) 바이트 최소화는 그 경계 구현 시 강제한다.
    allowed_provider_transfer: bool = True

    def evaluate(
        self,
        *,
        identity: RuntimeIdentity,
        checklist: list[str],
        photo_ref: str,
        prompt_ref: str = "vision:checklist:v1",
        data_class: Literal["public", "internal", "confidential", "restricted"] | None = None,
    ) -> VisionJudgment:
        data_class = data_class or self.data_class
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
                status="invalid",
                confidence=confidence,
                model_name=model_name,
                prompt_version=prompt_ref,
                token_cost_krw=cost,
                trace_id=identity.trace_id,
                reason=decoded.get("reason") or "low confidence/invalid",
            )
        return VisionJudgment(
            status=cast(VisionStatus, raw_status),
            confidence=confidence,
            model_name=model_name,
            prompt_version=prompt_ref,
            token_cost_krw=cost,
            trace_id=identity.trace_id,
            reason=decoded.get("reason"),
        )

    def _build_request(
        self,
        identity: RuntimeIdentity,
        checklist: list[str],
        photo_ref: str,
        prompt_ref: str,
        data_class: str,
    ) -> ModelRequest:
        digest = hashlib.sha256(
            json.dumps(
                {
                    "checklist": checklist,
                    "data_class": data_class,
                    "photo_ref": photo_ref,
                    "prompt_ref": prompt_ref,
                },
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()[:16]
        request_id = f"vis:{identity.run_id}:{digest}"
        row_id = {
            "public": "DCM-000",
            "internal": "DCM-001",
            "confidential": "DCM-002",
            "restricted": "DCM-003",
        }[data_class]
        privacy = PrivacyDecision(
            decision_id=f"pd:{request_id}",
            request_id=request_id,
            purpose="manual_check",
            data_class=cast(Any, data_class),
            allowed_provider_transfer=self.allowed_provider_transfer,  # 필드(하드코딩 제거)
            redaction_profile="vision",
            trace_policy="redacted_trace",
            legal_basis="consent",
            consent_refs=("consent:staff_photo",),
            policy_version=self.policy.policy_version,
            data_classification_row_id=row_id,
            data_classification_policy_ref=self.policy.data_classification_policy_ref,
        )
        return ModelRequest(
            request_id=request_id,
            identity=identity,
            purpose="manual_check",
            data_class=cast(Any, data_class),
            pii_categories=("staff_photo",) if data_class == "restricted" else (),
            consent_refs=privacy.consent_refs,
            legal_basis="consent",
            redaction_profile="vision",
            trace_policy="redacted_trace",
            eval_sampling_policy="none",
            retention_class="short",
            provider_allowlist=self.policy.provider_allowlist,
            model_policy_version=self.policy.model_policy_version,
            prompt_ref=prompt_ref,
            raw_payload={
                "prompt": prompt_ref,
                "photo_ref": photo_ref,
                "checklist": checklist,
            },
            privacy_decision=privacy,
        )

    def _invalid(
        self, identity: RuntimeIdentity, prompt_ref: str, reason: str, *, cost: int
    ) -> VisionJudgment:
        return VisionJudgment(
            status="invalid",
            confidence=0.0,
            model_name=identity.model_name or "",
            prompt_version=prompt_ref,
            token_cost_krw=cost,
            trace_id=identity.trace_id,
            reason=reason,
        )
