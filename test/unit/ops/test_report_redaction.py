"""이슈 본문에 원문 로그와 PII 가 실리지 않는다 (PLAN_62 Phase 5 · `pii_policy: redacted_only`).

## 🔴 이 경계는 되돌릴 수 없다

이슈 본문은 **레포 밖**이다. 한 번 실린 개인정보는 GitHub 의 이슈 이력·알림 메일·검색
인덱스에 남고, 이슈를 지워도 그 사본들은 남는다.

## 🔒 마스킹만으로는 부족하다: 슬롯 자체를 두지 않는다

`.infra/spec.md` 의 정책은 *"원문 로그 본문 금지, 참조 링크만"* 이다. 이것은 마스킹보다
강한 요구다. 마스킹은 **아는 패턴**만 가리므로, 로그 본문을 싣는 슬롯이 있는 한 그 슬롯이
언젠가 모르는 형태의 개인정보를 나른다.

그래서 이 파일은 두 가지를 함께 본다.

1. 렌더링된 본문에 PII 패턴이 없다 (**결과**)
2. 본문을 만드는 함수에 로그 본문·스택트레이스 슬롯이 **없다** (**구조**)

⚠️ 1번만 보는 테스트는 슬롯이 생겨도 통과한다 — 테스트가 준 값에 마침 PII 가 없으면
그만이기 때문이다.
"""

from __future__ import annotations

import inspect
from datetime import UTC, datetime

import pytest
from src.domain.ops import defect as defect_module
from src.domain.ops.defect import DefectSignal, issue_body, issue_title

_PII_SAMPLES = (
    "hong@example.com",
    "sk-abcdefghijklmnop",
    "901231-1234567",
    "010-1234-5678",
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


@pytest.mark.parametrize("secret", _PII_SAMPLES)
def test_pii_in_the_error_group_never_reaches_the_body(secret: str) -> None:
    """🔴 `error_group` 은 외부(Error Reporting)가 만든 문자열이라 무엇이든 들어올 수 있다."""
    body = issue_body(_signal(error_group=f"KeyError: {secret} not found"))
    assert secret not in body, body


@pytest.mark.parametrize("secret", _PII_SAMPLES)
def test_pii_in_the_detail_link_never_reaches_the_body(secret: str) -> None:
    """⚠️ 링크는 안전해 보이지만 질의 문자열에 필터가 실린다.

    로그 탐색 링크는 대개 필터를 포함하고, 그 필터가 사람을 특정할 수 있다.
    """
    body = issue_body(_signal(detail_ref=f"https://console.example/logs?q={secret}"))
    assert secret not in body, body


@pytest.mark.parametrize("secret", _PII_SAMPLES)
def test_pii_never_reaches_the_title(secret: str) -> None:
    """제목은 알림 메일 제목줄에 그대로 실린다. 본문보다 넓게 퍼진다."""
    title = issue_title(_signal(error_group=f"KeyError: {secret}"))
    assert secret not in title, title


def test_the_body_has_no_slot_for_a_log_body_or_stack_trace() -> None:
    """🔒 **구조**를 본다. 결과만 보는 검사는 슬롯이 생겨도 통과한다.

    `DefectSignal` 에 로그 본문을 담을 필드가 없어야 한다. 필드가 없으면 그 값을 옮기려는
    사람이 먼저 이 테스트를 지나가야 한다.
    """
    fields = set(DefectSignal.__dataclass_fields__)
    forbidden = {
        "message",
        "log_body",
        "payload",
        "stack_trace",
        "stacktrace",
        "traceback",
        "exception",
        "raw",
        "body",
    }
    leaked = sorted(fields & forbidden)
    assert not leaked, (
        f"결함 신호가 원문을 담는 필드를 갖고 있다: {leaked}\n"
        "정책은 `redacted_only` 이고, 그것은 마스킹이 아니라 **슬롯 부재**를 뜻한다."
    )


def test_the_body_is_built_only_from_allowlisted_fields() -> None:
    """본문 렌더러가 신호의 필드를 통째로 쏟아 내지 않는가.

    ⚠️ `dataclasses.asdict` 나 `__dict__` 로 전부 쏟으면, 나중에 필드가 하나 늘 때
    **아무도 검토하지 않은 채** 그것이 레포 밖으로 나간다.
    """
    source = inspect.getsource(issue_body)
    for leak in ("asdict(", "__dict__", "vars("):
        assert leak not in source, (
            f"`issue_body` 가 {leak} 로 필드를 통째로 렌더링한다. "
            "필드를 하나씩 명시해라 — 새 필드가 검토 없이 나가는 것을 막는 유일한 방법이다."
        )


def test_every_rendered_string_passes_through_the_redactor() -> None:
    """🔒 렌더러가 도메인의 마스킹을 쓰는가.

    자체 마스킹을 새로 적으면 사본이 둘이 되고, 그중 하나는 언젠가 낡는다.
    """
    source = inspect.getsource(defect_module)
    assert "redact_sensitive_text" in source, (
        "도메인의 마스킹을 쓰지 않는다. 목록이 둘이 되면 한쪽이 조용히 낡는다."
    )


def test_a_very_long_error_group_is_capped() -> None:
    """⚠️ 외부가 만든 문자열이라 길이 상한이 없다.

    상한이 없으면 이슈 하나가 수십 KB가 되고, 그 안에 무엇이 들어 있는지 사람이 확인하지
    못한다. 확인되지 않는 본문은 곧 정책이 없는 본문이다.
    """
    body = issue_body(_signal(error_group="x" * 5000))
    assert len(body) < 2000, len(body)


def test_the_body_records_the_revision_as_a_fact_not_as_a_key() -> None:
    """D-010: 리비전은 dedupe 키에서 빠지지만 **본문에는 남는다.**

    어느 리비전에서 났는지는 진단에 필요하다. 키에 넣지 않는 것과 기록하지 않는 것은 다르다.
    """
    assert "abc123" in issue_body(_signal(revision="abc123"))


def test_the_body_links_to_the_detail_instead_of_quoting_it() -> None:
    signal = _signal()
    body = issue_body(signal)
    assert signal.detail_ref in body, "탐색 링크가 없으면 사람이 원문을 찾을 방법이 없다"
