"""트레이스 목적지 검증 — self-host 결정을 코드로 만든다 (PLAN_51 Phase 0 · P0.3).

## 왜 별 모듈인가

`AGENTS.md §5`가 트레이스 싱크를 **self-host Langfuse 하나**로 정한 이유는
*"싱크가 둘이면 국외이전 표면이 두 배"* 다. 그런데 그 결정을 지키는 코드가 없었다 —
`https://cloud.langfuse.com/api/public/otel` 도 경로 검사를 통과하고 Basic 인증까지
붙어 정상 전송됐다. 즉 국외이전 경계가 **env 오타 하나 거리**에 있었다.

이 파일을 따로 둔 이유는 두 가지다:

1. `composition.py`(3,600줄)에 넣으면 이 규칙이 배선 코드 사이에 묻힌다. 목적지 정책은
   그 자체로 읽히는 곳에 있어야 한다.
2. P0.4 센서가 *"`src/` 어디에도 hosted 도메인 문자열이 없다"* 를 검사하는데, 거부 목록
   자체는 당연히 그 문자열을 갖는다. **면제 대상이 파일 하나**여야 센서가 무력해지지 않는다.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from urllib.parse import urlsplit

from src.infrastructure.app_env import is_prod

_log = logging.getLogger(__name__)

#: Langfuse **SaaS** 도메인. allowlist 로도 열 수 없다 — 여는 것은 §5 결정을 무르는 일이고,
#: 그건 코드가 아니라 사람이 문서에서 내릴 결정이다(D-5 계열).
_VENDOR_HOSTED_HOSTS = ("cloud.langfuse.com",)

#: 로컬 개발용 self-host(P0.6 `deploy/local/langfuse`). 평문을 허용하는 유일한 경우다.
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})

HOST_ALLOWLIST_ENV = "STOREOS_TRACE_SINK_HOSTS"


def validated_otlp_endpoint(endpoint: str, *, env: Mapping[str, str] | None = None) -> str:
    """OTLP endpoint 를 검증해 그대로 돌려준다. 위반이면 `RuntimeError`.

    조립 시점에 죽는 것이 의도다. 경고만 남기고 보내면 **인증 헤더까지 실려** 나가고,
    exporter 는 배치라 호출부에 예외를 던지지 않으므로 아무도 실패를 못 본다.

    검사 순서(앞선 것이 이긴다):

    1. 형식 — `http`/`https` 만, 호스트 필수, 자격증명·쿼리·프래그먼트 금지
    2. 벤더 SaaS 도메인 거부 (allowlist 로도 열리지 않는다)
    3. 평문(`http`) — 로컬 호스트 + 비-prod 에서만
    4. 호스트 allowlist — **prod 에서는 필수**. 미설정이면 조립 실패
    """
    source = os.environ if env is None else env
    parsed = urlsplit(endpoint)
    host = (parsed.hostname or "").lower()

    if parsed.scheme not in {"http", "https"} or not host:
        raise RuntimeError(
            f"OTEL_EXPORTER_OTLP_ENDPOINT must be an http(s) URL with a host — got {endpoint!r}"
        )
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise RuntimeError(
            "OTEL_EXPORTER_OTLP_ENDPOINT must not carry credentials, query or fragment"
        )
    if any(host == vendor or host.endswith(f".{vendor}") for vendor in _VENDOR_HOSTED_HOSTS):
        raise RuntimeError(
            f"trace sink {host!r} is vendor-hosted; AGENTS.md §5 requires a self-host "
            "destination (한 싱크로 국외이전 표면을 하나로 유지한다)"
        )
    prod = is_prod(source)
    if parsed.scheme == "http" and (prod or host not in _LOCAL_HOSTS):
        raise RuntimeError(
            f"trace sink {endpoint!r} is plaintext; https is required outside local development"
        )

    allowlist = _host_allowlist(source)
    if not allowlist:
        if prod:
            raise RuntimeError(
                f"{HOST_ALLOWLIST_ENV} must list the self-host trace sink in prod — "
                "미등재 목적지로 조용히 보내지 않는다"
            )
        _log.warning(
            "%s is unset — trace sink host %r is not pinned (dev only)", HOST_ALLOWLIST_ENV, host
        )
        return endpoint
    if host not in allowlist:
        raise RuntimeError(f"trace sink host {host!r} is not listed in {HOST_ALLOWLIST_ENV}")
    return endpoint


def otlp_endpoint_accepted(endpoint: str, *, env: Mapping[str, str] | None = None) -> bool:
    """readiness 용 — 이 목적지로 실제로 보낼 수 있는가.

    readiness 가 "설정됨"이라고 답하는데 조립이 거부하면 롤아웃이 거짓 초록으로 통과한다.
    두 판정을 같은 함수로 묶는다.
    """
    try:
        validated_otlp_endpoint(endpoint, env=env)
    except RuntimeError:
        return False
    return True


def _host_allowlist(env: Mapping[str, str]) -> frozenset[str]:
    raw = env.get(HOST_ALLOWLIST_ENV, "")
    return frozenset(part.strip().lower() for part in raw.split(",") if part.strip())
