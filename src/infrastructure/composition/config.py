"""composition root · 설정 조각 - env·시크릿·DSN 을 읽는다 (ARCH-5, 2026-09-05).

이 조각은 **다른 조각을 부르지 않는다.** 그래서 `parts` 와 `runtime` 이 자유롭게 가져다
쓸 수 있고, 반대 방향은 생기지 않는다. 여기 있는 것은 값을 읽고 형태를 검사하는 일뿐이며,
객체를 조립하는 일은 하지 않는다.

공개 표면은 `src.infrastructure.composition` 패키지다. 이 조각을 직접 import 하는 것은
테스트가 정의를 갈아 끼울 때뿐이며, 그때는 **정의가 사는 조각을 지목해야 한다**
(`test/harness/test_composition_patch_targets_are_real.py` 가 강제한다).
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, MutableMapping, Sequence
from typing import TYPE_CHECKING, Any, Final, cast

from src.infrastructure.app_env import env_float, env_int, env_text
from src.infrastructure.app_env import is_prod as canonical_is_prod

if TYPE_CHECKING:
    pass

_log = logging.getLogger(__name__)


_log = logging.getLogger(__name__)


def state_db_dsn() -> str | None:
    """운영 State Plane(Postgres RLS) 연결 문자열. 미설정이면 None."""
    return os.environ.get("DATABASE_URL") or os.environ.get("STOREOS_APP_DSN")


PROVIDER_CREDENTIAL_ENV: Final = (
    "DEEPSEEK_API_KEY",
    "OPENAI_API_KEY",
    "TAVILY_API_KEY",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "LANGFUSE_HOST",
    # LangSmith 운영 sink 설정(PLAN_71 C08). 표준 이름 그대로 `.env` 에 적는다.
    # 값이 비어 있으면 올리지 않는다.
    "LANGSMITH_API_KEY",
    "LANGSMITH_PROJECT",
    "LANGSMITH_ENDPOINT",
    "LANGSMITH_WORKSPACE_ID",
)


def load_local_env(
    *,
    path: str = ".env",
    environ: MutableMapping[str, str] | None = None,
    names: Sequence[str] = PROVIDER_CREDENTIAL_ENV,
) -> tuple[str, ...]:
    """개발 환경에서 `.env`의 **provider 크레덴셜만** env로 올린다. 로드된 이름을 돌려준다.

    ## 왜 필요한가 (2026-08-15 실측 결함)

    이 레포에는 `.env`를 `os.environ`으로 올리는 코드가 **한 줄도 없었다**. 그런데
    설정을 읽는 경로는 둘이다 — `Settings`(pydantic-settings, `env_file=".env"`)는
    파일을 보고, `deepseek_api_key()`·`init_chat_model()`은 `os.environ`만 본다.

    그래서 `.env`에 `DEEPSEEK_API_KEY`를 채우면 Tavily만 켜지고 ModelGateway는
    **조용히 미설정**으로 남았다. 에러가 나지 않으니 넣은 사람은 넣었다고 믿는다.
    Cloud Run은 실 env를 주입하므로 프로드에선 안 터진다 — **로컬에서만 다르게 동작**한다.

    ## 규칙

    - 🔒 **allowlist(`names`)에 있는 이름만** 올린다 — 실측으로 배운 규칙이다(위 상수 참조)
    - 🔒 **이미 있는 env는 덮지 않는다.** 배포가 주입한 값이 항상 이긴다
    - 🔒 **`APP_ENV=prod`면 읽지 않는다.** 프로드 시크릿의 출처는 Secret Manager 하나다
      — 이미지에 `.env`가 섞여 들어와도 자격증명이 되지 않는다
    - 빈 값은 올리지 않는다 — 올리면 `"KEY" in environ`이 참이 되어 '설정됨'으로 읽힌다
    - 값이 아니라 **이름만** 반환한다(로그·테스트에 시크릿이 새지 않게)

    호출은 **프로세스 진입점에서만** 한다(import 부수효과 금지). 테스트는 개발자의
    `.env`가 새어들면 머신마다 결과가 달라지므로 live opt-in에서만 부른다.
    """
    target = os.environ if environ is None else environ
    # 🔒 `APP_ENV` 판정은 손으로 하지 않는다. 직접 `== "prod"`로 비교하면
    # `APP_ENV=production` 배포에서 이 가드가 조용히 풀린다 — 감사 #11이 이미 잡은 결함이다.
    if canonical_is_prod(target):
        return ()
    from dotenv import dotenv_values

    parsed = dotenv_values(path)
    loaded: list[str] = []
    for name in names:
        value = parsed.get(name)
        if not _is_filled(value) or name in target:
            continue
        target[name] = cast(str, value)
        loaded.append(name)
    return tuple(loaded)


def _is_filled(value: str | None) -> bool:
    """`.env`의 그 자리에 **실제 값이 적혔는가**.

    ⚠️ `not value`만으로는 부족하다. `dotenv_values`는 **값이 있을 때만** 꼬리주석을
    떼고, 값이 비면 주석 전체를 값으로 돌려준다(실측 2026-08-15):

        KEY=  # 설명     → `'# 설명'`   ← 비었는데 truthy
        KEY=real # 설명  → `'real'`
        KEY=             → `''`

    `uv run --env-file`은 셋 다 올바로 읽는다 — 두 파서가 갈리는 유일한 지점이다.
    그리고 커밋된 `.env.example`의 148개 중 47개가 앞의 형태이며, 거기에 이 함수가
    올리는 키가 **5개** 들어 있다. 즉 `cp .env.example .env`만으로 크레덴셜 자리에
    설명 문구가 앉는다.

    그러면 위 docstring이 약속한 "빈 값은 올리지 않는다"가 깨진다 — `"KEY" in environ`이
    참이 되어 모든 가드가 '설정됨'으로 읽고, 크레덴셜 부재가 fail-closed가 아니라
    **먼 곳의 인증 실패**로 늦게 드러난다.

    `#`로 시작하는 값을 미기입으로 보는 것은 안전한 방향이기도 하다 — 실제 크레덴셜은
    `#`로 시작하지 않고, 설령 그런 값이 있어도 판정은 fail-closed로 떨어진다.
    """
    if not value:
        return False
    return not value.lstrip().startswith("#")


def openai_api_key() -> str | None:
    """OpenAI 키(env 전용). OKF embedding/vision에만 사용한다."""
    return os.environ.get("OPENAI_API_KEY")


def deepseek_api_key() -> str | None:
    """DeepSeek hosted inference key (env only)."""
    return os.environ.get("DEEPSEEK_API_KEY")


def _bounded_int_env(name: str, default: int, *, minimum: int, maximum: int) -> int:
    # 🔒 빈 값은 **미설정**이다(`app_env.env_text` 참조) — `KEY=`를 "형식 오류"로 읽으면
    #    아직 안 채운 항목이 기동을 막는다.
    raw = env_text(name, str(default))
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer — got {raw!r}") from exc
    if not minimum <= value <= maximum:
        raise RuntimeError(f"{name} must be between {minimum} and {maximum}")
    return value


def _bounded_float_env(name: str, default: float, *, minimum: float, maximum: float) -> float:
    raw = os.environ.get(name, str(default))
    try:
        value = float(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be a number") from exc
    if not minimum <= value <= maximum:
        raise RuntimeError(f"{name} must be between {minimum} and {maximum}")
    return value


def _scoped_credential_resolver() -> object | None:
    raw = os.environ.get("STOREOS_SCOPED_CREDENTIALS_JSON")
    if not raw:
        return None
    from src.infrastructure.security.credential_resolver import ScopedCredentialResolver

    return ScopedCredentialResolver.from_json(raw)


_CONNECTION_POOLS: dict[str, Any] = {}


def _conn_factory(dsn: str) -> Callable[[], Any]:
    """DSN 하나에 **풀 하나**를 두고, 그 풀에서 커넥션을 빌려 주는 팩토리 (PLAN_51 Phase 2).

    ## 왜 풀인가

    이전에는 호출마다 `psycopg.connect(dsn)` 했다. trace 이벤트 1건이 3 커넥션을 쓰고
    ReAct recursion limit이 60이므로 run 하나가 **150~200 커넥션**을 새로 열었다.

    ## 왜 이 교체가 안전한가 (2026-08-17 전수 감사)

    1. `with` 없이 팩토리를 호출하는 소비자(= 풀에 반납되지 않는다) → 🔴 감사에서 **"0건"이라
       결론했으나 틀렸다.** `_list_tenant_ids`가 `conn = conn_factory()` 후 손으로 닫고 있었고,
       grep 제외 조건에 `= `를 넣어 정확히 그 패턴을 걸러냈다. 전체 스위트가 잡았다.
       이제 `test/harness/test_connection_factory_contract.py`가 AST로 강제한다 —
       사람의 열거를 신뢰 근거로 쓰지 않는다.
    2. 🔒 세션 GUC 누수 = cross-tenant → **구조적으로 불가**. `GucTenantScope.apply`가
       `set_config(…, true)` 즉 **트랜잭션 로컬**이고(`tenant_scope.py:33-35`) 주석이
       이유를 *"풀링 누수 방지"*로 명시한다. 그 가정은
       `test/integration/test_connection_pool_pg.py`가 고정한다.

    반환값은 커넥션이 **아니라 컨텍스트 매니저**다. `with factory() as conn:` 의 의미는
    같지만(진입 시 커넥션, 종료 시 커밋), 종료가 **닫기 대신 반납**이다.

    ⚠️ **아직 풀을 타지 않는 경로가 있다**: 제품 API 서비스 17곳이 인라인
    `lambda: psycopg.connect(dsn)`으로 조립된다. PLAN_51 범위 밖이라 남겼다 — 그쪽은
    제품 표면 전수 확인이 따로 필요하다.
    """
    pool = _CONNECTION_POOLS.get(dsn)
    if pool is None:
        from psycopg_pool import ConnectionPool

        pool = ConnectionPool(
            dsn,
            # min_size=0: CLI·스크립트가 커넥션을 미리 열지 않게 한다. 첫 요청에 만든다.
            min_size=0,
            max_size=env_int("STOREOS_DB_POOL_MAX", 10, minimum=1, maximum=100),
            timeout=env_float("STOREOS_DB_POOL_TIMEOUT_S", 30.0),
            open=True,
        )
        _CONNECTION_POOLS[dsn] = pool

    def factory() -> Any:
        return pool.connection()

    return factory


def close_connection_pools() -> None:
    """드레인 시 풀을 닫는다. 어떤 실패도 종료를 막지 않는다."""
    for dsn, pool in list(_CONNECTION_POOLS.items()):
        try:
            pool.close()
        except Exception as exc:  # noqa: BLE001 — drain은 실패로 종료를 차단하지 않는다
            _log.warning("connection pool close 실패(무시): %s", type(exc).__name__)
        _CONNECTION_POOLS.pop(dsn, None)


def _required_secret_bytes(name: str) -> bytes:
    """Decode one 32+ byte env secret without logging or returning its source text."""

    import base64
    import binascii

    configured = os.environ.get(name)
    if not configured:
        raise RuntimeError(f"{name} is required")
    try:
        decoded = base64.b64decode(configured, validate=True)
    except (ValueError, binascii.Error):
        decoded = configured.encode("utf-8")
    if len(decoded) < 32:
        raise RuntimeError(f"{name} must contain at least 32 bytes")
    return decoded


def _list_tenant_ids(conn_factory: Callable[[], Any]) -> list[str]:
    """List only scheduler-visible tenant ids through the reviewed DB function.

    🔴 **`with` 를 쓴다 — 손으로 `close()` 하지 않는다**(PLAN_51 Phase 2). 팩토리는 이제 풀의
    컨텍스트 매니저를 돌려주므로 `close()` 를 부르면 `AttributeError` 다. 그리고 닫는 것과
    **반납**하는 것은 다르다 — 손으로 닫으면 커넥션이 풀로 돌아가지 않는다.

    ⚠️ 이 함수가 레포에서 팩토리 결과를 변수에 담던 **유일한** 곳이었고, 풀 전환 감사에서
    이것을 놓쳤다(grep 제외 조건에 `= ` 를 넣어 바로 이 패턴을 걸러냈다). 전체 스위트가 잡았다.
    """
    with conn_factory() as conn, conn.cursor() as cur:
        cur.execute("SELECT tenant_id FROM app.list_tick_tenants()")
        return [str(row[0]) for row in cur.fetchall()]


def _run_tenants(
    tenant_ids: Sequence[str], run_one: Callable[[str], Any]
) -> tuple[list[str], list[str], int, list[str]]:
    """테넌트별 tick을 오류 격리하며 순회한다 (감사 F-G).

    한 테넌트의 claim/drive/dispatch 예외가 나머지 테넌트를 막지 않도록 try/except로 격리하고
    `_log.warning`으로 표면화한다(silent skip 금지). lease 기반 claim이라 미완 run은 다음 tick이
    재개하므로 격리가 안전하다. 반환=(advanced, completed, dispatched, errors[실패 테넌트]).
    """
    advanced: list[str] = []
    completed: list[str] = []
    dispatched = 0
    errors: list[str] = []
    for tid in tenant_ids:
        try:
            report = run_one(tid)
        except Exception as exc:  # noqa: BLE001 — 테넌트 격리(부분 실패가 전체 tick을 막지 않게)
            # 예외 종류를 함께 남긴다 — 메시지만으로는 무엇이 실패했는지 분류할 수 없다.
            _log.warning("tick 테넌트 격리 실패(건너뜀) %s — %s: %s", tid, type(exc).__name__, exc)
            errors.append(tid)
            continue
        advanced.extend(report.advanced)
        completed.extend(report.completed)
        dispatched += report.dispatched
    return advanced, completed, dispatched, errors


def _is_prod() -> bool:
    return canonical_is_prod()
