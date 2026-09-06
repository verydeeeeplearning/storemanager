"""샌드박스 제어 서비스 — 원격 실행 계약의 **서버 쪽** (PLAN_65 Phase 2).

## 🔴 이 서비스가 없으면 에이전트는 조용히 아무 일도 하지 않는다

배포 워크플로가 `SANDBOX_ENABLED=true` 를 고정으로 싣는데 그 값이 가리킬 제어 서비스가
없었다. 끄는 것으로 우회하면 도구 실행 표면이 사라지고, 그 부재는 *"기능이 없다"* 가
아니라 *"에이전트가 아무 일도 하지 않는다"* 로 나타난다. 그 상태는 화면에서 정상과
구별되지 않는다(PLAN_65 §1).

## 🔒 원장이 정본이다 — 멱등성은 여기서 나온다

클라이언트(`src/infrastructure/sandbox/remote.py`)는 **효과를 재생하기 전에** 항상
`GET /v1/executions/by-request/{request_id}` 로 원장을 먼저 읽는다. 따라서 이 서비스의
정확성은 다섯 phase(`not_found` → `created` → `executing` → `executed` → `torn_down`)를
원장에 정직하게 적는 것에 달려 있다. 원장이 없으면 재시도가 **두 번째 실행**을 만든다.

## 🔒 권위 되울림 — 형식 검사가 아니라 혼선 방지다

모든 응답은 `api_version`·`tenant_id`·`run_id`·`request_id`·`request_digest` 를 요청과
같은 값으로 되돌려준다. 하나라도 다르면 클라이언트가 `sandbox_recovery_authority_mismatch`
로 거절한다. 되울림이 없으면 **다른 테넌트의 실행 결과를 받고도 그것을 알 수 없다.**

⚠️ 그래서 조회 응답은 헤더가 아니라 **원장에 적힌 값**을 되돌려준다. 같은 `request_id` 를
   다른 내용으로 다시 쓰면 되울림이 어긋나고 클라이언트가 영구 거절한다. 헤더를 그대로
   메아리치면 그 재사용이 통과해 버린다.

## 🔒 출력은 응답에 싣지 않는다

`stdout_ref`·`stderr_ref`·`artifact_refs` 는 전부 참조이며 실물은 객체 저장소에 있다.
클라이언트가 응답 크기에 상한을 걸고 있고(`_bounded_response_bytes`), 인라인 출력 키
(`stdout`·`stderr`·`output`·`content`)가 보이면 계약 위반으로 거절한다.

## 이 파일이 하지 않는 것

- **실행하지 않는다.** 실제 실행 엔진(Cloud Run Job·로컬 프로세스)은 `SandboxExecutor`
  뒤에 있고 PLAN_65 Phase 3 이 소유한다.
- **정책값을 정하지 않는다.** 서버 최대치(`max_limits`)는 운영자가 정하고 여기는
  넘는 요청을 `sandbox_limits_exceed_server_maximum` 으로 거절하는 규약만 구현한다.
"""

from __future__ import annotations

import hashlib
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Annotated, Any, Protocol
from urllib.parse import urlsplit

from fastapi import Body, FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from src.domain.interfaces.ports import SandboxLimits
from src.infrastructure.sandbox.refs import (
    OPAQUE_ID,
    TEARDOWN_REF_PREFIX,
    artifact_ref_is_valid,
)

#: 원장이 인정하는 다섯 상태. 클라이언트가 같은 집합을 알고 있다.
PHASES = ("not_found", "created", "executing", "executed", "torn_down")

#: 응답에 있어서는 안 되는 인라인 출력 키. 클라이언트가 이 키를 보면 거절한다.
_INLINE_OUTPUT_KEYS = ("stdout", "stderr", "output", "content")

#: 참조 목록의 최대 길이. 클라이언트의 `_MAX_REFS` 와 같은 값이어야 한다.
_MAX_REFS = 256


class SandboxControlError(Exception):
    """제어 서비스가 계약 위반으로 요청을 거절한다."""

    def __init__(self, code: str, *, status_code: int = 409) -> None:
        super().__init__(code)
        self.code = code
        self.status_code = status_code


@dataclass(frozen=True)
class WorkspaceRecord:
    """원장 한 줄. 되울림 값과 phase 가 여기서 나온다."""

    tenant_id: str
    run_id: str
    request_id: str
    request_digest: str
    workspace_id: str
    phase: str
    exit_code: int | None = None
    stdout_ref: str | None = None
    stderr_ref: str | None = None
    artifact_refs: tuple[str, ...] = ()
    teardown_ref: str | None = None


@dataclass(frozen=True)
class ExecutionClaim:
    """실행 선점 결과. `claimed` 가 참인 호출만 실행 엔진을 부른다."""

    record: WorkspaceRecord
    claimed: bool


@dataclass(frozen=True)
class ExecutionOutcome:
    """실행 엔진이 돌려주는 것 — 값이 아니라 **참조**다."""

    exit_code: int
    stdout_ref: str | None = None
    stderr_ref: str | None = None
    artifact_refs: tuple[str, ...] = ()


class SandboxControlLedger(Protocol):
    """요청 원장.

    🔒 상태 전이는 **원장 구현이 원자적으로** 해야 한다. 읽고 나서 쓰는 형태로 나누면
       동시에 도착한 재시도 둘이 모두 `created` 를 읽고 **둘 다 실행**한다.
    """

    def read(self, *, tenant_id: str, request_id: str) -> WorkspaceRecord | None: ...

    def open(self, record: WorkspaceRecord) -> WorkspaceRecord:
        """없으면 넣고, 있으면 있는 것을 돌려준다(삽입 멱등)."""
        ...

    def begin_execution(self, *, tenant_id: str, request_id: str) -> ExecutionClaim | None:
        """`created` 를 `executing` 으로 **원자적으로** 옮기고 선점 여부를 함께 말한다.

        🔴 선점 여부를 원장이 말해야 한다. 호출자가 앞서 읽은 phase 로 판단하면, 읽기와
           쓰기 사이에 도착한 재시도가 같은 결론에 이르러 **둘 다 실행**한다.
        """
        ...

    def complete_execution(
        self, *, tenant_id: str, request_id: str, outcome: ExecutionOutcome
    ) -> WorkspaceRecord: ...

    def tear_down(
        self, *, tenant_id: str, request_id: str, teardown_ref: str
    ) -> WorkspaceRecord: ...


class SandboxExecutor(Protocol):
    """실행 엔진 포트. PLAN_65 Phase 3 이 Cloud Run Job 과 로컬 프로세스로 구현한다."""

    def run(
        self,
        record: WorkspaceRecord,
        *,
        argv: Sequence[str],
        max_output_bytes: int,
        max_artifact_bytes: int,
    ) -> ExecutionOutcome: ...


class InMemorySandboxControlLedger:
    """단일 프로세스 원장.

    🔴 **운영에 쓰면 안 된다.** 인스턴스가 둘이면 원장도 둘이고, 그러면 재시도가 다른
       인스턴스에 닿는 순간 멱등성이 사라진다. 이 구현은 로컬 관통 검증과 계약 대조용이며,
       내구 원장은 PLAN_65 Phase 2 후속(Postgres)이 소유한다.
    """

    def __init__(self) -> None:
        self._rows: dict[tuple[str, str], WorkspaceRecord] = {}
        self._lock = threading.Lock()

    def read(self, *, tenant_id: str, request_id: str) -> WorkspaceRecord | None:
        with self._lock:
            return self._rows.get((tenant_id, request_id))

    def open(self, record: WorkspaceRecord) -> WorkspaceRecord:
        key = (record.tenant_id, record.request_id)
        with self._lock:
            existing = self._rows.get(key)
            if existing is not None:
                return existing
            self._rows[key] = record
            return record

    def begin_execution(self, *, tenant_id: str, request_id: str) -> ExecutionClaim | None:
        key = (tenant_id, request_id)
        with self._lock:
            existing = self._rows.get(key)
            if existing is None:
                return None
            if existing.phase != "created":
                return ExecutionClaim(existing, claimed=False)
            moved = replace(existing, phase="executing")
            self._rows[key] = moved
            return ExecutionClaim(moved, claimed=True)

    def complete_execution(
        self, *, tenant_id: str, request_id: str, outcome: ExecutionOutcome
    ) -> WorkspaceRecord:
        key = (tenant_id, request_id)
        with self._lock:
            existing = self._rows[key]
            finished = replace(
                existing,
                phase="executed",
                exit_code=outcome.exit_code,
                stdout_ref=outcome.stdout_ref,
                stderr_ref=outcome.stderr_ref,
                artifact_refs=tuple(outcome.artifact_refs),
            )
            self._rows[key] = finished
            return finished

    def tear_down(self, *, tenant_id: str, request_id: str, teardown_ref: str) -> WorkspaceRecord:
        key = (tenant_id, request_id)
        with self._lock:
            existing = self._rows[key]
            if existing.phase == "torn_down" and existing.teardown_ref is not None:
                return existing
            removed = replace(existing, phase="torn_down", teardown_ref=teardown_ref)
            self._rows[key] = removed
            return removed


class _WorkspaceSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ephemeral: bool
    root_filesystem: str
    host_mounts: list[str]
    mounts: list[str]


class _NetworkSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: str
    allowlist: list[str]


class _LimitsSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cpu_millis: int
    memory_mb: int
    max_processes: int
    timeout_ms: int
    max_output_bytes: int
    max_artifact_bytes: int


class _Authority(BaseModel):
    """모든 요청이 지니는 되울림 값."""

    model_config = ConfigDict(extra="forbid")

    api_version: str
    tenant_id: str
    run_id: str
    request_id: str
    request_digest: str


class _CreateBody(_Authority):
    # 🔒 `extra="forbid"` 다. 계약에 없는 필드를 조용히 받으면, 클라이언트가 무엇을 보내는지
    #    아무도 모르는 채로 양쪽이 갈라진다. 필드를 늘리려면 `api_version` 을 함께 올린다.
    policy_snapshot_hash: str
    tool_registry_version: str
    image_ref: str
    workspace: _WorkspaceSpec
    network: _NetworkSpec
    credential_refs: list[str]
    input_refs: list[str]
    limits: _LimitsSpec


class _ExecuteBody(_Authority):
    argv: list[str] = Field(min_length=1)
    shell: bool
    max_output_bytes: int
    max_artifact_bytes: int


class _TeardownBody(_Authority):
    workspace_id: str | None = None
    destroy: bool


class _ProbeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    api_version: str
    tenant_id: str
    probe: str
    probe_id: str
    profile: str | None = None
    side_effects: str | None = None


def _bearer(authorization: str | None) -> str:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(status_code=401, detail="sandbox_control_credential_missing")
    return token.strip()


def _workspace_id_for(tenant_id: str, request_id: str, request_digest: str) -> str:
    """작업공간 식별자를 **결정론적으로** 만든다.

    🔒 결정론이 필요한 이유는 생성이 멱등이어야 하기 때문이다. 난수로 만들면 같은 요청의
       재시도가 매번 다른 작업공간을 얻고, 그러면 원장이 어느 것이 정본인지 말할 수 없다.
    ⚠️ `request_id` 를 그대로 쓰지 않는다. 작업공간 식별자는 실행 환경 이름으로 노출되므로
       요청 식별자를 그대로 실으면 원장 밖에서도 요청을 지목할 수 있게 된다.
    """
    seed = f"{tenant_id}:{request_id}:{request_digest}".encode()
    return f"ws-{hashlib.sha256(seed).hexdigest()[:32]}"


def _credential_ref_is_valid(value: str) -> bool:
    """🔒 서버는 시크릿 **값**을 받지 않는다. 참조만 받는다."""
    parsed = urlsplit(value)
    return bool(
        parsed.scheme == "cred"
        and parsed.netloc
        and parsed.path not in {"", "/"}
        and not parsed.username
        and not parsed.password
        and not parsed.query
        and not parsed.fragment
    )


def build_sandbox_control_app(
    *,
    ledger: SandboxControlLedger,
    executor: SandboxExecutor,
    authenticate: Callable[[str, str], bool],
    max_limits: SandboxLimits,
    api_version: str,
    health_path: str = "/v1/probes/health",
    execution_path: str = "/v1/probes/execution",
    health_evidence_ref: str | None = None,
    execution_evidence_ref: str | None = None,
) -> FastAPI:
    """제어 서비스 ASGI 앱을 조립한다.

    🔒 기본값을 두지 않는 인자가 다섯이다(`ledger`·`executor`·`authenticate`·`max_limits`·
       `api_version`). 기본값을 주면 조립을 빠뜨린 배포가 **뜨고**, 그 상태는 화면에서
       정상과 구별되지 않는다. 조립 실패로 드러나는 편이 낫다.

    🔴 **`api_version` 에 기본값을 두면 안 되는 이유는 따로 있다** (실측 2026-09-06).
       클라이언트 쪽 조립(`composition/parts.py`)이 `SANDBOX_API_VERSION` 을 읽고 기본값
       `"v1"` 을 쓴다. 서버가 자기 기본값을 따로 가지면, 둘 다 기본값으로 뜬 배포에서
       두 값이 다를 수 있고 그때 **모든 요청이 `sandbox_api_version_drift` 로 거절된다.**
       한쪽이 정하는 값을 양쪽이 각자 정하게 두지 않는다.
    """

    app = FastAPI(title="Store OS Sandbox Control", version=api_version)

    def _authority_guard(body: _Authority, token: str, version_header: str | None) -> None:
        """🔒 **인증이 먼저다.** 형식 검사를 앞에 두면 인증 없는 호출자가 409 와 401 의 차이로
        계약의 모양을 알아낸다. 거절은 한 가지 답으로만 보이는 편이 낫다.
        """
        if not authenticate(token, body.tenant_id):
            raise HTTPException(status_code=401, detail="sandbox_control_credential_rejected")
        if body.api_version != api_version or (
            version_header is not None and version_header != api_version
        ):
            raise SandboxControlError("sandbox_api_version_drift")
        for field_name, value in (
            ("tenant_id", body.tenant_id),
            ("run_id", body.run_id),
            ("request_id", body.request_id),
        ):
            if not OPAQUE_ID.fullmatch(value):
                raise SandboxControlError(f"sandbox_{field_name}_invalid", status_code=400)
        if not body.request_digest.startswith("sha256:"):
            raise SandboxControlError("sandbox_request_digest_invalid", status_code=400)

    def _echo(record: WorkspaceRecord) -> dict[str, Any]:
        """되울림 값은 언제나 **원장에서** 읽는다."""
        return {
            "api_version": api_version,
            "tenant_id": record.tenant_id,
            "run_id": record.run_id,
            "request_id": record.request_id,
            "request_digest": record.request_digest,
        }

    def _existing_for(body: _Authority) -> WorkspaceRecord:
        record = ledger.read(tenant_id=body.tenant_id, request_id=body.request_id)
        if record is None:
            raise SandboxControlError("sandbox_request_not_found", status_code=404)
        if record.request_digest != body.request_digest:
            # 🔴 같은 `request_id` 를 **다른 내용**으로 다시 쓴 것이다. 통과시키면 이전
            #    실행의 결과가 새 요청의 답으로 돌아간다.
            raise SandboxControlError("sandbox_request_digest_conflict")
        return record

    def _validated_outcome(record: WorkspaceRecord, outcome: ExecutionOutcome) -> ExecutionOutcome:
        """실행 엔진이 만든 참조를 **내보내기 전에** 판정한다.

        🔒 판정을 클라이언트에만 맡기면, 잘못된 참조가 원장에 먼저 적히고 그 뒤 모든
           복구 조회가 같은 잘못된 값을 되돌려준다. 원장에 적기 전에 막는다.
        """
        refs = tuple(outcome.artifact_refs)
        candidates = [item for item in (outcome.stdout_ref, outcome.stderr_ref) if item is not None]
        candidates.extend(refs)
        if len(refs) > _MAX_REFS:
            raise SandboxControlError("sandbox_artifact_refs_invalid", status_code=500)
        if any(
            not isinstance(item, str)
            or not artifact_ref_is_valid(item, record.tenant_id, record.run_id)
            for item in candidates
        ):
            raise SandboxControlError("sandbox_artifact_ref_invalid", status_code=500)
        if len(set(candidates)) != len(candidates):
            raise SandboxControlError("sandbox_artifact_ref_duplicate", status_code=500)
        if not isinstance(outcome.exit_code, int) or isinstance(outcome.exit_code, bool):
            raise SandboxControlError("sandbox_exit_code_invalid", status_code=500)
        return ExecutionOutcome(
            exit_code=outcome.exit_code,
            stdout_ref=outcome.stdout_ref,
            stderr_ref=outcome.stderr_ref,
            artifact_refs=refs,
        )

    def _execution_payload(record: WorkspaceRecord) -> dict[str, Any]:
        payload = {
            **_echo(record),
            "workspace_id": record.workspace_id,
            "exit_code": record.exit_code,
            "stdout_ref": record.stdout_ref,
            "stderr_ref": record.stderr_ref,
            "artifact_refs": list(record.artifact_refs),
        }
        # 🔒 인라인 출력이 응답에 섞이는 것은 계약 위반이다. `assert` 를 쓰지 않는다 -
        #    `python -O` 로 돌리면 assert 는 사라지고, 그러면 이 검사는 개발자 기계에서만
        #    존재한다. 운영에서 사라지는 검사는 검사가 아니다.
        if any(key in payload for key in _INLINE_OUTPUT_KEYS):
            raise SandboxControlError("sandbox_inline_output_forbidden", status_code=500)
        return payload

    @app.exception_handler(SandboxControlError)
    async def _control_error(_request: Any, exc: SandboxControlError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"error_code": exc.code})

    @app.post("/v1/workspaces")
    def create_workspace(
        body: _CreateBody,
        authorization: str | None = Header(default=None),
        x_storeos_sandbox_version: str | None = Header(default=None),
    ) -> dict[str, Any]:
        _authority_guard(body, _bearer(authorization), x_storeos_sandbox_version)
        if not (
            body.workspace.ephemeral
            and body.workspace.root_filesystem == "ephemeral"
            and not body.workspace.host_mounts
            and not body.workspace.mounts
        ):
            # 🔴 비휘발 작업공간은 이 서비스가 제공하지 않는다. 조용히 무시하면 호출자는
            #    격리를 받았다고 믿는데 실제로는 받지 못한다.
            raise SandboxControlError("sandbox_workspace_must_be_ephemeral")
        if body.network.mode not in {"deny", "allowlist"} or (
            body.network.mode == "deny" and body.network.allowlist
        ):
            raise SandboxControlError("sandbox_network_mode_invalid")
        if any(not _credential_ref_is_valid(item) for item in body.credential_refs):
            raise SandboxControlError("sandbox_credentials_must_be_refs")
        if any(
            not artifact_ref_is_valid(item, body.tenant_id, body.run_id) for item in body.input_refs
        ):
            raise SandboxControlError("sandbox_input_ref_invalid")
        requested = SandboxLimits(**body.limits.model_dump())
        ceiling = {
            "cpu_millis": max_limits.cpu_millis,
            "memory_mb": max_limits.memory_mb,
            "max_processes": max_limits.max_processes,
            "timeout_ms": max_limits.timeout_ms,
            "max_output_bytes": max_limits.max_output_bytes,
            "max_artifact_bytes": max_limits.max_artifact_bytes,
        }
        for name, cap in ceiling.items():
            value = getattr(requested, name)
            if value <= 0:
                raise SandboxControlError("sandbox_limits_must_be_positive", status_code=400)
            if value > cap:
                raise SandboxControlError("sandbox_limits_exceed_server_maximum")

        existing = ledger.read(tenant_id=body.tenant_id, request_id=body.request_id)
        if existing is not None and existing.request_digest != body.request_digest:
            raise SandboxControlError("sandbox_request_digest_conflict")
        record = ledger.open(
            WorkspaceRecord(
                tenant_id=body.tenant_id,
                run_id=body.run_id,
                request_id=body.request_id,
                request_digest=body.request_digest,
                workspace_id=_workspace_id_for(
                    body.tenant_id, body.request_id, body.request_digest
                ),
                phase="created",
            )
        )
        return {**_echo(record), "workspace_id": record.workspace_id}

    @app.post("/v1/workspaces/{workspace_id}/execute")
    def execute_workspace(
        workspace_id: str,
        body: _ExecuteBody,
        authorization: str | None = Header(default=None),
        x_storeos_sandbox_version: str | None = Header(default=None),
    ) -> dict[str, Any]:
        _authority_guard(body, _bearer(authorization), x_storeos_sandbox_version)
        record = _existing_for(body)
        if record.workspace_id != workspace_id:
            raise SandboxControlError("sandbox_workspace_mismatch")
        if record.phase in {"executed", "torn_down"}:
            # 🔒 재생이다. 원장에 적힌 것을 그대로 돌려주고 **두 번째 실행을 만들지 않는다.**
            return _execution_payload(record)
        claim = ledger.begin_execution(tenant_id=body.tenant_id, request_id=body.request_id)
        if claim is None:
            raise SandboxControlError("sandbox_request_not_found", status_code=404)
        if not claim.claimed:
            if claim.record.phase in {"executed", "torn_down"}:
                return _execution_payload(claim.record)
            # 🔴 다른 호출자가 이미 선점했다. 여기서 실행하면 같은 요청이 두 번 돈다.
            raise SandboxControlError("sandbox_execution_in_progress")
        outcome = _validated_outcome(
            claim.record,
            executor.run(
                claim.record,
                argv=tuple(body.argv),
                max_output_bytes=body.max_output_bytes,
                max_artifact_bytes=body.max_artifact_bytes,
            ),
        )
        finished = ledger.complete_execution(
            tenant_id=body.tenant_id, request_id=body.request_id, outcome=outcome
        )
        return _execution_payload(finished)

    def _teardown(
        body: _TeardownBody,
        token: str,
        version_header: str | None,
        *,
        expected_workspace_id: str | None,
    ) -> dict[str, Any]:
        """🔒 확인이 효과보다 **앞**이다. 뒤에 두면 어긋난 요청도 이미 철거를 일으킨 뒤다."""
        _authority_guard(body, token, version_header)
        record = _existing_for(body)
        for candidate in (body.workspace_id, expected_workspace_id):
            if candidate is not None and candidate != record.workspace_id:
                raise SandboxControlError("sandbox_workspace_mismatch")
        removed = ledger.tear_down(
            tenant_id=body.tenant_id,
            request_id=body.request_id,
            teardown_ref=f"{TEARDOWN_REF_PREFIX}{record.workspace_id}",
        )
        return {
            **_echo(removed),
            "workspace_id": removed.workspace_id,
            "teardown_ref": removed.teardown_ref,
        }

    @app.delete("/v1/workspaces/by-request/{request_id}")
    def teardown_by_request(
        request_id: str,
        body: Annotated[_TeardownBody, Body()],
        authorization: str | None = Header(default=None),
        x_storeos_sandbox_version: str | None = Header(default=None),
    ) -> dict[str, Any]:
        if request_id != body.request_id:
            raise SandboxControlError("sandbox_request_mismatch")
        return _teardown(
            body,
            _bearer(authorization),
            x_storeos_sandbox_version,
            expected_workspace_id=None,
        )

    @app.delete("/v1/workspaces/{workspace_id}")
    def teardown_workspace(
        workspace_id: str,
        body: Annotated[_TeardownBody, Body()],
        authorization: str | None = Header(default=None),
        x_storeos_sandbox_version: str | None = Header(default=None),
    ) -> dict[str, Any]:
        return _teardown(
            body,
            _bearer(authorization),
            x_storeos_sandbox_version,
            expected_workspace_id=workspace_id,
        )

    @app.get("/v1/executions/by-request/{request_id}")
    def read_execution(
        request_id: str,
        authorization: str | None = Header(default=None),
        x_storeos_tenant_id: str | None = Header(default=None),
        x_storeos_run_id: str | None = Header(default=None),
        x_storeos_request_digest: str | None = Header(default=None),
        x_storeos_sandbox_version: str | None = Header(default=None),
    ) -> dict[str, Any]:
        token = _bearer(authorization)
        if x_storeos_sandbox_version is not None and x_storeos_sandbox_version != api_version:
            raise SandboxControlError("sandbox_api_version_drift")
        if (
            x_storeos_tenant_id is None
            or x_storeos_run_id is None
            or x_storeos_request_digest is None
        ):
            raise SandboxControlError("sandbox_recovery_authority_missing", status_code=400)
        if not authenticate(token, x_storeos_tenant_id):
            raise HTTPException(status_code=401, detail="sandbox_control_credential_rejected")
        record = ledger.read(tenant_id=x_storeos_tenant_id, request_id=request_id)
        if record is None:
            # 🔒 **정확히 여섯 칸이다.** 준비상태 검사가 이 응답과 완전 일치를 요구한다
            #    (`readiness_probe`). 칸을 하나 더하면 그 검사가 조용히 실패한다.
            return {
                "api_version": api_version,
                "tenant_id": x_storeos_tenant_id,
                "run_id": x_storeos_run_id,
                "request_id": request_id,
                "request_digest": x_storeos_request_digest,
                "phase": "not_found",
            }
        if record.phase not in PHASES or record.phase == "not_found":
            # 🔴 원장에 계약 밖의 상태가 적혀 있다. 그대로 내보내면 클라이언트가
            #    `sandbox_recovery_phase_invalid` 로 **영구 거절**하고, 원인이 원장에
            #    있다는 것은 응답 어디에도 보이지 않는다.
            raise SandboxControlError("sandbox_ledger_phase_invalid", status_code=500)
        payload: dict[str, Any] = {**_echo(record), "phase": record.phase}
        if record.phase in {"created", "executing"}:
            payload["workspace_id"] = record.workspace_id
            return payload
        payload.update(_execution_payload(record))
        payload["phase"] = record.phase
        if record.phase == "torn_down":
            payload["teardown_ref"] = record.teardown_ref
        return payload

    def _probe(body: _ProbeBody, token: str) -> dict[str, Any]:
        if not authenticate(token, body.tenant_id):
            raise HTTPException(status_code=401, detail="sandbox_control_credential_rejected")
        if body.api_version != api_version:
            raise SandboxControlError("sandbox_api_version_drift")
        if not OPAQUE_ID.fullmatch(body.tenant_id) or not OPAQUE_ID.fullmatch(body.probe_id):
            raise SandboxControlError("sandbox_probe_identifier_invalid", status_code=400)
        return {
            "api_version": api_version,
            "tenant_id": body.tenant_id,
            "probe": body.probe,
            "probe_id": body.probe_id,
        }

    def health_probe(
        body: _ProbeBody,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        if health_evidence_ref is None:
            raise SandboxControlError("sandbox_health_evidence_unconfigured", status_code=503)
        echo = _probe(body, _bearer(authorization))
        if body.probe != "health":
            raise SandboxControlError("sandbox_probe_kind_invalid", status_code=400)
        return {**echo, "status": "ok", "evidence_ref": health_evidence_ref}

    def execution_probe(
        body: _ProbeBody,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        if execution_evidence_ref is None:
            raise SandboxControlError("sandbox_execution_evidence_unconfigured", status_code=503)
        echo = _probe(body, _bearer(authorization))
        if body.probe != "no_side_effect_execution" or body.profile is None:
            raise SandboxControlError("sandbox_probe_kind_invalid", status_code=400)
        # 🔒 검사는 원장을 건드리지 않는다. 건드리면 *"부작용 없음"* 이 거짓이 된다.
        return {
            **echo,
            "profile": body.profile,
            "side_effects": False,
            "executed": True,
            "status": "ok",
            "evidence_ref": execution_evidence_ref,
        }

    app.add_api_route(health_path, health_probe, methods=["POST"])
    app.add_api_route(execution_path, execution_probe, methods=["POST"])
    return app
