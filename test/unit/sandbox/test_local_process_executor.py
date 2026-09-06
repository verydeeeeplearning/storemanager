"""로컬 프로세스 실행기 (PLAN_65 Phase 3).

## 🔴 이것은 격리가 아니다 — 그래서 조립을 막는 쪽을 먼저 잰다

이 실행기는 요청이 준 `argv` 를 이 기계에서 그대로 돌린다. 존재 이유는 GCP 없이 제어
서비스를 관통해 보는 것이고, 그 편의가 운영으로 새어 나가면 제어 서비스가 임의 코드 실행
표면이 된다. 아래 첫 두 규칙이 그 경로를 막는다.

## 🔒 시한 초과는 예외가 아니라 결과다

예외로 새어 나가면 원장이 `executing` 인 채로 남고, 복구 조회가 영원히 실행 중을 보고한다.
그 상태는 *"오래 걸린다"* 로 보이지 실패로 보이지 않는다.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
from src.domain.interfaces.ports import SandboxLimits
from src.infrastructure.sandbox.control_ledger import WorkspaceRecord
from src.infrastructure.sandbox.executors import (
    TIMEOUT_EXIT_CODE,
    LocalProcessSandboxExecutor,
    SandboxExecutionError,
)
from src.infrastructure.sandbox.refs import artifact_ref_is_valid, storage_key_for
from test.fakes import InMemoryPhotoStorage

_TENANT = "tenant-alpha"
_RUN = "run-alpha"
_REQUEST = "sandbox-request-1"
_LIMITS = SandboxLimits(1000, 512, 16, 10_000, 32_768, 1_048_576)


def _record() -> WorkspaceRecord:
    return WorkspaceRecord(
        tenant_id=_TENANT,
        run_id=_RUN,
        request_id=_REQUEST,
        request_digest="sha256:" + "a" * 64,
        workspace_id="ws-local",
        phase="executing",
        limits=_LIMITS,
    )


def _executor(storage: Any, **kwargs: Any) -> LocalProcessSandboxExecutor:
    return LocalProcessSandboxExecutor(storage=storage, acknowledged_unsafe=True, **kwargs)


def _run(executor: Any, argv: tuple[str, ...], **overrides: Any) -> Any:
    values: dict[str, Any] = {
        "timeout_ms": _LIMITS.timeout_ms,
        "max_output_bytes": _LIMITS.max_output_bytes,
        "max_artifact_bytes": _LIMITS.max_artifact_bytes,
    }
    values.update(overrides)
    return executor.run(_record(), argv=argv, **values)


# ---------------------------------------------------------------------------
# 조립을 막는 두 겹
# ---------------------------------------------------------------------------


def test_production_refuses_to_build_the_local_executor(monkeypatch: pytest.MonkeyPatch) -> None:
    """🚨 **정본 규칙**: 운영에서는 만들어지지 않는다.

    🔴 이것이 운영에서 조립되면 제어 서비스는 임의 코드 실행 표면이 된다. 그 상태는
       화면에서 정상과 구별되지 않는다 - 도구가 잘 도는 것으로 보인다.
    """
    monkeypatch.setenv("APP_ENV", "prod")
    with pytest.raises(RuntimeError, match="no isolation"):
        LocalProcessSandboxExecutor(storage=InMemoryPhotoStorage({}), acknowledged_unsafe=True)


def test_building_without_acknowledging_the_risk_is_refused() -> None:
    """🔒 두 번째 겹. 배포 자세가 아니라 **조립한 사람이 알고 있는가**를 본다."""
    with pytest.raises(RuntimeError, match="acknowledged_unsafe"):
        LocalProcessSandboxExecutor(storage=InMemoryPhotoStorage({}), acknowledged_unsafe=False)


# ---------------------------------------------------------------------------
# 실행
# ---------------------------------------------------------------------------


def test_a_successful_run_stores_output_as_references() -> None:
    """🔒 양성 대조. 이것이 없으면 아래 규칙이 *"아무것도 못 한다"* 와 구별되지 않는다."""
    storage = InMemoryPhotoStorage({})
    outcome = _run(_executor(storage), (sys.executable, "-c", "print('hello sandbox')"))

    assert outcome.exit_code == 0
    assert outcome.stdout_ref is not None
    assert artifact_ref_is_valid(outcome.stdout_ref, _TENANT, _RUN)
    stored = storage.blobs[storage_key_for(outcome.stdout_ref)]
    assert b"hello sandbox" in stored


def test_the_stored_key_is_the_reference_without_its_prefix() -> None:
    """🚨 참조와 키를 따로 조립하면 저장한 자리와 가리키는 자리가 갈린다.

    🔴 그 어긋남은 저장 시점에 아무 신호도 내지 않는다. 나중에 참조를 따라간 쪽이
       `LookupError` 를 받고, 원인이 조립이라는 것은 어디에도 보이지 않는다.
    """
    storage = InMemoryPhotoStorage({})
    outcome = _run(_executor(storage), (sys.executable, "-c", "pass"))

    assert outcome.stdout_ref is not None and outcome.stderr_ref is not None
    for ref in (outcome.stdout_ref, outcome.stderr_ref):
        assert storage_key_for(ref) in storage.blobs, f"{ref} 가 가리키는 키가 저장되지 않았다"


def test_a_failing_command_keeps_its_exit_code() -> None:
    storage = InMemoryPhotoStorage({})
    outcome = _run(_executor(storage), (sys.executable, "-c", "raise SystemExit(3)"))
    assert outcome.exit_code == 3


def test_a_timeout_is_an_outcome_not_an_exception() -> None:
    """🚨 **정본 규칙**: 시한 초과가 예외로 새면 원장이 `executing` 인 채로 남는다."""
    storage = InMemoryPhotoStorage({})
    outcome = _run(
        _executor(storage),
        (sys.executable, "-c", "import time; time.sleep(30)"),
        timeout_ms=700,
    )
    assert outcome.exit_code == TIMEOUT_EXIT_CODE
    assert outcome.stdout_ref is not None, "시한 초과에도 참조는 남아야 한다"


def test_output_above_the_limit_is_truncated_and_says_so() -> None:
    """🔒 조용히 자르면 읽는 사람이 프로그램이 거기서 멈췄다고 읽는다."""
    storage = InMemoryPhotoStorage({})
    outcome = _run(
        _executor(storage),
        (sys.executable, "-c", "print('x' * 5000)"),
        max_output_bytes=512,
    )
    stored = storage.blobs[storage_key_for(outcome.stdout_ref)]
    assert len(stored) <= 512
    assert b"truncated" in stored


def test_files_left_in_the_workspace_become_artifacts(tmp_path: Path) -> None:
    storage = InMemoryPhotoStorage({})
    script = "open('result.json', 'w').write('{\"ok\": true}')"
    outcome = _run(_executor(storage, workspace_root=str(tmp_path)), (sys.executable, "-c", script))

    assert len(outcome.artifact_refs) == 1
    ref = outcome.artifact_refs[0]
    assert ref.endswith("/artifacts/result.json"), ref
    assert artifact_ref_is_valid(ref, _TENANT, _RUN)
    assert storage.blobs[storage_key_for(ref)] == b'{"ok": true}'


def test_an_artifact_above_the_byte_budget_is_left_behind() -> None:
    """⚠️ 상한을 넘는 산출물은 **올리지 않는다.** 올리면 상한이 상한이 아니다."""
    storage = InMemoryPhotoStorage({})
    script = "open('big.bin', 'wb').write(b'x' * 4096)"
    outcome = _run(_executor(storage), (sys.executable, "-c", script), max_artifact_bytes=1024)
    assert outcome.artifact_refs == ()


def test_a_missing_command_is_refused_rather_than_reported_as_success() -> None:
    """🔴 없는 명령을 종료 코드 0 으로 보고하면 *"아무 일도 안 했다"* 가 성공이 된다."""
    storage = InMemoryPhotoStorage({})
    with pytest.raises(SandboxExecutionError, match="sandbox_command_not_found"):
        _run(_executor(storage), ("this-command-does-not-exist-storeos",))


def test_the_argv_is_not_handed_to_a_shell() -> None:
    """🚨 셸을 거치면 argv 목록이 하나의 명령줄로 합쳐지고 메타문자가 해석된다."""
    storage = InMemoryPhotoStorage({})
    outcome = _run(
        _executor(storage),
        (sys.executable, "-c", "import sys; print(sys.argv[1])", "a && echo pwned"),
    )
    stored = storage.blobs[storage_key_for(outcome.stdout_ref)]
    assert b"a && echo pwned" in stored, "셸이 메타문자를 해석했다"
    assert b"pwned\n" != stored
