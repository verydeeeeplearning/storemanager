"""ops-relay 의 응답 코드가 곧 재시도 정책이다 (PLAN_62 Phase 5 · `.infra` D-002·D-003).

## 🔴 Pub/Sub 은 응답 코드를 그렇게 읽는다

2xx 는 ack, 그 외는 nack 이다. 즉 이 파일의 단언들은 "HTTP 예의" 가 아니라 **재시도가
일어나는가**에 대한 진술이다.

| 상황 | 응답 | 왜 |
|---|---|---|
| 정상 기록 | 204 | 끝났다 |
| 재전송(중복) | 204 | 재전송은 예상된 입력이다. 실패가 아니다 |
| 못 읽는 페이로드 | 204 | 다시 보내도 똑같이 못 읽는다 |
| 원장 호출 실패 | 500 | 일시 장애일 수 있다. 재시도해야 한다 |
| 자격증명 없음 | 503 | 백로그가 쌓이는 것이 침묵보다 낫다 |

⚠️ 셋째 줄과 넷째 줄을 뒤집는 것이 이 표면에서 가장 쉬운 실수다. 못 읽는 것을 nack 하면
Pub/Sub 이 영원히 다시 보내고, 일시 장애를 ack 하면 그 결함이 **영영 기록되지 않는다.**
"""

from __future__ import annotations

import base64
import json
import logging

import pytest
from fastapi.testclient import TestClient
from src.application.ops.record_defect import RecordDefect, RecordDefectResult
from src.domain.ops.defect import DefectState
from src.domain.ops.ports import LedgerEntry
from src.infrastructure.api.ops_relay_main import (
    build_record_defect,
    build_record_defect_from_env,
    create_ops_relay_app,
)

_ALERT = {
    "incident": {
        "incident_id": "0.abcdef",
        "resource": {"labels": {"service_name": "storeos-api", "revision_name": "api-00042"}},
        "policy_name": "[Store OS] api_5xx",
        "condition_name": "api 서비스의 5xx 응답",
        "started_at": 1788000000,
        "url": "https://console.cloud.google.com/monitoring/alerting/incidents/0.abcdef",
        "state": "OPEN",
    }
}


def _push(payload: dict) -> dict:
    encoded = base64.b64encode(json.dumps(payload).encode()).decode()
    return {"message": {"data": encoded, "messageId": "1"}, "subscription": "s"}


class _StubRecorder:
    def __init__(self, *, duplicate: bool = False, boom: bool = False) -> None:
        self.calls = 0
        self._duplicate = duplicate
        self._boom = boom

    def execute(self, signal) -> RecordDefectResult:  # noqa: ANN001
        self.calls += 1
        if self._boom:
            raise RuntimeError("issue tracker is down")
        entry = LedgerEntry(ref="1", fingerprint=signal.fingerprint, state=DefectState.OPEN)
        return RecordDefectResult(
            entry=entry, opened=not self._duplicate, reopened=False, duplicate=self._duplicate
        )


def _client(recorder) -> TestClient:  # noqa: ANN001
    return TestClient(create_ops_relay_app(recorder), raise_server_exceptions=False)


def test_a_recorded_alert_is_acked() -> None:
    recorder = _StubRecorder()
    assert _client(recorder).post("/pubsub", json=_push(_ALERT)).status_code == 204
    assert recorder.calls == 1


def test_a_duplicate_is_acked_not_retried() -> None:
    """🔒 재전송은 실패가 아니다. nack 하면 같은 메시지가 영원히 돌아온다."""
    assert (
        _client(_StubRecorder(duplicate=True)).post("/pubsub", json=_push(_ALERT)).status_code
        == 204
    )


@pytest.mark.parametrize(
    "body",
    [
        {"message": {"data": "not-base64!!"}},
        {"message": {"data": base64.b64encode(b"not json").decode()}},
        {"message": {}},
        {"nope": 1},
        _push({"incident": {}}),
    ],
    ids=["bad-base64", "bad-json", "no-data", "no-message", "unusable-incident"],
)
def test_an_unreadable_payload_is_acked_and_logged(
    body: dict, caplog: pytest.LogCaptureFixture
) -> None:
    """🔴 ack 하되 조용하지 않다.

    nack 하면 Pub/Sub 이 영원히 다시 보내고 그 재시도는 아무것도 고치지 못한다. 그렇다고
    조용히 버리면 진짜 알림이 사라져도 아무도 모른다.
    """
    caplog.set_level(logging.ERROR)
    assert _client(_StubRecorder()).post("/pubsub", json=body).status_code == 204
    events = {getattr(record, "event", None) for record in caplog.records}
    assert events & {"ops_alert_unrecognized", "ops_alert_broken"}, (
        "못 읽는 페이로드를 조용히 버렸다. 진짜 알림이 사라져도 아무도 모른다."
    )


def test_a_closed_incident_does_not_open_an_entry() -> None:
    recorder = _StubRecorder()
    closed = {"incident": {**_ALERT["incident"], "state": "CLOSED"}}
    assert _client(recorder).post("/pubsub", json=_push(closed)).status_code == 204
    assert recorder.calls == 0, "알림 해제 통지로 결함을 열었다"


def test_a_ledger_failure_is_nacked_so_it_gets_retried() -> None:
    """🔴 여기를 ack 하면 그 결함은 **영영 기록되지 않는다.**

    원장 호출 실패는 일시 장애일 수 있다. 삼키면 알림이 사라지고, 사라진 알림은 사라졌다는
    사실조차 남기지 않는다.
    """
    response = _client(_StubRecorder(boom=True)).post("/pubsub", json=_push(_ALERT))
    assert response.status_code == 500


def test_an_unconfigured_relay_nacks_instead_of_pretending_to_work() -> None:
    """🔒 자격증명이 없으면 백로그를 쌓는다.

    ack 하면 릴레이가 초록으로 보이면서 아무것도 기록하지 않는다. 그 상태는 "결함이 없다"
    와 구별되지 않는다.
    """
    assert _client(None).post("/pubsub", json=_push(_ALERT)).status_code == 503


def test_the_traceback_never_reaches_the_response() -> None:
    """⚠️ 릴레이도 외부에서 도달 가능한 HTTP 표면이다."""
    response = _client(_StubRecorder(boom=True)).post("/pubsub", json=_push(_ALERT))
    assert "issue tracker is down" not in response.text
    assert "Traceback" not in response.text


# ── 조립 ─────────────────────────────────────────────────────────────────────
def test_missing_credentials_produce_no_recorder_instead_of_a_dummy() -> None:
    """🔒 없는 자격증명을 더미로 메우지 않는다.

    메우면 릴레이가 서고 나서 조용히 아무것도 기록하지 않는다. 하드 기본값은 "미설정" 이
    아니라 **동작**이 된다.
    """
    assert build_record_defect() is None
    assert build_record_defect(repository="o/r") is None
    assert build_record_defect(token="t") is None


def test_credentials_produce_a_recorder() -> None:
    recorder = build_record_defect(repository="owner/repo", token="t")
    assert isinstance(recorder, RecordDefect)


def test_a_non_https_mirror_url_is_refused() -> None:
    """웹훅 URL 이 평문이면 표제가 중간에서 읽힌다."""
    recorder = build_record_defect(
        repository="owner/repo",
        token="t",
        webhook="http://example.com/hook",
    )
    assert isinstance(recorder, RecordDefect)
    assert recorder._mirror is None  # noqa: SLF001 (조립 결과 확인)


def test_the_env_reader_names_the_three_keys_literally(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """🔴 운영자 설정 키는 **문자 그대로** `os.environ.get` 으로 읽는다.

    한때 `source = os.environ if env is None else env` 로 감싸고 `source.get("OPS_…")` 로
    읽었다. 동작은 같지만 `test_env_key_parity` 의 AST 센서가 그 읽기를 **보지 못한다**
    — 그 센서는 `os.environ.get`·`os.getenv` 형태만 잡는다. 결과는 조용하다: 새 운영자
    설정 키가 `.env.example` 에 등재되지 않아도 아무것도 실패하지 않는다.

    ⚠️ 이 테스트는 값이 흘러가는 것을 확인하지만, 진짜 방어는 그 센서다. 여기서는 그
    센서가 읽을 수 있는 형태가 유지되는지를 **동작으로** 고정한다.
    """
    monkeypatch.setenv("OPS_ISSUE_TRACKER_REPO", "owner/repo")
    monkeypatch.setenv("OPS_ISSUE_TRACKER_TOKEN", "t")
    monkeypatch.setenv("OPS_DISCORD_WEBHOOK_URL", "https://example.com/hook")

    recorder = build_record_defect_from_env()
    assert isinstance(recorder, RecordDefect)
    assert recorder._mirror is not None  # noqa: SLF001 (조립 결과 확인)

    monkeypatch.delenv("OPS_ISSUE_TRACKER_TOKEN")
    assert build_record_defect_from_env() is None
