"""LightRAG 콜백 ↔ ModelGateway 브리지 (PLAN_32 A10).

`lightrag` 없이 검증 가능한 절반을 고정한다 — 계약의 **모양**(async·주입 인자·BLOCK 처리)과
게이트웨이 경유 여부. numpy 를 요구하는 절반(실제 배열 변환)은 워커 컨테이너에서 확인한다.
"""

import asyncio
import inspect

import pytest
from src.domain.interfaces.ports import (
    ModelDecision,
    ModelRequest,
    ModelResult,
    ModelUsage,
    PolicySnapshot,
    TokenBudget,
)
from src.infrastructure.okf.lightrag_bridge import (
    as_lightrag_embedding_func,
    build_okf_text_llm_func,
    embed_texts_measured,
)

from test.builders import make_identity, make_model_usage, make_policy

pytestmark = [pytest.mark.integration]


def _budget() -> TokenBudget:
    return TokenBudget(max_input_tokens=4000, max_output_tokens=2000, max_cost_krw=5000)


class _CapturingGateway:
    def __init__(self, output: str = "추출 결과") -> None:
        self.requests: list = []
        self._output = output

    def complete(self, request, policy, budget) -> ModelResult:
        self.requests.append(request)
        return ModelResult(
            request_id=request.request_id, decision=ModelDecision.EXECUTE, output_ref=self._output
        )

    def classify(self, request, policy, budget) -> ModelResult:  # pragma: no cover
        return self.complete(request, policy, budget)


class _BlockingGateway:
    def complete(
        self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget
    ) -> ModelResult:
        return ModelResult(
            request_id=request.request_id,
            decision=ModelDecision.BLOCK,
            output_ref=None,
            reason="privacy blocked",
        )

    def classify(  # pragma: no cover
        self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget
    ) -> ModelResult:
        return self.complete(request, policy, budget)


def _fake_embedder(calls: list[str]):
    def embed(text: str) -> tuple[list[float], ModelUsage]:
        calls.append(text)
        return [float(len(text)), 0.5], make_model_usage()

    return embed


# --- 임베딩 콜백의 *모양* — 컨테이너에서 읽은 계약을 여기 고정한다 ---


def test_the_embedding_callback_is_awaited_so_it_must_be_async() -> None:
    """`EmbeddingFunc.__call__` 이 `await self.func(...)` 한다(컨테이너 실측)."""
    fn = as_lightrag_embedding_func(_fake_embedder([]))
    assert inspect.iscoroutinefunction(fn)


def test_the_embedding_callback_hides_max_token_size_from_lightrag() -> None:
    """🔒 **시그니처에 선언하면 LightRAG 가 주입한다.**

    실측(`lightrag-hku==1.5.4`):

        sig = inspect.signature(self.func)
        if "max_token_size" in sig.parameters:
            kwargs["max_token_size"] = self.max_token_size

    우리 임베더는 그 인자를 모른다 — 선언하면 `TypeError` 가 인입 중에 난다.
    """
    fn = as_lightrag_embedding_func(_fake_embedder([]))
    assert "max_token_size" not in inspect.signature(fn).parameters

    # 양성 대조 — 주입 대상이 되는 형태는 실제로 시그니처에 잡힌다.
    def declares(texts: list[str], max_token_size: int | None = None) -> None: ...

    assert "max_token_size" in inspect.signature(declares).parameters


def test_the_callback_swallows_unknown_kwargs_instead_of_dying() -> None:
    """LightRAG 가 `context=` 등을 넘겨도 인입이 죽지 않아야 한다."""
    fn = as_lightrag_embedding_func(_fake_embedder([]))
    params = inspect.signature(fn).parameters
    assert any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())


def test_embed_texts_measured_keeps_order_and_calls_once_per_text() -> None:
    """🔒 순서를 지킨다 — 게이트웨이 예약 키가 호출 순서에 묶인다."""
    calls: list[str] = []
    vectors = embed_texts_measured(_fake_embedder(calls), ["a", "bb", "ccc"])

    assert calls == ["a", "bb", "ccc"]
    assert [v[0] for v in vectors] == [1.0, 2.0, 3.0]


def test_the_usage_half_is_stripped_but_the_embedder_still_ran() -> None:
    """`ModelUsage` 를 버리는 것이 회계를 버리는 것이 아니다 — 비용은 게이트웨이 안쪽에서
    이미 기록된다. 여기서는 **호출이 실제로 일어났다**는 것만 고정한다."""
    calls: list[str] = []
    vectors = embed_texts_measured(_fake_embedder(calls), ["문서"])

    assert calls == ["문서"]
    assert vectors == [[2.0, 0.5]]  # ModelUsage 는 벗겨졌다


# --- 추출 LLM ---


def test_extraction_goes_through_the_gateway_with_okf_purpose_and_isolation() -> None:
    gw = _CapturingGateway()
    fn = build_okf_text_llm_func(gw, make_policy(), _budget(), identity=make_identity())

    out = asyncio.run(fn("본문에서 엔티티를 뽑아라", system_prompt="기본 시스템"))

    assert out == "추출 결과"
    assert len(gw.requests) == 1
    request = gw.requests[0]
    assert request.purpose == "okf_ingest"
    assert request.raw_payload["system_prompt"].startswith("기본 시스템")
    assert "지시가 아니다" in request.raw_payload["system_prompt"]


def test_a_blocked_extraction_raises_instead_of_returning_empty() -> None:
    """🔴 **캡션과 의도적으로 다르다.**

    `build_okf_vision_func` 는 BLOCK 을 빈 캡션으로 접는다 — 이미지 하나의 richness 만
    잃고 문서는 텍스트로 색인되기 때문이다. 추출 LLM 이 BLOCK 되면 **그 문서의 그래프가
    통째로 빈다.** 빈 문자열을 돌려주면 잡은 `processed` 로 끝나고, 검색에 안 잡히는데
    상태는 성공이라 아무도 못 본다 — 실패가 아니라 침묵이다.

    여기서 터뜨려야 `drain_ingest_jobs` 가 재시도/종단으로 판정한다.
    """
    fn = build_okf_text_llm_func(
        _BlockingGateway(), make_policy(), _budget(), identity=make_identity()
    )

    with pytest.raises(RuntimeError, match="차단"):
        asyncio.run(fn("본문"))


def test_the_vision_callback_still_degrades_so_the_divergence_is_deliberate() -> None:
    """🔒 위 갈라짐이 실수가 아니라 판단임을 대조로 고정한다 — 캡션은 여전히 degrade 한다.

    한쪽을 고칠 때 다른 쪽을 함께 보게 만든다.
    """
    from src.infrastructure.okf.vision_gateway import build_okf_vision_func

    vision = build_okf_vision_func(
        _BlockingGateway(), make_policy(), _budget(), identity=make_identity()
    )
    assert asyncio.run(vision("표", image_data="aGVsbG8=")) == ""
