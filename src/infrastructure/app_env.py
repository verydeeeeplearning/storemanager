"""APP_ENV 판정 단일 정본 — 런타임(composition)과 배포 스크립트가 같은 결론을 공유한다.

진단(docs/audits/REPO_DIAGNOSIS_20260718.md #11): 런타임은 `== "prod"`만, bootstrap은
{prod, production}을 인정해 APP_ENV=production 배포 시 런타임 fail-closed 가드가 조용히
비활성화될 수 있었다. 모든 APP_ENV 판정은 이 모듈을 통해서만 한다 —
`test/unit/deploy/test_app_env_canonical.py`의 회귀 가드가 직접 비교 재발을 차단한다.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

_ALIASES = {"production": "prod", "development": "dev", "test": "dev"}
_ALLOWED = {"dev", "prod"}


def env_text(name: str, default: str, env: Mapping[str, str] | None = None) -> str:
    """env 값을 읽되 **빈 값을 미설정으로** 본다.

    ## 왜 이 함수가 필요한가 (실측 2026-08-16)

    `os.environ.get(name, default)`는 키가 **있고 비어 있으면** default가 아니라 `''`를
    돌려준다. default는 키가 *없을* 때만 쓰인다. 그런데 `.env`는 "아직 안 채운 항목"을
    `KEY=`로 표현한다 — 사람에게는 미설정이지만 프로세스에는 **설정된 빈 값**이다.

    그 값이 `int()`로 들어가면 터진다. 모듈 수준이면 **import가 깨진다**:

        _MAX_UPLOAD_BYTES = int(os.environ.get("UPLOAD_MAX_BYTES", str(10 * 1024 * 1024)))
        → ValueError: invalid literal for int() with base 10: ''

    실제로 `uv run --env-file .env pytest`가 이것 하나로 **수집 단계에서 중단**됐다.
    전수 조사 결과 같은 형태가 `src/`에 21곳 있었고 그중 2곳이 모듈 수준이었다.

    ## 규칙

    공백만 있는 값도 미설정으로 본다 — `KEY=   `를 채운 것으로 읽으면 같은 함정이다.
    """
    source = os.environ if env is None else env
    raw = source.get(name, "")
    return raw.strip() or default


def env_int(
    name: str,
    default: int,
    *,
    env: Mapping[str, str] | None = None,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int:
    """정수 env. **빈 값 = 미설정**(→ default). 형식이 틀리면 fail-fast.

    빈 값을 관대하게 넘기는 것과 **잘못된 값**을 관대하게 넘기는 것은 다르다.
    `KEY=abc`는 여전히 에러다 — 운영자가 뭔가를 적었는데 우리가 무시하면 안 된다.
    """
    raw = env_text(name, str(default), env)
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer — got {raw!r}") from exc
    if minimum is not None and value < minimum:
        raise RuntimeError(f"{name} must be >= {minimum} — got {value}")
    if maximum is not None and value > maximum:
        raise RuntimeError(f"{name} must be <= {maximum} — got {value}")
    return value


def env_float(name: str, default: float, env: Mapping[str, str] | None = None) -> float:
    """실수 env. 규칙은 `env_int`와 같다."""
    raw = env_text(name, str(default), env)
    try:
        return float(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be a number — got {raw!r}") from exc


def app_env(env: Mapping[str, str] | None = None) -> str:
    """정규화된 환경 이름("dev" | "prod"). allowlist 밖 값은 fail-fast.

    🔒 **여기서는 `env_text`를 쓰지 않는다 — 의도적이다.** 위 헬퍼는 "빈 값 = 미설정"으로
    보지만 `APP_ENV`는 그러면 **안 된다**:

    | 상태 | 판정 | 이유 |
    |---|---|---|
    | 키 없음 | `dev` | 로컬 기본값. 아무것도 안 한 사람이 prod가 되면 안 된다 |
    | `APP_ENV=` | **RuntimeError** | 누군가 값을 지웠거나 치환이 실패한 것이다 |

    빈 값을 조용히 `dev`로 읽으면 **prod 가드가 꺼진다**(`_is_prod()` False → `.env` 로딩
    허용·테스트 표면 노출). 안전한 방향은 기동을 막는 쪽이다.
    `test_app_env_canonical.py::test_unknown_value_fails_fast`가 이 구분을 고정한다.

    즉 "빈 값 = 미설정"은 **안전한 기본값이 있는 튜닝 노브**에 맞는 규칙이고,
    **보안 모드 스위치**에는 맞지 않는다.
    """
    source = os.environ if env is None else env
    raw = source.get("APP_ENV", "dev").strip().lower()
    normalized = _ALIASES.get(raw, raw)
    if normalized not in _ALLOWED:
        raise RuntimeError(
            "APP_ENV must be one of {dev, prod} "
            f"(aliases: production/development/test) — got {raw!r}"
        )
    return normalized


def is_prod(env: Mapping[str, str] | None = None) -> bool:
    return app_env(env) == "prod"
