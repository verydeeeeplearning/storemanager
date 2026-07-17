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


def app_env(env: Mapping[str, str] | None = None) -> str:
    """정규화된 환경 이름("dev" | "prod"). allowlist 밖 값은 fail-fast."""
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
