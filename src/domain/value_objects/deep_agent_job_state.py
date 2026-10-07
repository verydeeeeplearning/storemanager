"""Deep Agent job 생애주기 어휘 — **정본** (PLAN_60 P0.8).

## 왜 도메인에 있나

이 집합을 읽는 곳이 둘이었다 — API 표면(`infrastructure/api/deep_agent_jobs.py`, 조회·취소.
2026-10-07 PLAN_70 B4 에서 삭제했다)과 런타임 저장소(`infrastructure/agents/deep_agent_jobs.py`,
701줄). 지금 읽는 곳은 저장소 하나지만 정본을 도메인에 두는 이유는 그대로다. 둘 다 infrastructure 라
한쪽이 다른 쪽을 import 해도 종속규칙은 안 깨진다. 그런데 그렇게 하면 **파일이 통째로
따라온다** — API 표면이 런타임 엔진의 의존을 짊어진다(`[[import-pulls-the-whole-file]]`).

그래서 **의존 0인 이 파일**에 두고 둘이 각자 읽는다. 도메인이면 stdlib 밖 의존이
`test/harness/test_clean_arch_boundaries.py` 로 강제 금지되므로, 이 파일이 무거워질
길 자체가 막혀 있다.

## 🔒 `run_state.RunStatus` 와 합치지 마라

이름도 비슷하고 값 다섯이 겹치지만 **다른 생애주기다**:

| | 무엇의 상태 | terminal |
|---|---|---|
| `run_state.TERMINAL_STATES` | `graph_runs` — outer run | **9** |
| `DEEP_AGENT_TERMINAL` (여기) | `deep_agent_jobs` — 비동기 job | **5** |

outer run 에만 있는 `approval_rejected`·`policy_denied`·`model_blocked`·`policy_drift`
는 **승인·정책 경계**에서 나오는 종착이고 job 에는 그 경계가 없다. 겹치는 어휘를 보고
하나로 접으면 같은 값이 경로마다 다른 뜻이 된다(`[[one-field-two-questions]]`).

`test/unit/domain/test_deep_agent_job_state.py` 가 **둘이 다르다는 것까지** 단언한다.
"""

from __future__ import annotations

from enum import StrEnum


class DeepAgentJobStatus(StrEnum):
    """`deep_agent_jobs.status` 컬럼이 갖는 값."""

    QUEUED = "queued"
    RUNNING = "running"
    # terminal
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"
    BUDGET_EXHAUSTED = "budget_exhausted"


DEEP_AGENT_TERMINAL: frozenset[DeepAgentJobStatus] = frozenset(
    {
        DeepAgentJobStatus.COMPLETED,
        DeepAgentJobStatus.FAILED,
        DeepAgentJobStatus.CANCELLED,
        DeepAgentJobStatus.TIMED_OUT,
        DeepAgentJobStatus.BUDGET_EXHAUSTED,
    }
)
"""더 이상 전이하지 않는 상태. 취소 요청은 여기 속하면 거부된다."""

DEEP_AGENT_FAILURE: frozenset[DeepAgentJobStatus] = DEEP_AGENT_TERMINAL - frozenset(
    {DeepAgentJobStatus.COMPLETED, DeepAgentJobStatus.CANCELLED}
)
"""실패로 계량되는 종착.

🔒 **리터럴로 다시 적지 않고 파생한다.** 종전에는 `agents/deep_agent_jobs.py:95` 가
   `frozenset({"failed","timed_out","budget_exhausted"})` 를 따로 적고 있었다 — terminal 에
   상태를 더하면 이쪽이 조용히 낡는다. 여집합으로 쓰면 새 종착이 **자동으로 실패**가 되고,
   실패가 아니어야 하는 것은 위 괄호에 이름을 적어 **명시적으로** 빼야 한다
   (`[[sync-list-cannot-count-itself]]`: 목록으로 굳히지 말고 여집합으로 파생하라).
"""
