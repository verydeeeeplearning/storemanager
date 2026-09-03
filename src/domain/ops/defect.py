"""운영 결함의 순수 규칙 (PLAN_62 Phase 5 · `.infra` D-001·D-002·D-010).

## 이 모듈이 소유하는 것

결함의 **동일성**(fingerprint), **상태 전이**, 그리고 원장에 실릴 **본문의 모양**이다.
셋 다 외부 의존이 없는 순수 규칙이므로 도메인에 산다.

## 🔴 왜 제품 포트 표면(`src/domain/interfaces/ports/`)에 두지 않는가

`.infra/spec.md` D-003 의 요지가 **제품 런타임과 운영 자동화의 분리**다. 제품의 capability
포트 표면에 운영 어휘를 섞으면 그 경계가 등록부 수준에서 사라진다. 운영 포트는
`src/domain/ops/ports.py` 가 따로 소유한다.

## 🔒 dedupe 키에 리비전을 넣지 않는다 (D-010)

넣으면 배포마다 같은 버그가 **새 이슈**로 열린다. 그리고 그 증상은 "잘 도는 리포터" 처럼
보인다. 이슈가 계속 만들어지므로 아무것도 실패하지 않는다. 재발은 **재오픈**으로,
"어느 리비전에서 몇 번" 은 본문 누적으로 표현한다.

## 🔒 본문 정책은 마스킹이 아니라 **슬롯 부재**다

`pii_policy: redacted_only` 는 *"원문 로그 본문 금지, 참조 링크만"* 이다. 마스킹은 아는
패턴만 가리므로, 로그 본문을 담는 슬롯이 있는 한 그 슬롯이 언젠가 모르는 형태의 개인정보를
나른다. 그래서 `DefectSignal` 에는 본문·스택트레이스 필드가 **없다.** 있는 것은 링크뿐이다.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from hashlib import sha256
from typing import Any

from src.domain.services.observability import redact_sensitive_text

#: 외부 문자열의 길이 상한. 상한이 없으면 이슈 하나가 수십 KB 가 되고, 그 안에 무엇이
#: 들어 있는지 사람이 확인하지 못한다. 확인되지 않는 본문은 곧 정책이 없는 본문이다.
MAX_FIELD_LENGTH = 200

#: fingerprint 를 라벨에 싣기 위한 접두사.
DEFECT_LABEL_PREFIX = "defect:"
SERVICE_LABEL_PREFIX = "service:"


class UnrecognizedAlert(ValueError):
    """알림 페이로드에서 결함을 읽어 내지 못했다.

    🔒 조용히 버리지 않고 올린다. 버리면 진짜 알림이 사라져도 아무도 모른다. 반대로 결함을
    지어내면 재현 불가능한 이슈가 원장에 쌓이고 Phase 6 의 자동 대응이 그것을 손댄다.
    """


class DefectState(StrEnum):
    """`report.sink.state_machine` (`.infra/spec.md`)."""

    OPEN = "open"
    TRIAGED = "triaged"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    REOPENED = "reopened"


def _clip(value: str) -> str:
    """외부 문자열을 마스킹하고 길이를 자른다.

    ⚠️ 순서가 중요하다. 자른 **뒤** 마스킹하면 잘린 자리에서 패턴이 깨져 통과할 수 있다.
    """
    masked = redact_sensitive_text(value.strip())
    if len(masked) <= MAX_FIELD_LENGTH:
        return masked
    return masked[: MAX_FIELD_LENGTH - 1] + "…"


@dataclass(frozen=True)
class DefectSignal:
    """정규화된 결함 신호.

    ⚠️ **로그 본문·스택트레이스를 담는 필드가 없다.** 그것이 정책이다(위 머리말 참조).
    필드를 더하려는 사람은 `test_the_body_has_no_slot_for_a_log_body_or_stack_trace` 를
    먼저 지나가야 한다.
    """

    service: str
    error_group: str
    severity: str
    occurred_at: datetime
    event_id: str
    revision: str | None = None
    detail_ref: str | None = None

    @property
    def fingerprint(self) -> str:
        return fingerprint(service=self.service, error_group=self.error_group)


def fingerprint(*, service: str, error_group: str) -> str:
    """`(service, error_group)` 의 안정 해시 (D-010).

    🔒 리비전은 들어가지 않는다. 위 머리말 참조.

    ⚠️ 두 필드를 그냥 이어 붙이지 않는다. `("ab","c")` 와 `("a","bc")` 가 같은 키가 되면
    무관한 두 결함이 한 이슈로 합쳐지고, 그 합쳐짐은 아무 오류도 내지 않는다. 필드에 나올
    수 없는 널 바이트로 가른다.
    """
    material = f"{service}\x00{error_group}".encode()
    return sha256(material).hexdigest()[:16]


def next_state(current: DefectState | None) -> DefectState:
    """같은 결함이 또 왔을 때의 다음 상태.

    ⚠️ 열려 있는 것을 `open` 으로 되돌리지 않는다. 사람이 `triaged`·`in_progress` 로 옮겨
    둔 분류가 신호가 올 때마다 지워지면, 분류 작업 자체가 무의미해진다.
    """
    if current is None:
        return DefectState.OPEN
    if current is DefectState.RESOLVED:
        return DefectState.REOPENED
    return current


def issue_labels(signal: DefectSignal) -> tuple[str, ...]:
    """원장 항목에 붙는 라벨.

    🔒 fingerprint 라벨이 멱등 upsert 의 조회 키다. 사람이 지우면 중복 제거가 무너지므로
    라벨 설명에 그 사실을 적어 두는 것이 좋다.
    """
    return (
        f"{DEFECT_LABEL_PREFIX}{signal.fingerprint}",
        f"{SERVICE_LABEL_PREFIX}{signal.service}",
    )


def issue_title(signal: DefectSignal) -> str:
    """원장 항목 제목.

    🔴 제목은 알림 메일의 제목줄에 그대로 실려 본문보다 넓게 퍼진다. 마스킹을 본문과 같은
    강도로 건다.
    """
    return f"[{_clip(signal.service)}] {_clip(signal.error_group)}"


def issue_body(signal: DefectSignal) -> str:
    """원장 항목 본문.

    🔒 **필드를 하나씩 명시한다.** `asdict` 로 쏟으면 나중에 필드가 하나 늘 때 아무도
    검토하지 않은 채 그것이 레포 밖으로 나간다.
    """
    lines = [
        f"- 서비스: `{_clip(signal.service)}`",
        f"- 오류 그룹: `{_clip(signal.error_group)}`",
        f"- 심각도: `{_clip(signal.severity)}`",
        f"- 지문: `{signal.fingerprint}`",
        f"- 최초 관측: {signal.occurred_at.isoformat()}",
    ]
    if signal.revision:
        # D-010: 키에서는 빼되 **사실로는 남긴다.** 키에 안 넣는 것과 기록하지 않는 것은 다르다.
        lines.append(f"- 리비전: `{_clip(signal.revision)}`")
    if signal.detail_ref:
        lines.append(f"- 원문 탐색: {_clip(signal.detail_ref)}")
    lines.append("")
    lines.append("> 원문 로그와 스택트레이스는 이 본문에 싣지 않는다(`pii_policy: redacted_only`).")
    lines.append("> 위 링크에서 확인한다.")
    return "\n".join(lines)


def occurrence_note(signal: DefectSignal) -> str:
    """재발 기록. 이슈를 새로 열지 않고 본문에 누적한다."""
    parts = [f"재발 {signal.occurred_at.isoformat()}"]
    if signal.revision:
        parts.append(f"리비전 `{_clip(signal.revision)}`")
    return " · ".join(parts)


def _incident(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    incident = payload.get("incident")
    if not isinstance(incident, Mapping):
        raise UnrecognizedAlert("payload has no incident object")
    return incident


def normalize_alert(payload: Mapping[str, Any]) -> DefectSignal:
    """Cloud Monitoring 알림 페이로드를 결함 신호로 옮긴다.

    🔒 **`event_id` 는 보낸 쪽이 준 식별자다.** 수신 시각이나 새 uuid 로 만들면 같은 알림의
    재전송이 매번 새 사건이 되고, at-least-once 아래에서 같은 발생 기록이 무한히 쌓인다.

    🔒 **해제 통지로 이슈를 열지 않는다.** `state` 가 OPEN 인 것만 결함이다.
    """
    incident = _incident(payload)

    state = str(incident.get("state", "")).upper()
    if state and state != "OPEN":
        raise UnrecognizedAlert(f"incident state is {state!r}, not OPEN")

    event_id = str(incident.get("incident_id") or "").strip()
    if not event_id:
        raise UnrecognizedAlert("incident has no incident_id")

    resource = incident.get("resource")
    labels = resource.get("labels") if isinstance(resource, Mapping) else None
    if not isinstance(labels, Mapping):
        raise UnrecognizedAlert("incident has no resource labels")

    service = str(labels.get("service_name") or labels.get("job_name") or "").strip()
    if not service:
        raise UnrecognizedAlert("incident has no service or job name")

    error_group = str(incident.get("condition_name") or incident.get("policy_name") or "").strip()
    if not error_group:
        raise UnrecognizedAlert("incident has no condition or policy name")

    started = incident.get("started_at")
    occurred_at = (
        datetime.fromtimestamp(int(started), tz=UTC)
        if isinstance(started, int | float)
        else datetime.now(tz=UTC)
    )

    revision = str(labels.get("revision_name") or "").strip() or None
    detail_ref = str(incident.get("url") or "").strip() or None

    return DefectSignal(
        service=service,
        error_group=error_group,
        severity=str(incident.get("severity") or "ERROR"),
        occurred_at=occurred_at,
        event_id=event_id,
        revision=revision,
        detail_ref=detail_ref,
    )
