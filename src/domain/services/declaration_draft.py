"""문서에서 뽑은 선언 **초안** (PLAN_61 Phase 8.2).

## 🥇 지어낸 기한은 틀린 기한보다 나쁘다

틀린 값은 사람이 보고 고친다. **지어낸 값은 사람이 검토를 건너뛰게 만든다** — 칸이 채워져
있으면 다 됐다고 읽히기 때문이다. 초안의 값어치는 채운 칸이 아니라 *"여기는 당신이 정해야
합니다"* 라고 말하는 **빈 칸**에 있다.

🔒 그래서 그 규율을 산문이 아니라 **생성자**에 둔다:

    값이 None   ⇔   `unextracted` 에 그 필드의 사유가 있다

양방향이다. 사유 없는 `None` 도, 값이 있는데 붙은 사유도 거부한다. 한쪽만 막으면 다른
쪽으로 조용한 구멍이 생긴다.

## 🔴 초안은 선언이 아니다

구멍이 남은 초안은 `to_work_plan()` 이 **거부**한다. 여기서 통과시키면 앞의 규율이 전부
장식이 된다 — 빈 칸이 기본값으로 조용히 바뀌어 심긴다.

## ⚠️ 심겨도 `provisional` 이다

문서에서 뽑았다는 것은 **사람이 확인했다는 뜻이 아니다.** M1 이라 차단 권한을 얻지
못하고, 화면은 *"임시"* 라고 말한다(6.13). M2 로 올리는 문은 확인 카드 하나뿐이다.

외부 무의존(Clean Arch).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, get_args

from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemDefinition,
)
from src.domain.entities.work_plan import WorkPlan
from src.domain.errors import InvalidValue
from src.domain.services.revision_impact import DocumentSpan

__all__ = [
    "DRAFT_SOURCE_PREFIX",
    "DeclarationDraft",
    "DraftProposal",
    "UnextractedField",
]

#: 🔒 `default_source` 는 *"이 값이 어디서 왔나"* 다. 추출기가 뽑은 것과 우리가 깔아 둔
#:    업종 기본값을 같은 문자열로 적으면, 나중에 *"누가 이 기준을 정했나"* 를 물을 수 없다.
DRAFT_SOURCE_PREFIX = "extracted:"

Severity = Literal["info", "warning", "critical"]
#: 🔴 **모델은 아무 문자열이나 돌려준다.** `OperationItemDefinition` 이 이 셋만 받으므로,
#:    여기서 안 막으면 *"매우 심각"* 같은 값이 **검토를 다 끝낸 뒤** 심는 순간에 터진다 —
#:    사람이 시간을 다 쓴 뒤에 오는 실패다. 목록은 엔티티의 `Literal` 에서 파생시킨다
#:    (손으로 적으면 두 목록이 갈리고 둘 다 맞아 보인다).
SEVERITIES: frozenset[str] = frozenset(get_args(Severity))

#: 초안이 채우려 시도하는 칸. 🔒 여기 없는 이름으로 사유를 달면 거부한다 — 오타 하나가
#: *"못 뽑았다고 표시했다"* 를 조용히 무효로 만든다.
DRAFTABLE_FIELDS = frozenset({"span", "due_offset_minutes", "severity_on_miss"})


@dataclass(frozen=True, slots=True)
class UnextractedField:
    """*"이 칸은 문서에서 못 찾았다"* 한 줄."""

    field: str
    reason: str

    def __post_init__(self) -> None:
        if self.field not in DRAFTABLE_FIELDS:
            raise InvalidValue(
                f"초안이 채우는 칸이 아니다: {self.field!r} (가능: {sorted(DRAFTABLE_FIELDS)})"
            )
        if not self.reason.strip():
            # 🔴 사유 없는 표시는 표시가 아니다 — 사람이 그 칸을 어떻게 채워야 할지 모른다.
            raise InvalidValue("못 뽑은 칸에는 사유가 있어야 한다")


@dataclass(frozen=True, slots=True)
class DraftProposal:
    """모델이 돌려준 항목 하나 — **아직 검증 전이다.**

    🔴 이 타입이 `OperationItemDefinition` 과 분리돼 있는 것이 요점이다. 모델 출력이 곧
    선언 항목이 되면 범위 검사를 건너뛸 자리가 생긴다(Phase 5 의 `JudgeDecision` 과 같은
    구조다 — 거기서도 모델 출력과 결과가 다른 타입이다).
    """

    item_id: str
    label: str
    span: DocumentSpan | None
    due_offset_minutes: int | None
    severity_on_miss: Severity | None
    unextracted: tuple[UnextractedField, ...] = ()

    def __post_init__(self) -> None:
        if not self.item_id.strip():
            raise InvalidValue("item_id 가 비었다")
        if not self.label.strip():
            raise InvalidValue("label 이 비었다")
        if self.severity_on_miss is not None and self.severity_on_miss not in SEVERITIES:
            raise InvalidValue(
                f"모르는 심각도 {self.severity_on_miss!r} — 못 뽑았으면 사유를 달아라 "
                f"(가능: {sorted(SEVERITIES)})"
            )
        named = {entry.field for entry in self.unextracted}
        if len(named) != len(self.unextracted):
            raise InvalidValue("같은 칸에 사유가 둘이다")
        for name in DRAFTABLE_FIELDS:
            missing = getattr(self, name) is None
            explained = name in named
            if missing and not explained:
                # 🔒 조용한 `None` 을 만들 수 없다. 화면에서 *"기한 없음"* 은 정상 설정과
                #    글자 하나 다르지 않다 — 사유가 그 둘을 가른다.
                raise InvalidValue(f"{name} 을 못 뽑았으면 사유를 달아야 한다")
            if not missing and explained:
                # 🔒 반대 방향. 둘 중 하나가 거짓말인데 화면은 값을 보여 준다.
                raise InvalidValue(f"{name} 은 값이 있는데 못 뽑았다고 적혀 있다")

    @property
    def is_complete(self) -> bool:
        return not self.unextracted


@dataclass(frozen=True, slots=True)
class DeclarationDraft:
    """검토 대기 중인 초안 한 벌."""

    tenant_id: str
    store_id: str | None
    operation_kind: str
    doc_id: str
    items: tuple[DraftProposal, ...]
    #: 🔴 문서 밖을 가리켜 **버린** 항목 수. 0 이 아니면 화면이 그것을 말해야 한다 —
    #:    조용히 버리면 *"문서에 그 항목이 없었다"* 와 구별되지 않는다.
    dropped: int = 0

    @property
    def needs_human(self) -> bool:
        """🔒 **언제나 참이다.** 초안은 정의상 검토를 기다린다.

        속성으로 두는 것은 화면이 그것을 읽게 하려는 것이다. 상수로 두면 화면이 잊는다.
        """
        return True

    @property
    def holes(self) -> tuple[tuple[str, str], ...]:
        """사람이 채워야 할 칸 전부 — `(item_id, field)`."""
        return tuple(
            (item.item_id, entry.field) for item in self.items for entry in item.unextracted
        )

    def to_work_plan(
        self,
        *,
        template_id: str,
        version: int,
        effective_from: datetime | None,
        created_by: str,
        timezone: str = "Asia/Seoul",
        calendar_rule: str = "daily",
    ) -> WorkPlan:
        """구멍이 없을 때만 선언이 된다.

        🔴 여기가 *"지어내지 않는다"* 를 끝까지 지키는 자리다. 통과시키면 앞의 규율이
        전부 장식이 된다 — 빈 칸이 기본값으로 조용히 바뀌어 심긴다.
        """
        if self.holes:
            raise InvalidValue(
                "아직 검토가 끝나지 않은 초안이다 — 사람이 채워야 할 칸: "
                + ", ".join(f"{item}.{field}" for item, field in self.holes)
            )
        if not self.items:
            raise InvalidValue("항목이 없는 초안은 선언이 될 수 없다")
        if effective_from is None:
            raise InvalidValue("발효 시각이 없다")
        return WorkPlan(
            template_id=template_id,
            tenant_id=self.tenant_id,
            store_id=self.store_id,
            operation_kind=self.operation_kind,
            version=version,
            effective_from=effective_from,
            timezone=timezone,
            calendar_rule=calendar_rule,
            items=tuple(self._item(proposal) for proposal in self.items),
            created_by=created_by,
        )

    def _item(self, proposal: DraftProposal) -> OperationItemDefinition:
        assert proposal.span is not None  # `holes` 검사가 이미 보장한다
        assert proposal.due_offset_minutes is not None
        assert proposal.severity_on_miss is not None
        return OperationItemDefinition(
            item_id=proposal.item_id,
            label=proposal.label,
            required_role="staff",
            due_offset_minutes=proposal.due_offset_minutes,
            severity_on_miss=proposal.severity_on_miss,
            evidence_rule=OperationEvidenceRule(
                allowed_kinds=(EvidenceKind.CHECK,), minimum_count=1
            ),
            privacy_class="internal",
            # ⚠️ **임시 기준으로 심는다.** 문서에서 뽑았다는 것은 사람이 확인했다는 뜻이
            #    아니다 — M1 이라 차단 권한이 없고 화면이 *"임시"* 라고 말한다(6.13).
            provisional=True,
            default_source=f"{DRAFT_SOURCE_PREFIX}{proposal.span.doc_id}#p{proposal.span.page_idx}",
        )


def admit_proposals(
    proposals: Iterable[DraftProposal],
    *,
    page_count: int,
    excerpt_hashes: Mapping[int, str],
) -> tuple[tuple[DraftProposal, ...], int]:
    """문서 안을 가리키는 것만 남긴다. 반환 = `(남긴 것, 버린 수)`.

    🔴 **판정과 다르게 항목 단위로 버린다.** `verify_groundings` 는 하나라도 섞이면 판정
    **전체**를 버리는데, 초안은 사람이 검토할 목록이라 한 줄 때문에 열 줄을 버리면 추출
    자체가 쓸모없어진다. 대신 **버렸다는 사실을 센다** — 조용히 버리면 *"문서에 그 항목이
    없었다"* 와 구별되지 않는다.

    🔒 쪽 번호만 보지 않는다. 해시가 다르면 그 문서의 **그 쪽이 아니다**(개정본을 옛 쪽
    번호로 가리키는 경우가 정확히 그 모양이다).
    """
    known = dict(excerpt_hashes)
    kept: list[DraftProposal] = []
    dropped = 0
    for proposal in proposals:
        span = proposal.span
        if span is None:
            # 근거를 못 찾았다고 **표시한** 항목은 남긴다 — 사람이 채울 칸이다.
            kept.append(proposal)
            continue
        if not (0 <= span.page_idx < page_count) or known.get(span.page_idx) != span.excerpt_hash:
            dropped += 1
            continue
        kept.append(proposal)
    return tuple(kept), dropped
