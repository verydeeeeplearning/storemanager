"""웹 BFF가 프록시하는 상류 경로가 백엔드에 실제로 존재하는가 (PLAN_47 Phase 0.3).

## 왜 이 센서인가

웹 대시보드는 브라우저에서 백엔드를 직접 부르지 않는다. Next Route Handler(BFF)가
`STOREOS_API_URL` 뒤의 FastAPI로 프록시한다. 두 표면은 **다른 레포 영역·다른 언어·다른
테스트 스위트**에 있어서, 한쪽이 경로를 바꿔도 다른 쪽은 조용하다.

틀어졌을 때의 증상이 특히 나쁘다. 없는 경로로 프록시하면 백엔드가 404를 주고, BFF는
그것을 `manager_upstream_404`라는 **일반 오류로 감싼다**(`manager-bff.ts`의
`SAFE_UPSTREAM_STATUS`). 화면에는 "요청을 처리하지 못했습니다"만 뜬다 — 경로가 틀렸다는
사실이 어디에도 드러나지 않는다.

## 이 센서가 대신하지 못하는 것

경로 **존재**만 본다. 스키마·권한·응답 형태는 보지 않는다. 실제로 데이터가 흐르는지는
백엔드가 뜬 상태의 스모크가 필요하다(Phase 0.2). 다만 그 스모크는 실 Supabase 자격증명이
있어야 돌고, 이 센서는 **지금 당장 CI에서** 돈다 — 그래서 둘 다 필요하다.

## 동적 디스패치

BFF에는 세그먼트 자체가 변수인 경로가 둘 있다. 이들은 BFF가 허용목록으로 검증한 뒤
프록시하므로, 여기서도 그 허용목록으로 **펼쳐서** 대조한다. 허용목록이 소스에서 사라지면
`test_dynamic_dispatch_allowlists_still_exist`가 먼저 실패한다 — 목록이 낡은 채로
대조가 헐거워지는 것을 막는다.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_WEB_APP = _ROOT / "web" / "app"
_MANAGER_BFF = _ROOT / "web" / "lib" / "manager-bff.ts"
_SCHEDULE_ROUTE = _ROOT / "web" / "app" / "api" / "schedules" / "[[...operation]]" / "route.ts"

_PATH_LITERAL = re.compile(r"path: *['\"`](?P<path>/v1[^'\"`]*)['\"`]")
#: catch-all 허용목록 모듈은 경로를 `path:` 명명인자가 아니라 **반환값**으로 만든다.
#: 그래서 위 패턴이 못 본다 — 실제로 2026-08-17 M6.4 리팩터에서 GET 3건이 여기로 옮겨가며
#: 이 센서가 **실패 없이 조용히 3건 줄었다**(2499→2496). 이동은 삭제처럼 보이지 않는다.
_ALLOWLIST_MODULE = _ROOT / "web" / "lib" / "manager-catchall-routes.ts"
_UPSTREAM_LITERAL = re.compile(r"['\"`](?P<path>/v1/[^'\"`\s]*)['\"`]")
#: 주석에는 **주입 예시** 같은 존재하지 않는 경로가 들어 있다. 코드만 본다.
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT = re.compile(r"^\s*//.*$", re.M)
#: 허용목록 맵 — `_case_commands()` 와 같은 방식으로 동적 세그먼트를 펼친다.
_ACTION_MAP = re.compile(r"const (?P<name>\w+) *= *\{(?P<body>[^}]*)\} *as const")
#: `ManagerCaseCommand` union 리터럴 — `| 'acknowledge'` 꼴
_CASE_COMMANDS = re.compile(r"export type ManagerCaseCommand *=(?P<body>.*?);", re.S)
_QUOTED = re.compile(r"'([a-z-]+)'")
#: `parts[0] === 'cycles' ? 'cycles' : ...` — 근무표 리소스 허용목록
_SCHEDULE_RESOURCES = re.compile(r"parts\[0\] === '([a-z]+)'")


def _segments(path: str) -> tuple[str, ...]:
    """경로를 세그먼트 튜플로. 파라미터(`{x}`·`${x}`)는 `*`로 접는다."""

    out: list[str] = []
    for segment in path.strip("/").split("/"):
        if segment.startswith("{") or segment.startswith("$") or "${" in segment:
            out.append("*")
        else:
            out.append(segment)
    return tuple(out)


def _case_commands() -> frozenset[str]:
    match = _CASE_COMMANDS.search(_MANAGER_BFF.read_text(encoding="utf-8"))
    return frozenset(_QUOTED.findall(match.group("body"))) if match else frozenset()


def _schedule_resources() -> frozenset[str]:
    return frozenset(_SCHEDULE_RESOURCES.findall(_SCHEDULE_ROUTE.read_text(encoding="utf-8")))


def _dynamic_expansions() -> dict[str, tuple[str, frozenset[str]]]:
    """세그먼트 **자체**가 변수인 자리 → (변수명, BFF가 통과시키는 값들).

    변수명을 함께 들고 있는 이유: 그 세그먼트가 항상 마지막인 것이 아니다.
    `/v1/schedules/${resource}/${id}`에서 펼칠 자리는 **가운데**다(처음에 마지막으로
    가정했다가 이 센서가 자기 자신의 오류로 빨개졌다).
    """

    return {
        "/v1/manager/cases/${caseId}/${command}": ("command", _case_commands()),
        "/v1/schedules/${resource}/${id}": ("resource", _schedule_resources()),
        # catch-all 허용목록(M6.4)의 액션 맵. 라우트에 인라인이던 시절엔 `path:` 형태가
        # 아니어서 이 센서가 **한 번도 보지 못했다** — 모듈로 떼면서 비로소 대조된다.
        "/v1/grants/dossiers/${caseId}/${action}": ("action", _action_values("DOSSIER_ACTIONS")),
        "/v1/order-proposals/${proposalId}/${action}": (
            "action",
            _action_values("ORDER_ACTIONS"),
        ),
        "/v1/incidents/${incidentId}/${joined}": ("joined", _action_values("INCIDENT_ACTIONS")),
    }


def _expanded(path: str, variable: str, value: str) -> tuple[str, ...] | None:
    """`${variable}` 세그먼트를 `value`로 치환한 세그먼트 튜플."""

    raw = path.strip("/").split("/")
    for index, segment in enumerate(raw):
        if segment == f"${{{variable}}}":
            return _segments(path)[:index] + (value,) + _segments(path)[index + 1 :]
    return None


def _allowlist_source() -> str:
    raw = _ALLOWLIST_MODULE.read_text(encoding="utf-8")
    return _LINE_COMMENT.sub("", _BLOCK_COMMENT.sub("", raw))


def _allowlist_paths() -> frozenset[str]:
    return frozenset(_UPSTREAM_LITERAL.findall(_allowlist_source()))


def _action_values(name: str) -> frozenset[str]:
    match = _ACTION_MAP.search(_allowlist_source()[_allowlist_source().index(f"const {name}") :])
    if match is None or match.group("name") != name:
        return frozenset()
    return frozenset(re.findall(r"^\s*'?([a-z][a-z-]*)'?:", match.group("body"), re.M))


def _bff_paths() -> frozenset[str]:
    paths: set[str] = set()
    for route in _WEB_APP.rglob("route.ts"):
        if route.name.endswith(".test.ts"):
            continue
        paths |= set(_PATH_LITERAL.findall(route.read_text(encoding="utf-8")))
    return frozenset(paths) | _allowlist_paths()


def _backend_segments() -> frozenset[tuple[str, ...]]:
    from src.infrastructure.api.main import create_app

    # ⚠️ `app.routes`를 직접 훑지 마라. 이 FastAPI 버전은 include된 라우터를 경로가 없는
    # `_IncludedRouter`로 감싸서, 순진하게 세면 157개가 11개로 보인다(2026-08-16 실측 —
    # 실제로 그렇게 잘못 읽고 "백엔드에 라우트가 없다"는 오진을 했다). OpenAPI가 정본이다.
    spec = create_app(readiness_probe=lambda: []).openapi()
    return frozenset(_segments(path) for path in spec["paths"])


def test_the_inventories_are_not_empty() -> None:
    """양쪽 열거가 비면 아래 대조가 **공허하게** 통과한다."""

    bff, backend = _bff_paths(), _backend_segments()
    assert len(bff) >= 40, f"BFF 상류 경로를 {len(bff)}개만 찾았다 — 추출 패턴이 어긋났나?"
    assert len(backend) >= 50, f"백엔드 경로를 {len(backend)}개만 찾았다 — 열거 방식이 어긋났나?"
    # 🔒 허용목록 모듈을 따로 센다. 전체 합계만 보면 한쪽이 줄고 다른 쪽이 늘 때 상쇄된다 —
    #    실제로 M6.4 리팩터에서 라우트 쪽이 3건 줄었는데 합계 하한(30)에 걸리지 않았다.
    assert len(_allowlist_paths()) >= 9, (
        f"catch-all 허용목록에서 {len(_allowlist_paths())}개만 찾았다 — 추출 패턴이 낡았다"
    )


def test_dynamic_dispatch_allowlists_still_exist() -> None:
    """허용목록이 사라지면 동적 경로 대조가 조용히 헐거워진다."""

    for path, (variable, values) in _dynamic_expansions().items():
        assert values, f"{path}의 허용목록을 소스에서 찾지 못했다 — 패턴이 낡았다"
        assert _expanded(path, variable, "probe") is not None, (
            f"{path}에 `${{{variable}}}` 세그먼트가 없다 — 경로가 바뀌었다"
        )


@pytest.mark.parametrize("path", sorted(_bff_paths()))
def test_every_bff_upstream_path_exists_on_the_backend(path: str) -> None:
    backend = _backend_segments()
    expansions = _dynamic_expansions().get(path)

    if expansions:
        variable, values = expansions
        missing = sorted(
            value for value in values if _expanded(path, variable, value) not in backend
        )
        assert not missing, (
            f"BFF가 `{path}`로 프록시하는데 백엔드에 없는 값이 있다: {missing}\n"
            "백엔드는 404를 주고 BFF는 그걸 일반 오류로 감싸므로 화면에서 원인이 안 보인다."
        )
        return

    assert _segments(path) in backend, (
        f"BFF가 `{path}`로 프록시하는데 백엔드에 그 경로가 없다.\n"
        "백엔드가 404 → BFF가 `manager_upstream_404`로 감싼다 → 화면에는 일반 오류만 뜬다.\n"
        "라우터 경로를 바꿨다면 웹 BFF도 같은 PR에서 바꿔라."
    )
