"""샌드박스 제어 서비스 계약 — 실 클라이언트를 실 ASGI 앱에 꽂아 잰다 (PLAN_65 Phase 1).

## 🔴 왜 새 스위트가 필요한가 — 단위 대역은 자기가 쓴 답을 채점한다

`test/unit/sandbox/test_remote_sandbox.py` 의 `FakeClient` 는 이 계약의 **실행 가능한
모델**이고, 지금까지 클라이언트 쪽 규약을 지켜 왔다. 그런데 그것은 우리가 쓴 응답을 우리가
읽는 구조라, *"서버가 이 응답을 만들 수 있는가"* 는 한 번도 묻지 않았다. 예를 들어
`FakeClient.delete(url, json=…)` 는 파이썬 함수라 본문 있는 DELETE 를 아무 문제 없이 받지만,
실제 HTTP 계층에서는 그것이 되는지가 별개의 질문이다.

🔒 그래서 이 스위트는 **실 `httpx.Client` 를 `ASGITransport` 로 실 앱에 붙인다.** 클라이언트는
`_request_json` 에서 `client.stream(...)` 이 있으면 그 경로를 타므로, 여기서는 단위 테스트가
타지 않는 스트리밍 경로와 실제 요청·응답 직렬화가 함께 검증된다.

## 🔒 `FakeClient` 를 지우지 않는다

그것은 단위 층의 빠른 대역이고 이 파일은 실물 대조다. 둘 다 필요하다. 다만 **같은 것을
주장해야** 하므로, 아래 `test_the_scenarios_match_the_unit_level_double` 이 두 스위트가 같은
시나리오 이름을 다루는지 대조한다. 한쪽만 늘어나면 그 순간 빨개진다.

## ⚠️ RED 인 이유와 푸는 방법

`src/infrastructure/api/sandbox_control.py` 가 아직 없다. 마커가 자동 skip 하므로 CI 는
초록이고, PLAN_65 Phase 2 가 앱을 세우면 마커를 떼며 GREEN 으로 넘어간다.

🔒 앱 임포트를 **함수 안에서** 한다. 모듈 수준에서 하면 수집 단계에서 ImportError 가 나고,
   그것은 skip 이 아니라 **오류**다 — 마커가 막아 주지 못한다.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import httpx
import pytest
from src.domain.interfaces.ports import PolicySnapshot, PolicySnapshotRef, SandboxLimits
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.sandbox import build_remote_sandbox_adapter

from test.builders import make_identity, make_policy

_ROOT = Path(__file__).resolve().parents[2]
_UNIT_SUITE = _ROOT / "test" / "unit" / "sandbox" / "test_remote_sandbox.py"

_ENDPOINT = "https://sandbox.example.com"
_API_VERSION = "sandbox.v1"
_IMAGE = "registry.example.com/storeos/runner@sha256:" + "a" * 64
_LIMITS = SandboxLimits(1000, 512, 16, 10_000, 32_768, 1_048_576)
_MAX_LIMITS = SandboxLimits(4000, 4096, 64, 60_000, 1_048_576, 8_388_608)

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
        return "sandbox-control-secret"


class _StubAudit:
    """감사 저장소 대역 — 이 파일이 재는 것은 원격 계약이지 감사 영속이 아니다."""

    def __init__(self) -> None:
        self.begun: list[Any] = []
        self.finished: list[Any] = []

    def admit(self, *args: Any, **kwargs: Any) -> Any:
        from src.infrastructure.sandbox import SandboxAdmission

        self.begun.append(kwargs or args)
        return SandboxAdmission("execution-1", None)

    def mark_execute_submitted(self, *args: Any, **kwargs: Any) -> None:
        return None

    def finish(self, *args: Any, **kwargs: Any) -> str:
        self.finished.append(kwargs or args)
        return "audit:sandbox:execution-1"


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


def _adapter_over(app: Any) -> tuple[Any, _StubAudit, _StubCredentials, httpx.Client]:
    """실 클라이언트를 실 앱에 붙인다.

    🔒 `ASGITransport` 를 쓰는 이유는 네트워크 없이 **진짜 HTTP 직렬화**를 지나기 위해서다.
       테스트 클라이언트가 함수 호출로 단락하면 이 파일이 단위 스위트와 같은 것을 재게 된다.
    """
    audit = _StubAudit()
    credentials = _StubCredentials()
    client = httpx.Client(transport=httpx.ASGITransport(app=app), base_url=_ENDPOINT)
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


def _build_app() -> Any:
    """🔴 PLAN_65 Phase 2 가 이 함수를 실재하게 만든다."""
    from src.infrastructure.api.sandbox_control import build_sandbox_control_app

    return build_sandbox_control_app()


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
    """🚨 **정본 RED**: 실물 대조와 단위 대역이 같은 계약을 주장해야 한다.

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
# 실물 대조 — PLAN_65 Phase 2 가 앱을 세우면 마커를 뗀다
# ---------------------------------------------------------------------------


@pytest.mark.security
@pytest.mark.awaiting_impl("PLAN_65 Phase 2")
def test_ephemeral_workspace_round_trips_over_real_http() -> None:
    """생성 → 실행 → 철거가 실 HTTP 를 지나 끝나고, 출력은 참조로만 온다."""
    adapter, audit, _credentials, client = _adapter_over(_build_app())
    with client:
        policy = make_policy(allowed_tools={"sandbox_execute": "R3"})
        result = adapter.execute(_request(policy), policy, GucTenantScope(policy.tenant_id))

    assert result.success is True
    assert result.stdout_ref is not None and result.stdout_ref.startswith("artifact:sandbox:")
    assert audit.finished, "감사 종료가 기록되지 않았다"


@pytest.mark.awaiting_impl("PLAN_65 Phase 2")
def test_replay_of_the_same_request_id_does_not_execute_twice() -> None:
    """같은 `request_id` 재생이 두 번째 실행을 만들지 않는다 — 원장이 정본이다."""
    adapter, _audit, _credentials, client = _adapter_over(_build_app())
    with client:
        policy = make_policy(allowed_tools={"sandbox_execute": "R3"})
        request = _request(policy)
        first = adapter.execute(request, policy, GucTenantScope(policy.tenant_id))
        second = adapter.execute(request, policy, GucTenantScope(policy.tenant_id))

    assert second == first


@pytest.mark.awaiting_impl("PLAN_65 Phase 2")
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
                "X-StoreOS-Tenant-ID": policy.tenant_id,
                "X-StoreOS-Run-ID": request.identity.run_id,
            },
        )

    assert probe.status_code == 200
    assert probe.json()["phase"] == "torn_down"


@pytest.mark.security
@pytest.mark.awaiting_impl("PLAN_65 Phase 2")
def test_a_response_whose_digest_does_not_echo_the_request_is_refused() -> None:
    """🔒 권위 되울림이 이 계약의 중심이다 — 없으면 남의 실행 결과를 받고도 모른다."""
    from src.infrastructure.sandbox import SandboxContractError

    adapter, _audit, _credentials, client = _adapter_over(_build_app())
    with client:
        policy = make_policy(allowed_tools={"sandbox_execute": "R3"})
        request = _request(policy, request_id="sandbox-request-digest-drift")
        with pytest.raises(SandboxContractError):
            adapter.execute(request, policy, GucTenantScope(policy.tenant_id))
