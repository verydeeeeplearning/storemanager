"""시연 백엔드가 `.env` 를 불러도 배선이 살아 있는가 (PLAN_56 Phase 0).

## 왜 이 파일이 있나 — 키 하나를 얻으려다 배선 셋을 잃는다

시연에서 LLM 을 쓰려면 `DEEPSEEK_API_KEY` 가 필요하고, 그 키는 `.env` 에 있다. 그런데
`uv run` 은 `--env-file` 없이는 `.env` 를 싣지 않으므로 그 플래그를 붙이게 되는데,
**그 순간 `.env` 의 다른 값들이 함께 따라온다** (실측 2026-08-25):

| 키 | `.env` 의 값 | 따라오면 생기는 일 |
|---|---|---|
| `DATABASE_URL`·`STOREOS_APP_DSN` | **hosted Supabase** | 원격에 붙어 `no unique route` |
| `RUNTIME_ARTIFACT_MANIFEST_JSON` | **빈 문자열** | `setdefault` 무력 → 생산자가 `None` |
| `DEEPSEEK_MODEL` | `deepseek-chat`(별칭) | `model ... not allowed` 로 **전 호출 차단** |

🔴 **셋 다 증상이 원인을 안 닮는다.** 특히 모델명은 DeepSeek API 쪽에서는 정상 동작하고
   `deepseek-v4-flash` 를 되돌려주므로 **키 검증이 통과하는 실패**다.

## 무엇을 지키나

1. `enable_local_run_producer` 가 **빈 값을 unset 으로 취급**한다 (setdefault 로는 못 한다)
2. 그때 만드는 manifest 의 `deployment_id` 가 **실효 `SERVICE_VERSION` 과 같다** (파서가 요구)
3. 시연 설정이 `.env` 가 오염시킬 키들을 **직접 못박는다** — `uv run --env-file` 은 기존
   env 를 덮지 않으므로(실측) config 의 `env` 가 이긴다
4. 못박은 모델명이 **레거시 별칭이 아니다**

🔒 여기서 검사하는 것은 문구가 아니라 **값과 동작**이다.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DEMO_CONFIG = _REPO_ROOT / "playwright.demo.config.ts"
_ENV_EXAMPLE = _REPO_ROOT / ".env.example"

#: `.env` 가 실어 오는 것 중 **로컬 배선을 깨는** 키. 시연 설정이 직접 못박아야 한다.
_KEYS_DOTENV_WOULD_POISON = (
    "DATABASE_URL",
    "STOREOS_APP_DSN",
    "DEEPSEEK_MODEL",
    "DEEPSEEK_REVIEW_MODEL",
)

#: 🔴 이름은 다르지만 **같은 실체로 해소되는** 레거시 별칭 (실측 2026-08-19·08-25).
#:    라이브 모델 목록에 없고 둘 다 `deepseek-v4-flash` 를 되돌려준다. 그래서
#:    ① allowlist(이름 비교)에서 차단되고 ② "다른 모델" 검사를 **조용히 통과**시킨다.
_LEGACY_ALIASES = frozenset({"deepseek-chat", "deepseek-reasoner"})


def _strip_ts_comments(source: str) -> str:
    """설명은 대상 안에 산다 — 세기 전에 걷어낸다(`test_live_e2e_harness_contract` 와 같은 이유)."""
    without_blocks = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    return re.sub(r"//[^\n]*", "", without_blocks)


def _load_local_dev_api():
    spec = importlib.util.spec_from_file_location(
        "run_local_dev_api", _REPO_ROOT / "scripts" / "dev" / "run_local_dev_api.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["run_local_dev_api"] = module
    spec.loader.exec_module(module)
    return module


def test_blank_manifest_is_treated_as_unset() -> None:
    """🔴 이것이 시연을 죽인 결함이다.

    `.env:135` 는 `RUNTIME_ARTIFACT_MANIFEST_JSON=` 로 **키는 있고 값이 없다**. `setdefault`
    는 키의 존재만 보므로 빈 값을 그대로 두고, `build_runtime_artifact_resolver` 는 `None`
    을 돌려주며, `build_product_workflow_gateway()` 가 조용히 `None` 이 된다 — 즉
    `graph_runs` 생산자가 통째로 사라진다. 오류는 없고 큐만 영원히 빈다.
    """
    module = _load_local_dev_api()
    env = {
        "RUNTIME_ARTIFACT_MANIFEST_JSON": "",
        "SERVICE_VERSION": "dev",
        "RUNTIME_CANARY_SALT_VERSION": "local-v1",
    }

    module.enable_local_run_producer(env)

    assert env["RUNTIME_ARTIFACT_MANIFEST_JSON"].strip(), (
        "빈 manifest 를 그대로 두면 제품 워크플로 게이트웨이가 조용히 None 이 된다"
    )


def test_manifest_deployment_id_matches_the_effective_service_version() -> None:
    """파서는 `deployment_id == SERVICE_VERSION` 을 요구한다.

    ⚠️ 빈 manifest 만 고치면 **다음 실패로 옮겨 갈 뿐**이다 — `.env` 의 `SERVICE_VERSION=dev`
    를 그대로 두고 manifest 를 `local-dev` 로 만들면 파서가 거부한다. 그래서 manifest 는
    **실효 `SERVICE_VERSION` 에 맞춰** 만들어야 한다.
    """
    module = _load_local_dev_api()
    env = {"RUNTIME_ARTIFACT_MANIFEST_JSON": "", "SERVICE_VERSION": "dev"}

    module.enable_local_run_producer(env)

    manifest = json.loads(env["RUNTIME_ARTIFACT_MANIFEST_JSON"])
    assert manifest["deployment_id"] == env["SERVICE_VERSION"], (
        f"manifest deployment_id={manifest['deployment_id']!r} 가 "
        f"SERVICE_VERSION={env['SERVICE_VERSION']!r} 와 다르면 아티팩트 해석이 실패한다"
    )


def test_a_real_manifest_is_left_alone() -> None:
    """🔒 양성 대조 — 실 manifest 로 로컬을 돌려 보는 경로를 뺏지 않는다.

    빈 값만 unset 으로 보는 것이지, **설정된 값을 덮는 것이 아니다.** 이 대조가 없으면
    "무조건 덮어쓰기" 로 고쳐도 위 두 테스트가 통과한다.
    """
    module = _load_local_dev_api()
    supplied = json.dumps({"schema": "v2", "deployment_id": "someone-elses", "artifacts": []})
    env = {"RUNTIME_ARTIFACT_MANIFEST_JSON": supplied, "SERVICE_VERSION": "someone-elses"}

    module.enable_local_run_producer(env)

    assert env["RUNTIME_ARTIFACT_MANIFEST_JSON"] == supplied


def test_demo_config_pins_the_keys_dotenv_would_poison() -> None:
    """시연 설정이 `.env` 의 위험한 값들을 직접 못박는다.

    🔒 `uv run --env-file` 은 **기존 env 를 덮지 않는다**(실측 2026-08-25: 셸에 심어 둔
    값이 이겼다). 따라서 Playwright `webServer.env` 에 적은 값이 `.env` 를 이긴다 —
    `.env` 는 키만 공급하고 배선은 설정이 소유한다.
    """
    source = _strip_ts_comments(_DEMO_CONFIG.read_text(encoding="utf-8"))

    for key in _KEYS_DOTENV_WOULD_POISON:
        assert f"{key}:" in source, (
            f"{key} 를 시연 설정이 못박지 않으면 `.env` 값이 그대로 들어간다"
        )
    assert "--env-file" in source, "모델 키를 실으려면 `.env` 를 읽어야 한다"


def test_the_pinned_model_name_is_not_a_legacy_alias() -> None:
    """못박은 모델명이 provider 기본값과 같다.

    🔴 `deepseek-chat`·`deepseek-reasoner` 는 **둘 다 `deepseek-v4-flash` 로 해소되는**
    레거시 별칭이다. API 는 200 을 돌려주지만 게이트웨이 allowlist 는 이름으로 비교하므로
    전 호출이 차단된다 — 그리고 그 차단은 체크포인트에 얼어붙어 재시도로도 안 풀린다.
    """
    from src.infrastructure.model.deepseek_provider import DEFAULT_MODEL

    source = _strip_ts_comments(_DEMO_CONFIG.read_text(encoding="utf-8"))
    match = re.search(r"DEEPSEEK_MODEL:\s*'([^']+)'", source)
    assert match, "시연 설정이 DEEPSEEK_MODEL 을 문자열 리터럴로 못박아야 한다"
    assert match.group(1) == DEFAULT_MODEL, (
        f"시연이 못박은 {match.group(1)!r} 가 provider 기본값 {DEFAULT_MODEL!r} 와 다르다"
    )


def test_the_review_slot_is_a_genuinely_different_model() -> None:
    """🔴 근거 대조가 **자기검토**로 조용히 되돌아가지 않는가.

    게이트웨이는 판정 모델과 review 모델이 같으면 슬롯을 비워 review 호출을 차단한다 —
    자기가 자기를 검토하는 것보다 *대조 불가를 드러내는* 편이 낫기 때문이다. 그런데 그
    검사는 **이름 비교**라, 이름만 다르고 같은 실체로 해소되는 별칭이 그것을 통과한다.

    이 레포는 그것을 이미 한 번 겪었다(`deepseek-reasoner`, 2026-08-19 정정). 시연
    `.env` 에는 **그 낡은 값이 아직 남아 있었다**(실측 2026-08-25) — 문서만 고쳤고 실제
    파일은 안 고쳤던 것이다.
    """
    source = _strip_ts_comments(_DEMO_CONFIG.read_text(encoding="utf-8"))
    identity = re.search(r"DEEPSEEK_MODEL:\s*'([^']+)'", source)
    review = re.search(r"DEEPSEEK_REVIEW_MODEL:\s*'([^']+)'", source)
    assert identity and review, "시연 설정이 두 슬롯을 모두 못박아야 한다"

    assert review.group(1) != identity.group(1), "review 슬롯이 판정 모델과 같으면 자기검토다"
    assert review.group(1) not in _LEGACY_ALIASES, (
        f"review 슬롯 {review.group(1)!r} 는 별칭이라 이름만 다르고 실체가 같다"
    )
    assert identity.group(1) not in _LEGACY_ALIASES


def test_env_example_documents_the_canonical_model_name() -> None:
    """`.env.example` 도 같은 정식 ID 를 문서화한다 — 새로 clone 한 사람이 별칭을 베끼지 않게."""
    from src.infrastructure.model.deepseek_provider import DEFAULT_MODEL

    documented = None
    for raw in _ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("DEEPSEEK_MODEL="):
            documented = line.split("=", 1)[1].split("#", 1)[0].strip()
            break

    assert documented == DEFAULT_MODEL, f".env.example 의 DEEPSEEK_MODEL={documented!r}"
