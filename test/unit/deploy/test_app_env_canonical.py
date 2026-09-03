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


class TestEmptyMeansUnsetOnlyForTuningKnobs:
    """🔒 "빈 값 = 미설정" 규칙을 `APP_ENV`에 적용하면 **안 된다** — 방향이 반대다.

    2026-08-16에 `app_env.env_text`(빈 값 = 미설정 → default)를 도입하면서 `app_env`도
    거기에 얹었다가 이 테스트가 잡았다. 이유가 있다:

    | 대상 | 빈 값을 default로 읽으면 |
    |---|---|
    | `UPLOAD_MAX_BYTES` 같은 튜닝 노브 | 안전한 기본값으로 기동 — 맞다 |
    | **`APP_ENV`** | 조용히 `dev` → **prod 가드가 꺼진다** — 틀렸다 |

    안전한 방향이 서로 반대이므로 두 규칙을 통일하지 않는다. 이 클래스가 그 구분을
    코드로 고정한다 — 누가 "일관성"을 이유로 합치려 하면 여기서 빨개진다.
    """

    def test_the_tuning_knob_helper_treats_empty_as_unset(self) -> None:
        from src.infrastructure.app_env import env_int, env_text

        assert env_text("K", "fallback", {"K": ""}) == "fallback"
        assert env_text("K", "fallback", {"K": "   "}) == "fallback"
        assert env_int("K", 42, env={"K": ""}) == 42
        assert env_int("K", 42, env={"K": "7"}) == 7

    def test_a_malformed_value_is_still_loud(self) -> None:
        """빈 값에 관대한 것과 **잘못된 값**에 관대한 것은 다르다."""
        from src.infrastructure.app_env import env_int

        with pytest.raises(RuntimeError, match="K"):
            env_int("K", 42, env={"K": "abc"})

    def test_app_env_does_not_use_that_rule(self) -> None:
        # 부재는 dev, 빈 값은 실패 — 이 비대칭이 요점이다.
        assert app_env({}) == "dev"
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
        from scripts.db.bootstrap_storeos_runtime import (
            RuntimeBaselineBootstrapError,
            run_bootstrap,
        )

        with pytest.raises(RuntimeBaselineBootstrapError, match="production-only"):
            run_bootstrap({"APP_ENV": "dev"})

    def test_bootstrap_gate_fails_fast_on_unknown_env(self) -> None:
        from scripts.db.bootstrap_storeos_runtime import run_bootstrap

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
