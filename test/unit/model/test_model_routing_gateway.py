from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.domain.interfaces.ports import ModelDecision, ModelResult, TokenBudget
from src.infrastructure.model.routing_gateway import FrozenModelGatewayRouter
from test.builders import make_identity, make_model_request, make_policy


def _budget() -> TokenBudget:
    return TokenBudget(max_input_tokens=100, max_output_tokens=100, max_cost_krw=100)


@dataclass
class _Gateway:
    name: str

    def complete(self, request: Any, policy: Any, budget: Any) -> ModelResult:
        return ModelResult(request.request_id, ModelDecision.EXECUTE, self.name)

    classify = complete

    def embed(self, request: Any, policy: Any, budget: Any) -> Any:
        raise AssertionError("text gateway must not own embedding routing")


def test_routes_each_frozen_model_to_one_cached_gateway() -> None:
    built: list[str] = []

    def factory(model: str) -> _Gateway:
        built.append(model)
        return _Gateway(model)

    embedding = _Gateway("embedding")
    router = FrozenModelGatewayRouter(
        frozenset({"model-a", "model-b"}), factory, embedding
    )
    policy = make_policy(allowed_models=("model-b",))
    request = make_model_request(identity=make_identity(model_name="model-b"))
    budget = _budget()

    assert router.complete(request, policy, budget).output_ref == "model-b"
    assert router.classify(request, policy, budget).output_ref == "model-b"
    assert built == ["model-b"]


def test_blocks_model_not_preloaded_by_deployment() -> None:
    router = FrozenModelGatewayRouter(
        frozenset({"model-a"}), lambda model: _Gateway(model), _Gateway("embedding")
    )
    request = make_model_request(identity=make_identity(model_name="model-b"))

    result = router.complete(
        request,
        make_policy(allowed_models=("model-b",)),
        _budget(),
    )

    assert result.decision is ModelDecision.BLOCK
    assert "NVIDIA_ALLOWED_MODELS" in (result.reason or "")


def test_embedding_uses_separate_gateway() -> None:
    calls: list[str] = []

    class _Embedding(_Gateway):
        def embed(self, request: Any, policy: Any, budget: Any) -> str:
            calls.append(request.request_id)
            return "embedded"

    router = FrozenModelGatewayRouter(
        frozenset(), lambda model: _Gateway(model), _Embedding("embedding")
    )
    request = make_model_request(
        identity=make_identity(model_name="text-embedding-3-small")
    )

    assert router.embed(request, make_policy(), _budget()) == "embedded"
    assert calls == [request.request_id]
