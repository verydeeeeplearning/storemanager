"""정책 스냅샷이 읽는 위임 필드는 **두 모양 모두**에 있어야 한다 (PLAN_58 Phase 2).

## 🔴 무엇이 있었나 (2026-08-26 실측)

`_snapshot()` 은 위임 객체에서 필드를 하나씩 꺼내 스냅샷 해시에 넣는다. 그 객체는 **두
모양**이다:

* `CompiledDelegationPolicy` — capability 가 있는 run (제품 기능 F01~F10)
* `NoDelegationDeclaration` — **플랫폼 배치**(capability 없음). OKF 인입·대화 표면

PLAN_54 C3 Phase 2 가 해시에 `forbidden_actions`·`allowed_a0_actions` 두 줄을 더했는데,
그것은 앞의 모양에만 있는 필드였다. 그래서 `platform_snapshot_for` 는 **부르는 순간
`AttributeError`** 를 냈다:

    AttributeError: 'NoDelegationDeclaration' object has no attribute 'forbidden_actions'

## 🔒 왜 아무도 몰랐나

그 진입점의 유일한 production 호출자가 OKF 인입인데, 그것은 **Cloud Run Job 이 없어
아직 돌지 않는다**([[readers-without-a-writer]] 네 번째 — 문은 있는데 지나는 사람이 없다).
대화 표면을 붙이면서 **처음으로 그 문을 지나가 봤고**, 그 자리에서 터졌다.

## 🥇 그래서 이 센서는 값이 아니라 **모양**을 잰다

무엇이 옳은 값인지는 여기서 다투지 않는다(그건 도메인의 일이다). 여기서 묻는 것은
*"스냅샷이 읽는 이름이 두 모양 모두에 있는가"* 뿐이고, 세 번째 필드가 추가되면 그때
**같은 자리에서** 빨개진다.

⚠️ 목록을 손으로 적지 않는다 — 적으면 그 목록이 또 낡는다. `_snapshot` 소스를 **AST 로
   읽어** `delegation.<이름>` 접근을 전부 뽑는다([[sync-list-cannot-count-itself]]).
"""

from __future__ import annotations

import ast
import inspect

from src.domain.services.delegation_policy import (
    CompiledDelegationPolicy,
    NoDelegationDeclaration,
)
from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider


def _fields_read_from_delegation() -> set[str]:
    """`_snapshot` 이 `delegation.<x>` 로 읽는 이름 전부."""
    source = inspect.getsource(PostgresPolicyProvider._snapshot)  # noqa: SLF001
    tree = ast.parse(inspect.cleandoc(source))
    return {
        node.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "delegation"
    }


def test_the_probe_finds_the_reads() -> None:
    """🔒 **양성 대조.** 0건이면 아래 단언이 공허하게 통과한다.

    실측 기준 6개(`delegation_policy_ref`·`_version`·`_hash`·`compiled_authorization_digest`·
    `revocation_epoch`·`forbidden_actions`·`allowed_a0_actions`).
    """
    read = _fields_read_from_delegation()
    assert len(read) >= 5, (
        f"`_snapshot` 에서 `delegation.<x>` 접근을 {len(read)}개밖에 못 찾았다 — "
        "구조가 바뀌었다면(예: 헬퍼로 추출) 이 탐침을 함께 고쳐라. "
        "0건이면 이 파일은 아무것도 검사하지 않는다."
    )


def test_both_delegation_shapes_carry_every_field_the_snapshot_reads() -> None:
    """🔴 한쪽에만 있으면 그 경로는 **부르는 순간** `AttributeError` 다.

    조립 실패라 증상이 *"모델이 안 붙는다"* 로 보이고, 원인(해시에 줄 두 개를 더한 것)을
    전혀 닮지 않는다.
    """
    read = _fields_read_from_delegation()
    for shape in (CompiledDelegationPolicy, NoDelegationDeclaration):
        missing = sorted(read - set(getattr(shape, "__annotations__", {})))
        assert not missing, (
            f"{shape.__name__} 에 {missing} 이(가) 없다 — `_snapshot` 이 그것을 읽는다. "
            "값의 의미가 다르면 그 모양에 맞는 기본값을 선언해라(필드를 빼는 것은 답이 아니다)."
        )


def test_no_delegation_declares_no_authority_rather_than_no_limits() -> None:
    """🔒 **빈 목록의 뜻을 못박는다.**

    `allowed_a0_actions` 가 비어 있는 것은 *"제한 없음"* 이 아니라 **"허용된 자율 행동이
    없음"** 이다. `forbidden_actions` 가 비어 있어도 안전한 이유는 허용이 애초에 0이기
    때문이고, 그 전제가 깨지면(허용을 늘리면) 이 단언이 먼저 빨개져야 한다.
    """
    declaration = NoDelegationDeclaration(
        delegation_policy_ref="delegation-policy:non-runtime-test",
        delegation_policy_version=1,
        delegation_policy_hash="h",
        compiled_authorization_digest="sha256:d",
        revocation_epoch=0,
    )
    assert declaration.allowed_a0_actions == (), "위임 부재가 자율 행동을 허용하고 있다"
    assert declaration.forbidden_actions == ()
