"""소스 감시 **조립**을 실 PG로 관통한다 (PLAN_46 Phase 6.2a 자기점검, 2026-08-15).

## 왜 이 파일이 생겼나

전수 조사에서 `composition.run_source_watch`가 **호출자·테스트 둘 다 0건**으로 나왔다.
6.2a는 부품을 전부 검증하고(M32~M35) 그것들을 **묶는 코드**를 한 번도 실행하지 않은 채
완료로 표시돼 있었다. 부품 커버리지가 높을수록 조립의 공백이 덜 보인다.

## 무엇을 대역으로 두고 무엇을 실물로 두나

**네트워크 드라이버 하나만** 대역이다. 나머지는 전부 실물이다 —
`DetectChangesUseCase`·`BizinfoWatchSource`·`PostgresDetectionQueue`·
`PostgresSourceHealth`·실 PG·RLS·GRANT, 그리고 **읽는 쪽**(`run_source_health_check`).

상류 실 데이터 형태(`apply_end`의 `YYYYMMDD` 가정)는 여기서 증명되지 않는다 —
그건 `test/integration/test_source_watch_live.py`가 실 키로 잰다. 두 테스트가
같은 조립을 서로 다른 축에서 받친다.

## 핵심은 두 축이 만나는 지점이다

쓰는 축(service role 배치)과 읽는 축(app role tick)은 **서로를 모른다** — 오직
`watch_source_health` 행 하나로 이어져 있다. 그 연결이 끊기면 아무도 실패하지 않고,
대신 모든 소스가 영원히 "정지"로 보고된다. 그럴듯한 출력이라 조용히 지나간다.
그래서 여기서 **판정이 뒤집히는 것**을 단언한다.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

import pytest
from src.domain.value_objects.driver_data import GrantCatalog

pytestmark = pytest.mark.integration

_SOURCE = "bizinfo"


def _catalog(external_id: str, apply_end: str | None) -> GrantCatalog:
    return GrantCatalog(
        external_id=external_id,
        title="테스트 공고",
        field="자금",
        apply_start="20260801",
        apply_end=apply_end,
        supervising_inst=None,
        operating_inst=None,
        receiving_inst=None,
        registered_at=None,
        detail_url=None,
        source_url="https://example.invalid/notice",
    )


def _require_egress_policy(policy: Any) -> None:
    """🔒 조립이 egress 정책을 **실제로** 넘기는지 대역이 확인한다.

    실 드라이버는 `policy is None`이면 전 egress를 차단한다(fail-closed). 대역이 그
    인자를 그냥 삼키면, 조립에서 정책이 빠져도 이 테스트는 초록이고 **라이브에서만**
    깨진다 — 정확히 2026-08-16에 일어난 일이다(`ingest_bizinfo_grants`·`run_source_watch`
    둘 다 정책을 안 넘기고 있었고, 실 키가 들어오자 전부 `DriverError`로 죽었다).

    그래서 대역이 관대해지지 않게 붙잡는다. 여기가 red면 조립에서 정책이 빠진 것이다.
    """
    assert policy is not None, (
        "조립이 egress 정책을 넘기지 않았습니다 — 실 드라이버라면 전 egress가 "
        "차단됩니다(fail-closed). `build_bizinfo_egress_policy()` 주입을 확인하세요."
    )
    allowlist = tuple(getattr(policy, "provider_allowlist", ()))
    assert allowlist == ("www.bizinfo.go.kr",), (
        f"egress allowlist가 기업마당 호스트 하나가 아닙니다: {allowlist} — "
        "배치 정책은 자기 호스트만 열어야 합니다."
    )


class _StubDriver:
    """`build_bizinfo_driver()`가 돌려주는 것의 형태만 맞춘 대역 — 네트워크만 끊는다."""

    def __init__(self, catalogs: Sequence[GrantCatalog]) -> None:
        self._catalogs = catalogs

    def fetch_all(
        self, *, credential_ref: str, rows: int, max_pages: int, policy: Any = None
    ) -> Sequence[GrantCatalog]:
        del credential_ref, rows, max_pages
        _require_egress_policy(policy)
        return self._catalogs


class _FailingDriver:
    def fetch_all(
        self, *, credential_ref: str, rows: int, max_pages: int, policy: Any = None
    ) -> Sequence[GrantCatalog]:
        del credential_ref, rows, max_pages, policy
        msg = "상류 응답 없음(테스트 대역)"
        raise RuntimeError(msg)


@pytest.fixture
def stub_driver(monkeypatch: pytest.MonkeyPatch) -> Callable[[Any], None]:
    """`build_bizinfo_driver`만 갈아끼운다 — 조립의 나머지는 손대지 않는다."""
    from src.infrastructure import composition

    def _install(driver: Any) -> None:
        monkeypatch.setattr(composition.parts, "build_bizinfo_driver", lambda: driver)

    return _install


class TestTheAssemblyConnectsBothAxes:
    def test_a_successful_cycle_clears_the_stale_verdict(
        self,
        stub_driver: Callable[[Any], None],
        admin_conn_factory: Callable[[], Any],
        app_conn_factory: Callable[[], Any],
    ) -> None:
        """🔑 쓰는 축이 돌면 읽는 축의 판정이 뒤집힌다. 이 교차는 다른 테스트가 하지 않는다."""
        from src.infrastructure.composition import run_source_health_check, run_source_watch

        stub_driver(_StubDriver([_catalog("PBLN-1", "20260930"), _catalog("PBLN-2", None)]))

        # 수집 전: `slo_violated(None)`이 True라 정지로 보고된다(fail-closed).
        # 이 단언이 없으면 아래 `== ()`가 "원래부터 비어 있었다"와 구별되지 않는다.
        assert run_source_health_check(conn_factory=app_conn_factory) == (_SOURCE,)

        outcomes = run_source_watch(service_conn_factory=admin_conn_factory)

        assert len(outcomes) == 1
        assert outcomes[0].error is None, f"조립이 실패했습니다: {outcomes[0].error}"
        assert outcomes[0].source_id == _SOURCE
        assert outcomes[0].detected == 2

        assert run_source_health_check(conn_factory=app_conn_factory) == (), (
            "수집이 성공했는데 소스가 여전히 정지로 보고됩니다 — "
            "쓰는 축과 읽는 축이 같은 행을 보고 있지 않습니다."
        )

    def test_a_second_cycle_detects_nothing_but_stays_fresh(
        self,
        stub_driver: Callable[[Any], None],
        admin_conn_factory: Callable[[], Any],
        app_conn_factory: Callable[[], Any],
    ) -> None:
        """신규가 0건이어도 성공은 성공이다 — 이게 '공고 없음'과 '수집 멈춤'을 가른다."""
        from src.infrastructure.composition import run_source_health_check, run_source_watch

        stub_driver(_StubDriver([_catalog("PBLN-1", "20260930")]))
        run_source_watch(service_conn_factory=admin_conn_factory)
        again = run_source_watch(service_conn_factory=admin_conn_factory)

        assert again[0].detected == 0
        assert again[0].error is None
        assert run_source_health_check(conn_factory=app_conn_factory) == ()


class TestAFailedCycleDoesNotLookFresh:
    """🔒 수집이 깨진 소스를 신선하다고 기록하면 에이전트가 '공고 없음'을 단정한다."""

    def test_a_driver_failure_keeps_the_source_stale(
        self,
        stub_driver: Callable[[Any], None],
        admin_conn_factory: Callable[[], Any],
        app_conn_factory: Callable[[], Any],
    ) -> None:
        from src.infrastructure.composition import run_source_health_check, run_source_watch

        stub_driver(_FailingDriver())
        outcomes = run_source_watch(service_conn_factory=admin_conn_factory)

        # 배치는 죽지 않는다(소스 격리). 그러나 사유를 삼키지도 않는다.
        assert outcomes[0].error, "실패가 사유 없이 사라졌습니다."
        assert run_source_health_check(conn_factory=app_conn_factory) == (_SOURCE,)


class TestTheAssemblyCannotBeGivenTheAgentRole:
    """🔒 `run_source_watch` docstring이 주장하는 것을 **조립 경로로** 증명한다.

    저장소 층은 `test_watch_repo_pg.py`가 이미 덮는다. 여기서 다시 보는 이유는,
    조립이 어느 커넥션 팩토리를 어디에 꽂는지가 **여기서 결정**되기 때문이다 —
    조립이 실수로 app 팩토리를 서비스 자리에 넘겨도 저장소 테스트는 초록이다.
    """

    def test_an_app_role_factory_is_rejected_by_the_database(
        self,
        stub_driver: Callable[[Any], None],
        app_conn_factory: Callable[[], Any],
    ) -> None:
        from src.infrastructure.composition import run_source_watch

        stub_driver(_StubDriver([_catalog("PBLN-1", "20260930")]))
        outcomes = run_source_watch(service_conn_factory=app_conn_factory)

        # `detect_all`이 예외를 담으므로 크래시가 아니라 사유로 돌아온다.
        error = outcomes[0].error
        assert error, "app role로 썼는데 통과했습니다 — 0073 GRANT를 확인하세요."
        # 사유까지 본다. "무언가 실패했다"만 보면 오타로 실패해도 초록이다.
        assert "permission denied" in error.lower(), (
            f"권한 거절이 아닌 다른 이유로 실패했습니다: {error}"
        )
