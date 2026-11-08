"""도너 `resolve_chat_model`을 Store OS `ModelGatewayPort` 뒤로 돌리는 접합부.

PLAN: PLAN_45 Phase 2.2 · PLAN_27 ModelGateway 계약

**왜 그대로 못 붙이나.** 도너는 `init_chat_model(model_string)`을 **직접** 호출했다
(`external/models.py`, 2026-10-07 PLAN_70 B6c 에서 지움). 그 경로에는 privacy 판정도,
redaction도, 토큰 예산도, 감사도 없다.
Store OS는 *모든* LLM 호출이 `ModelGatewayPort` 하나를 지나야 한다 —
"모든 LLM/Vision 호출의 단일 경계: privacy, routing, budget, trace/eval".

도너의 접합점이 **단 하나**(`resolve_chat_model`)라는 게 다행이다. 그 자리에 이 팩토리를
꽂으면 도너 코드는 그대로 두고 모든 모델콜이 게이트웨이를 지난다.

**🚨 `token_budget` 미바인딩은 fail-closed**. 예산 한도를 읽는 쪽은 미설정(0/None)을
"무제한"으로 해석하던 규칙이었다(그 도메인 함수 `evaluate_budget`은 호출처가 없어 2026-10-07
PLAN_70 에서 지웠다). 삭제된 `capability_tick`이 그 앞에서 fail-closed 하던 전제를
여기서 되살린다 — 없으면 예산 없는 run이 무제한 지출로 통과한다.

**🔍 `PrivacyDecision`은 반드시 실어야 한다.** 실 `StaticModelGateway`는 이것이 없으면
`"PrivacyDecision missing; provider call blocked"`로 **전 호출을 차단**한다(2026-08-14 실측).
fake gateway만 통과하는 접합은 접합이 아니다 — 실 게이트웨이에 붙여 확인했다.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import ConfigDict

from src.domain.errors import BudgetExhausted, DomainError, InvalidValue
from src.domain.interfaces.ports import ModelRequest, PrivacyDecision, RunContext
from src.domain.value_objects.model import ModelPurpose
from src.infrastructure.model.monthly_budget import MONTHLY_BUDGET_EXHAUSTED_REASON


class ModelCallBlocked(DomainError):
    """게이트웨이가 모델 호출을 차단했다 — 빈 응답으로 위장하지 않는다.

    `BaseChatModel` 계약에는 '차단' 반환값이 없다. 빈 메시지를 돌려주면 ReAct 루프가
    "모델이 할 말이 없다"로 읽고 조용히 종료한다 — 차단이 성공처럼 보인다.
    """


@dataclass(frozen=True)
class GatewayBoundModelFactory:
    """`ModelFactory` 자리 — 문자열을 받아 **게이트웨이 경유** 호출자를 돌려준다.

    도너 `resolve_chat_model: Callable[[str], BaseChatModel]`을 대체한다.
    LangChain `BaseChatModel`을 상속하지 않고 **최소 호출 표면**만 제공한다 —
    도너가 쓰는 것은 결국 "프롬프트를 주면 텍스트가 온다"이고, 상속은 게이트웨이가
    보장해야 할 것을 프레임워크 훅으로 흘릴 위험만 만든다.
    """

    ctx: RunContext
    gateway: Any
    purpose: ModelPurpose = "store_monitor"
    data_class: str = "internal"
    model_route: str = "identity"
    data_classification_row_id: str | None = None
    trace_policy: Literal["metrics_only", "redacted_trace", "debug_trace", "eval_trace"] = (
        "redacted_trace"
    )
    pii_categories: tuple[str, ...] = ()
    legal_basis: str = "legitimate_interest"
    allowed_provider_transfer: bool = True
    """어느 frozen 슬롯이 이 호출을 소유하는가. 근거 대조는 `"review"` — 판정 모델과
    다른 모델이어야 하고, 그 동일성 거부는 게이트웨이가 한다(PLAN_46 Phase 3)."""

    def __post_init__(self) -> None:
        # 🚨 예산이 없으면 만들지 않는다 — 생성 시점에 막아야 호출 시점에 새지 않는다.
        if self.ctx.control.token_budget is None:
            raise InvalidValue(
                "model factory requires a bound token_budget — "
                "예산 미설정 run은 모델을 호출할 수 없다(무제한 지출 차단)"
            )

    def __call__(self, model_string: str) -> GatewayBoundModel:
        if not isinstance(model_string, str) or not model_string.strip():
            raise InvalidValue("model_string must be a non-empty string")
        return GatewayBoundModel(factory=self, model_string=model_string)


class GatewayBoundModel(BaseChatModel):
    """한 모델 슬롯 — 호출은 전부 `ModelGatewayPort.complete`로 간다.

    **왜 진짜 `BaseChatModel`인가.** 처음엔 "최소 호출 표면"(`invoke(prompt)`)만 뒀다.
    unit 13건과 실 `StaticModelGateway`를 모두 통과했지만, 실제 소비자에게 넘기는 순간
    깨졌다(실측 2026-08-14):

        build_patrol_agent(container, model=<GatewayBoundModel>)
          -> AttributeError: 'GatewayBoundModel' object has no attribute 'count'

    `create_deep_agent`는 `str`이거나 진짜 `BaseChatModel`을 요구한다. "도너가 쓰는 건
    결국 프롬프트→텍스트"라는 추론이 틀렸다 — ReAct 루프는 도구 바인딩과 도구 호출을
    쓴다. 계약의 반대쪽을 확인하지 않고 최소 표면을 고른 것이 원인이었다.

    🔒 **`bind_tools` 이후에도 모든 호출이 게이트웨이를 지난다.** 바인딩은 payload에
    도구 스키마를 싣기만 하고, 호출 경로를 바꾸지 않는다.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True, protected_namespaces=())

    factory: GatewayBoundModelFactory
    model_string: str
    bound_tools: tuple[Any, ...] = ()

    @property
    def _llm_type(self) -> str:
        return "storeos-gateway"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> GatewayBoundModel:
        """도구 스키마를 payload에 싣는다 — 호출 경로는 그대로 게이트웨이다."""
        del kwargs
        return GatewayBoundModel(
            factory=self.factory, model_string=self.model_string, bound_tools=tuple(tools)
        )

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        del stop, run_manager, kwargs
        result = self._complete(_messages_payload(messages, self.bound_tools))
        decision = getattr(result, "decision", None)
        if str(decision) in {"ModelDecision.BLOCK", "BLOCK"}:
            # 🚨 차단을 빈 메시지로 돌려주면 ReAct 루프가 "모델이 아무 말도 안 했다"로 읽고
            # 조용히 끝낸다. `BaseChatModel` 계약에는 '차단' 반환값이 없으므로 raise가
            # 유일한 fail-closed 표현이다.
            why = getattr(result, "reason", "") or decision
            if why == MONTHLY_BUDGET_EXHAUSTED_REASON:
                raise BudgetExhausted(why)
            raise ModelCallBlocked(f"모델 호출이 게이트웨이에서 차단됐습니다: {why}")
        usage = getattr(result, "usage", None)
        message = AIMessage(
            content=getattr(result, "output_ref", None) or "",
            tool_calls=[
                {
                    "name": call.name,
                    "args": dict(call.arguments),
                    "id": call.call_id,
                    "type": "tool_call",
                }
                for call in getattr(result, "tool_calls", ())
            ],
            usage_metadata=(
                {
                    "input_tokens": usage["input_tokens"],
                    "output_tokens": usage["output_tokens"],
                    "total_tokens": usage["input_tokens"] + usage["output_tokens"],
                }
                if usage
                else None
            ),
        )
        return ChatResult(generations=[ChatGeneration(message=message)])

    def _complete(self, payload: dict[str, Any]) -> Any:
        ctx = self.factory.ctx
        budget = ctx.control.token_budget
        assert budget is not None  # __post_init__이 보장
        request = build_agent_model_request(
            ctx,
            purpose=self.factory.purpose,
            data_class=self.factory.data_class,
            prompt_ref=f"agent-prompt:{self.model_string}",
            raw_payload=payload,
            model_route=self.factory.model_route,
            tool_schemas=_tool_schemas(self.bound_tools),
            data_classification_row_id=self.factory.data_classification_row_id,
            trace_policy=self.factory.trace_policy,
            pii_categories=self.factory.pii_categories,
            legal_basis=self.factory.legal_basis,
            allowed_provider_transfer=self.factory.allowed_provider_transfer,
        )
        return self.factory.gateway.complete(request, ctx.policy, budget)


def build_agent_model_request(
    ctx: RunContext,
    *,
    purpose: ModelPurpose,
    data_class: str,
    prompt_ref: str,
    raw_payload: dict[str, Any] | None = None,
    context_projection: Any | None = None,
    output_schema_ref: str | None = None,
    request_id: str | None = None,
    model_route: str = "identity",
    tool_schemas: tuple[Mapping[str, Any], ...] = (),
    data_classification_row_id: str | None = None,
    trace_policy: Literal[
        "metrics_only", "redacted_trace", "debug_trace", "eval_trace"
    ] = "redacted_trace",
    pii_categories: tuple[str, ...] = (),
    legal_basis: str = "legitimate_interest",
    allowed_provider_transfer: bool = True,
) -> ModelRequest:
    """도너 경로의 `ModelRequest`를 **한 곳에서** 만든다 (PLAN_45 Phase 3.5b에서 추출).

    tick 모델콜과 durable dossier job이 서로 다른 privacy 판정을 실으면, 같은 데이터가
    경로에 따라 다른 등급으로 나간다. 그래서 조립 지점을 하나로 둔다 — 여기를 고치면
    두 경로가 함께 움직인다.

    🔍 `PrivacyDecision`은 반드시 실린다. 실 `StaticModelGateway`는 이것이 없으면
    전 호출을 차단한다(2026-08-14 실측). 판정과 요청이 **같은 값**을 써야 하므로
    redaction/trace/legal_basis를 두 곳에 나눠 적지 않는다.

    `request_id`는 기본이 랜덤이다(tick 모델콜은 매번 다른 호출이다). 다만 **durable job**에
    실릴 요청은 재현 가능해야 한다 — 랜덤이면 같은 입력으로 다시 만들어도 payload_hash가
    달라져 `deep_agent_jobs` 멱등 재생이 "입력이 바뀌었다"로 거부된다(실측 2026-08-15).
    그런 호출자는 case에서 유도한 결정론적 id를 넘긴다.
    """
    request_id = request_id or str(uuid.uuid4())
    privacy = PrivacyDecision(
        decision_id=f"pd:{request_id}",
        request_id=request_id,
        purpose=purpose,
        data_class=data_class,  # type: ignore[arg-type]
        allowed_provider_transfer=allowed_provider_transfer,
        redaction_profile=_REDACTION_PROFILE,
        trace_policy=trace_policy,
        legal_basis=legal_basis,
        consent_refs=(),
        policy_version=ctx.policy.policy_version,
        data_classification_row_id=data_classification_row_id or _DATA_CLASS_ROW[data_class],
        data_classification_policy_ref=ctx.policy.data_classification_policy_ref,
    )
    return ModelRequest(
        request_id=request_id,
        identity=ctx.identity,
        purpose=purpose,
        data_class=data_class,  # type: ignore[arg-type]
        pii_categories=pii_categories,
        consent_refs=(),
        legal_basis=legal_basis,
        redaction_profile=_REDACTION_PROFILE,
        trace_policy=trace_policy,
        eval_sampling_policy="default",
        retention_class="short",
        provider_allowlist=ctx.policy.provider_allowlist,
        model_policy_version=ctx.identity.model_policy_version,
        prompt_ref=prompt_ref,
        privacy_decision=privacy,
        raw_payload=raw_payload or {},
        context_projection=context_projection,
        output_schema_ref=output_schema_ref,
        model_route=model_route,  # type: ignore[arg-type]
        tool_schemas=tool_schemas,
        lease_owner=ctx.lease_owner,
        run_version=ctx.run_version,
    )


_REDACTION_PROFILE = "default"
"""privacy 판정과 요청이 **같은 값**을 써야 한다 — 게이트웨이가 전 필드를 대조한다."""

_DATA_CLASS_ROW = {
    "public": "DCM-000",
    "internal": "DCM-001",
    "confidential": "DCM-005",
    "restricted": "DCM-006",
}


_ROLES = {"human": "user", "ai": "assistant", "system": "system", "tool": "tool"}


def _messages_payload(messages: Sequence[BaseMessage], tools: Sequence[Any]) -> dict[str, Any]:
    """LangChain 메시지를 게이트웨이가 검사할 수 있는 형상으로 옮긴다.

    게이트웨이의 PII 스캐너는 `messages`를 `{"role","content"}` 매핑 리스트로 읽는다.
    이 형상을 벗어나면 스캐너가 내용을 **검사 불가**로 보고 차단한다 — 그래서 형상을
    맞추는 것이 곧 검사 가능성이다.

    ⚠️ **도구는 여기 싣지 않는다.** 이전에는 `[t.name for t in tools]`로 이름만 실었는데,
    그건 모델이 도구 호출을 만들 근거가 못 됐다(PLAN_46 F-11). 도구 스키마는 메시지가
    아니라 호출의 권위 축이므로 `ModelRequest.tool_schemas`로 간다(`_tool_schemas`).
    """
    del tools
    return {"messages": [_message_dict(m) for m in messages]}


def _message_dict(message: BaseMessage) -> dict[str, Any]:
    """한 메시지를 payload 형상으로. **도구 대화 필드를 잃지 않는다** (PLAN_46 F-13).

    이전에는 `{"role","content"}`만 실었다. 그래서 툴을 부른 뒤 두 번째 모델 호출에서
    `ChatDeepSeek`이 dict를 ToolMessage로 되돌리지 못하고 죽었다:

        KeyError: 'tool_call_id'   ← 어떤 호출에 대한 답인지 잃었다

    그리고 assistant의 `tool_calls`도 사라져 **결과만 있고 요청이 없는** 대화가 됐다.

    🔒 인자(`arguments`)는 런타임 데이터다. 두 방어가 함께 성립해야 실을 수 있다:
    - redaction: `_redact_value`가 **재귀적**이라 중첩 dict/list까지 내려간다
    - 스캔: `_has_unstructured_message_pii`가 content 밖 필드도 보도록 넓혔다
    둘 중 하나라도 없으면 이 필드는 PII 우회로가 된다.
    """
    role = _ROLES.get(getattr(message, "type", ""), getattr(message, "type", "user"))
    payload: dict[str, Any] = {"role": role, "content": message.content}
    tool_call_id = getattr(message, "tool_call_id", None)
    if role == "tool" and tool_call_id:
        payload["tool_call_id"] = tool_call_id
    calls = getattr(message, "tool_calls", None) or ()
    if role == "assistant" and calls:
        # 🚨 **OpenAI 형상을 여기 쓰지 않는다.** `{"function": {"name": ...}}`의 `name` 키가
        # 게이트웨이의 person-identity 가드(`alias in {"name","full_name","이름","성명"}`)에
        # 그대로 걸려 **정상 도구 호출이 전부 차단**된다(실측 2026-08-15).
        # 값이 아니라 **키 이름** 충돌이다.
        #
        # 그래서 payload는 우리 형상으로 두고, OpenAI 변환은 **전송 경계**
        # (`openai_provider._to_messages`)에서 한다. 계층도 그쪽이 맞다 —
        # 게이트웨이가 검사하는 것은 우리 형상이고, wire format은 provider의 관심사다.
        payload["tool_calls"] = [
            {
                "id": call.get("id") or "",
                "tool": call.get("name") or "",
                "arguments": json.dumps(call.get("args") or {}, ensure_ascii=False),
            }
            for call in calls
        ]
    return payload


def _tool_schemas(tools: Sequence[Any]) -> tuple[dict[str, Any], ...]:
    """바인딩된 도구를 provider-중립 스키마로 옮긴다.

    📌 변환은 **생태계 것**을 쓴다(`convert_to_openai_tool`) — AGENTS.md
    §LangChain Ecosystem 우선. 손으로 짜면 LangChain이 도구 스키마 규약을 바꿀 때
    조용히 어긋나고, 그 증상은 "모델이 도구를 안 부른다"라는 진단하기 어려운 형태로 온다.

    🔒 여기 실리는 값은 **코드에서 파생된 것뿐**이다(도구 정의·도메인 스키마).
    런타임 데이터가 들어오면 PII 스캐너(= `messages`만 본다)를 우회하는 구멍이 된다.
    """
    if not tools:
        return ()
    from langchain_core.utils.function_calling import convert_to_openai_tool

    return tuple(convert_to_openai_tool(tool) for tool in tools)
