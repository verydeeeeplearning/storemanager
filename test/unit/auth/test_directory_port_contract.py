"""`AuthDirectoryPort` 의 **공급자 교체를 견디는 계약** (PLAN_63 Phase B).

## 🔴 왜 두 어댑터를 한 시험에 물리는가

Supabase 와 Identity Platform 각각에 별도 시험 파일이 있고, 둘 다 초록이다. 그런데 그
구조는 **한쪽만 계약을 깨는 것을 잡지 못한다.** 두 파일이 같은 조항을 각자 적으므로, 한쪽
파일에서 조항이 사라져도 다른 쪽은 여전히 초록이기 때문이다
([[upsert-tests-half-the-code]]).

Phase B 의 요점이 바로 그 교체다. 그래서 **같은 시험을 두 어댑터에 물린다.** 조항이
한쪽에서만 성립하면 그 자리에서 빨개진다.

## 🔒 여기서 재는 것과 재지 않는 것

⚠️ 두 어댑터 모두 **HTTP 를 태우지 않는다.** 이 파일이 증명하는 것은 *"두 구현이 같은
계약을 지킨다"* 이지 *"벤더에 실제로 닿는다"* 가 아니다([[fakes-cannot-say-it-runs]]).
후자는 실토큰 확인이 답하며 PLAN_63 Phase B 품질 게이트에 따로 적혀 있다.

🔒 그래서 파일 위치가 `test/unit/` 이다. 이 레포에서 `test/integration/` 은 실제
Postgres 를 쓰는 시험을 뜻하므로, 대역만 쓰는 시험을 그쪽에 두면 이름이 거짓말을 한다
(PLAN_63 은 `test/integration/auth/` 로 적었다 — 그 지정에서 의도적으로 벗어난다).
"""

from __future__ import annotations

import inspect
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import pytest
from src.infrastructure.auth.directory_errors import AuthDirectoryUnavailable
from src.infrastructure.auth.identity_claims import CLAIM_NAMESPACE, ClaimContractError
from src.infrastructure.auth.identity_platform_directory import IdentityPlatformAuthDirectory
from src.infrastructure.auth.supabase_directory import SupabaseAuthDirectory

_TENANT = "11111111-1111-1111-1111-111111111111"
_STORE = "22222222-2222-2222-2222-222222222222"
_SUBJECT = "kR3nQ0pLm9XcVb2As5Df7Gh1Jk4Z"

#: 🔒 벤더 오류 본문에는 사용자 레코드가 통째로 담긴다. 그 조각이 우리 예외 메시지로
#: 새는지 보려고 심는 표지다.
_LEAK_MARKER = "leaked-account-record-probe"


@dataclass
class _Recorder:
    """어댑터가 벤더로 보낸 것을 붙잡는다."""

    status_code: int = 200
    payloads: list[dict[str, Any]] = field(default_factory=list)
    text: str = _LEAK_MARKER

    def response(self) -> Any:
        return self


@dataclass(frozen=True)
class _Adapter:
    """한 공급자의 어댑터와, 그 어댑터가 보낸 것을 읽는 방법."""

    name: str
    build: Callable[[_Recorder], Any]
    #: 보낸 payload 에서 매장 값을 꺼낸다. 두 공급자의 **모양이 다르므로** 조항을 공유하려면
    #: 이 번역이 필요하다. 여기서 모양 차이를 흡수하고, 조항은 하나로 유지한다.
    read_store_id: Callable[[dict[str, Any]], Any]
    read_subject: Callable[[dict[str, Any]], Any]


def _supabase(recorder: _Recorder) -> Any:
    def transport(*, url: str, json: dict[str, Any], headers: dict[str, str]) -> Any:
        recorder.payloads.append({"url": url, "body": json})
        return recorder.response()

    return SupabaseAuthDirectory(
        project_url="https://probe.supabase.co",
        service_role_key="probe-service-role-key-not-real",
        transport=transport,
    )


def _identity_platform(recorder: _Recorder) -> Any:
    class _Session:
        def post(self, url: str, json: dict[str, Any], timeout: float) -> Any:
            recorder.payloads.append({"url": url, "body": json})
            return recorder.response()

    return IdentityPlatformAuthDirectory(project_id="store-os-probe", session=_Session())


def _supabase_store(body: dict[str, Any]) -> Any:
    return body["app_metadata"]["store_id"]


def _identity_store(body: dict[str, Any]) -> Any:
    return json.loads(body["customAttributes"])[CLAIM_NAMESPACE]["store_id"]


ADAPTERS = (
    _Adapter(
        name="supabase",
        build=_supabase,
        read_store_id=_supabase_store,
        read_subject=lambda body: body["url"].rsplit("/", 1)[-1],
    ),
    _Adapter(
        name="identity-platform",
        build=_identity_platform,
        read_store_id=_identity_store,
        read_subject=lambda body: body["localId"],
    ),
)

_IDS = [adapter.name for adapter in ADAPTERS]


@pytest.fixture(params=ADAPTERS, ids=_IDS)
def adapter(request: pytest.FixtureRequest) -> _Adapter:
    return request.param  # type: ignore[no-any-return]


def test_the_contract_covers_more_than_one_provider() -> None:
    """🔒 양성 대조. 목록이 하나로 줄면 이 파일은 *"교체를 견딘다"* 를 증명하지 못하는데,
    이름은 그대로라 사람이 여전히 증명된다고 믿는다([[empty-table-hides-a-false-green]])."""
    assert len(ADAPTERS) >= 2, "공급자가 하나뿐이면 교체 계약을 잴 수 없다"


def test_every_adapter_takes_the_vendor_subject(adapter: _Adapter) -> None:
    """🔴 **인자 이름이 계약이다.**

    D63-02 가 `actor_id` 를 `subject` 로 바꿨다. 파생(`uuid5`)은 역방향이 없으므로, 벤더에
    쓰려면 벤더의 계정 id 가 호출 지점까지 흘러와야 한다. 한 어댑터만 옛 이름으로 남으면
    조립에서 `TypeError` 가 나는데, 그것은 **가입 트랜잭션 안에서** 나므로 사용자에게는
    "가입 실패" 로만 보인다.
    """
    signature = inspect.signature(adapter.build(_Recorder()).assign_tenant)
    assert "subject" in signature.parameters, f"{adapter.name} 이 `subject` 를 받지 않는다"
    assert "actor_id" not in signature.parameters, (
        f"{adapter.name} 이 아직 `actor_id` 를 받는다 — 파생된 UUID 로는 벤더를 못 찾는다"
    )


def test_a_membership_write_reaches_the_vendor(adapter: _Adapter) -> None:
    recorder = _Recorder()
    adapter.build(recorder).assign_tenant(
        subject=_SUBJECT, tenant_id=_TENANT, role="owner", store_id=_STORE
    )
    assert len(recorder.payloads) == 1, f"{adapter.name} 이 벤더로 보내지 않았다"
    sent = recorder.payloads[0]
    assert adapter.read_subject({**sent["body"], "url": sent["url"]}) == _SUBJECT
    assert adapter.read_store_id(sent["body"]) == _STORE


def test_an_absent_store_is_written_as_an_explicit_null(adapter: _Adapter) -> None:
    """🚨 **두 공급자 모두 키를 빼지 않고 `null` 을 싣는다.**

    🔴 Supabase 의 `app_metadata` 갱신은 **병합**이라, 키를 빼면 이전 값이 살아남는다.
    매장을 옮긴 직원의 토큰이 옛 매장을 계속 주장하고, `_self_access` 는 그 주장을 믿는다.
    커스텀 클레임 쓰기도 같은 위험을 갖는다.

    ⚠️ 이 조항이 한쪽에서만 지켜지면 **공급자를 바꾸는 날 조용히 깨진다.** 증상은 배포
    직후가 아니라 다음 인사 이동에서 나타나므로 배포와 연결되지 않는다.
    """
    recorder = _Recorder()
    adapter.build(recorder).assign_tenant(
        subject=_SUBJECT, tenant_id=_TENANT, role="staff", store_id=None
    )
    assert adapter.read_store_id(recorder.payloads[0]["body"]) is None, (
        f"{adapter.name} 이 매장 없음을 명시적 null 로 싣지 않았다"
    )


@pytest.mark.parametrize("status", [400, 401, 403, 404, 429, 500, 503])
def test_a_rejected_write_becomes_the_same_error(adapter: _Adapter, status: int) -> None:
    """🔒 공급자가 달라도 **use case 가 보는 예외는 하나**여야 한다.

    프로비저닝 use case 는 `AuthDirectoryUnavailable` 하나만 안다. 한 어댑터가 벤더 고유
    예외를 그대로 올리면 그 경로는 500 으로 새고, 가입 트랜잭션이 어디까지 진행됐는지
    알 수 없게 된다.
    """
    recorder = _Recorder(status_code=status)
    with pytest.raises(AuthDirectoryUnavailable):
        adapter.build(recorder).assign_tenant(
            subject=_SUBJECT, tenant_id=_TENANT, role="owner", store_id=_STORE
        )


def test_the_failure_message_never_carries_the_response_body(adapter: _Adapter) -> None:
    """🔒 오류 본문에는 사용자 레코드가 통째로 담긴다. 그것을 예외 메시지로 옮기면 로그와
    오류 추적기로 함께 나가고, 그 경로는 우리 접근 통제 밖이다."""
    recorder = _Recorder(status_code=500)
    with pytest.raises(AuthDirectoryUnavailable) as raised:
        adapter.build(recorder).assign_tenant(
            subject=_SUBJECT, tenant_id=_TENANT, role="owner", store_id=_STORE
        )
    message = str(raised.value)
    assert _LEAK_MARKER not in message, f"{adapter.name} 이 응답 본문을 예외로 옮겼다: {message}"
    assert str(500) in message, "상태 코드는 남아야 한다 — 없으면 진단이 불가능하다"


def test_a_malformed_membership_never_reaches_the_vendor(adapter: _Adapter) -> None:
    """🔒 **쓰는 자리에서 막는다.** 모양 검사가 요청보다 먼저다.

    ⚠️ 통과시키면 잘못된 클레임이 이미 토큰에 실린 뒤이고, 그 사용자는 로그인은 되는데
    모든 요청이 막힌다. 그때는 벤더에서 지워야 하므로 되돌리기가 비싸다.
    """
    recorder = _Recorder()
    # 🔒 `ClaimContractError` 를 콕 집는다. 넓게 잡으면 어댑터가 **다른 이유로** 죽어도
    #    통과하고, 그러면 이 시험은 *"어떻게든 실패한다"* 만 말하게 된다.
    with pytest.raises(ClaimContractError):
        adapter.build(recorder).assign_tenant(
            subject=_SUBJECT, tenant_id="not-a-uuid", role="owner", store_id=None
        )
    assert recorder.payloads == [], f"{adapter.name} 이 틀린 소속을 벤더로 보냈다"
