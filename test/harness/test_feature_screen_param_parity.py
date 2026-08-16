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
