"""유예 정책 env 외부화 (PLAN_47 1.6 · [R2]).

## 🔒 이 파일이 지키는 것

- **미설정이면 권고 기본값** — env 를 안 건드린 서버가 유예 0일이 되면 안 된다.
- **`.env` 의 빈 값(`KEY=`)이 0 이나 크래시가 되지 않는다** — 이 레포는 그 함정으로
  수집 단계에서 한 번 죽은 적이 있다.
- **영원히 안 오는 알림 설정은 기동에서 터진다** — 조용히 무시하면 "알림을 켰는데
  안 온다"가 되고 원인은 몇 달 뒤에 찾는다.
"""

from __future__ import annotations

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.grace_period import GracePolicy
from src.infrastructure.onboarding_config import (
    GRACE_DAYS_ENV,
    GRACE_NOTICE_ENV,
    grace_policy_from_env,
)


class TestDefaults:
    def test_an_untouched_server_gets_the_recommended_policy(self) -> None:
        assert grace_policy_from_env({}) == GracePolicy(days=14, notice_days_remaining=(13, 1))

    @pytest.mark.parametrize("blank", ["", "   "])
    def test_a_blank_env_value_means_unset_not_zero(self, blank: str) -> None:
        """🔒 `.env` 의 `KEY=` 는 사람에겐 미설정이지만 프로세스에겐 설정된 빈 값이다."""
        policy = grace_policy_from_env({GRACE_DAYS_ENV: blank, GRACE_NOTICE_ENV: blank})
        assert policy == GracePolicy()


class TestOverrides:
    def test_the_period_length_is_configurable(self) -> None:
        policy = grace_policy_from_env({GRACE_DAYS_ENV: "7", GRACE_NOTICE_ENV: "6,1"})
        assert policy == GracePolicy(days=7, notice_days_remaining=(6, 1))

    def test_shortening_the_period_alone_stops_the_server_and_says_why(self) -> None:
        """🔒 기본 안내일을 조용히 버리면 알림이 하나로 줄고 아무도 모른다.

        메시지는 **고칠 노브를 이름으로** 말해야 한다 — 운영자가 무엇을 세팅해야
        하는지 모르면 실패가 친절해도 소용없다.
        """
        with pytest.raises(InvalidValue) as raised:
            grace_policy_from_env({GRACE_DAYS_ENV: "7"})
        assert GRACE_NOTICE_ENV in str(raised.value)
        assert GRACE_DAYS_ENV in str(raised.value)

    def test_the_notice_schedule_is_configurable(self) -> None:
        policy = grace_policy_from_env({GRACE_NOTICE_ENV: "10,3,1"})
        assert policy.notice_days_remaining == (10, 3, 1)

    def test_the_other_reading_of_r2_is_reachable_by_config_alone(self) -> None:
        """[R2] ⓑ 로 확정돼도 재배포가 아니라 env 교체다."""
        assert grace_policy_from_env({GRACE_NOTICE_ENV: "1"}).notice_days_remaining == (1,)

    def test_whitespace_around_values_is_tolerated(self) -> None:
        assert grace_policy_from_env({GRACE_NOTICE_ENV: " 13 , 1 "}).notice_days_remaining == (
            13,
            1,
        )


class TestBadConfigurationFailsAtStartup:
    def test_a_notice_outside_the_period_is_refused(self) -> None:
        # 14일 유예에 D-20 안내 = 영원히 발화하지 않는다.
        with pytest.raises(InvalidValue):
            grace_policy_from_env({GRACE_NOTICE_ENV: "20"})

    def test_a_non_numeric_notice_is_refused(self) -> None:
        with pytest.raises(RuntimeError):
            grace_policy_from_env({GRACE_NOTICE_ENV: "13,soon"})

    def test_a_non_numeric_period_is_refused(self) -> None:
        with pytest.raises(RuntimeError):
            grace_policy_from_env({GRACE_DAYS_ENV: "two weeks"})

    def test_a_zero_day_period_is_refused(self) -> None:
        with pytest.raises(RuntimeError):
            grace_policy_from_env({GRACE_DAYS_ENV: "0"})
