"""Fail a production rollout unless the pinned text and embedding providers answer."""

from __future__ import annotations

import os

from src.infrastructure.model.deepseek_provider import make_deepseek_provider
from src.infrastructure.okf.embedding import make_openai_embedder


def smoke_model_providers() -> tuple[str, int, int]:
    deepseek_key = os.environ.get("DEEPSEEK_API_KEY", "")
    openai_key = os.environ.get("OPENAI_API_KEY", "")
    model = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat").strip()
    embedding_model = os.environ.get("KP_EMBEDDING_MODEL", "text-embedding-3-small").strip()
    expected_dimension = int(os.environ.get("KP_EMBEDDING_DIM", "1536"))
    if not deepseek_key or not openai_key or not model or not embedding_model:
        raise RuntimeError("production model provider credentials and models are required")

    text, text_usage = make_deepseek_provider(
        api_key=deepseek_key,
        model=model,
        timeout_s=float(os.environ.get("DEEPSEEK_TIMEOUT_S", "30")),
    )(
        {
            "messages": [{"role": "user", "content": "Reply with OK only."}],
            "_model_temperature": 0,
            "_model_top_p": 1,
            "_model_seed": 42,
            "_model_max_tokens": 8,
        }
    )
    vector, embedding_usage = make_openai_embedder(
        api_key=openai_key,
        model=embedding_model,
    )("store-os production provider readiness")
    if not text.strip() or text_usage["model_name"] != model:
        raise RuntimeError("DeepSeek provider returned an invalid response")
    if len(vector) != expected_dimension or embedding_usage["model_name"] != embedding_model:
        raise RuntimeError("embedding provider returned an invalid response")
    return model, text_usage["input_tokens"] + text_usage["output_tokens"], len(vector)


def main() -> int:
    model, tokens, dimension = smoke_model_providers()
    print(f"MODEL_PROVIDER_SMOKE_PASS model={model} tokens={tokens} dimension={dimension}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
