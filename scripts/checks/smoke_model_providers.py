"""Fail a production rollout unless the pinned text and embedding providers answer.

🚨 **이 스크립트는 2026-08-16까지 실행 자체가 불가능했다.** `python scripts/foo.py`로 부르면
`sys.path[0]`은 repo 루트가 아니라 `scripts/`다 — `import src`가 `ModuleNotFoundError`로 죽는다.
`src`를 import하는 형제 스크립트 6개는 전부 아래 3줄을 갖고 있었고, **이 파일만 없었다**.

들키지 않은 이유가 더 중요하다. 이 스크립트를 부르는 곳은 둘인데 둘 다 여기 도달하지 못했다:
- `live-adapter-checks.yml`: 앞선 "Require live adapter secrets" 단계가 먼저 실패한다
- `backend-deploy.yml`: 배포 사인오프 전이라 아직 돈 적이 없다
- `HUMAN_ACTIONS.md §11.4`: 사람에게 `python scripts/checks/smoke_model_providers.py`를 안내했는데
  **그 명령이 작동하지 않았다**

즉 빨간 게이트가 두 번째 결함을 가리고 있었다. 회귀 방지는
`test/harness/test_scripts_are_runnable.py`가 코드로 막는다 — 문서가 아니라 센서다.

🔴 **그리고 한 겹이 더 있었다** (2026-08-20). 위 문단이 고쳐진 뒤에도 이 스크립트는
매일 빨갰다. 이번엔 `DEEPSEEK_API_KEY`가 빈 값으로 저장돼 있어서 시크릿 게이트가
막고 있었고, 그 게이트가 채워지자 **세 번째 결함**이 드러났다 — 모델명을
`deepseek-v4-flash`로 바꾼 뒤 `_model_max_tokens: 8`이 내용 이전에 잘라서 빈 응답이
왔다(아래 주석 참조). 세 번 다 같은 모양이다: **막고 있는 것을 치우기 전까지 그 뒤는
"통과 못 함"이 아니라 "실행된 적 없음"이다.**

⚠️ 이 스크립트는 **스케줄로만 돈다**(`live-adapter-checks.yml`, cron). push 로는 안 돌아서
빨간 채로 오래 남기 쉽다 — 배포 전에 `gh run list --workflow=live-adapter-checks.yml`을
한 번 본다.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.infrastructure.app_env import env_float, env_int  # noqa: E402
from src.infrastructure.model.deepseek_provider import make_deepseek_provider  # noqa: E402
from src.infrastructure.okf.embedding import make_openai_embedder  # noqa: E402


def smoke_model_providers() -> tuple[str, int, int]:
    deepseek_key = os.environ.get("DEEPSEEK_API_KEY", "")
    openai_key = os.environ.get("OPENAI_API_KEY", "")
    model = os.environ.get("DEEPSEEK_MODEL", "deepseek-v4-flash").strip()
    embedding_model = os.environ.get("KP_EMBEDDING_MODEL", "text-embedding-3-small").strip()
    # 🔒 `int(os.environ.get(K, d))` 는 `K=`(빈 값)에서 default 가 아니라 `''` 를 받아 터진다.
    #    `.env` 는 미기입 항목을 `KEY=` 로 적으므로 그 형태가 실제로 온다.
    expected_dimension = env_int("KP_EMBEDDING_DIM", 1536)
    if not deepseek_key or not openai_key or not model or not embedding_model:
        raise RuntimeError("production model provider credentials and models are required")

    text, text_usage = make_deepseek_provider(
        api_key=deepseek_key,
        model=model,
        timeout_s=env_float("DEEPSEEK_TIMEOUT_S", 30.0),
    )(
        {
            "messages": [{"role": "user", "content": "Reply with OK only."}],
            "_model_temperature": 0,
            "_model_top_p": 1,
            "_model_seed": 42,
            # 🔴 **이 숫자의 출처는 API 한계가 아니라 우리 측정이다** (2026-08-20).
            #
            #    오래 `8` 이었고 레거시 별칭 `deepseek-chat` 에서는 그 안에 `OK` 가 나왔다.
            #    2026-08-19 정식 ID `deepseek-v4-flash` 로 바꾼 뒤 이 스모크가 매일 빨갰다.
            #    실측:
            #
            #        max_tokens=  8 → text=''    out_tokens=8   ← 다 쓰고도 내용 0
            #        max_tokens= 64 → text='OK'  out_tokens=8
            #        max_tokens=512 → text='OK'  out_tokens=11
            #
            #    어댑터도 키도 모델도 멀쩡했다 — **상한이 내용 이전에 잘랐을 뿐**이다.
            #    그리고 그 실패는 `DeepSeek provider returned an invalid response` 라는
            #    문구로 나와서, 로그만 보면 어댑터 결함처럼 읽혔다.
            #
            # 🔒 **256 은 여전히 비용 상한이다 — 없애지 않는다.** 실제 필요량이 8~11 이므로
            #    20배 이상 여유를 두되, 추론 토큰을 쓰는 모델로 바뀌어도 견디게 한다.
            #    다음에 또 빈 응답이 나오면 **모델을 의심하기 전에 이 숫자를 의심하라.**
            "_model_max_tokens": 256,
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
