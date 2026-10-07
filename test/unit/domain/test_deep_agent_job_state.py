"""Deep Agent job 생애주기 어휘의 **단일 출처** (PLAN_60 P0.8).

## 왜 이 센서가 필요한가

`_TERMINAL = frozenset({...})` 가 **두 벌**이었다 (진단 2026-08-27 §13.1):

* `src/infrastructure/api/deep_agent_jobs.py:27` — API 표면의 조회·취소
  (2026-10-07 PLAN_70 B4 에서 `PostgresDeepAgentJobService` 와 함께 삭제했다)
* `src/infrastructure/agents/deep_agent_jobs.py:94` — 런타임 저장소

두 파일은 중복이 아니었다(클래스가 다르다 — `PostgresDeepAgentJobService` vs
`PostgresDeepAgentJobStore`). 중복인 것은 **이 집합 하나**였다. 한쪽에 상태를 더하면
다른 쪽은 그것을 terminal 로 안 보고, 그 어긋남은 **예외가 아니라 조용한 오판**으로
나온다 — 취소 가능한 job 을 취소 불가로 보거나 그 반대.

## 🔒 `RunStatus.TERMINAL_STATES` 와 합치지 마라

이름도 비슷하고 값도 다섯 개가 겹치지만 **다른 생애주기다**:

| | 무엇의 상태 | terminal 개수 |
|---|---|---|
| `RunStatus.TERMINAL_STATES` | `graph_runs` — outer run | **9** |
| `DEEP_AGENT_TERMINAL` | `deep_agent_jobs` — 비동기 job | **5** |

outer run 에만 있는 `approval_rejected`·`policy_denied`·`model_blocked`·`policy_drift`
는 **승인·정책 경계에서 나오는 종착**이라 job 에는 대응물이 없다. 겹치는 어휘를 보고
하나로 접으면 `[[one-field-two-questions]]` 가 된다 — 같은 값이 경로마다 다른 뜻이다.

⚠️ 그래서 이 파일은 **둘이 다르다는 것도 단언한다.** 누가 합치면 여기가 빨개진다.
"""

from __future__ import annotations

from src.domain.value_objects.deep_agent_job_state import (
    DEEP_AGENT_FAILURE,
    DEEP_AGENT_TERMINAL,
    DeepAgentJobStatus,
)
from src.domain.value_objects.run_state import TERMINAL_STATES as RUN_TERMINAL_STATES


def test_terminal_vocabulary_is_exactly_these_five() -> None:
    """개수만 세지 않는다 — 무엇인지까지 못박는다.

    🔒 `len(...) == 5` 만 쓰면 하나를 빼고 하나를 더해도 초록이다.
    """
    assert {s.value for s in DEEP_AGENT_TERMINAL} == {
        "completed",
        "failed",
        "cancelled",
        "timed_out",
        "budget_exhausted",
    }


def test_failure_is_derived_from_terminal_not_written_twice() -> None:
    """실패 집합은 terminal 의 **부분집합**이다.

    ⚠️ `agents/deep_agent_jobs.py:95` 가 `_FAILURE` 를 따로 적고 있었다. 파생이 아니라
    별도 리터럴이면 terminal 이 바뀔 때 조용히 어긋난다.
    """
    assert DEEP_AGENT_FAILURE < DEEP_AGENT_TERMINAL
    assert {s.value for s in DEEP_AGENT_FAILURE} == {"failed", "timed_out", "budget_exhausted"}
    # 성공 종착은 실패가 아니다 — 양성 대조
    assert DeepAgentJobStatus.COMPLETED not in DEEP_AGENT_FAILURE
    assert DeepAgentJobStatus.CANCELLED not in DEEP_AGENT_FAILURE


def test_the_runtime_store_reads_the_same_object_not_a_copy() -> None:
    """🥇 **`==` 이 아니라 `is` 로 묻는다.**

    복붙한 두 frozenset 은 `==` 로 같다. 그래서 값 비교는 이 결함을 못 잡는다 —
    실제로 두 벌이 몇 달 동안 `==` 인 채로 살아 있었다. API 표면을 지운 뒤에도 읽는 쪽
    하나(런타임 저장소)가 도메인 집합을 복사하지 않고 그대로 읽는지는 같은 방식으로 잰다.
    """
    from src.infrastructure.agents import deep_agent_jobs as runtime_store

    assert runtime_store._TERMINAL is DEEP_AGENT_TERMINAL
    assert runtime_store._FAILURE is DEEP_AGENT_FAILURE


def test_deep_agent_terminal_is_not_the_run_terminal() -> None:
    """🔒 둘을 합치려는 다음 사람을 여기서 멈춘다.

    outer run 의 종착 9개 중 넷(`approval_rejected`·`policy_denied`·`model_blocked`·
    `policy_drift`)은 **승인·정책 경계**에서 나온다. job 에는 그 경계가 없다.
    """
    run_values = {s.value for s in RUN_TERMINAL_STATES}
    job_values = {s.value for s in DEEP_AGENT_TERMINAL}

    assert job_values != run_values, "두 생애주기를 하나로 접지 마라 — 모듈 docstring 참조"
    assert job_values < run_values, "job 종착은 run 종착의 진부분집합이어야 한다"
    assert run_values - job_values == {
        "approval_rejected",
        "policy_denied",
        "model_blocked",
        "policy_drift",
    }
