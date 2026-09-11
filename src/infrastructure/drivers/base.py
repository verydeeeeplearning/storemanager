"""드라이버 공통 베이스 — 회복탄력성·관측·egress/credential 강제 (PLAN_02 Phase 1).

`BaseDriver`는 transport seam(Callable)을 주입받아 timeout/5xx를 `DriverError`로 격리하고,
재시도(지수 백오프) 후에도 실패하면 **stale 캐시**로 degrade(graph 비중단)한다. 모든 호출은
egress allowlist + credential_ref 불변식(domain/services/driver_policy)을 통과해야 하며,
`DriverObservation`(attempts·degraded·raw/normalized ref·trace/span)을 기록한다.
transport만 httpx에 의존(HttpxTransport) — 나머지는 프레임워크 독립.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from src.domain.errors import DriverError
from src.domain.interfaces.ports import PolicySnapshot
from src.domain.services.driver_policy import assert_egress_allowed, assert_no_raw_secret
from src.domain.value_objects.driver_data import DriverObservation, DriverResult


class TransportTimeout(Exception):
    """transport 레벨 timeout — BaseDriver가 DriverError로 격리."""


class TransportServerError(Exception):
    """transport 레벨 5xx — 재시도 대상."""

    def __init__(self, status: int) -> None:
        super().__init__(f"server error {status}")
        self.status = status


@dataclass(frozen=True)
class DriverRequest:
    target_host: str
    path: str = "/"
    params: Mapping[str, Any] = field(default_factory=dict)
    arguments: Mapping[str, Any] = field(default_factory=dict)
    # HTTP method — 기본 GET(기존 드라이버 회귀 없음). POST 소스(CODEF·국세청 진위)는 body 동반.
    method: Literal["GET", "POST"] = "GET"
    body: Mapping[str, Any] | None = None
    # POS opts in before response decoding; other sources retain their JSON/text contract.
    exact_json_numbers: bool = False


@dataclass(frozen=True)
class DriverResponse:
    status_code: int
    body: Any


Transport = Callable[["DriverRequest"], "DriverResponse"]
Normalizer = Callable[[Any], Any]


@dataclass
class BaseDriver:
    transport: Transport
    cache: dict[str, Any] = field(default_factory=dict)
    max_retries: int = 2
    backoff_ms: int = 50
    sleeper: Callable[[float], None] = time.sleep
    observations: list[DriverObservation] = field(default_factory=list)

    def call(
        self,
        request: DriverRequest,
        *,
        cache_key: str,
        idempotency_key: str,
        normalizer: Normalizer | None = None,
        policy: PolicySnapshot | None = None,
        trace_id: str = "",
        span_id: str = "",
        per_tool_timeout_ms: int = 0,
        no_cache: bool = False,
    ) -> DriverResult:
        """driver 호출. 실패 시 재시도→stale 캐시→DriverError. 성공 시 캐시 갱신 + 정규화.

        no_cache=True면 성공 응답을 캐시에 보관하지 않는다(PII 응답 잔존 금지 — 국세청 진위
        조회 등). 이 경우 degrade-to-stale 경로가 없어 실패 시 DriverError(fail-closed).
        """
        # 보안 불변식: egress allowlist(fail-closed) + raw secret 금지(credential_ref만).
        # policy 미지정 = allowlist 빈 것으로 간주 → 전 egress 차단(감사 F-I, 우회 금지).
        if policy is None:
            raise DriverError(
                f"egress 거부: policy 미지정 → allowlist 빈 것으로 간주 (fail-closed) "
                f"[{request.target_host}]"
            )
        assert_egress_allowed(request.target_host, policy)
        assert_no_raw_secret(request.arguments)

        attempts = 0
        backoffs: list[int] = []
        for i in range(self.max_retries + 1):
            attempts += 1
            try:
                resp = self.transport(request)
            except (TransportTimeout, TransportServerError):
                self._backoff(i, backoffs)
                continue
            if resp.status_code == 429 or resp.status_code >= 500:
                self._backoff(i, backoffs)
                continue
            if resp.status_code < 200 or resp.status_code >= 300:
                obs = self._observe(
                    "error",
                    attempts,
                    False,
                    False,
                    None,
                    None,
                    tuple(backoffs),
                    trace_id,
                    span_id,
                    per_tool_timeout_ms,
                )
                raise DriverError(
                    f"{request.target_host} HTTP {resp.status_code} 결정적 실패 [{obs.span_id}]"
                )
            return self._success(
                resp,
                cache_key,
                idempotency_key,
                normalizer,
                attempts,
                tuple(backoffs),
                trace_id,
                span_id,
                per_tool_timeout_ms,
                no_cache,
            )

        # 재시도 소진 → stale 캐시로 degrade(graph 비중단), 없으면 DriverError.
        if cache_key in self.cache:
            return self._stale(
                cache_key,
                normalizer,
                attempts,
                tuple(backoffs),
                trace_id,
                span_id,
                per_tool_timeout_ms,
            )
        obs = self._observe(
            "error",
            attempts,
            False,
            False,
            None,
            None,
            tuple(backoffs),
            trace_id,
            span_id,
            per_tool_timeout_ms,
        )
        raise DriverError(
            f"{request.target_host} {attempts}회 시도 실패 (캐시 없음) [{obs.span_id}]"
        )

    def _backoff(self, attempt_index: int, backoffs: list[int]) -> None:
        """마지막 시도가 아니면 지수 백오프 대기 + 스케줄 기록."""
        if attempt_index < self.max_retries:
            delay = self.backoff_ms * (2**attempt_index)
            backoffs.append(delay)
            self.sleeper(delay / 1000)

    def _success(
        self,
        resp: DriverResponse,
        cache_key: str,
        idempotency_key: str,
        normalizer: Normalizer | None,
        attempts: int,
        backoffs: tuple[int, ...],
        trace_id: str,
        span_id: str,
        per_tool_timeout_ms: int,
        no_cache: bool = False,
    ) -> DriverResult:
        if not no_cache:  # PII 응답(국세청 진위 등)은 캐시에 남기지 않는다.
            self.cache[cache_key] = resp.body
        raw_ref = f"raw:{cache_key}:{idempotency_key}"
        normalized = normalizer(resp.body) if normalizer else resp.body
        obs = self._observe(
            "ok",
            attempts,
            False,
            False,
            raw_ref,
            f"norm:{cache_key}",
            backoffs,
            trace_id,
            span_id,
            per_tool_timeout_ms,
        )
        return DriverResult(
            success=True,
            normalized=normalized,
            raw_ref=raw_ref,
            from_cache=False,
            degraded=False,
            attempts=attempts,
            observation=obs,
        )

    def _stale(
        self,
        cache_key: str,
        normalizer: Normalizer | None,
        attempts: int,
        backoffs: tuple[int, ...],
        trace_id: str,
        span_id: str,
        per_tool_timeout_ms: int,
    ) -> DriverResult:
        normalized = normalizer(self.cache[cache_key]) if normalizer else self.cache[cache_key]
        obs = self._observe(
            "degraded",
            attempts,
            True,
            True,
            None,
            f"norm:{cache_key}",
            backoffs,
            trace_id,
            span_id,
            per_tool_timeout_ms,
        )
        return DriverResult(
            success=False,
            normalized=normalized,
            raw_ref=None,
            from_cache=True,
            degraded=True,
            attempts=attempts,
            observation=obs,
        )

    def _observe(
        self,
        status: Any,
        attempts: int,
        from_cache: bool,
        degraded: bool,
        raw_ref: str | None,
        normalized_ref: str | None,
        backoffs: tuple[int, ...],
        trace_id: str,
        span_id: str,
        per_tool_timeout_ms: int,
    ) -> DriverObservation:
        obs = DriverObservation(
            status=status,
            attempts=attempts,
            from_cache=from_cache,
            degraded=degraded,
            raw_ref=raw_ref,
            normalized_ref=normalized_ref,
            latency_ms=0,
            per_tool_timeout_ms=per_tool_timeout_ms,
            trace_id=trace_id,
            span_id=span_id,
            backoffs_ms=backoffs,
        )
        self.observations.append(obs)
        return obs


class HttpxTransport:
    """프로덕션 transport — httpx로 공개 API 직접 호출(프록시 비경유, 진단 §C-2).

    timeout→`TransportTimeout`, 5xx→`TransportServerError`로 변환해 BaseDriver 재시도/격리에
    위임한다. httpx는 이 클래스에서만 의존(나머지 드라이버 로직은 프레임워크 독립). 테스트는
    `httpx.MockTransport`로 네트워크 없이 검증한다.
    """

    def __init__(self, client: Any = None, *, timeout_ms: int = 5000) -> None:
        import httpx

        self._httpx = httpx
        self._client = client or httpx.Client(timeout=timeout_ms / 1000)

    def __call__(self, request: DriverRequest) -> DriverResponse:
        url = f"https://{request.target_host}{request.path}"
        try:
            if request.method == "POST":
                resp = self._client.post(
                    url,
                    params=dict(request.params),
                    json=dict(request.body) if request.body is not None else None,
                )
            else:
                resp = self._client.get(url, params=dict(request.params))
        except self._httpx.TimeoutException as exc:
            raise TransportTimeout(str(exc)) from exc
        if resp.status_code == 429 or resp.status_code >= 500:
            raise TransportServerError(resp.status_code)
        try:
            body = resp.json(parse_float=Decimal) if request.exact_json_numbers else resp.json()
        except (ValueError, InvalidOperation):
            if request.exact_json_numbers:
                raise DriverError("invalid exact-numeric JSON response") from None
            body = resp.text
        return DriverResponse(status_code=resp.status_code, body=body)
