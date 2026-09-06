"""브라우저 번들의 토스 클라이언트 키와 백엔드의 시크릿 키가 같은 환경이어야 한다.

## 🔒 테스트 키 허용은 결함이 아니다 — 대칭이 확인됐다 (실측 2026-09-06)

감사 항목 하나가 *"운영 배포가 토스 테스트 클라이언트 키(`test_ck_`)를 허용한다"* 를 결함으로
보고했다. 실물을 보면 그렇지 않다. 백엔드도 `test_sk_` 를 받는다
(`toss_billing.SECRET_KEY_PATTERN`). 즉 양쪽이 대칭이고, 그것은 의도다 — 토스 상점 계약이
끝나기 전에는 **테스트 키밖에 얻을 수 없으므로** 운영 표면을 미리 태워 볼 수단이 필요하다.

## 🔴 진짜 공백은 두 값이 **짝이 맞는지 아무도 보지 않는다**는 것이다

두 값은 서로 다른 곳에 산다. 클라이언트 키는 GitHub 변수 `NEXT_PUBLIC_TOSS_CLIENT_KEY` 로
웹 빌드에 구워지고, 시크릿 키는 Secret Manager `payment-gateway-api-key` 로 백엔드 컨테이너에
마운트된다. 각자의 검사는 *"클라이언트 키 모양인가"* 와 *"시크릿 키 모양인가"* 만 묻고,
**둘이 같은 환경인가**는 묻지 않는다.

어긋난 짝은 배포 시점에 아무 신호도 내지 않는다. 브라우저가 test 결제창을 열고 백엔드가 live
API 를 부르면(또는 반대), 실패는 **첫 실제 결제 시도**에서 401 이나 빈 결과로 나타난다. 그때는
이미 점주가 카드를 넣은 뒤다.

## 🔒 이 센서가 보는 것과 보지 않는 것

**본다** — 두 검사가 같은 두 환경(`test`·`live`)을 인정하는지. 한쪽만 넓히거나 좁히면
(예: 웹에서 `test_ck_` 를 빼면서 백엔드는 그대로 두면) 여기서 빨개진다.

**보지 않는다** — 실제로 배포된 두 **값**이 같은 환경인지. 그것은 Secret Manager 의 값을
읽어야 알 수 있고, 접두사만 비교하더라도 배포 서비스 계정에 그 시크릿 읽기 권한을 주는
설계 결정이 선행한다. 그 결정을 센서가 대신하지 않는다 — 아래에 공백으로 등재한다
([[register-gaps-as-sensors]]).
"""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
_WEB_DEPLOY = _ROOT / ".github" / "workflows" / "web-deploy.yml"

#: 웹 배포가 번들에 굽는 것을 허용하는 클라이언트 키 접두사.
_WEB_CASE = re.compile(r"^\s*(live_ck_\*\|test_ck_\*|test_ck_\*\|live_ck_\*)\)", re.M)

_UNPAIRED_KEYS_AWAITING_A_DESIGN_DECISION = {
    "NEXT_PUBLIC_TOSS_CLIENT_KEY vs payment-gateway-api-key": (
        "배포된 두 값이 같은 환경(test/live)인지 확인하는 곳이 없다. 확인하려면 웹 배포가 "
        "Secret Manager 의 시크릿 키를 읽어 접두사를 비교해야 하고, 그것은 배포 서비스 계정에 "
        "결제 시크릿 읽기 권한을 주는 설계 결정이다. 지금은 정기 청구 경로 자체가 없어"
        "(`PaymentGatewayPort` 에 charge 연산이 없다) 어긋난 짝이 실제 손해를 내지 않으므로, "
        "청구 경로를 만드는 시점에 함께 정한다."
    ),
}
"""배포 시점에 짝을 맞추지 못하는 자리. 🔒 면제가 아니라 **미해소 선언**이다."""


def _web_accepted_prefixes() -> set[str]:
    """웹 배포 워크플로가 통과시키는 클라이언트 키 접두사."""
    source = _WEB_DEPLOY.read_text(encoding="utf-8")
    match = _WEB_CASE.search(source)
    if not match:
        return set()
    return {token.rstrip("*") for token in match.group(1).split("|")}


def _backend_accepted_prefixes() -> set[str]:
    """백엔드가 통과시키는 시크릿 키 접두사 — 실물 정규식에서 뽑는다."""
    from src.infrastructure.drivers.toss_billing import SECRET_KEY_PATTERN

    return {
        f"{environment}_sk_"
        for environment in ("test", "live")
        if SECRET_KEY_PATTERN.match(f"{environment}_sk_abcdefgh")
    }


def _environments(prefixes: set[str]) -> set[str]:
    """접두사에서 환경 이름만 남긴다 — `live_ck_` → `live`."""
    return {prefix.split("_", 1)[0] for prefix in prefixes}


def test_both_sides_are_actually_read() -> None:
    """🔒 양성 대조. 한쪽이 비면 아래 규칙이 공허하게 통과한다."""
    web = _web_accepted_prefixes()
    assert web == {"live_ck_", "test_ck_"}, (
        f"웹 배포의 클라이언트 키 허용 목록을 못 읽었다({sorted(web)}). "
        "`web-deploy.yml` 의 `case` 문 모양이 바뀌었다면 이 센서의 정규식도 고쳐라 - "
        "읽지 못하는 센서는 아무것도 지키지 않는다."
    )
    backend = _backend_accepted_prefixes()
    assert backend == {"live_sk_", "test_sk_"}, (
        f"백엔드의 시크릿 키 허용 환경을 못 읽었다({sorted(backend)})."
    )


def test_the_prefix_probe_rejects_the_wrong_key_families() -> None:
    """🔒 음성 대조. 위젯 키·클라이언트 키가 빌링 API 를 부르지 못하는 것을 고정한다."""
    from src.infrastructure.drivers.toss_billing import SECRET_KEY_PATTERN

    for wrong in ("live_ck_abcdefgh", "test_gck_abcdefgh", "live_gsk_abcdefgh", "sk_abcdefgh"):
        assert not SECRET_KEY_PATTERN.match(wrong), (
            f"{wrong} 를 시크릿 키로 받는다 - 빌링 API 를 부를 수 없는 키가 통과한다."
        )


def test_the_browser_and_the_backend_admit_the_same_environments() -> None:
    """🚨 **정본 RED**: 한쪽만 test 를 막으면 배포가 서로 다른 환경을 향한다.

    🔴 예를 들어 웹에서 `test_ck_` 를 빼고 백엔드를 그대로 두면, 상점 계약 전 단계에서
       웹은 배포를 거절하는데 백엔드는 테스트 키로 뜬다. 그 비대칭은 *"결제가 안 된다"* 가
       아니라 *"한쪽만 뜬다"* 로 나타나고, 원인이 결제 설정이라는 것이 화면에 보이지 않는다.

    🔒 어느 환경을 허용할지는 여기서 정하지 않는다. 요구하는 것은 **양쪽이 같을 것** 하나다.
    """
    web = _environments(_web_accepted_prefixes())
    backend = _environments(_backend_accepted_prefixes())
    assert web == backend, (
        f"브라우저 번들이 허용하는 환경 {sorted(web)} 과 백엔드가 허용하는 환경 "
        f"{sorted(backend)} 이 다르다. 한쪽을 좁히거나 넓혔다면 다른 쪽도 함께 고쳐라 - "
        "짝이 어긋난 키는 배포 시점에 아무 신호도 내지 않고 첫 실제 결제에서 실패한다."
    )


def test_the_unpaired_key_gap_is_still_registered() -> None:
    """🔒 공백이 문서가 아니라 등재로 남아 있게 한다.

    배포된 두 **값**의 짝을 맞추는 코드가 생기면 이 등재를 지워야 한다. 지우지 않으면
    다음 사람은 이미 확인되고 있다고 읽는다.
    """
    assert _UNPAIRED_KEYS_AWAITING_A_DESIGN_DECISION, (
        "등재가 비었다. 배포 시점 짝 대조가 생겼다면 이 테스트도 함께 지워라."
    )
    for reason in _UNPAIRED_KEYS_AWAITING_A_DESIGN_DECISION.values():
        assert len(reason) > 80, "등재 사유가 너무 짧다 - 왜 지금 못 하는지 적어라."

    port = _ROOT / "src" / "domain" / "interfaces" / "ports" / "onboarding.py"
    source = port.read_text(encoding="utf-8")
    assert "class PaymentGatewayPort" in source, (
        f"{port} 에서 `PaymentGatewayPort` 를 못 찾았다 - 포트가 옮겨졌다면 이 경로도 고쳐라."
    )
    body = source.split("class PaymentGatewayPort", 1)[1].split("\nclass ", 1)[0]
    assert "def charge" not in body, (
        "`PaymentGatewayPort` 에 charge 계열 연산이 생겼다. 등재 사유가 근거로 삼은 "
        "*'청구 경로가 없어 어긋난 짝이 손해를 내지 않는다'* 가 더 이상 참이 아니므로, "
        "배포 시점 짝 대조를 지금 정하라."
    )
