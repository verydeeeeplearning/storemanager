"""공공데이터포털(data.go.kr) 호출 오류 - 일시 장애와 영구 차단을 타입으로 가른다 (연동 백로그 L6).

두 오류는 호출자가 할 일이 정반대다. 일시 장애는 기다리면 풀리므로 다음 주기에 다시 시도하면
된다. 영구 차단은 기다려도 풀리지 않으므로 운영자가 키, 활용신청, 요청 값을 고쳐야 한다. 하나로
묶으면 화면이 영구 차단에도 '잠시 후 다시'를 말하게 된다.

둘 다 `DriverError` 의 하위 형이다. `DriverError` 를 잡던 기존 호출자(감시 배치, 수집 배치)는
그대로 동작하고, 구분이 필요한 호출자만 하위 형을 잡는다. 두 하위 형은 서로의 하위 형이 아니다.

메시지와 속성에는 서비스 키 값을 싣지 않는다.
"""

from __future__ import annotations

from typing import Literal

from src.domain.errors import DriverError

RetryScope = Literal["seconds", "next_day", "unknown"]
"""일시 장애가 풀리는 시간 규모. 초 단위 한도와 일 단위 한도는 대기 시간이 다르다."""


class OpenDataApiError(DriverError):
    """data.go.kr 계열 호출 오류의 공통 부모. 게이트웨이 코드와 원인 분류를 싣는다."""

    def __init__(self, message: str, *, code: str, reason: str) -> None:
        super().__init__(message)
        self.code = code
        self.reason = reason


class OpenDataTransientError(OpenDataApiError):
    """기다리면 풀리는 오류 - 서비스 오류, 시간 초과, 호출 한도."""

    def __init__(
        self,
        message: str,
        *,
        code: str,
        reason: str,
        retry_scope: RetryScope = "unknown",
    ) -> None:
        super().__init__(message, code=code, reason=reason)
        self.retry_scope = retry_scope


class OpenDataBlockedError(OpenDataApiError):
    """기다려도 풀리지 않는 오류 - 키 미승인, 만료, 허용되지 않은 IP, 잘못된 요청."""
