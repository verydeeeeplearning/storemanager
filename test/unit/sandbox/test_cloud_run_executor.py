"""Cloud Run Job 실행기 (PLAN_65 Phase 3).

## ⚠️ 이 파일이 재는 것과 재지 못하는 것

**잰다** — Admin API 로 보내는 요청의 형태, 완료를 기다리는 규칙, 매니페스트 해석, 그리고
러너가 적은 값을 그대로 믿지 않는다는 것.

**재지 못한다** — 실제 Cloud Run Job 이 그 요청을 받아들이는지. GCP 프로젝트가 재구축되기
전이므로(`REMAINING_WORK_20260906` 3단계) 라이브 경로는 아직 확인되지 않았다. 그 사실을
여기 적어 두는 이유는, 이 스위트가 초록인 것을 *"운영에서 돈다"* 로 읽지 않게 하기 위해서다
([[fakes-cannot-say-it-runs]]).

## 🔴 매니페스트가 없으면 성공이 아니다

Job 실행의 성공은 태스크가 끝났다는 사실이지 우리 프로그램이 무엇을 했다는 사실이 아니다.
판정을 매니페스트에서만 읽고, 없으면 거절한다. 그러지 않으면 아무 일도 하지 않은 실행이
성공과 구별되지 않는다.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from src.domain.interfaces.ports import SandboxLimits
from src.infrastructure.sandbox.control_ledger import WorkspaceRecord
from src.infrastructure.sandbox.executors import (
    CloudRunJobSandboxExecutor,
    SandboxExecutionError,
)
from src.infrastructure.sandbox.refs import sandbox_artifact_ref, storage_key_for
from test.fakes import InMemoryPhotoStorage

_TENANT = "tenant-alpha"
_RUN = "run-alpha"
_REQUEST = "sandbox-request-1"
_LIMITS = SandboxLimits(1000, 512, 16, 10_000, 32_768, 1_048_576)
_OPERATION = "projects/store-os-prod/locations/asia-northeast3/operations/op-1"


def _record() -> WorkspaceRecord:
    return WorkspaceRecord(
        tenant_id=_TENANT,
        run_id=_RUN,
        request_id=_REQUEST,
        request_digest="sha256:" + "a" * 64,
        workspace_id="ws-job",
        phase="executing",
        limits=_LIMITS,
    )


def _key(name: str) -> str:
    return storage_key_for(sandbox_artifact_ref(_TENANT, _RUN, f"sandbox/{_REQUEST}/{name}"))


def _manifest_key() -> str:
    return _key("manifest.json")


class _Response:
    def __init__(self, payload: Any, status: int = 200) -> None:
        self._payload = payload
        self.status_code = status

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self) -> Any:
        return self._payload


class _StubRunApi:
    """Cloud Run Admin API 대역 — 요청을 기록하고 정해진 답을 준다."""

    def __init__(self, *, polls_before_done: int = 1, error: Any = None) -> None:
        self.posts: list[tuple[str, dict[str, Any], dict[str, str]]] = []
        self.gets: list[str] = []
        self._polls_before_done = polls_before_done
        self._error = error

    def post(self, url: str, *, json: dict[str, Any], headers: dict[str, str]) -> _Response:
        self.posts.append((url, json, headers))
        return _Response({"name": _OPERATION, "done": False})

    def get(self, url: str, *, headers: dict[str, str]) -> _Response:
        self.gets.append(url)
        if len(self.gets) < self._polls_before_done:
            return _Response({"name": _OPERATION, "done": False})
        body: dict[str, Any] = {"name": _OPERATION, "done": True}
        if self._error is not None:
            body["error"] = self._error
        return _Response(body)


def _executor(job_storage: Any, client: Any, **kwargs: Any) -> CloudRunJobSandboxExecutor:
    """🔒 버킷이 둘이다. 러너가 쓰는 곳과 제어 서비스가 증거를 두는 곳은 같지 않다."""
    values: dict[str, Any] = {
        "storage": kwargs.pop("product_storage", None) or InMemoryPhotoStorage({}),
        "job_storage": job_storage,
        "client": client,
        "token_provider": lambda: "job-control-token",
        "project_id": "store-os-prod",
        "region": "asia-northeast3",
        "job_name": "store-os-sandbox-runner",
        "poll_interval_s": 0.0,
        "sleep": lambda _seconds: None,
    }
    values.update(kwargs)
    return CloudRunJobSandboxExecutor(**values)


def _run(executor: Any) -> Any:
    return executor.run(
        _record(),
        argv=("python", "-I", "job.py"),
        timeout_ms=_LIMITS.timeout_ms,
        max_output_bytes=_LIMITS.max_output_bytes,
        max_artifact_bytes=_LIMITS.max_artifact_bytes,
    )


def _storage_with_manifest(manifest: Any, **overrides: bytes) -> InMemoryPhotoStorage:
    """러너 버킷을 만든다 — 매니페스트와 러너가 실제로 올렸을 바이트를 함께 둔다.

    🔒 stdout·stderr 를 기본으로 심는 이유는, 제어 서비스가 그 둘을 **옮기기 때문**이다.
       없으면 `sandbox_job_output_missing` 이 나며, 그 거절은 별도 시험이 따로 잰다.
    """
    raw = manifest if isinstance(manifest, bytes) else json.dumps(manifest).encode("utf-8")
    blobs: dict[str, bytes] = {
        _manifest_key(): raw,
        _key("stdout"): b"runner stdout",
        _key("stderr"): b"runner stderr",
    }
    if isinstance(manifest, dict):
        for name in manifest.get("artifacts", []):
            if isinstance(name, str) and name:
                blobs[_key(f"artifacts/{name}")] = f"body of {name}".encode()
    blobs.update({_key(name): data for name, data in overrides.items()})
    return InMemoryPhotoStorage(blobs)


# ---------------------------------------------------------------------------
# 트리거
# ---------------------------------------------------------------------------


def test_the_job_is_triggered_with_this_runs_overrides_only() -> None:
    """🚨 **정본 규칙**: 인자는 `overrides` 로만 넘어간다.

    🔴 Job 정의 자체를 고치면 동시에 도는 다른 실행이 남의 인자를 물려받는다. 그 혼선은
       실행 결과가 뒤바뀌는 형태로 나타나고, 어느 요청이 무엇을 돌렸는지 사후에 말할 수 없다.
    """
    client = _StubRunApi()
    _run(_executor(_storage_with_manifest({"exit_code": 0, "artifacts": []}), client))

    url, payload, headers = client.posts[0]
    assert url.endswith(
        "/v2/projects/store-os-prod/locations/asia-northeast3/jobs/store-os-sandbox-runner:run"
    )
    assert headers["Authorization"] == "Bearer job-control-token"
    override = payload["overrides"]["containerOverrides"][0]
    assert override["args"] == ["python", "-I", "job.py"]
    assert payload["overrides"]["taskCount"] == 1
    assert payload["overrides"]["timeout"] == "10s"


def test_the_runner_is_told_where_to_write_its_outputs() -> None:
    """🔒 러너와 제어 서비스가 **같은 자리**를 가리켜야 한다. 어긋나면 판정이 사라진다."""
    client = _StubRunApi()
    _run(_executor(_storage_with_manifest({"exit_code": 0, "artifacts": []}), client))

    override = client.posts[0][1]["overrides"]["containerOverrides"][0]
    env = {item["name"]: item["value"] for item in override["env"]}
    assert env["SANDBOX_TENANT_ID"] == _TENANT
    assert env["SANDBOX_REQUEST_ID"] == _REQUEST
    assert _manifest_key().startswith(env["SANDBOX_OUTPUT_PREFIX"] + "/"), (
        f"러너가 쓸 자리 {env['SANDBOX_OUTPUT_PREFIX']} 와 제어 서비스가 읽을 자리 "
        f"{_manifest_key()} 가 어긋난다"
    )


# ---------------------------------------------------------------------------
# 대기
# ---------------------------------------------------------------------------


def test_the_executor_waits_until_the_operation_is_done() -> None:
    client = _StubRunApi(polls_before_done=3)
    outcome = _run(_executor(_storage_with_manifest({"exit_code": 0, "artifacts": []}), client))
    assert outcome.exit_code == 0
    assert len(client.gets) == 3, f"완료 전에 멈췄거나 더 물었다: {len(client.gets)}"


def test_a_failed_operation_is_not_read_as_a_result() -> None:
    client = _StubRunApi(error={"code": 2, "message": "task failed"})
    with pytest.raises(SandboxExecutionError, match="sandbox_job_failed"):
        _run(_executor(_storage_with_manifest({"exit_code": 0, "artifacts": []}), client))


def test_waiting_has_a_deadline() -> None:
    """🚨 대기에 상한이 없으면 멈춘 실행 하나가 요청 슬롯을 영구히 잡는다.

    🔴 그 증상은 *"느리다"* 로 보이지 실패로 보이지 않는다.
    """
    client = _StubRunApi(polls_before_done=10_000)
    clock = {"now": 0.0}

    def _tick(_seconds: float) -> None:
        clock["now"] += 30.0

    executor = _executor(
        _storage_with_manifest({"exit_code": 0, "artifacts": []}), client, sleep=_tick
    )
    import time as time_module

    original = time_module.monotonic
    time_module.monotonic = lambda: clock["now"]  # type: ignore[assignment]
    try:
        with pytest.raises(SandboxExecutionError, match="sandbox_job_wait_timeout"):
            _run(executor)
    finally:
        time_module.monotonic = original  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# 판정
# ---------------------------------------------------------------------------


def test_a_missing_manifest_is_refused_rather_than_read_as_success() -> None:
    """🚨 **정본 규칙**: 판정이 없는 실행을 성공으로 읽지 않는다."""
    client = _StubRunApi()
    with pytest.raises(SandboxExecutionError, match="sandbox_job_manifest_missing"):
        _run(_executor(InMemoryPhotoStorage({}), client))


def test_the_manifest_supplies_the_exit_code_and_artifact_names() -> None:
    """🔒 양성 대조. 이것이 없으면 위 거절 규칙이 *"아무것도 못 읽는다"* 와 구별되지 않는다."""
    client = _StubRunApi()
    storage = _storage_with_manifest({"exit_code": 3, "artifacts": ["result.json", "log.txt"]})
    outcome = _run(_executor(storage, client))

    assert outcome.exit_code == 3
    assert outcome.stdout_ref == sandbox_artifact_ref(_TENANT, _RUN, f"sandbox/{_REQUEST}/stdout")
    assert outcome.artifact_refs == (
        sandbox_artifact_ref(_TENANT, _RUN, f"sandbox/{_REQUEST}/artifacts/result.json"),
        sandbox_artifact_ref(_TENANT, _RUN, f"sandbox/{_REQUEST}/artifacts/log.txt"),
    )


@pytest.mark.security
@pytest.mark.parametrize(
    "planted",
    ["/etc/passwd", "..\\escape", "", 7],
    ids=["absolute", "backslash", "empty", "not-a-string"],
)
def test_the_runner_cannot_plant_an_escaping_artifact_name(planted: Any) -> None:
    """🚨 매니페스트는 **이름만** 싣는다 — 참조를 통째로 실으면 러너가 남의 자리를 가리킨다.

    🔴 러너는 신뢰할 수 없는 코드를 돌린 프로세스가 쓴 파일을 읽어 매니페스트를 만든다.
       그 값을 그대로 참조로 옮기면, 실행된 코드가 원장에 적힐 참조를 고를 수 있게 된다.
    """
    client = _StubRunApi()
    storage = _storage_with_manifest({"exit_code": 0, "artifacts": [planted]})
    with pytest.raises(SandboxExecutionError, match="sandbox_job_artifacts_invalid"):
        _run(_executor(storage, client))


@pytest.mark.parametrize(
    "manifest",
    [{"artifacts": []}, {"exit_code": "0", "artifacts": []}, {"exit_code": True, "artifacts": []}],
    ids=["missing", "string", "bool"],
)
def test_a_manifest_without_a_real_exit_code_is_refused(manifest: Any) -> None:
    """🔒 `True` 는 파이썬에서 정수다. 그것을 종료 코드로 받으면 실패가 성공으로 읽힌다."""
    client = _StubRunApi()
    with pytest.raises(SandboxExecutionError, match="sandbox_job_exit_code_invalid"):
        _run(_executor(_storage_with_manifest(manifest), client))


def test_a_manifest_that_is_not_json_is_refused() -> None:
    client = _StubRunApi()
    with pytest.raises(SandboxExecutionError, match="sandbox_job_manifest_invalid"):
        _run(_executor(_storage_with_manifest(b"not json at all"), client))


# ---------------------------------------------------------------------------
# 옮김 — 러너 버킷은 신뢰 경계의 안쪽이다
# ---------------------------------------------------------------------------


def test_the_evidence_is_moved_out_of_the_runner_bucket() -> None:
    """🚨 **정본 규칙**: 원장이 가리키는 바이트는 러너가 다시 쓸 수 없는 곳에 있어야 한다.

    🔴 러너 버킷의 객체는 실행된 코드가 덮어쓸 수 있다. 그 자리를 가리키는 참조를 원장에
       적으면, 나중에 그 참조를 따라간 사람이 보는 것은 실행 당시의 출력이 아니라 **그
       뒤에 바뀐 값**일 수 있다. 그러면 증거라는 말이 성립하지 않는다.
    """
    product = InMemoryPhotoStorage({})
    job = _storage_with_manifest({"exit_code": 0, "artifacts": ["result.json"]})
    outcome = _run(_executor(job, _StubRunApi(), product_storage=product))

    for ref in (outcome.stdout_ref, outcome.stderr_ref, *outcome.artifact_refs):
        assert ref is not None
        assert storage_key_for(ref) in product.blobs, f"{ref} 가 제품 버킷에 없다"
    assert product.blobs[storage_key_for(outcome.stdout_ref)] == b"runner stdout"


def test_a_missing_output_is_refused_rather_than_read_as_empty() -> None:
    """🔒 없는 출력을 빈 출력으로 읽으면, 아무것도 올리지 않은 실행이 성공과 같아진다."""
    job = _storage_with_manifest({"exit_code": 0, "artifacts": []})
    del job.blobs[_key("stdout")]
    with pytest.raises(SandboxExecutionError, match="sandbox_job_output_missing"):
        _run(_executor(job, _StubRunApi()))


def test_the_output_limit_is_enforced_outside_the_sandbox() -> None:
    """🚨 러너 안에서 건 상한은 상한이 아니다 — 러너를 장악한 코드가 지우면 그만이다.

    🔴 그래서 상한을 경계 바깥에서 다시 건다. 이 시험은 러너가 상한을 **무시했을 때**를
       재며, 그때도 원장에 들어가는 바이트가 잘려 있는지 본다.
    """
    product = InMemoryPhotoStorage({})
    job = _storage_with_manifest({"exit_code": 0, "artifacts": []}, stdout=b"x" * 500_000)
    outcome = _run(_executor(job, _StubRunApi(), product_storage=product))

    stored = product.blobs[storage_key_for(outcome.stdout_ref)]
    assert len(stored) <= _LIMITS.max_output_bytes
    assert b"truncated" in stored


def test_an_artifact_above_the_budget_is_not_moved() -> None:
    """⚠️ 상한을 넘는 산출물은 옮기지 않는다. 옮기면 상한이 상한이 아니다."""
    product = InMemoryPhotoStorage({})
    job = _storage_with_manifest({"exit_code": 0, "artifacts": ["huge.bin"]})
    job.blobs[_key("artifacts/huge.bin")] = b"y" * (_LIMITS.max_artifact_bytes + 1)
    outcome = _run(_executor(job, _StubRunApi(), product_storage=product))

    assert outcome.artifact_refs == ()
    assert not [key for key in product.blobs if key.endswith("huge.bin")]
