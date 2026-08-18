"""배포 계약 함수가 **실제 배포 데이터를 본 적이 있는가** (감사 §9 일반화, 2026-08-18).

## 🔴 감사는 1건을 찾았지만 8건이었다

`AUDIT_remaining_plan_20260817.md` §9는 `service_role_path_isolated`가 *"범용 순수함수이고
실제 배포 토폴로지로 이 함수를 호출하는 곳이 0건"* 이라고 적었다. 맞다. 그런데 AST로 세어
보니 `deploy/contracts.py`의 **10개 중 8개**가 같은 상태다 — production 호출자 0건이고
오직 테스트가 손으로 쓴 dict를 넣어 본다.

그중 **둘은 `blocking: true` release 게이트**다(`readiness_manifest.json`):

| 게이트 | 검사하는 함수 | production 호출자 |
|---|---|---|
| `test_secret_runtime_injected_not_in_image` | `secret_not_baked_in_image` | **0** |
| `test_service_role_path_isolated` | `service_role_path_isolated` | **0** |

⚖️ **테스트 자신은 정직하다** — 주석이 "순수 계약 함수"라고 밝힌다. 과대주장은 manifest
쪽이고, 그 항목의 `owner`는 `minsuu`다. **그래서 이 파일은 게이트를 바꾸지 않는다.**
바꾸는 대신 *상태를 코드로 고정*한다.

> ✅ **2026-08-18 — 둘 중 하나는 해소됐다.** `test_secret_runtime_injected_not_in_image`
> 이 손으로 쓴 dict 대신 **실제 `deploy/api/Dockerfile` + `bootstrap-production.sh`** 를
> 읽어 계약을 만든다. `secret_not_baked_in_image`·`image_runs_as_non_root`·
> `uv_lock_is_frozen` 셋이 실 데이터를 받으므로, 그 게이트의 이름과 실체가 이제 일치한다
> (뮤테이션 3종 확인: 시크릿 굽기 · `USER root` · `--frozen` 제거).
>
> ⚠️ **`blocking` 라벨은 그대로 뒀다** — 이제 진짜 검증이므로 낮출 이유가 없어졌다.
> 남은 것은 `service_role_path_isolated` 뿐이고, 그건 라우트→크레덴셜 매핑이 코드에서
> 기계적으로 유도되지 않아 실 데이터를 만들 수 없다(그 경로의 실검증은
> `test/security/test_tick_auth.py` 가 실 route introspection 으로 한다).
>
> 🔒 **아래 `UNWIRED` 목록은 여전히 정확하다** — 그것이 세는 것은 `src/` 안의
> **production** 호출자이고, 위 전환은 test 층에서 일어났기 때문이다. 두 사실은 다르다:
> *"배포 코드가 이 함수를 부르는가"*(아직 아니다) vs *"게이트가 실물을 보는가"*(이제 본다).

🔒 **왜 문서가 아니라 센서인가.** 이 사실은 이미 감사 문서에 있었고, 그럼에도 8건 중
1건만 알려져 있었다. 문서는 코드가 변해도 조용하다. 여기 두면 **함수가 실배선되는 순간
빨개지며** manifest 문구를 함께 고치라고 말한다 — 그게 이 공백이 닫히는 방식이다.
"""

from __future__ import annotations

import ast
from pathlib import Path

CONTRACTS = Path("src/infrastructure/deploy/contracts.py")

# 🔴 현재 production 배선이 **없는** 계약 함수들. 줄어드는 방향이 옳다.
UNWIRED = frozenset(
    {
        "image_runs_as_non_root",
        "uv_lock_is_frozen",
        "secret_not_baked_in_image",
        "checkpoint_schema_rollback_compatible",
        "service_role_path_isolated",
        "deploy_allowed",
        "discord_is_notify_only",
        "webhook_secret_env_only",
    }
)

# 양성 대조 — 배선된 것이 실제로 배선된 것으로 세어져야 한다. 이 둘이 0으로 세어지면
# 계수기가 고장 난 것이고, 그러면 위 목록의 "0건"은 아무 뜻이 없다.
WIRED = frozenset({"healthz", "readyz"})


def _contract_function_names() -> set[str]:
    tree = ast.parse(CONTRACTS.read_text(encoding="utf-8"))
    return {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}


def _production_reference_counts(names: set[str]) -> dict[str, int]:
    """`src/` 안에서 이름이 **참조**되는 횟수(정의 파일 자신은 제외).

    ⚠️ 문자열 grep이 아니라 AST다 — 주석·docstring에 이름이 적혀 있는 것을 호출로 세면
    "배선됐다"는 거짓 초록이 난다.
    """
    counts = dict.fromkeys(names, 0)
    for path in Path("src").rglob("*.py"):
        if path == CONTRACTS:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:  # pragma: no cover - 방어
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id in counts:
                counts[node.id] += 1
            elif isinstance(node, ast.Attribute) and node.attr in counts:
                counts[node.attr] += 1
    return counts


def test_the_counter_can_actually_find_a_production_caller() -> None:
    """🔒 양성 대조 먼저 — 계수기가 죽어 있으면 아래 단언은 전부 공허하다."""
    counts = _production_reference_counts(_contract_function_names())
    for name in sorted(WIRED):
        assert counts[name] > 0, (
            f"{name!r} 이 production 에서 0회로 세어진다 — 계수기가 고장 났거나 배선이 "
            "사라졌다. 어느 쪽이든 이 파일의 '0건' 단언을 믿을 수 없다."
        )


def test_unwired_deploy_contracts_stay_registered_until_they_are_wired() -> None:
    """🚨 목록이 현실과 같은가 — **양방향**으로 본다.

    배선되면 빨개지고(→ manifest 문구를 고쳐야 한다), 새 미배선 함수가 생겨도 빨개진다
    (→ 목록에 올려 다음 사람이 보게 한다).
    """
    names = _contract_function_names()
    counts = _production_reference_counts(names)
    actually_unwired = {name for name in names if counts[name] == 0}

    newly_wired = UNWIRED - actually_unwired
    assert not newly_wired, (
        f"{sorted(newly_wired)} 가 이제 production 에서 불린다. 좋은 변화다 — 다만 "
        "`readiness_manifest.json` 의 해당 게이트가 여전히 '순수 함수' 를 검사하는지, "
        "아니면 실제 배포 데이터를 보게 됐는지 확인하고 `blocking` 의 의미를 갱신하라"
        "(감사 §9 · owner=minsuu). 그리고 이 목록에서 내려라."
    )

    newly_unwired = actually_unwired - UNWIRED
    assert not newly_unwired, (
        f"{sorted(newly_unwired)} 가 새로 미배선 상태다. 배포 계약을 정의만 하고 부르지 "
        "않으면 그 계약은 **아무것도 막지 않는다** — 목록에 올리거나 배선하라."
    )


def test_the_two_release_gates_still_rest_on_unwired_functions() -> None:
    """🔒 감사 §9 의 핵심 주장을 코드로 고정한다.

    이 둘은 `blocking: true` 이고 `release_claim_allowed: true` 인데, 검사하는 함수는
    실제 배포 토폴로지를 **한 번도 본 적이 없다**. 그 사실이 사라지면(=배선되면) 여기가
    빨개지며 manifest 재라벨을 요구한다.
    """
    counts = _production_reference_counts(_contract_function_names())
    for name in ("secret_not_baked_in_image", "service_role_path_isolated"):
        assert counts[name] == 0, (
            f"{name!r} 이 배선됐다. `readiness_manifest.json` 의 대응 게이트가 이제 "
            "무엇을 보증하는지 다시 적어라 — 지금 문구는 '배포 검증' 을 함의한다."
        )
