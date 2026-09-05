"""Vision 판정 어댑터 — ModelGatewayPort 경유 (PLAN_02 Phase 2 · PLAN_27 ModelGateway).

provider SDK를 직접 호출하지 않는다 — 모든 Vision 호출은 ModelGatewayPort를 경유해
privacy/routing/budget/trace를 단일 통제한다(PLAN_26). 사진+체크리스트 → 판정(status/
confidence). 흐림/누락/낮은 confidence/BLOCK은 invalid로 강등(사람 검토 L3 유도). 결과에
model_name·prompt_version·token_cost·trace_id 메타를 남긴다.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal, cast

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    ModelDecision,
    ModelGatewayPort,
    ModelRequest,
    PolicySnapshot,
    PrivacyDecision,
    RuntimeIdentity,
    TokenBudget,
)

if TYPE_CHECKING:
    from src.domain.interfaces.ports import ImageSanitizerPort, StoragePort, VisionEvaluator

from src.domain.value_objects.driver_data import VisionJudgment, VisionStatus

_log = logging.getLogger(__name__)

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
    allowed_provider_transfer: bool = True
    # 🔴 **사진을 실제로 싣는 두 조각** (PLAN_61 Phase 9.4a). 그전에는 `photo_ref` 문자열만
    #    보냈고 provider 는 `image_data` 를 읽으므로 모델이 받는 것은 **프롬프트 버전 문자열
    #    한 줄**이었다 — *"이 사진이 증빙으로 쓸 만한가"* 를 사진을 본 적 없는 모델이 답했다.
    # 🔒 기본값을 두지 않는다. 두면 *"미설정"* 이 아니라 **동작**이 되고, 그 동작이 정확히
    #    옛 공백이다([[hard-fail-default-needs-a-supplier]]).
    storage: StoragePort | None = None
    sanitizer: ImageSanitizerPort | None = None

    def __post_init__(self) -> None:
        # ⚠️ 조립 시점에 죽는다. 구동 시점으로 미루면 사진 판정만 조용히 `invalid` 가 되고
        #    증상이 *"모델이 사진을 못 읽는다"* 로 보인다 — 원인을 안 닮는다.
        if self.storage is None:
            raise InvalidValue(
                "VisionDriver 는 사진 바이트를 읽을 storage 가 필요하다 — "
                "없으면 참조 문자열만 보내고 모델은 사진을 못 본다(PLAN_61 P9.4a)"
            )
        if self.sanitizer is None:
            raise InvalidValue(
                "VisionDriver 는 이미지 정화기가 필요하다 — 직원 사진은 restricted(PII) 라 "
                "EXIF/GPS 가 붙은 원본이 provider 로 나가면 안 된다(PLAN_38 9A sec-vision)"
            )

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
        image = self._resolve_image(photo_ref)
        if image is None:
            # 🔴 사진을 못 실으면 **보내지 않는다.** 사진 없는 판정은 증빙 없는 이행을
            #    기록하게 되고, 그 기록은 정상 상태와 글자 하나 다르지 않다.
            return self._invalid(identity, prompt_ref, "photo unavailable or rejected", cost=0)
        request = self._build_request(
            identity, checklist, photo_ref, prompt_ref, data_class, image=image
        )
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

    def _resolve_image(self, photo_ref: str) -> str | None:
        """`photo_ref` → **정화된** base64. 못 풀면 `None` (PLAN_61 Phase 9.4a).

        🔒 정화가 여기 있는 이유: 참조를 바이트로 푸는 **그 지점**이 EXIF/GPS 가 밖으로
        나갈 수 있는 유일한 자리다. provider 쪽에 두면 이 드라이버를 우회하는 경로가
        생길 때 함께 우회된다.

        ⚠️ 실패를 예외로 올리지 않는다 — 사진 하나가 못 읽힌다고 이행 판정 전체가
        죽으면 안 된다. 대신 호출자가 `invalid` 로 떨어뜨려 **사람 검토**로 보낸다.
        """
        assert self.storage is not None and self.sanitizer is not None  # __post_init__ 이 보장
        try:
            raw = self.storage.get(photo_ref)
        except LookupError:
            _log.warning("vision photo is missing for ref hash %s", _ref_hash(photo_ref))
            return None
        try:
            clean = self.sanitizer.sanitize(raw)
        except Exception as exc:  # noqa: BLE001 — 정화기는 여러 예외를 낸다(위장·bomb·포맷)
            # 🔒 사유만 남긴다. 정화기 메시지에는 파일 내용이 섞일 수 있다.
            _log.warning("vision photo rejected by the sanitizer: %s", type(exc).__name__)
            return None
        return base64.b64encode(clean.data).decode("ascii")

    def _build_request(
        self,
        identity: RuntimeIdentity,
        checklist: list[str],
        photo_ref: str,
        prompt_ref: str,
        data_class: str,
        *,
        image: str,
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
                # 🔴 **실제 질문**이다. 전에는 `prompt_ref`(버전 문자열)를 그대로 실어서
                #    모델이 받는 것이 `"vision:checklist:v1"` 한 줄이었다.
                "prompt": _vision_prompt(checklist),
                # 🔒 provider(`_to_vision_messages`)가 읽는 키는 **이것**이다.
                "image_data": image,
                # 참조는 진단용으로 남긴다 — 모델에게 가는 것은 위 둘뿐이다.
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


def _vision_prompt(checklist: list[str]) -> str:
    """모델에게 **무엇을 보라고** 말한다. 🔒 체크리스트가 여기 실린다 — 전에는 버려졌다."""
    items = "\n".join(f"- {line}" for line in checklist) or "- (확인 항목 없음)"
    return (
        "아래 사진이 다음 점검 항목의 증빙으로 쓸 만한지 판단하십시오.\n\n"
        f"## 점검 항목\n{items}\n\n"
        "## 답변 형식 (JSON 만, 다른 말 금지)\n"
        '{"status": "pass" 또는 "fail", "confidence": 0~1, "reason": "..."}\n'
        "흐리거나 항목을 확인할 수 없으면 confidence 를 낮게 주십시오."
    )


def _ref_hash(photo_ref: str) -> str:
    """로그에 남길 참조 지문. 🔒 키 자체에 매장·직원 식별자가 섞일 수 있다."""
    return hashlib.sha256(photo_ref.encode("utf-8")).hexdigest()[:12]


if TYPE_CHECKING:

    def _vision_driver_satisfies_the_port(driver: VisionDriver) -> VisionEvaluator:
        """🔒 `VisionDriver` 가 `VisionEvaluator` 포트를 **실제로** 만족하는지 mypy 가 본다.

        🔴 2026-09-05 (ARCH-4). 이 어댑터는 처음부터 포트 모양대로 쓰였지만 포트 이름을
           어디에서도 부르지 않았다. 그래서 *"어댑터가 있다"* 는 것을 아무도 재지 않았고,
           `evaluate` 시그니처가 어긋나도 조립 시점까지 조용했다. 그 침묵을 여기서 닫는다.

        ⚠️ 이 함수는 실행되지 않는다. `TYPE_CHECKING` 아래이므로 런타임 비용이 0 이고,
           확인은 `uv run mypy` 가 한다. 시그니처가 갈라지면 여기서 타입 오류가 난다.
        """
        return driver
