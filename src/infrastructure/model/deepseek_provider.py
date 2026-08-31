"""DeepSeek ChatDeepSeek transport behind the Store OS ModelGateway.

PLAN_44 Phase 4: NVIDIA ChatNVIDIA에서 전환. 계측·추정·transient 분류 계약은 그대로다
(usage 누락과 provider 보고 0을 구분하고, 누락분만 추정으로 메운다).
"""

from __future__ import annotations

import base64
import re
import time
from collections.abc import Mapping
from typing import Any, Literal

from src.domain.interfaces.ports import ModelToolCall, ModelUsage
from src.domain.services.model_pricing import estimate_cost_krw
from src.domain.services.model_token_estimator import (
    estimate_input_tokens,
    estimate_output_tokens,
)
from src.infrastructure.app_env import env_float
from src.infrastructure.model.openai_provider import (
    _coerce_usage_counter,
    _completion_options,
    _to_messages,
    _to_vision_messages,
)

# 🔒 **정식 모델 ID 를 쓴다 — 별칭이 아니다**(사용자 결정 2026-08-19).
#    `deepseek-chat` 은 공급자가 v4 계열로 개편하며 남긴 레거시 별칭이라, 라이브
#    `GET /models` 목록에 **없다**(실측: `deepseek-v4-flash`·`deepseek-v4-pro` 둘뿐).
#    지금은 v4-flash 로 해소되지만 별칭은 공급자가 언제든 걷어낼 수 있고, 무엇보다
#    별칭끼리는 이름이 달라도 같은 실체라 **"다른 모델" 검사를 조용히 통과시킨다**
#    (근거대조 슬롯이 실제로 그렇게 자기검토가 돼 있었다).
DEFAULT_MODEL = "deepseek-v4-flash"
# 🔒 **API 가 스스로 말한 상한이다 — 우리가 고른 숫자가 아니다**(실측 2026-08-19).
#    `max_tokens=500_000` 을 보내면 DeepSeek 이 이렇게 거절한다:
#        "Invalid max_tokens value, the valid range of max_tokens is [1, 393216]"
#    예전 값 16,384 는 그 **4%** 였고 근거 없이 우리가 조인 것이었다. 이 자름은 특히
#    나쁘다 — 잘린 응답은 오류가 아니라 **짧은 정답처럼 보인다**. 상한을 API 가 말한
#    값에 맞추면 자르는 주체가 우리에서 API 로 돌아간다.
DEFAULT_MAX_COMPLETION_TOKENS = 393_216
# 🔴 **이미지 블록을 받는 유일한 DeepSeek 모델**(실측 2026-08-31, 사용자 제안으로 확인).
#      GET /models  ->  deepseek-v4-flash · deepseek-v4-pro · deepseek-v4-flash-vision-exp
#      이미지 블록:  앞의 둘은 **HTTP 400 `This model does not support image`**
#                   이것은 200 — 96x96 검은 사각형을 `사각형` 이라 답했다.
#   ⚠️ `-exp` 는 실험 딱지다. 걷어내지면 400 이 나는데 증상은 *"사진 판정이 안 된다"* 로
#      보인다 — `test/e2e/test_deepseek_vision_live.py` 가 라이브 목록을 직접 찍어 그것을
#      *"모델이 은퇴했다"* 로 말해 준다.
DEFAULT_VISION_MODEL = "deepseek-v4-flash-vision-exp"
_TRANSIENT_STATUS = re.compile(r"^\[(?:429|5\d\d)\]")


class DeepSeekTransientError(ConnectionError):
    """Retryable DeepSeek transport or HTTP failure."""


def _counter(values: Mapping[str, Any], *names: str) -> int | None:
    for name in names:
        if name in values:
            counter = _coerce_usage_counter(values[name])
            if counter is not None:
                return counter
    return None


def _usage_from_response(
    response: Any,
    model: str,
    latency_ms: int,
    payload: Mapping[str, Any],
    text: str,
) -> ModelUsage:
    usage = getattr(response, "usage_metadata", None)
    if not isinstance(usage, Mapping):
        usage = {}
    metadata = getattr(response, "response_metadata", None)
    token_usage = metadata.get("token_usage", {}) if isinstance(metadata, Mapping) else {}
    if not isinstance(token_usage, Mapping):
        token_usage = {}

    input_tokens = _counter(usage, "input_tokens")
    output_tokens = _counter(usage, "output_tokens")
    if input_tokens is None:
        input_tokens = _counter(token_usage, "prompt_tokens", "input_tokens")
    if output_tokens is None:
        output_tokens = _counter(token_usage, "completion_tokens", "output_tokens")

    # Missing counters are different from provider-reported zero.  A zero input
    # count cannot describe this non-empty model request, while a zero output
    # count is measured only when the response is actually empty.  Missing output
    # still stays estimated for an empty response so settlement keeps the
    # pre-egress output/cost reservation.
    estimator_versions: list[str] = []
    if input_tokens in (None, 0):
        input_estimator, input_tokens = estimate_input_tokens(payload)
        estimator_versions.append(f"input:{input_estimator}")
    if output_tokens is None or (output_tokens == 0 and text):
        output_estimator, output_tokens = estimate_output_tokens(text)
        estimator_versions.append(f"output:{output_estimator}")
    assert input_tokens is not None and output_tokens is not None
    provenance: Literal["measured", "estimated"] = "estimated" if estimator_versions else "measured"
    return ModelUsage(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        model_name=model,
        latency_ms=latency_ms,
        estimated_cost_krw=estimate_cost_krw(model, input_tokens, output_tokens),
        usage_provenance=provenance,
        usage_estimator_version=(
            ",".join(estimator_versions) if estimator_versions else "provider-reported"
        ),
    )


def _invoke_options(payload: Mapping[str, Any], max_completion_tokens: int) -> dict[str, Any]:
    options = _completion_options(payload)
    requested_cap = payload.get("_model_max_tokens")
    options.pop("max_completion_tokens", None)
    if isinstance(requested_cap, int) and requested_cap > 0:
        # DeepSeek는 OpenAI 호환 API라 호출 페이로드가 ``max_tokens``다. 생성자 alias와
        # 호출 인자를 동시에 보내면 엄격한 엔드포인트가 거부할 수 있어 하나만 남긴다.
        options["max_tokens"] = min(requested_cap, max_completion_tokens)
    return options


def _text(response: Any) -> str:
    content = getattr(response, "content", "")
    if isinstance(content, str):
        return content
    return str(getattr(response, "text", ""))


def _tool_schemas(payload: Mapping[str, Any]) -> list[Any]:
    """payload에 실린 도구 스키마. 게이트웨이가 redaction 뒤·admission 앞에 넣는다.

    ⚠️ 여기 오는 것은 **이름이 아니라 스키마**여야 한다. 이름만 오면 모델이 도구 호출을
    만들 근거가 없고, ReAct 루프는 "도구를 안 부르겠다"로 읽고 수렴하지 못한다
    (PLAN_46 F-11 — 실제로 그 상태였다).
    """
    tools = payload.get("tools")
    if not isinstance(tools, (list, tuple)) or not tools:
        return []
    return list(tools)


def _tool_calls(response: Any) -> tuple[ModelToolCall, ...]:
    """모델이 요청한 도구 호출을 게이트웨이 채널 형태로 옮긴다.

    🔒 **여기서 검증하거나 걸러내지 않는다.** 계약 위반은 게이트웨이
    `_validated_tool_calls`가 **차단**해야 하고, provider가 조용히 버리면 차단이 아니라
    무음 손실이 된다 — 에이전트는 "모델이 아무 말도 안 했다"로 오해한다.
    """
    raw = getattr(response, "tool_calls", None)
    if not isinstance(raw, (list, tuple)):
        return ()
    calls: list[ModelToolCall] = []
    for call in raw:
        if isinstance(call, Mapping):
            name, args, call_id = call.get("name"), call.get("args"), call.get("id")
        else:
            name, args, call_id = (
                getattr(call, "name", None),
                getattr(call, "args", None),
                getattr(call, "id", None),
            )
        calls.append(
            ModelToolCall(
                name=name if isinstance(name, str) else "",
                arguments=args if isinstance(args, Mapping) else {},
                call_id=call_id if isinstance(call_id, str) else "",
            )
        )
    return tuple(calls)


def _is_transient(exc: Exception) -> bool:
    if isinstance(exc, (TimeoutError, ConnectionError)):
        return True
    if exc.__class__.__module__.startswith("requests") and exc.__class__.__name__ in {
        "Timeout",
        "ConnectTimeout",
        "ReadTimeout",
        "ConnectionError",
    }:
        return True
    return _TRANSIENT_STATUS.match(str(exc)) is not None


def make_deepseek_provider(
    *,
    api_key: str,
    model: str = DEFAULT_MODEL,
    temperature: float = 1.0,
    top_p: float = 1.0,
    max_completion_tokens: int = DEFAULT_MAX_COMPLETION_TOKENS,
    timeout_s: float | None = None,
    client: Any = None,
):
    """Build a lazy, synchronous ModelGateway provider using ChatDeepSeek.

    NVIDIA 경로에 있던 ``seed`` 인자는 넘기지 않는다. ``ChatDeepSeek`` 생성자에 그런 파라미터가
    없고, DeepSeek는 temperature=0에서도 재현을 보장하지 않는다고 명시한다. 없는 결정성을
    시그니처로 약속하지 않는다 — 재현이 필요한 경로(golden eval·replay)는 provider가 아니라
    저장된 결과에 결속해야 한다.
    """

    state: dict[str, Any] = {"client": client}

    def provider(
        payload: Mapping[str, Any],
    ) -> tuple[str, ModelUsage] | tuple[str, ModelUsage, tuple[ModelToolCall, ...]]:
        if state["client"] is None:
            from langchain_deepseek import ChatDeepSeek
            from pydantic import SecretStr

            state["client"] = ChatDeepSeek(
                model=model,
                # 키는 SecretStr로만 넘긴다 — repr·로그·trace에 평문이 새지 않는다.
                api_key=SecretStr(api_key) if api_key else None,
                temperature=temperature,
                top_p=top_p,
                max_tokens=max_completion_tokens,
                timeout=(
                    float(timeout_s)
                    if timeout_s is not None
                    else env_float("DEEPSEEK_TIMEOUT_S", 120)
                ),
            )
        # 🚨 도구가 있으면 **바인딩된 client**로 호출한다. 바인딩 없이 부르면 모델은
        # 도구의 존재를 모르고, ReAct 루프는 영원히 도구 호출을 기다린다(F-11).
        schemas = _tool_schemas(payload)
        client = state["client"].bind_tools(schemas) if schemas else state["client"]

        started = time.monotonic()
        try:
            response = client.invoke(
                _to_messages(payload), **_invoke_options(payload, max_completion_tokens)
            )
        except Exception as exc:
            if _is_transient(exc):
                raise DeepSeekTransientError(str(exc)) from exc
            raise
        latency_ms = int((time.monotonic() - started) * 1000)
        text = _text(response)
        usage = _usage_from_response(response, model, latency_ms, payload, text)
        if not schemas:
            # 도구를 걸지 않은 호출은 기존 2-튜플 그대로. ReAct가 아닌 경로(단발 판정·
            # 근거 대조)를 3-튜플로 강제할 이유가 없다.
            return text, usage
        return text, usage, _tool_calls(response)

    return provider


def _sanitized_image_payload(payload: Mapping[str, Any], sanitizer: Any) -> Mapping[str, Any]:
    """🔒 provider 로 나가기 **전에** 이미지 바이트를 정화한다 (EXIF/GPS · decode-bomb).

    🔴 직원 사진은 PII 다(`VisionDriver` 가 `pii_categories=("staff_photo",)` 로 선언한다).
    EXIF 에는 촬영 위치와 시각이 들어 있고, 그것은 판정에 필요 없는데 **국외로 나간다.**
    OKF 인입 vision 은 이미 이 정화를 하고 있었다(`okf/vision_gateway.py:156-162`) —
    같은 바이트가 다른 문으로 나갈 때만 안 하는 상태를 만들지 않는다.
    """
    if sanitizer is None:
        return payload
    img = payload.get("image_data")
    if not isinstance(img, str) or not img or img == "[REDACTED]":
        return payload
    clean = sanitizer.sanitize(base64.b64decode(img))
    return {**payload, "image_data": base64.b64encode(clean.data).decode("ascii")}


def make_deepseek_vision_provider(
    *,
    api_key: str,
    model: str = DEFAULT_VISION_MODEL,
    temperature: float = 1.0,
    top_p: float = 1.0,
    max_completion_tokens: int = DEFAULT_MAX_COMPLETION_TOKENS,
    timeout_s: float | None = None,
    image_sanitizer: Any = None,
    client: Any = None,
):
    """이미지를 **실어 보내는** DeepSeek provider.

    🔴 텍스트 provider 와 갈라지는 것은 변환기 한 줄이다 — `_to_messages` 는 `prompt`·
    `text`·`input` 만 읽어 `image_data` 를 **예외 없이 버린다.** 그 상태로 사진 판정을
    보내면 오류가 아니라 **본 적 없는 것에 대한 자신 있는 답**이 온다
    ([[capability-mismatch-answers-confidently]]).

    ⚠️ **`image_sanitizer` 를 안 넘기면 정화가 없다.** 그래서 조립은 `build_vision_gateway`
    가 소유하고 거기서 `PillowImageSanitizer` 를 **기본으로** 건다 — 여기 기본값을 두면
    `src/infrastructure/model/` 이 okf 를 알게 된다([[hard-fail-default-needs-a-supplier]]).

    🔒 **도구를 걸지 않는다.** 사진 판정은 단발이고, 도구 채널을 함께 열면 어떤 경로가
    무엇을 했는지가 흐려진다. 필요해지면 그때 계약을 넓힌다 — 지금 지어내지 않는다.
    """

    state: dict[str, Any] = {"client": client}

    def provider(payload: Mapping[str, Any]) -> tuple[str, ModelUsage]:
        if state["client"] is None:
            from langchain_deepseek import ChatDeepSeek
            from pydantic import SecretStr

            state["client"] = ChatDeepSeek(
                model=model,
                api_key=SecretStr(api_key) if api_key else None,
                temperature=temperature,
                top_p=top_p,
                max_tokens=max_completion_tokens,
                timeout=(
                    float(timeout_s)
                    if timeout_s is not None
                    else env_float("DEEPSEEK_TIMEOUT_S", 120)
                ),
            )
        clean = _sanitized_image_payload(payload, image_sanitizer)
        started = time.monotonic()
        try:
            response = state["client"].invoke(
                _to_vision_messages(clean),
                **_invoke_options(clean, max_completion_tokens),
            )
        except Exception as exc:
            if _is_transient(exc):
                raise DeepSeekTransientError(str(exc)) from exc
            raise
        latency_ms = int((time.monotonic() - started) * 1000)
        text = _text(response)
        return text, _usage_from_response(response, model, latency_ms, payload, text)

    return provider
