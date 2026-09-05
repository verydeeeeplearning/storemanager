"""도너 컨테이너 배선 센서 — production이 dev 스텁으로 떨어지지 않는가 (PLAN_46 Phase 1).

**이 센서는 착수 시점에 RED였다** (2026-08-15). `grounding`·`notifier`가 도너 dev
스텁으로 떨어지고 있었고, Phase 2·3이 배선하며 GREEN으로 전환했다 —
`awaiting_impl` 마커는 그 시점에 제거했다(HARNESS_PROTOCOL §2 lifecycle).
지금부터 이 센서는 **회귀가드**다: 배선을 되돌리거나 도너가 새 포트를 추가하면 빨개진다.

`build_container`는 포트 **10개가 전부 optional**이고 기본값이 도너 dev 구현이다.
테스트 편의로는 옳지만, production 조립이 그 기본값을 **조용히** 채택한다.
2026-08-15 실측으로 세 사례가 나왔다:

| 포트 | 미주입 시 낙하 | 결과 |
|---|---|---|
| `store` | `InMemoryStore()` | 관측·원장이 tick마다 증발 (PLAN_45 Phase 5에서 시정) |
| `grounding` | `AlwaysGrounded()` | 🔴 근거 대조가 무조건 통과 — 환각 게이트 무력화 |
| `notifier` | `ConsoleNotifier()` | 🔴 알림이 stdout으로 나가고 사라짐 |

셋 다 **같은 부류**다. 개별 시정으로는 네 번째가 온다. 그래서 부류를 막는다:
**production 조립은 모든 포트를 명시 주입해야 한다.**

명시 주입을 강제하면 도너가 포트를 새로 추가할 때 이 센서가 즉시 빨개진다 —
"새 포트가 생겼는데 production은 무엇을 꽂을 것인가"를 **묻게 만드는 것**이 목적이다.
알려진 스텁 이름 목록으로는 새 스텁을 못 잡지만, 파라미터 집합 대조는 잡는다.

실행: pytest test/harness/test_agent_container_wiring.py
"""

from __future__ import annotations

import ast
import inspect
from pathlib import Path

from src.infrastructure.agents.config.container import build_container

_REPO_ROOT = Path(__file__).resolve().parents[2]
_COMPOSITION = _REPO_ROOT / "src" / "infrastructure" / "composition.py"

_EXEMPT: dict[str, str] = {
    # `Settings`는 포트가 아니라 설정 묶음이다(알림 예산·freshness 등). production 조립이
    # 주입할 "구현체"가 아니라서 면제한다 — 이 면제는 없애는 것이 목적이 아니다.
    #
    # ✅ F-9(모델 문자열 이중 출처)는 PLAN_46 Phase 6.5에서 해소됐다. 아래
    # `test_production_model_strings_come_only_from_the_frozen_policy`가 강제한다.
    "settings": "PLAN_46 Phase 6.5 — 설정 묶음이라 영구 면제(F-9는 아래 센서가 대체)",
}

_MODEL_SLOT_FIELDS = ("analyst_model", "review_model", "concierge_model", "searcher_model")
"""`Settings`가 들고 있는 모델 슬롯 문자열 — production 모델 선택의 출처가 **아니다**."""

_KNOWN_DEV_STUBS: dict[str, str] = {
    "grounding": "AlwaysGrounded — 근거 대조를 하지 않는다(무조건 True)",
    "notifier": "ConsoleNotifier — 표준출력으로 print한다",
    "store": "InMemoryStore — 프로세스와 함께 증발한다",
}


def _container_port_parameters() -> set[str]:
    """`build_container`의 optional 파라미터(= 미주입 시 기본값으로 떨어지는 자리)."""
    return {
        name
        for name, param in inspect.signature(build_container).parameters.items()
        if param.default is not inspect.Parameter.empty
    }


def _production_injected_keywords() -> set[str]:
    """production 조립(`composition.py`)이 `build_container(...)`에 명시로 넘기는 키.

    실제 호출을 하지 않고 AST로 읽는다 — 조립에는 실 DB·게이트웨이가 필요한데,
    이 센서가 묻는 것은 "무엇을 넘기는가"이지 "조립이 되는가"가 아니다.
    """
    tree = ast.parse(_COMPOSITION.read_text(encoding="utf-8"), filename=str(_COMPOSITION))
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "build_container"
    ]
    assert calls, (
        "composition.py에서 build_container(...) 호출을 찾지 못했습니다. "
        "조립 지점이 옮겨갔다면 이 센서의 탐색 방식을 함께 고치십시오."
    )
    injected: set[str] = set()
    for call in calls:
        for keyword in call.keywords:
            if keyword.arg is None:
                # `**kwargs` 전개는 정적으로 무엇이 들어가는지 알 수 없다. 명시를 요구한다.
                raise AssertionError(
                    "build_container에 **kwargs 전개를 쓰고 있습니다. "
                    "무엇이 주입되는지 정적으로 확인할 수 없으므로 명시 키워드를 쓰십시오."
                )
            injected.add(keyword.arg)
    return injected


def test_the_container_port_scan_is_not_blind() -> None:
    """🔒 양성 대조 — 아래 규칙 셋이 `_container_port_parameters()` 위에 얹혀 있다.

    🔴 실측 2026-09-05(SENSOR-8). 이 집합이 비게 만들자 **정본 규칙은 초록**이었다
       (빨개진 것은 면제 등재가 실재하지 않는다고 말하는 대조뿐이었고, 그것은 `_EXEMPT`
       가 비어 있지 않다는 우연에 기대고 있다). 데코레이터가 `functools.wraps` 없이
       `build_container` 를 감싸기만 해도 `inspect.signature` 는 빈 자리를 준다.
    """
    ports = _container_port_parameters()
    assert len(ports) >= 10, (
        f"컨테이너의 optional 파라미터를 {len(ports)}개만 읽었다(실측 2026-09-05: 13). "
        "`build_container` 의 시그니처를 못 읽는 상태이며, 이때 아래 규칙의 초록은 "
        "'주입이 다 됐다' 가 아니라 '검사할 자리를 못 찾았다' 를 뜻한다."
    )
    for known in ("store", "grounding", "notifier"):
        assert known in ports, f"이미 알려진 도너 스텁 자리 `{known}` 조차 못 찾는다."


def test_production_injects_every_container_port() -> None:
    """🚨 production 조립은 모든 포트를 **명시 주입**한다.

    미주입 포트는 도너 dev 기본값으로 조용히 떨어진다. 조용한 것이 문제다 —
    `print()`도 `return True`도 예외를 내지 않으므로 아무도 모른다.
    """
    missing = sorted(_container_port_parameters() - _production_injected_keywords() - set(_EXEMPT))
    detail = "\n  ".join(
        f"{name}: {_KNOWN_DEV_STUBS.get(name, '기본값으로 낙하')}" for name in missing
    )
    assert not missing, (
        "production이 명시 주입하지 않는 컨테이너 포트가 있습니다 "
        f"({len(missing)}개) — 도너 dev 스텁으로 조용히 떨어집니다:\n  "
        + detail
        + "\n\n_default_agent_container에서 실 구현을 주입하십시오. "
        "포트가 production에 맞지 않으면 그 사실을 _EXEMPT에 사유·소유 PLAN과 함께 적으십시오."
    )


def test_known_dev_stubs_are_never_the_production_default() -> None:
    """🚨 알려진 dev 스텁 세 종은 절대 production 기본값이 되지 않는다.

    위 테스트의 부분집합이지만 **실패 메시지가 다르다** — 무엇이 어떻게 위험한지
    이름으로 말한다. 배선을 되돌리는 변경이 들어올 때 이 메시지가 이유를 남긴다.
    """
    injected = _production_injected_keywords()
    unwired = {name: why for name, why in _KNOWN_DEV_STUBS.items() if name not in injected}
    assert not unwired, "production이 도너 dev 스텁으로 떨어지는 포트:\n  " + "\n  ".join(
        f"{name} → {why}" for name, why in sorted(unwired.items())
    )


def test_production_model_strings_come_only_from_the_frozen_policy() -> None:
    """🔒 모델 선택의 출처는 **하나**다 — frozen 정책 (PLAN_46 Phase 6.5, F-9).

    `Settings`에도 모델 슬롯 문자열이 있다(`STORE_OS_*` env). 골격은 같은 것을
    `PolicySnapshot`(`allowed_models`·`review_model`)으로 통제한다. 둘이 어긋나면
    "설정에는 A라고 적혀 있는데 실제로는 B가 돈다"가 되고, 게이트웨이가 fail-closed로
    막을 때 아무도 이유를 모른다.

    production 코드가 `settings.<모델슬롯>`을 읽지 않는 한 출처는 하나로 유지된다.
    유일한 예외는 `external/models.py`인데, 그 모듈은 **의도적으로 미도달**이다
    (게이트웨이 우회 경로 — `test_donor_reachability.py`가 도달 불가를 강제한다).
    """
    offenders: list[str] = []
    for path in sorted((_REPO_ROOT / "src").rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        rel = path.relative_to(_REPO_ROOT).as_posix()
        if rel.endswith("agents/config/settings.py") or rel.endswith("agents/external/models.py"):
            continue
        text = path.read_text(encoding="utf-8")
        if any(f"settings.{field}" in text for field in _MODEL_SLOT_FIELDS):
            offenders.append(rel)

    assert offenders == [], (
        "production 코드가 `Settings`에서 모델 슬롯을 읽습니다 — 출처가 둘이 됩니다:\n  "
        + "\n  ".join(offenders)
        + "\n모델은 frozen 정책(`ctx.policy`)에서만 옵니다."
    )


def test_every_exemption_records_who_removes_it() -> None:
    """🔒 면제는 사유와 **없앨 주체**를 갖는다. 영구 면제는 면제가 아니라 포기다."""
    ownerless = sorted(name for name, why in _EXEMPT.items() if not why.strip())
    assert ownerless == [], f"사유·소유 PLAN이 비어 있는 면제: {ownerless}"


def test_exemptions_are_real_container_parameters() -> None:
    """🔒 면제 목록이 낡지 않게 한다.

    포트가 사라졌는데 면제만 남으면, 다음 사람은 그 면제가 무엇을 덮고 있는지 모른다.
    """
    stale = sorted(set(_EXEMPT) - _container_port_parameters())
    assert stale == [], (
        f"build_container에 더 이상 없는 파라미터가 면제 목록에 남아 있습니다: {stale}"
    )
