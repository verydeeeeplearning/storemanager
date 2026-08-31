"""업종 기본값 한 항목 (PLAN_61 Phase 6.8).

🔴 **이것이 Q4 의 답이다.** 소규모 자영업에는 명문 매뉴얼도 임계값도 없다. 기준이 0인
매장이 이 제품의 **기본 상태**이므로, 첫날은 우리가 깐 업종 기본값으로 시작한다.

🔒 **이 값의 근거는 언제나 `DEFAULT`(M1)다** — *"우리가 깔았지 사람이 고른 것이 아니다."*
그래서 `severity_on_miss='critical'` 인 항목이 있어도 사람이 확인(M2)하기 전에는
**경고까지**다(Q5). 그 강등은 `Maturity.can_block()` 이 소유한다.

⚠️ **임계 수치는 여기 없다**(`§3.2 D-3`). 위생·안전 숫자는 근거가 필요하다. 대신 *기록*을
요구하는 항목(냉장고 온도 적기)을 두어, 그 기록이 쌓이면 `OBSERVED` 근거가 자란다
(Phase 6.3) — 카탈로그가 스스로 다음 성숙도의 입력을 만든다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, cast

from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemDefinition,
)
from src.domain.errors import InvalidValue

#: 🔒 DB 가 실제로 받는 값(`0062` 의 CHECK). 여기서 먼저 막지 않으면 **첫 사용에서**
#:    거부되고, 그 증상은 카탈로그가 아니라 *"선언을 못 만든다"* 로 보인다.
SEVERITIES = frozenset({"info", "warning", "critical"})
EVIDENCE_KINDS = frozenset({"check", "photo", "text", "acknowledgment"})
PRIVACY_CLASSES = frozenset({"public", "internal", "personal", "restricted"})


@dataclass(frozen=True, slots=True)
class IndustryDefault:
    """업종 기본 점검 항목 하나. `operation_template_items` 한 행이 될 재료다."""

    industry: str
    operation_kind: str
    item_id: str
    label: str
    required_role: str
    due_offset_minutes: int
    severity_on_miss: str
    allowed_evidence_kinds: tuple[str, ...]
    minimum_evidence_count: int
    privacy_class: str

    def __post_init__(self) -> None:
        """🔒 **도메인이 안 보는 것만 본다.** 경계를 실측으로 그었다(2026-08-31):

            OperationItemDefinition 이 검사한다  →  item_id·label·required_role 길이 ·
                                                    due_offset · default_source
            검사하지 **않는다**                   →  severity_on_miss · privacy_class ·
                                                    evidence kind (전부 `Literal` 주석뿐이라
                                                    파이썬이 강제하지 않는다)

        ⚠️ 처음엔 여기 검사를 통째로 지워 도메인에 맡기려 했는데, 그러면 **DB 만 아는 값**
        (심각도·privacy)이 무검사로 통과한다. 그 결과는 첫 선언 생성에서 `CheckViolation`
        이고 증상은 *"선언을 못 만든다"* 라 원인과 안 닮는다.

        🥇 그리고 마지막에 `as_item()` 을 태워 **도메인의 검사도 여기서 돌게** 한다 —
        카탈로그가 잘못됐으면 **읽는 순간** 죽는 것이 옳다.
        """
        for name in ("industry", "operation_kind"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise InvalidValue(f"IndustryDefault.{name} 가 비었다")
        if self.severity_on_miss not in SEVERITIES:
            raise InvalidValue(f"알 수 없는 심각도: {self.severity_on_miss!r}")
        if self.privacy_class not in PRIVACY_CLASSES:
            raise InvalidValue(f"알 수 없는 privacy_class: {self.privacy_class!r}")
        if not 1 <= len(self.allowed_evidence_kinds) <= 4:
            raise InvalidValue("증빙 종류는 1~4개다")
        unknown = set(self.allowed_evidence_kinds) - EVIDENCE_KINDS
        if unknown:
            raise InvalidValue(f"알 수 없는 증빙 종류: {sorted(unknown)}")
        if not 0 <= self.minimum_evidence_count <= 20:
            raise InvalidValue(f"최소 증빙 수가 0~20 밖이다: {self.minimum_evidence_count}")
        # 🔴 DB 는 항목 기한을 ±1440 으로 조인다(`0062`). 도메인 상한(144일)은 `P3` 단계
        #    전개를 위해 넓힌 것이라, 카탈로그는 **좁은 쪽**을 지켜야 한다.
        if not -1440 <= self.due_offset_minutes <= 1440:
            raise InvalidValue(f"기한 오프셋이 ±1440 밖이다: {self.due_offset_minutes}")
        self.as_item()  # 도메인 생성자의 검사를 여기서 태운다

    @property
    def default_source(self) -> str:
        """`DEFAULT` 근거의 출처. 🔒 어디서 왔는지 모르는 기준은 **철회도 못 한다.**"""
        return f"industry:{self.industry}"

    def as_item(self) -> OperationItemDefinition:
        """도메인 항목으로 옮긴다. 🔴 **검증은 여기서 일어난다.**

        🔒 `provisional=True` 와 `default_source` 를 함께 싣는다 — 화면이 *"임시 기준"*
        이라고 말하는 근거이고(Q4), 근거 평면의 `default` 행이 가리키는 출처다.
        """
        return OperationItemDefinition(
            item_id=self.item_id,
            label=self.label,
            required_role=self.required_role,
            due_offset_minutes=self.due_offset_minutes,
            severity_on_miss=cast(Any, self.severity_on_miss),
            evidence_rule=OperationEvidenceRule(
                allowed_kinds=tuple(EvidenceKind(kind) for kind in self.allowed_evidence_kinds),
                minimum_count=self.minimum_evidence_count,
            ),
            privacy_class=cast(Any, self.privacy_class),
            provisional=True,
            default_source=self.default_source,
        )
