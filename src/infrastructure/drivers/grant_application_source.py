"""Anonymous, bounded capture of an approved Bizinfo notice; no form-completeness claim."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from hashlib import sha256
from time import monotonic
from typing import Any, cast
from urllib.parse import parse_qsl, urlsplit

import httpx

from src.domain.errors import DriverError, InvalidValue, PermissionDenied
from src.domain.interfaces.ports import (
    APPLICATION_SOURCE_MAX_BYTES,
    ApplicationSourceCapturePort,
    ApplicationSourceRequest,
    FetchedApplicationSource,
    PolicySnapshot,
    TenantScope,
)
from src.infrastructure.drivers.base import (
    BaseDriver,
    DriverRequest,
    DriverResponse,
    TransportTimeout,
)
from src.infrastructure.drivers.bizinfo import BIZINFO_HOST

BIZINFO_SOURCE_HOSTS = (BIZINFO_HOST, "bizinfo.go.kr")
APPLICATION_SOURCE_READ_SECONDS = 5.0
_PATHS = frozenset({"/sii/siia/selectSIIA200Detail.do", "/web/lay1/bbs/S1T122C128/AS/74/view.do"})
_QUERY_KEYS = frozenset({"pblancId", "cpage", "rows", "schEndAt", "schPblancDiv"})


class OfficialGrantApplicationSource(ApplicationSourceCapturePort):
    def __init__(
        self,
        *,
        policy: PolicySnapshot,
        client: Any = None,
        clock: Callable[[], datetime] | None = None,
    ):
        self._policy = policy
        self._client = client or httpx.Client(
            timeout=APPLICATION_SOURCE_READ_SECONDS, trust_env=False, follow_redirects=False
        )
        self._clock = clock or (lambda: datetime.now(UTC))
        self._driver = BaseDriver(transport=self._read)

    def fetch(
        self, request: ApplicationSourceRequest, scope: TenantScope
    ) -> FetchedApplicationSource:
        if scope.tenant_id != request.tenant_id:
            raise PermissionDenied("application source scope differs from its verified case")
        url = urlsplit(request.source_url)
        pairs = parse_qsl(url.query, keep_blank_values=True)
        params = dict(pairs)
        if (
            url.hostname not in BIZINFO_SOURCE_HOSTS
            or url.path not in _PATHS
            or len(pairs) != len(params)
            or set(params) - _QUERY_KEYS
            or params.get("pblancId") != request.external_id
        ):
            raise PermissionDenied("application source is outside the approved official notice")
        key = sha256(request.source_url.encode()).hexdigest()
        result = self._driver.call(
            DriverRequest(target_host=cast(str, url.hostname), path=url.path, params=params),
            cache_key="application-source:" + key,
            idempotency_key="source:" + key,
            policy=self._policy,
            no_cache=True,
        )
        if not result.success or result.from_cache or result.degraded:
            raise DriverError("application source is not a current successful capture")
        mime, body = result.normalized
        try:
            return FetchedApplicationSource(request.source_url, mime, body, self._clock())
        except InvalidValue as exc:
            raise DriverError(str(exc)) from None

    def _read(self, request: DriverRequest) -> DriverResponse:
        started = monotonic()
        outbound = self._client.build_request(
            "GET",
            f"https://{request.target_host}{request.path}",
            params=dict(request.params),
            timeout=APPLICATION_SOURCE_READ_SECONDS,
        )
        # An injected client must not forward unrelated session credentials.
        outbound.headers.pop("authorization", None)
        outbound.headers.pop("cookie", None)
        try:
            response = self._client.send(outbound, stream=True, follow_redirects=False, auth=None)
        except httpx.TimeoutException as exc:
            raise TransportTimeout("official source timeout") from exc
        try:
            if not 200 <= response.status_code < 300:
                return DriverResponse(response.status_code, None)
            mime = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if mime not in {"text/html", "application/pdf"}:
                raise DriverError("official source content type is unsupported")
            body = bytearray()
            for chunk in response.iter_bytes():
                if monotonic() - started >= APPLICATION_SOURCE_READ_SECONDS:
                    raise DriverError("official source response exceeds the time limit")
                if len(body) + len(chunk) > APPLICATION_SOURCE_MAX_BYTES:
                    raise DriverError("official source response exceeds the capture limit")
                body.extend(chunk)
            if not body:
                raise DriverError("official source response is empty")
            return DriverResponse(response.status_code, (mime, bytes(body)))
        finally:
            response.close()
