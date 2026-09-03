"""온보딩 외부 경계 계약 — 지도 검색 · 결제 PG (PLAN_47 1.3 · PLAN_48 [D1]·[D3]).

[D10] 으로 `IdentityVerificationPort`(PASS) · `BusinessRegistryPort`(국세청) · `OcrPort`
셋이 **소멸했다.** 진위확인을 하지 않으므로 확인할 대상이 없다. 남은 외부 경계는 둘뿐이다.

## 🔒 결제 포트가 특별한 이유

결제가 **D-day 단일 관문**이다(D1). 즉 PG 장애 = 신규 가입 중단이다(`01` R-E). 그래서
이 포트는 성공/실패를 boolean 으로 뭉개지 않는다 — *"카드가 거절됐다"* 와 *"PG 에 못
닿았다"* 는 **다른 사건**이다. 앞은 사용자가 카드를 바꿔야 하고, 뒤는 사용자가 할 수 있는
일이 없다. 둘을 같은 화면으로 처리하면 장애 중에 점주에게 "카드를 확인하세요"를 띄운다.

## 🔒 지도 포트가 후보를 **여럿** 돌려주는 이유

한 건만 돌려주면 그게 곧 확정이 된다. [D3]·`24` §4 는 *"확정 전이는 사용자 액션으로만
발생"* 하도록 정했다 — 서버는 후보를 제시할 뿐 고르지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class MapCandidate:
    """지도 검색 후보 하나. `map_place_ref` 가 확정 시 `stores` 에 적히는 값이다."""

    place_ref: str
    name: str
    address: str
    latitude: float | None = None
    longitude: float | None = None


@runtime_checkable
class MapSearchPort(Protocol):
    """자기신고 주소 → 지도 후보 (`24` §5: Ready 직후 서버가 1회 자동 실행).

    🔒 **고르지 않는다.** 후보를 돌려줄 뿐이고 선택은 사용자 액션이다 [D3].
    0건이어도 오류가 아니다 — 신축·미등록 상가가 실제로 있다. 그때 사용자는 지도
    오버레이에서 직접 찍는다.
    """

    def search(self, *, query: str, limit: int = 5) -> tuple[MapCandidate, ...]: ...


class PaymentOutcome(StrEnum):
    """결제 시도 결과. 🔒 boolean 으로 뭉개면 장애와 거절이 같은 화면이 된다."""

    SUCCEEDED = "SUCCEEDED"
    DECLINED = "DECLINED"
    """카드가 거절됐다 — **사용자가** 카드를 바꾸면 된다."""
    UNAVAILABLE = "UNAVAILABLE"
    """PG 에 닿지 못했다 — 사용자가 할 수 있는 일이 없다. 재시도는 우리 몫이다."""


@dataclass(frozen=True)
class PaymentRegistration:
    """결제수단 등록 결과.

    🔒 `customer_ref` 는 **PG 토큰**이다. 카드 원문은 서버에 오지 않는다(`0074` 주석).
    """

    outcome: PaymentOutcome
    customer_ref: str | None = None
    decline_reason: str | None = None

    @property
    def opens_the_gate(self) -> bool:
        """이 결과로 `PAYMENT_ACTIVE` 로 갈 수 있는가.

        🔒 성공이면서 토큰이 없으면 **열지 않는다.** 토큰 없이 활성화하면 다음 청구가
        불가능한 구독이 서고, 그건 무료 계정을 유료로 표시하는 것과 같다.
        """
        return self.outcome is PaymentOutcome.SUCCEEDED and bool(self.customer_ref)


@dataclass(frozen=True)
class PaymentSetup:
    """결제창을 열기 **전에** 클라이언트가 알아야 하는 것 (토스 연동 2026-09-04).

    국내 PG 의 빌링키 발급은 두 단계다 — 클라이언트가 결제창에서 `customer_key` 로 일회용
    인증값을 받고, 서버가 **같은** `customer_key` 로 그 인증값을 빌링키로 바꾼다. 둘이 다르면
    발급이 거절된다.

    🔒 그래서 `customer_key` 는 **서버가 파생**하고 클라이언트는 받아서 쓴다. 클라이언트가
    값을 고르게 두면 남의 테넌트 이름으로 등록하는 길이 생긴다. 비밀은 아니다 — 테넌트를
    아는 사람은 계산할 수 있고, 진짜 인가는 벤더 API 키가 한다.

    `vendor` 는 화면이 어느 결제창 SDK 를 열지 고르는 데 쓴다(`toss` · dev 의 `mock`).
    """

    vendor: str
    customer_key: str


@runtime_checkable
class PaymentGatewayPort(Protocol):
    """D-day 관문 [D1]. 모의 어댑터로 M1 을 완성하고 벤더 전환은 설정 교체로 흡수한다.

    요금·플랜 **수치**는 이 계약에 없다 — B1(사람) 소관이다. `plan_ref` 로 참조만 한다.
    """

    def setup(self, *, tenant_id: str) -> PaymentSetup:
        """결제창을 열기 전에 클라이언트에게 줄 것 — 벤더 이름과 서버가 파생한 customer key.

        🔒 읽기 전용이고 벤더를 부르지 않는다. 결제창을 여는 것은 클라이언트이고, 여기서
        벤더 호출이 일어나면 "열어 보기만 한" 사용자가 벤더 한도를 쓴다.
        """
        ...

    def register(
        self, *, tenant_id: str, payment_method_token: str, plan_ref: str
    ) -> PaymentRegistration: ...

    def register_method(self, *, tenant_id: str, payment_method_token: str) -> PaymentRegistration:
        """결제수단만 등록·교체한다 — **구독을 만들지 않는다** (`23` §2.5).

        🔒 `register` 에 빈 `plan_ref` 를 넘겨 대신 쓰지 않는다. 그건 "플랜 없음"이 아니라
        **누락된 필드**이고, 실제로 모의 PG 가 그것을 거절로 판정한다. 없는 값을 지어내
        기존 연산에 밀어 넣는 대신 계약을 넓힌다.

        카드 교체는 서비스 중단이 아니다 — 구독 상태는 호출자가 그대로 유지한다.
        """
        ...

    def cancel(self, *, tenant_id: str, customer_ref: str) -> bool: ...


@runtime_checkable
class AuthDirectoryPort(Protocol):
    """인증 디렉터리에 "이 사용자는 이 테넌트 소속"을 적는다 (`23` [L3] · PLAN_49 M1.1).

    ## 🔒 왜 포트인가

    지금 이것을 구현하는 것은 Supabase Admin API 다. 그런데 이 레포는 **Supabase 를 걷어낼
    계획**을 이미 갖고 있고(PLAN_49 §0.6), 그때 갈아끼울 자리가 어댑터 하나여야 한다.
    프로비저닝 use case 안에서 Supabase 를 직접 부르면 제품 상태머신이 벤더에 붙는다 —
    이건 정확히 PLAN_49 §0.7 이 선택지 B·C 를 버린 이유다.

    ## 🔒 왜 "실패했는지"를 boolean 이 아니라 예외로 알리나

    이 쓰기가 실패하면 **테넌트는 만들어졌는데 토큰은 영원히 그 테넌트를 모른다.**
    조용히 성공으로 넘기면 사용자는 가입에 성공한 것처럼 보이는 계정으로 401 만 맞는다.
    구현체는 실패 시 예외를 올리고, 호출자가 트랜잭션을 되돌린다.

    ## 🔒 왜 `store_id` 가 계약에 있나 (2026-08-17 확장 · F0)

    직원·매니저는 **매장 범위**로 소속된다. 그 사실이 토큰에 실리지 않으면
    `schedules._self_access` 의 `identity.store_id != store_id` 검사에서 전원이 막힌다 —
    DB 에는 옳은 멤버십이 있는데 토큰만 모르는 상태이고, 화면에는 403 으로만 보인다.

    🔒 **`None` 은 "매장 없음"이지 "아무 매장이나"가 아니다.** 가입 경로(owner)는 아직
    매장이 없어 `None` 을 넘기고, 그 계정은 `TENANT_WIDE_ROLES_DEFAULT` 로 전 매장을 본다.
    두 경로가 같은 필드를 반대 의미로 쓰지 않도록 **역할이 그 해석을 정한다** — 구현체는
    받은 값을 그대로 적고 판정하지 않는다.

    ## 🔴 `subject` 이지 `actor_id` 가 아니다 (PLAN_63 Phase B · 2026-09-04)

    이 계약이 필요로 하는 식별자는 **공급자의 계정 id** 다. 종전 인자 이름은 `actor_id`
    였고 호출자는 `users.id` 를 넘겼는데, 그것이 통한 이유는 Supabase 사용자 id 가 UUID
    라서 두 값이 **우연히 같았기** 때문이다. Identity Platform 의 `localId` 는 UUID 가
    아니고 `users.id` 는 `uuid` 열이라 둘이 갈라진다 — 한 필드가 두 질문에 답하고 있던
    자리다([[one-field-two-questions]]).

    ⚠️ **D63-02 의 forward_constraint 가 예고한 지점이다.** *"포트 시그니처를 바꾸고
    싶어지면 그것은 포트가 Supabase 에 맞춰져 있었다는 신호"* — 그래서 멈추고 포트를 다시
    봤고, 이름을 실제로 필요한 것(`subject`)으로 고쳤다.
    """

    def assign_tenant(
        self, *, subject: str, tenant_id: str, role: str, store_id: str | None = None
    ) -> None: ...
