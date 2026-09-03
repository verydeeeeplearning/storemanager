"""본사 선언을 대상 매장에 **내린다** (PLAN_61 Phase 7.1/7.4/7.5).

## 🔴 `distribute_manual`(PLAN_03)의 승격판이다 — 대체가 아니다

저것은 `Manual` 의 버전을 올려 돌려주는 순수 함수이고 **아무것도 저장하지 않는다.**
이것은 선언을 심고 수신인·도달을 남긴다. 규율은 **승계**한다 —
`authorize_tool_for_role(role, "commit")` 이 그것이다. 새 규칙을 세우면 문이 둘로 갈리고,
갈린 날부터 어느 쪽이 진짜인지 코드만 봐서는 알 수 없다.

## 🔒 `commit` 위에 한 겹 더 — 브랜드 배포는 **테넌트 층위**다

`commit` 은 `store_mgr` 도 통과시킨다(`rbac.ADMIN_ROLES`). 그것은 옳다 — 점장은 자기
매장을 운영한다. 하지만 브랜드 선언은 **테넌트의 모든 매장**에 상속되므로, 점장이 그
문을 열면 남의 매장 기준을 바꾸는 것이 된다.

⚠️ **두 어휘가 있다.** 여기 `Role` 은 `platform`·`tenant`·`store_mgr` 이고, RLS 는
tenant 멤버십 역할(`owner`·`hq_admin`·`store_manager`)로 묻는다(`0105`). 이름이 다르지만
경계는 같다 — 어느 한쪽만 넓히면 다른 쪽이 조용히 막아 *"권한이 있는데 안 된다"* 가 된다.

## ⚠️ 순서가 곧 안전이다

    ① 권한        거절이 쓰기 뒤에 오면 그것은 거절이 아니다 — 절반이 남는다
    ② 수신인 확인  FK 는 마지막 겹이다. 거기서 걸리면 **새 버전은 이미 심긴 뒤**다
    ③ 심기        append-only — 고치는 것이 아니라 새 버전
    ④ 배포 기록    누구에게 내렸나 + 아직 안 닿았다(`reached_at IS NULL`)
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from src.application.rbac import authorize_tool_for_role
from src.domain.entities.work_plan import WorkPlan
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import (
    DeclarationDistributionPort,
    InFlightSessionPort,
    WorkPlanRepositoryPort,
    WorkPlanWriterPort,
)
from src.domain.value_objects.enums import Role, coerce_role

#: 🔒 배포 id 는 **값에서** 파생한다. 같은 배포를 두 번 눌러도 행이 하나여야 한다 —
#:    표가 `REVOKE UPDATE` 라 나중에 합칠 수단이 없다.
_DISTRIBUTION_NAMESPACE = uuid.UUID("6b1f0d3a-0000-4000-8000-0000000061d1")

#: 🔴 `commit` 을 통과한 role 중 **테넌트 층위**만. `store_mgr` 은 여기서 걸린다.
_TENANT_LEVEL: frozenset[Role] = frozenset({Role.PLATFORM, Role.TENANT})

_IN_FLIGHT_POLICIES = frozenset({"keep", "switch"})


@dataclass(frozen=True, slots=True)
class DistributionResult:
    """내려간 것 한 벌."""

    distribution_id: str
    new_version: int
    targets: tuple[str, ...]
    effective_from: datetime
    in_flight_policy: str
    #: 🔴 `switch` 가 무효로 만든 세션. `keep` 이면 언제나 빈 튜플이다 — 화면이
    #:    *"오늘 점검 N건이 다시 열립니다"* 를 말할 수 있어야 한다.
    cancelled_sessions: tuple[str, ...] = ()


def distribute_declaration(
    *,
    actor: Any,
    plan: WorkPlan,
    target_store_ids: list[str],
    effective_from: datetime,
    writer: WorkPlanWriterPort,
    repo: WorkPlanRepositoryPort,
    distributions: DeclarationDistributionPort,
    sessions: InFlightSessionPort,
    at: datetime,
    in_flight_policy: str = "keep",
) -> DistributionResult:
    """새 버전을 심고 수신인·도달을 남긴다.

    🥇 `in_flight_policy` 는 **코드가 정하지 않는다.** 위생 점검은 진행 중 run 을 그대로
    두는 것이 맞고 법령 변경은 즉시 전환이 맞다 — 둘 다 옳은 답이 있는 상황이라
    배포하는 사람이 고른다. 기본값은 `keep` 이다: 사람이 보고 승인한 것이 실행 중에
    바뀌지 않는 쪽이 더 안전한 실패다.
    """
    _authorize(actor)
    if in_flight_policy not in _IN_FLIGHT_POLICIES:
        raise InvalidValue(f"알 수 없는 진행중 정책 {in_flight_policy!r}")

    targets = tuple(dict.fromkeys(target_store_ids))
    _verify_targets(distributions, tenant_id=plan.tenant_id, targets=targets)

    # 🔒 발효는 **배포가 정한다** — `plan.effective_from` 이 아니다. 예약(미래 값)이
    #    그대로 심겨야 `find` 가 "아직" 을 말할 수 있다.
    new_version = plan.version + 1
    _refuse_a_ledger_that_would_lie(
        repo, plan=plan, new_version=new_version, effective_from=effective_from
    )
    next_plan = replace(plan, version=new_version, effective_from=effective_from)
    writer.plant(next_plan)

    distribution_id = _distribution_id(next_plan, effective_from, in_flight_policy, targets)
    distributions.record(
        tenant_id=plan.tenant_id,
        distribution_id=distribution_id,
        template_id=plan.template_id,
        template_version=new_version,
        effective_from=effective_from,
        in_flight_policy=in_flight_policy,
        distributed_by=str(getattr(actor, "actor_id", "") or "unknown"),
        target_store_ids=targets,
    )
    # 🔴 **배포 행을 남긴 뒤에 취소한다.** 순서가 반대면 세션을 무효로 만들고 배포가
    #    실패했을 때 *"무엇 때문에 취소됐는지"* 를 가리킬 행이 없다.
    cancelled: tuple[str, ...] = ()
    if in_flight_policy == "switch":
        cancelled = sessions.cancel_open_sessions(
            tenant_id=plan.tenant_id,
            template_id=plan.template_id,
            from_version=plan.version,
            reason_ref=f"distribution:{distribution_id}",
            at=at,
        )

    # ⚠️ `at` 은 도달 시각이 아니다 — 도달은 나중에 `mark_reached` 가 찍는다. 여기서
    #    함께 찍으면 *"보냈다"* 와 *"닿았다"* 가 한 사실이 되고 증거가 사라진다.
    return DistributionResult(
        distribution_id=distribution_id,
        new_version=new_version,
        targets=targets,
        effective_from=effective_from,
        in_flight_policy=in_flight_policy,
        cancelled_sessions=cancelled,
    )


def _refuse_a_ledger_that_would_lie(
    repo: WorkPlanRepositoryPort, *, plan: WorkPlan, new_version: int, effective_from: datetime
) -> None:
    """🔴 **원장이 일어나지 않은 날짜를 말하게 두지 않는다.**

    선언은 append-only 라 `plant` 가 같은 버전에서 아무것도 하지 않는다(수렴). 그래서 같은
    계획을 **다른 `effective_from`** 으로 다시 내리면 선언은 그대로인데 배포 원장에는 새
    날짜가 적힌 행이 하나 더 생긴다 — `0105` 가 *"여기 값은 그 사본이다"* 라고 적어 둔 관계가
    깨진다. 두 호출 다 성공하고 화면은 새 날짜를 보여 주므로 **어긋남이 조용하다.**

    ⚠️ 여기서 하는 일은 **거절**이지 재예약이 아니다. 예약을 옮기는 것이 제품 기능이어야
    하는지는 이 계획의 범위 밖이고, 지어내면 그것이 곧 정책이 된다.

    🔒 같은 날짜로 다시 부르는 것은 **통과시킨다** — 그것이 수렴이고, 재시도가 그것을 쓴다.
    """
    existing = repo.find_pinned(
        tenant_id=plan.tenant_id,
        declaration_ref=f"template:{plan.template_id}@{new_version}",
    )
    if existing is not None and existing.effective_from != effective_from:
        raise InvalidValue(
            f"버전 {new_version} 은 이미 {existing.effective_from.isoformat()} 발효로 "
            "배포됐다 — 발효일을 바꾸려면 새 버전을 내린다"
        )


def _authorize(actor: Any) -> None:
    authorize_tool_for_role(actor.role, "commit")
    resolved = coerce_role(actor.role)
    if resolved not in _TENANT_LEVEL:
        raise PermissionDenied(
            f"role {resolved.value}는 브랜드 선언을 배포할 수 없다 — "
            "배포는 테넌트의 모든 매장에 상속된다"
        )


def _verify_targets(
    distributions: DeclarationDistributionPort, *, tenant_id: str, targets: tuple[str, ...]
) -> None:
    if not targets:
        # 🔴 수신인 0명은 배포가 아니다. 조용히 통과시키면 *"내렸다"* 는 화면이 뜨는데
        #    아무도 못 받는다 — 그리고 그 상태가 정상적인 빈 목록과 똑같이 보인다.
        raise InvalidValue("배포 대상이 비어 있다")
    known = set(distributions.known_targets(tenant_id=tenant_id, store_ids=targets))
    missing = [store_id for store_id in targets if store_id not in known]
    if missing:
        raise InvalidValue(f"이 테넌트의 매장이 아닌 대상이 있다: {missing[0]}")


def _distribution_id(
    plan: WorkPlan, effective_from: datetime, in_flight_policy: str, targets: tuple[str, ...]
) -> str:
    # 🔒 대상은 **정렬해서** 센다. 목록 순서만 다른 같은 배포가 다른 id 를 받으면
    #    두 번 누른 것이 두 건으로 남는다.
    seed = (
        f"{plan.tenant_id}:{plan.template_id}:{plan.version}"
        f":{effective_from.isoformat()}:{in_flight_policy}:{','.join(sorted(targets))}"
    )
    return str(uuid.uuid5(_DISTRIBUTION_NAMESPACE, seed))
