"""`.env`가 프로세스 env로 올라오는 규칙 (PLAN_46 — 2026-08-15 실측 결함).

## 무엇이 틀어져 있었나

이 레포에는 **`.env`를 `os.environ`으로 올리는 코드가 한 줄도 없었다**(전 트리 grep 0).
그런데 설정을 읽는 경로는 둘이다:

| 경로 | `.env`를 보나 |
|---|---|
| `Settings`(pydantic-settings, `env_file=".env"`) | **본다** |
| `composition.deepseek_api_key()` = `os.environ.get(...)` | **못 본다** |
| `init_chat_model()` (LangChain 내부) | **못 본다** |

그래서 `.env`에 `DEEPSEEK_API_KEY`를 채워도 Tavily(=Settings 경로)만 켜지고
ModelGateway(=os.environ 경로)는 **조용히 미설정**으로 남았다. 실측:

    Settings.use_tavily : True
    os.environ DEEPSEEK : EMPTY
    composition.deepseek_api_key(): None

에러가 나지 않는다는 게 핵심이다. `model_configured=False`로 흘러갈 뿐이라
키를 넣은 사람은 넣었다고 믿는다. 이 세션 내내 쫓던 **조용한 낙하**와 같은 형태다.

프로덕션에서 안 터진 이유도 분명하다 — Cloud Run은 실 env를 주입하므로 `.env`가 필요없다.
즉 **로컬에서만 조용히 다른 동작**을 한다. 그래서 더 늦게 발견된다.

## 여기서 고정하는 규칙

1. 이미 있는 env는 **절대 덮지 않는다** — 실 배포 주입값이 항상 이긴다
2. `APP_ENV=prod`면 아예 읽지 않는다 — 프로드 시크릿의 출처는 Secret Manager 하나다
3. 값이 아니라 **이름만** 돌려준다 — 로그·테스트에 시크릿이 새지 않는다
"""

from __future__ import annotations

import pytest
from src.infrastructure.composition import load_local_env


@pytest.fixture
def env_file(tmp_path):
    def _write(text: str) -> str:
        path = tmp_path / ".env"
        path.write_text(text, encoding="utf-8")
        return str(path)

    return _write


class TestItFillsWhatIsMissing:
    def test_a_missing_key_is_loaded(self, env_file) -> None:
        environ: dict[str, str] = {}
        loaded = load_local_env(path=env_file("DEEPSEEK_API_KEY=sk-abc123"), environ=environ)
        assert environ["DEEPSEEK_API_KEY"] == "sk-abc123"
        assert loaded == ("DEEPSEEK_API_KEY",)

    def test_it_returns_names_only(self, env_file) -> None:
        """🔒 반환값이 로그로 갈 수 있다 — 값이 섞이면 시크릿이 샌다."""
        loaded = load_local_env(path=env_file("TAVILY_API_KEY=tvly-secret"), environ={})
        assert loaded == ("TAVILY_API_KEY",)
        assert not any("tvly-secret" in name for name in loaded)

    def test_a_missing_file_is_not_an_error(self, tmp_path) -> None:
        assert load_local_env(path=str(tmp_path / "absent.env"), environ={}) == ()


class TestRealEnvironmentAlwaysWins:
    """🔒 배포가 주입한 값을 파일이 이기면 안 된다."""

    def test_an_existing_key_is_not_overwritten(self, env_file) -> None:
        environ = {"DEEPSEEK_API_KEY": "sk-from-secret-manager"}
        loaded = load_local_env(path=env_file("DEEPSEEK_API_KEY=sk-from-file"), environ=environ)
        assert environ["DEEPSEEK_API_KEY"] == "sk-from-secret-manager"
        assert loaded == ()

    def test_a_blank_value_does_not_shadow(self, env_file) -> None:
        """빈 항목이 올라가면 `"KEY" in environ`이 참이 되어 '설정됨'으로 읽힌다."""
        environ: dict[str, str] = {}
        load_local_env(path=env_file("OPENAI_API_KEY=\nTAVILY_API_KEY=tvly-1"), environ=environ)
        assert "OPENAI_API_KEY" not in environ
        assert environ["TAVILY_API_KEY"] == "tvly-1"


class TestProductionDoesNotReadFiles:
    """🔒 프로드 시크릿의 출처는 하나다 — 이미지에 `.env`가 섞여도 자격증명이 되지 않는다."""

    def test_prod_ignores_the_file_entirely(self, env_file) -> None:
        environ = {"APP_ENV": "prod"}
        loaded = load_local_env(path=env_file("DEEPSEEK_API_KEY=sk-stowaway"), environ=environ)
        assert loaded == ()
        assert "DEEPSEEK_API_KEY" not in environ

    def test_non_prod_still_loads(self, env_file) -> None:
        environ = {"APP_ENV": "dev"}
        load_local_env(path=env_file("DEEPSEEK_API_KEY=sk-abc"), environ=environ)
        assert environ["DEEPSEEK_API_KEY"] == "sk-abc"


class TestOnlyCredentialsCross:
    """🔒 `.env`는 설정 파일이 아니라 **기입 양식**이다 — 전량 로딩은 실제로 깨졌다.

    실측(2026-08-15): `.env`가 `.env.example`에서 파생돼 값 자리에 설명 문구가 남아 있다.
    `RUNTIME_ARTIFACT_MANIFEST_JSON=# prod: schema v2 compact <=30 KiB ...`
    전량 로딩했더니 이 문자열이 런타임 JSON 파서로 들어가 **42개 테스트 수집이 통째로**
    깨졌다. 그래서 크레덴셜 allowlist만 넘긴다.
    """

    def test_a_non_credential_key_is_not_loaded(self, env_file) -> None:
        environ: dict[str, str] = {}
        loaded = load_local_env(
            path=env_file(
                "RUNTIME_ARTIFACT_MANIFEST_JSON=# prod: schema v2 compact\nDEEPSEEK_API_KEY=sk-abc"
            ),
            environ=environ,
        )
        assert "RUNTIME_ARTIFACT_MANIFEST_JSON" not in environ
        assert loaded == ("DEEPSEEK_API_KEY",)

    def test_the_allowlist_is_the_provider_credential_set(self) -> None:
        from src.infrastructure.composition import PROVIDER_CREDENTIAL_ENV

        assert set(PROVIDER_CREDENTIAL_ENV) == {
            "DEEPSEEK_API_KEY",
            "OPENAI_API_KEY",
            "TAVILY_API_KEY",
            "LANGFUSE_PUBLIC_KEY",
            "LANGFUSE_SECRET_KEY",
            "LANGFUSE_HOST",
            "LANGSMITH_API_KEY",
            "LANGSMITH_PROJECT",
            "LANGSMITH_ENDPOINT",
            "LANGSMITH_WORKSPACE_ID",
        }, "allowlist를 넓힐 때는 그 이름이 런타임 파서로 들어가는지 먼저 확인하세요."


class TestACommentIsNotACredential:
    """🔒 `KEY=  # 설명`은 **비어 있다**. 파서가 그렇게 안 읽을 뿐이다 (실측 2026-08-15).

    `dotenv_values`는 **값이 있을 때만** 꼬리주석을 뗀다:

        KEY=  # 설명     → `'# 설명'`   ← 비었는데 truthy
        KEY=real # 설명  → `'real'`
        KEY=             → `''`

    `uv run --env-file`은 셋 다 올바로 읽는다. 두 파서가 갈리는 유일한 지점이다.

    ## 왜 이게 중대한가

    커밋된 템플릿 `.env.example`의 148개 중 **47개가 이 형태**이고, 거기에
    `load_local_env`가 올리는 키가 **5개**(`DEEPSEEK_API_KEY`·`OPENAI_API_KEY`·
    `TAVILY_API_KEY`·`LANGFUSE_PUBLIC_KEY`·`LANGFUSE_SECRET_KEY`) 들어 있다.
    거르지 않으면 `cp .env.example .env`만으로 `os.environ["DEEPSEEK_API_KEY"]`가
    주석 문자열이 되고, 그때부터 모든 `if os.environ.get(...)` 가드가 **'설정됨'**으로
    읽는다. 크레덴셜 부재가 fail-closed가 아니라 **먼 곳의 인증 실패**로 늦게 드러난다.

    ## 왜 위의 `TestOnlyCredentialsCross`가 이걸 못 잡았나

    거기서도 주석 형태를 쓰지만 대상이 `RUNTIME_ARTIFACT_MANIFEST_JSON` —
    **allowlist 밖** 키다. 그래서 allowlist 필터에 걸려 초록이었다. 주석 필터는
    한 번도 검증된 적이 없다. *통과의 이유를 확인하지 않으면 통과는 증거가 아니다.*
    """

    def test_an_empty_value_with_a_trailing_comment_is_not_loaded(self, env_file) -> None:
        environ: dict[str, str] = {}
        loaded = load_local_env(
            path=env_file("DEEPSEEK_API_KEY=  # DeepSeek 콘솔에서 발급"), environ=environ
        )
        assert "DEEPSEEK_API_KEY" not in environ, (
            "주석이 크레덴셜로 올라갔습니다 — 이제 모든 가드가 '설정됨'으로 읽습니다."
        )
        assert loaded == ()

    def test_a_real_value_with_a_trailing_comment_still_loads(self, env_file) -> None:
        """값이 있으면 파서가 주석을 떼고 준다 — 그건 막지 않는다(과차단 금지)."""
        environ: dict[str, str] = {}
        load_local_env(path=env_file("TAVILY_API_KEY=tvly-real # 발급분"), environ=environ)
        assert environ["TAVILY_API_KEY"] == "tvly-real"

    def test_the_committed_template_yields_no_comment_credentials(self) -> None:
        """🔒 실제 템플릿으로 관통한다 — 합성 입력만으로는 이 결함을 못 봤다."""
        from pathlib import Path

        template = Path(__file__).resolve().parents[3] / ".env.example"
        environ: dict[str, str] = {}
        load_local_env(path=str(template), environ=environ)
        # 값을 출력하지 않는다. 주석으로 시작하는지만 본다.
        contaminated = sorted(n for n, v in environ.items() if v.lstrip().startswith("#"))
        assert contaminated == [], (
            f"`.env.example`의 설명 문구가 크레덴셜로 올라갔습니다: {contaminated}"
        )


class TestTheRealDotenvIsReachable:
    """이 레포의 실제 `.env`가 파서를 통과하는지 — 형식 오류를 조용히 넘기지 않는다."""

    def test_the_repo_dotenv_parses_when_present(self) -> None:
        from pathlib import Path

        repo_env = Path(__file__).resolve().parents[3] / ".env"
        if not repo_env.exists():
            pytest.skip(".env가 없는 환경(CI 등)")
        environ: dict[str, str] = {}
        loaded = load_local_env(path=str(repo_env), environ=environ)
        # 이름만 본다. 값은 절대 단언하지 않는다.
        assert all(isinstance(name, str) and name for name in loaded)
