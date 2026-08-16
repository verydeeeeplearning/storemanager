"""온보딩 상태머신과 엔티티 (PLAN_47 1.1 · `24` §4 · [D10]).

## 🔒 이 파일이 지키는 것

- **`PAYMENT_ACTIVE` 로 들어가는 문은 결제 성공뿐이다** — 다른 사건이 여기로 들어오면
  D-day 게이트가 무의미해지고 유료 기능이 공짜가 된다.
- **해지는 조용히 풀리지 않는다** — `CANCELLED` 는 종단이다.
- **표에 없는 조합은 차단한다** — "변화 없음"으로 흘리면 호출자가 성공으로 읽는다 [R7].
- **`[구현 판단 필요]` 값은 도달 불가로 남는다** — `24` §4 원칙 4. 다음 사람이 무심코
  전이를 추가하면 PoC 결론 없이 상태가 살아난다.
- **미결제 데이터를 삭제하지 않는다** [P3] — 열흘 써 둔 근무표가 결제 하루 늦었다고
  사라지면 그건 제품이 아니라 사고다.
"""

from __future__ import annotations

import pytest
from src.domain.entities.onboarding import (
    TRANSITION_TABLES,
    UNREACHABLE_BY_DESIGN,
    BillingEvent,
    BillingState,
    BillingSubscription,
    Entitlement,
    EntitlementState,
    MapEvent,
    MapState,
    ProvisionalWorkspace,
    Store,
    StoreEvent,
    StoreOnboardingState,
    WorkspaceEvent,
    WorkspaceState,
    transition_billing,
    transition_map,
    transition_store,
    transition_workspace,
)
from src.domain.errors import IllegalTransition, InvalidValue


class TestBillingIsTheGate:
    def test_only_a_successful_payment_opens_the_gate(self) -> None:
        """🔒 `PAYMENT_ACTIVE` 로 들어오는 문을 전수로 센다."""
        # 전 표를 훑는다 — 결제 상태를 만지는 표가 하나 더 생겨도 여기 걸린다.
        doors = [
            (state, event)
            for table in TRANSITION_TABLES
            for (state, event), target in table.items()
            if target is BillingState.ACTIVE
        ]
        assert doors, "결제 성공 경로가 없다 — 아무도 결제할 수 없다"
        assert all(event is BillingEvent.PAYMENT_SUCCEEDED for _, event in doors), doors

    def test_a_new_subscription_activates_on_payment(self) -> None:
        assert (
            transition_billing(BillingState.PENDING, BillingEvent.PAYMENT_SUCCEEDED)
            is BillingState.ACTIVE
        )

    def test_a_past_due_subscription_recovers_on_payment(self) -> None:
        assert (
            transition_billing(BillingState.PAST_DUE, BillingEvent.PAYMENT_SUCCEEDED)
            is BillingState.ACTIVE
        )

    def test_a_declined_payment_can_be_retried(self) -> None:
        assert transition_billing(BillingState.DECLINED, BillingEvent.RETRY) is BillingState.PENDING

    def test_cancellation_is_terminal(self) -> None:
        """🔒 해지 뒤에 어떤 사건도 상태를 되돌리지 못한다."""
        for event in BillingEvent:
            with pytest.raises(IllegalTransition):
                transition_billing(BillingState.CANCELLED, event)

    def test_a_declined_payment_does_not_reach_active_directly(self) -> None:
        with pytest.raises(IllegalTransition):
            transition_billing(BillingState.DECLINED, BillingEvent.PAYMENT_SUCCEEDED)


class TestStoreAndMap:
    def test_a_draft_store_becomes_active_on_confirmation(self) -> None:
        assert (
            transition_store(StoreOnboardingState.DRAFT, StoreEvent.CONFIRM)
            is StoreOnboardingState.ACTIVE
        )

    def test_an_active_store_does_not_re_confirm(self) -> None:
        with pytest.raises(IllegalTransition):
            transition_store(StoreOnboardingState.ACTIVE, StoreEvent.CONFIRM)

    def test_rejecting_candidates_stays_in_suggested(self) -> None:
        """`24` §4: "이상 있음"은 후보를 갱신하며 SUGGESTED 에 **머무른다**."""
        assert transition_map(MapState.SUGGESTED, MapEvent.REJECT) is MapState.SUGGESTED

    def test_confirmation_only_happens_from_suggested(self) -> None:
        # 후보를 보여주지도 않고 확정되면 사용자가 고른 적 없는 좌표가 확정된다.
        assert transition_map(MapState.SUGGESTED, MapEvent.CONFIRM) is MapState.CONFIRMED
        with pytest.raises(IllegalTransition):
            transition_map(MapState.PENDING, MapEvent.CONFIRM)


class TestWorkspace:
    def test_grace_expiry_locks_rather_than_deletes(self) -> None:
        assert (
            transition_workspace(WorkspaceState.TRIAL, WorkspaceEvent.GRACE_EXPIRED)
            is WorkspaceState.PAYMENT_REQUIRED
        )

    def test_payment_activates_from_either_side_of_the_deadline(self) -> None:
        for start in (WorkspaceState.TRIAL, WorkspaceState.PAYMENT_REQUIRED):
            assert (
                transition_workspace(start, WorkspaceEvent.PAYMENT_SUCCEEDED)
                is WorkspaceState.ACTIVE
            )


class TestUnreachableByDesign:
    """`24` §4 원칙 4 — enum 에 두되 **어떤 전이도 목적지로 쓰지 않는다**."""

    def test_no_transition_targets_a_pending_decision_state(self) -> None:
        offenders = [
            (source, event, target)
            for table in TRANSITION_TABLES
            for (source, event), target in table.items()
            if target in UNREACHABLE_BY_DESIGN
        ]
        assert offenders == [], f"PoC 결론 없이 상태가 살아났다: {offenders}"

    def test_the_guarded_set_is_not_empty(self) -> None:
        # 공허한 통과 방지 — 집합이 비면 위 검사가 항상 통과한다.
        assert UNREACHABLE_BY_DESIGN == {
            StoreOnboardingState.FAILED_RETRYABLE,
            MapState.MANUAL_REVIEW,
        }

    def test_the_tables_are_not_empty(self) -> None:
        """공허한 통과 방지 — 표가 비어도 "도달 불가"는 통과한다."""
        assert len(TRANSITION_TABLES) == 4
        assert all(table for table in TRANSITION_TABLES)

    def test_every_other_state_is_actually_reachable(self) -> None:
        """과잉 차단 대조 — 도달 불가가 **의도한 둘뿐**임을 반대편에서 확인한다."""
        targets = {target for table in TRANSITION_TABLES for target in table.values()}
        initial = {
            StoreOnboardingState.DRAFT,
            MapState.PENDING,
            BillingState.PENDING,
            WorkspaceState.TRIAL,
            StoreOnboardingState.REVIEW_REQUIRED,  # 운영 개입으로만 들어가는 자리
        }
        every_state = (
            set(StoreOnboardingState) | set(MapState) | set(BillingState) | set(WorkspaceState)
        )
        stranded = every_state - targets - initial - set(UNREACHABLE_BY_DESIGN)
        assert stranded == set(), f"의도치 않게 도달 불가인 상태: {stranded}"


class TestEntities:
    def test_a_store_starts_as_a_draft_awaiting_map_match(self) -> None:
        store = Store(id="s1", tenant_id="t1", name="성수점")
        assert store.onboarding_state is StoreOnboardingState.DRAFT
        assert store.map_state is MapState.PENDING
        assert store.is_ready is True

    @pytest.mark.parametrize("blank", ["", "   "])
    def test_a_store_needs_identity(self, blank: str) -> None:
        with pytest.raises(InvalidValue):
            Store(id=blank, tenant_id="t1", name="성수점")
        with pytest.raises(InvalidValue):
            Store(id="s1", tenant_id=blank, name="성수점")
        with pytest.raises(InvalidValue):
            Store(id="s1", tenant_id="t1", name=blank)

    def test_a_subscription_carries_no_price(self) -> None:
        """🔒 요금 수치는 B1(사람) 소관이다 — 미리 박으면 확정 시 두 곳이 어긋난다."""
        fields = set(BillingSubscription.__dataclass_fields__)
        assert not {"price", "amount", "monthly_fee", "currency"} & fields

    def test_a_subscription_unlocks_only_when_active(self) -> None:
        for state in BillingState:
            subscription = BillingSubscription(tenant_id="t1", state=state)
            assert subscription.unlocks_paid_features is (state is BillingState.ACTIVE)

    def test_negative_billable_stores_are_refused(self) -> None:
        with pytest.raises(InvalidValue):
            BillingSubscription(tenant_id="t1", billable_stores=-1)

    def test_an_entitlement_knows_whether_it_is_open(self) -> None:
        assert Entitlement(feature="F05", state=EntitlementState.UNLOCKED).unlocked is True
        assert Entitlement(feature="F05", state=EntitlementState.LOCKED_PAYMENT).unlocked is False

    def test_unpaid_workspace_data_is_retained(self) -> None:
        """🔒 [P3] 미결제 데이터는 잠글 뿐 삭제하지 않는다."""
        for state in WorkspaceState:
            assert ProvisionalWorkspace(tenant_id="t1", state=state).data_is_retained is True
