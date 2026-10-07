"""샌드박스 제어 서비스 계약 — 실 클라이언트를 실 ASGI 앱에 꽂아 잰다 (PLAN_65).

## 🔴 왜 새 스위트가 필요한가 — 단위 대역은 자기가 쓴 답을 채점한다

`test/unit/sandbox/test_remote_sandbox.py` 의 `FakeClient` 는 이 계약의 **실행 가능한
모델**이고, 지금까지 클라이언트 쪽 규약을 지켜 왔다. 그런데 그것은 우리가 쓴 응답을 우리가
읽는 구조라, *"서버가 이 응답을 만들 수 있는가"* 는 한 번도 묻지 않았다. 예를 들어
`FakeClient.delete(url, json=…)` 는 파이썬 함수라 본문 있는 DELETE 를 아무 문제 없이 받지만,
실제 HTTP 계층에서는 그것이 되는지가 별개의 질문이다.

🔒 그래서 이 스위트는 **실 `httpx.Client` 를 실 앱에 붙인다.** `fastapi.testclient.TestClient`
는 `httpx.Client` 의 하위 클래스이고, 요청을 실제 httpx 요청으로 만든 뒤 ASGI 규약으로 앱에
넘긴다. 따라서 라우팅, 본문 파싱, 응답 직렬화가 모두 실물이며, 클라이언트가
`_request_json` 에서 타는 `client.stream(...)` 경로도 함께 지난다.

⚠️ `httpx.ASGITransport` 를 **동기** 클라이언트에 꽂을 수는 없다(비동기 전용이라
   `__enter__` 가 없다). 실측으로 확인한 사실이며, 그래서 같은 일을 하는 `TestClient` 를 쓴다.
   소켓을 지나지는 않으므로 이 스위트가 재는 것은 **앱 경계까지**다. 네트워크 계층의 행동
   (연결 실패·타임아웃)은 단위 스위트가 대역으로 잰다.

## 🔒 `FakeClient` 를 지우지 않는다

그것은 단위 층의 빠른 대역이고 이 파일은 실물 대조다. 둘 다 필요하다. 다만 **같은 것을
주장해야** 하므로, 아래 `test_the_scenarios_match_the_unit_level_double` 이 두 스위트가 같은
시나리오 이름을 다루는지 대조한다. 한쪽만 늘어나면 그 순간 빨개진다.

## 🔒 감사 저장소 대역은 재생을 하지 않는다

단위 스위트의 `FakeAudit` 는 두 번째 `admit` 에서 `replay_result` 를 돌려주므로, 재생
테스트가 **지역 감사 원장**을 재게 된다. 이 파일이 재려는 것은 그 반대편, 즉 **원격 원장이
멱등성의 출처인가**다. 그래서 여기 대역은 언제나 새로 받아들이고, 두 번째 실행이 같은 답을
내는 근거를 서버의 원장에서만 얻게 한다.

## 🔒 대역은 둘뿐이다 — 원장과 실행 엔진

응답의 모양, phase 전이, 되울림, 참조 판정은 전부 실 앱(`src/infrastructure/api/
sandbox_control.py`)이 만든다. 실제 프로세스 실행은 PLAN_65 Phase 3 이 소유하므로 여기서는
참조만 돌려주는 대역을 꽂는다.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from src.domain.interfaces.ports import PolicySnapshot, PolicySnapshotRef, SandboxLimits
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.sandbox import build_remote_sandbox_adapter
from src.infrastructure.sandbox.refs import sandbox_artifact_ref
from src.infrastructure.sandbox.remote import _request_digest

from test.builders import make_identity, make_policy

_ROOT = Path(__file__).resolve().parents[2]
_UNIT_SUITE = _ROOT / "test" / "unit" / "sandbox" / "test_remote_sandbox.py"

_ENDPOINT = "https://sandbox.example.com"
_API_VERSION = "sandbox.v1"
_IMAGE = "registry.example.com/storeos/runner@sha256:" + "a" * 64
_LIMITS = SandboxLimits(1000, 512, 16, 10_000, 32_768, 1_048_576)
_MAX_LIMITS = SandboxLimits(4000, 4096, 64, 60_000, 1_048_576, 8_388_608)
_CONTROL_SECRET = "sandbox-control-secret"

#: 🔒 이 파일과 단위 스위트가 **함께** 다뤄야 하는 계약 시나리오.
#:    이름은 두 파일의 테스트 이름에서 공통으로 찾을 수 있는 조각이어야 한다.
_CONTRACT_SCENARIOS = (
    "ephemeral",
    "replay",
    "recover",
    "digest",
)


class _StubCredentials:
    """제어 자격증명 해석기 — 값이 아니라 참조만 다룬다."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def resolve(self, credential_ref: str, tenant_id: str) -> str:
        self.calls.append((credential_ref, tenant_id))
        return _CONTROL_SECRET


class _StubAudit:
    """감사 저장소 대역.

    ⚠️ **재생을 하지 않는다.** `replay_result` 를 돌려주면 두 번째 `execute` 가 서버에
       닿지 못하고, 그러면 재생 테스트가 원격 원장이 아니라 이 대역을 재게 된다.
    """

    def __init__(self) -> None:
        self.begun: list[Any] = []
        self.finished: list[dict[str, Any]] = []
        self.execute_submitted = False

    def admit(self, request: Any, policy: Any, *, lease_owner: str, lease_seconds: int) -> Any:
        from src.infrastructure.sandbox import SandboxAdmission

        self.begun.append(request)
        return SandboxAdmission(
            "execution-1",
            "audit:sandbox:execution-1",
            lease_owner,
            False,
        )

    def mark_execute_submitted(self, admission: Any, *, tenant_id: str) -> None:
        self.execute_submitted = True

    def finish(self, admission: Any, **values: Any) -> Any:
        self.finished.append({"execution_id": admission.execution_id, **values})
        return values["result"]


class _RefOnlyExecutor:
    """실행 엔진 대역 — 참조만 돌려준다."""

    def __init__(self) -> None:
        self.runs: list[str] = []
        self.timeouts: list[int] = []

    def run(
        self,
        record: Any,
        *,
        argv: Any,
        timeout_ms: int,
        max_output_bytes: int,
        max_artifact_bytes: int,
    ) -> Any:
        from src.infrastructure.api.sandbox_control import ExecutionOutcome

        self.runs.append(record.request_id)
        self.timeouts.append(timeout_ms)
        return ExecutionOutcome(
            exit_code=0,
            stdout_ref=sandbox_artifact_ref(record.tenant_id, record.run_id, "stdout"),
            stderr_ref=sandbox_artifact_ref(record.tenant_id, record.run_id, "stderr"),
            artifact_refs=(),
        )


def _policy_ref(policy: PolicySnapshot) -> PolicySnapshotRef:
    return PolicySnapshotRef(
        tenant_id=policy.tenant_id,
        snapshot_hash=policy.snapshot_hash,
        policy_version=policy.policy_version,
        tool_registry_version=policy.tool_registry_version,
        model_policy_version=policy.model_policy_version,
        tool_policy_version=policy.tool_policy_version,
        budget_policy_version=policy.budget_policy_version,
        approval_policy_version=policy.approval_policy_version,
        data_classification_policy_ref=policy.data_classification_policy_ref,
        redaction_policy_ref=policy.redaction_policy_ref,
        trace_policy_ref=policy.trace_policy_ref,
        delegation_policy_ref=policy.delegation_policy_ref,
        delegation_policy_version=policy.delegation_policy_version,
        delegation_policy_hash=policy.delegation_policy_hash,
        compiled_authorization_digest=policy.compiled_authorization_digest,
        revocation_epoch=policy.revocation_epoch,
    )


def _request(policy: PolicySnapshot, **overrides: Any) -> Any:
    from src.domain.interfaces.ports import SandboxRequest

    values: dict[str, Any] = {
        "request_id": "sandbox-request-1",
        "identity": make_identity(tenant_id=policy.tenant_id),
        "policy_snapshot_ref": _policy_ref(policy),
        "authorization_ref": "tool-auth:v1:signed-receipt",
        "image_ref": _IMAGE,
        "argv": ("python", "-I", "job.py"),
        "input_refs": (),
        "network_allowlist": (),
        "credential_refs": ("cred://sandbox/job-token",),
        "limits": _LIMITS,
    }
    values.update(overrides)
    return SandboxRequest(**values)


def _adapter_over(app: Any) -> tuple[Any, _StubAudit, _StubCredentials, TestClient]:
    """실 클라이언트를 실 앱에 붙인다.

    🔒 `TestClient` 는 `httpx.Client` 다. 요청을 실제로 직렬화해 ASGI 앱에 넘기므로,
       함수 호출로 단락하는 대역과 달리 **서버가 이 응답을 만들 수 있는가**를 묻는다.
    """
    audit = _StubAudit()
    credentials = _StubCredentials()
    client = TestClient(app, base_url=_ENDPOINT)
    adapter = build_remote_sandbox_adapter(
        endpoint=_ENDPOINT,
        api_version=_API_VERSION,
        control_credential_ref="cred://sandbox/control-token",
        credential_resolver=credentials,
        audit_store=audit,
        max_limits=_MAX_LIMITS,
        allowed_network_hosts=frozenset({"api.example.com"}),
        allowed_secret_refs=frozenset({"cred://sandbox/job-token"}),
        client=client,
    )
    return adapter, audit, credentials, client


def _build_app(executor: Any | None = None) -> Any:
    """제어 서비스 앱을 조립한다 — 원장과 실행 엔진만 대역이다."""
    from src.infrastructure.api.sandbox_control import build_sandbox_control_app

    from test.support.sandbox_control_ledger import InMemorySandboxControlLedger

    return build_sandbox_control_app(
        ledger=InMemorySandboxControlLedger(),
        executor=executor or _RefOnlyExecutor(),
        authenticate=lambda token, tenant_id: token == _CONTROL_SECRET,
        max_limits=_MAX_LIMITS,
        api_version=_API_VERSION,
    )


# ---------------------------------------------------------------------------
# 대조 — 이 스위트가 단위 대역과 갈라지지 않게 한다
# ---------------------------------------------------------------------------


def _test_names(path: Path) -> set[str]:
    return set(re.findall(r"^def (test_\w+)", path.read_text(encoding="utf-8"), re.M))


def test_the_unit_level_double_still_exists() -> None:
    """🔒 양성 대조. 단위 스위트가 사라지면 아래 대조가 공허해진다."""
    assert _UNIT_SUITE.is_file(), (
        f"{_UNIT_SUITE} 가 없다. `FakeClient` 는 단위 층의 빠른 대역이므로 지우지 않는다 - "
        "지웠다면 이 파일의 대조도 함께 지워라."
    )
    names = _test_names(_UNIT_SUITE)
    assert len(names) >= 10, f"단위 스위트에서 테스트를 {len(names)}개만 읽었다. 이름 매칭이 깨졌다"


def test_the_scenarios_match_the_unit_level_double() -> None:
    """🚨 **정본 규칙**: 실물 대조와 단위 대역이 같은 계약을 주장해야 한다.

    🔴 한쪽만 늘어나면 그 순간 두 스위트가 다른 것을 말하기 시작한다. 그런데 둘 다 초록이라
       증상이 없다 - 읽는 사람은 계약이 두 층에서 확인됐다고 믿는다.

    🔒 이름 조각으로 대조한다. 완전 일치를 요구하면 층마다 다른 관심사(감사 영속·자격증명
       호출 횟수)까지 옮겨야 해서 규칙이 오탐에 묻힌다.
    """
    unit_names = " ".join(sorted(_test_names(_UNIT_SUITE)))
    here_names = " ".join(sorted(_test_names(Path(__file__))))
    missing = [
        scenario
        for scenario in _CONTRACT_SCENARIOS
        if scenario in unit_names and scenario not in here_names
    ]
    assert not missing, (
        f"단위 대역이 다루는데 실물 대조에는 없는 시나리오: {missing}. "
        "실 앱을 향해 같은 것을 재라 - 대역만 통과하는 계약은 서버가 만들 수 있는지 말하지 않는다."
    )


# ---------------------------------------------------------------------------
# 실물 대조 — 실 클라이언트가 실 앱을 향해 돈다
# ---------------------------------------------------------------------------


@pytest.mark.security
def test_ephemeral_workspace_round_trips_over_real_http() -> None:
    """생성 → 실행 → 철거가 실 HTTP 를 지나 끝나고, 출력은 참조로만 온다."""
    executor = _RefOnlyExecutor()
    adapter, audit, credentials, client = _adapter_over(_build_app(executor))
    with client:
        policy = make_policy(allowed_tools={"sandbox_execute": "R3"})
        request = _request(policy)
        result = adapter.execute(request, policy, GucTenantScope(policy.tenant_id))

    assert result.success is True, f"실행이 실패했다: {result.error_code}"
    assert result.exit_code == 0
    assert result.stdout_ref is not None and result.stdout_ref.startswith("artifact:sandbox:")
    assert result.stderr_ref is not None and result.stderr_ref.startswith("artifact:sandbox:")
    assert audit.finished, "감사 종료가 기록되지 않았다"
    assert executor.runs == [request.request_id], (
        f"실행 엔진 호출이 {executor.runs} 다. 한 번이어야 한다."
    )
    # 🔒 **타임아웃은 원장에서 온다.** 클라이언트는 그 값을 생성 요청에만 싣고 실행 요청에는
    #    싣지 않으므로, 서버가 원장에 적어 두지 않으면 언제 끊어야 하는지 모른다.
    assert executor.timeouts == [_LIMITS.timeout_ms], (
        f"실행기가 받은 시한이 {executor.timeouts} 다. 원장에 적힌 "
        f"{_LIMITS.timeout_ms} 이어야 한다 - 상한이 있는 것처럼 보이는데 실제로는 없다."
    )
    # 🔒 제어 자격증명은 **참조로** 해석된다. 값이 요청에 실리지 않는 것이 이 계약의 전제다.
    assert credentials.calls and all(
        ref.startswith("cred://") for ref, _tenant in credentials.calls
    )


def test_replay_of_the_same_request_id_does_not_execute_twice() -> None:
    """같은 `request_id` 재생이 두 번째 실행을 만들지 않는다 — 원장이 정본이다.

    🔒 지역 감사 대역이 재생을 하지 않으므로, 두 번째 호출은 실제로 서버에 닿는다. 따라서
       같은 답이 나오는 근거는 **원격 원장**뿐이다.
    """
    executor = _RefOnlyExecutor()
    adapter, _audit, _credentials, client = _adapter_over(_build_app(executor))
    with client:
        policy = make_policy(allowed_tools={"sandbox_execute": "R3"})
        request = _request(policy)
        first = adapter.execute(request, policy, GucTenantScope(policy.tenant_id))
        second = adapter.execute(request, policy, GucTenantScope(policy.tenant_id))

    assert second == first
    assert executor.runs == [request.request_id], (
        f"실행 엔진이 {len(executor.runs)}번 불렸다. 재생이 두 번째 실행을 만들었다."
    )


def test_recover_reads_the_ledger_before_replaying_any_effect() -> None:
    """`GET /v1/executions/by-request/{id}` 가 phase 를 정확히 보고한다."""
    adapter, _audit, _credentials, client = _adapter_over(_build_app())
    with client:
        policy = make_policy(allowed_tools={"sandbox_execute": "R3"})
        request = _request(policy)
        adapter.execute(request, policy, GucTenantScope(policy.tenant_id))
        probe = client.get(
            f"/v1/executions/by-request/{request.request_id}",
            headers={
                "Authorization": f"Bearer {_CONTROL_SECRET}",
                "X-StoreOS-Tenant-ID": policy.tenant_id,
                "X-StoreOS-Run-ID": request.identity.run_id,
                "X-StoreOS-Request-Digest": _request_digest(request),
            },
        )

    assert probe.status_code == 200, probe.text
    payload = probe.json()
    assert payload["phase"] == "torn_down"
    assert payload["request_digest"] == _request_digest(request)
    assert payload["teardown_ref"].startswith("teardown:sandbox:")
    # 🔒 출력은 참조로만 온다. 인라인 본문이 섞이면 클라이언트가 계약 위반으로 거절한다.
    assert not any(key in payload for key in ("stdout", "stderr", "output", "content"))


def test_the_recovery_probe_reports_not_found_with_exactly_six_fields() -> None:
    """🔒 준비상태 검사는 이 응답과 **완전 일치**를 요구한다.

    ⚠️ 칸을 하나 더하면 `readiness_probe` 가 `sandbox_recovery_evidence_invalid` 로 죽는데,
       그 실패는 새 칸과 아무 관계 없어 보이는 자리에서 나타난다.
    """
    _adapter, _audit, _credentials, client = _adapter_over(_build_app())
    with client:
        probe = client.get(
            "/v1/executions/by-request/never-seen-1",
            headers={
                "Authorization": f"Bearer {_CONTROL_SECRET}",
                "X-StoreOS-Tenant-ID": "t1",
                "X-StoreOS-Run-ID": "r1",
                "X-StoreOS-Request-Digest": "sha256:" + "0" * 64,
            },
        )

    assert probe.status_code == 200, probe.text
    assert set(probe.json()) == {
        "api_version",
        "tenant_id",
        "run_id",
        "request_id",
        "request_digest",
        "phase",
    }
    assert probe.json()["phase"] == "not_found"


@pytest.mark.security
def test_a_reused_request_id_with_a_different_digest_is_refused() -> None:
    """🔒 권위 되울림이 이 계약의 중심이다 — 없으면 남의 실행 결과를 받고도 모른다.

    🔴 서버가 **원장에 적힌** 되울림 값을 돌려주기 때문에, 같은 `request_id` 를 다른 내용으로
       다시 쓰면 클라이언트가 그것을 알아채고 영구 거절한다. 헤더를 그대로 메아리치는
       구현이었다면 이 재사용은 조용히 통과하고, 앞선 실행의 결과가 새 요청의 답이 된다.
    """
    from src.infrastructure.sandbox import SandboxContractError

    executor = _RefOnlyExecutor()
    adapter, _audit, _credentials, client = _adapter_over(_build_app(executor))
    with client:
        policy = make_policy(allowed_tools={"sandbox_execute": "R3"})
        settled = _request(policy, request_id="sandbox-request-digest-drift")
        adapter.execute(settled, policy, GucTenantScope(policy.tenant_id))
        drifted = _request(
            policy,
            request_id="sandbox-request-digest-drift",
            argv=("python", "-I", "another-job.py"),
        )
        assert _request_digest(drifted) != _request_digest(settled), (
            "두 요청의 다이제스트가 같다 - 이 테스트가 재려는 어긋남이 만들어지지 않았다."
        )
        with pytest.raises(SandboxContractError):
            adapter.execute(drifted, policy, GucTenantScope(policy.tenant_id))

    assert executor.runs == [settled.request_id], (
        f"실행 엔진이 {executor.runs} 로 불렸다. 거절된 요청이 실행을 만들면 안 된다."
    )
