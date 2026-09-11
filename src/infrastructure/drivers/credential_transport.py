"""credential_ref → 실 secret 주입 transport (PLAN_02 · MON-03 실배선).

드라이버는 raw secret을 보지 않는다(BaseDriver.assert_no_raw_secret). 본 transport가
composition root에서 credential_ref를 실 secret으로 해석해 query param에 주입한 뒤
내부 transport(HttpxTransport)에 위임한다. 위임 request의 arguments는 비워 누출 0.
"""

from __future__ import annotations

from collections.abc import Callable

from src.infrastructure.drivers.base import DriverRequest, DriverResponse, Transport


class CredentialInjectingTransport:
    """arguments[arg_key](credential_ref)를 resolver로 secret 변환 → params[param_name]에 주입."""

    def __init__(
        self,
        inner: Transport,
        *,
        resolver: Callable[[str], str | None],
        arg_key: str,
        param_name: str,
    ) -> None:
        self._inner = inner
        self._resolver = resolver
        self._arg_key = arg_key
        self._param_name = param_name

    def __call__(self, request: DriverRequest) -> DriverResponse:
        params = dict(request.params)
        ref = request.arguments.get(self._arg_key)
        secret = self._resolver(str(ref)) if ref is not None else None
        if secret:
            params[self._param_name] = secret
        injected = DriverRequest(
            target_host=request.target_host,
            path=request.path,
            params=params,
            arguments={},  # 위임 단계엔 credential 미노출
            method=request.method,  # POST 소스(CODEF·국세청) method/body 보존
            body=request.body,
            exact_json_numbers=request.exact_json_numbers,
        )
        return self._inner(injected)
