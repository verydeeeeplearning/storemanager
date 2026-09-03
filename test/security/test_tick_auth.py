"""POST /tick은 app-level shared-secret 인증을 강제한다 (PLAN_38 R7).

IAM(Cloud Run OIDC)이 edge 1차 방어선이지만, 앱-레벨 시크릿으로 defense-in-depth.
dev(secret 미설정=None)는 open(하위호환). 인증은 drain/config보다 先(익명 내부상태 누설 금지).
"""

import pytest
from fastapi.testclient import TestClient
from src.infrastructure.api.worker_main import create_worker_app

pytestmark = [pytest.mark.security]


def _spy_runner():  # noqa: ANN202
    calls = {"n": 0}

    def runner() -> dict:
        calls["n"] += 1
        return {"tenants": 0, "advanced": [], "completed": [], "dispatched": 0}

    return runner, calls


def _client(secret, accepting=True):  # noqa: ANN001, ANN202
    runner, calls = _spy_runner()
    app = create_worker_app(readiness_probe=lambda: [], tick_runner=runner, tick_secret=secret)
    app.state.accepting_traffic = accepting
    return TestClient(app), calls


def test_tick_401_without_secret_header():
    client, calls = _client("s3cr3t")
    resp = client.post("/tick")
    assert resp.status_code == 401
    assert calls["n"] == 0  # runner 미호출(외부효과 차단)


def test_tick_401_with_wrong_secret():
    client, calls = _client("s3cr3t")
    resp = client.post("/tick", headers={"Authorization": "Bearer wrong"})
    assert resp.status_code == 401
    assert calls["n"] == 0


def test_tick_200_with_correct_secret():
    client, calls = _client("s3cr3t")
    resp = client.post("/tick", headers={"Authorization": "Bearer s3cr3t"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
    assert calls["n"] == 1


def test_auth_precedes_drain_and_config():
    """drain 중 + 무시크릿 → 401(인증이 503보다 先 — 익명자에게 drain 상태 누설 금지)."""
    client, calls = _client("s3cr3t", accepting=False)
    resp = client.post("/tick")
    assert resp.status_code == 401
    assert calls["n"] == 0


def test_tick_open_when_secret_unset_dev():
    client, calls = _client(None)
    resp = client.post("/tick")
    assert resp.status_code == 200  # dev open(하위호환)
    assert calls["n"] == 1
