"""사고·문의 변경 경로 중 **무엇이 열렸고 무엇이 아직 닫혀 있는가**
(PLAN_54 C7 Phase 3·4).

## 🔴 무엇이 있었나 (실측 2026-08-23)

두 케이스 모두 쓰기 경로가 **전부** 있었다 — 백엔드 라우트, BFF 허용목록,
`featureMutation` 본문 검증까지. 그런데 **부르는 화면이 0장**이라 점주는 사고를 볼
수만 있고 닫을 수 없었고, 문의를 볼 수만 있고 답할 수 없었다. 이 레포가 반복해 겪은
*"읽는 곳 16, 쓰는 곳 0"* 의 거울상이다.

## 🔒 왜 일부만 열고 나머지를 등재하는가

- 사고 `steps/{code}/complete` — 도메인이 **검토된 런북**을 요구한다
  (`incident.py:449` → `IllegalTransition("reviewed_runbook_required")` → 409).
  이 배포에는 런북이 없어 `runbookBlocker` 가 그 사실을 실어 보낸다. 화면을 만들면
  **100% 409** 다. ⚠️ 게다가 BFF 가 두 종류의 409 를 하나로 접으므로
  (`SAFE_UPSTREAM_STATUS`) *"다른 사람이 먼저 바꿨습니다"* 라는 **틀린 안내**가
  나갔을 것이다.
- 사고 `facts`·`take-over` — (P71-F017 에서 열었다.) 이전에는 *협업 어휘라 구성원
  명부가 필요하다* 고 등재했지만 두 본문에는 사람을 고르는 필드가 없다. 호출자 본인이
  검증자(`verified_by`)·담당(`owner_ref`)이 되므로 명부가 필요 없었다.
- 문의 `fact-responses`·`customer-response` — 인입·사실확인 쪽이라 C7 Phase 5 가
  소유한다.

⇒ **공백을 문서가 아니라 단언으로 적는다.** 주의로는 재발을 못 막고, 문서는 상태가
   바뀔 때 갱신이 강제되지 않는다. 이 파일은 그 화면이 생기는 순간 빨개져서, 그때
   등재를 지우는 것이 그 작업의 일부가 되게 한다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from test.web_reachability import mounted, reachable_from_screens

_ROOT = Path(__file__).resolve().parents[2]
_WEB = _ROOT / "web"

_LINE_COMMENT = re.compile(r"//[^\n]*")
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)


@dataclass(frozen=True)
class Surface:
    """한 케이스 종류의 조치 목록과 그 분류."""

    label: str
    #: BFF 경로의 앞부분 — 화면이 만드는 URL 이 이것으로 시작한다.
    prefix: str
    #: 허용목록이 사는 파일과 그 안의 맵 이름.
    allowlist: Path
    allowlist_name: str
    #: 화면이 부르는 것이 확인된 조치 — **여기 있으면 반드시 호출자가 있어야 한다.**
    wired: tuple[str, ...]
    #: 아직 화면이 없는 조치와 **그 이유**. 🔒 이유 없이 이름만 넣지 않는다.
    not_yet: dict[str, str]
    #: 맵에 없지만 실재하는 조치(별도 분기) — 손으로 더한다.
    extra: tuple[str, ...] = field(default=())
    #: 허용목록에서 최소 몇 개를 읽어야 추출이 성한 것인가.
    #: 🔒 표마다 크기가 다르다 — 하나로 고정하면 작은 표를 등재할 수 없다(발주안은 4개).
    min_declared: int = 5


_SURFACES: tuple[Surface, ...] = (
    Surface(
        label="사고",
        prefix="/api/incidents/",
        allowlist=_WEB / "lib" / "manager-catchall-routes.ts",
        allowlist_name="INCIDENT_ACTIONS",
        # P71-F017: 사실 추가와 인수는 `IncidentFactTakeover` 가 부른다. 이전 등재 사유
        # ('고를 명부가 없다', '인계 대상 사람 목록이 없다') 는 계약과 맞지 않았다 —
        # 두 본문(`FactBody`·`TakeoverBody`) 어디에도 사람을 고르는 필드가 없고 호출자
        # 본인이 검증자·담당이 된다.
        wired=("acknowledge", "facts", "manual-attestations", "reopen", "take-over"),
        not_yet={
            "steps": "검토된 런북이 없으면 도메인이 409 로 막는다 (runbookBlocker)",
        },
        # 단계 기록은 별도 분기(`steps/<code>/complete`)라 맵에 없다.
        extra=("steps",),
    ),
    Surface(
        label="문의",
        prefix="/api/customer-cases/",
        allowlist=_WEB / "app" / "api" / "customer-cases" / "[caseId]" / "[action]" / "route.ts",
        allowlist_name="kinds",
        wired=(
            "drafts",
            "fact-requests",
            "fact-responses",
            "manual-publish-attestations",
            "resolve",
        ),
        not_yet={
            # 🔒 고객 **재연락**은 인입이다 — 화면이 대신 "고객이 이렇게 말했다" 를 만들면
            #    그것은 점주의 진술이지 고객의 말이 아니다. 커넥터가 생길 때 함께 연다.
            "customer-response": "고객이 한 말을 화면이 대신 만들지 않는다 — 커넥터가 필요하다",
        },
    ),
    Surface(
        # 🔴 C8 Phase 6. 네 문이 백엔드·BFF 허용목록·본문 검증에 **전부 있었는데** 부르는
        #    화면이 0장이었다 — 점주는 발주안을 볼 수만 있고 주문하거나 받았다고 적을 수
        #    없었다. 사고·문의와 **정확히 같은 모양**이라 같은 표로 감시한다.
        label="발주안",
        prefix="/api/order-proposals/",
        allowlist=_WEB / "lib" / "manager-catchall-routes.ts",
        allowlist_name="ORDER_ACTIONS",
        wired=("versions", "export", "manual-order-attestations", "arrival-events"),
        not_yet={},
        min_declared=4,
    ),
)


def _code(path: Path) -> str:
    """주석을 걷어낸 본문 — 설명문에 헛맞지 않게."""
    return _LINE_COMMENT.sub("", _BLOCK_COMMENT.sub("", path.read_text(encoding="utf-8")))


def _web_sources() -> dict[str, str]:
    """화면·컴포넌트·lib 본문(주석 제거).

    🔒 라우트 핸들러(`web/app/api`)는 뺀다 — 그쪽은 **문 자체**라, 포함하면 문이
       있다는 사실이 곧 호출자로 세어진다.
    """

    sources: dict[str, str] = {}
    for folder in (_WEB / "app", _WEB / "components", _WEB / "lib"):
        for path in folder.rglob("*.ts*"):
            if "/api/" in path.as_posix() or ".test." in path.name:
                continue
            sources[path.relative_to(_ROOT).as_posix()] = _code(path)
    return sources


def _callers(surface: Surface, action: str) -> list[str]:
    """`<prefix>…/<action>` 을 만드는 production 파일들."""
    pattern = re.compile(rf"{re.escape(surface.prefix)}[^'\"`\s]*/{re.escape(action)}(?![\w-])")
    return sorted(name for name, source in _web_sources().items() if pattern.search(source))


def _declared(surface: Surface) -> set[str]:
    body = _code(surface.allowlist)
    match = re.search(rf"const {surface.allowlist_name} = \{{(?P<body>[^}}]*)\}}", body)
    assert match, (
        f"{surface.label}: {surface.allowlist_name} 를 못 찾았다 — "
        "이름이 바뀌었으면 이 센서도 옮겨라"
    )
    return set(re.findall(r"'?([a-z][a-z-]*)'?\s*:", match.group("body"))) | set(surface.extra)


def test_the_inventory_is_not_empty() -> None:
    """🔒 양성 대조 — 열거가 비면 아래 전부가 공허하게 통과한다."""

    sources = _web_sources()
    assert len(sources) >= 100, f"웹 소스를 {len(sources)}개만 찾았다 — 열거가 어긋났다"
    joined = "".join(sources.values())
    for surface in _SURFACES:
        assert surface.prefix in joined, (
            f"{surface.label} 경로를 만드는 코드가 하나도 없다 — "
            "추출 패턴이 낡았거나 화면이 사라졌다"
        )


#: 조치 맵 **밖**에 있는 문 — 케이스를 여는 경로다. 🔒 여기도 생산자가 필요하다.
#:
#: 🔴 F08 목록이 늘 비어 있던 진짜 이유가 이것이었다. 빈 화면은 *"문의가 없다"* 로
#:    읽히지만 실제로는 **"받을 문이 없다"** 였다 — 커넥터도 손 등록 화면도 없었다.
_ENTRY_POINTS: dict[str, str] = {
    "문의 등록": "/api/customer-cases'",
    "사고 접수": "/api/incidents'",
    # 🔴 C8 Phase 6: 발주안을 만드는 문이 없어 목록이 영원히 비어 있었다. 그 빈 목록은
    #    *"발주할 것이 없다"* 로 읽혔다 — 같은 병의 F07 판이다.
    "발주안 만들기": "'/api/orders'",
}


def test_every_case_kind_can_be_created_from_a_screen() -> None:
    """🔴 읽는 화면만 있고 **여는 화면**이 없으면 목록은 영원히 비어 있다.

    🔒 **화면에서 닿는 파일만 센다.** 파일이 존재하는 것만 물으면, 만드는 폼을 화면에서
       떼어 내도 그 폼 파일이 남아 있어 초록이다(뮤테이션으로 확인).
    """

    reachable = reachable_from_screens()
    joined = "".join(
        source
        for name, source in _web_sources().items()
        if name in reachable or name.startswith("web/app/")
    )
    missing = [label for label, needle in _ENTRY_POINTS.items() if needle not in joined]
    assert not missing, (
        f"만드는 화면이 없는 케이스: {missing}. 목록만 있으면 빈 화면이 "
        '"없다" 로 읽히는데 실제로는 "받을 문이 없다" 이다.'
    )


def test_the_calling_code_is_reachable_from_a_screen() -> None:
    """🔴 코드가 **있는 것**과 화면이 **그리는 것**은 다르다 (실측 2026-08-23).

    이 파일은 오래 *"그 URL 이 production 소스에 있는가"* 만 물었다. 그런데 **폼
    컴포넌트 자체가 그 문자열을 갖고 있으므로**, 화면에서 그 컴포넌트를 떼어 내도
    초록이었다 — 발주안 조치를 등재하며 뮤테이션으로 확인했다. 이 레포가 반복해 겪은
    *"배선이 있다 ≠ 배선이 돈다"* 다.

    🔒 화면이 그리는 컴포넌트에서 **import 를 따라** 닿는지 묻는다. 문을 부르는 코드가
       컴포넌트에 있으라는 법이 없다.
    """
    reachable = reachable_from_screens()
    assert mounted("AppShell"), "모든 화면이 그리는 `AppShell` 조차 못 찾았다 — 추출이 낡았다."
    assert len(reachable) < len(_web_sources()), (
        "모든 파일이 닿는 것으로 나왔다 — 추적이 너무 넓다."
    )

    stranded: list[str] = []
    for surface in _SURFACES:
        for action in surface.wired:
            callers = _callers(surface, action)
            if callers and not any(caller in reachable for caller in callers):
                stranded.append(f"{surface.label}:{action} ← {callers}")
    assert not stranded, (
        "조치를 부르는 코드가 어떤 화면에서도 닿지 않는다: "
        + "; ".join(stranded)
        + " — 파일은 남아 있으니 다른 검사는 전부 통과한다."
    )


def test_the_closed_loop_actions_have_callers() -> None:
    """🔴 사고는 확인→종결→재개, 문의는 초안→기록→종결. 없으면 케이스가 영원히 열려 있다."""

    missing = {
        f"{surface.label}:{action}"
        for surface in _SURFACES
        for action in surface.wired
        if not _callers(surface, action)
    }
    assert not missing, (
        f"부르는 화면이 없는 조치: {sorted(missing)}. 백엔드·BFF·본문 검증은 전부 있는데 "
        "화면만 없는 상태로 돌아간 것이다."
    )


def test_the_unwired_actions_are_still_unwired() -> None:
    """🔒 아직 없는 화면을 **등재**한다. 생기면 이 단언이 빨개지고, 그때 지우면 된다."""

    appeared = {
        f"{surface.label}:{action}": surface.not_yet[action]
        for surface in _SURFACES
        for action in surface.not_yet
        if _callers(surface, action)
    }
    assert not appeared, (
        f"등재된 공백에 화면이 생겼다: {appeared}. 잘된 일이다 — `not_yet` 에서 지우고, "
        "그 조치의 실패 모양이 해소됐는지 확인하라."
    )


def test_the_allowlists_have_no_action_we_forgot_to_classify() -> None:
    """🔒 집합 차집합 — 허용목록에 새 조치가 생기면 분류를 강제한다.

    🔴 이름만 나열하면 **목록이 낡는다.** 허용목록에서 직접 읽어 대조하지 않으면,
       누가 새 조치를 열었을 때 이 파일은 아무 말도 하지 않는다.
    """

    for surface in _SURFACES:
        declared = _declared(surface)
        assert len(declared) >= surface.min_declared, (
            f"{surface.label}: 허용목록에서 {len(declared)}개만 읽었다 — 추출이 어긋났다"
        )
        unclassified = declared - set(surface.wired) - set(surface.not_yet)
        assert not unclassified, (
            f"{surface.label}: 분류되지 않은 조치 {sorted(unclassified)}. 화면이 부르면 "
            "`wired` 에, 아직이면 **이유와 함께** `not_yet` 에 등재하라."
        )
