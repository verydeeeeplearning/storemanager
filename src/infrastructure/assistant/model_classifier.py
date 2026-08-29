"""질문 → 열거된 조회, **모델로** (PLAN_58 Phase 3 · SPEC v2 §8).

## 왜 이것이 필요한가

`KeywordIntentClassifier` 는 문자열이 들어 있는지만 본다. 그래서 어휘를 비껴가는 질문은
전부 `UNCLEAR` 로 떨어진다 — *"칠곡점 남는 게 얼마나 되나요"* 에는 `_MARGIN` 의 여섯 낱말이
하나도 없다. 시연에서 점주가 자기 말로 물으면 정확히 그 일이 일어난다.

## 🔒 모델의 권한은 **여기까지**다

돌려주는 것은 열거값 하나와 매장 id 목록뿐이다. **숫자도 문장도 만들지 않는다** —
그건 조회 결과에서 나온다(`AnswerStoreQueryUseCase`). 그래서 모델이 아무리 틀려도
*"근거 없는 숫자"* 는 구조적으로 나올 수 없고, 최악은 **다른 질문에 답하는 것**이다.

⚠️ 그 최악도 가볍지 않다. 잘못 분류된 답은 *"틀린 답"* 이 아니라 **"다른 질문에 대한
맞는 답"** 이라 점주가 알아채기 어렵다. 그래서:

* 모델이 모르는 값을 내면 **버린다**(가장 그럴듯한 것으로 떨어뜨리지 않는다).
* 매장 id 는 모델이 고르지 않는다 — **이름을 돌려받아 우리가 id 로 푼다.** id 를 받으면
  범위 밖 uuid 를 문장에 실어 보내는 통로가 되고, 그것을 막는 코드가 또 필요해진다.
* 게이트웨이가 BLOCK 하거나 응답이 깨지면 **규칙 기반으로 되돌아간다** — 표면이 죽는
  것보다 좁게 답하는 편이 낫다.

## 🔒 게이트웨이 경계

`ModelGatewayPort.classify` 로만 나간다(provider 직접 호출 0). 정책·예산·redaction·감사가
전부 그 뒤에 있고, 이 파일은 그것들을 **알지 못한다**.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from src.domain.entities.assistant import QueryScope
from src.domain.interfaces.ports import (
    ClassifiedIntent,
    ModelDecision,
    ModelGatewayPort,
    ModelRequest,
    PolicySnapshot,
    PrivacyDecision,
    QueryIntent,
    RuntimeIdentity,
    StoreRef,
    TokenBudget,
)

_log = logging.getLogger("storeos.assistant.classifier")

#: 🔒 **표준 redaction 을 쓴다 — 전용 프로파일을 만들지 않는다.**
#:
#: 이 경로가 내보내는 것은 매장 **이름**과 점주의 **질문 문장**뿐이고(조회 결과는 모델을
#: 거치지 않는다), 그러니 완화할 것이 없다. 이름을 새로 지으면 감사에서 *"이 호출엔 다른
#: 규칙이 적용됐다"* 로 읽히는데 그것은 사실이 아니다. 게이트웨이의 허용 목록에도 없어
#: **전 호출이 BLOCK 된다**(실측 2026-08-26 — `unsupported redaction profile`).
_REDACTION_PROFILE: Final = "default"

#: 프롬프트 버전. 🔒 문구를 고치면 **반드시 올린다** — 감사에서 어떤 지시로 분류했는지
#: 되짚는 유일한 앵커이고, 평가 결과를 프롬프트별로 가르는 축이다.
PROMPT_REF: Final = "assistant:classify:v2"

#: 모델이 고를 수 있는 값 — 카탈로그가 아니라 **열거형에서 파생한다.**
#: 🔒 손으로 적으면 `QueryIntent` 에 값이 늘 때 조용히 갈린다(모델은 새 값을 영영 못 고른다).
_CHOICES: Final = tuple(intent.value for intent in QueryIntent)

_SYSTEM = (
    "너는 자영업 매장 관리 시스템의 질문 분류기다. "
    "점주의 한국어 질문을 아래 목록 중 하나로 분류하고, 질문에 언급된 매장 이름을 뽑아라.\n"
    "반드시 JSON 객체 하나만 출력한다: "
    '{"intent": "<목록 중 하나>", "stores": ["<매장 이름>", ...]}\n\n'
    "분류 목록:\n"
    "- store_margin: 특정 한 매장의 마진/이익/원가\n"
    "- margin_ranking: 여러 매장의 마진 비교·순위·평균\n"
    "- margin_cause: 마진이 왜 그런지, 원인·이유\n"
    "- open_cases: 지금 확인해야 할 일·이슈·처리할 것\n"
    "- store_list: 매장이 몇 개인지, 매장 목록\n"
    "- out_of_scope: 급여·노무·세무 (이 시스템이 답하지 않기로 한 영역)\n"
    "- unclear: 위 어디에도 해당하지 않거나 무엇을 묻는지 모르겠다\n\n"
    "규칙:\n"
    "1. 확신이 없으면 unclear 를 골라라. 가장 그럴듯한 것으로 추측하지 마라.\n"
    "2. stores 에는 질문에 실제로 나온 이름만 넣어라. 없으면 빈 배열이다.\n"
    "3. 매장 이름을 지어내지 마라.\n"
    "4. JSON 외의 어떤 글자도 출력하지 마라.\n\n"
    # 🔴 **v1 실측(2026-08-26)에서 놓친 어휘다.** *"어느 지점이 제일 안 남아요?"* 를
    #    `unclear` 로 떨어뜨렸다 — 점주는 마진을 **"남는다"** 로 말하는데 v1 프롬프트에
    #    그 낱말이 없었다. 규칙 분류기는 같은 문장을 `store_list` 로 **잘못** 잡았으므로
    #    (`지점` → `_STORES`) 둘 다 틀린 자리였고, 모델 쪽만 고칠 수 있었다.
    "참고 — 점주가 마진을 부르는 말: 마진 · 이익 · 원가 · 수익 · 공헌이익 · "
    "남는다 · 남는 게 얼마 · 떨어졌다.\n"
    "'안 남는다' · '제일 안 남는 곳' 은 마진이 낮다는 뜻이다."
)


@dataclass(frozen=True, slots=True)
class ModelCallContext:
    """한 번의 분류에 필요한 게이트웨이 문맥. 🔒 요청마다 새로 만든다(테넌트가 다르다)."""

    gateway: ModelGatewayPort
    policy: PolicySnapshot
    budget: TokenBudget
    identity: RuntimeIdentity


class ModelIntentClassifier:
    """`QueryIntentClassifierPort` 의 모델 구현.

    🔒 **대역을 품는다.** 모델이 못 정하면 규칙 분류기에게 넘긴다 — 이 표면은 키가 없는
       환경(로컬·CI)에서도 살아 있어야 하고, 살아 있다는 것은 *답을 한다*는 뜻이다.
    """

    def __init__(self, context: ModelCallContext, *, fallback: Any) -> None:
        self._context = context
        self._fallback = fallback

    def classify(
        self, question: str, scope: QueryScope, stores: tuple[StoreRef, ...]
    ) -> ClassifiedIntent:
        decoded = self._ask(question, stores)
        if decoded is None:
            return self._fallback.classify(question, scope, stores)

        raw_intent = str(decoded.get("intent", "")).strip()
        if raw_intent not in _CHOICES:
            # 🔒 모르는 값은 **버린다.** `UNCLEAR` 로 바꿔치기하면 *"모델이 모르겠다고
            #    했다"* 와 *"모델이 규격을 어겼다"* 가 같은 모양이 되어, 프롬프트가 망가진
            #    것을 영영 모른다.
            _log.warning("assistant classifier returned an unknown intent: %r", raw_intent[:40])
            return self._fallback.classify(question, scope, stores)

        return ClassifiedIntent(
            QueryIntent(raw_intent), self._resolve(decoded.get("stores"), stores)
        )

    @staticmethod
    def _resolve(named: Any, stores: tuple[StoreRef, ...]) -> tuple[str, ...]:
        """모델이 말한 **이름**을 우리 id 로 푼다.

        🔒 모델에게 id 를 묻지 않는 이유: 지어낸 uuid 가 그대로 조회 범위가 되는 통로를
           만들지 않기 위해서다. 이름은 지어내도 여기서 **아무것과도 안 맞아** 사라진다.
        """
        if not isinstance(named, list):
            return ()
        by_name = {store.name.strip(): store.store_id for store in stores if store.name.strip()}
        # "칠곡" 처럼 접미사를 뗀 형태도 받는다 — 점주는 자주 그렇게 말한다.
        for name, store_id in list(by_name.items()):
            stem = name.removesuffix("점").removesuffix("지점")
            if len(stem) >= 2:
                by_name.setdefault(stem, store_id)
        resolved: list[str] = []
        for item in named:
            if not isinstance(item, str):
                continue
            matched = by_name.get(item.strip())
            if matched is not None and matched not in resolved:
                resolved.append(matched)
        return tuple(resolved)

    def _ask(self, question: str, stores: tuple[StoreRef, ...]) -> Mapping[str, Any] | None:
        context = self._context
        # 🔒 **매장 이름을 함께 보낸다.** 없으면 모델이 "칠곡" 이 매장인지 지역인지 모른다.
        #    이름은 테넌트의 것이지 개인정보가 아니다(`internal`).
        catalog = [store.name for store in stores if store.name.strip()][:60]
        # 🔴 **호출마다 갈라져야 한다.** 예약 원장은 `request_id` 로 중복을 판정하므로,
        #    같은 신원으로 두 번 부르면 두 번째가 `model budget request already reserved`
        #    로 막힌다(실측 2026-08-26 — 프로브가 한 스코프로 네 질문을 물어 3건이 막혔다).
        #    질문 해시를 섞으면 **같은 질문의 재시도는 같은 id**(멱등)이면서 다른 질문은
        #    갈린다 — 난수를 쓰면 재시도가 두 번째 예약이 된다.
        digest = hashlib.sha256(question.encode("utf-8")).hexdigest()[:12]
        request_id = f"asst:{context.identity.run_id}:{digest}"
        # 🔴 **이것이 없으면 게이트웨이가 전 호출을 막는다** — *"PrivacyDecision missing;
        #    provider call blocked"*(실측 2026-08-26). fail-closed 가 옳은 동작이라 증상은
        #    조용하다: 대역이 받아 규칙으로 답하므로 **화면은 멀쩡하고 모델만 안 돈다.**
        #    그래서 아래 `test_..._carries_a_privacy_decision` 이 부재를 단언한다.
        privacy = PrivacyDecision(
            decision_id=f"pd:{request_id}",
            request_id=request_id,
            purpose="assistant_query",
            data_class="internal",
            # 🔒 매장 **이름과 질문 문장**만 나간다. 개인 식별자·임금·연락처는 이 경로에
            #    실리지 않는다(조회 결과는 모델을 거치지 않는다 — 분류만 맡긴다).
            allowed_provider_transfer=True,
            redaction_profile=_REDACTION_PROFILE,
            trace_policy="redacted_trace",
            legal_basis="legitimate_interest",
            consent_refs=(),
            policy_version=context.policy.policy_version,
            # 내부 운영 데이터 등급. vision 경로와 같은 표를 쓴다.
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
                        "content": f"매장 목록: {', '.join(catalog)}\n질문: {question}",
                    },
                ]
            },
            # 🔒 분류는 창의적일 이유가 없다. 같은 질문이 같은 분류를 받아야 점주가
            #    두 번 물었을 때 다른 화면을 보지 않는다.
            temperature=0.0,
            privacy_decision=privacy,
        )
        try:
            result = context.gateway.classify(request, context.policy, context.budget)
        except Exception:  # noqa: BLE001 — 표면이 죽는 것보다 규칙으로 답하는 편이 낫다.
            _log.warning("assistant classifier call failed; falling back", exc_info=True)
            return None
        if result.decision is ModelDecision.BLOCK or not result.output_ref:
            _log.info("assistant classifier blocked or empty: %s", result.reason)
            return None
        try:
            decoded = json.loads(_strip_fence(result.output_ref))
        except (ValueError, TypeError):
            _log.warning("assistant classifier returned non-JSON")
            return None
        return decoded if isinstance(decoded, dict) else None


def _strip_fence(text: str) -> str:
    """```json 울타리를 벗긴다.

    ⚠️ 구조화 출력을 쓰지 않는 경로라 모델이 울타리를 붙일 수 있다. 붙은 채로 파싱하면
       `JSONDecodeError` 가 나고, 그러면 **모델이 옳게 답했는데 규칙으로 되돌아간다** —
       증상이 *"분류가 나쁘다"* 로 보여 프롬프트를 고치러 가게 된다.
    """
    stripped = text.strip()
    if not stripped.startswith("```"):
        return stripped
    body = stripped.split("\n", 1)[1] if "\n" in stripped else ""
    return body.rsplit("```", 1)[0].strip()
