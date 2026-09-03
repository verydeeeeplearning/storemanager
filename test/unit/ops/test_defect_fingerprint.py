"""결함 원장이 at-least-once 전달 아래에서 멱등하다 (PLAN_62 Phase 5 · D-002/D-010).

## 🔴 멱등성이 이 Phase 의 핵심이다

`.infra/spec.md` D-002 가 `delivery: at-least-once` 로 정했다. 즉 **같은 알림이 두 번 이상
온다.** 리포터가 멱등하지 않으면 두 가지가 깨진다.

1. 같은 결함으로 이슈가 여러 개 열린다. 원장이 원장이 아니게 된다.
2. Phase 6 의 자동 대응이 그 이슈들에 **중복 PR** 을 연다.

## 🔴 리비전을 dedupe 키에 넣지 않는다 (D-010)

넣으면 배포마다 같은 버그가 **새 이슈**로 열린다. 그리고 그 증상은 "잘 동작하는 리포터"
처럼 보인다 — 이슈는 계속 만들어지므로 아무것도 실패하지 않는다. 재발은 **재오픈**으로,
"어느 리비전에서 몇 번" 은 본문 누적으로 표현한다.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from src.domain.ops.defect import (
    DefectSignal,
    DefectState,
    UnrecognizedAlert,
    fingerprint,
    issue_labels,
    next_state,
    normalize_alert,
)


def _signal(**overrides: object) -> DefectSignal:
    base: dict[str, object] = {
        "service": "storeos-api",
        "error_group": "ValueError: tenant scope missing",
        "severity": "ERROR",
        "revision": "abc123",
        "occurred_at": datetime(2026, 9, 3, 12, 0, tzinfo=UTC),
        "event_id": "evt-1",
        "detail_ref": "https://console.cloud.google.com/logs/query;x=1",
    }
    base.update(overrides)
    return DefectSignal(**base)  # type: ignore[arg-type]


# ── fingerprint ──────────────────────────────────────────────────────────────
def test_the_same_service_and_error_group_give_the_same_fingerprint() -> None:
    first = fingerprint(service="storeos-api", error_group="ValueError: x")
    second = fingerprint(service="storeos-api", error_group="ValueError: x")
    assert first == second


def test_a_different_error_group_gives_a_different_fingerprint() -> None:
    assert fingerprint(service="storeos-api", error_group="A") != fingerprint(
        service="storeos-api", error_group="B"
    )


def test_a_different_service_gives_a_different_fingerprint() -> None:
    """같은 예외가 api 와 worker 에서 나면 **다른 결함**이다. 원인도 조치도 다르다."""
    assert fingerprint(service="storeos-api", error_group="A") != fingerprint(
        service="storeos-worker", error_group="A"
    )


def test_the_revision_is_not_part_of_the_key() -> None:
    """🔴 D-010 의 핵심.

    리비전을 넣으면 배포마다 같은 버그가 새 이슈로 열리고, 그것은 **잘 도는 리포터처럼
    보인다** — 이슈가 계속 만들어지므로 아무것도 실패하지 않는다.
    """
    old = _signal(revision="v1")
    new = _signal(revision="v2")
    assert old.fingerprint == new.fingerprint


def test_the_fingerprint_survives_field_separator_collisions() -> None:
    """⚠️ 두 필드를 그냥 이어 붙이면 서로 다른 쌍이 같은 키가 된다.

    `("ab", "c")` 와 `("a", "bc")` 가 충돌하면 무관한 두 결함이 한 이슈로 합쳐지고,
    그 합쳐짐은 아무 오류도 내지 않는다.
    """
    assert fingerprint(service="ab", error_group="c") != fingerprint(service="a", error_group="bc")


def test_the_fingerprint_is_a_short_stable_hex() -> None:
    """라벨에 실리므로 짧고 라벨 문법에 안전해야 한다."""
    value = fingerprint(service="storeos-api", error_group="ValueError: x")
    assert len(value) == 16
    assert all(char in "0123456789abcdef" for char in value)


def test_the_label_carries_the_fingerprint() -> None:
    labels = issue_labels(_signal())
    assert f"defect:{_signal().fingerprint}" in labels
    # 사람이 걸러 볼 수 있도록 서비스도 라벨로 남긴다.
    assert "service:storeos-api" in labels


# ── 상태 전이 ────────────────────────────────────────────────────────────────
def test_a_new_defect_opens() -> None:
    assert next_state(None) is DefectState.OPEN


def test_a_recurrence_while_open_stays_open() -> None:
    """열려 있는 이슈에 같은 결함이 또 오면 상태를 흔들지 않는다.

    ⚠️ 사람이 `triaged`·`in_progress` 로 옮겨 둔 것을 신호가 `open` 으로 되돌리면
    분류 작업이 매번 지워진다.
    """
    for state in (DefectState.OPEN, DefectState.TRIAGED, DefectState.IN_PROGRESS):
        assert next_state(state) is state


def test_a_recurrence_after_resolution_reopens() -> None:
    assert next_state(DefectState.RESOLVED) is DefectState.REOPENED


def test_a_recurrence_while_reopened_stays_reopened() -> None:
    assert next_state(DefectState.REOPENED) is DefectState.REOPENED


# ── 알림 정규화 ──────────────────────────────────────────────────────────────
_ALERT = {
    "incident": {
        "incident_id": "0.abcdef",
        "resource": {"labels": {"service_name": "storeos-api", "revision_name": "api-00042"}},
        "policy_name": "[Store OS] api_5xx",
        "condition_name": "api 서비스의 5xx 응답",
        "started_at": 1788000000,
        "url": "https://console.cloud.google.com/monitoring/alerting/incidents/0.abcdef",
        "state": "OPEN",
    }
}


def test_a_monitoring_alert_becomes_a_signal() -> None:
    signal = normalize_alert(_ALERT)
    assert signal.service == "storeos-api"
    assert signal.revision == "api-00042"
    assert signal.event_id == "0.abcdef"
    assert signal.error_group == "api 서비스의 5xx 응답"


def test_the_event_id_comes_from_the_incident_not_from_the_clock() -> None:
    """🔴 재전송을 알아보려면 **보낸 쪽이 준 식별자**를 써야 한다.

    수신 시각이나 uuid4 로 만들면 같은 알림의 재전송이 매번 새 사건이 되고, 그러면
    at-least-once 아래에서 본문에 같은 발생 기록이 무한히 쌓인다.
    """
    assert normalize_alert(_ALERT).event_id == normalize_alert(_ALERT).event_id


@pytest.mark.parametrize(
    "payload",
    [{}, {"incident": {}}, {"incident": {"incident_id": "x"}}, {"nope": 1}],
    ids=["empty", "no-fields", "no-resource", "wrong-shape"],
)
def test_an_unrecognized_payload_raises_instead_of_inventing_a_defect(payload: dict) -> None:
    """🔒 못 읽는 페이로드에서 결함을 **지어내지 않는다.**

    지어내면 원장에 재현 불가능한 이슈가 쌓이고, 그것은 Phase 6 의 자동 대응이 손댈
    대상이 된다. 반대로 조용히 버리면 진짜 알림이 사라져도 아무도 모른다. 그래서 예외로
    올리고, 릴레이가 그것을 구조화 오류로 남긴다.
    """
    with pytest.raises(UnrecognizedAlert):
        normalize_alert(payload)


def test_a_closed_incident_is_not_a_defect() -> None:
    """알림 해제 통지로 이슈를 열지 않는다."""
    closed = {"incident": {**_ALERT["incident"], "state": "CLOSED"}}
    with pytest.raises(UnrecognizedAlert):
        normalize_alert(closed)
