"""사고 변경 경로 중 **무엇이 열렸고 무엇이 아직 닫혀 있는가** (PLAN_54 C7 Phase 3).

## 🔴 무엇이 있었나 (실측 2026-08-23)

사고 쓰기 경로가 **전부** 있었다 — 백엔드 라우트 6개, BFF catch-all 허용목록
(`INCIDENT_ACTIONS`), `featureMutation` 의 본문 검증 6종까지. 그런데 **부르는 화면이
0장**이라 점주는 사고를 볼 수만 있고 닫을 수 없었다. 사고는 접수만 되고 영원히 열려
있었다. 이 레포가 반복해 겪은 *"읽는 곳 16, 쓰는 곳 0"* 의 거울상이다.

## 🔒 왜 셋만 열고 나머지를 등재하는가

- `steps/{code}/complete` — 도메인이 **검토된 런북**을 요구한다
  (`incident.py:449` → `IllegalTransition("reviewed_runbook_required")` → 409).
  이 배포에는 런북이 없어 `runbookBlocker` 가 그 사실을 실어 보낸다. 화면을 만들면
  **100% 409** 다. ⚠️ 게다가 BFF 가 두 종류의 409 를 하나로 접으므로
  (`SAFE_UPSTREAM_STATUS`) 사용자에게 *"다른 사람이 먼저 바꿨습니다"* 라는 **틀린
  안내**가 나갔을 것이다.
- `facts` · `take-over` · `assign` — 조치가 아니라 **협업 어휘**다. 담당·인계 대상이
  될 사람 목록(구성원 명부)이 화면에 없으면 고를 수가 없다.
- `approval-request` — 승인 경계를 지나는 별도 걸음이다.

⇒ **공백을 문서가 아니라 단언으로 적는다.** 주의로는 재발을 못 막고, 문서는 상태가
   바뀔 때 갱신이 강제되지 않는다. 이 파일은 그 화면이 생기는 순간 빨개져서, 그때
   등재를 지우는 것이 그 작업의 일부가 되게 한다.
"""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_WEB = _ROOT / "web"
_CATCHALL = _WEB / "lib" / "manager-catchall-routes.ts"

_LINE_COMMENT = re.compile(r"//[^\n]*")
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)

#: 화면이 부르는 것이 확인된 조치 — **여기에 있으면 반드시 호출자가 있어야 한다.**
_WIRED = ("acknowledge", "manual-attestations", "reopen")

#: 아직 화면이 없는 조치와 **그 이유**. 🔒 이유 없이 이름만 넣지 않는다.
_NOT_YET: dict[str, str] = {
    "facts": "사실 추가는 협업 어휘다 — 누가 무엇을 확인했는지 고를 명부가 화면에 없다",
    "take-over": "인계 대상 사람 목록이 없다",
    "steps": "검토된 런북이 없으면 도메인이 409 로 막는다 (runbookBlocker)",
}


def _code(path: Path) -> str:
    """주석을 걷어낸 본문 — 설명문에 헛맞지 않게."""
    return _LINE_COMMENT.sub("", _BLOCK_COMMENT.sub("", path.read_text(encoding="utf-8")))


def _web_sources() -> dict[str, str]:
    """화면·컴포넌트·lib 본문(주석 제거). 🔒 라우트 핸들러(`web/app/api`)는 뺀다 —
    그쪽은 **문 자체**라, 포함하면 문이 있다는 사실이 곧 호출자로 세어진다."""

    sources: dict[str, str] = {}
    for folder in (_WEB / "app", _WEB / "components", _WEB / "lib"):
        for path in folder.rglob("*.ts*"):
            if (
                "/api/" in path.as_posix()
                or path.name.endswith(".test.ts")
                or path.name.endswith(".test.tsx")
            ):
                continue
            sources[path.relative_to(_ROOT).as_posix()] = _code(path)
    return sources


def _callers(action: str) -> list[str]:
    """`/api/incidents/…/<action>` 을 만드는 production 파일들."""
    pattern = re.compile(rf"/api/incidents/[^'\"`\s]*/{re.escape(action)}(?![\w-])")
    return sorted(name for name, source in _web_sources().items() if pattern.search(source))


def test_the_inventory_is_not_empty() -> None:
    """🔒 양성 대조 — 열거가 비면 아래 전부가 공허하게 통과한다."""

    sources = _web_sources()
    assert len(sources) >= 100, f"웹 소스를 {len(sources)}개만 찾았다 — 열거가 어긋났다"
    assert "/api/incidents/" in "".join(sources.values()), (
        "사고 경로를 만드는 코드가 하나도 없다 — 추출 패턴이 낡았거나 화면이 사라졌다"
    )


def test_the_closed_loop_actions_have_callers() -> None:
    """🔴 확인 → 종결 → 재개. 이 셋이 없으면 사고는 영원히 열려 있다."""

    missing = [action for action in _WIRED if not _callers(action)]
    assert not missing, (
        f"부르는 화면이 없는 사고 조치: {missing}. 백엔드·BFF·본문 검증은 전부 있는데 "
        "화면만 없는 상태로 돌아간 것이다 — 그러면 점주는 사고를 닫을 수 없다."
    )


def test_the_unwired_actions_are_still_unwired() -> None:
    """🔒 아직 없는 화면을 **등재**한다. 생기면 이 단언이 빨개지고, 그때 지우면 된다."""

    appeared = {action: _callers(action) for action in _NOT_YET if _callers(action)}
    assert not appeared, (
        f"등재된 공백에 화면이 생겼다: {appeared}. 잘된 일이다 — "
        f"`_NOT_YET` 에서 지우고, 그 조치의 실패 모양(사유: "
        f"{ {k: _NOT_YET[k] for k in appeared} })이 해소됐는지 확인하라."
    )


def test_the_allowlist_has_no_action_we_forgot_to_classify() -> None:
    """🔒 집합 차집합 — BFF 허용목록에 새 조치가 생기면 분류를 강제한다.

    🔴 이름만 나열하면 **목록이 낡는다.** 허용목록에서 직접 읽어 대조하지 않으면,
       누가 새 조치를 열었을 때 이 파일은 아무 말도 하지 않는다.
    """

    body = _code(_CATCHALL)
    match = re.search(r"const INCIDENT_ACTIONS = \{(?P<body>[^}]*)\}", body)
    assert match, "INCIDENT_ACTIONS 를 못 찾았다 — 이름이 바뀌었으면 이 센서도 옮겨라"
    declared = set(re.findall(r"'?([a-z][a-z-]*)'?\s*:", match.group("body")))
    # 단계 기록은 별도 분기(`steps/<code>/complete`)라 맵에 없다 — 손으로 더한다.
    declared.add("steps")

    assert len(declared) >= 6, f"허용목록에서 {len(declared)}개만 읽었다 — 추출이 어긋났다"
    unclassified = declared - set(_WIRED) - set(_NOT_YET)
    assert not unclassified, (
        f"분류되지 않은 사고 조치: {sorted(unclassified)}. 화면이 부르면 `_WIRED` 에, "
        "아직이면 **이유와 함께** `_NOT_YET` 에 등재하라."
    )
