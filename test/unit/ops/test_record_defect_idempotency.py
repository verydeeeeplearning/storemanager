"""같은 알림이 여러 번 와도 원장이 하나다 (PLAN_62 Phase 5 · `.infra` D-002).

## 🔴 재전송은 예외가 아니라 **예상된 입력**이다

`delivery: at-least-once` 는 "드물게 두 번 올 수도 있다" 가 아니라 "두 번 온다" 는 계약이다.
그러므로 이 파일의 테스트들은 오류 처리 테스트가 아니라 **정상 경로 테스트**다.

## 멱등성이 두 겹인 이유

- **항목**: 지문으로 조회해 있으면 새로 열지 않는다
- **재발 기록**: `event_id` 로 이미 기록된 사건이면 다시 적지 않는다

⚠️ 첫째만 있으면 항목은 하나지만 같은 발생 기록이 본문에 무한히 쌓인다. 이슈 개수만 세는
테스트는 그 상태를 **통과시킨다.**
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

import pytest
from src.application.ops.record_defect import RecordDefect
from src.domain.ops.defect import DefectSignal, DefectState
from src.domain.ops.ports import LedgerEntry


class FakeLedger:
    """메모리 원장. 실제 어댑터가 생기면 fixture 만 교체한다."""

    def __init__(self) -> None:
        self.entries: dict[str, LedgerEntry] = {}
        self.notes: dict[str, list[str]] = {}
        self.seen_events: dict[str, set[str]] = {}
        self.open_calls = 0
        self.reopen_calls = 0

    def find(self, fingerprint: str) -> LedgerEntry | None:
        return self.entries.get(fingerprint)

    def open_entry(
        self,
        *,
        fingerprint: str,
        event_id: str,
        title: str,
        body: str,
        labels: Sequence[str],
    ) -> LedgerEntry:
        self.open_calls += 1
        entry = LedgerEntry(
            ref=f"#{len(self.entries) + 1}", fingerprint=fingerprint, state=DefectState.OPEN
        )
        self.entries[fingerprint] = entry
        self.notes[fingerprint] = [body]
        # 🔒 항목을 연 사건을 **기록된 것**으로 둔다. 실제 어댑터도 같아야 한다.
        self.seen_events[fingerprint] = {event_id}
        return entry

    def reopen_entry(self, entry: LedgerEntry, *, note: str) -> LedgerEntry:
        self.reopen_calls += 1
        reopened = LedgerEntry(
            ref=entry.ref, fingerprint=entry.fingerprint, state=DefectState.REOPENED
        )
        self.entries[entry.fingerprint] = reopened
        self.notes[entry.fingerprint].append(note)
        return reopened

    def append_occurrence(self, entry: LedgerEntry, *, event_id: str, note: str) -> bool:
        seen = self.seen_events.setdefault(entry.fingerprint, set())
        if event_id in seen:
            return False
        seen.add(event_id)
        self.notes.setdefault(entry.fingerprint, []).append(note)
        return True

    def resolve(self, fingerprint: str) -> None:
        """사람이 이슈를 닫은 것을 흉내 낸다."""
        entry = self.entries[fingerprint]
        self.entries[fingerprint] = LedgerEntry(
            ref=entry.ref, fingerprint=fingerprint, state=DefectState.RESOLVED
        )

    def set_state(self, fingerprint: str, state: DefectState) -> None:
        entry = self.entries[fingerprint]
        self.entries[fingerprint] = LedgerEntry(ref=entry.ref, fingerprint=fingerprint, state=state)


class ExplodingMirror:
    def announce(self, entry: LedgerEntry, *, headline: str) -> None:
        raise RuntimeError("chat is down")


class RecordingMirror:
    def __init__(self) -> None:
        self.headlines: list[str] = []

    def announce(self, entry: LedgerEntry, *, headline: str) -> None:
        self.headlines.append(headline)


def _signal(*, event_id: str = "evt-1", **overrides: object) -> DefectSignal:
    base: dict[str, object] = {
        "service": "storeos-api",
        "error_group": "ValueError: tenant scope missing",
        "severity": "ERROR",
        "revision": "abc123",
        "occurred_at": datetime(2026, 9, 3, 12, 0, tzinfo=UTC),
        "event_id": event_id,
    }
    base.update(overrides)
    return DefectSignal(**base)  # type: ignore[arg-type]


@pytest.fixture
def ledger() -> FakeLedger:
    return FakeLedger()


# ── 항목 멱등성 ──────────────────────────────────────────────────────────────
def test_the_same_alert_delivered_ten_times_opens_one_entry(ledger: FakeLedger) -> None:
    """🔴 품질 게이트가 요구하는 것: 같은 오류 10회에 이슈 1개."""
    use_case = RecordDefect(ledger)
    results = [use_case.execute(_signal()) for _ in range(10)]

    assert ledger.open_calls == 1
    assert len(ledger.entries) == 1
    assert sum(1 for result in results if result.opened) == 1
    assert sum(1 for result in results if result.duplicate) == 9


def test_a_redelivery_writes_nothing_at_all(ledger: FakeLedger) -> None:
    """⚠️ 이슈 개수만 세는 테스트는 **본문이 무한히 자라는 상태를 통과시킨다.**"""
    use_case = RecordDefect(ledger)
    use_case.execute(_signal())
    notes_after_first = list(ledger.notes["".join(ledger.entries)])

    use_case.execute(_signal())
    assert list(ledger.notes["".join(ledger.entries)]) == notes_after_first


def test_distinct_occurrences_are_recorded_separately(ledger: FakeLedger) -> None:
    """다른 사건은 기록된다. 멱등성이 **정보 손실**이 되면 안 된다."""
    use_case = RecordDefect(ledger)
    use_case.execute(_signal(event_id="evt-1"))
    use_case.execute(_signal(event_id="evt-2"))

    fingerprint = next(iter(ledger.entries))
    assert ledger.open_calls == 1
    # 최초 본문 1 + 재발 기록 1
    assert len(ledger.notes[fingerprint]) == 2


def test_a_different_revision_does_not_open_a_second_entry(ledger: FakeLedger) -> None:
    """🔴 D-010. 리비전이 키에 들어갔다면 여기서 두 개가 열린다."""
    use_case = RecordDefect(ledger)
    use_case.execute(_signal(event_id="evt-1", revision="v1"))
    use_case.execute(_signal(event_id="evt-2", revision="v2"))

    assert ledger.open_calls == 1


# ── 재오픈 ───────────────────────────────────────────────────────────────────
def test_a_recurrence_after_resolution_reopens_instead_of_opening(ledger: FakeLedger) -> None:
    use_case = RecordDefect(ledger)
    use_case.execute(_signal(event_id="evt-1"))
    fingerprint = next(iter(ledger.entries))
    ledger.resolve(fingerprint)

    result = use_case.execute(_signal(event_id="evt-2"))

    assert result.reopened is True
    assert ledger.open_calls == 1, "재발이 새 항목을 열었다. 이력이 둘로 갈린다."
    assert ledger.reopen_calls == 1
    assert ledger.entries[fingerprint].state is DefectState.REOPENED


def test_a_redelivered_alert_does_not_reopen_a_resolved_entry(ledger: FakeLedger) -> None:
    """🔴 순서가 계약이다.

    재발 기록을 상태 전이보다 **먼저** 시도해야 한다. 뒤집으면 이미 기록된 사건의 재전송이
    사람이 닫아 둔 항목을 다시 열고, 그것이 매 전송마다 반복된다.
    """
    use_case = RecordDefect(ledger)
    use_case.execute(_signal(event_id="evt-1"))
    fingerprint = next(iter(ledger.entries))
    ledger.resolve(fingerprint)

    result = use_case.execute(_signal(event_id="evt-1"))

    assert result.duplicate is True
    assert ledger.reopen_calls == 0
    assert ledger.entries[fingerprint].state is DefectState.RESOLVED


@pytest.mark.parametrize("state", [DefectState.TRIAGED, DefectState.IN_PROGRESS])
def test_a_recurrence_does_not_undo_a_humans_triage(ledger: FakeLedger, state: DefectState) -> None:
    """사람이 옮겨 둔 분류를 신호가 되돌리면 분류 작업 자체가 무의미해진다."""
    use_case = RecordDefect(ledger)
    use_case.execute(_signal(event_id="evt-1"))
    fingerprint = next(iter(ledger.entries))
    ledger.set_state(fingerprint, state)

    use_case.execute(_signal(event_id="evt-2"))

    assert ledger.entries[fingerprint].state is state
    assert ledger.reopen_calls == 0


# ── 미러 ─────────────────────────────────────────────────────────────────────
def test_a_dead_mirror_does_not_lose_the_record(ledger: FakeLedger) -> None:
    """🔒 미러는 알림이지 원장이 아니다.

    채팅이 죽었다고 결함 기록이 사라지면, 정작 사람이 나중에 볼 곳이 비어 있게 된다.
    """
    result = RecordDefect(ledger, ExplodingMirror()).execute(_signal())

    assert result.opened is True
    assert ledger.open_calls == 1


def test_the_mirror_is_not_told_about_redeliveries(ledger: FakeLedger) -> None:
    """⚠️ 재전송마다 알리면 사람이 채팅을 음소거하고, 그러면 진짜 알림도 함께 사라진다."""
    mirror = RecordingMirror()
    use_case = RecordDefect(ledger, mirror)
    for _ in range(5):
        use_case.execute(_signal())

    assert mirror.headlines == [f"새 결함: [storeos-api] {_signal().error_group}"]
