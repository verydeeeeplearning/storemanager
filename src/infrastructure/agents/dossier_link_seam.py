"""F06 케이스를 조사 job에 결속하는 **아웃터 런타임 전용** 어댑터 (PLAN_46 Phase 5.2).

**왜 제품 서비스를 재사용하지 않았나.** `GrantDossierService.link_dossier_job`은
"Outer-runtime hook; never exposed as a product route"라고 적혀 있지만, 실제 가드는
제품 사용자를 전제한다 — `_require_write`가 `owner`/`hq_admin`/`store_manager`를
요구하고, `_case_row`가 `_require_membership`으로 `tenant_memberships` 행을 확인한다.
tick은 `actor_role="platform_service_account"`라 **둘 다 통과하지 못한다**(실측
`run_factory.py:228`). 통과시키려면 역할을 빌리거나 가드 체인에 구멍을 내야 하는데,
전자는 Phase 7이 방금 걷어낸 거짓 권위 그 자체이고 후자는 제품 경로까지 약화시킨다.

**그래서 tick은 자기 권위로 쓴다** — `notifier_seam`이 알림을 outbox로 보내는 것과 같은
관례다(아웃터 런타임은 제품 API가 아니라 자기 저장소 어댑터를 쓴다).

🔒 **불변식은 여기서 다시 구현하지 않는다.** 0060 트리거가 이미 강제한다:

| 불변식 | 강제 지점 |
|---|---|
| 버전 CAS(`NEW.version = OLD.version + 1`) | `validate_grant_dossier_case_update` |
| 전이 합법성(`matched_candidate → dossier_researching`만) | 같은 트리거 |
| 연결된 MON-03 job 실재 | 같은 트리거 |
| job 재결속 금지(이미 연결된 건 불변) | 같은 트리거 |
| 테넌트 격리 | RLS `tenant_isolation` |
| 정체성 컬럼 불변 | 같은 트리거 |

즉 이 어댑터가 틀리면 **DB가 거절한다**. 응용 계층에서 같은 규칙을 한 벌 더 쓰면
두 벌이 어긋날 때 어느 쪽이 진짜인지 알 수 없어진다 — 도너 이식에서 배운 것과 같다.

여기서 확인하는 것은 트리거가 **말해주지 않는 것** 하나뿐이다: 대상 케이스가 실제로
존재하는가. 없으면 UPDATE가 0행이 되고, 조용한 0행은 "결속했다"로 오해된다.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from src.domain.errors import InvalidValue

_RESEARCHING = "dossier_researching"


@dataclass(frozen=True)
class PostgresDossierJobLink:
    """`LinkDossierJob` 자리 — `(case_id, job_id) -> None`.

    스코프는 호출 시점의 tick 스코프를 쓴다. `DossierResearchProducer`가 이미 리스를
    들고 있는 tick 안에서만 불리므로(0033 트리거가 그것을 요구한다), 여기 도달했다는
    것 자체가 리스 소유의 증거다.
    """

    conn_factory: Callable[[], Any]
    scope: Any
    clock: Callable[[], Any]

    def __call__(self, case_id: str, job_id: str) -> None:
        now = self.clock()
        with self.conn_factory() as conn, conn.transaction():
            self.scope.apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    # 🔑 상태·job 미결속 조건을 WHERE에 둔다. 트리거가 전이를 막아주긴
                    #    하지만, 여기서 거르면 **경합에서 진 쪽**이 예외가 아니라 0행으로
                    #    돌아온다 — 같은 케이스를 두 tick이 동시에 집었을 때 한쪽만 이긴다.
                    "UPDATE grant_dossier_cases "
                    "SET state=%s, deep_agent_job_id=%s, version=version+1, updated_at=%s "
                    "WHERE case_id=%s AND state='matched_candidate' "
                    "  AND deep_agent_job_id IS NULL",
                    (_RESEARCHING, job_id, now, case_id),
                )
                if cur.rowcount != 1:
                    # 조용한 0행은 "결속했다"로 오해된다. job은 이미 큐에 올라갔으므로
                    # 여기서 멈추지 않으면 케이스 없이 도는 조사가 생긴다.
                    raise InvalidValue(
                        f"dossier case {case_id} was not linkable "
                        "(이미 조사 중이거나, 조사 대상 상태가 아니거나, 사라졌다)"
                    )
