"""반복 상한의 한 곳: 작업 종류별 실행 상한과, 진척 없이 스스로를 다시 예약하는 고리의 판정.

PLAN: PLAN_71 · 사용자 결정 D2-4(2026-10-10)
'예산은 작업마다 다르게 두되 의미 없는 반복은 반드시 막는다'.

이 모듈은 시스템 안전 상한만 소유한다. 매장 월 비용 한도처럼 사용자가 정할 값은
설정 화면이 소유하고, 여기에 두지 않는다. 토큰·비용 상한도 두지 않는다
(2026-08-19 비용 상한 해제 결정, `test_no_self_imposed_token_caps.py`).
여기 값은 모두 호출 횟수와 반복 횟수다.

## 두 층

1. `RUN_LIMITS`: run 하나가 쓸 수 있는 모델 호출·하위 에이전트 호출을
   작업 종류(`WorkKind`)별로 둔다. 값은 모으기 전의 코드 상수와 같다.
   종류별로 다르게 하려면 이 표의 행만 고친다.
2. 여러 run 에 걸친 고리: 후속 확인이 진척 없이 계속 이어지는지
   (`assess_followup_chain`)와, 테넌트 정책이 일일 run 수를 정하지 않았을 때의
   시스템 천장(`SYSTEM_TENANT_DAILY_RUN_CEILING`).

## 의미 없는 반복의 판단 기준

한 run 안의 반복은 이미 막혀 있다(모델 호출 상한, 같은 도구 호출 반복, 결과가 같은 차례 반복).
이 모듈이 다루는 것은 run 을 건너 이어지는 반복이다.

- **입력이 같은 후속 run 의 되풀이.** 같은 Case 에서 후속 run 이 읽은 자료의 상태와 한 행동의 순서가
  똑같은(서명 순서열이 같은) run 이 24시간 안에 3번 이어지고 매번 다음 확인을 다시 예약하면, 세 번째
  예약을 막고 사람에게 넘긴다. 읽기와 대기를 번갈아 하는 고리도 같은 순서열이라 잡힌다.
- **후속 확인 횟수.** 입력이 달라 보여도 한 Case 의 후속 확인이 24시간에 48번을 넘으면 막는다.
  최소 간격이 300초라서 막지 않으면 하루 288번까지 돌 수 있다.
- 하루에 한 번 같은 정상 주기, 입력이 바뀌며 진행되는 확인은 막지 않는다.
  반복 책임의 회차는 회차마다 새 Case 이므로 이 판정의 대상이 아니다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from types import MappingProxyType

from src.domain.errors import InvalidValue


class WorkKind(StrEnum):
    """상한이 작업마다 다른 실행 종류."""

    ONLINE_AGENT = "online_agent"
    """도너 온라인 에이전트(patrol, concierge)."""
    MANAGER_CONVERSATION = "manager_conversation"
    """점주 메시지에 답하는 매니저 run."""
    MANAGER_OPERATIONAL = "manager_operational"
    """후속 확인, 원천 수신, 아침 점검, 회차처럼 매니저가 스스로 여는 run."""
    DOSSIER = "dossier"
    """MON-03 비동기 Deep Agents 초안 작업."""


@dataclass(frozen=True, slots=True)
class RunLimits:
    """run 하나의 호출 횟수 상한. 토큰·비용은 이 표의 대상이 아니다."""

    model_calls: int
    """부모 그래프가 run 전체에서 부를 수 있는 모델 호출 수(`ModelCallBudget`)."""
    subagent_model_calls: int
    """하위 에이전트 `task` 한 번이 부를 수 있는 모델 호출 수. 하위 에이전트를 쓰지 않으면 0."""
    subagent_tasks: int
    """run 하나가 `task` 도구를 부를 수 있는 횟수. 정책의 `max_subagents` 가 없을 때의 기본값."""

    def __post_init__(self) -> None:
        for name in ("model_calls", "subagent_model_calls", "subagent_tasks"):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise InvalidValue(f"{name} must be a non-negative integer")
        if self.model_calls < 1:
            raise InvalidValue("a run needs at least one model call")
        if self.subagent_model_calls > self.model_calls:
            raise InvalidValue("a subagent cannot get more model calls than its parent")
        if (self.subagent_model_calls == 0) != (self.subagent_tasks == 0):
            raise InvalidValue("subagent calls and tasks are either both allowed or both closed")


RUN_LIMITS: Mapping[WorkKind, RunLimits] = MappingProxyType(
    {
        # 사용자 결정 2026-08-19(비용 상한 해제): 24 에서 400 으로. 긴 작업이 정답 전에
        # 끊기면 오류가 아니라 미완성 답으로 보이기 때문이다. 유한하게 두는 것은
        # 폭주 제동과 함께 남은 backstop 이다.
        # 하위 에이전트 20 은 사용자 결정 2026-10-08(tick 하나 안에 들게 100 에서 20).
        WorkKind.ONLINE_AGENT: RunLimits(
            model_calls=400, subagent_model_calls=20, subagent_tasks=3
        ),
        # 매니저 run 은 이 값과 정책의 `max_turns`(200) 중 작은 값을 쓴다. 값은 바꾸지 않았다.
        WorkKind.MANAGER_CONVERSATION: RunLimits(
            model_calls=400, subagent_model_calls=20, subagent_tasks=3
        ),
        WorkKind.MANAGER_OPERATIONAL: RunLimits(
            model_calls=400, subagent_model_calls=20, subagent_tasks=3
        ),
        # 도구 없는 specialist 가 40 번을 넘기면 진행이 아니라 루프다(`dossier_graph_seam`).
        WorkKind.DOSSIER: RunLimits(model_calls=40, subagent_model_calls=0, subagent_tasks=0),
    }
)


def run_limits(kind: WorkKind) -> RunLimits:
    return RUN_LIMITS[kind]


# ---------------------------------------------------------------------------
# 테넌트 일일 run 천장
# ---------------------------------------------------------------------------

SYSTEM_TENANT_DAILY_RUN_CEILING = 2_000
"""테넌트 정책 `max_runs_per_day` 가 0(미설정)일 때 적용하는 하루 run 수 천장.

0 을 '무제한'으로 읽으면 스스로를 다시 예약하는 고리가 하루에 무한히 run 을 만든다.
한국 날짜 기준이다. 매장 10곳이 아침 점검, 메시지, 후속 확인, 회차를 모두 쓰는
정상 사용량(하루 수백 건)의 몇 배이고, 5분 간격 고리 하나(하루 288건)를 여러 개
겹쳐도 천장에 닿기 전에 후속 확인 횟수 상한이 먼저 걸린다.
정책이 0 보다 큰 값을 명시하면 그 값을 따른다. 이 천장은 정책이 비어 있을 때의 안전망이다.
"""


def effective_daily_run_cap(policy_cap: int) -> int:
    """정책 값이 있으면 그 값, 비어 있으면(0) 시스템 천장."""
    if type(policy_cap) is not int or policy_cap < 0:
        raise InvalidValue("tenant max_runs_per_day must be a non-negative integer")
    return policy_cap if policy_cap > 0 else SYSTEM_TENANT_DAILY_RUN_CEILING


# ---------------------------------------------------------------------------
# 후속 확인 고리
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FollowupLoopLimits:
    identical_runs: int = 3
    """서명 순서열이 같은 후속 run 이 이 횟수만큼 이어지면 고리다(현재 run 포함)."""
    window: timedelta = timedelta(hours=24)
    """같은 순서열 판정과 횟수 판정이 보는 기간."""
    max_checks_per_window: int = 48
    """한 Case 에서 이 기간에 실행된 `schedule_check` 가 이 값 이상이면 다음 예약을 막는다."""

    def __post_init__(self) -> None:
        if type(self.identical_runs) is not int or self.identical_runs < 2:
            raise InvalidValue("identical_runs must be an integer of at least 2")
        if not isinstance(self.window, timedelta) or self.window <= timedelta(0):
            raise InvalidValue("window must be a positive duration")
        if type(self.max_checks_per_window) is not int or self.max_checks_per_window < 1:
            raise InvalidValue("max_checks_per_window must be a positive integer")


FOLLOWUP_LOOP_LIMITS = FollowupLoopLimits()


@dataclass(frozen=True, slots=True)
class FollowupRun:
    """한 Case 의 후속 run 하나가 한 행동의 요약. 서명은 서버가 만든 해시이며 본문이 아니다."""

    run_id: str
    started_at: datetime
    fingerprint: tuple[str, ...]
    """이 run 이 고른 행동의 서명 해시를 고른 순서대로 늘어놓은 것."""
    scheduled: bool
    """이 run 이 다음 확인을 예약했는가(고리를 이었는가)."""


REPEATED_FOLLOWUP = "repeated_followup"
FOLLOWUP_RATE = "followup_rate"


def assess_followup_chain(
    previous: Sequence[FollowupRun],
    current: FollowupRun,
    *,
    scheduled_checks_in_window: int,
    now: datetime,
    limits: FollowupLoopLimits = FOLLOWUP_LOOP_LIMITS,
) -> str | None:
    """현재 run 이 다음 확인을 예약하려 할 때 고리인지 판정한다. 고리가 아니면 None.

    `previous` 는 같은 Case 의 다른 run 들이다(순서 무관).
    `scheduled_checks_in_window` 는 이 기간에 이미 실행된 `schedule_check` 수이며
    현재 호출은 세지 않는다.
    """
    if now.tzinfo is None or now.utcoffset() is None:
        raise InvalidValue("followup loop assessment needs a timezone-aware clock")
    if current.fingerprint:
        chain = sorted(
            (
                run
                for run in previous
                if run.run_id != current.run_id
                and run.scheduled
                and now - limits.window <= run.started_at <= now
            ),
            key=lambda run: run.started_at,
            reverse=True,
        )[: limits.identical_runs - 1]
        if len(chain) == limits.identical_runs - 1 and all(
            run.fingerprint == current.fingerprint for run in chain
        ):
            return REPEATED_FOLLOWUP
    if scheduled_checks_in_window >= limits.max_checks_per_window:
        return FOLLOWUP_RATE
    return None


# ---------------------------------------------------------------------------
# 인계 영수증에서 한도 이유를 읽는다
# ---------------------------------------------------------------------------

_HANDOVER_CALL_PREFIXES: Mapping[str, str] = MappingProxyType(
    {
        "repeated-action:": "repeated_action",
        "repeated-followup:": REPEATED_FOLLOWUP,
        "followup-rate:": FOLLOWUP_RATE,
    }
)
_FRAMEWORK_LIMIT_PREFIX = "framework-limit:"
FRAMEWORK_LIMIT_KINDS = frozenset(
    {"model_calls", "repeated_tool_calls", "no_progress_turns", "subagent_calls"}
)
"""run 안의 한도(미들웨어)에 닿아 사람에게 넘기는 종류. `limit_kind` 와 같다."""


def followup_loop_call_id(reason: str, digest: str) -> str:
    """후속 확인 고리 인계 영수증의 도구 호출 id. 이유를 접두사로 담는다."""
    prefix = {value: key for key, value in _HANDOVER_CALL_PREFIXES.items()}.get(reason)
    if prefix is None or reason == "repeated_action":
        raise InvalidValue("not a followup loop reason")
    return f"{prefix}{digest}"


def loop_guard_reason(tool_call_id: str) -> str | None:
    """인계 영수증의 도구 호출 id 가 한도 때문에 사람에게 넘긴 것이면 그 이유, 아니면 None."""
    for prefix, reason in _HANDOVER_CALL_PREFIXES.items():
        if tool_call_id.startswith(prefix):
            return reason
    if tool_call_id.startswith(_FRAMEWORK_LIMIT_PREFIX):
        kind = tool_call_id.removeprefix(_FRAMEWORK_LIMIT_PREFIX)
        return kind if kind in FRAMEWORK_LIMIT_KINDS else None
    return None


#: 이유 -> trace 종료 사유 어휘(`TerminationReason`).
#: 모델 호출·횟수 한도는 예산이고, 같은 것의 반복은 정체다.
LOOP_GUARD_TERMINATION: Mapping[str, str] = MappingProxyType(
    {
        "model_calls": "budget_exhausted",
        "subagent_calls": "budget_exhausted",
        FOLLOWUP_RATE: "budget_exhausted",
        "repeated_tool_calls": "stalled",
        "repeated_action": "stalled",
        REPEATED_FOLLOWUP: "stalled",
        "no_progress_turns": "no_progress",
    }
)
