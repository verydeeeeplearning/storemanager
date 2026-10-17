"""변화 감지 — 순수 코드(LLM 0회).

설계서 Phase 8: Watcher는 외부 변화를 감지하되 조용한 실패를 만들지 않는다. 목록·ID만
대조하고 전문을 가져오지 않으며, 온라인 에이전트를 직접 부르지 않고 감지 큐에만 쓴다.
신규는 다음 주기로, 마감 D-3 이내만 즉시 승격한다.
"""

from datetime import UTC, date, datetime

from src.application.agents.use_cases.detect_changes import DetectChangesUseCase
from src.domain.agents.value_objects.detection import DetectedChange, QueueHead, WatchedItem

NOW = datetime(2026, 8, 9, 9, 0, tzinfo=UTC)


class FrozenClock:
    def now(self) -> datetime:
        return NOW


class FakeSource:
    def __init__(self, source_id: str, items: tuple[WatchedItem, ...]) -> None:
        self.source_id = source_id
        self._items = items
        self.content_fetches = 0  # 전문을 가져오면 여기 증가 — 절대 증가하면 안 된다

    def list_items(self) -> tuple[WatchedItem, ...]:
        return self._items


class FakeQueue:
    def __init__(self, known: set[str] | None = None) -> None:
        self.known = known or set()
        self.enqueued: list[DetectedChange] = []

    def known_item_ids(self, source_id: str) -> frozenset[str]:
        return frozenset(self.known)

    def latest_heads(self, source_id: str) -> dict[str, QueueHead]:
        # 지문 도입 전부터 있던 항목: 순번 0, 지문 없음.
        return {item_id: QueueHead(0, "") for item_id in self.known}

    def enqueue(self, change: DetectedChange) -> None:
        self.enqueued.append(change)


class FakeHealth:
    def __init__(self) -> None:
        self.successes: list[tuple[str, datetime]] = []

    def record_success(self, source_id: str, at: datetime) -> None:
        self.successes.append((source_id, at))

    def last_success(self, source_id: str) -> datetime | None:
        return None


def build(queue: FakeQueue, health: FakeHealth) -> DetectChangesUseCase:
    return DetectChangesUseCase(queue=queue, health=health, clock=FrozenClock())


class TestDetectsNewItemsOnly:
    def test_new_item_is_enqueued(self) -> None:
        queue = FakeQueue(known=set())
        source = FakeSource("law", (WatchedItem("item-1"),))
        build(queue, FakeHealth()).detect(source)
        assert [c.item_id for c in queue.enqueued] == ["item-1"]

    def test_known_item_is_not_re_enqueued(self) -> None:
        queue = FakeQueue(known={"item-1"})
        source = FakeSource("law", (WatchedItem("item-1"), WatchedItem("item-2")))
        build(queue, FakeHealth()).detect(source)
        assert [c.item_id for c in queue.enqueued] == ["item-2"]


class TestDeadlinePromotion:
    def test_far_deadline_is_not_promoted(self) -> None:
        # 마감이 멀면 다음 판정 주기로 — 즉시 승격하지 않는다.
        queue = FakeQueue()
        source = FakeSource("law", (WatchedItem("i", deadline=date(2026, 12, 1)),))
        build(queue, FakeHealth()).detect(source)
        assert queue.enqueued[0].promote is False

    def test_deadline_within_three_days_is_promoted(self) -> None:
        queue = FakeQueue()
        source = FakeSource("law", (WatchedItem("i", deadline=date(2026, 8, 11)),))  # D-2
        build(queue, FakeHealth()).detect(source)
        assert queue.enqueued[0].promote is True

    def test_no_deadline_is_not_promoted(self) -> None:
        queue = FakeQueue()
        source = FakeSource("law", (WatchedItem("i", deadline=None),))
        build(queue, FakeHealth()).detect(source)
        assert queue.enqueued[0].promote is False

    def test_past_deadline_is_promoted(self) -> None:
        # 이미 지난 마감도 즉시 승격 대상 — 놓친 것을 조용히 넘기지 않는다.
        queue = FakeQueue()
        source = FakeSource("law", (WatchedItem("i", deadline=date(2026, 8, 8)),))  # 어제
        build(queue, FakeHealth()).detect(source)
        assert queue.enqueued[0].promote is True


class TestNoSideChannels:
    def test_success_is_recorded_for_health(self) -> None:
        # 성공 시각을 남겨야 3주 멈춘 Watcher와 "공고 없음"을 구별할 수 있다.
        health = FakeHealth()
        build(FakeQueue(), health).detect(FakeSource("law", ()))
        assert health.successes == [("law", NOW)]

    def test_detection_is_deterministic(self) -> None:
        # 같은 입력 같은 출력 — LLM 없이 순수 코드임을 결과로 고정.
        items = (WatchedItem("a"), WatchedItem("b", deadline=date(2026, 8, 10)))
        first = build(FakeQueue(), FakeHealth()).detect(FakeSource("s", items))
        second = build(FakeQueue(), FakeHealth()).detect(FakeSource("s", items))
        assert first == second

    def test_does_not_fetch_item_content(self) -> None:
        source = FakeSource("law", (WatchedItem("i"),))
        build(FakeQueue(), FakeHealth()).detect(source)
        assert source.content_fetches == 0


class TestPromotionBoundary:
    def test_exactly_three_days_is_promoted(self) -> None:
        queue = FakeQueue()
        source = FakeSource("law", (WatchedItem("i", deadline=date(2026, 8, 12)),))  # D-3
        build(queue, FakeHealth()).detect(source)
        assert queue.enqueued[0].promote is True

    def test_four_days_is_not_promoted(self) -> None:
        queue = FakeQueue()
        source = FakeSource("law", (WatchedItem("i", deadline=date(2026, 8, 13)),))  # D-4
        build(queue, FakeHealth()).detect(source)
        assert queue.enqueued[0].promote is False


class TestTodayIsTheKoreanDay:
    """🔴 마감 임박(D-3) 승격은 **한국 달력**으로 센다 (2026-08-23).

    `SystemClock` 은 UTC 를 돌려주고 `detect()` 는 `now.date()` 를 `should_promote` 에
    넘겼다. KST = UTC+9 이므로 **KST 00:00~09:00 에는 UTC 날짜가 하루 뒤처진다** —
    그 9시간 동안 한국 기준 D-3 인 공고가 D-4 로 보여 **승격되지 않는다.** 점주는
    마감 임박 알림을 하루 늦게 받거나, 하루짜리 마감이면 아예 받지 못한다.

    ⚠️ 이 파일의 기존 `NOW` 는 UTC 09:00(= KST 18:00)이라 두 시간대의 날짜가 일치한다.
       기존 테스트가 전부 그 15시간 구간 안에 있어서 이 결함을 볼 수 없었다.
    """

    #: KST 2026-08-10 00:30 — 한국은 이미 10일, UTC 는 아직 9일.
    JUST_AFTER_KOREAN_MIDNIGHT = datetime(2026, 8, 9, 15, 30, tzinfo=UTC)

    class _Clock:
        def __init__(self, moment: datetime) -> None:
            self._moment = moment

        def now(self) -> datetime:
            return self._moment

    def _detect(self, deadline: date, moment: datetime) -> DetectedChange:
        queue = FakeQueue()
        source = FakeSource("law", (WatchedItem("i", deadline=deadline),))
        DetectChangesUseCase(queue=queue, health=FakeHealth(), clock=self._Clock(moment)).detect(
            source
        )
        return queue.enqueued[0]

    def test_d_minus_three_in_korea_is_promoted_at_00_30_kst(self) -> None:
        change = self._detect(date(2026, 8, 13), self.JUST_AFTER_KOREAN_MIDNIGHT)

        assert change.promote is True, (
            "한국 기준 D-3 인데 승격되지 않았다 — UTC 날짜로 세면 D-4 로 보인다. "
            "하루 중 9시간만 틀리므로 낮에 확인하면 영원히 정상이다."
        )

    def test_d_minus_four_in_korea_is_still_not_promoted(self) -> None:
        """🔒 공허 방지 — *"항상 승격"* 으로 바꿔도 위 테스트는 통과한다."""

        change = self._detect(date(2026, 8, 14), self.JUST_AFTER_KOREAN_MIDNIGHT)

        assert change.promote is False
