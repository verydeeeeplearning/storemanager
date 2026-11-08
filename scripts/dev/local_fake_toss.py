"""로컬 시연 전용 토스 결제 승인·조회 모의 서버.

## 무엇을 위한 도구인가

반복 청구 worker(`scripts/workers/run_recurring_billing.py`)를 실제 토스 호출 없이 로컬에서
수동으로 실행해 보기 위한 도구다. worker는 `BILLING_PROVIDER_MODE=test`일 때만
`BILLING_PROVIDER_BASE_URL`로 루프백 주소를 받는다. 절차는
`docs/operations/RECURRING_BILLING_LOCAL_RUN.md`에 있다.

## 이 서버가 증명하지 않는 것

토스의 실제 동작, 계정 상태, 수수료, 정산은 증명하지 않는다. 증명하는 것은 worker가 보내는
요청의 형태(경로, 인증 헤더, 멱등 키, 본문 필드), 같은 멱등 키의 재생, 응답이 유실된 뒤의
조회 대사, 결제사 쪽 취소 감지 배선뿐이다. 이 구분을 잃지 않도록 응답의 결제 키에
`fake_` 접두사를 붙인다.

## 안전장치

1. `APP_ENV=prod`이면 만들지 않는다.
2. 루프백 주소(`127.0.0.1`, `localhost`, `::1`)에만 묶인다.
3. `test_sk_` 모양이 아닌 키는 401(`UNAUTHORIZED_KEY`)로 거부한다.
4. 배포 이미지에 실리지 않는다(`deploy/api/Dockerfile`은 `scripts/`를 파일 단위로만 복사한다).

## 지원하는 동작

- `POST /v1/billing/{billingKey}` 승인. `post_behavior`로 동작을 고른다.
  `approve`(기본), `lose-response`(결제는 기록하고 응답 없이 연결을 끊는다), `decline`(403
  `REJECT_CARD_COMPANY`), `server-error`(500).
  같은 `Idempotency-Key`는 저장된 응답을 그대로 돌려주고 두 번째 결제를 만들지 않는다.
- `GET /v1/payments/orders/{orderId}` 조회. 없으면 404 `NOT_FOUND_PAYMENT`.
- `POST /__fake__/behavior` 본문 `{"post": "<동작>"}`으로 동작을 바꾼다.
- `POST /__fake__/payments/{orderId}/status` 본문 `{"status": "CANCELED"}`로 저장된 결제의
  상태를 바꾼다(결제사 쪽 환불 재현).
- `GET /__fake__/state` 기록된 결제와 요청 횟수.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import threading
from collections.abc import Mapping, Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import unquote

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
POST_BEHAVIORS = ("approve", "lose-response", "decline", "server-error")
_TEST_SECRET_PREFIX = "test_sk_"
_PROD_VALUES = frozenset({"prod", "production"})


class FakeTossInProduction(RuntimeError):
    """`APP_ENV=prod`에서는 모의 결제사를 만들지 않는다."""


class FakeTossNotLoopback(RuntimeError):
    """모의 결제사는 루프백 주소에만 묶인다."""


class _FakeTossServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], handler: type[BaseHTTPRequestHandler]) -> None:
        super().__init__(address, handler)
        self.lock = threading.Lock()
        self.post_behavior = "approve"
        self.payments: dict[str, dict[str, Any]] = {}
        self.replays: dict[str, dict[str, Any]] = {}
        self.post_count = 0
        self.approved_count = 0
        self.get_count = 0
        self.delete_count = 0
        self.deleted_keys: set[str] = set()
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        raw_host, port = self.server_address[0], self.server_address[1]
        host = raw_host.decode("ascii") if isinstance(raw_host, bytes) else str(raw_host)
        shown = f"[{host}]" if ":" in host else host
        return f"http://{shown}:{port}"

    def serve_in_background(self) -> None:
        self._thread = threading.Thread(
            target=self.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        self._thread.start()

    def shutdown_server(self) -> None:
        self.shutdown()
        self.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)


class _Handler(BaseHTTPRequestHandler):
    server: _FakeTossServer
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - base signature
        return  # 요청 줄에는 빌링키가 들어 있으므로 기록하지 않는다.

    # ── 응답 도구 ──────────────────────────────────────────────────────────

    def _send(self, status: int, body: Mapping[str, Any]) -> None:
        payload = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _drop_connection(self) -> None:
        """응답 없이 연결을 끊는다. 클라이언트에는 전송 오류로 보인다."""
        self.close_connection = True
        try:
            self.connection.shutdown(2)
        except OSError:
            pass

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            parsed = json.loads(raw or b"{}")
        except ValueError:
            return {}
        return parsed if isinstance(parsed, dict) else {}

    def _authorized(self) -> bool:
        header = self.headers.get("Authorization", "")
        if not header.startswith("Basic "):
            return False
        try:
            decoded = base64.b64decode(header[6:]).decode("ascii")
        except (ValueError, UnicodeDecodeError):
            return False
        key = decoded[:-1] if decoded.endswith(":") else decoded
        return key.startswith(_TEST_SECRET_PREFIX) and len(key) >= len(_TEST_SECRET_PREFIX) + 8

    # ── 경로 ───────────────────────────────────────────────────────────────

    def do_DELETE(self) -> None:  # noqa: N802 - http.server contract
        if not self._authorized():
            self._send(401, {"code": "UNAUTHORIZED_KEY"})
            return
        prefix = "/v1/billing/"
        target = self.path.removeprefix(prefix)
        if not self.path.startswith(prefix) or not target or "/" in target:
            self._send(400, {"code": "INVALID_REQUEST"})
            return
        with self.server.lock:
            self.server.delete_count += 1
            self.server.deleted_keys.add(target)
        self._send(200, {})

    def do_POST(self) -> None:  # noqa: N802 - http.server contract
        path = self.path.split("?", 1)[0]
        if path == "/__fake__/behavior":
            self._set_behavior()
        elif path.startswith("/__fake__/payments/") and path.endswith("/status"):
            self._set_payment_status(path)
        elif path.startswith("/v1/billing/") and not path.startswith("/v1/billing/authorizations/"):
            self._charge(path)
        else:
            self._send(404, {"code": "NOT_FOUND", "message": "unknown path"})

    def do_GET(self) -> None:  # noqa: N802 - http.server contract
        path = self.path.split("?", 1)[0]
        if path == "/__fake__/state":
            with self.server.lock:
                self._send(
                    200,
                    {
                        "post_behavior": self.server.post_behavior,
                        "post_count": self.server.post_count,
                        "approved_count": self.server.approved_count,
                        "get_count": self.server.get_count,
                        "orders": sorted(self.server.payments),
                    },
                )
        elif path.startswith("/v1/payments/orders/"):
            self._query(unquote(path.removeprefix("/v1/payments/orders/")))
        else:
            self._send(404, {"code": "NOT_FOUND", "message": "unknown path"})

    def _set_behavior(self) -> None:
        requested = self._read_json().get("post")
        if requested not in POST_BEHAVIORS:
            self._send(400, {"code": "INVALID_BEHAVIOR", "allowed": list(POST_BEHAVIORS)})
            return
        with self.server.lock:
            self.server.post_behavior = str(requested)
        self._send(200, {"post_behavior": requested})

    def _set_payment_status(self, path: str) -> None:
        order_id = unquote(path.removeprefix("/__fake__/payments/").removesuffix("/status"))
        status = self._read_json().get("status")
        with self.server.lock:
            payment = self.server.payments.get(order_id)
            if payment is None or not isinstance(status, str) or not status:
                self._send(404, {"code": "NOT_FOUND_PAYMENT"})
                return
            payment["status"] = status
            self._send(200, {"orderId": order_id, "status": status})

    def _charge(self, path: str) -> None:
        body = self._read_json()
        if not self._authorized():
            self._send(401, {"code": "UNAUTHORIZED_KEY", "message": "invalid secret key"})
            return
        idempotency_key = self.headers.get("Idempotency-Key", "")
        with self.server.lock:
            self.server.post_count += 1
            if idempotency_key and idempotency_key in self.server.replays:
                self._send(200, self.server.replays[idempotency_key])
                return
            behavior = self.server.post_behavior
            if behavior == "decline":
                self._send(403, {"code": "REJECT_CARD_COMPANY", "message": "declined (fake)"})
                return
            if behavior == "server-error":
                self._send(500, {"code": "FAILED_INTERNAL_SYSTEM_PROCESSING", "message": "fake"})
                return
            order_id = str(body.get("orderId") or "")
            amount = body.get("amount")
            if not order_id or type(amount) is not int:
                self._send(400, {"code": "INVALID_REQUEST", "message": "orderId/amount"})
                return
            payment = {
                "orderId": order_id,
                "paymentKey": f"fake_{len(self.server.payments) + 1:06d}_{order_id[-8:]}",
                "totalAmount": amount,
                "currency": "KRW",
                "type": "BILLING",
                "status": "DONE",
                "customerKey": body.get("customerKey"),
                "orderName": body.get("orderName"),
            }
            self.server.payments[order_id] = payment
            self.server.approved_count += 1
            if idempotency_key:
                self.server.replays[idempotency_key] = payment
        if behavior == "lose-response":
            self._drop_connection()
            return
        self._send(200, payment)

    def _query(self, order_id: str) -> None:
        if not self._authorized():
            self._send(401, {"code": "UNAUTHORIZED_KEY", "message": "invalid secret key"})
            return
        with self.server.lock:
            self.server.get_count += 1
            payment = self.server.payments.get(order_id)
            if payment is None:
                self._send(404, {"code": "NOT_FOUND_PAYMENT", "message": "no such order"})
                return
            self._send(200, dict(payment))


def start_fake_toss(
    *,
    env: Mapping[str, str] | None = None,
    host: str = "127.0.0.1",
    port: int = 0,
) -> _FakeTossServer:
    """모의 서버를 만들고 백그라운드로 서비스를 시작한다. `port=0`이면 빈 포트를 고른다."""
    values = os.environ if env is None else env
    if values.get("APP_ENV", "").strip().lower() in _PROD_VALUES:
        raise FakeTossInProduction("local fake Toss server must not run when APP_ENV=prod")
    if host not in LOOPBACK_HOSTS:
        raise FakeTossNotLoopback("local fake Toss server binds to loopback only")
    server = _FakeTossServer((host, port), _Handler)
    server.serve_in_background()
    return server


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18080)
    parser.add_argument("--post-behavior", choices=POST_BEHAVIORS, default="approve")
    args = parser.parse_args(argv)
    server = start_fake_toss(host=args.host, port=args.port)
    server.post_behavior = args.post_behavior
    print(f"fake Toss listening on {server.base_url} (post={server.post_behavior})", flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown_server()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
