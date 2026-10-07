"""샌드박스 제어 서비스가 **거절해야 하는 것**을 거절하는가 (PLAN_65 Phase 2).

## 🔴 왜 별도 파일인가

`test/integration/test_sandbox_control_contract.py` 는 **성공 경로**를 실 클라이언트로
관통시킨다. 그런데 그 경로만 재면, 서버가 무엇이든 받아들여도 초록이다. 거절 규칙은
클라이언트가 보내지 않는 요청을 만들어야 확인할 수 있으므로 여기서 HTTP 를 직접 만든다.

## 🔒 양성 대조를 먼저 둔다

아래 `test_a_well_formed_create_is_accepted` 가 없으면, 앱이 모든 요청을 거절하도록
망가져도 거절 테스트는 전부 통과한다([[empty-criteria-reads-as-pass]] 와 같은 모양이다).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from src.domain.interfaces.ports import SandboxLimits
from src.infrastructure.api.sandbox_control import (
    ExecutionOutcome,
    build_sandbox_control_app,
)
from src.infrastructure.sandbox.refs import sandbox_artifact_ref
from test.support.sandbox_control_ledger import InMemorySandboxControlLedger

_API_VERSION = "sandbox.v1"
_SECRET = "sandbox-control-secret"
_TENANT = "t1"
_RUN = "r1"
_REQUEST = "sandbox-request-1"
_DIGEST = "sha256:" + "b" * 64
_IMAGE = "registry.example.com/storeos/runner@sha256:" + "a" * 64
_MAX_LIMITS = SandboxLimits(4000, 4096, 64, 60_000, 1_048_576, 8_388_608)
_LIMITS = SandboxLimits(1000, 512, 16, 10_000, 32_768, 1_048_576)

_AUTH = {"Authorization": f"Bearer {_SECRET}", "X-StoreOS-Sandbox-Version": _API_VERSION}


class _RefOnlyExecutor:
    def __init__(self, *, foreign_tenant: bool = False) -> None:
        self.runs: list[str] = []
        self.timeouts: list[int] = []
        self._foreign_tenant = foreign_tenant

    def run(
        self,
        record: Any,
        *,
        argv: Any,
        timeout_ms: int,
        max_output_bytes: int,
        max_artifact_bytes: int,
    ) -> ExecutionOutcome:
        self.runs.append(record.request_id)
        self.timeouts.append(timeout_ms)
        tenant = "someone-else" if self._foreign_tenant else record.tenant_id
        return ExecutionOutcome(
            exit_code=0,
            stdout_ref=sandbox_artifact_ref(tenant, record.run_id, "stdout"),
            stderr_ref=sandbox_artifact_ref(tenant, record.run_id, "stderr"),
        )


def _app(
    *,
    ledger: InMemorySandboxControlLedger | None = None,
    executor: Any | None = None,
) -> Any:
    return build_sandbox_control_app(
        ledger=ledger or InMemorySandboxControlLedger(),
        executor=executor or _RefOnlyExecutor(),
        authenticate=lambda token, tenant_id: token == _SECRET,
        max_limits=_MAX_LIMITS,
        api_version=_API_VERSION,
        health_evidence_ref="probe:sandbox-health",
        execution_evidence_ref="probe:sandbox-execution",
    )


def _create_body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "api_version": _API_VERSION,
        "tenant_id": _TENANT,
        "run_id": _RUN,
        "request_id": _REQUEST,
        "request_digest": _DIGEST,
        "policy_snapshot_hash": "h1",
        "tool_registry_version": "tr1",
        "image_ref": _IMAGE,
        "workspace": {
            "ephemeral": True,
            "root_filesystem": "ephemeral",
            "host_mounts": [],
            "mounts": [],
        },
        "network": {"mode": "deny", "allowlist": []},
        "credential_refs": ["cred://sandbox/job-token"],
        "input_refs": [],
        "limits": {
            "cpu_millis": _LIMITS.cpu_millis,
            "memory_mb": _LIMITS.memory_mb,
            "max_processes": _LIMITS.max_processes,
            "timeout_ms": _LIMITS.timeout_ms,
            "max_output_bytes": _LIMITS.max_output_bytes,
            "max_artifact_bytes": _LIMITS.max_artifact_bytes,
        },
    }
    body.update(overrides)
    return body


def _execute_body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "api_version": _API_VERSION,
        "tenant_id": _TENANT,
        "run_id": _RUN,
        "request_id": _REQUEST,
        "request_digest": _DIGEST,
        "argv": ["python", "-I", "job.py"],
        "shell": False,
        "max_output_bytes": _LIMITS.max_output_bytes,
        "max_artifact_bytes": _LIMITS.max_artifact_bytes,
    }
    body.update(overrides)
    return body


# ---------------------------------------------------------------------------
# 양성 대조 — 거절 규칙이 공허하지 않게 한다
# ---------------------------------------------------------------------------


def test_a_well_formed_create_is_accepted() -> None:
    """🔒 이것이 없으면 모두 거절하는 앱도 아래 규칙을 전부 통과한다."""
    with TestClient(_app()) as client:
        response = client.post("/v1/workspaces", json=_create_body(), headers=_AUTH)

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["request_digest"] == _DIGEST
    assert payload["workspace_id"].startswith("ws-")


def test_creating_the_same_request_twice_returns_the_same_workspace() -> None:
    """🔒 생성은 멱등이다. 재시도가 두 번째 작업공간을 만들면 철거가 하나를 놓친다."""
    with TestClient(_app()) as client:
        first = client.post("/v1/workspaces", json=_create_body(), headers=_AUTH)
        second = client.post("/v1/workspaces", json=_create_body(), headers=_AUTH)

    assert first.status_code == second.status_code == 200
    assert first.json()["workspace_id"] == second.json()["workspace_id"]


# ---------------------------------------------------------------------------
# 거절 — 인증·버전·격리·한도·참조
# ---------------------------------------------------------------------------


def test_a_request_without_a_bearer_token_is_refused() -> None:
    ledger = InMemorySandboxControlLedger()
    with TestClient(_app(ledger=ledger)) as client:
        response = client.post("/v1/workspaces", json=_create_body())

    assert response.status_code == 401, response.text
    assert ledger.read(tenant_id=_TENANT, request_id=_REQUEST) is None, (
        "인증 없는 요청이 원장에 줄을 남겼다 - 거절은 흔적을 남기지 않아야 한다."
    )


def test_a_wrong_bearer_token_is_refused() -> None:
    with TestClient(_app()) as client:
        response = client.post(
            "/v1/workspaces",
            json=_create_body(),
            headers={"Authorization": "Bearer not-the-control-secret"},
        )

    assert response.status_code == 401, response.text


def test_a_malformed_body_without_a_token_is_refused_before_it_is_explained() -> None:
    """🚨 **정본 규칙**: 인증 없는 호출자는 바디 형식을 배우지 못한다.

    🔴 `_authority_guard` 는 인증을 먼저 하지만 FastAPI 의 바디 검증은 **그 함수보다 앞서**
       끝난다. 그래서 토큰 없는 호출이 빈 바디를 보내면 422 가 필수 필드를 하나하나
       알려 주었다(실측 2026-09-06). 즉 그 함수가 막으려던 누출이 한 겹 위에서 열려 있었다.

    🔒 답의 몸통이 `_authority_guard` 의 401 과 **글자까지 같아야** 한다. 다르면 두 거절을
       구별할 수 있고, 구별할 수 있으면 바디가 형식을 통과했는지를 알아낼 수 있다.
    """
    with TestClient(_app()) as client:
        blind = client.post("/v1/workspaces", json={})
        named = client.post("/v1/workspaces", json=_create_body(), headers={})

    assert blind.status_code == 401, blind.text
    assert blind.json() == {"detail": "sandbox_control_credential_missing"}
    assert named.status_code == 401
    assert blind.json() == named.json(), "형식이 맞는 요청과 틀린 요청의 거절이 구별된다"
    for leaked in ("request_digest", "image_ref", "limits", "field required"):
        assert leaked not in blind.text, f"거절이 계약의 모양을 알려 준다: {blind.text}"

    wrong = {"Authorization": "Bearer not-the-secret"}
    with TestClient(_app()) as client:
        bad_blind = client.post("/v1/workspaces", json={}, headers=wrong)
        bad_named = client.post("/v1/workspaces", json=_create_body(), headers=wrong)
    assert bad_blind.status_code == bad_named.status_code == 401
    assert bad_blind.json() == bad_named.json(), "틀린 토큰에서도 두 거절이 구별된다"


def test_an_authenticated_caller_still_learns_what_was_wrong() -> None:
    """🔒 양성 대조. 위 규칙이 *"항상 401"* 로 넓어지면 정상 클라이언트가 고칠 수 없다."""
    with TestClient(_app()) as client:
        response = client.post("/v1/workspaces", json={"api_version": _API_VERSION}, headers=_AUTH)
    assert response.status_code == 422, response.text
    assert "tenant_id" in response.text


def test_an_api_version_drift_is_refused() -> None:
    """🔴 버전이 다르면 응답 모양의 전제가 다르다. 조용히 처리하면 되울림이 어긋난다."""
    with TestClient(_app()) as client:
        response = client.post(
            "/v1/workspaces", json=_create_body(api_version="sandbox.v2"), headers=_AUTH
        )

    assert response.status_code == 409, response.text
    assert response.json()["error_code"] == "sandbox_api_version_drift"


def test_a_non_ephemeral_workspace_is_refused() -> None:
    """🔒 격리는 이 서비스가 파는 것이다. 조용히 무시하면 호출자는 받았다고 믿는다."""
    with TestClient(_app()) as client:
        response = client.post(
            "/v1/workspaces",
            json=_create_body(
                workspace={
                    "ephemeral": False,
                    "root_filesystem": "persistent",
                    "host_mounts": ["/etc"],
                    "mounts": [],
                }
            ),
            headers=_AUTH,
        )

    assert response.status_code == 409, response.text
    assert response.json()["error_code"] == "sandbox_workspace_must_be_ephemeral"


def test_limits_above_the_server_maximum_are_refused() -> None:
    over = _create_body()
    over["limits"]["memory_mb"] = _MAX_LIMITS.memory_mb + 1
    with TestClient(_app()) as client:
        response = client.post("/v1/workspaces", json=over, headers=_AUTH)

    assert response.status_code == 409, response.text
    assert response.json()["error_code"] == "sandbox_limits_exceed_server_maximum"


def test_a_credential_value_instead_of_a_reference_is_refused() -> None:
    """🔒 서버는 시크릿 **값**을 받지 않는다. 받으면 그 값이 요청 로그에 남는다."""
    with TestClient(_app()) as client:
        response = client.post(
            "/v1/workspaces",
            json=_create_body(credential_refs=["sk-live-not-a-reference"]),
            headers=_AUTH,
        )

    assert response.status_code == 409, response.text
    assert response.json()["error_code"] == "sandbox_credentials_must_be_refs"


def test_an_input_ref_owned_by_another_tenant_is_refused() -> None:
    with TestClient(_app()) as client:
        response = client.post(
            "/v1/workspaces",
            json=_create_body(
                input_refs=[sandbox_artifact_ref("someone-else", _RUN, "input.json")]
            ),
            headers=_AUTH,
        )

    assert response.status_code == 409, response.text
    assert response.json()["error_code"] == "sandbox_input_ref_invalid"


def test_a_reused_request_id_with_a_different_digest_is_refused() -> None:
    """🔴 같은 요청 식별자를 다른 내용으로 다시 쓰면 앞선 실행의 결과가 새 답이 된다."""
    with TestClient(_app()) as client:
        client.post("/v1/workspaces", json=_create_body(), headers=_AUTH)
        response = client.post(
            "/v1/workspaces",
            json=_create_body(request_digest="sha256:" + "c" * 64),
            headers=_AUTH,
        )

    assert response.status_code == 409, response.text
    assert response.json()["error_code"] == "sandbox_request_digest_conflict"


def test_an_execution_output_ref_for_another_tenant_never_reaches_the_ledger() -> None:
    """🚨 실행 엔진이 남의 테넌트 참조를 만들면 **원장에 적기 전에** 막는다.

    🔒 클라이언트도 같은 참조를 거절하지만, 그때는 이미 원장에 적힌 뒤다. 그러면 이후 모든
       복구 조회가 같은 잘못된 값을 되돌려주고, 재시도로는 빠져나올 수 없다.
    """
    ledger = InMemorySandboxControlLedger()
    executor = _RefOnlyExecutor(foreign_tenant=True)
    with TestClient(_app(ledger=ledger, executor=executor), raise_server_exceptions=False) as (
        client
    ):
        created = client.post("/v1/workspaces", json=_create_body(), headers=_AUTH)
        workspace_id = created.json()["workspace_id"]
        response = client.post(
            f"/v1/workspaces/{workspace_id}/execute", json=_execute_body(), headers=_AUTH
        )

    assert response.status_code == 500, response.text
    assert response.json()["error_code"] == "sandbox_artifact_ref_invalid"
    record = ledger.read(tenant_id=_TENANT, request_id=_REQUEST)
    assert record is not None
    assert record.exit_code is None and record.stdout_ref is None, (
        "잘못된 참조가 원장에 적혔다 - 이후 복구 조회가 계속 같은 값을 돌려준다."
    )


def test_executing_a_workspace_that_does_not_match_the_request_is_refused() -> None:
    with TestClient(_app()) as client:
        client.post("/v1/workspaces", json=_create_body(), headers=_AUTH)
        response = client.post(
            "/v1/workspaces/ws-someone-elses/execute", json=_execute_body(), headers=_AUTH
        )

    assert response.status_code == 409, response.text
    assert response.json()["error_code"] == "sandbox_workspace_mismatch"


# ---------------------------------------------------------------------------
# 준비상태 검사 — 클라이언트가 요구하는 **완전 일치**를 실물로 확인한다
# ---------------------------------------------------------------------------


def test_the_readiness_probe_contract_is_satisfied_end_to_end() -> None:
    """🚨 준비상태 검사는 세 응답과 **완전 일치**를 요구한다.

    🔒 칸 하나를 더하거나 빼면 `sandbox_health_evidence_invalid` 같은 코드로 죽는데, 그 실패
       메시지는 어느 칸이 어긋났는지 말하지 않는다. 그래서 실 클라이언트로 직접 재 둔다.
    """
    from src.infrastructure.sandbox import build_remote_sandbox_adapter

    class _Credentials:
        def resolve(self, credential_ref: str, tenant_id: str) -> str:
            return _SECRET

    class _Audit:
        def admit(self, *args: Any, **kwargs: Any) -> Any:  # pragma: no cover - 미사용
            raise AssertionError("준비상태 검사는 감사 저장소를 부르지 않는다")

        def mark_execute_submitted(self, *args: Any, **kwargs: Any) -> None:  # pragma: no cover
            raise AssertionError("준비상태 검사는 감사 저장소를 부르지 않는다")

        def finish(self, *args: Any, **kwargs: Any) -> Any:  # pragma: no cover - 미사용
            raise AssertionError("준비상태 검사는 감사 저장소를 부르지 않는다")

    ledger = InMemorySandboxControlLedger()
    with TestClient(_app(ledger=ledger), base_url="https://sandbox.example.com") as client:
        adapter = build_remote_sandbox_adapter(
            endpoint="https://sandbox.example.com",
            api_version=_API_VERSION,
            control_credential_ref="cred://sandbox/control-token",
            credential_resolver=_Credentials(),
            audit_store=_Audit(),
            max_limits=_MAX_LIMITS,
            allowed_network_hosts=frozenset(),
            allowed_secret_refs=frozenset({"cred://sandbox/job-token"}),
            client=client,
        )
        adapter.readiness_probe(
            tenant_id=_TENANT,
            timeout_ms=5_000,
            health_path="/v1/probes/health",
            execution_path="/v1/probes/execution",
            profile="default",
            health_evidence_ref="probe:sandbox-health",
            execution_evidence_ref="probe:sandbox-execution",
        )

    # 🔒 *"부작용 없음"* 은 주장이 아니라 측정이다. 검사가 원장에 줄을 남기면 거짓이 된다.
    assert ledger.read(tenant_id=_TENANT, request_id="readiness") is None


def test_the_readiness_probe_fails_when_the_evidence_reference_disagrees() -> None:
    """🔒 음성 대조. 위 검사가 무엇이든 통과시키는 것이 아님을 고정한다."""
    from src.infrastructure.sandbox import SandboxContractError, build_remote_sandbox_adapter

    class _Credentials:
        def resolve(self, credential_ref: str, tenant_id: str) -> str:
            return _SECRET

    with TestClient(_app(), base_url="https://sandbox.example.com") as client:
        adapter = build_remote_sandbox_adapter(
            endpoint="https://sandbox.example.com",
            api_version=_API_VERSION,
            control_credential_ref="cred://sandbox/control-token",
            credential_resolver=_Credentials(),
            audit_store=object(),
            max_limits=_MAX_LIMITS,
            allowed_network_hosts=frozenset(),
            allowed_secret_refs=frozenset({"cred://sandbox/job-token"}),
            client=client,
        )
        with pytest.raises(SandboxContractError):
            adapter.readiness_probe(
                tenant_id=_TENANT,
                timeout_ms=5_000,
                health_path="/v1/probes/health",
                execution_path="/v1/probes/execution",
                profile="default",
                health_evidence_ref="probe:some-other-evidence",
                execution_evidence_ref="probe:sandbox-execution",
            )


def test_a_ledger_row_with_a_phase_outside_the_contract_is_not_served() -> None:
    """🔒 원장에 계약 밖 상태가 적히면 **서버에서** 막는다.

    🔴 그대로 내보내면 클라이언트가 `sandbox_recovery_phase_invalid` 로 영구 거절하는데,
       원인이 원장에 있다는 것은 응답 어디에도 보이지 않는다. 재시도로도 빠져나올 수 없다.
    """
    from src.infrastructure.api.sandbox_control import WorkspaceRecord

    ledger = InMemorySandboxControlLedger()
    ledger.open(
        WorkspaceRecord(
            tenant_id=_TENANT,
            run_id=_RUN,
            request_id=_REQUEST,
            request_digest=_DIGEST,
            workspace_id="ws-planted",
            phase="haunted",
        )
    )
    with TestClient(_app(ledger=ledger), raise_server_exceptions=False) as client:
        response = client.get(
            f"/v1/executions/by-request/{_REQUEST}",
            headers={
                "Authorization": f"Bearer {_SECRET}",
                "X-StoreOS-Tenant-ID": _TENANT,
                "X-StoreOS-Run-ID": _RUN,
                "X-StoreOS-Request-Digest": _DIGEST,
            },
        )

    assert response.status_code == 500, response.text
    assert response.json()["error_code"] == "sandbox_ledger_phase_invalid"


# ---------------------------------------------------------------------------
# 조립 — 한쪽이 정하는 값을 양쪽이 각자 정하지 않게 한다
# ---------------------------------------------------------------------------


def test_the_control_app_has_no_default_api_version() -> None:
    """🚨 **정본 규칙**: 서버가 `api_version` 기본값을 가지면 안 된다.

    🔴 실측 2026-09-06. 클라이언트 조립(`composition/parts.py`)이 `SANDBOX_API_VERSION` 을
       읽고 기본값 `"v1"` 을 쓴다. 서버가 자기 기본값을 따로 가지면, 둘 다 기본값으로 뜬
       배포에서 두 값이 다를 수 있고 그때 **모든 요청이 `sandbox_api_version_drift` 로
       거절된다.** 그 실패는 첫 도구 실행에서야 보이고, 원인이 버전 문자열이라는 것은
       화면 어디에도 없다.

    🔒 값을 여기서 정하지 않는다. 요구하는 것은 **양쪽이 한 출처에서 받을 것** 하나다.
    """
    import inspect

    from src.infrastructure.composition import parts

    signature = inspect.signature(build_sandbox_control_app)
    parameter = signature.parameters["api_version"]
    assert parameter.default is inspect.Parameter.empty, (
        f"`api_version` 이 기본값 {parameter.default!r} 을 가진다. 클라이언트가 읽는 "
        "`SANDBOX_API_VERSION` 과 조용히 갈라질 수 있으므로 조립에서 명시하게 하라."
    )

    source = Path(parts.__file__).read_text(encoding="utf-8")
    assert "SANDBOX_API_VERSION" in source, (
        "클라이언트 조립이 더 이상 `SANDBOX_API_VERSION` 을 읽지 않는다. 이 규칙이 근거로 "
        "삼은 짝이 사라졌으므로, 두 쪽이 어디서 버전을 받는지 다시 정하고 이 테스트도 고쳐라."
    )
