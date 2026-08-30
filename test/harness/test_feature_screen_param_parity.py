"""웹 기능 화면이 상류에 **맞는 파라미터 이름**을 보내는가 (PLAN_49 M4 · D-2).

## 왜 이 센서인가 (실측 2026-08-17)

백엔드가 매장 식별자 질의명을 **두 표기로 섞어 쓴다**:

| 표기 | 경로 |
|---|---|
| `store_id` | `/v1/finance/margins` · `/v1/grants/matches` · `/v1/inventory/status` ·
              `/v1/growth/campaign-opportunities` |
| `storeId`  | `/v1/customer-cases` · `/v1/incidents` |

화면마다 손으로 적으면 한 곳은 반드시 틀리고, 증상은 **422** 다. 그런데 그 422 는 BFF·로더를
거치며 *"불러오지 못했습니다"* 로 뭉개져 **어느 이름이 틀렸는지 화면에 안 나온다** —
`test_bff_backend_path_parity` 가 잡는 "경로 없음"과 같은 부류이나, 그쪽은 **경로만** 본다.

그래서 웹 레지스트리(`web/lib/feature-screens.ts`)를 파싱해 FastAPI OpenAPI 와 대조한다.
이름을 바꾸는 쪽(백엔드)과 쓰는 쪽(웹)이 다른 언어·다른 스위트에 있어 서로 조용하다.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_REGISTRY = _ROOT / "web" / "lib" / "feature-screens.ts"

#: `{ feature: 'F05', ... }` 객체 리터럴 하나를 통째로 잡는다.
_ENTRY = re.compile(r"\{\s*(?://[^\n]*\n\s*)*feature:\s*'(?P<feature>F\d+)'.*?\n  \}", re.S)
_FIELD = re.compile(r"(?P<key>screen|href|upstream|storeParam|flag):\s*(?P<value>'[^']*'|null)")
_NEEDS_DATE = re.compile(r"needsDate:\s*(true|false)")


def _entries() -> list[dict[str, object]]:
    source = _REGISTRY.read_text(encoding="utf-8")
    body = source.split("FEATURE_SCREENS", 1)[1]
    out: list[dict[str, object]] = []
    for match in _ENTRY.finditer(body):
        chunk = match.group(0)
        entry: dict[str, object] = {"feature": match.group("feature")}
        for field in _FIELD.finditer(chunk):
            raw = field.group("value")
            entry[field.group("key")] = None if raw == "null" else raw.strip("'")
        needs = _NEEDS_DATE.search(chunk)
        entry["needsDate"] = bool(needs and needs.group(1) == "true")
        out.append(entry)
    return out


def _spec_paths() -> dict[str, dict[str, object]]:
    from src.infrastructure.api.main import create_app

    return create_app(readiness_probe=lambda: []).openapi()["paths"]


def test_the_registry_parses() -> None:
    """추출이 0건이면 아래가 **공허하게** 통과한다."""

    entries = _entries()
    assert len(entries) >= 6, f"레지스트리에서 {len(entries)}개만 읽었다 — 추출 패턴이 낡았다"
    assert {entry["feature"] for entry in entries} >= {"F05", "F06", "F07", "F08", "F09", "F10"}
    for entry in entries:
        assert entry.get("upstream"), entry
        assert entry.get("storeParam") in {"store_id", "storeId"}, entry


@pytest.mark.parametrize("entry", _entries(), ids=lambda e: str(e["feature"]))
def test_every_feature_screen_sends_the_parameters_the_backend_requires(
    entry: dict[str, object],
) -> None:
    upstream = str(entry["upstream"])
    paths = _spec_paths()
    assert upstream in paths, (
        f"{entry['feature']}: 웹이 `{upstream}` 을 부르는데 백엔드에 그 경로가 없다."
    )
    operation = paths[upstream].get("get")
    assert operation is not None, f"{entry['feature']}: `{upstream}` 에 GET 이 없다."

    required = {
        parameter["name"]
        for parameter in operation.get("parameters", [])
        if parameter.get("required")
    }
    sent = {str(entry["storeParam"])} | ({"date"} if entry["needsDate"] else set())

    missing = sorted(required - sent)
    assert not missing, (
        f"{entry['feature']}: `{upstream}` 이 요구하는 {missing} 를 웹이 보내지 않는다.\n"
        "백엔드는 422 를 주고 로더는 그걸 '불러오지 못했습니다'로 뭉갠다 — 화면에 원인이 안 뜬다.\n"
        f"`web/lib/feature-screens.ts` 의 storeParam/needsDate 를 고쳐라 "
        f"(현재 전송: {sorted(sent)})."
    )

    unknown = sorted(sent - {parameter["name"] for parameter in operation.get("parameters", [])})
    assert not unknown, (
        f"{entry['feature']}: `{upstream}` 이 모르는 파라미터 {unknown} 를 보낸다 — 표기가 틀렸다."
    )


def test_the_registry_flags_match_the_backend_gate() -> None:
    """레지스트리의 `flag` 가 실제 게이트와 같은가 — 없는 플래그를 지어내지 않는다."""

    from src.infrastructure.api.feature_flags import required_plan40_flag

    for entry in _entries():
        expected = required_plan40_flag("GET", str(entry["upstream"]))
        assert entry.get("flag") == expected, (
            f"{entry['feature']}: 레지스트리 flag={entry.get('flag')!r} ≠ 실제 {expected!r}"
        )


# ─────────────────────────────────────────────────────────────────────────────
# 상세 화면 — 위 검사가 보지 않던 **나머지 절반**
#
# 🔴 **같은 병이 상세 쪽에서 재발했다** (실측 2026-08-27). 위 검사는 목록 로더
#    (`loadFeatureView`)만 본다. 상세는 `CaseDetailShell` 이 `loadStoreScopedRead` 로 부르는데
#    그 로더는 질의명을 **레지스트리에서 읽지 않고 하드코딩**한다. 그래서 상세 라우트 하나가
#    `store_id` 를 요구하도록 바뀌자 `/store/grants/<id>` 가 통째로 **422** 가 됐다.
#
# ⚠️ 그 422 는 인가에 **닿기도 전**이라 *"식별자가 이상하다"* 처럼 읽힌다
#    (`[[4xx-without-reaching-authz]]`). 화면에는 "불러오지 못했습니다" 만 뜬다.
#
# 🔒 보내는 이름을 여기 적지 않는다 — **로더에서 읽는다.** 적는 순간 이 검사는 대조가
#    아니라 정의가 된다(`[[register-gaps-as-sensors]]`).
# ─────────────────────────────────────────────────────────────────────────────

_FEATURE_SERVER = _ROOT / "web" / "lib" / "feature-server.ts"
_APP = _ROOT / "web" / "app"

_STORE_SCOPED_READ = re.compile(
    r"export async function loadStoreScopedRead.*?new URLSearchParams\(\{(?P<query>[^}]*)\}\)",
    re.S,
)
_UPSTREAM_ATTR = re.compile(r'upstream="(?P<path>/v1/[^"]+)"')


def _strip_ts_comments(source: str) -> str:
    """🔒 설명은 대상 안에 산다 — 주석 속 `upstream="…"` 을 실물로 세지 않는다."""

    return re.sub(r"//[^\n]*", "", re.sub(r"/\*.*?\*/", "", source, flags=re.S))


def _store_scoped_query_names() -> frozenset[str]:
    match = _STORE_SCOPED_READ.search(_FEATURE_SERVER.read_text(encoding="utf-8"))
    assert match, (
        "`loadStoreScopedRead` 의 질의 조립을 못 읽었다 — 아래 검사가 공허해진다. "
        f"{_FEATURE_SERVER.name} 이 바뀌었으면 이 패턴을 고쳐라."
    )
    # `{ storeId }` 축약형과 `{ store_id: storeId }` 양쪽을 **키만** 집는다.
    return frozenset(
        part.split(":")[0].strip() for part in match.group("query").split(",") if part.strip()
    )


def _detail_upstreams() -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for page in sorted(_APP.rglob("page.tsx")):
        source = _strip_ts_comments(page.read_text(encoding="utf-8"))
        if "CaseDetailShell" not in source:
            continue
        for match in _UPSTREAM_ATTR.finditer(source):
            out.append((page.relative_to(_ROOT).as_posix(), match.group("path")))
    return out


def test_the_detail_loader_and_its_screens_parse() -> None:
    """🔒 **양성 대조.** 어느 한쪽이 0건이면 아래 대조는 전부 공허하게 통과한다."""

    names = _store_scoped_query_names()
    assert names, "로더가 보내는 질의명을 0개 읽었다"
    upstreams = _detail_upstreams()
    assert len(upstreams) >= 3, (
        f"`CaseDetailShell` 상류를 {len(upstreams)}개만 읽었다 — 추출 패턴이 낡았다"
    )


@pytest.mark.parametrize(
    ("page", "upstream"), _detail_upstreams(), ids=lambda value: str(value).split("/")[-1]
)
def test_every_detail_screen_sends_the_store_query_its_upstream_requires(
    page: str, upstream: str
) -> None:
    sent = _store_scoped_query_names()
    paths = _spec_paths()

    # `/v1/grants/opportunities` → `/v1/grants/opportunities/{opportunity_id}`.
    # 템플릿 세그먼트 **이름은 라우트마다 다르므로** 한 겹만 더 깊은 것을 고른다.
    depth = upstream.count("/") + 1
    candidates = [
        path
        for path in paths
        if path.startswith(upstream + "/{") and path.count("/") == depth and "get" in paths[path]
    ]
    assert candidates, f"{page}: 상류 `{upstream}/{{id}}` 에 해당하는 GET 이 백엔드에 없다."

    for path in candidates:
        parameters = paths[path]["get"].get("parameters", [])
        required = {
            parameter["name"]
            for parameter in parameters
            if parameter.get("required") and parameter.get("in") == "query"
        }
        missing = sorted(required - sent)
        assert not missing, (
            f"{page}: `{path}` 가 요구하는 질의 {missing} 를 `loadStoreScopedRead` 가 보내지 않는다"
            f" (보내는 것: {sorted(sent)}).\n"
            '→ 백엔드 쪽 이름을 상세 규약에 맞춰라: `Query(alias="storeId")`.\n'
            "  이 화면은 인가에 닿기도 전에 422 이고, 화면에는 원인이 안 뜬다."
        )

    # 🔒 **보내는 것을 전부 아느냐는 묻지 않는다.** 로더는 상류와 무관하게 늘 같은 이름을
    #    싣고, FastAPI 는 모르는 질의를 조용히 무시한다(`/v1/order-proposals/{id}` 가 그렇다).
    #    그것까지 실패로 만들면 이 센서가 **옳은 상태에서 빨개져** 사람이 센서를 끈다.
