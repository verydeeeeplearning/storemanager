"""샌드박스 실행 엔진 두 구현 (PLAN_65 Phase 3).

## 🔒 같은 포트 뒤에 둘을 둔다

`SandboxExecutor` 는 제어 서비스가 실행을 위임하는 유일한 자리다. 운영은
`CloudRunJobSandboxExecutor` 가 맡고, 로컬은 `LocalProcessSandboxExecutor` 가 맡는다.
둘을 같은 포트 뒤에 두는 이유는 GCP 없이도 **제어 서비스 전체를 관통**해 볼 수 있어야
하기 때문이다(PLAN_65 §3 Phase 3).

## 🔴 로컬 실행기는 격리를 제공하지 않는다

`LocalProcessSandboxExecutor` 는 요청이 준 `argv` 를 **이 기계에서 그대로** 돌린다.
네임스페이스도, 파일시스템 격리도, 네트워크 차단도 없다. 그래서 두 겹으로 막는다.

- 운영에서는 **생성 자체가 거부된다**(`is_prod()`).
- 운영이 아니어도 호출자가 `acknowledged_unsafe=True` 를 명시해야 만들어진다.

두 조건은 서로를 대신하지 않는다. 앞의 것은 배포 자세를 보고, 뒤의 것은 *"이것이 격리가
아니라는 것을 아는 사람이 조립했는가"* 를 본다.

## 🔒 출력은 저장소에 쓰고 참조만 돌려준다

원장에도 응답에도 원문은 들어가지 않는다. 저장 키와 참조는 접두사 하나 차이이며
(`refs.storage_key_for`), 둘을 따로 조립하지 않는다.

## 🔒 Cloud Run Job 의 판정은 **매니페스트**가 준다

Job 실행의 성공·실패는 태스크 수준 사실이지 프로세스 종료 코드가 아니다. 그래서 러너
이미지가 `{접두사}/manifest.json` 에 종료 코드와 산출물 목록을 적고, 제어 서비스는 그것을
읽는다. 매니페스트가 없으면 **판정 없음**이고, 그것을 성공으로 읽지 않는다 - 그렇게 하면
아무 일도 하지 않은 실행이 성공과 구별되지 않는다.
"""

from __future__ import annotations

import json
import os
import subprocess  # noqa: S404 - 로컬 실행기의 존재 이유다. 아래 두 겹 가드를 참조하라.
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol

from src.infrastructure.app_env import is_prod
from src.infrastructure.sandbox.control_ledger import ExecutionOutcome, WorkspaceRecord
from src.infrastructure.sandbox.refs import (
    MAX_REF_LENGTH,
    artifact_ref_is_valid,
    sandbox_artifact_ref,
    storage_key_for,
)

#: 시한을 넘겨 끊긴 실행의 종료 코드. 셸 관례(128 + SIGKILL)를 따른다.
TIMEOUT_EXIT_CODE = 137

#: 매니페스트가 실을 수 있는 산출물 개수. 클라이언트의 `_MAX_REFS` 와 같아야 한다.
MAX_ARTIFACTS = 256

#: 매니페스트 자체의 크기 상한. 목록이 커지는 것과 본문이 실려 오는 것을 함께 막는다.
MAX_MANIFEST_BYTES = 256 * 1024


class SandboxExecutionError(RuntimeError):
    """실행 엔진이 판정을 낼 수 없다."""


class _Storage(Protocol):
    def put(self, key: str, data: bytes, *, content_type: str) -> str: ...

    def get(self, key: str) -> bytes: ...


def _output_prefix(record: WorkspaceRecord) -> str:
    """이 요청의 산출물이 사는 자리 — 참조 기준이다."""
    return f"sandbox/{record.request_id}"


def _store(storage: _Storage, record: WorkspaceRecord, name: str, data: bytes) -> str:
    """바이트를 저장하고 **참조**를 돌려준다.

    🔒 어댑터가 키를 정규화하므로 돌려준 키가 우리가 준 키와 같은지 확인한다. 다르면 그
       참조는 아무 데도 가리키지 않는데, 저장은 성공한 것처럼 보인다.
    """
    ref = sandbox_artifact_ref(record.tenant_id, record.run_id, f"{_output_prefix(record)}/{name}")
    if len(ref) > MAX_REF_LENGTH or not artifact_ref_is_valid(ref, record.tenant_id, record.run_id):
        raise SandboxExecutionError("sandbox_artifact_ref_invalid")
    key = storage_key_for(ref)
    stored = storage.put(key, data, content_type="application/octet-stream")
    if stored != key:
        raise SandboxExecutionError("sandbox_storage_ref_mismatch")
    return ref


def _bounded(data: bytes, limit: int) -> bytes:
    """상한을 넘는 출력은 **자른다.**

    🔒 자르고 그 사실을 본문 끝에 적는다. 조용히 자르면 읽는 사람이 프로그램이 거기서
       멈췄다고 읽는다.
    """
    if len(data) <= limit:
        return data
    notice = f"\n[truncated at {limit} bytes by the sandbox control plane]\n".encode()
    return data[: max(0, limit - len(notice))] + notice


class LocalProcessSandboxExecutor:
    """이 기계에서 프로세스를 돌린다 — **개발 전용**이다.

    🔴 격리가 없다. 운영에서 이것이 조립되면 제어 서비스는 임의 코드 실행 표면이 된다.
       그래서 `__init__` 에서 두 겹으로 막는다.
    """

    def __init__(
        self,
        *,
        storage: _Storage,
        acknowledged_unsafe: bool,
        workspace_root: str | None = None,
    ) -> None:
        if is_prod():
            raise RuntimeError(
                "APP_ENV=prod refuses the local process sandbox executor: it provides no isolation"
            )
        if not acknowledged_unsafe:
            raise RuntimeError(
                "LocalProcessSandboxExecutor requires acknowledged_unsafe=True: "
                "it runs the requested argv on this machine with no isolation"
            )
        self._storage = storage
        self._workspace_root = workspace_root

    def run(
        self,
        record: WorkspaceRecord,
        *,
        argv: Sequence[str],
        timeout_ms: int,
        max_output_bytes: int,
        max_artifact_bytes: int,
    ) -> ExecutionOutcome:
        with tempfile.TemporaryDirectory(dir=self._workspace_root) as workdir:
            exit_code, stdout, stderr = self._execute(argv, workdir, timeout_ms)
            artifacts = self._collect(record, Path(workdir), max_artifact_bytes)
        return ExecutionOutcome(
            exit_code=exit_code,
            stdout_ref=_store(self._storage, record, "stdout", _bounded(stdout, max_output_bytes)),
            stderr_ref=_store(self._storage, record, "stderr", _bounded(stderr, max_output_bytes)),
            artifact_refs=artifacts,
        )

    def _execute(
        self, argv: Sequence[str], workdir: str, timeout_ms: int
    ) -> tuple[int, bytes, bytes]:
        """🔒 `shell=False` 다. 셸을 거치면 argv 목록이 하나의 명령줄로 합쳐진다."""
        try:
            completed = subprocess.run(  # noqa: S603 - 위 두 겹 가드가 조립을 막는다.
                list(argv),
                cwd=workdir,
                capture_output=True,
                timeout=timeout_ms / 1000,
                shell=False,
                check=False,
                env={"PATH": os.environ.get("PATH", ""), "HOME": workdir},
            )
        except subprocess.TimeoutExpired as expired:
            # 🔒 시한 초과도 **결과**다. 예외로 새어 나가면 원장이 실행 중인 채로 남고,
            #    복구 조회가 영원히 `executing` 을 보고한다.
            return TIMEOUT_EXIT_CODE, expired.stdout or b"", expired.stderr or b""
        except FileNotFoundError as missing:
            raise SandboxExecutionError("sandbox_command_not_found") from missing
        return completed.returncode, completed.stdout, completed.stderr

    def _collect(
        self, record: WorkspaceRecord, workdir: Path, max_artifact_bytes: int
    ) -> tuple[str, ...]:
        """작업공간에 남은 파일을 산출물로 올린다.

        ⚠️ 개수와 크기를 함께 제한한다. 개수만 제한하면 큰 파일 하나가, 크기만 제한하면
           작은 파일 수천 개가 상한을 지나간다.
        """
        refs: list[str] = []
        budget = max_artifact_bytes
        for path in sorted(workdir.rglob("*")):
            if not path.is_file() or len(refs) >= MAX_ARTIFACTS:
                continue
            data = path.read_bytes()
            if len(data) > budget:
                continue
            budget -= len(data)
            relative = path.relative_to(workdir).as_posix()
            refs.append(_store(self._storage, record, f"artifacts/{relative}", data))
        return tuple(refs)


class CloudRunJobSandboxExecutor:
    """Cloud Run Job 을 트리거하고 완료를 기다린 뒤 매니페스트를 읽는다.

    ⚠️ **라이브 경로는 아직 확인되지 않았다.** GCP 프로젝트가 재구축되기 전이라
       (`REMAINING_WORK_20260906` 3단계), 이 클래스가 실제 Cloud Run Admin API 를 향해 돈
       적은 없다. 지금 확인된 것은 요청 형태·대기 규칙·매니페스트 해석이며, 그것은
       `test/unit/sandbox/test_cloud_run_executor.py` 가 대역 서버로 잰다.
    """

    def __init__(
        self,
        *,
        storage: _Storage,
        job_storage: _Storage,
        client: Any,
        token_provider: Callable[[], str],
        project_id: str,
        region: str,
        job_name: str,
        api_root: str = "https://run.googleapis.com",
        poll_interval_s: float = 2.0,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self._storage = storage
        self._job_storage = job_storage
        self._client = client
        self._token_provider = token_provider
        self._project_id = project_id
        self._region = region
        self._job_name = job_name
        self._api_root = api_root.rstrip("/")
        self._poll_interval_s = poll_interval_s
        self._sleep = sleep or time.sleep

    def run(
        self,
        record: WorkspaceRecord,
        *,
        argv: Sequence[str],
        timeout_ms: int,
        max_output_bytes: int,
        max_artifact_bytes: int,
    ) -> ExecutionOutcome:
        operation = self._trigger(record, argv, timeout_ms, max_output_bytes, max_artifact_bytes)
        self._await_completion(operation, timeout_ms)
        return self._read_manifest(record, max_output_bytes, max_artifact_bytes)

    # ── 트리거 ──────────────────────────────────────────────────────────────

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token_provider()}",
            "Content-Type": "application/json",
        }

    def _trigger(
        self,
        record: WorkspaceRecord,
        argv: Sequence[str],
        timeout_ms: int,
        max_output_bytes: int,
        max_artifact_bytes: int,
    ) -> str:
        """Job 을 한 번 돌린다.

        🔒 **재정의로만 넘긴다.** Job 정의 자체를 고치면 동시에 도는 다른 실행이 남의
           인자를 물려받는다. `overrides` 는 이 실행에만 걸린다.
        """
        url = (
            f"{self._api_root}/v2/projects/{self._project_id}"
            f"/locations/{self._region}/jobs/{self._job_name}:run"
        )
        payload = {
            "overrides": {
                "containerOverrides": [
                    {
                        "args": list(argv),
                        "env": [
                            {"name": "SANDBOX_TENANT_ID", "value": record.tenant_id},
                            {"name": "SANDBOX_RUN_ID", "value": record.run_id},
                            {"name": "SANDBOX_REQUEST_ID", "value": record.request_id},
                            {"name": "SANDBOX_WORKSPACE_ID", "value": record.workspace_id},
                            {
                                "name": "SANDBOX_OUTPUT_PREFIX",
                                "value": storage_key_for(self._manifest_ref(record)).rsplit("/", 1)[
                                    0
                                ],
                            },
                            {"name": "SANDBOX_MAX_OUTPUT_BYTES", "value": str(max_output_bytes)},
                            {
                                "name": "SANDBOX_MAX_ARTIFACT_BYTES",
                                "value": str(max_artifact_bytes),
                            },
                        ],
                    }
                ],
                "taskCount": 1,
                "timeout": f"{max(1, timeout_ms // 1000)}s",
            }
        }
        response = self._client.post(url, json=payload, headers=self._headers())
        body = _json_body(response)
        name = body.get("name")
        if not isinstance(name, str) or not name:
            raise SandboxExecutionError("sandbox_job_trigger_invalid")
        return name

    # ── 대기 ────────────────────────────────────────────────────────────────

    def _await_completion(self, operation: str, timeout_ms: int) -> None:
        """완료를 기다린다.

        🔴 **무한히 기다리지 않는다.** 대기에 상한이 없으면 Job 이 멈춘 실행 하나가 제어
           서비스의 요청 슬롯을 영구히 잡고, 그 증상은 *"느리다"* 로 보인다.
        """
        deadline = time.monotonic() + (timeout_ms / 1000) + 60
        url = f"{self._api_root}/v2/{operation}"
        while True:
            body = _json_body(self._client.get(url, headers=self._headers()))
            if body.get("done"):
                error = body.get("error")
                if error:
                    raise SandboxExecutionError("sandbox_job_failed")
                return
            if time.monotonic() >= deadline:
                raise SandboxExecutionError("sandbox_job_wait_timeout")
            self._sleep(self._poll_interval_s)

    # ── 판정 ────────────────────────────────────────────────────────────────

    def _manifest_ref(self, record: WorkspaceRecord) -> str:
        return sandbox_artifact_ref(
            record.tenant_id, record.run_id, f"{_output_prefix(record)}/manifest.json"
        )

    def _read_manifest(
        self, record: WorkspaceRecord, max_output_bytes: int, max_artifact_bytes: int
    ) -> ExecutionOutcome:
        """러너가 적은 판정을 읽는다.

        🔴 매니페스트가 없으면 **판정이 없다.** 그것을 성공으로 읽으면 아무 일도 하지 않은
           실행이 성공과 구별되지 않는다.
        """
        try:
            raw = self._job_storage.get(storage_key_for(self._manifest_ref(record)))
        except LookupError as missing:
            raise SandboxExecutionError("sandbox_job_manifest_missing") from missing
        if len(raw) > MAX_MANIFEST_BYTES:
            raise SandboxExecutionError("sandbox_job_manifest_too_large")
        try:
            manifest = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError) as broken:
            raise SandboxExecutionError("sandbox_job_manifest_invalid") from broken
        if not isinstance(manifest, Mapping):
            raise SandboxExecutionError("sandbox_job_manifest_invalid")
        return self._outcome(record, manifest, max_output_bytes, max_artifact_bytes)

    def _outcome(
        self,
        record: WorkspaceRecord,
        manifest: Mapping[str, Any],
        max_output_bytes: int,
        max_artifact_bytes: int,
    ) -> ExecutionOutcome:
        exit_code = manifest.get("exit_code")
        if not isinstance(exit_code, int) or isinstance(exit_code, bool):
            raise SandboxExecutionError("sandbox_job_exit_code_invalid")
        names = manifest.get("artifacts", [])
        if not isinstance(names, list) or len(names) > MAX_ARTIFACTS:
            raise SandboxExecutionError("sandbox_job_artifacts_invalid")
        # 🔒 매니페스트는 **이름만** 싣는다. 참조를 통째로 실으면 러너가 남의 테넌트를
        #    가리키는 참조를 적을 수 있고, 그것을 그대로 원장에 옮기게 된다.
        for name in names:
            if not isinstance(name, str) or not name or "\\" in name or name.startswith("/"):
                raise SandboxExecutionError("sandbox_job_artifacts_invalid")
        budget = max_artifact_bytes
        artifact_refs: list[str] = []
        for name in names:
            data = self._fetch(record, f"artifacts/{name}")
            if len(data) > budget:
                # ⚠️ 상한을 넘는 산출물은 **옮기지 않는다.** 옮기면 상한이 상한이 아니다.
                continue
            budget -= len(data)
            artifact_refs.append(_store(self._storage, record, f"artifacts/{name}", data))
        return ExecutionOutcome(
            exit_code=exit_code,
            stdout_ref=self._copy(record, "stdout", max_output_bytes),
            stderr_ref=self._copy(record, "stderr", max_output_bytes),
            artifact_refs=tuple(artifact_refs),
        )

    def _fetch(self, record: WorkspaceRecord, name: str) -> bytes:
        """러너 버킷에서 바이트 하나를 읽는다.

        ⚠️ **크기를 미리 묻지 못한다.** `StoragePort` 에 그런 연산이 없어서, 상한 검사는
           읽은 뒤에 온다. 즉 러너가 거대한 파일을 올리면 이 프로세스가 그것을 한 번
           메모리에 담는다. 그 노출을 줄이는 것은 러너 버킷의 수명 정책과 Job 의 디스크
           상한이며, 이 자리에서는 막지 못한다.
        """
        key = storage_key_for(
            sandbox_artifact_ref(
                record.tenant_id, record.run_id, f"{_output_prefix(record)}/{name}"
            )
        )
        try:
            return self._job_storage.get(key)
        except LookupError as missing:
            raise SandboxExecutionError("sandbox_job_output_missing") from missing

    def _copy(self, record: WorkspaceRecord, name: str, limit: int) -> str:
        """러너가 쓴 바이트를 **우리 버킷으로** 옮기고 참조를 만든다.

        🔴 옮기는 것이 핵심이다. 러너 버킷은 신뢰 경계의 안쪽이라 그 안의 객체는 실행된
           코드가 다시 쓸 수 있다. 참조를 그 버킷으로 내보내면, 원장에 적힌 뒤에도 내용이
           바뀔 수 있는 값을 증거라고 부르게 된다.

        🔒 상한도 여기서 건다. 러너가 자기 안에서 건 상한은 러너를 장악한 코드가 지우면
           그만이므로, 강제는 경계 바깥에서만 성립한다.
        """
        return _store(self._storage, record, name, _bounded(self._fetch(record, name), limit))


def _json_body(response: Any) -> Mapping[str, Any]:
    """응답을 딕셔너리로 읽는다 — 상태 코드를 먼저 본다."""
    raise_for_status = getattr(response, "raise_for_status", None)
    if callable(raise_for_status):
        raise_for_status()
    try:
        body = response.json()
    except Exception as broken:  # noqa: BLE001 - 어떤 파서 오류든 같은 뜻이다
        raise SandboxExecutionError("sandbox_job_response_invalid") from broken
    if not isinstance(body, Mapping):
        raise SandboxExecutionError("sandbox_job_response_invalid")
    return body
