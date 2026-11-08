"""트레이스 목적지 강제 — self-host 결정이 코드에 있는가 (PLAN_51 Phase 0 · P0.3/P0.4).

## 이 파일이 있는 이유

> **개정(2026-10-10, PLAN_71 C08, 결정 D2-1)**: AGENTS.md §5 는 이제 '선택된 sink 하나, 이중 전송 0,
> actor_id 0' 이다. 지금은 LangSmith(SaaS)를 운영 sink 로 고를 수 있고
> Langfuse 는 self-host 로 남는다.
> 이 파일은 **Langfuse 쪽 목적지 규칙**(SaaS 도메인 거부, 평문 금지, prod allowlist 필수)을 그대로
> 고정한다. Langfuse 는 이전 대상이므로 이 규칙은 약해지지 않는다. 선택·이중 전송·actor_id 불변식은
> `test_trace_sink_single_destination.py` 가 고정한다.

`AGENTS.md §5`(개정 전)는 트레이스 싱크를 **self-host Langfuse 하나**로 정했고 그 이유를 명시했다 —
*"싱크가 둘이면 국외이전 표면이 두 배다."* 그런데 그 결정을 지키는 코드가 **0줄**이었다:

- `https://cloud.langfuse.com/api/public/otel` 도 `_LANGFUSE_OTLP_PATH in endpoint` 검사를
  통과하고 **Basic 인증까지 붙어 정상 전송**됐다(`_otlp_auth_headers`).
- scheme 검증 0 — `http://` 도 막지 않았다. 평문으로 국경을 넘는다.
- 호스트 allowlist 0 — endpoint 를 바꾸면 아무 곳으로나 간다.

즉 국외이전 경계가 **env 파일 오타 하나 거리**에 있었다. 그리고 이 플랜은 그 파이프로
나가는 정보를 3종 → 12종 이상으로 늘린다. 관을 넓히기 전에 목적지를 고정한다.

🔑 같은 검증 패턴이 레포에 있었다 — `_outbox_dispatcher_configured`
(`composition.py:1916-1932`, 2026-10-07 PLAN_70 B2 에서 삭제)가
scheme·credential·query 를 봤다. 그 모양을 따른다.
"""

from __future__ import annotations

import pytest
from src.infrastructure.composition import (
    _trace_sink_configured,
    _validated_otlp_endpoint,
    build_trace_exporter,
)

pytestmark = [pytest.mark.security]

SELF_HOST = "https://langfuse.internal.example.com/api/public/otel"

#: 거부해야 하는 목적지. 전부 오늘은 **정상 조립**된다.
REFUSED = (
    pytest.param("https://cloud.langfuse.com/api/public/otel", id="hosted-langfuse"),
    pytest.param("https://us.cloud.langfuse.com/api/public/otel", id="hosted-langfuse-us"),
    pytest.param("https://eu.cloud.langfuse.com/api/public/otel", id="hosted-langfuse-eu"),
    pytest.param("http://tracing.example.com/api/public/otel", id="plaintext-remote"),
    pytest.param("ftp://tracing.example.com/otel", id="non-http-scheme"),
    pytest.param("https://u:p@langfuse.internal.example.com/otel", id="embedded-credentials"),
    pytest.param("https://langfuse.internal.example.com/otel?key=abc", id="query-string"),
    pytest.param("not-a-url", id="malformed"),
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "OTEL_EXPORTER_OTLP_ENDPOINT",
        "OTEL_EXPORTER_OTLP_HEADERS",
        "STOREOS_TRACE_SINK_HOSTS",
        "LANGFUSE_PUBLIC_KEY",
        "LANGFUSE_SECRET_KEY",
        "STOREOS_TRACE_SINK_PREVIOUS",
        "STOREOS_TRACE_SINK_SWITCH_AT",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("STOREOS_TRACE_SINK", "langfuse")


@pytest.mark.parametrize("endpoint", REFUSED)
def test_refused_destinations_fail_assembly(endpoint: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STOREOS_TRACE_SINK_HOSTS", "langfuse.internal.example.com")

    with pytest.raises(RuntimeError):
        _validated_otlp_endpoint(endpoint)


def test_hosted_langfuse_is_refused_even_when_allowlisted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """벤더 SaaS 도메인은 allowlist 로도 열 수 없다 — 그건 §5 결정을 무르는 일이다."""
    monkeypatch.setenv("STOREOS_TRACE_SINK_HOSTS", "cloud.langfuse.com")

    with pytest.raises(RuntimeError, match="self-host"):
        _validated_otlp_endpoint("https://cloud.langfuse.com/api/public/otel")


def test_build_trace_exporter_refuses_before_attaching_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """조립이 죽어야 한다 — 경고만 남기고 보내면 키까지 실려 나간다."""
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "https://cloud.langfuse.com/api/public/otel")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-test")

    with pytest.raises(RuntimeError):
        build_trace_exporter()


def test_prod_requires_an_explicit_host_allowlist(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "prod")

    with pytest.raises(RuntimeError, match="STOREOS_TRACE_SINK_HOSTS"):
        _validated_otlp_endpoint(SELF_HOST)

    monkeypatch.setenv("STOREOS_TRACE_SINK_HOSTS", "other.example.com")
    with pytest.raises(RuntimeError):
        _validated_otlp_endpoint(SELF_HOST)

    monkeypatch.setenv(
        "STOREOS_TRACE_SINK_HOSTS", "other.example.com, langfuse.internal.example.com"
    )
    assert _validated_otlp_endpoint(SELF_HOST) == SELF_HOST


def test_local_plaintext_is_allowed_outside_prod(monkeypatch: pytest.MonkeyPatch) -> None:
    """로컬 Langfuse 기동(P0.6)이 막히면 안 된다. 단 prod 에서는 평문 자체가 금지다."""
    local = "http://localhost:3000/api/public/otel"

    assert _validated_otlp_endpoint(local) == local

    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("STOREOS_TRACE_SINK_HOSTS", "localhost")
    with pytest.raises(RuntimeError):
        _validated_otlp_endpoint(local)


def test_readiness_does_not_claim_a_refused_sink(monkeypatch: pytest.MonkeyPatch) -> None:
    """readiness 가 "설정됨"이라고 답하면 롤아웃이 거짓 초록으로 통과한다."""
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "https://cloud.langfuse.com/api/public/otel")
    assert _trace_sink_configured() is False

    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", SELF_HOST)
    monkeypatch.setenv("STOREOS_TRACE_SINK_HOSTS", "langfuse.internal.example.com")
    assert _trace_sink_configured() is True


def test_no_hosted_langfuse_domain_is_hardcoded_outside_the_denylist() -> None:
    """P0.4 — 소스에 hosted 도메인이 목적지로 등장하면 안 된다.

    센서 대상은 **거부 목록 자체를 뺀** 나머지 `src/` 다. 거부 목록에는 당연히 그 문자열이
    있어야 하므로, 그것까지 세면 센서가 자기 자신 때문에 항상 실패하거나(또는 하한을
    맞추려고) 무력해진다.
    """
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "src"
    hits = [
        path.relative_to(root).as_posix()
        for path in root.rglob("*.py")
        if "cloud.langfuse.com" in path.read_text(encoding="utf-8")
    ]

    # 🔒 양성 대조 — 거부 목록 **자신**은 반드시 걸려야 한다. 걸리지 않으면 `rglob` 이
    #    빈 목록이거나 문자열이 바뀐 것이고, 그때 아래 단언은 위반이 있어도 초록이다.
    #    (이 대조를 파일 존재 확인이 아니라 **스캔 결과**로 하는 것이 핵심이다 —
    #    파일이 있어도 스캐너가 못 읽으면 지키는 게 없다.)
    assert any(name.endswith("trace_destination.py") for name in hits), (
        f"거부 목록 파일조차 스캔에 안 걸렸다(걸린 것: {hits}). "
        "스캐너가 소스를 못 읽고 있다 — 이 상태의 초록은 아무것도 뜻하지 않는다"
    )

    offenders = [name for name in hits if not name.endswith("trace_destination.py")]
    assert offenders == [], f"hosted Langfuse 도메인이 소스에 있다: {offenders}"
