"""APP_ENV 단일 정본 계약 — 진단 REPO_DIAGNOSIS_20260718 #11.

런타임(composition._is_prod)은 "prod"만 인정하고 배포 스크립트는 {prod, production}을
인정해, APP_ENV=production으로 배포되면 bootstrap 게이트는 통과하되 런타임의
fail-closed 가드(TICK_SHARED_SECRET 강제 등 16곳)가 조용히 꺼지는 파싱 불일치가 있었다.
`src/infrastructure/app_env.py` 단일 정본이 런타임·스크립트 양쪽에서 같은 판정을 내리고,
allowlist 밖 값은 기동 시 fail-fast함을 고정한다.
"""

from __future__ import annotations

import pytest
from src.infrastructure.app_env import app_env, is_prod


class TestCanonicalParsing:
    def test_prod_and_production_both_normalize_to_prod(self) -> None:
        assert app_env({"APP_ENV": "prod"}) == "prod"
        assert app_env({"APP_ENV": "production"}) == "prod"
        assert app_env({"APP_ENV": "Production"}) == "prod"
        assert is_prod({"APP_ENV": "production"}) is True

    def test_dev_default_and_aliases(self) -> None:
        assert app_env({}) == "dev"
        assert app_env({"APP_ENV": "dev"}) == "dev"
        assert app_env({"APP_ENV": "development"}) == "dev"
        assert app_env({"APP_ENV": "test"}) == "dev"
        assert is_prod({}) is False

    def test_unknown_value_fails_fast(self) -> None:
        with pytest.raises(RuntimeError, match="APP_ENV"):
            app_env({"APP_ENV": "staging"})
        with pytest.raises(RuntimeError, match="APP_ENV"):
            app_env({"APP_ENV": ""})


class TestRuntimeAndScriptsShareTheVerdict:
    def test_composition_is_prod_accepts_production(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """회귀 고정: APP_ENV=production 배포에서 런타임 prod 가드가 꺼지면 안 된다."""
        from src.infrastructure.composition import _is_prod

        monkeypatch.setenv("APP_ENV", "production")
        assert _is_prod() is True
        monkeypatch.setenv("APP_ENV", "prod")
        assert _is_prod() is True
        monkeypatch.setenv("APP_ENV", "dev")
        assert _is_prod() is False

    def test_bootstrap_gate_rejects_non_prod_with_same_parser(self) -> None:
        from scripts.bootstrap_storeos_runtime import (
            RuntimeBaselineBootstrapError,
            run_bootstrap,
        )

        with pytest.raises(RuntimeBaselineBootstrapError, match="production-only"):
            run_bootstrap({"APP_ENV": "dev"})

    def test_bootstrap_gate_fails_fast_on_unknown_env(self) -> None:
        from scripts.bootstrap_storeos_runtime import run_bootstrap

        with pytest.raises(RuntimeError, match="APP_ENV"):
            run_bootstrap({"APP_ENV": "staging"})

    def test_no_raw_app_env_prod_comparison_left_in_src_or_scripts(self) -> None:
        """정본 우회 회귀 가드 — src/scripts에서 APP_ENV를 'prod' 문자열과 직접 비교하는
        코드가 다시 생기면 실패한다(허용: src/infrastructure/app_env.py 자신)."""
        import re
        from pathlib import Path

        root = Path(__file__).resolve().parents[3]
        pattern = re.compile(r"""APP_ENV["'][^\n]{0,40}(==|!=|in\s*\{)[^\n]{0,40}prod""")
        offenders: list[str] = []
        for base in ("src", "scripts"):
            for path in (root / base).rglob("*.py"):
                if path.name == "app_env.py":
                    continue
                for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                    if pattern.search(line):
                        offenders.append(f"{path.relative_to(root)}:{i}: {line.strip()}")
        message = "APP_ENV 판정은 src.infrastructure.app_env 정본만 사용:\n" + "\n".join(offenders)
        assert not offenders, message
