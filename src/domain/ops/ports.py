"""운영 결함 원장의 포트 계약 (PLAN_62 Phase 5 · `.infra` D-001·D-003).

## 🔴 왜 제품 포트 표면과 분리하는가

`src/domain/interfaces/ports/` 는 제품 capability 의 계약 표면이고, 그 표면을 소비하는 것은
테넌트 RLS 컨텍스트 위에서 도는 런타임이다. `.infra/spec.md` D-003 의 결정은 운영 자동화를
그 런타임과 **분리**하는 것이었고, 그 분리의 이유가 실질적이다: 이슈 트래커 자격증명이
제품 서비스 계정에 닿으면 안 된다.

포트를 같은 표면에 두면 그 경계가 등록부 수준에서 사라진다. 그래서 여기 따로 산다.

## 🔒 멱등성은 어댑터가 아니라 **계약**이 요구한다

`append_occurrence` 가 `bool` 을 돌려주는 것이 그 계약이다. 이미 기록된 사건이면 False 다.
어댑터가 알아서 잘하기를 바라는 대신, 호출자가 그 사실을 알 수 있게 만든다.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from src.domain.ops.defect import DefectState


@dataclass(frozen=True)
class LedgerEntry:
    """원장에 실재하는 항목 하나.

    `ref` 는 어댑터가 정하는 불투명 식별자다(GitHub 이면 이슈 번호). 도메인은 그 형식을
    알지 않는다.
    """

    ref: str
    fingerprint: str
    state: DefectState
    url: str | None = None


class DefectLedgerPort(Protocol):
    """결함 원장. 단일 출처이고 상태 전이를 기록한다."""

    def find(self, fingerprint: str) -> LedgerEntry | None:
        """지문으로 기존 항목을 찾는다. 없으면 None."""
        ...

    def open_entry(
        self,
        *,
        fingerprint: str,
        event_id: str,
        title: str,
        body: str,
        labels: Sequence[str],
    ) -> LedgerEntry:
        """새 항목을 연다.

        🔴 **`event_id` 를 함께 기록해야 한다.** 이것을 빠뜨리면 항목을 연 그 사건이
        "아직 기록되지 않은 것" 으로 남아, **첫 재전송**이 새 발생으로 잡힌다. at-least-once
        에서 첫 재전송이야말로 가장 흔한 입력이므로, 그 구멍은 거의 항상 열린다.

        ⚠️ 실제로 이 구멍을 한 번 냈고 `test_a_redelivered_alert_does_not_reopen_a_resolved_entry`
        가 잡았다. 재전송이 사람이 닫아 둔 항목을 다시 열었다.
        """
        ...

    def reopen_entry(self, entry: LedgerEntry, *, note: str) -> LedgerEntry:
        """해소된 항목을 다시 연다.

        🔒 새 항목을 만들지 않는다. 만들면 같은 결함의 이력이 둘로 갈린다.
        """
        ...

    def append_occurrence(self, entry: LedgerEntry, *, event_id: str, note: str) -> bool:
        """재발을 기록한다. **이미 기록된 `event_id` 면 아무것도 쓰지 않고 False.**

        🔴 이 반환값이 at-least-once 계약의 접점이다(D-002). 같은 알림이 두 번 오면
        두 번째는 False 여야 한다.
        """
        ...


class DefectMirrorPort(Protocol):
    """알림 미러.

    ⚠️ **원장이 아니다.** 미러는 사람에게 알리는 곳이고 상태를 소유하지 않는다. 미러가
    실패해도 원장 기록은 성립해야 한다.
    """

    def announce(self, entry: LedgerEntry, *, headline: str) -> None: ...
