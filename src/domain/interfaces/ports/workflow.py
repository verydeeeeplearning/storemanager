"""워크플로 결속 계약 (PLAN_61 Phase 4).

🔴 **왜 자기 모듈인가.** `RunContext`(`sense.py`)와 `RuntimeState`(`state_runtime.py`)가
둘 다 이 값을 든다. 그런데 `sense.py` 가 이미 `state_runtime.TenantScope` 를 import 하므로
`state_runtime` 이 `sense` 를 부르면 **순환**이다. 그 순환은 테스트가 어느 쪽을 먼저 import
하느냐에 따라 **재현되지 않아 초록으로 지나간다**([[import-order-decides-the-cycle]]).
그래서 의존이 0인 모듈로 따로 세운다 — 양쪽이 여기서 가져간다.

이 모듈은 **stdlib 만** import 한다. 다른 포트를 부르면 위 순환이 되돌아온다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_DECLARATION_REF = re.compile(
    r"^template:([0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})@([1-9]\d*)$"
)
"""`template:<uuid>@<version>` — 🔒 **버전이 필수다.** 아래 `WorkflowBinding` 참조."""


@dataclass(frozen=True)
class WorkflowBinding:
    """run 이 **어느 선언으로 무엇에 대해** 도는지. 시작 시점에 얼린다 (PLAN_61 Phase 4).

    🔴 **왜 버전을 함께 얼리는가.** 점주가 오늘 오후에 점검 항목을 하나 더하면, 오전에
    시작해 승인 대기 중인 run 이 **없던 항목으로 판정**된다. 사람은 자기가 보고 승인한 것과
    다른 것이 집행됐다는 사실을 알 방법이 없다. 그래서 `declaration_ref` 는
    `template:<uuid>@<version>` 이고 버전 없는 ref 는 **생성자가 거부**한다 — 허용하면
    핀이 있는 척만 한다.

    🔒 `identity`·`policy` 와 같은 규율이다: frozen, 실행 중 못 바꾼다.

    ⚠️ 핀을 **지키는 쪽**은 `WorkPlanRepositoryPort.find_pinned` 다. 핀만 있고 그것으로 찾는
    길이 없으면 이 필드는 아무도 읽지 않는 데이터다([[readers-without-a-writer]]).
    """

    pattern_id: str
    """`'P1'`(주기) · `'P2'`(기한) · `'P3'`(단계) … 워크플로 패턴."""
    declaration_ref: str
    """`template:<uuid>@<version>`. **버전 포함** — 위 참조."""
    subject_ref: str
    """`store:<uuid>` · `contract:<uuid>` … 이 run 이 **무엇에 대해** 도는가."""
    standard_refs: tuple[str, ...] = ()
    """이 run 이 근거로 삼은 기준들. **Phase 5** 가 채운다(지금은 언제나 비어 있다)."""

    def __post_init__(self) -> None:
        if not _DECLARATION_REF.fullmatch(self.declaration_ref):
            raise ValueError(
                "declaration_ref must be 'template:<uuid>@<version>' with version >= 1 "
                f"(got {self.declaration_ref!r})"
            )
        if not self.pattern_id.strip():
            raise ValueError("workflow binding needs a pattern_id")
        if not self.subject_ref.strip():
            raise ValueError("workflow binding needs a subject_ref")

    @property
    def template_id(self) -> str:
        """핀이 가리키는 선언의 id. 🔒 형식은 한 곳(`_DECLARATION_REF`)만 안다."""
        match = _DECLARATION_REF.fullmatch(self.declaration_ref)
        assert match is not None  # 생성자가 이미 검사했다
        return match.group(1)

    @property
    def declaration_version(self) -> int:
        """핀이 가리키는 **버전**. 실행 중 선언이 바뀌어도 이 값은 안 바뀐다."""
        match = _DECLARATION_REF.fullmatch(self.declaration_ref)
        assert match is not None
        return int(match.group(2))
