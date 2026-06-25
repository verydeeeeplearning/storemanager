"""OKF 임베딩 provider — OpenAI (PLAN_32 · TRAJECTORY C3).

concept/query 텍스트를 임베딩 벡터로. 운영 1차는 OpenAI text-embedding-3-small(1536차원).
lazy import·시크릿 env 전용. 모델/차원(D3/D12) 운영 확정은 PLAN_32 §0.4 사람 결정.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

Embedder = Callable[[str], list[float]]

DEFAULT_MODEL = "text-embedding-3-small"  # 1536차원 (AgeOKFAdapter.EMBED_DIM과 정합)


def make_openai_embedder(
    *, api_key: str, model: str = DEFAULT_MODEL, client: Any | None = None
) -> Embedder:
    """OpenAI 임베딩 콜러블 반환. client 주입 가능(테스트). 시크릿은 env로만 전달된다."""

    def embed(text: str) -> list[float]:
        _client = client
        if _client is None:
            from openai import OpenAI

            _client = OpenAI(api_key=api_key)
        response = _client.embeddings.create(model=model, input=text)
        return list(response.data[0].embedding)

    return embed
