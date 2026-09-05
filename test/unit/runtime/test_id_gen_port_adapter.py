"""`IdGen` 포트에 어댑터가 생겼고, 그 어댑터를 통해 id 를 고정할 수 있다 (2026-09-05, ARCH-4).

## 🔴 무엇이 없었나

`IdGen` 은 선언만 있고 구현도 소비자도 검증도 없는 포트였다(실측 2026-09-04, 참조 0).
그러는 동안 `propose_write` 는 `uuid4()` 를 직접 불렀고, 그래서 그 함수가 만든
`PendingWrite.id` 를 테스트가 고정할 수 없었다. 승인 요청 식별자는 감사 추적이 따라가는
값이라 재현 가능해야 한다.

## 🔒 이 파일이 보는 것

두 가지다. 어댑터가 포트 모양대로 동작하는가, 그리고 **주입이 실제로 값을 바꾸는가**.
두 번째가 핵심이다. 주입 인자를 받기만 하고 쓰지 않아도 첫 번째는 통과한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from src.application.tools.propose import propose_write
from src.domain.entities.write import Diff, PendingWrite
from src.infrastructure.runtime.id_gen import UuidIdGen


@dataclass
class _RecordingGate:
    """`ApprovalGate` 자리. 무엇이 staging 으로 올라갔는지 그대로 붙든다."""

    staged: list[PendingWrite]

    def stage(self, pw: PendingWrite) -> str:
        self.staged.append(pw)
        return f"req:{pw.id}"

    def approve(self, req_id: str, approver: Any) -> Any:  # pragma: no cover - 이 파일 밖의 경로
        raise NotImplementedError

    def reject(
        self, req_id: str, approver: Any, reason: str
    ) -> None:  # pragma: no cover - 위와 같다
        raise NotImplementedError


@dataclass(frozen=True)
class _FixedIdGen:
    """`IdGen` 을 만족하는 결정론 구현. 주입이 실제로 쓰이는지 보려고 둔다."""

    value: str

    def new(self) -> str:
        return self.value


@dataclass(frozen=True)
class _Actor:
    id: str
    role: str


def _diff() -> Diff:
    """기존 승인 테스트(`test_approval_model.py`)와 같은 모양을 쓴다."""
    return {"field": "새 이름"}


def test_the_adapter_returns_a_distinct_uuid_each_time() -> None:
    """🔒 어댑터가 포트 모양대로 동작한다. 같은 값을 되풀이하면 승인 요청이 서로를 덮는다."""
    generator = UuidIdGen()
    values = {generator.new() for _ in range(50)}
    assert len(values) == 50, f"50번 불러 서로 다른 값이 {len(values)}개다. 충돌하는 id 를 준다"
    for value in values:
        assert str(UUID(value)) == value, f"UUID 문자열이 아니다: {value!r}"


def test_the_injected_generator_decides_the_pending_write_id() -> None:
    """🚨 **정본 RED**: 주입한 `IdGen` 이 실제로 `PendingWrite.id` 를 정해야 한다.

    🔴 인자를 받기만 하고 안에서 `uuid4()` 를 계속 부르면 위 어댑터 테스트는 통과하고
       이 테스트만 빨개진다. 그것이 이 두 번째 규칙이 따로 있는 이유다.
    """
    gate = _RecordingGate(staged=[])
    request_id = propose_write(
        actor=_Actor(id="agent-1", role="agent"),
        kind="menu",
        target="menu:1",
        diff=_diff(),
        gate=gate,
        ids=_FixedIdGen("fixed-id-0001"),
    )

    assert [pw.id for pw in gate.staged] == ["fixed-id-0001"], (
        f"주입한 생성기가 아니라 다른 값이 쓰였다: {[pw.id for pw in gate.staged]}. "
        "`propose_write` 안에서 여전히 `uuid4()` 를 부르고 있다."
    )
    assert request_id == "req:fixed-id-0001"


def test_omitting_the_generator_keeps_the_previous_behaviour() -> None:
    """🔒 음성 대조. 기본값이 깨지면 기존 호출자가 전부 죽는다.

    주입은 선택이고, 안 주면 예전처럼 무작위 UUID 가 나와야 한다.
    """
    gate = _RecordingGate(staged=[])
    for _ in range(2):
        propose_write(
            actor=_Actor(id="agent-1", role="agent"),
            kind="menu",
            target="menu:1",
            diff=_diff(),
            gate=gate,
        )

    ids = [pw.id for pw in gate.staged]
    assert len(set(ids)) == 2, f"주입 없이 부른 두 번이 같은 id 를 받았다: {ids}"
    for value in ids:
        assert str(UUID(value)) == value, f"기본 경로가 UUID 를 주지 않는다: {value!r}"
