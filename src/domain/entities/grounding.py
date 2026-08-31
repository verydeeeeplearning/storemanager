"""판정의 근거 — 네 종류, 각각이 성숙도를 만든다 (PLAN_61 Phase 5.11).

🔴 **왜 `Citation` 이 아니라 `Grounding` 인가.** 이 계획의 첫 판은 *"인용 없는 판정은 거부"*
였다. 그것은 **문서가 있는 고객**을 가정한 설계이고, 소규모 프랜차이즈·자영업에는 그 문서가
없다 — fail-closed 로 제품이 안 돈다. 반대로 고치기 전의 `judge()` 는 빈 선언에 무조건
`PASS` 였다. **둘 다 판단이 아니다.**

⇒ 근거를 넓힌다. 문서만 근거가 아니다:

    OBSERVED  이 매장 실측 분포     → M1   "평소와 다른데 맞나요"
    DEFAULT   업종 기본값(우리 것)  → M1   "임시 기준" (Q4)
    CONFIRMED 사람이 한 번 ✓       → M2   판정 · **차단 가능** (Q5)
    DOCUMENT  문서 span            → M3   판정 · 차단 가능

🔒 **근거 없는 판정은 여전히 거부된다.** 넓힌 것은 *무엇이 근거인가* 이지 *근거가 필요한가*
가 아니다. `JudgeResult` 생성자가 그것을 강제한다.

🔒 **성숙도는 파생값이다.** 근거에서 계산하고 손으로 못 올린다 — 쓰기 가능한 필드로 두면
언젠가 시드나 마이그레이션이 M2 를 박고, 그러면 **확인받지 않은 기준이 차단 권한을 갖는다.**

외부 무의존(Clean Arch).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from src.domain.errors import InvalidValue
from src.domain.value_objects.maturity import Maturity

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_CITATION_REF = re.compile(r"^([^#]+)#p(\d+)$")


class GroundingKind(StrEnum):
    """근거의 종류. 🔒 이 값이 성숙도를 정한다 — 성숙도는 따로 저장하지 않는다."""

    OBSERVED = "observed"
    DEFAULT = "default"
    CONFIRMED = "confirmed"
    DOCUMENT = "document"


_MATURITY_OF: dict[GroundingKind, Maturity] = {
    GroundingKind.OBSERVED: Maturity.M1,
    GroundingKind.DEFAULT: Maturity.M1,
    GroundingKind.CONFIRMED: Maturity.M2,
    GroundingKind.DOCUMENT: Maturity.M3,
}


@dataclass(frozen=True)
class Grounding:
    """판정의 근거 한 개.

    🔒 **종류마다 필수 필드가 다르고, 생성자가 그것을 강제한다.** 검증 함수로 두면 부르는
    것을 잊고, 잊으면 **빈 근거가 성숙도를 올린다** — 그것은 곧 차단 권한이다.
    """

    kind: GroundingKind
    # OBSERVED — 이 매장 실측 분포
    observed_lo: float | None = None
    observed_hi: float | None = None
    observed_n: int | None = None
    observed_window_days: int | None = None
    # DEFAULT — 업종 기본값 (우리가 깔았지 사람이 고른 것이 아니다)
    default_source: str | None = None
    # CONFIRMED — 사람이 한 번 ✓
    confirmed_by: str | None = None
    confirmed_at: datetime | None = None
    # DOCUMENT — 원문 span
    doc_id: str | None = None
    page_idx: int | None = None
    excerpt_hash: str | None = None

    def __post_init__(self) -> None:
        if self.kind is GroundingKind.OBSERVED:
            self._require_observed()
        elif self.kind is GroundingKind.DEFAULT:
            if not (self.default_source or "").strip():
                raise InvalidValue(
                    "DEFAULT 근거는 출처가 있어야 한다(예: 'industry:cafe') — "
                    "출처가 없으면 화면이 '임시 기준' 이라 말할 근거가 없다"
                )
        elif self.kind is GroundingKind.CONFIRMED:
            self._require_confirmed()
        else:
            self._require_document()

    def _require_observed(self) -> None:
        if self.observed_lo is None or self.observed_hi is None:
            raise InvalidValue("OBSERVED 근거는 범위(lo, hi)가 있어야 한다")
        if self.observed_lo > self.observed_hi:
            # 🥇 뒤집힌 범위는 조용히 **아무것도 안 맞는** 범위가 된다 — 판정이 언제나 '벗어남'.
            raise InvalidValue(f"OBSERVED 범위가 뒤집혔다: {self.observed_lo} > {self.observed_hi}")
        if self.observed_n is None or self.observed_n <= 0:
            raise InvalidValue(
                "OBSERVED 근거는 표본 수가 있어야 한다 — 표본 없는 분포는 지어낸 값이다"
            )
        if self.observed_window_days is None or self.observed_window_days <= 0:
            raise InvalidValue("OBSERVED 근거는 관측 창(일)이 있어야 한다")

    def _require_confirmed(self) -> None:
        if not (self.confirmed_by or "").strip():
            raise InvalidValue(
                "CONFIRMED 근거는 확인한 사람이 있어야 한다 — M2 는 차단 권한이라 익명 확인은 없다"
            )
        if self.confirmed_at is None:
            raise InvalidValue("CONFIRMED 근거는 확인 시각이 있어야 한다")
        if self.confirmed_at.tzinfo is None:
            # 🔴 naive 는 서버 UTC 로 읽혀 KST 00~09시에 하루가 밀린다. 그 결함은
            #    **낮에 확인하면 영원히 정상으로 보인다**([[timezone-boundary-defects]]).
            raise InvalidValue("confirmed_at 은 tz-aware 여야 한다")

    def _require_document(self) -> None:
        if not (self.doc_id or "").strip():
            raise InvalidValue("DOCUMENT 근거는 doc_id 가 있어야 한다")
        if "#" in (self.doc_id or ""):
            # 🔒 `doc_id#p{n}` 으로 접으므로 `#` 이 있으면 왕복이 **조용히 다른 쪽**을 준다.
            raise InvalidValue(f"doc_id 에 '#' 을 쓸 수 없다: {self.doc_id!r}")
        if self.page_idx is None or self.page_idx < 0:
            raise InvalidValue("DOCUMENT 근거는 쪽 번호가 있어야 한다")
        if not _SHA256.fullmatch(self.excerpt_hash or ""):
            raise InvalidValue(
                "DOCUMENT 근거는 sha256 발췌 해시가 있어야 한다 — "
                "아무 문자열이나 받으면 '해시가 있다' 가 비교할 수 없는 값이 된다"
            )

    @property
    def maturity(self) -> Maturity:
        """이 근거가 만드는 성숙도. 🔒 파생값 — 저장하지 않는다."""
        return _MATURITY_OF[self.kind]

    @property
    def citation_ref(self) -> str:
        """OKF 개념에 실을 형태 — `doc_id#p{page_idx}`.

        🔴 **Phase 0.3 의 발견 때문이다.** `AgeOKFAdapter` 의 개념 스키마는 **고정**이라
        `page_idx` 를 개념에 그냥 넣으면 `upsert` 도 `view` 도 성공하는데 **필드만 없다** —
        나중에 *"쪽을 모른다"* 로 나타난다. `citation_ref` 는 불투명 문자열이므로 거기에
        접어 넣는다. **인입 파이프라인을 안 건드린다.**
        """
        if self.kind is not GroundingKind.DOCUMENT:
            raise InvalidValue("citation_ref 는 DOCUMENT 근거에만 있다")
        return f"{self.doc_id}#p{self.page_idx}"

    @classmethod
    def from_citation_ref(cls, ref: str, *, excerpt_hash: str) -> Grounding:
        """`doc_id#p{page_idx}` 를 편다. 형식이 아니면 **거부** — 쪽을 0으로 가정하지 않는다."""
        match = _CITATION_REF.fullmatch(ref)
        if match is None:
            raise InvalidValue(f"citation_ref 형식이 아니다: {ref!r} (기대: 'doc_id#p<n>')")
        return cls(
            kind=GroundingKind.DOCUMENT,
            doc_id=match.group(1),
            page_idx=int(match.group(2)),
            excerpt_hash=excerpt_hash,
        )


def strongest_maturity(groundings: tuple[Grounding, ...]) -> Maturity:
    """근거들 중 **가장 강한 것**이 성숙도를 정한다.

    🔴 비면 `M0` — *"판정하지 않는다"* 이지 실패가 아니다. 관측만 기록하고 다음을 기다린다.
    """
    return max((g.maturity for g in groundings), default=Maturity.M0)
