"""직원 동일인 판정 — 전화번호 해시 (PLAN_47 1.8 · PLAN_48 [D4]).

순수 도메인이다. I/O 없음 — stdlib 만 쓴다.

## 왜 필요한가

기존 `UNIQUE (tenant_id, staff_id)` 는 **사번 중복만** 막는다. 같은 사람을 다른 사번으로
두 번 등록하는 것은 못 막고, 그러면 근태 원장이 `staff_id` 로 갈라진다:

    같은 사람이 10h + 10h → 각각 15h 미달로 잡혀 **주휴수당이 빠진다**
    5인 미만 판정도 4명 + 4명으로 분리된다

즉 이건 편의 기능이 아니라 **급여 정확성** 문제다.

## 🔒 왜 pepper 를 요구하는가 (계획서보다 강한 요구)

계획서는 "원문 미저장"만 말한다. 그런데 한국 휴대폰 번호는 `010` + 8자리 = **경우의 수가
10^8** 이다. 평문 SHA-256 이면 전수 계산이 노트북에서 분 단위로 끝나므로, DB 를 읽은
사람이 **모든 해시를 원문으로 되돌린다.** 그러면 "원문을 저장하지 않았다"는 사실상
공허하다 — 되돌릴 수 있는 값은 저장한 것과 같다.

그래서 keyed hash(HMAC-SHA256)를 쓰고 **pepper 를 필수 인자로 받는다.** 기본값을 주지
않는 것이 핵심이다 — 기본값이 있으면 "설정을 깜빡함"이 조용히 **무보호 상태**가 된다.

## 무엇을 하지 않는가

**차단하지 않는다.** 같은 해시가 둘이면 질문거리이지 오류가 아니다 — 가족·부부가 한
번호를 쓰는 경우가 실제로 있다(D4·`0074` 인덱스가 NON-UNIQUE 인 이유). 판정은 사람이
한다. 이 모듈은 **후보를 만들 뿐**이다.
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass
from hashlib import sha256
from typing import Final

from src.domain.errors import InvalidValue

_MIN_PEPPER_LENGTH: Final = 16
"""🔒 짧은 pepper 는 pepper 가 아니다 — 그것까지 전수로 붙여볼 수 있다."""

_KOREAN_COUNTRY_CODE: Final = "82"

_MIN_DIGITS: Final = 9
_MAX_DIGITS: Final = 11
"""국내 전화번호 길이대. 벗어나면 번호가 아니라 오타·자리표시자로 본다."""


def normalize_phone(raw: str) -> str:
    """표기 차이를 흡수해 하나의 형태로 만든다.

    `010-1234-5678` · `010 1234 5678` · `+82 10-1234-5678` · `+821012345678` 은
    **같은 사람**이다. 정규화하지 않으면 같은 번호를 다르게 적은 것만으로 동일인 판정이
    빠지고, 그게 곧 주휴수당 누락이다.

    Raises:
        InvalidValue: 숫자가 아예 없거나 국내 번호 길이대를 벗어날 때.
            🔒 조용히 빈 문자열을 돌려주면 **오타 둘이 같은 해시**가 되어
            서로 남남인 두 사람이 동일인 후보로 붙는다.
    """
    digits = "".join(character for character in raw if character.isdigit())

    if raw.strip().startswith("+") and digits.startswith(_KOREAN_COUNTRY_CODE):
        # +82 10-… → 010-… (국가코드 뒤의 선행 0 은 생략된 표기다)
        digits = "0" + digits[len(_KOREAN_COUNTRY_CODE) :]

    if not digits:
        raise InvalidValue("phone number has no digits")
    if not _MIN_DIGITS <= len(digits) <= _MAX_DIGITS:
        raise InvalidValue(f"phone number has {len(digits)} digits, expected 9-11")
    return digits


def hash_phone(raw: str, *, pepper: str) -> str:
    """동일인 판정 전용 keyed hash. 🔒 원문은 어디에도 남기지 않는다.

    Args:
        raw: 입력된 전화번호(표기 자유).
        pepper: 서버 비밀. **기본값 없음** — 설정 누락이 조용히 무보호가 되면 안 된다.

    Raises:
        InvalidValue: pepper 가 비었거나 너무 짧을 때, 또는 번호가 정규화 불가일 때.
    """
    if len(pepper.strip()) < _MIN_PEPPER_LENGTH:
        raise InvalidValue(f"phone hash pepper must be at least {_MIN_PEPPER_LENGTH} characters")
    normalized = normalize_phone(raw)
    return hmac.new(pepper.encode("utf-8"), normalized.encode("utf-8"), sha256).hexdigest()


@dataclass(frozen=True)
class SamePersonCandidate:
    """같은 전화 해시를 공유하는 두 사번. **차단 근거가 아니라 질문거리다.**"""

    phone_hash: str
    staff_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        if len(self.staff_ids) < 2:
            raise InvalidValue("a same-person candidate needs at least two staff ids")


def same_person_candidates(
    staff_phone_hashes: dict[str, str],
) -> tuple[SamePersonCandidate, ...]:
    """사번→해시 표에서 **같은 사람일 수 있는** 묶음을 뽑는다.

    Args:
        staff_phone_hashes: `{staff_id: phone_hash}`. 해시가 없는 직원은 넣지 않는다
            (없음끼리 묶이면 전원이 동일인 후보가 된다).

    Returns:
        사번이 2개 이상인 묶음만. 사번 순으로 정렬해 **결정적**이다 — 순서가 흔들리면
        같은 상황에서 화면 문구가 매번 달라진다.
    """
    grouped: dict[str, list[str]] = {}
    for staff_id, phone_hash in staff_phone_hashes.items():
        if not phone_hash:
            continue
        grouped.setdefault(phone_hash, []).append(staff_id)

    return tuple(
        SamePersonCandidate(phone_hash=phone_hash, staff_ids=tuple(sorted(staff_ids)))
        for phone_hash, staff_ids in sorted(grouped.items())
        if len(staff_ids) >= 2
    )
