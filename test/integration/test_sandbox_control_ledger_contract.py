"""샌드박스 요청 원장의 **계약** (PLAN_65 Phase 3).

## 🔴 원장이 정본이므로, 원장의 규칙은 구현마다 다시 확인해야 한다

제어 서비스의 멱등성은 전적으로 원장에서 나온다. 그런데 원장은 구현이 둘 이상이다.
`InMemorySandboxControlLedger` 는 단일 프로세스용이고, 내구 원장(Postgres)이 뒤따른다.
두 구현이 같은 규칙을 지키지 않으면, 로컬에서 통과한 관통 검증이 배포에서 다른 답을 낸다.

🔒 그래서 이 파일은 **구현이 아니라 계약**을 잰다. 새 구현이 생기면 아래 `_LEDGERS` 에
한 줄을 더하고, 그 순간부터 같은 규칙 전부를 지나야 한다. 픽스처만 교체하면 되는 형태다
(`CLAUDE.md` 클린 아키텍처 규약).

## 🔒 두 구현을 **같은 스위트**로 돌린다

`in-memory` 는 항상 돌고, `postgres` 는 로컬 Postgres 가 있을 때만 돈다(없으면 그 파라미터만
skip 된다). 그래서 DB 없이도 계약의 절반은 매 실행마다 확인되고, DB 가 있으면 두 구현이
같은 답을 내는지까지 확인된다.

⚠️ 이 파일이 `test/unit/` 이 아니라 `test/integration/` 에 있는 이유는 파라미터 하나가
   실제 데이터베이스를 요구하기 때문이다. 단위 디렉터리에 DB 를 요구하는 파일을 두면
   *"단위 테스트는 DB 없이 돈다"* 가 더 이상 참이 아니게 된다.

## 🔒 선점은 스레드로 잰다

`begin_execution` 이 *"선점했는가"* 를 말하는 이유는 동시에 도착한 재시도 둘이 모두
실행하는 것을 막기 위해서다. 그 성질은 순차 호출로는 확인되지 않는다. 순차로 부르면
어떤 구현이든 두 번째가 `claimed=False` 를 돌려주기 쉽고, 정작 위험한 경합은 재지 못한다.
"""

from __future__ import annotations

import threading
from typing import Any

import pytest
from src.domain.interfaces.ports import SandboxLimits
from src.infrastructure.persistence.sandbox_control_ledger import (
    PostgresSandboxControlLedger,
)
from src.infrastructure.sandbox.control_ledger import ExecutionOutcome, WorkspaceRecord
from src.infrastructure.sandbox.refs import sandbox_artifact_ref

from test.support.sandbox_control_ledger import InMemorySandboxControlLedger

_TENANT = "tenant-alpha"
_OTHER_TENANT = "tenant-beta"
_RUN = "run-alpha"
_REQUEST = "sandbox-request-1"
_DIGEST = "sha256:" + "b" * 64
#: 🔒 원장은 한도 없는 요청을 저장할 수 없다. 실행기가 타임아웃을 여기서 읽는다.
_LIMITS = SandboxLimits(1000, 512, 16, 10_000, 32_768, 1_048_576)

#: 🔒 계약을 지나야 하는 구현. 새 구현이 생기면 여기 한 줄을 더한다.
_IMPLEMENTATIONS = ("in-memory", "postgres")


@pytest.fixture(params=_IMPLEMENTATIONS, ids=_IMPLEMENTATIONS)
def ledger(request: pytest.FixtureRequest) -> Any:
    """구현 하나를 준다.

    🔒 Postgres 픽스처를 **분기 안에서** 요청한다. 함수 인자로 받으면 DB 가 없을 때
       `in-memory` 파라미터까지 함께 skip 되고, 그러면 DB 없는 기계에서 이 계약이
       한 건도 돌지 않는다 - 그 상태는 "통과" 와 화면에서 구별되지 않는다.
    """
    if request.param == "in-memory":
        return InMemorySandboxControlLedger()
    factory = request.getfixturevalue("sandbox_control_conn_factory")
    return PostgresSandboxControlLedger(factory)


def _record(**overrides: Any) -> WorkspaceRecord:
    values: dict[str, Any] = {
        "tenant_id": _TENANT,
        "run_id": _RUN,
        "request_id": _REQUEST,
        "request_digest": _DIGEST,
        "workspace_id": "ws-first",
        "phase": "created",
        "limits": _LIMITS,
    }
    values.update(overrides)
    return WorkspaceRecord(**values)


def _outcome() -> ExecutionOutcome:
    return ExecutionOutcome(
        exit_code=0,
        stdout_ref=sandbox_artifact_ref(_TENANT, _RUN, "stdout"),
        stderr_ref=sandbox_artifact_ref(_TENANT, _RUN, "stderr"),
        artifact_refs=(sandbox_artifact_ref(_TENANT, _RUN, "result.json"),),
    )


# ---------------------------------------------------------------------------
# 양성 대조 — 계약이 공허하지 않게 한다
# ---------------------------------------------------------------------------


def test_the_ledger_under_test_is_actually_a_ledger(ledger: Any) -> None:
    """🔒 픽스처가 빈 객체를 주면 아래 규칙이 전부 통과한다."""
    for name in ("read", "open", "begin_execution", "complete_execution", "tear_down"):
        assert callable(getattr(ledger, name, None)), f"원장에 `{name}` 이 없다"


def test_a_full_lifecycle_reaches_torn_down(ledger: Any) -> None:
    """🔒 관통 대조. 이것이 없으면 아래 거절 규칙이 *"아무것도 못 한다"* 와 구별되지 않는다."""
    ledger.open(_record())
    claim = ledger.begin_execution(tenant_id=_TENANT, request_id=_REQUEST)
    assert claim is not None and claim.claimed is True
    ledger.complete_execution(tenant_id=_TENANT, request_id=_REQUEST, outcome=_outcome())
    removed = ledger.tear_down(
        tenant_id=_TENANT, request_id=_REQUEST, teardown_ref="teardown:sandbox:ws-first"
    )
    assert removed.phase == "torn_down"
    assert ledger.read(tenant_id=_TENANT, request_id=_REQUEST).phase == "torn_down"


# ---------------------------------------------------------------------------
# 계약
# ---------------------------------------------------------------------------


def test_an_unknown_request_reads_as_absent(ledger: Any) -> None:
    assert ledger.read(tenant_id=_TENANT, request_id="never-seen") is None


def test_opening_twice_keeps_the_first_workspace(ledger: Any) -> None:
    """🔴 생성이 멱등이 아니면 재시도가 두 번째 작업공간을 만들고, 철거가 하나를 놓친다."""
    first = ledger.open(_record())
    second = ledger.open(_record(workspace_id="ws-second"))
    assert second.workspace_id == first.workspace_id == "ws-first"
    assert ledger.read(tenant_id=_TENANT, request_id=_REQUEST).workspace_id == "ws-first"


def test_beginning_execution_on_an_unknown_request_is_absent(ledger: Any) -> None:
    """🔒 없는 요청을 실행 중으로 만들 수 없다. 만들면 원장이 생성 없이 실행을 기록한다."""
    assert ledger.begin_execution(tenant_id=_TENANT, request_id="never-seen") is None


def test_only_the_first_caller_claims_the_execution(ledger: Any) -> None:
    ledger.open(_record())
    first = ledger.begin_execution(tenant_id=_TENANT, request_id=_REQUEST)
    second = ledger.begin_execution(tenant_id=_TENANT, request_id=_REQUEST)
    assert first is not None and second is not None
    assert first.claimed is True
    assert second.claimed is False, "두 번째 호출이 선점했다 - 같은 요청이 두 번 실행된다"
    assert second.record.phase == "executing"


def test_exactly_one_of_many_concurrent_callers_claims(ledger: Any) -> None:
    """🚨 **정본 규칙**: 동시에 도착한 재시도 중 정확히 하나만 실행 엔진을 부른다.

    🔴 읽고 나서 쓰는 형태로 나누면 둘 다 `created` 를 보고 둘 다 선점한다. 그 결함은
       순차 호출로는 나타나지 않으므로 여기서 스레드로 잰다.
    """
    ledger.open(_record())
    claims: list[bool] = []
    barrier = threading.Barrier(8)
    lock = threading.Lock()

    def attempt() -> None:
        barrier.wait()
        claim = ledger.begin_execution(tenant_id=_TENANT, request_id=_REQUEST)
        with lock:
            claims.append(bool(claim and claim.claimed))

    threads = [threading.Thread(target=attempt) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert claims.count(True) == 1, f"{claims.count(True)}개가 선점했다. 정확히 하나여야 한다"


def test_an_already_finished_request_is_not_claimed_again(ledger: Any) -> None:
    ledger.open(_record())
    ledger.begin_execution(tenant_id=_TENANT, request_id=_REQUEST)
    ledger.complete_execution(tenant_id=_TENANT, request_id=_REQUEST, outcome=_outcome())
    claim = ledger.begin_execution(tenant_id=_TENANT, request_id=_REQUEST)
    assert claim is not None and claim.claimed is False
    assert claim.record.phase == "executed"


def test_completion_stores_the_outcome_as_references(ledger: Any) -> None:
    ledger.open(_record())
    ledger.begin_execution(tenant_id=_TENANT, request_id=_REQUEST)
    finished = ledger.complete_execution(tenant_id=_TENANT, request_id=_REQUEST, outcome=_outcome())
    assert finished.phase == "executed"
    assert finished.exit_code == 0
    assert finished.stdout_ref == sandbox_artifact_ref(_TENANT, _RUN, "stdout")
    assert finished.artifact_refs == (sandbox_artifact_ref(_TENANT, _RUN, "result.json"),)


def test_tearing_down_twice_keeps_the_first_reference(ledger: Any) -> None:
    """🔒 철거도 멱등이다. 두 번째 참조를 만들면 감사 기록이 어느 것이 정본인지 말할 수 없다."""
    ledger.open(_record())
    first = ledger.tear_down(
        tenant_id=_TENANT, request_id=_REQUEST, teardown_ref="teardown:sandbox:ws-first"
    )
    second = ledger.tear_down(
        tenant_id=_TENANT, request_id=_REQUEST, teardown_ref="teardown:sandbox:ws-second"
    )
    assert second.teardown_ref == first.teardown_ref == "teardown:sandbox:ws-first"


def test_the_same_request_id_under_two_tenants_is_two_records(ledger: Any) -> None:
    """🚨 **정본 규칙**: 요청 식별자는 테넌트 안에서만 유일하다.

    🔴 테넌트를 키에서 빼면 남의 테넌트가 같은 식별자를 쓰는 순간 그쪽 실행 결과를 받는다.
       그 혼선은 화면에서 정상과 구별되지 않는다.
    """
    ledger.open(_record())
    ledger.open(_record(tenant_id=_OTHER_TENANT, workspace_id="ws-other"))

    mine = ledger.read(tenant_id=_TENANT, request_id=_REQUEST)
    theirs = ledger.read(tenant_id=_OTHER_TENANT, request_id=_REQUEST)
    assert mine.workspace_id == "ws-first"
    assert theirs.workspace_id == "ws-other"

    ledger.begin_execution(tenant_id=_TENANT, request_id=_REQUEST)
    still_created = ledger.read(tenant_id=_OTHER_TENANT, request_id=_REQUEST)
    assert still_created.phase == "created", "한쪽 테넌트의 전이가 다른 쪽을 움직였다"


def test_completing_twice_keeps_the_first_outcome(ledger: Any) -> None:
    """🔒 완료도 멱등이다.

    🔴 두 번째 완료가 첫 번째를 덮으면, 이미 그 값을 읽어 간 호출자와 원장이 어긋난다.
       그 어긋남은 오류가 아니라 **다른 답**으로 나타나므로 아무 신호도 내지 않는다.
    """
    ledger.open(_record())
    ledger.begin_execution(tenant_id=_TENANT, request_id=_REQUEST)
    first = ledger.complete_execution(tenant_id=_TENANT, request_id=_REQUEST, outcome=_outcome())
    second = ledger.complete_execution(
        tenant_id=_TENANT,
        request_id=_REQUEST,
        outcome=ExecutionOutcome(exit_code=137, stdout_ref=None, stderr_ref=None),
    )
    assert second.exit_code == first.exit_code == 0
    assert second.stdout_ref == first.stdout_ref


def test_the_phase_never_moves_backwards(ledger: Any) -> None:
    """🔒 뒤로 가는 전이가 있으면 이미 끝난 실행이 다시 선점 가능해진다."""
    ledger.open(_record())
    ledger.begin_execution(tenant_id=_TENANT, request_id=_REQUEST)
    ledger.complete_execution(tenant_id=_TENANT, request_id=_REQUEST, outcome=_outcome())
    ledger.tear_down(
        tenant_id=_TENANT, request_id=_REQUEST, teardown_ref="teardown:sandbox:ws-first"
    )
    claim = ledger.begin_execution(tenant_id=_TENANT, request_id=_REQUEST)
    assert claim is not None and claim.claimed is False
    assert ledger.read(tenant_id=_TENANT, request_id=_REQUEST).phase == "torn_down"
