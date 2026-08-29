"""관측 투영 워커 — 테넌트 격리와 **0 과 실패의 구별** (PLAN_60 P2.6 · 진단 A7).

## 왜 이 둘인가

Job 의 종료 코드가 이 두 수에서 나온다:

| 보고 | 종료 코드 | 뜻 |
|---|---|---|
| `errors: []` | 0 | 순회가 끝났다 — **투영 0건도 성공이다**(매장 없는 테넌트가 정상) |
| `errors: [...]` | 1 | 테넌트 하나 이상이 실패했다 |

🔴 그 둘이 섞이면 *"돌았는데 옮길 것이 없었다"* 와 *"돌다가 죽었다"* 가 같은 화면이
된다 — 형제 워커(`run_dossier_worker`)가 종료 코드 2를 따로 둔 것도 같은 이유다.
"""

from __future__ import annotations

from typing import Any

from src.infrastructure.agents.persistence.observation_worker import ObservationWorker


def _worker(
    tenants: tuple[str, ...],
    refresh: Any,
    *,
    scopes: list[Any] | None = None,
    stores: list[Any] | None = None,
) -> ObservationWorker:
    def _scope_for(tenant_id: str) -> Any:
        scope = f"scope:{tenant_id}"
        if scopes is not None:
            scopes.append(scope)
        return scope

    def _store_for(scope: Any) -> Any:
        store = f"store:{scope}"
        if stores is not None:
            stores.append(store)
        return store

    return ObservationWorker(
        tenant_ids=lambda: tenants,
        scope_for=_scope_for,
        store_for=_store_for,
        refresh=refresh,
    )


def test_every_tenant_gets_its_own_scope_and_store() -> None:
    """🔒 스코프·저장소를 테넌트마다 새로 세운다.

    🔴 전역에 두면 어느 테넌트의 저장소인지 알 수 없고, 그 혼선은 **다른 매장의 관측**
    으로 나타난다 — 예외가 아니라 잘못된 내용이라 아무도 말하지 않는다.
    """
    scopes: list[Any] = []
    stores: list[Any] = []
    seen: list[tuple[Any, Any]] = []

    def _refresh(*, scope: Any, store: Any) -> dict[str, int]:
        seen.append((scope, store))
        return {"profile": 1}

    report = _worker(("t1", "t2"), _refresh, scopes=scopes, stores=stores).run_once()

    assert scopes == ["scope:t1", "scope:t2"]
    assert stores == ["store:scope:t1", "store:scope:t2"]
    # 🔒 그리고 그 짝이 **어긋나지 않는다** — t1 의 스코프에 t2 의 저장소가 가면 안 된다.
    assert seen == [("scope:t1", "store:scope:t1"), ("scope:t2", "store:scope:t2")]
    assert report == {"tenants": 2, "projected": 2, "errors": []}


def test_one_failing_tenant_does_not_stop_the_sweep_but_is_reported() -> None:
    """🚨 격리하되 **조용히 넘기지 않는다**.

    ⚠️ 격리만 하고 보고하지 않으면 한 테넌트가 영원히 비어도 Job 은 매번 0으로 끝난다.
    """
    touched: list[str] = []

    def _refresh(*, scope: Any, store: Any) -> dict[str, int]:
        del store
        touched.append(str(scope))
        if scope == "scope:t2":
            raise RuntimeError("boom")
        return {"profile": 3}

    report = _worker(("t1", "t2", "t3"), _refresh).run_once()

    # 🔒 순회가 멈추지 않았다 — t2 뒤의 t3 도 닿았다.
    assert touched == ["scope:t1", "scope:t2", "scope:t3"]
    assert report == {"tenants": 3, "projected": 6, "errors": ["t2"]}


def test_zero_projected_is_not_an_error() -> None:
    """🔒 매장이 없는 테넌트는 **정상**이다 — 등록 전이 그렇다.

    🔴 이것을 실패로 세면 Job 이 매번 종료 코드 1로 끝나고, 그러면 진짜 실패가 묻힌다
    ([[red-gate-hides-defects]]).
    """
    report = _worker(("t1",), lambda **_kw: {"profile": 0}).run_once()
    assert report == {"tenants": 1, "projected": 0, "errors": []}


def test_no_tenants_is_a_clean_sweep() -> None:
    """🔒 양성 대조 — 테넌트가 0이면 아무것도 부르지 않고 성공한다."""

    def _never(**_kw: Any) -> dict[str, int]:
        raise AssertionError("테넌트가 없는데 투영을 시도했다")

    assert _worker((), _never).run_once() == {"tenants": 0, "projected": 0, "errors": []}
