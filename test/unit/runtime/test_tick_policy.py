"""`/tick` 스케줄링 정책 계약 — 진단 #22 추출분.

composition root 클로저에 묻혀 있던 공정성·예산·워커 id 규칙을 고정한다.
"""

from __future__ import annotations

from src.infrastructure.runtime.tick_policy import (
    MAX_WORKER_ID_LENGTH,
    golden_budget_exhausted,
    golden_child_worker_id,
    golden_drain_deadline,
    rotate_tenants_for_fairness,
)

TENANTS = ["t1", "t2", "t3", "t4"]


class TestTenantRotationFairness:
    def test_empty_catalog_stays_empty(self) -> None:
        assert rotate_tenants_for_fairness([], now_epoch_seconds=12345.0) == []

    def test_same_window_is_deterministic(self) -> None:
        """같은 창 안의 재시도는 같은 순서를 봐야 한다."""
        first = rotate_tenants_for_fairness(TENANTS, now_epoch_seconds=600.0)
        second = rotate_tenants_for_fairness(TENANTS, now_epoch_seconds=659.9)
        assert first == second

    def test_next_window_advances_by_exactly_one(self) -> None:
        """창이 하나 지나면 선두가 딱 한 칸 넘어간다(건너뜀·되돌아감 없음)."""
        current = rotate_tenants_for_fairness(TENANTS, now_epoch_seconds=600.0)
        following = rotate_tenants_for_fairness(TENANTS, now_epoch_seconds=660.0)
        assert following == [*current[1:], current[0]]

    def test_every_tenant_leads_within_one_full_cycle(self) -> None:
        """핵심 불변식: 어떤 테넌트도 영구히 뒤로 밀리지 않는다."""
        leaders = {
            rotate_tenants_for_fairness(TENANTS, now_epoch_seconds=600.0 + 60 * i)[0]
            for i in range(len(TENANTS))
        }
        assert leaders == set(TENANTS)

    def test_rotation_preserves_the_whole_catalog(self) -> None:
        rotated = rotate_tenants_for_fairness(TENANTS, now_epoch_seconds=99999.0)
        assert sorted(rotated) == sorted(TENANTS)
        assert len(rotated) == len(TENANTS)

    def test_single_tenant_is_stable(self) -> None:
        assert rotate_tenants_for_fairness(["only"], now_epoch_seconds=123456.0) == ["only"]


class TestGoldenDrainDeadline:
    def test_drain_window_applies_when_it_fits(self) -> None:
        assert (
            golden_drain_deadline(
                now_monotonic=100.0,
                drain_seconds=10.0,
                hard_deadline_monotonic=200.0,
                safety_margin_seconds=5.0,
            )
            == 110.0
        )

    def test_request_hard_deadline_always_wins(self) -> None:
        """드레인 창이 남아도 요청 전체 마감을 넘지 않는다."""
        assert (
            golden_drain_deadline(
                now_monotonic=100.0,
                drain_seconds=500.0,
                hard_deadline_monotonic=120.0,
                safety_margin_seconds=5.0,
            )
            == 115.0
        )


class TestGoldenBudget:
    def test_starting_a_case_that_would_overrun_is_refused(self) -> None:
        assert golden_budget_exhausted(
            now_monotonic=100.0,
            provider_window_seconds=20.0,
            safety_margin_seconds=5.0,
            drain_deadline_monotonic=110.0,
        )

    def test_case_with_full_provider_window_is_allowed(self) -> None:
        assert not golden_budget_exhausted(
            now_monotonic=100.0,
            provider_window_seconds=20.0,
            safety_margin_seconds=5.0,
            drain_deadline_monotonic=130.0,
        )

    def test_exact_fit_is_allowed(self) -> None:
        """경계값: 정확히 들어맞으면 시작한다(> 비교라 동일값은 통과)."""
        assert not golden_budget_exhausted(
            now_monotonic=100.0,
            provider_window_seconds=20.0,
            safety_margin_seconds=5.0,
            drain_deadline_monotonic=125.0,
        )


class TestGoldenChildWorkerId:
    def test_short_worker_id_keeps_readable_suffix(self) -> None:
        assert golden_child_worker_id("tick-worker-1", attempt=1) == "tick-worker-1:golden:1"
        assert golden_child_worker_id("tick-worker-1", attempt=3) == "tick-worker-1:golden:3"

    def test_child_id_differs_from_parent(self) -> None:
        """부모 tick과 구분돼야 lease 소유가 섞이지 않는다."""
        worker = "tick-worker-1"
        assert golden_child_worker_id(worker, attempt=1) != worker

    def test_overlong_id_is_folded_within_the_limit(self) -> None:
        long_worker = "w" * 200
        child = golden_child_worker_id(long_worker, attempt=1)
        assert len(child) <= MAX_WORKER_ID_LENGTH

    def test_folding_is_deterministic_so_retries_reclaim_their_lease(self) -> None:
        long_worker = "w" * 200
        assert golden_child_worker_id(long_worker, attempt=2) == golden_child_worker_id(
            long_worker, attempt=2
        )

    def test_folded_ids_stay_distinct_per_attempt(self) -> None:
        long_worker = "w" * 200
        assert golden_child_worker_id(long_worker, attempt=1) != golden_child_worker_id(
            long_worker, attempt=2
        )
