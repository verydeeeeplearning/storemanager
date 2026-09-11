"""Cloud Run 내부 Job에서 tick worker의 readiness와 route를 확인한다.

GitHub Actions runner는 Cloud Run 서비스의 ``internal`` ingress 안쪽에 있지 않다.
따라서 배포 workflow는 이 작은 Job을 같은 VPC에 띄워 scheduler service account의
OIDC token으로 worker URL을 호출한다. 제품 데이터와 외부 효과를 만들지 않도록
검증 환경의 빈 큐에서만 실행하는 배포 스모크다.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2 import id_token


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is required")
    return value


def _call(*, base_url: str, audience: str, path: str, method: str) -> dict[str, Any]:
    token = id_token.fetch_id_token(Request(), audience)
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}{path}",
        headers={"Authorization": f"Bearer {token}"},
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        # The smoke runs in a deployment log.  Never copy an upstream body
        # (which may contain a framework diagnostic or a credential-shaped
        # value) into that log; the status code is enough for routing failure.
        raise RuntimeError(f"worker {path} returned HTTP {exc.code}") from exc
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"worker {path} returned non-JSON") from exc
    if not isinstance(payload, dict):
        raise RuntimeError(f"worker {path} returned a non-object payload")
    return payload


def main() -> int:
    try:
        base_url = _required("TARGET_URL")
        audience = _required("TARGET_AUDIENCE")
        ready = _call(base_url=base_url, audience=audience, path="/readyz", method="GET")
        if ready.get("status") != "ready":
            raise RuntimeError(f"worker readiness is not ready: {ready.get('status')!r}")
        tick = _call(base_url=base_url, audience=audience, path="/tick", method="POST")
        if tick.get("status") != "ok":
            raise RuntimeError(f"worker tick is not ok: {tick.get('status')!r}")
    except (RuntimeError, urllib.error.URLError) as exc:
        print(f"worker route smoke failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"status": "ok", "checked": ["/readyz", "/tick"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
