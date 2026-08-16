"""전역 쓰기 배치가 쓰는 소유자-롤 접속 해석 (PLAN_47 B7 · Phase 4.1).

## 왜 별도 모듈인가

`run_source_watch`·`ingest_bizinfo_grants` 같은 배치는 **전역 행**(tenant 없음)을 쓴다.
`app` 롤에는 그 테이블에 SELECT만 있고(예: `0073_source_watch_health.sql:65-66`,
`grants_catalog`의 RLS WITH CHECK) 그게 설계다 — 에이전트 경로가 전역 자산을 쓸 수 있으면
낡은 소스를 신선하다고 기록한 뒤 "공고 없음"을 단정할 수 있다.

그래서 이 경로는 **소유자 롤**이 필요하고, 🔒 **app DSN으로 폴백하지 않는다.** 폴백이 있으면
"설정 누락"이 "동작"이 되고, 그 동작은 실패가 아니라 침묵이다.

진입 스크립트가 둘 이상이라 규칙을 한곳에 둔다 — 두 벌이면 한쪽만 고쳐지고, 그 한쪽이
조용히 app DSN을 집는다. 그리고 `src/` 안에 있어야 `test/harness/test_env_key_parity.py`가
이 키의 문서화를 강제한다(스크립트만 읽으면 센서 밖이다).
"""

from __future__ import annotations

import os
from typing import Any, Final

SERVICE_DSN_ENV: Final = ("STOREOS_SERVICE_DSN", "STOREOS_MIGRATION_DSN")
"""소유자 롤 DSN 후보. 뒤쪽이 **실제로 배포된 시크릿**이다(`backend-deploy.yml`).

🔒 `DATABASE_URL`·`STOREOS_APP_DSN`은 **여기 없다.** app 롤로는 전역 행을 못 쓴다.
"""


class ServiceConnFactory:
    """DSN을 들고 다니는 커넥션 팩토리.

    `lambda: psycopg.connect(dsn)` 대신 클래스인 이유는 **테스트가 어떤 DSN으로 만들어졌는지
    볼 수 있어야** 하기 때문이다. 람다는 이음매를 불투명하게 만든다 — app DSN을 넘겨도
    호출자 테스트가 통과한다.
    """

    def __init__(self, dsn: str) -> None:
        self.dsn = dsn

    def __call__(self) -> Any:
        import psycopg

        return psycopg.connect(self.dsn)


def resolve_service_dsn(env: dict[str, str] | None = None) -> str | None:
    """소유자 롤 DSN. 없으면 `None` — 호출자가 **실행하지 않고 종료**해야 한다."""
    source = os.environ if env is None else env
    for key in SERVICE_DSN_ENV:
        value = (source.get(key) or "").strip()
        if value:
            return value
    return None


def service_dsn_missing_message() -> str:
    """진입 스크립트가 공통으로 쓰는 거절 문구."""
    return (
        "service-role DSN 미설정 — 배치를 실행하지 않았다. "
        f"{' 또는 '.join(SERVICE_DSN_ENV)} 를 설정하라. "
        "app DSN(DATABASE_URL·STOREOS_APP_DSN)으로는 전역 행을 쓸 수 없다."
    )
