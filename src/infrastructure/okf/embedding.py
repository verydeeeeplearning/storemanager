"""OKF 임베딩 provider — OpenAI (PLAN_32 · TRAJECTORY C3).

concept/query 텍스트를 임베딩 벡터로. 운영 1차는 OpenAI text-embedding-3-small(1536차원).
lazy import·시크릿 env 전용. 모델/차원(D3/D12) 운영 확정은 PLAN_32 §0.4 사람 결정.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable
from typing import Any, Literal

from src.domain.interfaces.ports import (
    ModelDecision,
    ModelGatewayPort,
    ModelRequest,
    ModelUsage,
    PolicySnapshot,
    PrivacyDecision,
    RuntimeIdentity,
    TokenBudget,
)
from src.infrastructure.model.pricing import estimate_cost_krw

# (vector, ModelUsage) — 임베딩 비용 측정 동봉(감사 F-A). 하위호환으로 bare-list 임베더도
# AgeOKFAdapter가 흡수한다(_embed_vec 정규화).
MeasuredEmbedder = Callable[[str], "tuple[list[float], ModelUsage]"]
Embedder = MeasuredEmbedder

DEFAULT_MODEL = "text-embedding-3-small"  # 1536차원 (AgeOKFAdapter.EMBED_DIM과 정합)


def _embedding_usage(response: Any, model: str) -> ModelUsage:
    """embeddings API 응답의 usage를 ModelUsage로(감사 F-A: 死 pricing rate 활성화).

    embeddings는 completion_tokens가 없다 — total_tokens(또는 prompt_tokens)를 input으로 본다.
    usage 부재 시 0(크래시 금지). 비용은 단가표로 산출.
    """
    usage = getattr(response, "usage", None)
    total = int(
        getattr(usage, "total_tokens", 0) or getattr(usage, "prompt_tokens", 0) or 0
    )
    return ModelUsage(
        input_tokens=total,
        output_tokens=0,
        model_name=model,
        latency_ms=0,
        estimated_cost_krw=estimate_cost_krw(model, total, 0),
    )


def make_openai_embedder(
    *, api_key: str, model: str = DEFAULT_MODEL, client: Any | None = None
) -> MeasuredEmbedder:
    """OpenAI 임베딩 콜러블 반환 — (vector, ModelUsage). client 주입 가능(테스트). 시크릿 env 전용.

    감사 F-F: timeout 명시(기본 30초·max_retries 2) — AgeOKFAdapter.search가 쿼리마다 동기
    호출하므로 hang이 tick/pgvector 쿼리를 블로킹하지 않게 한다. env로 운영 조정.
    감사 F-A: resp.usage를 측정해 search-time 임베딩 비용을 관측 가능하게 한다.
    """

    def embed(text: str) -> tuple[list[float], ModelUsage]:
        _client = client
        if _client is None:
            from openai import OpenAI

            _client = OpenAI(
                api_key=api_key,
                timeout=float(os.environ.get("OPENAI_TIMEOUT_S", "30")),
                max_retries=int(os.environ.get("OPENAI_MAX_RETRIES", "2")),
            )
        response = _client.embeddings.create(model=model, input=text)
        return list(response.data[0].embedding), _embedding_usage(response, model)

    return embed


def make_gateway_embedder(
    *,
    gateway: ModelGatewayPort,
    policy: PolicySnapshot,
    budget: TokenBudget,
    identity: RuntimeIdentity,
    data_class: Literal["public", "internal", "confidential", "restricted"] = "internal",
    allowed_provider_transfer: bool = True,
) -> MeasuredEmbedder:
    """Build an OKF embedder that can only call through ModelGatewayPort.embed."""

    def embed(text: str) -> tuple[list[float], ModelUsage]:
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
        request_id = f"okfemb:{identity.run_id}:{digest}"
        privacy = PrivacyDecision(
            decision_id=f"pd:{request_id}",
            request_id=request_id,
            purpose="okf_ingest",
            data_class=data_class,
            allowed_provider_transfer=allowed_provider_transfer,
            redaction_profile="okf_embedding",
            trace_policy="metrics_only",
            legal_basis="contract",
            consent_refs=(),
            policy_version=policy.policy_version,
        )
        request = ModelRequest(
            request_id=request_id,
            identity=identity,
            purpose="okf_ingest",
            data_class=data_class,
            pii_categories=(),
            consent_refs=(),
            legal_basis="contract",
            redaction_profile="okf_embedding",
            trace_policy="metrics_only",
            eval_sampling_policy="none",
            retention_class="short",
            provider_allowlist=policy.provider_allowlist,
            model_policy_version=policy.model_policy_version,
            prompt_ref="okf:embedding:v1",
            privacy_decision=privacy,
            raw_payload={"text": text},
        )
        result = gateway.embed(request, policy, budget)
        if result.decision == ModelDecision.BLOCK or result.vector is None:
            raise RuntimeError(f"OKF embedding blocked: {result.reason or result.decision}")
        return list(result.vector), result.usage

    return embed
