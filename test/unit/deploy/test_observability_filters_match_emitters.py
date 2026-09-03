"""관측 필터가 실제로 방출되는 이벤트를 거른다 (PLAN_62 Phase 4).

## 🔴 이 짝이 어긋나면 지표가 0을 보고한다

로그 기반 지표는 **문자열**로 로그를 거른다. 그 문자열이 두 곳에 손으로 적혀 있으면
(파이썬의 방출자, Terraform 의 필터) 한쪽만 바뀌는 순간 지표가 아무것도 세지 못한다.

⚠️ 그리고 0은 이 배치에서 **정상값**이다. 실패가 0건인 것과 필터가 오타인 것이 같은
숫자로 보인다([[zero-firings-looks-like-idle]]). 즉 이 어긋남은 스스로 신고하지 않는다.

🔒 그래서 양방향으로 대조한다. 파이썬에만 있는 이벤트도, Terraform 에만 있는 이벤트도
실패다. 한 방향만 보면 **한쪽이 조용히 앞서 나간다**.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from src.infrastructure.observability.failure_signals import (
    FAILURE_EVENTS,
    HEARTBEAT_EVENTS,
    RUNTIME_EVENTS,
)

OBS_TF = Path("infra/terraform/modules/observability/main.tf")
OBS_VARIABLES = Path("infra/terraform/modules/observability/variables.tf")


@pytest.fixture(scope="module")
def obs_source() -> str:
    assert OBS_TF.is_file(), f"{OBS_TF} 가 없다"
    return OBS_TF.read_text(encoding="utf-8")


def _filtered_events(source: str) -> set[str]:
    """Terraform 필터가 거르는 `jsonPayload.event` 값."""
    return set(re.findall(r'jsonPayload\.event="([^"]+)"', source))


def test_every_emitted_event_is_filtered(obs_source: str) -> None:
    missing = sorted(RUNTIME_EVENTS - _filtered_events(obs_source))
    assert not missing, (
        f"방출은 하는데 거르는 필터가 없는 이벤트: {missing}\n"
        "그 이벤트는 로그에만 남고 지표·알림으로는 **존재하지 않는다**."
    )


def test_every_filtered_event_is_actually_emitted(obs_source: str) -> None:
    """🔴 반대 방향이 더 위험하다.

    필터에만 있는 이벤트는 **영원히 0을 센다.** 그 지표에 알림을 걸면 정책은 서고 발화만
    0이 되는데, 그것은 "아무 일도 없다" 와 글자 하나 다르지 않다.
    """
    extra = sorted(_filtered_events(obs_source) - RUNTIME_EVENTS)
    assert not extra, (
        f"거르지만 아무도 방출하지 않는 이벤트: {extra}\n"
        "이 지표는 영원히 0을 센다. 방출을 만들거나 필터를 지워라."
    )


def test_the_failure_events_are_counted_and_the_heartbeat_is_watched_for_absence(
    obs_source: str,
) -> None:
    """🔴 두 종류를 섞으면 안 된다.

    발생을 세는 조건(`condition_threshold`)으로는 **멈춤**을 못 잡는다. 멈춘 루프는 아무
    로그도 내지 않으므로 그 지표가 0인데, 0은 임계를 넘지 않는다. 그래서 심장박동은
    `condition_absent` 로 감시해야 한다.
    """
    counting_block = _local_block(obs_source, "counting_metrics")
    heartbeat_block = _local_block(obs_source, "heartbeat_metrics")

    for event in FAILURE_EVENTS:
        assert f'jsonPayload.event="{event}"' in counting_block, f"{event} 이 세는 지표에 없다"
    for event in HEARTBEAT_EVENTS:
        assert f'jsonPayload.event="{event}"' in heartbeat_block, f"{event} 이 감시 지표에 없다"
        assert f'jsonPayload.event="{event}"' not in counting_block, (
            f"{event} 을 세는 지표로 두면 **멈춤을 감지하지 못한다**. 0은 임계를 넘지 않는다."
        )

    assert "condition_absent" in obs_source, (
        "부재 조건이 없다. 그러면 멈춘 자율 루프가 조용히 지나간다."
    )


def test_the_absence_window_is_not_longer_than_the_promise(obs_source: str) -> None:
    """계획서의 약속은 15분이다. 부재 창이 그보다 길면 약속을 못 지킨다."""
    block = _local_block(obs_source, "heartbeat_metrics")
    durations = [int(value) for value in re.findall(r'absence_duration\s*=\s*"(\d+)s"', block)]
    assert durations, "absence_duration 을 찾지 못했다"
    assert max(durations) <= 900, (
        f"부재 창이 {max(durations)}초다. 성공 기준은 15분(900초) 안의 통보다."
    )


def test_the_uptime_check_targets_liveness_not_readiness(obs_source: str) -> None:
    """🔒 `/readyz` 를 치면 안 된다.

    준비 확인은 인증을 요구하고 의존성 하나가 흔들릴 때마다 실패한다. 그 실패는 외부에서
    **서비스 다운**과 구별되지 않으므로 업타임 신호가 신뢰를 잃는다.

    ⚠️ **파일 전체에서 `/readyz` 를 찾으면 안 된다.** 처음 이렇게 썼다가 스스로 빨개졌는데,
    걸린 것은 설정이 아니라 *왜 `/readyz` 를 쓰지 않는가* 를 적은 **주석**이었다. 문자열이
    있는지가 아니라 **설정된 경로가 무엇인지**를 물어야 한다.
    """
    paths = re.findall(r"http_check\s*\{[^}]*?path\s*=\s*\"([^\"]+)\"", obs_source, re.DOTALL)
    assert paths, "http_check 의 path 를 찾지 못했다"
    assert set(paths) == {"/healthz"}, f"업타임 체크가 치는 경로: {sorted(set(paths))}"


def test_the_uptime_host_variable_rejects_a_scheme() -> None:
    """⚠️ `https://` 를 붙여 넘기면 체크가 만들어지고 **항상 실패**한다.

    그 실패는 실제 장애와 글자 하나 다르지 않으므로, 사람이 며칠 뒤에야 설정 실수를
    의심하게 된다. 그래서 값이 들어오는 자리에서 막는다.
    """
    source = OBS_VARIABLES.read_text(encoding="utf-8")
    block = source[source.index('variable "api_host"') :]
    block = block[: block.index("\nvariable ") if "\nvariable " in block else len(block)]
    assert "validation" in block, "api_host 에 검증이 없다"
    assert "://" in block, "스킴을 거르는 조건이 없다"


def test_the_notification_channel_can_actually_publish(obs_source: str) -> None:
    """🔴 이 바인딩이 없으면 채널이 **만들어지고 나서 조용히 아무것도 보내지 않는다.**

    알림 정책도 서고 채널도 서는데 메시지만 안 간다. 콘솔에서는 정상으로 보인다.
    """
    assert "gcp-sa-monitoring-notification" in obs_source, (
        "모니터링 서비스 에이전트에게 publish 권한을 주지 않았다."
    )
    assert "roles/pubsub.publisher" in obs_source


def test_no_alert_policy_is_left_without_a_channel(obs_source: str) -> None:
    """알림 정책마다 채널이 붙어 있는가.

    채널 없는 정책은 콘솔에만 뜨고 아무도 깨우지 않는다.
    """
    policies = re.findall(
        r'resource "google_monitoring_alert_policy" "(\w+)" \{(.*?)\n\}',
        obs_source,
        re.DOTALL,
    )
    assert policies, "알림 정책을 찾지 못했다"
    channelless = [name for name, body in policies if "notification_channels" not in body]
    assert not channelless, f"채널이 없는 알림 정책: {channelless}"


def _local_block(source: str, name: str) -> str:
    """`locals` 안의 한 항목을 중괄호 균형으로 잘라 낸다."""
    marker = f"\n  {name} = {{"
    assert marker in source, f"locals.{name} 을 찾지 못했다"
    start = source.index(marker) + len(marker) - 1
    depth = 0
    for index in range(start, len(source)):
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
            if depth == 0:
                return source[start : index + 1]
    raise AssertionError(f"locals.{name} 의 끝을 찾지 못했다")
