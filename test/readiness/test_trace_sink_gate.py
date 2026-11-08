"""트레이스 싱크 출시 게이트 (PLAN_51 · 결정 D-9, 2026-08-17).

## 무엇을 막는가 — `failing` 하나다

싱크 상태는 넷이고, 어디까지 통과로 볼지가 이 게이트의 전부다:

| 상태 | 게이트 | 왜 |
|---|---|---|
| `unconfigured` | ❌ | prod 에서 목적지 미설정·거부는 조립 시점에 이미 죽는다(fail-closed 유지) |
| `configured_unverified` | ✅ | 아직 span 을 안 보낸 **새 인스턴스**. 막으면 배포가 자신을 막는다 |
| `failing` | ❌ | 🚨 조용한 401. 이것이 이 게이트의 존재 이유다 |
| `healthy` | ✅ | 실제로 배달됐다 |

🔒 `healthy` **를 요구하지 않는다.** 배포 전에 재면 새 인스턴스는 항상
`configured_unverified` 이므로 `healthy` 를 요구하는 순간 롤아웃이 성립하지 않는다. 더 강한
검사(실제 1건 보내 보고 확인)는 **배포 후 스모크**의 것이고 PLAN_34 가 소유한다.

## 등재 = 차단이다

매니페스트 32행이 **전부** `blocking: true` 다 — "등재하되 차단 안 함" 이라는 형태가 없다.
그래서 합격선을 느슨하게 잡는 것이 곧 이 게이트의 설계다.

## 🔑 양성 대조가 본체다

`failing` 은 로컬·CI 에서 자연 발생하지 않는다(싱크가 미설정이라 `unconfigured` 다). 즉
"지금 failing 아님" 단언만 두면 **영원히 참인 공허한 게이트**가 된다
(`[[register-gaps-as-sensors]]` — 열거 0건이면 단언이 공허하다). 그래서 실패를 **주입**해
게이트가 실제로 빨개지는지 본다.
"""

from __future__ import annotations

import pytest
from src.infrastructure.composition import READY_TRACE_SINK_STATES, trace_sink_ready
from src.infrastructure.observability.span_export_metrics import SpanExportCounts
from src.infrastructure.observability.trace_sink_health import (
    TRACE_SINK_STATES,
    trace_sink_state,
)

pytestmark = [pytest.mark.readiness]

LOCAL_SINK = "http://localhost:3001/api/public/otel/v1/traces"


@pytest.fixture(autouse=True)
def _langfuse_endpoint_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    # These endpoint checks select Langfuse independently of the process sink plan.
    monkeypatch.setenv("STOREOS_TRACE_SINK", "langfuse")
    monkeypatch.delenv("STOREOS_TRACE_SINK_PREVIOUS", raising=False)
    monkeypatch.delenv("STOREOS_TRACE_SINK_SWITCH_AT", raising=False)


def test_a_failing_sink_is_not_release_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    """🚨 양성 대조 — 전송 실패가 관측되면 게이트가 빨개진다."""
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("STOREOS_TRACE_SINK_HOSTS", "localhost")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", LOCAL_SINK)

    assert trace_sink_ready(SpanExportCounts(succeeded=3, failed=1)) is False


def test_a_fresh_instance_that_has_sent_nothing_is_release_ready(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """🔒 `configured_unverified` 를 막으면 배포가 자기 자신을 막는다."""
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("STOREOS_TRACE_SINK_HOSTS", "localhost")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", LOCAL_SINK)

    assert trace_sink_ready(SpanExportCounts(succeeded=0, failed=0)) is True
    assert trace_sink_ready(None) is True


def test_a_delivering_sink_is_release_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("STOREOS_TRACE_SINK_HOSTS", "localhost")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", LOCAL_SINK)

    assert trace_sink_ready(SpanExportCounts(succeeded=5, failed=0)) is True


def test_an_unset_destination_is_not_release_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    """fail-closed 유지 — 이 갈래는 D-9 이전과 동일하다."""
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)

    assert trace_sink_ready(None) is False
    assert trace_sink_ready(SpanExportCounts(succeeded=9, failed=0)) is False


def test_a_refused_destination_is_not_release_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    """🔒 벤더 hosted 목적지는 카운터가 성공을 보고해도 통과하지 않는다(P0.3)."""
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("STOREOS_TRACE_SINK_HOSTS", "cloud.langfuse.com")
    monkeypatch.setenv(
        "OTEL_EXPORTER_OTLP_ENDPOINT", "https://cloud.langfuse.com/api/public/otel/v1/traces"
    )

    assert trace_sink_ready(SpanExportCounts(succeeded=9, failed=0)) is False


def test_the_ready_set_is_an_allowlist_over_every_known_state() -> None:
    """5번째 상태가 생기면 조용히 통과하는 대신 여기서 빨개진다.

    허용 목록이 전체 상태의 **진부분집합**이어야 한다 — 같아지면 게이트가 아무것도 막지 않고,
    비면 아무것도 통과하지 못한다.
    """
    known = set(TRACE_SINK_STATES)

    assert READY_TRACE_SINK_STATES < known, "허용 목록이 전체와 같거나 벗어났다"
    assert READY_TRACE_SINK_STATES, "허용 목록이 비었다 — 모든 배포가 막힌다"
    assert known - READY_TRACE_SINK_STATES == {"unconfigured", "failing"}


def test_the_gate_reads_the_same_rule_the_assembly_uses() -> None:
    """판정이 두 출처로 갈리면 한쪽만 바뀌어도 게이트가 조용히 거짓 초록이 된다."""
    for state in TRACE_SINK_STATES:
        counts = {
            "unconfigured": None,
            "configured_unverified": SpanExportCounts(succeeded=0, failed=0),
            "failing": SpanExportCounts(succeeded=1, failed=1),
            "healthy": SpanExportCounts(succeeded=1, failed=0),
        }[state]
        accepted = state != "unconfigured"

        assert trace_sink_state(accepted=accepted, counts=counts) == state
