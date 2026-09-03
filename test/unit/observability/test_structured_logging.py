"""구조화 로그가 JSON 이고 민감정보를 싣지 않는다 (PLAN_62 Phase 4).

## 🔴 착수 시점의 사실: 접근 로그는 한 줄도 나온 적이 없다

2026-09-03 실측이다.

    root level: WARNING | handlers: []
    src.infrastructure.api.internal_surface  INFO enabled: False
    uvicorn 이 설정하는 로거: ['uvicorn', 'uvicorn.access', 'uvicorn.error']

uvicorn 은 root 를 건드리지 않으므로, `install_request_hardening` 의 `logger.info("access …")`
는 레벨 검사에서 걸러진다. 즉 이 Phase 는 로그 형식을 바꾸는 일이 아니라 **로깅을 켜는
일**이다. 그래서 `test_logging_was_not_configured_before_this_phase` 가 그 출발점을 고정한다.

## 왜 이 센서가 필요한가

로그는 Phase 5 에서 GitHub Issue 로 나간다. 즉 로그에 실린 것은 **레포 밖으로 나간다.**
헤더·바디·PII 가 한 번 실리면 되돌릴 수 없다.
"""

from __future__ import annotations

import io
import json
import logging

import pytest
from src.infrastructure.observability.json_formatter import (
    ALLOWED_FIELDS,
    DEFAULT_LOG_LEVEL,
    JsonLogFormatter,
    configure_json_logging,
    owned_handlers,
)


@pytest.fixture
def emit():
    """레코드 하나를 흘려 보내고 파싱된 JSON 을 돌려준다."""

    def _emit(level: int, message: str, *, exc_info=None, extra=None) -> dict:
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        handler.setFormatter(JsonLogFormatter(service="storeos-api", revision="abc123"))
        logger = logging.getLogger(f"test.{level}.{id(stream)}")
        logger.handlers = [handler]
        logger.propagate = False
        logger.setLevel(logging.DEBUG)
        logger.log(level, message, exc_info=exc_info, extra=extra or {})
        return json.loads(stream.getvalue())

    return _emit


def test_the_line_is_json(emit) -> None:
    entry = emit(logging.INFO, "hello")
    assert entry["message"] == "hello"
    assert entry["service"] == "storeos-api"
    assert entry["revision"] == "abc123"
    assert entry["logger"].startswith("test.")


@pytest.mark.parametrize(
    ("level", "expected"),
    [
        (logging.DEBUG, "DEBUG"),
        (logging.INFO, "INFO"),
        (logging.WARNING, "WARNING"),
        (logging.ERROR, "ERROR"),
        (logging.CRITICAL, "CRITICAL"),
    ],
)
def test_the_severity_is_mapped(emit, level: int, expected: str) -> None:
    """Cloud Logging 은 `severity` 를 읽는다.

    ⚠️ 파이썬의 `levelname` 을 그대로 쓰면 안 된다. 매핑이 없으면 전부 DEFAULT 로 떨어지고,
    그러면 **오류만 거르는 알림 정책이 아무것도 세지 못한다.** 정책은 서고 발화만 0이 된다.
    """
    assert emit(level, "x")["severity"] == expected


def test_an_unknown_level_does_not_masquerade_as_a_known_one(emit) -> None:
    assert emit(35, "custom level")["severity"] == "DEFAULT"


class _Boom(RuntimeError):
    pass


def test_an_exception_carries_a_stack_trace_and_the_error_reporting_marker(emit) -> None:
    """예외가 오류 그룹으로 묶이는가.

    🔒 `@type` 표지가 없으면 Error Reporting 이 이 항목을 오류로 집계하지 않는다. 그러면
    같은 예외가 몇 번 났는지 셀 수 없고, 그 부재는 **"오류가 없다" 와 구별되지 않는다**
    ([[zero-firings-looks-like-idle]]).
    """
    try:
        raise _Boom("kaboom")
    except _Boom:
        import sys

        entry = emit(logging.ERROR, "unhandled", exc_info=sys.exc_info())

    assert "_Boom" in entry["stack_trace"]
    assert "kaboom" in entry["stack_trace"]
    assert entry["@type"].endswith("ReportedErrorEvent")


def test_a_plain_line_does_not_claim_to_be_an_error_event(emit) -> None:
    """예외가 없는 줄에 표지가 붙으면 Error Reporting 이 정상 동작을 오류로 센다."""
    entry = emit(logging.ERROR, "just a message")
    assert "@type" not in entry
    assert "stack_trace" not in entry


# ── 민감정보 ─────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "secret",
    [
        "hong@example.com",
        "sk-abcdefghijklmnop",
        "901231-1234567",
        "010-1234-5678",
    ],
)
def test_sensitive_spans_are_redacted_from_the_message(emit, secret: str) -> None:
    entry = emit(logging.INFO, f"lookup failed for {secret} while retrying")
    assert secret not in entry["message"], entry["message"]
    assert "[REDACTED]" in entry["message"]
    # 🥇 구간만 가린다. 줄 전체를 지우면 진단 정보가 함께 사라진다.
    assert "lookup failed for" in entry["message"]
    assert "while retrying" in entry["message"]


def test_sensitive_spans_are_redacted_from_the_stack_trace(emit) -> None:
    """🔴 traceback 은 예외 메시지를 그대로 싣는다. 거기에 PII 가 들어오는 경로가 있다."""
    import sys

    try:
        raise _Boom("no such user: hong@example.com")
    except _Boom:
        entry = emit(logging.ERROR, "unhandled", exc_info=sys.exc_info())

    assert "hong@example.com" not in entry["stack_trace"]
    assert "[REDACTED]" in entry["stack_trace"]


def test_unlisted_extra_fields_are_dropped(emit) -> None:
    """🔒 허용 목록이지 차단 목록이 아니다.

    차단 목록이면 새 필드를 더할 때 그것이 민감한지 아무도 묻지 않는다. 허용 목록이면
    더하는 순간 이 파일이 함께 바뀌어야 하므로 묻게 된다.
    """
    entry = emit(
        logging.INFO,
        "x",
        extra={"run_id": "r-1", "authorization": "Bearer secret", "body": {"pw": "hunter2"}},
    )
    assert entry["run_id"] == "r-1"
    assert "authorization" not in entry
    assert "body" not in entry
    assert "hunter2" not in json.dumps(entry)


def test_the_allowed_fields_carry_no_payload_shaped_names() -> None:
    """허용 목록 자체가 바디·헤더를 들이지 않는가.

    🔒 `main.py` 의 "헤더·바디 로깅 금지" 규율을 목록 수준에서 다시 확인한다. 이름이
    들어오면 그 순간 값도 들어온다.
    """
    forbidden = {"headers", "header", "body", "payload", "authorization", "cookie", "token"}
    assert ALLOWED_FIELDS.isdisjoint(forbidden), sorted(ALLOWED_FIELDS & forbidden)


def test_identifiers_skip_the_pattern_check(emit) -> None:
    """⚠️ 전화 패턴이 uuid4 를 0.37% 오탐한다. 식별자는 그 경로를 타지 않는다.

    `\\b\\d{2,3}-\\d{3,4}-\\d{4}\\b` 는 숫자만으로 된 UUID 그룹 배열에 걸린다. 이 레포는
    그 오탐을 이미 한 번 겪었다([[windows-loopback-splitbrain-20260718]]). 그래서 식별자는
    자유 텍스트가 아니라 구조화 필드로 나간다.
    """
    looks_like_a_phone = "123-4567-8901"
    entry = emit(logging.INFO, "tick done", extra={"run_id": looks_like_a_phone})
    assert entry["run_id"] == looks_like_a_phone
    assert "[REDACTED]" not in entry["run_id"]


# ── 설정 ─────────────────────────────────────────────────────────────────────
def test_configure_installs_exactly_one_handler_of_its_own() -> None:
    """⚠️ 두 번 불러도 핸들러가 쌓이지 않는가.

    쌓이면 같은 줄이 N번 나가고 수집량 과금이 조용히 N배가 된다.
    """
    root = logging.getLogger()
    saved_handlers, saved_level = list(root.handlers), root.level
    try:
        stream = io.StringIO()
        configure_json_logging(service="storeos-worker", revision="r1", stream=stream)
        configure_json_logging(service="storeos-worker", revision="r1", stream=stream)
        assert len(owned_handlers()) == 1

        logging.getLogger("x.y").info("now it emits")
        assert json.loads(stream.getvalue())["message"] == "now it emits"
    finally:
        root.handlers = saved_handlers
        root.setLevel(saved_level)


def test_configure_does_not_evict_someone_elses_handler() -> None:
    """🔴 이 함수는 진입점 모듈의 **import 시점**에 돌고, 그 모듈은 테스트도 import 한다.

    그때 root 에 있는 남의 핸들러 중에는 **pytest 의 로그 캡처 핸들러**가 있다.
    그것을 걷어내면 다른 파일의 로그 단언이 무너지는데, 그 실패는 로깅과 상관없어
    보이는 자리에서 난다.
    """
    root = logging.getLogger()
    saved_handlers, saved_level = list(root.handlers), root.level
    try:
        stranger = logging.StreamHandler(io.StringIO())
        root.addHandler(stranger)
        configure_json_logging(service="s", revision="", stream=io.StringIO())
        assert stranger in root.handlers, "남의 핸들러를 걷어냈다"
    finally:
        root.handlers = saved_handlers
        root.setLevel(saved_level)


def test_the_default_level_is_info_not_debug() -> None:
    """🔴 DEBUG 를 켠 채 두면 수집량 과금이 예산 상한을 깬다(`.infra/spec.md` D-009)."""
    assert DEFAULT_LOG_LEVEL == "INFO"

    root = logging.getLogger()
    saved_handlers, saved_level = list(root.handlers), root.level
    try:
        configure_json_logging(service="s", revision="", stream=io.StringIO())
        assert root.level == logging.INFO
    finally:
        root.handlers = saved_handlers
        root.setLevel(saved_level)


def test_logging_was_not_configured_before_this_phase() -> None:
    """이 Phase 가 무엇을 고쳤는지 기록으로 남긴다.

    🔒 uvicorn 이 root 를 설정하지 않는다는 사실이 이 Phase 전체의 전제다. 언젠가 uvicorn 이
    바뀌면 이 단언이 빨개지고, 그때 전제를 다시 확인하게 된다.
    """
    from uvicorn.config import LOGGING_CONFIG

    assert "root" not in LOGGING_CONFIG
    assert set(LOGGING_CONFIG["loggers"]) == {"uvicorn", "uvicorn.access", "uvicorn.error"}
