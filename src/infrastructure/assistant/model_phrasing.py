"""계산이 끝난 답을 **모델이 사람 말로 다시 쓴다** (PLAN_60 P5.1 · PLAN_58 3.5).

## 무엇이 열렸나

그전까지 답변 문장은 계산된 값 위의 f-string 이었다. 시연에서 점주가 무엇을 물어도
같은 골격의 문장이 돌아왔고, 그것은 *"시스템이 답했다"* 보다 *"양식이 채워졌다"* 로 읽힌다.

## 🔒 그런데 보장은 프롬프트로 옮기지 않았다

프롬프트에 *"숫자를 지어내지 마라"* 라고 적는 것은 **부탁이지 강제가 아니다.** 강제는
`numeric_citation` 이 한다 — 다시 쓴 문장에 계산하지 않은 숫자가 하나라도 있으면 그
문장은 버려지고 결정론적 문장이 나간다. 이 어댑터에서도 같은 검사를 한 번 더 하는데,
그것은 **막기 위해서가 아니라 로그를 남기기 위해서**다. 막는 자리는 유스케이스다
(어떤 어댑터를 꽂아도 보장이 유지되어야 한다).

## 🔴 `request_id` 가 분류기와 달라야 한다

예약 원장은 `(tenant, run, request_id)` 로 중복을 판정한다. 분류기가 쓰는 id 를 그대로
쓰면 **문장 생성이 전부 `model budget request already reserved` 로 막힌다** — 그리고
그 증상은 조용하다(대역이 받아 결정론적 문장이 나가므로 화면은 멀쩡하다).
분류기의 실측 교훈(PLAN_58 3a)이 여기 그대로 적용된다.

## ⚠️ 온도가 0 이 아니다

분류는 같은 질문이 같은 화면을 내야 하므로 `0.0` 이다. 문장은 반대다 — 매번 똑같으면
그것은 템플릿과 구별되지 않는다. 숫자는 검증기가 잠그고 있으므로 **말투만 흔들린다.**
"""

from __future__ import annotations

import hashlib
import logging
from typing import Final

from src.domain.entities.assistant import Evidence, QueryAnswer
from src.domain.interfaces.ports import (
    ModelDecision,
    ModelRequest,
    PrivacyDecision,
)
from src.domain.services.numeric_citation import cited_numbers, uncited_numbers
from src.infrastructure.assistant.model_classifier import ModelCallContext

_log = logging.getLogger("storeos.assistant.phrasing")

#: 🔒 분류기와 같은 이유로 표준 프로파일을 쓴다 — 전용 이름을 지으면 게이트웨이 허용
#:    목록에 없어 **전 호출이 BLOCK** 된다(실측 2026-08-26).
_REDACTION_PROFILE: Final = "default"

#: 프롬프트 버전. 🔒 문구를 고치면 **반드시 올린다**.
PROMPT_REF: Final = "assistant:phrase:v1"

#: 다시 쓴 문장의 상한. 길어지면 점주가 안 읽고, 무엇보다 **덧붙일 자리**가 생긴다.
_MAX_CHARS: Final = 400

_SYSTEM: Final = (
    "너는 자영업 매장 관리 시스템의 답변 작성기다. "
    "이미 계산이 끝난 답을 점주에게 자연스러운 한국어 한두 문장으로 다시 써라.\n\n"
    "절대 규칙:\n"
    "1. 숫자는 주어진 값에서 **그대로** 옮겨 적어라. 새 숫자를 만들지 마라.\n"
    "2. 반올림하지 마라. 23.4% 를 23% 로 줄이지 마라.\n"
    "3. 주어지지 않은 사실을 덧붙이지 마라 — 원인·추세·전망·조언 모두 금지.\n"
    "4. 계산된 결론을 바꾸지 마라. 말투만 바꾼다.\n"
    "5. 존댓말로, 두 문장 이내로. 인사말·머리말을 붙이지 마라.\n"
    "6. 답변 문장만 출력하라. 따옴표·머리표·설명을 붙이지 마라."
)


def _evidence_block(evidence: Evidence | None) -> str:
    """모델이 인용할 수 있는 값들. 🔒 여기 없는 숫자는 문장에 못 들어간다."""
    if evidence is None:
        return ""
    lines = [f"근거 요약: {evidence.summary}"]
    if evidence.method:
        lines.append(f"계산식: {evidence.method}")
    table = evidence.table
    if table is not None:
        lines.append(" | ".join(column.label for column in table.columns))
        # 상위 몇 줄이면 충분하다 — 문장은 한두 개이고, 표 전체는 화면이 이미 보여 준다.
        for row in table.rows[:8]:
            lines.append(" | ".join(row))
    return "\n".join(lines)


class ModelAnswerPhraser:
    """`AnswerPhrasingPort` 의 모델 구현. 🔒 실패는 전부 `None` 이다(표면이 죽지 않는다)."""

    def __init__(self, context: ModelCallContext) -> None:
        self._context = context

    def rephrase(self, *, question: str, answer: QueryAnswer) -> str | None:
        text = self._ask(question, answer)
        if text is None:
            return None
        text = text.strip().strip('"').strip()
        if not text or len(text) > _MAX_CHARS:
            _log.warning("assistant phrasing produced an unusable length: %d", len(text))
            return None
        fabricated = uncited_numbers(text, cited_numbers(answer))
        if fabricated:
            # 🔒 **여기서 돌려보내는 것은 로그를 남기기 위해서다.** 막는 자리는
            #    유스케이스다 — 어떤 어댑터를 꽂아도 보장이 유지되어야 한다.
            _log.warning(
                "assistant phrasing invented numbers %s; falling back to the computed sentence",
                fabricated[:5],
            )
            return None
        return text

    def _ask(self, question: str, answer: QueryAnswer) -> str | None:
        context = self._context
        # 🔴 분류기와 **다른 id 여야 한다** — 같으면 예약 원장이 중복으로 막고, 그 증상은
        #    조용하다(결정론적 문장이 나가므로 화면은 멀쩡하다).
        digest = hashlib.sha256(f"{question}\n{answer.text}".encode()).hexdigest()[:12]
        request_id = f"asst:phrase:{context.identity.run_id}:{digest}"
        privacy = PrivacyDecision(
            decision_id=f"pd:{request_id}",
            request_id=request_id,
            purpose="assistant_query",
            data_class="internal",
            # 🔒 나가는 것은 **이미 점주에게 보여 준 값**이다 — 계산된 문장과 근거표.
            #    개인 식별자·임금·연락처는 이 경로에 실리지 않는다.
            allowed_provider_transfer=True,
            redaction_profile=_REDACTION_PROFILE,
            trace_policy="redacted_trace",
            legal_basis="legitimate_interest",
            consent_refs=(),
            policy_version=context.policy.policy_version,
            data_classification_row_id="DCM-001",
            data_classification_policy_ref=context.policy.data_classification_policy_ref,
        )
        request = ModelRequest(
            request_id=request_id,
            identity=context.identity,
            purpose="assistant_query",
            data_class="internal",
            pii_categories=(),
            consent_refs=(),
            legal_basis="legitimate_interest",
            redaction_profile=_REDACTION_PROFILE,
            trace_policy="redacted_trace",
            eval_sampling_policy="none",
            retention_class="short",
            provider_allowlist=context.policy.provider_allowlist,
            model_policy_version=context.policy.model_policy_version,
            prompt_ref=PROMPT_REF,
            raw_payload={
                "messages": [
                    {"role": "system", "content": _SYSTEM},
                    {
                        "role": "user",
                        "content": (
                            f"점주 질문: {question}\n"
                            f"계산된 답: {answer.text}\n"
                            f"{_evidence_block(answer.evidence)}"
                        ),
                    },
                ]
            },
            # ⚠️ 분류(`0.0`)와 다르다 — 위 모듈 docstring 참조.
            temperature=0.4,
            privacy_decision=privacy,
        )
        try:
            result = context.gateway.complete(request, context.policy, context.budget)
        except Exception:  # noqa: BLE001 — 표면이 죽는 것보다 결정론적 문장이 낫다.
            _log.warning("assistant phrasing call failed; keeping the computed sentence")
            return None
        if result.decision is ModelDecision.BLOCK or not result.output_ref:
            # 🔒 **결정과 본문 유무를 갈라 찍는다.** 둘은 다른 문제다 — BLOCK 은 정책이
            #    막은 것이고, 본문 없음은 모델이 빈 응답을 준 것이다. 한 줄로 뭉치면
            #    실측에서 *"왜 문장이 안 나오나"* 를 되짚을 수 없다(실제로 그랬다).
            _log.info(
                "assistant phrasing was not executed: decision=%s output=%s reason=%s",
                result.decision.value,
                "present" if result.output_ref else "empty",
                result.reason or "-",
            )
            return None
        return str(result.output_ref)
