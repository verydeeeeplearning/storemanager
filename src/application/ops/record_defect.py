"""결함 신호 하나를 원장에 기록한다 (PLAN_62 Phase 5 · `.infra` D-002).

## 🔴 at-least-once 아래에서 멱등해야 한다

`.infra/spec.md` D-002 가 `delivery: at-least-once` 로 정했다. 즉 **같은 알림이 두 번 이상
온다.** 이 use case 가 멱등하지 않으면 두 가지가 깨진다.

1. 같은 결함으로 항목이 여러 개 열려 원장이 원장이 아니게 된다
2. Phase 6 의 자동 대응이 그 항목들에 **중복 PR** 을 연다

멱등성은 두 겹이다.

- **항목**: 지문으로 조회해 있으면 새로 열지 않는다
- **재발 기록**: `event_id` 로 이미 기록된 사건이면 다시 적지 않는다

⚠️ 첫째만으로는 부족하다. 재전송이 항목을 새로 만들지는 않지만, 같은 발생 기록을 본문에
무한히 쌓는다. 그것은 이슈 중복만큼 시끄럽고 진단을 방해한다.

## 🔒 미러 실패가 기록을 되돌리지 않는다

미러는 알림이지 원장이 아니다. 채팅이 죽어 있다고 결함 기록이 사라지면, 정작 사람이
나중에 볼 곳이 비어 있게 된다.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from src.domain.ops.defect import (
    DefectSignal,
    DefectState,
    issue_body,
    issue_labels,
    issue_title,
    next_state,
    occurrence_note,
)
from src.domain.ops.ports import DefectLedgerPort, DefectMirrorPort, LedgerEntry

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class RecordDefectResult:
    """무슨 일이 일어났는가.

    `duplicate=True` 는 **정상**이다. at-least-once 전달에서 재전송은 예외가 아니라 예상된
    입력이고, 그때 아무것도 쓰지 않은 것이 옳은 동작이다.
    """

    entry: LedgerEntry
    opened: bool
    reopened: bool
    duplicate: bool


class RecordDefect:
    """결함 신호를 원장에 반영한다."""

    def __init__(
        self,
        ledger: DefectLedgerPort,
        mirror: DefectMirrorPort | None = None,
    ) -> None:
        self._ledger = ledger
        self._mirror = mirror

    def execute(self, signal: DefectSignal) -> RecordDefectResult:
        existing = self._ledger.find(signal.fingerprint)

        if existing is None:
            entry = self._ledger.open_entry(
                fingerprint=signal.fingerprint,
                # 🔴 항목을 연 사건도 **기록된 것**이어야 한다. 안 그러면 첫 재전송이
                #    새 발생으로 잡히고, 해소된 항목이라면 그것이 재오픈까지 한다.
                event_id=signal.event_id,
                title=issue_title(signal),
                body=issue_body(signal),
                labels=issue_labels(signal),
            )
            self._announce(entry, f"새 결함: {issue_title(signal)}")
            return RecordDefectResult(entry=entry, opened=True, reopened=False, duplicate=False)

        # 🔒 재발 기록을 **먼저** 시도한다. 이미 기록된 사건이면 상태도 건드리지 않는다.
        #    순서를 뒤집으면 재전송이 해소된 항목을 다시 열어 버린다.
        recorded = self._ledger.append_occurrence(
            existing,
            event_id=signal.event_id,
            note=occurrence_note(signal),
        )
        if not recorded:
            return RecordDefectResult(entry=existing, opened=False, reopened=False, duplicate=True)

        target = next_state(existing.state)
        if target is DefectState.REOPENED and existing.state is not DefectState.REOPENED:
            entry = self._ledger.reopen_entry(existing, note=occurrence_note(signal))
            self._announce(entry, f"재발: {issue_title(signal)}")
            return RecordDefectResult(entry=entry, opened=False, reopened=True, duplicate=False)

        # 이미 열려 있다. 사람이 옮겨 둔 분류(`triaged`·`in_progress`)를 되돌리지 않는다.
        return RecordDefectResult(entry=existing, opened=False, reopened=False, duplicate=False)

    def _announce(self, entry: LedgerEntry, headline: str) -> None:
        """미러에 알린다. 실패해도 기록을 되돌리지 않는다.

        ⚠️ 실패를 삼키되 **조용히는 아니다.** 미러가 계속 죽어 있으면 사람이 알림을 못 받는
        상태가 지속되는데, 로그가 없으면 그것이 "결함이 없다" 와 구별되지 않는다.
        """
        if self._mirror is None:
            return
        try:
            self._mirror.announce(entry, headline=headline)
        except Exception:  # noqa: BLE001 (미러는 원장이 아니다)
            _log.exception(
                "defect mirror announce failed",
                extra={"event": "ops_mirror_failed", "defect_fingerprint": entry.fingerprint},
            )
