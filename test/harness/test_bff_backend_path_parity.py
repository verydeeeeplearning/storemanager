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
from functools import lru_cache
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_WEB_APP = _ROOT / "web" / "app"
#: 🔴 2026-08-23: 상류 경로가 라우트 파일에만 있지 않다. 운영(F02) BFF 는 허용목록을
#:    순수 함수로 꺼냈고(테스트가 가장 쉬운 방어라서), 그 순간 이 센서의 재고가
#:    **조용히 6건 줄었다.** 몫별 하한이 그것을 잡았다 — 합계 하한이었으면 통과했다.
#:    ⇒ 허용목록을 파일로 꺼내는 것은 옳은 방향이므로, 센서가 그 자리를 따라간다.
_WEB_ALLOWLISTS = (
    _ROOT / "web" / "lib" / "operation-routes.ts",
    _ROOT / "web" / "lib" / "onboarding-routes.ts",
    _ROOT / "web" / "lib" / "agent-execution-route.ts",
)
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

    # Query parameters are not path segments; their schema is checked by BFF/API tests.
    path = path.split("?", 1)[0]
    out: list[str] = []
    for segment in path.strip("/").split("/"):
        if segment.startswith("{") or segment.startswith("$") or "${" in segment:
            out.append("*")
        else:
            out.append(segment)
    return tuple(out)


def test_query_interpolation_does_not_turn_a_literal_route_into_a_path_parameter() -> None:
    assert _segments("/v1/operations/standards/head?${allowed}") == (
        "v1",
        "operations",
        "standards",
        "head",
    )
    assert _segments("/v1/operations/missing-head?${allowed}") not in _backend_segments()


def _case_commands() -> frozenset[str]:
    match = _CASE_COMMANDS.search(_MANAGER_BFF.read_text(encoding="utf-8"))
    return frozenset(_QUOTED.findall(match.group("body"))) if match else frozenset()


def _schedule_resources_from_source(source: str) -> frozenset[str]:
    assignment = re.search(r"const resource\s*=\s*(?P<body>[^;]+);", source)
    return (
        frozenset(_SCHEDULE_RESOURCES.findall(assignment.group("body")))
        if assignment
        else frozenset()
    )


def _schedule_resources() -> frozenset[str]:
    return _schedule_resources_from_source(_SCHEDULE_ROUTE.read_text(encoding="utf-8"))


def test_literal_self_confirmation_branch_is_not_a_dynamic_resource_value() -> None:
    source = "if (parts[0] === 'confirmations') return '/v1/schedules/confirmations/me'; "
    source += (
        "const resource = parts[0] === 'cycles' ? 'cycles' : "
        "parts[0] === 'drafts' ? 'drafts' : null;"
    )
    assert _schedule_resources_from_source(source) == frozenset({"cycles", "drafts"})
    assert "/v1/schedules/confirmations/me" in _bff_paths()
    assert _segments("/v1/schedules/confirmations/me") in _backend_segments()
    # A newly interpolated resource is still discovered, and cannot match an absent backend route.
    absent = _schedule_resources_from_source(
        "const resource = parts[0] === 'absent' ? 'absent' : null;"
    )
    assert absent == frozenset({"absent"})
    assert (
        _expanded("/v1/schedules/${resource}/${id}", "resource", "absent")
        not in _backend_segments()
    )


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


@lru_cache(maxsize=1)
def _route_sources() -> tuple[str, ...]:
    sources = [route for route in _WEB_APP.rglob("route.ts") if not route.name.endswith(".test.ts")]
    sources.extend(path for path in _WEB_ALLOWLISTS if path.exists())
    return tuple(
        _LINE_COMMENT.sub("", _BLOCK_COMMENT.sub("", path.read_text(encoding="utf-8")))
        for path in sources
    )


@lru_cache(maxsize=1)
def _named_paths() -> frozenset[str]:
    """`path: '/v1/...'` 명명인자 형태."""

    paths: set[str] = set()
    for source in _route_sources():
        paths |= set(_PATH_LITERAL.findall(source))
    return frozenset(paths)


@lru_cache(maxsize=1)
def _positional_paths() -> frozenset[str]:
    """헬퍼에 **자리인자**로 넘기는 상류 경로.

    🔴 이 센서는 오래 `path:` 명명인자만 봤다. 그런데 `proxyFeaturePost(request, '/v1/…')`
       처럼 **자리인자로 넘기는 라우트가 20건**이었다 — 전체 라우트 상류의 3분의 1이
       한 번도 대조된 적이 없었다(2026-08-22 실측). 없는 경로로 프록시해도 백엔드 404 를
       BFF 가 일반 오류로 감싸므로, 화면에는 원인이 전혀 드러나지 않는다.
    """

    paths: set[str] = set()
    for source in _route_sources():
        paths |= set(_UPSTREAM_LITERAL.findall(source))
    return frozenset(paths) - _named_paths()


def _static(paths: frozenset[str]) -> frozenset[str]:
    return frozenset(path for path in paths if "${" not in path)


#: 자리인자 + **동적 세그먼트**라 아직 대조하지 못하는 경로.
#:
#: 🔒 문서가 아니라 목록으로 등재한다. `_segments()` 는 `${x}` 를 `*` 로 접는데 백엔드
#:    쪽 대응 경로는 마지막 칸이 리터럴(`/resolve` 등)이라 그냥 대조하면 **거짓 실패**가
#:    난다. 제대로 대조하려면 `_dynamic_expansions()` 처럼 BFF 허용목록을 읽어 펼쳐야
#:    한다. 그전까지 이 목록이 크기를 고정해, 새 동적 경로가 조용히 늘지 않게 한다.
_UNCHECKED_DYNAMIC = frozenset(
    {
        "/v1/attendance/corrections/${correctionId}/${action}",
        "/v1/customer-cases/${caseId}/${raw.action}",
        "/v1/grants/${opportunityId}/dossiers",
        # PLAN68 U03: 대화 ID 를 경로에 싣는 두 경로. 공용 헬퍼에 자리인자로 넘긴다.
        "/v1/manager/conversations/${conversationId}",
        "/v1/manager/conversations/${conversationId}/messages",
        # PLAN70 Phase 6: 완료 확인 기록. 위 두 경로와 같은 공용 헬퍼에 자리인자로 넘긴다.
        # 백엔드 경로는 생성 타입(`/v1/manager/cases/{case_id}/completion-attestation`)이 고정한다.
        "/v1/manager/cases/${caseId}/completion-attestation",
        # PLAN70 Phase 7.6: 반복 책임 상세·중지. 위 경로와 같은 공용 헬퍼에 자리인자로 넘긴다.
        # 백엔드 경로는 생성 타입(`/v1/manager/responsibilities/{responsibility_id}`)이 고정한다.
        "/v1/manager/responsibilities/${id}",
        "/v1/manager/responsibilities/${id}/stop",
        "/v1/growth/campaign-opportunities/${opportunityId}/plans",
        # 🔴 2026-08-23: 운영 세션 5경로가 이 목록에서 **내려갔다.** 허용목록을
        #    `lib/operation-routes.ts` 로 꺼내면서 `path:` 명명인자 형태가 됐고,
        #    명명인자는 `_bff_paths()` 에 **통째로** 들어가 실제로 대조된다.
        #    즉 이 목록이 줄어든 것은 커버리지 **증가**다(줄었다고 다 좋은 것은 아니므로
        #    적어 둔다 — 다음 사람이 "왜 사라졌지" 를 묻지 않게).
        "/v1/onboarding/stores/${storeId}/${action}",
        "/v1/operations/sessions/${sessionId}",
        "/v1/operations/templates/${parts[1]}/versions",
        # 🔴 2026-08-23 (C6 Phase 5): 근무표 쓰기 2경로가 이 목록에서 **내려갔다.**
        #    `proxyFeaturePostAt` 로 `path:` 명명인자가 되면서 실제로 대조된다 —
        #    변수가 id 이고 마지막 칸이 리터럴이라 원래부터 대조 가능한 모양이었고,
        #    자리인자로 쓴 것이 그 사실을 가리고 있었을 뿐이다.
        #    (`.../cycles/${cycleId}/drafts` · `.../drafts/${draftId}/approval-request`)
    }
)

# These routes validate their UUID; the remaining segments can be checked directly.
_CHECKED_ID_PATHS = frozenset(
    {
        "/v1/manager/questions/${noteId}/reply",
        "/v1/manager/conversations/${id}/activity",
        "/v1/manager/feedback/${id}/reply",
        "/v1/manager/agent-executions/${id}",
        "/v1/manager/agent-executions/${id}/stop",
        "/v1/manager/agent-executions/${id}/resume",
    }
)


@lru_cache(maxsize=1)
def _bff_paths() -> frozenset[str]:
    return _named_paths() | _static(_positional_paths()) | _allowlist_paths() | _CHECKED_ID_PATHS


@lru_cache(maxsize=1)
def _backend_segments() -> frozenset[tuple[str, ...]]:
    """🔴 **캐시가 없으면 이 함수가 스위트를 삼킨다** (실측 2026-08-22).

    `create_app().openapi()` 는 앱 전체를 조립하고 스펙을 생성한다. 아래 대조 테스트가
    경로마다 parametrize 돼 있어 캐시 없이는 **앱을 50번 넘게 다시 만든다.**
    `--durations` 실측에서 이 한 테스트가 **1,724초**(harness 전체의 89%)였다.
    """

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
    assert len(_allowlist_paths()) >= 7, (
        f"catch-all 허용목록에서 {len(_allowlist_paths())}개만 찾았다 — 추출 패턴이 낡았다"
    )
    # 🔒 몫별 하한 — 합계만 보면 한쪽이 늘고 다른 쪽이 줄 때 상쇄된다.
    assert len(_named_paths()) >= 35, (
        f"`path:` 명명인자 형태를 {len(_named_paths())}개만 찾았다 — 추출 패턴이 낡았다"
    )
    assert len(_static(_positional_paths())) >= 10, (
        f"자리인자 형태를 {len(_static(_positional_paths()))}개만 찾았다 — "
        "헬퍼 시그니처가 바뀌었나? 이 몫이 0이 되어도 합계 하한은 통과한다"
    )


def test_positional_upstream_paths_are_actually_checked() -> None:
    """양성 대조 — 자리인자 경로가 실제로 대조 대상에 들어갔는가.

    🔴 `proxyFeaturePost(request, '/v1/finance/menu-costs', …)` 는 이 센서가 오래
       보지 못하던 모양이다. 추출이 다시 눈멀면 위 하한이 먼저 터지지만, 하한을 통과한
       채 **대조 집합에는 안 들어가는** 실수(예: `_bff_paths()` 에서 합치는 것을 빠뜨림)는
       하한이 못 잡는다.
    """

    checked = _bff_paths()
    for probe in ("/v1/finance/menu-costs", "/v1/finance/margin-observations"):
        assert probe in checked, f"{probe} 가 대조 대상에 없다 — 추출은 됐는데 합쳐지지 않았다"


def test_remote_execution_paths_are_checked_including_the_stream_helper() -> None:
    for path in (
        "/v1/manager/agent-executions",
        "/v1/manager/agent-executions/${id}",
        "/v1/manager/agent-executions/${id}/stop",
        "/v1/manager/agent-executions/${id}/resume",
        "/v1/manager/agent-executions/${id}/events",
    ):
        assert path in _bff_paths() and path not in _UNCHECKED_DYNAMIC
        assert _segments(path) in _backend_segments()


def test_the_unchecked_dynamic_list_matches_the_source() -> None:
    """🔒 아직 대조하지 못하는 동적 경로가 **조용히 늘지 않게** 크기를 고정한다."""

    assert _CHECKED_ID_PATHS <= _positional_paths(), "checked ID route disappeared from source"
    found = _positional_paths() - _static(_positional_paths()) - _CHECKED_ID_PATHS
    assert found == _UNCHECKED_DYNAMIC, (
        "자리인자 동적 경로 목록이 소스와 다르다.\n"
        f"새로 생김: {sorted(found - _UNCHECKED_DYNAMIC)}\n"
        f"사라짐: {sorted(_UNCHECKED_DYNAMIC - found)}\n"
        "새 동적 경로를 추가했다면 `_dynamic_expansions()` 에 허용목록을 함께 등록해 "
        "실제로 대조하거나, 못 하는 이유를 적고 이 목록에 넣어라."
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
