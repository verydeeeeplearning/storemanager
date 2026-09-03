"""구조화 로그 포매터 (PLAN_62 Phase 4 · `.infra` W0~W4).

## 🔴 이것은 재포맷이 아니라 **켜는 일**이다

착수 전 실측(2026-09-03)에서 이 레포에는 로깅 설정이 **한 줄도 없었다.**

    root level: WARNING | handlers: []
    src.infrastructure.api.internal_surface  INFO enabled: False

uvicorn 은 자기 로거 셋(`uvicorn`·`uvicorn.access`·`uvicorn.error`)만 설정하고 root 는
건드리지 않는다. 따라서 `install_request_hardening` 이 정성껏 쓰는 접근 로그는 레벨 검사에서
걸러져 **운영에서 한 줄도 나온 적이 없다.** 예외 로그(ERROR)는 레벨을 통과하지만 핸들러가
없어 `logging.lastResort` 로 stderr 에 **평문**으로 떨어진다.

⚠️ 그래서 증상이 없었다. 로그가 없는 것과 조용한 서비스는 같은 화면이다
([[zero-firings-looks-like-idle]]).

## 🔒 민감정보 판정을 두 번 정의하지 않는다

무엇이 민감한지는 `src/domain/services/observability.py` 가 이미 소유한다
(`_SENSITIVE_KEY_PARTS`·`_SENSITIVE_VALUE_PATTERNS`). 여기서 목록을 새로 적으면 사본이 둘이
되고, 둘이 완벽히 일치해도 **둘 다 같은 값으로 틀릴 수** 있다
([[list-agreement-is-not-correctness]]). 도메인의 판정을 그대로 가져다 쓴다.

방향도 맞다: 도메인이 *무엇이 민감한가* 를 정하고, 인프라가 그것을 로그 레코드에 적용한다.

## ⚠️ 전화 패턴은 UUID 를 0.37% 오탐한다

`\\b\\d{2,3}-\\d{3,4}-\\d{4}\\b` 는 uuid4 의 숫자만으로 된 그룹 배열에 걸린다. 확률은
(10/16)^12 ≈ 0.37% 이고, 이 레포는 그 오탐을 **이미 한 번 겪었다**
([[windows-loopback-splitbrain-20260718]]).

🥇 그래서 **식별자는 자유 텍스트에 넣지 않는다.** `run_id`·`tenant_id` 는 허용 목록에 오른
구조화 필드로 나가고 패턴 검사를 거치지 않는다. 패턴 검사는 `message` 에만 건다. 이렇게
가르면 오탐이 진단 정보를 훼손하는 경로가 닫힌다.

## 🔒 필드는 허용 목록이다

`extra=` 로 무엇이 오든 아래 `ALLOWED_FIELDS` 에 없으면 **버린다.** 차단 목록이었다면 새
필드를 더할 때마다 그것이 민감한지 아무도 묻지 않게 된다. 허용 목록이면 더하는 순간 묻게 된다.
"""

from __future__ import annotations

import json
import logging
import os
import traceback
from datetime import UTC, datetime
from typing import Any

from src.domain.services.observability import redact_sensitive_text

#: Cloud Logging 의 severity 로 옮긴 지도. 이름이 다르면 전부 DEFAULT 로 떨어진다.
_SEVERITY: dict[int, str] = {
    logging.DEBUG: "DEBUG",
    logging.INFO: "INFO",
    logging.WARNING: "WARNING",
    logging.ERROR: "ERROR",
    logging.CRITICAL: "CRITICAL",
}

#: 🔒 구조화 필드 허용 목록. 여기 없는 `extra` 키는 버린다.
#:    ⚠️ 식별자는 여기 있으므로 패턴 검사를 거치지 않는다. 위 머리말의 UUID 오탐 참조.
ALLOWED_FIELDS: frozenset[str] = frozenset(
    {
        "event",
        "run_id",
        "tenant_id",
        "capability",
        "defect_fingerprint",
        "status",
        "method",
        "path",
        "duration_ms",
        "attempt",
        "queue",
        "job",
    }
)

#: Error Reporting 이 로그 항목을 오류로 집계하게 하는 표지.
_ERROR_EVENT_TYPE = (
    "type.googleapis.com/google.devtools.clouderrorreporting.v1beta1.ReportedErrorEvent"
)

#: 🔴 기본이 INFO 다. DEBUG 를 켠 채 두면 수집량 과금이 빠르게 늘고, 무료 한도를 넘으면
#:    예산 상한을 깬다(`.infra/spec.md` D-009).
DEFAULT_LOG_LEVEL = "INFO"


class JsonLogFormatter(logging.Formatter):
    """로그 레코드 하나를 Cloud Logging 이 읽는 JSON 한 줄로 만든다.

    🔒 표준 라이브러리만 쓴다. 신규 의존 0개(`.infra/spec.md` D-004).
    """

    def __init__(self, *, service: str, revision: str = "") -> None:
        super().__init__()
        self._service = service
        self._revision = revision

    def format(self, record: logging.LogRecord) -> str:  # noqa: A003 - logging 계약
        entry: dict[str, Any] = {
            "severity": _SEVERITY.get(record.levelno, "DEFAULT"),
            "time": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "message": redact_sensitive_text(record.getMessage()),
            "logger": record.name,
            "service": self._service,
        }
        if self._revision:
            entry["revision"] = self._revision

        for key in ALLOWED_FIELDS:
            if hasattr(record, key):
                entry[key] = getattr(record, key)

        if record.exc_info is not None:
            # 🔒 traceback 은 **로그에만** 남는다. 응답에 싣지 않는 규율은
            #    `install_request_hardening` 이 지킨다.
            entry["stack_trace"] = redact_sensitive_text(
                "".join(traceback.format_exception(*record.exc_info))
            )
            # 이 표지가 있어야 Error Reporting 이 같은 예외를 한 그룹으로 묶는다. 없으면
            # 알림 정책이 셀 것이 없고, 그 부재는 "오류가 없다" 와 구별되지 않는다.
            entry["@type"] = _ERROR_EVENT_TYPE

        return json.dumps(entry, ensure_ascii=False, default=str)


#: 우리가 건 핸들러에 붙이는 표지. 아래 함수가 자기 것만 골라 걷어내는 데 쓴다.
_OWNED = "_storeos_json_handler"


def configure_json_logging(
    *,
    service: str,
    revision: str | None = None,
    level: str | None = None,
    stream: Any | None = None,
) -> logging.Handler:
    """root 로거에 JSON 핸들러 하나를 건다.

    🔴 **root 에 건다.** 개별 로거에 걸면 그 로거를 쓰는 모듈만 구조화되고 나머지는
    `lastResort` 로 평문으로 떨어져, 같은 서비스의 로그가 두 형식으로 섞인다.

    ⚠️ 여러 번 불러도 핸들러가 쌓이지 않게 **우리가 건 것**을 걷어낸다. 쌓이면 같은 줄이
    N번 나가고 수집량 과금이 조용히 N배가 된다.

    🔴 **남의 핸들러는 건드리지 않는다.** 처음에는 root 의 핸들러를 전부 지웠는데, 이 함수는
    진입점 모듈의 **import 시점**에 돈다. 그 모듈을 import 하는 것은 uvicorn 만이 아니라
    테스트도이고, 그때 지워지는 것 중에는 **pytest 의 로그 캡처 핸들러**가 있다. 그러면
    다른 파일의 로그 단언이 무너지는데, 그 실패는 로깅과 아무 상관없어 보이는 자리에서
    난다. 자기 것만 표지로 골라 걷어내면 중복 방지라는 목적은 그대로 달성된다.
    """
    resolved_level = (level or os.environ.get("LOG_LEVEL") or DEFAULT_LOG_LEVEL).upper()
    resolved_revision = revision if revision is not None else os.environ.get("SERVICE_VERSION", "")

    handler = logging.StreamHandler(stream) if stream is not None else logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter(service=service, revision=resolved_revision))
    setattr(handler, _OWNED, True)

    root = logging.getLogger()
    for existing in list(root.handlers):
        if getattr(existing, _OWNED, False):
            root.removeHandler(existing)
    root.addHandler(handler)
    root.setLevel(resolved_level)
    return handler


def owned_handlers() -> list[logging.Handler]:
    """이 모듈이 root 에 건 핸들러. 테스트가 중복 설치를 확인하는 데 쓴다."""
    return [h for h in logging.getLogger().handlers if getattr(h, _OWNED, False)]
