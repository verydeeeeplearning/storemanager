"""Fail a production rollout unless the pinned text and embedding providers answer.

🚨 **이 스크립트는 2026-08-16까지 실행 자체가 불가능했다.** `python scripts/foo.py`로 부르면
`sys.path[0]`은 repo 루트가 아니라 `scripts/`다 — `import src`가 `ModuleNotFoundError`로 죽는다.
`src`를 import하는 형제 스크립트 6개는 전부 아래 3줄을 갖고 있었고, **이 파일만 없었다**.

들키지 않은 이유가 더 중요하다. 이 스크립트를 부르는 곳은 둘인데 둘 다 여기 도달하지 못했다:
- `live-adapter-checks.yml`: 앞선 "Require live adapter secrets" 단계가 먼저 실패한다
- `backend-deploy.yml`: 배포 사인오프 전이라 아직 돈 적이 없다
- `HUMAN_ACTIONS.md §11.4`: 사람에게 `python scripts/smoke_model_providers.py`를 안내했는데
  **그 명령이 작동하지 않았다**

즉 빨간 게이트가 두 번째 결함을 가리고 있었다. 회귀 방지는
`test/harness/test_scripts_are_runnable.py`가 코드로 막는다 — 문서가 아니라 센서다.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.infrastructure.model.deepseek_provider import make_deepseek_provider  # noqa: E402
from src.infrastructure.okf.embedding import make_openai_embedder  # noqa: E402


def smoke_model_providers() -> tuple[str, int, int]:
    deepseek_key = os.environ.get("DEEPSEEK_API_KEY", "")
    openai_key = os.environ.get("OPENAI_API_KEY", "")
    model = os.environ.get("DEEPSEEK_MODEL", "deepseek-v4-flash").strip()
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
