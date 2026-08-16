"""유예 정책의 env 외부화 (PLAN_47 1.6).

계획서가 *"값은 **서버 설정으로 외부화**"* 를 명시했다. 이유는 [R2] 다 — `D-13` 의 기준
해석이 아직 갈려 있고(`03` §R2), 확정이 반대로 나도 **재배포 없이** 바꿀 수 있어야 한다.

## 🔒 여기서 조용히 틀릴 수 있는 두 가지

1. **`.env` 의 빈 값**. `KEY=` 는 사람에겐 미설정이지만 프로세스에겐 설정된 빈 값이다.
   `app_env.env_int` 가 이미 그 구분을 소유하고 있으므로 **직접 `os.environ` 을 읽지
   않는다** — 이 레포는 그 함정으로 수집 단계에서 한 번 죽은 적이 있다(`app_env` docstring).
2. **잘못된 값을 관대하게 넘기기.** `GRACE_NOTICE_DAYS=20` 은 14일 유예에서 영원히
   발화하지 않는 안내다. 조용히 무시하면 "알림을 켰는데 안 온다"가 되고, 원인은 몇 달 뒤에
   찾는다. `GracePolicy` 의 검증을 그대로 통과시켜 **기동 시점에** 터뜨린다.
"""

from __future__ import annotations

from collections.abc import Mapping

from src.domain.errors import InvalidValue
from src.domain.services.grace_period import (
    DEFAULT_GRACE_DAYS,
    DEFAULT_NOTICE_DAYS_REMAINING,
    GracePolicy,
)
from src.infrastructure.app_env import env_int, env_text

GRACE_DAYS_ENV = "STOREOS_GRACE_DAYS"
GRACE_NOTICE_ENV = "STOREOS_GRACE_NOTICE_DAYS_REMAINING"


def grace_policy_from_env(env: Mapping[str, str] | None = None) -> GracePolicy:
    """env → `GracePolicy`. 미설정이면 [R2] 권고 기본값(14일 · D-13·D-1).

    Raises:
        RuntimeError: 숫자가 아닌 값 (`env_int` 계약).
        InvalidValue: 유예 기간 밖의 안내일 — 영원히 안 오는 알림을 기동 시점에 잡는다.
    """
    days = env_int(GRACE_DAYS_ENV, DEFAULT_GRACE_DAYS, env=env, minimum=1)

    raw = env_text(GRACE_NOTICE_ENV, "", env)
    explicit = bool(raw)
    notices: tuple[int, ...] = (
        tuple(_one_notice(part) for part in raw.split(",") if part.strip())
        if raw
        else DEFAULT_NOTICE_DAYS_REMAINING
    )

    try:
        return GracePolicy(days=days, notice_days_remaining=notices)
    except InvalidValue as exc:
        if explicit:
            raise
        # 🔒 기간만 줄이고 안내일을 안 준 경우다. 기본 안내일을 조용히 버리면 알림이
        #    하나로 줄고 아무도 모른다 — 어떤 노브를 함께 고쳐야 하는지 말하고 멈춘다.
        raise InvalidValue(
            f"{GRACE_DAYS_ENV}={days} leaves the default notice schedule "
            f"{list(DEFAULT_NOTICE_DAYS_REMAINING)} out of range — "
            f"set {GRACE_NOTICE_ENV} to match ({exc})"
        ) from exc


def _one_notice(part: str) -> int:
    text = part.strip()
    try:
        return int(text)
    except ValueError as exc:
        raise RuntimeError(
            f"{GRACE_NOTICE_ENV} must be a comma-separated list of integers — got {text!r}"
        ) from exc
