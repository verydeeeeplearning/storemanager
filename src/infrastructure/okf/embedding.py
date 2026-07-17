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
from src.domain.services.model_pricing import estimate_cost_krw
from src.domain.services.model_token_estimator import estimate_input_tokens
from src.infrastructure.model.openai_provider import _coerce_usage_counter

# (vector, ModelUsage) — 임베딩 비용 측정 동봉(감사 F-A). 하위호환으로 bare-list 임베더도
# AgeOKFAdapter가 흡수한다(_embed_vec 정규화).
MeasuredEmbedder = Callable[[str], "tuple[list[float], ModelUsage]"]
Embedder = MeasuredEmbedder

DEFAULT_MODEL = "text-embedding-3-small"  # 1536차원 (AgeOKFAdapter.EMBED_DIM과 정합)


def _embedding_usage(response: Any, model: str, *, text: str) -> ModelUsage:
    """embeddings API 응답의 usage를 ModelUsage로(감사 F-A: 死 pricing rate 활성화).

    embeddings는 completion_tokens가 없다 — total_tokens(또는 prompt_tokens)를 input으로 본다.
    usage 부재 시 0(크래시 금지). 비용은 단가표로 산출.
    """
    usage = getattr(response, "usage", None)
    total = None
    if usage is not None:
        for name in ("total_tokens", "prompt_tokens"):
            counter = _coerce_usage_counter(getattr(usage, name, None))
            if counter is not None and counter > 0:
                total = counter
                break
    if total is None:
        estimator_version, total = estimate_input_tokens({"text": text})
        provenance: Literal["measured", "estimated"] = "estimated"
        usage_estimator_version = f"input:{estimator_version}"
    else:
        provenance = "measured"
        usage_estimator_version = "provider-reported"
    return ModelUsage(
        input_tokens=total,
        output_tokens=0,
        model_name=model,
        latency_ms=0,
        estimated_cost_krw=estimate_cost_krw(model, total, 0),
        usage_provenance=provenance,
        usage_estimator_version=usage_estimator_version,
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
        return list(response.data[0].embedding), _embedding_usage(
            response, model, text=text
        )

    return embed


def make_gateway_embedder(
    *,
    gateway: ModelGatewayPort,
    policy: PolicySnapshot,
    budget: TokenBudget,
    identity: RuntimeIdentity,
    logical_call_id: str,
    lease_owner: str | None = None,
    run_version: int | None = None,
    data_class: Literal["public", "internal", "confidential", "restricted"] = "internal",
    allowed_provider_transfer: bool = True,
) -> MeasuredEmbedder:
    """Build an OKF embedder that can only call through ModelGatewayPort.embed.

    ``logical_call_id`` comes from the durable graph node/task. Replaying the same
    logical call therefore reuses its reservation key even after wrapper/process
    recreation, while a later legitimate call in the same run gets a new key.
    """

    if not logical_call_id.strip():
        raise ValueError("logical_call_id must be non-empty")
    embedding_provider = policy.embedding_provider
    embedding_model = policy.embedding_model
    if not embedding_provider or not embedding_model:
        raise ValueError("frozen embedding route is required")

    call_scope = hashlib.sha256(logical_call_id.encode("utf-8")).hexdigest()[:16]
    completed: dict[str, tuple[list[float], ModelUsage]] = {}

    def embed(text: str) -> tuple[list[float], ModelUsage]:
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
        request_id = f"okfemb:{identity.run_id}:{call_scope}:{digest}"
        if cached := completed.get(request_id):
            return list(cached[0]), cached[1]
        row_id = {
            "public": "DCM-000",
            "internal": "DCM-001",
            "confidential": "DCM-005",
            "restricted": "DCM-006",
        }[data_class]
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
            data_classification_row_id=row_id,
            data_classification_policy_ref=policy.data_classification_policy_ref,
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
            provider_allowlist=(embedding_provider,),
            model_policy_version=policy.model_policy_version,
            prompt_ref="okf:embedding:v1",
            privacy_decision=privacy,
            raw_payload={"text": text},
            model_route="embedding",
            lease_owner=lease_owner,
            run_version=run_version,
        )
        result = gateway.embed(request, policy, budget)
        if result.decision == ModelDecision.BLOCK or result.vector is None:
            raise RuntimeError(f"OKF embedding blocked: {result.reason or result.decision}")
        measured = (list(result.vector), result.usage)
        completed[request_id] = measured
        return list(measured[0]), measured[1]

    return embed
