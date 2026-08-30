"""배포가 **조립이 요구하는 것**을 실제로 주는가 (PLAN_60 P7.4).

## 🔴 왜 또 하나가 필요한가 — 목록은 스스로를 셀 수 없다

`test_runtime_secret_parity.py` 가 이미 시크릿 이름의 출처들이 갈라지지 않게 지킨다.
그리고 그것들은 **완벽히 일치하고 있었다.**

⚠️ 그런데 **어느 것도 조립이 실제로 요구하는 것에서 나오지 않았다.** 전부 사람이 손으로
옮겨 적은 목록이고, 서로를 베낀 것이다. 목록끼리 합의한다는 것은 *"여러 곳이 같다"* 는
뜻이지 *"옳다"* 는 뜻이 아니다([[sync-list-cannot-count-itself]]).

🔴 **그리고 그 목록은 셋이 아니라 넷이었다.** parity 센서의 머리말은 *"세 곳"* 이라고
적고 있었는데 형제 센서 `test_gcp_production_bootstrap.py` 의 기대 배열이 넷째였다.
목록을 세는 문장조차 목록이라 같은 병을 앓는다 — 그 머리말도 이번에 함께 고쳤다.

🔴 **실측(2026-08-29)에서 4개가 빠져 있었다.** 넷 다 같은 값으로 틀려 있었다:

| 없던 키 | 빼고 빌더를 부른 결과 |
|---|---|
| `AT_REST_KEY` | `APP_ENV=prod requires AT_REST_KEY — …인입을 실행하지 않는다` |
| `STOREOS_PHONE_HASH_PEPPER` | `APP_ENV=prod requires STOREOS_PHONE_HASH_PEPPER` |
| `NAVER_CLIENT_ID`·`_SECRET` | `APP_ENV=prod requires NAVER_CLIENT_ID and NAVER_CLIENT_SECRET` |
| service-role DSN | `APP_ENV=prod requires a service-role DSN for billing writes` |

각 케이스는 **대조군과 함께** 쟀다 — 빼지 않으면 OK, 빼면 FAIL. 읽어서 내린 결론이
아니라 제거로 확인한 것이다.

⚠️ 증상이 원인을 안 닮았을 것이다: 컨테이너가 **부팅에 실패**하므로 Cloud Run 은
*"revision failed to become healthy"* 만 말한다. 코드는 옳고 목록이 틀렸다는 것을
그 화면에서 읽어 낼 방법이 없다.

## 이 파일이 보는 것

**소비자 → 배포** 한 방향이다. 기준은 `_prod_env()` — `test_prod_assembly` 가 **실제로
그걸로 prod 조립을 돌리는** env 다. 손으로 적은 또 하나의 목록이 아니라, 실행이 검증하는
집합이다.

🔒 그럼에도 그것이 *필요*집합임을 증명하지는 않는다(충분집합이다). 그래서 배포가 주지
않는 키는 **하나하나 판단을 강제**한다 — 아래 `_JUSTIFIED` 에 이유를 적지 않으면 실패다.
조용히 빠지는 것이 정확히 우리가 당한 실패 모양이므로, 침묵을 허용하지 않는다.
"""

from __future__ import annotations

import re
from pathlib import Path

from test.readiness.test_prod_assembly import _prod_env

_WORKFLOW = Path(".github/workflows/backend-deploy.yml")

#: 프로세스가 자기 OS 에서 받는 것 — 배포가 줄 대상이 아니다.
_AMBIENT = frozenset({"PATH", "SYSTEMROOT", "PYTHONIOENCODING"})

#: 배포가 이 이름으로는 주지 않지만 **그래도 맞는** 키. 이유 없이는 등재할 수 없다.
#: ⚠️ 여기 한 줄 더하는 것은 *"배포에서 뺀다"* 는 결정이다. 근거를 적어라.
_JUSTIFIED: dict[str, str] = {
    "DATABASE_URL": (
        "별칭이다 — `composition.py` 가 `DATABASE_URL or STOREOS_APP_DSN` 순으로 읽고, "
        "배포는 뒤쪽 이름으로 준다."
    ),
    "TICK_SHARED_SECRET": (
        "모드 조건부다 — prod 는 `TICK_AUTH_MODE=google_oidc` 라 공유 시크릿 경로가 꺼져 "
        "있다. 이 키를 요구하는 것은 `shared_secret` 모드뿐이다."
    ),
    # 🔴 `SERVICE_VERSION`·`RUNTIME_CANARY_SALT_VERSION` 을 여기 적었다가 **뺐다.**
    #    배포가 `${GITHUB_SHA}` 로 실제로 준다 — 면제가 필요 없는데 면제로 적으면
    #    그것이 빠지는 날 이 파일이 조용하다. 아래 staleness 검사가 그 실수를 잡는다.
}

#: 🔴 **아직 안 덮인 것** — 면제가 아니라 **공백**이다. 사람 결정이 남아 있어 열지 못했다.
#: 아래 `test_the_registered_gaps_are_still_open` 이 이것들이 **여전히 비어 있는지**를 본다.
#: 누가 배선하면 그 테스트가 빨개지고, 그때 여기서 지우면 된다([[register-gaps-as-sensors]]).
_REGISTERED_GAPS: dict[str, str] = {
    "STOREOS_SERVICE_DSN": (
        "결제 쓰기용 **소유자 롤 DSN**. `build_onboarding_service` 가 prod 에서 요구하는데"
        "(`billing_subscriptions` 에 app 롤은 SELECT 만 있다) 배포가 주지 않는다.\n"
        "🔴 **배선을 한 번 했다가 되돌렸다** — 동작하지 않았을 것이다. "
        "`storeos-migration-dsn` 은 migration SA 에게만 grant 돼 있고"
        "(`bootstrap-production.sh:479`), 부트스트랩은 특권 시크릿에 대해 api SA 접근을 "
        "**명시적으로 revoke** 한다(`:481`·`:484`). revision 시작에서 permission denied 다.\n"
        "⚠️ 그래서 이것은 배선 누락이 아니라 **권한 결정**이다. 둘 중 하나를 사람이 골라야 "
        "한다 — ① api SA 에 `storeos-migration-dsn` 접근을 준다(컨테이너 폭발반경이 "
        "소유자 롤로 넓어진다. 부트스트랩이 지금 반대 방향으로 강제하고 있다) "
        "② `billing_subscriptions` 만 쓸 수 있는 **좁은 롤·전용 시크릿**을 만든다"
        "(DB 롤 + grant 마이그레이션이 필요하다).\n"
        "🔒 그전까지 prod 온보딩/결제 경로는 조립 단계에서 fail-closed 다."
    ),
}

#: 🔒 양성 대조 앵커. 파서가 빗나가면 집합이 비고, 빈 집합은 **무엇이든 통과**시킨다.
_SECRET_ANCHORS = ("STOREOS_APP_DSN", "DEEPSEEK_API_KEY", "AT_REST_KEY")
_PLAIN_ANCHORS = ("APP_ENV", "MCP_ENABLED", "TICK_OUTBOX_DISPATCH" + "ER")


def _workflow() -> str:
    return _WORKFLOW.read_text(encoding="utf-8")


def _secret_keys() -> set[str]:
    """Secret Manager 바인딩 채널 — `required=(…)`."""
    body = re.search(r"required=\((.*?)\)\n", _workflow(), re.DOTALL)
    assert body is not None, "workflow 에서 required=(...) 를 찾지 못했다"
    return set(body.group(1).replace(chr(92), " ").split())


def _plain_env_keys() -> set[str]:
    """**API 런타임 컨테이너**가 받는 것 — `runtime_env="^|^…"` 줄 + 그 배포의 `--set-secrets`.

    🔴 처음엔 파일 전체의 `--set-secrets` 를 쓸어 담았다가 **컨테이너를 뒤섞었다.**
    공고 인입 Job(`:439`)이 `STOREOS_SERVICE_DSN=…` 을 받는데, 그것을 런타임이 받는
    것으로 세면 *"런타임에 service DSN 이 있다"* 는 거짓이 된다 — 그리고 그건 정확히
    이 파일이 잡으려던 결함의 모양이다([[grep-shaped-conclusions]]: 열거 도구의 성질을
    사실로 읽는 것).

    🔒 그래서 `$RUNTIME_SECRET_MAP` 을 실은 바인딩만 본다. 그것이 API 런타임의 표시다.
    """
    wf = _workflow()
    line = re.search(r'runtime_env="\^\|\^(.*?)"\n', wf, re.DOTALL)
    assert line is not None, "workflow 에서 runtime_env= 줄을 찾지 못했다"
    keys = set(re.findall(r"([A-Z][A-Z0-9_]+)=", line.group(1)))
    runtime_bindings = [
        chunk
        for chunk in re.findall(r'--set-secrets "([^"]*)"', wf)
        if "RUNTIME_SECRET_MAP" in chunk
    ]
    assert runtime_bindings, "런타임 `--set-secrets` 바인딩을 찾지 못했다"
    for chunk in runtime_bindings:
        keys |= set(re.findall(r"([A-Z][A-Z0-9_]+)=", chunk))
    return keys


def _supplied() -> set[str]:
    secrets, plain = _secret_keys(), _plain_env_keys()
    for anchor in _SECRET_ANCHORS:
        assert anchor in secrets, f"시크릿 파서가 앵커 {anchor} 를 놓쳤다 — 비교가 공허해진다"
    for anchor in _PLAIN_ANCHORS:
        assert anchor in plain, f"평문 env 파서가 앵커 {anchor} 를 놓쳤다"
    return secrets | plain


def _demanded() -> set[str]:
    keys = set(_prod_env()) - _AMBIENT
    assert len(keys) >= 20, f"조립 요구 집합이 {len(keys)}개다 — `_prod_env` 파싱을 확인하라"
    return keys


def test_the_deploy_supplies_everything_prod_assembly_demands() -> None:
    """🚨 **핵심 단언** — 배포 경로에 없는 키는 이유가 적혀 있어야 한다.

    🔴 이것이 없어서 4개가 조용히 빠져 있었고, 네 목록은 서로 일치한 채 전부 틀렸다.
    """
    uncovered = sorted(_demanded() - _supplied() - set(_JUSTIFIED) - set(_REGISTERED_GAPS))
    assert uncovered == [], (
        "조립이 요구하는데 배포가 주지 않는 키가 있다:\n  "
        + "\n  ".join(uncovered)
        + "\n\n셋 중 하나를 하라:\n"
        "  1. 시크릿이면 `bootstrap-production.sh` · `backend-deploy.yml` `required=(…)` · "
        "런북 · `test_gcp_production_bootstrap` 기대배열 **네 곳 모두**에 넣고 "
        "`test_runtime_secret_parity._EXPECTED_COUNT` 를 올려라\n"
        "  2. 별칭·모드조건부라 정말 필요 없으면 이 파일 `_JUSTIFIED` 에 **이유와 함께** "
        "등재하라\n"
        "  3. 사람 결정이 남아 못 여는 것이면 `_REGISTERED_GAPS` 에 **무엇이 막고 무엇을 "
        "해야 하는지**와 함께 등재하라\n"
        "⚠️ 빠뜨리면 Cloud Run 이 *'revision failed to become healthy'* 만 말한다 — "
        "코드는 옳고 목록이 틀렸다는 것을 그 화면에서 읽을 방법이 없다."
    )


def test_every_justified_absence_still_has_a_reason() -> None:
    """면제 목록이 **주석 없는 통과권**이 되지 않게 한다.

    ⚠️ 이런 목록의 실패 모양은 늘 같다 — 급할 때 이름 하나를 넣고 잊는 것.
    """
    for key, reason in _JUSTIFIED.items():
        assert len(reason) >= 40, f"{key} 의 면제 사유가 너무 짧다: {reason!r}"

    # 🔒 그리고 **낡은 면제**를 남기지 않는다. 두 가지 낡음이 있고 결과는 같다 —
    #    면제된 키가 실제로는 지켜지고 있어서, 그것이 빠지는 날 이 파일이 조용해진다.
    no_longer_needed = sorted(set(_JUSTIFIED) - _demanded())
    assert no_longer_needed == [], (
        f"조립이 더는 요구하지 않는 키가 면제 목록에 있다: {no_longer_needed} — 지워라"
    )
    already_supplied = sorted(set(_JUSTIFIED) & _supplied())
    assert already_supplied == [], (
        f"배포가 이미 주는데 면제로 적힌 키가 있다: {already_supplied}\n"
        "면제를 지워라 — 그래야 그 키가 배포에서 빠지는 날 이 파일이 말한다."
    )


def test_no_declared_secret_is_dead() -> None:
    """반대 방향 — 아무도 읽지 않는 시크릿을 Secret Manager 에 두지 않는다.

    ⚠️ 죽은 시크릿은 고장 나지 않으므로 **영원히 조용하다.** 그러면서 회전 대상 목록과
    유출 표면에는 계속 남는다.
    """
    sources = "".join(
        path.read_text(encoding="utf-8", errors="replace")
        for root in ("src", "scripts")
        for path in Path(root).rglob("*.py")
    )
    assert len(sources) > 100_000, "소스 수집이 빈약하다 — 아래 비교가 공허해진다"
    dead = sorted(key for key in _secret_keys() if key not in sources)
    assert dead == [], (
        f"배포가 만드는데 코드가 읽지 않는 시크릿: {dead}\n"
        "쓰는 곳이 사라졌다면 세 목록에서 함께 내리고 Secret Manager 항목도 지워라."
    )


def test_the_coverage_check_would_catch_a_missing_key() -> None:
    """🔒 음성 대조 — 위 검사가 *"무엇이든 통과"* 가 아닌지.

    ⚠️ 이 파일의 위험은 파서가 빗나가 `_supplied()` 가 거대해지는 것이다. 그러면
    아무것도 걸리지 않는다. 실재하지 않는 키를 하나 넣어 **걸리는지** 본다.
    """
    sentinel = "STOREOS" + "_ABSENT_PROBE_" + "KEY"
    assert sentinel not in _supplied(), "대조군 sentinel 이 실제 배포 목록에 있다"
    assert sentinel not in _JUSTIFIED, "대조군 sentinel 이 면제 목록에 있다"
    assert sentinel not in _REGISTERED_GAPS, "대조군 sentinel 이 공백 목록에 있다"

    fake_demanded = _demanded() | {sentinel}
    uncovered = fake_demanded - _supplied() - set(_JUSTIFIED) - set(_REGISTERED_GAPS)
    assert uncovered == {sentinel}, (
        f"음성 대조가 sentinel 하나만 잡아야 하는데 {sorted(uncovered)} 를 잡았다"
    )


def test_the_registered_gaps_are_still_open() -> None:
    """공백이 **닫히는 날** 말한다 (`[[register-gaps-as-sensors]]`).

    🔴 영구히 빨간 게이트를 만들지 않는다 — 빨간 게이트는 그 뒤를 전부 가린다
    ([[red-gate-hides-defects]]). 대신 *"아직 비어 있음"* 을 단언해서, 누가 배선하면
    여기가 빨개지고 등재를 지우게 한다.
    """
    for key, note in _REGISTERED_GAPS.items():
        assert len(note) >= 120, f"{key} 의 공백 설명이 너무 짧다 — 무엇이 막는지 적어라"
        assert key in _demanded(), f"{key} 는 조립이 요구하지 않는다 — 공백 목록에서 지워라"

    closed = sorted(set(_REGISTERED_GAPS) & _supplied())
    assert closed == [], (
        f"공백으로 등재된 키를 배포가 이제 준다: {closed}\n"
        "🥇 좋은 소식이다. `_REGISTERED_GAPS` 에서 지우면 이 파일이 그때부터 그 키를 "
        "**정상 커버리지**로 지킨다.\n"
        "⚠️ 지우기 전에 확인할 것: IAM grant 도 함께 갔는가? 이름을 `--set-secrets` 에 "
        "적는 것만으로는 컨테이너가 그 시크릿을 **읽지 못한다** — 한 번 그렇게 틀렸다."
    )
