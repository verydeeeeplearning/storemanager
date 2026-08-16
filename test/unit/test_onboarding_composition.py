"""온보딩 서비스 조립 이음매 (PLAN_47 1.4 · 조립 = `build_onboarding_service`).

## 🔒 왜 조립을 따로 재는가

도메인도 어댑터도 각각 GREEN 인데 **조립이 잘못돼 있을 수 있다.** 이 레포는 그걸 이미
겪었다 — 이음매만 무검증이면 "설정 누락"이 예외가 아니라 **동작**이 된다.

여기서 지키는 것:

- **pepper 없이 조립되지 않는다.** 기본값을 주면 그 상태로 저장된 해시는 나중에
  pepper 를 켜도 되돌릴 수 없다(전부 재입력해야 한다).
- **prod 는 조용히 넘어가지 않는다.** dev 는 `None`(엔드포인트 503)이지만 prod 는
  기동 실패다 — 운영에서 온보딩이 조용히 없는 것보다 안 뜨는 편이 낫다.
- **결제 쓰기 커넥션이 app DSN 으로 폴백하지 않는다.** `0074` 가 app 롤에 SELECT 만
  준 것이 D-day 게이트의 근거인데, 폴백이 있으면 그 경계가 조립에서 풀린다.
"""

from __future__ import annotations

import pytest
from src.infrastructure.batch_env import ServiceConnFactory
from src.infrastructure.composition import build_onboarding_service

_APP_DSN = "postgresql://app@localhost/app"
_SERVICE_DSN = "postgresql://owner@localhost/app"


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for key in (
        "DATABASE_URL",
        "STOREOS_APP_DSN",
        "STOREOS_PHONE_HASH_PEPPER",
        "STOREOS_SERVICE_DSN",
        "STOREOS_MIGRATION_DSN",
        "STOREOS_GRACE_DAYS",
        "STOREOS_GRACE_NOTICE_DAYS_REMAINING",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("APP_ENV", "dev")
    return monkeypatch


def _fully_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STOREOS_APP_DSN", _APP_DSN)
    monkeypatch.setenv("STOREOS_PHONE_HASH_PEPPER", "pepper-long-enough-here")
    monkeypatch.setenv("STOREOS_SERVICE_DSN", _SERVICE_DSN)


class TestDevDegradesQuietly:
    def test_no_database_means_no_service(self, clean_env: pytest.MonkeyPatch) -> None:
        assert build_onboarding_service() is None

    def test_no_pepper_means_no_service(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("STOREOS_APP_DSN", _APP_DSN)
        clean_env.setenv("STOREOS_SERVICE_DSN", _SERVICE_DSN)
        assert build_onboarding_service() is None

    def test_no_service_dsn_means_no_service(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("STOREOS_APP_DSN", _APP_DSN)
        clean_env.setenv("STOREOS_PHONE_HASH_PEPPER", "pepper-long-enough-here")
        assert build_onboarding_service() is None


class TestProductionFailsLoudly:
    def test_prod_without_a_pepper_refuses_to_start(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("APP_ENV", "prod")
        clean_env.setenv("STOREOS_APP_DSN", _APP_DSN)
        clean_env.setenv("STOREOS_SERVICE_DSN", _SERVICE_DSN)
        with pytest.raises(RuntimeError, match="STOREOS_PHONE_HASH_PEPPER"):
            build_onboarding_service()

    def test_prod_without_a_service_dsn_refuses_to_start(
        self, clean_env: pytest.MonkeyPatch
    ) -> None:
        """🔒 폴백이 있으면 app 롤이 구독을 쓰게 되고 게이트가 무의미해진다."""
        clean_env.setenv("APP_ENV", "prod")
        clean_env.setenv("STOREOS_APP_DSN", _APP_DSN)
        clean_env.setenv("STOREOS_PHONE_HASH_PEPPER", "pepper-long-enough-here")
        with pytest.raises(RuntimeError, match="service-role"):
            build_onboarding_service()

    def test_prod_refuses_the_mock_payment_gateway(self, clean_env: pytest.MonkeyPatch) -> None:
        """🔒 두 번째 방어선 — env 를 다 채워도 모의 PG 는 prod 에서 생성되지 않는다.

        여기가 뚫리면 운영에서 **전원이 결제 없이 유료 기능을 쓴다**. 1.7 실 어댑터가
        B1(사람) 뒤라 이 문은 그때까지 닫혀 있어야 한다.
        """
        clean_env.setenv("APP_ENV", "prod")
        _fully_configured(clean_env)
        with pytest.raises(RuntimeError):
            build_onboarding_service()


class TestFullyConfigured:
    def test_it_assembles_in_dev(self, clean_env: pytest.MonkeyPatch) -> None:
        """공허한 통과 방지 — 전부 None 을 돌려주는 구현도 위 테스트들을 통과한다."""
        _fully_configured(clean_env)
        assert build_onboarding_service() is not None

    def test_billing_writes_use_the_service_dsn_not_the_app_dsn(
        self, clean_env: pytest.MonkeyPatch
    ) -> None:
        """🔒 조립이 **어떤 DSN 을 집었는지**까지 본다.

        `ServiceConnFactory` 가 람다가 아니라 클래스인 이유가 이것이다 — 람다면
        app DSN 을 넘겨도 이 테스트가 통과한다.
        """
        _fully_configured(clean_env)
        service = build_onboarding_service()
        factory = service._billing_conn  # type: ignore[union-attr]
        assert isinstance(factory, ServiceConnFactory)
        assert factory.dsn == _SERVICE_DSN
        assert factory.dsn != _APP_DSN

    def test_the_map_port_is_actually_injected(self, clean_env: pytest.MonkeyPatch) -> None:
        """🔒 이음매만 무검증이면 "지도 미설정"이 예외가 아니라 **동작**이 된다.

        `map_search` 는 필수 키워드라 빠뜨리면 `TypeError` 지만, 그건 조립이 아니라
        **호출부**를 재는 것이다. 조립이 실제로 포트를 만족하는 객체를 넣었는지 본다.
        """
        from src.domain.interfaces.ports import MapSearchPort

        _fully_configured(clean_env)
        service = build_onboarding_service()
        assert isinstance(service._map, MapSearchPort)  # type: ignore[union-attr]

    def test_the_grace_policy_comes_from_the_environment(
        self, clean_env: pytest.MonkeyPatch
    ) -> None:
        _fully_configured(clean_env)
        clean_env.setenv("STOREOS_GRACE_DAYS", "7")
        clean_env.setenv("STOREOS_GRACE_NOTICE_DAYS_REMAINING", "6,1")
        service = build_onboarding_service()
        assert service._grace.days == 7  # type: ignore[union-attr]
        assert service._grace.notice_days_remaining == (6, 1)  # type: ignore[union-attr]
