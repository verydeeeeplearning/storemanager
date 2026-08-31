"""선언 저장소 포트 (PLAN_61 Phase 1).

`WorkPlan` 을 층위(브랜드 / 매장)별로 찾는다. 상속·오버라이드 **판단은 use case 의 일**이고
이 포트는 *"그 층위에 선언이 있는가"* 만 답한다 — 저장소가 정책을 알면 저장소를 바꿀 때
정책이 함께 바뀐다.

🔒 entities 는 `TYPE_CHECKING` 안에서만 import 한다(레포 관례 — `assistant.py`·`state_runtime.py`).
런타임 import 로 두면 `ports` ↔ `entities` 순환이 생기는데, 그 순환은 테스트가 entities 를
먼저 import 하면 **재현되지 않아** 초록으로 지나간다.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from datetime import datetime

    from src.domain.entities.work_plan import WorkPlan
    from src.domain.services.grounding_scope import AdmittedGrounds
    from src.domain.value_objects.industry_default import IndustryDefault


@runtime_checkable
class WorkPlanRepositoryPort(Protocol):
    """한 층위의 선언을 찾는다. 없으면 `None` — 🔒 빈 선언을 지어내지 않는다."""

    def find(
        self,
        *,
        tenant_id: str,
        store_id: str | None,
        operation_kind: str,
        at: datetime,
    ) -> WorkPlan | None:
        """`at` 시점에 발효 중인 선언. `store_id=None` 이면 브랜드 층위를 찾는다."""
        ...

    def find_pinned(self, *, tenant_id: str, declaration_ref: str) -> WorkPlan | None:
        """**핀으로** 찾는다 — `WorkflowBinding.declaration_ref` 가 가리키는 그 버전.

        🔴 `find` 와 다르다. `find` 는 *"지금 발효 중인 것"* 을 주므로 실행 중에 새 버전이
        들어오면 **run 이 따라 바뀐다.** 사람이 보고 승인한 것과 다른 것이 집행되고, 그
        사실을 알 방법이 없다. 진행 중 run 은 언제나 이쪽으로 읽는다.

        🔒 `tenant_id` 를 함께 받는다 — ref 에 uuid 가 있다고 남의 선언을 읽으면 안 된다.
        """
        ...


@runtime_checkable
class GroundingRepositoryPort(Protocol):
    """이 항목의 근거로 **쓸 수 있는 것 전부**를 준다 (PLAN_61 Phase 5.13).

    🔒 **서버가 만드는 집합이다.** 모델은 여기 있는 것만 근거로 댈 수 있고, 밖의 것을 대면
    `grounding_scope.verify_groundings` 가 판정 전체를 버린다 — 근거를 요구하면 모델은
    근거를 *만들기* 때문이다.

    🔴 비어 있는 것이 **정상 상태**다(M0). 기준이 하나도 없는 매장이 이 제품의 기본값이므로
    빈 집합을 예외로 다루면 다수 경로가 fail-closed 된다.
    """

    def admitted_for(
        self, *, tenant_id: str, declaration_ref: str, item_id: str
    ) -> AdmittedGrounds: ...


@runtime_checkable
class IndustryDefaultsPort(Protocol):
    """업종 기본값 카탈로그 (PLAN_61 Phase 6.8).

    🔒 **카탈로그는 데이터이지 코드가 아니다.** 도메인은 이 포트만 알고, 값이 어디에
    어떤 형식으로 있는지는 어댑터가 안다 — 값이 코드에 박히면 업종을 늘릴 때마다
    개발자가 필요해진다.

    🔴 **없는 업종은 빈 튜플이다 — 예외가 아니다.** 기준이 0인 것이 이 제품의 정상
    상태이므로(M0), 모르는 업종을 예외로 다루면 신규 매장 등록이 fail-closed 된다.
    """

    def supported_industries(self) -> tuple[str, ...]:
        """기본값이 있는 업종. 🔒 이것이 *"지원 업종"* 의 정본이다 — 다른 목록과
        합의시키지 않는다([[list-agreement-is-not-correctness]])."""
        ...

    def load(self, industry: str) -> tuple[IndustryDefault, ...]:
        """그 업종의 기본 항목 전부. 모르는 업종이면 **빈 튜플**."""
        ...
