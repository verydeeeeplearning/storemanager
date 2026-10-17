"""변화 감지가 같은 항목의 개정을 별도 이벤트로 쌓는다 (P71-F030 후보 2, 과제 1).

예전에는 이미 아는 `item_id` 면 무조건 건너뛰었다. 그래서 마감일이 바뀐 공고는 감지 큐에서 영원히
처음 본 모습으로 남았다. 이제 항목이 내용 지문을 싣고 오면, 아는 항목이라도 지문이 달라졌을 때
`revised` 이벤트를 쌓는다. 지문을 몰랐던 기존 항목은 개정으로 오인하지 않고 `baseline` 으로 지문만
기록한다.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from src.application.agents.use_cases.detect_changes import DetectChangesUseCase
from src.domain.agents.value_objects.detection import DetectedChange, QueueHead, WatchedItem

NOW = datetime(2026, 8, 9, 9, 0, tzinfo=UTC)


class _Clock:
    def now(self) -> datetime:
        return NOW


class _Source:
    source_id = "bizinfo"

    def __init__(self, *items: WatchedItem) -> None:
        self.items = items

    def list_items(self) -> tuple[WatchedItem, ...]:
        return self.items


class _Queue:
    """append 전용 큐 대역. 항목별로 가장 높은 순번의 이벤트가 머리(head)다."""

    def __init__(self) -> None:
        self.events: list[DetectedChange] = []

    def known_item_ids(self, source_id: str) -> frozenset[str]:
        return frozenset(c.item_id for c in self.events if c.source_id == source_id)

    def latest_heads(self, source_id: str) -> dict[str, QueueHead]:
        heads: dict[str, QueueHead] = {}
        for change in self.events:
            if change.source_id != source_id:
                continue
            current = heads.get(change.item_id)
            if current is None or change.sequence > current.sequence:
                heads[change.item_id] = QueueHead(change.sequence, change.fingerprint)
        return heads

    def enqueue(self, change: DetectedChange) -> None:
        key = (change.source_id, change.item_id, change.sequence)
        if key not in {(c.source_id, c.item_id, c.sequence) for c in self.events}:
            self.events.append(change)


class _Health:
    def __init__(self) -> None:
        self.successes: list[datetime] = []

    def record_success(self, source_id: str, at: datetime) -> None:
        self.successes.append(at)

    def last_success(self, source_id: str) -> datetime | None:
        return None


def _use_case(queue: _Queue) -> DetectChangesUseCase:
    return DetectChangesUseCase(queue=queue, health=_Health(), clock=_Clock())


def _item(fingerprint: str | None, deadline: date | None = date(2026, 12, 1)) -> WatchedItem:
    return WatchedItem("PBLN-1", deadline, fingerprint)


def test_a_new_item_is_a_new_event_carrying_its_fingerprint() -> None:
    queue = _Queue()

    detected = _use_case(queue).detect(_Source(_item("fp-a")))

    assert [(c.kind, c.sequence, c.fingerprint) for c in detected] == [("new", 0, "fp-a")]


def test_the_same_fingerprint_again_queues_nothing() -> None:
    queue = _Queue()
    use_case = _use_case(queue)
    use_case.detect(_Source(_item("fp-a")))

    assert use_case.detect(_Source(_item("fp-a"))) == []
    assert len(queue.events) == 1


def test_a_changed_fingerprint_queues_a_revised_event_with_the_new_deadline() -> None:
    queue = _Queue()
    use_case = _use_case(queue)
    use_case.detect(_Source(_item("fp-a", date(2026, 12, 1))))

    detected = use_case.detect(_Source(_item("fp-b", date(2026, 12, 20))))

    assert [(c.kind, c.sequence, c.fingerprint, c.deadline) for c in detected] == [
        ("revised", 1, "fp-b", date(2026, 12, 20))
    ]
    assert use_case.detect(_Source(_item("fp-b", date(2026, 12, 20)))) == []


def test_a_revision_that_returns_to_an_earlier_content_is_a_new_event() -> None:
    """A -> B -> A. 지문만 기억하면 마지막 A 가 '이미 본 것'이 되어 사라진다. 순번이 구분한다."""
    queue = _Queue()
    use_case = _use_case(queue)
    use_case.detect(_Source(_item("fp-a")))
    use_case.detect(_Source(_item("fp-b")))

    detected = use_case.detect(_Source(_item("fp-a")))

    assert [(c.kind, c.sequence) for c in detected] == [("revised", 2)]


def test_an_item_known_without_a_fingerprint_gets_a_baseline_not_a_revision() -> None:
    queue = _Queue()
    queue.enqueue(DetectedChange("bizinfo", "PBLN-1", None, False))  # 지문 도입 전에 쌓인 행

    detected = _use_case(queue).detect(_Source(_item("fp-a")))

    assert [(c.kind, c.sequence, c.fingerprint) for c in detected] == [("baseline", 1, "fp-a")]
    assert _use_case(queue).detect(_Source(_item("fp-a"))) == []


def test_a_source_that_sends_no_fingerprint_keeps_the_old_behaviour() -> None:
    queue = _Queue()
    use_case = _use_case(queue)
    use_case.detect(_Source(_item(None)))

    assert use_case.detect(_Source(_item(None))) == []
    assert [c.kind for c in queue.events] == ["new"]


def test_a_revised_event_is_promoted_by_its_new_deadline() -> None:
    queue = _Queue()
    use_case = _use_case(queue)
    use_case.detect(_Source(_item("fp-a", date(2026, 12, 1))))

    detected = use_case.detect(_Source(_item("fp-b", date(2026, 8, 11))))  # D-2

    assert detected[0].promote is True
