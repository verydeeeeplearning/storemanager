"""선언 저장소 포트 (PLAN_61 Phase 1).

`WorkPlan` 을 층위(브랜드 / 매장)별로 찾는다. 상속·오버라이드 **판단은 use case 의 일**이고
이 포트는 *"그 층위에 선언이 있는가"* 만 답한다 — 저장소가 정책을 알면 저장소를 바꿀 때
정책이 함께 바뀐다.

🔒 entities 는 `TYPE_CHECKING` 안에서만 import 한다(레포 관례 — `assistant.py`·`state_runtime.py`).
런타임 import 로 두면 `ports` ↔ `entities` 순환이 생기는데, 그 순환은 테스트가 entities 를
먼저 import 하면 **재현되지 않아** 초록으로 지나간다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from datetime import datetime

    from src.domain.entities.grounding import Grounding
    from src.domain.entities.work_plan import WorkPlan
    from src.domain.services.confirmation_cards import CardCandidate
    from src.domain.services.grounding_scope import AdmittedGrounds
    from src.domain.services.revision_impact import ItemGrounding, StandardRevisionReview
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


@runtime_checkable
class WorkPlanWriterPort(Protocol):
    """선언과 그 근거를 **함께** 심는다 (PLAN_61 Phase 6.9).

    🔴 **읽는 포트와 갈라 둔 이유.** `WorkPlanRepositoryPort` 는 *"그 층위에 선언이 있는가"*
    만 답한다. 거기에 쓰기를 얹으면 읽기만 필요한 소비자가 쓰기 권한을 함께 얻고, 그
    권한은 아무도 안 쓰는 동안 조용히 넓은 채로 남는다.

    🔒 **선언과 근거는 한 트랜잭션이다.** 갈라 쓰면 선언은 있는데 근거가 없는 상태가
    생기고, 그러면 그 항목은 M0 라 판정에 못 쓰인다 — 화면에는 보이는데 아무 말도 안 하는
    항목이 된다. 그 증상은 *"에이전트가 조용하다"* 로 보여 원인과 닮지 않는다
    ([[zero-firings-looks-like-idle]]).
    """

    def plant(
        self, plan: WorkPlan, *, preserve_initial_effective_from: bool = False
    ) -> tuple[str, ...]:
        """같은 내용·시각이면 수렴하고 그 선언의 `item_id`를 반환한다.

        최초 매장 업종 기본값을 재시도할 때만 `preserve_initial_effective_from=True`로
        이미 저장된 효력시각을 유지한다. 내용 변경은 이 경우에도 거절한다.
        """
        ...


@dataclass(frozen=True, slots=True)
class WorkItemRef:
    """선언 한 항목을 가리키는 키 (PLAN_61 Phase 6.3).

    🔒 **버전을 포함한다.** 근거는 `(tenant, template, version, item)` 에 FK 로 붙으므로
    버전을 빼면 어느 판의 항목인지 정할 수 없다 — 그리고 그 실패는 INSERT 시점의
    외래키 위반이라 원인과 안 닮는다.
    """

    template_id: str
    template_version: int
    item_id: str


@runtime_checkable
class ObservationSeriesPort(Protocol):
    """이 매장이 **실제로 한 것**의 수치 계열 (PLAN_61 Phase 6.3).

    🔴 지금 계열은 하나뿐이다 — `operation_item_evidence` 에 값 컬럼이 없어(2026-08-31
    실측) 온도 같은 값 계열은 넣을 자리가 없다. 그래서 첫 `OBSERVED` 는 값이 아니라
    **시각**이다.

    🔒 표본이 없으면 **빈 사전**이지 예외가 아니다. 아직 아무도 점검을 안 한 것이 신규
    매장의 정상 상태다(M0).
    """

    def minutes_from_due(
        self, *, tenant_id: str, store_id: str, window_days: int, now: datetime
    ) -> Mapping[WorkItemRef, tuple[float, ...]]:
        """항목별 *기한 대비 분* 표본. 음수 = 기한 전."""
        ...


@runtime_checkable
class GroundingWriterPort(Protocol):
    """관측 근거를 남긴다 (PLAN_61 Phase 6.3).

    🔴 **`plant` 와 갈라 둔다.** 저것은 선언과 근거를 함께 심는 부트스트랩이고 이것은
    이미 있는 항목에 근거만 더한다. 한 메서드로 합치면 *"선언을 다시 쓰는가"* 가
    호출자마다 달라진다.

    🔒 **M1 까지만이다.** 이 포트를 타는 것은 사람 없이 도는 Job 이므로 `confirmed`(M2 =
    차단 권한)를 만들 수단을 주지 않는다 — 확인은 사람이 제품 표면에서 남긴다(6.11).
    """

    def record_observed(self, *, tenant_id: str, ref: WorkItemRef, grounding: Grounding) -> bool:
        """새 행을 썼으면 `True`. 🔒 같은 값이면 **안 쓰고** `False` — 표는 append-only 라
        매일 도는 Job 이 같은 값을 매일 남기면 어느 것이 지금 값인지 모르게 된다."""
        ...


@runtime_checkable
class StandardConfirmationPort(Protocol):
    """사람의 확인·철회를 남긴다 (PLAN_61 Phase 6.11).

    🔴 **`GroundingWriterPort` 와 갈라 둔 것이 설계다.** 저것은 사람 없이 도는 Job 이
    쥐는 포트라 M1(`observed`)까지만 만들 수 있다. 여기가 M2 를 만드는 유일한 문이고,
    M2 는 **차단 권한**이다 — 두 능력이 한 포트에 있으면 자동 경로가 그것을 쥔다.

    🔒 확인도 철회도 **사건**이다. `work_item_groundings` 가 append-only 라 철회를
    *"행을 지운다"* 로 할 수 없고, 지울 수 있게 열면 *"누가 언제 무엇을 되돌렸나"* 가
    사라진다 — 그것이 정확히 분쟁 자료다.
    """

    def record(
        self,
        *,
        tenant_id: str,
        store_id: str | None,
        ref: WorkItemRef,
        event: str,
        actor_id: str,
        actor_role: str,
        at: datetime,
        reason_ref: str | None = None,
    ) -> None:
        """`event` 는 `'confirm'` 또는 `'withdraw'`. 🔒 확인은 근거 행도 **함께** 남긴다."""
        ...


@runtime_checkable
class ConfirmationCandidatesPort(Protocol):
    """지금 물어볼 만한 항목 전부 — 카드 **한 장을 고르는 것은 도메인의 일**이다.

    🔒 정렬·쿨다운·이미 확인함을 어댑터가 정하면 그 규칙이 SQL 에 숨는다. 그러면
    *"왜 이 카드가 먼저 나왔나"* 를 테스트로 물을 수 없고, 화면이 늘 때마다 규칙이
    갈라진다([[confirmation-cards]] 의 `next_card` 가 정본이다).

    🔴 빈 튜플이 **정상 상태**다 — 전부 확인했거나 아직 아무것도 없다.
    """

    def pending(
        self, *, tenant_id: str, store_id: str, now: datetime
    ) -> tuple[CardCandidate, ...]: ...


@runtime_checkable
class DeclarationDistributionPort(Protocol):
    """본사 배포 한 건과 그 수신인·도달 (PLAN_61 Phase 7).

    🔴 **`WorkPlanWriterPort` 와 갈라 둔 것이 설계다.** 저것은 선언을 심고, 이것은
    *"누구에게 내렸고 언제 닿았나"* 를 남긴다. 한 포트로 묶으면 부트스트랩(사람 없이 도는
    프로비저너)이 **배포 이력을 쓸 권한**을 함께 얻고, 그 권한은 아무도 안 쓰는 동안
    조용히 넓은 채로 남는다.

    ⚠️ 대상 목록은 **상속을 거르지 않는다** — 수신인 명부이자 도달 증거다.
    """

    def known_targets(self, *, tenant_id: str, store_ids: Sequence[str]) -> tuple[str, ...]:
        """이 테넌트에 **실재하는** 수신인만 돌려준다.

        🔴 **`record` 전에 묻기 위한 것이다.** 대상 표의 FK 가 마지막 겹이지만, 거기서
        걸리면 그때는 이미 새 버전이 심긴 뒤다 — 배포는 실패했는데 **전 매장의 기준은
        바뀐 채로 남는다.** 게다가 FK 오류는 화면에서 권한 거부와 구별되지 않는다.
        """
        ...

    def record(
        self,
        *,
        tenant_id: str,
        distribution_id: str,
        template_id: str,
        template_version: int,
        effective_from: datetime,
        in_flight_policy: str,
        distributed_by: str,
        target_store_ids: Sequence[str],
    ) -> None:
        """배포 한 건 + 대상 행. 🔒 같은 `distribution_id` 로 두 번 불러도 행은 한 벌이다."""
        ...

    def mark_reached(
        self, *, tenant_id: str, distribution_id: str, store_id: str, at: datetime
    ) -> None:
        """이 매장에 닿았다. 🔴 *"보냈다"* 와 다른 사실이라 별도 호출이다."""
        ...


@runtime_checkable
class InFlightSessionPort(Protocol):
    """배포 시점에 **이미 열려 있던** 세션 (PLAN_61 Phase 7.2).

    🔴 **전환은 "고쳐 쓰기" 가 될 수 없다.** `operation_sessions` 는 `template_version`
    ·`template_sha256`·`template_snapshot` 을 트리거로 **동결**한다(`0062`) — 바꾸려 들면
    `42501` 이다. 그것이 옳다: 세션이 든 판이 실행 도중 바뀌면 사람이 보고 시작한 것과
    다른 것이 집행되고, 그 사실을 알 방법이 없다.

    🔒 그래서 `switch` 는 **취소**다. 옛 세션은 무효가 되고 다음 편성이 새 판으로
    연다. 행은 남으므로(취소는 삭제가 아니다) 모은 증빙도 남는다.
    """

    def cancel_open_sessions(
        self,
        *,
        tenant_id: str,
        template_id: str,
        from_version: int,
        reason_ref: str,
        at: datetime,
    ) -> tuple[str, ...]:
        """그 판으로 열린 세션을 취소한다. 반환 = 취소된 `session_id`."""
        ...


@runtime_checkable
class DocumentGroundingReaderPort(Protocol):
    """이 문서들을 **인용한** 선언 항목 (PLAN_61 Phase 7.3).

    ⚠️ 질문을 개정된 문서로 **좁혀서** 묻는다. 테넌트 전체 근거를 훑어 오면 개정
    한 건에 표 전체를 읽게 되고, 그 비용은 코퍼스가 자랄수록 조용히 커진다.
    """

    def spans_for_documents(
        self, *, tenant_id: str, doc_ids: Sequence[str]
    ) -> tuple[ItemGrounding, ...]:
        """`document` 근거만. 없으면 빈 튜플 — 🔒 정상 상태다."""
        ...


@runtime_checkable
class StandardRevisionReviewPort(Protocol):
    """문서 개정이 만든 재승인 대기 (PLAN_61 Phase 7.3).

    🥇 **지목하지 않는 쪽이 더 중요하다.** 같은 문서의 다른 쪽만 바뀌었는데 전 항목을
    올리면 아무도 안 본다 — 그때부터 이 표는 장식이다. 무엇을 올릴지 고르는 것은
    도메인(`revision_impact`)이고 이 포트는 담기만 한다.
    """

    def open_reviews(self, reviews: Sequence[StandardRevisionReview]) -> tuple[str, ...]:
        """대기를 연다. 반환 = 실제로 새로 열린 `review_id`(수렴하면 빈 튜플)."""
        ...
