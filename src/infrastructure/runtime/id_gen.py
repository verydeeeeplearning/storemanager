"""`IdGen` 포트의 어댑터 (2026-09-05, ARCH-4).

## 🔴 왜 포트가 있는데 구현이 없었나

`IdGen` 은 `src/domain/interfaces/ports/state_runtime.py` 가 선언한 포트인데, 실측
2026-09-04 기준으로 `src/` 의 ports 밖에서도 `test/` 에서도 참조가 **0** 이었다. 즉 선언만
있고 구현도 소비자도 검증도 없었다. 그러는 동안 id 가 필요한 자리는 `uuid4()` 를 직접
불렀고, 그러면 그 자리는 **테스트에서 id 를 고정할 수 없다.**

`Clock` 과 같은 이유의 포트다. 이 레포는 시각 주입에 대해서는 센서까지 두고 있다
(`test/harness/test_clock_injection_hygiene.py`). id 는 같은 성질인데 주입 경로가 비어
있었다.

## 🔒 이 어댑터가 하는 일

`uuid4()` 를 문자열로 돌려주는 것 하나다. 값 자체는 전과 같고, 달라지는 것은 **그 값이
어디서 오는지를 호출자가 정할 수 있다**는 점이다.

⚠️ 결정론 id 가 필요하면 `IdGen` 을 만족하는 다른 구현을 주입한다. 여기에 시드나 순번
   모드를 더하지 않는다. 그런 모드는 운영 경로에도 존재하게 되고, 운영에서 id 가 겹치면
   그 충돌은 조용하다.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

if TYPE_CHECKING:
    from src.domain.interfaces.ports import IdGen


class UuidIdGen:
    """무작위 UUID4 를 문자열로 준다. `IdGen` 포트의 운영 구현."""

    def new(self) -> str:
        return str(uuid4())


if TYPE_CHECKING:

    def _uuid_id_gen_satisfies_the_port(generator: UuidIdGen) -> IdGen:
        """🔒 `UuidIdGen` 이 `IdGen` 포트를 **실제로** 만족하는지 mypy 가 본다.

        ⚠️ 이 함수는 실행되지 않는다. `TYPE_CHECKING` 아래이므로 런타임 비용이 0 이고,
           확인은 `uv run mypy` 가 한다. 포트나 구현의 시그니처가 갈라지면 여기서 죽는다.
        """
        return generator
