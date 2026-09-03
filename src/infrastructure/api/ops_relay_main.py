"""ops-relay 진입점 (PLAN_62 Phase 5 · `.infra` D-003).

## 무엇이 여기 있고 무엇이 없는가

**있다** `/healthz` 와 Pub/Sub push 수신구 `/pubsub` 둘뿐이다.

**없다** 제품 라우터 전부. 이 프로세스는 테넌트 데이터에 닿지 않는다.

## 🔴 왜 api 에 붙이지 않는가 (D-003)

두 가지다. 첫째, `api` 는 테넌트 RLS 컨텍스트 위에서만 도는 표면이라 운영 자동화를 얹으면
경계가 오염된다. 둘째가 결정적인데, **이슈 트래커 자격증명을 제품 서비스 계정에 주는
순간** 런타임 시크릿 정합성 검증이 깨지고 프로덕션 배포가 실패한다.

🔒 그 격리는 Terraform 쪽에서도 강제된다: ops 전용 시크릿은 ops SA 에만 바인딩되고 제품
SA 는 그것을 읽지 못한다(`test_service_account_separation.py` 가 양방향으로 지킨다).

## 🔴 ack 와 재시도의 갈림이 여기서 정해진다

Pub/Sub 은 2xx 를 ack 로, 그 외를 nack 로 읽는다. 그래서 응답 코드 하나가 곧 재시도 정책이다.

| 상황 | 응답 | 왜 |
|---|---|---|
| 정상 기록 | 204 | 끝났다 |
| 재전송(중복) | 204 | 재전송은 **예상된 입력**이다. 실패가 아니다 |
| 못 읽는 페이로드 | 204 + ERROR 로그 | 다시 보내도 똑같이 못 읽는다. 무한 재시도만 남는다 |
| 원장 호출 실패 | 500 | 일시 장애일 수 있다. **재시도해야 한다** |

⚠️ 셋째 줄이 미묘하다. 못 읽는 것을 nack 하면 Pub/Sub 이 영원히 다시 보내고, 그 재시도는
비용이면서 아무것도 고치지 못한다. 그렇다고 조용히 버리면 진짜 알림이 사라져도 아무도
모른다. 그래서 ack 하되 **구조화 ERROR 로 남긴다.** 그 로그가 Error Reporting 에 묶인다.
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
import os
from typing import Any

from fastapi import FastAPI, Request, Response

from src.application.ops.record_defect import RecordDefect
from src.domain.ops.defect import UnrecognizedAlert, normalize_alert
from src.infrastructure.api.internal_surface import install_request_hardening
from src.infrastructure.deploy.contracts import healthz
from src.infrastructure.observability.json_formatter import configure_json_logging
from src.infrastructure.ops.discord_mirror import DiscordDefectMirror
from src.infrastructure.ops.github_ledger import GitHubDefectLedger

_log = logging.getLogger(__name__)


def build_record_defect(
    *,
    repository: str = "",
    token: str = "",
    webhook: str = "",
) -> RecordDefect | None:
    """결함 기록 use case 를 조립한다. 자격증명이 없으면 None.

    🔒 **None 을 반환하는 것이 의도다.** 없는 자격증명을 더미로 메우면 릴레이가 서고 나서
    조용히 아무것도 기록하지 않는다. `/pubsub` 이 그때 503 을 내어 Pub/Sub 이 재시도하게 한다.
    백로그가 쌓이는 것이 침묵보다 낫다.
    """
    repository, token, webhook = repository.strip(), token.strip(), webhook.strip()
    if not repository or not token:
        return None

    # 평문 웹훅은 표제가 중간에서 읽힌다. 미러는 있으면 좋은 것이지 필수가 아니므로 떨군다.
    mirror = DiscordDefectMirror(webhook_url=webhook) if webhook.startswith("https://") else None
    return RecordDefect(GitHubDefectLedger(repository=repository, token=token), mirror)


def build_record_defect_from_env() -> RecordDefect | None:
    """env 를 읽어 위 조립기를 부른다.

    🔴 **읽기를 여기서 문자 그대로 한다.** 한때 `source = os.environ if env is None else env`
    로 감싸고 `source.get("OPS_…")` 로 읽었는데, 그러면 `test_env_key_parity` 의 AST 센서가
    그 읽기를 **보지 못한다.** 그 센서는 `os.environ.get`·`os.getenv` 형태만 잡고, 자기
    docstring 에 *"미래 리팩터 우회 차단"* 이라고 적어 둔 바로 그 우회를 내가 만든 셈이었다.

    ⚠️ 결과는 조용하다: 새 운영자 설정 키가 `.env.example` 에 등재되지 않아도 아무것도
    실패하지 않고, 운영자는 그 설정의 존재를 모른 채 기본값에 맡긴다.
    """
    return build_record_defect(
        repository=os.environ.get("OPS_ISSUE_TRACKER_REPO", ""),
        token=os.environ.get("OPS_ISSUE_TRACKER_TOKEN", ""),
        webhook=os.environ.get("OPS_DISCORD_WEBHOOK_URL", ""),
    )


def _decode_push(payload: Any) -> dict[str, Any]:
    """Pub/Sub push 봉투에서 알림 본문을 꺼낸다.

    ⚠️ 봉투는 base64 다. 실패를 `UnrecognizedAlert` 로 올려 위 표의 셋째 줄로 보낸다.
    """
    if not isinstance(payload, dict):
        raise UnrecognizedAlert("push body is not an object")
    message = payload.get("message")
    if not isinstance(message, dict):
        raise UnrecognizedAlert("push body has no message")
    raw = message.get("data")
    if not isinstance(raw, str):
        raise UnrecognizedAlert("push message has no data")
    try:
        decoded = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise UnrecognizedAlert("push data is not valid base64") from exc
    try:
        parsed = json.loads(decoded)
    except json.JSONDecodeError as exc:
        raise UnrecognizedAlert("push data is not valid json") from exc
    if not isinstance(parsed, dict):
        raise UnrecognizedAlert("push data is not an object")
    return parsed


def create_ops_relay_app(recorder: RecordDefect | None = None) -> FastAPI:
    """알림 버스만 소비하는 앱을 만든다."""
    if recorder is None:
        recorder = build_record_defect_from_env()

    app = FastAPI(title="Store OS Ops Relay", version="0.1.0")
    app.state.accepting_traffic = True
    install_request_hardening(app, logger=_log)

    @app.get("/healthz")
    def _liveness(response: Response) -> dict[str, object]:
        result = healthz()
        response.status_code = result.status_code
        return {"status": result.status}

    @app.post("/pubsub")
    async def _push(request: Request, response: Response) -> dict[str, object]:
        if recorder is None:
            # 자격증명 없음. 503 은 nack 이고 Pub/Sub 이 재시도한다. 백로그가 쌓이는 것이
            # 조용히 버려지는 것보다 낫다.
            response.status_code = 503
            _log.error(
                "ops relay has no ledger credentials",
                extra={"event": "ops_relay_unconfigured"},
            )
            return {"status": "unconfigured"}

        try:
            alert = _decode_push(await request.json())
            signal = normalize_alert(alert)
        except UnrecognizedAlert as exc:
            # 🔒 ack 한다. 다시 보내도 똑같이 못 읽는다. 대신 시끄럽게 남긴다.
            _log.error(
                "unrecognized ops alert: %s",
                exc,
                extra={"event": "ops_alert_unrecognized"},
            )
            response.status_code = 204
            return {}
        except Exception:  # noqa: BLE001 (본문 파싱 자체가 깨진 경우)
            _log.exception("ops alert body could not be read", extra={"event": "ops_alert_broken"})
            response.status_code = 204
            return {}

        # ⚠️ 여기서부터의 실패는 **일시 장애일 수 있다.** 삼키지 않는다. 예외가 나가면
        #    `install_request_hardening` 이 500 으로 바꾸고, 500 은 nack 이라 재시도된다.
        result = recorder.execute(signal)
        _log.info(
            "ops alert recorded",
            extra={
                "event": "ops_alert_recorded",
                "defect_fingerprint": signal.fingerprint,
                "status": "duplicate" if result.duplicate else "recorded",
            },
        )
        response.status_code = 204
        return {}

    return app


# 🔒 로깅 설정은 진입점에서만 한다. 이유는 `worker_main` 과 같다.
configure_json_logging(service="storeos-ops-relay")
app = create_ops_relay_app()
