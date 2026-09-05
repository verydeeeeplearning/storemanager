"""제품 SPEC 의 capability 표가 **서버 소유 카탈로그**와 같은 것을 말하는가 (2026-09-05).

## 🔴 무엇이 어긋나 있었나

`docs/specs/TECH_SPEC.md` 는 capability 표에서 `exe01` 을 **최대위험 R2**, 판단 방식
`outer_graph, typed_model` 로 적었다. 실물은 `R3` 이고 `bounded_inner_agent` 가 더 있다
(`src/domain/services/capability_catalog.py`, PLAN_58 Phase 6.6 에서 2026-08-26 에 올렸고
그 이유가 코드 주석에 남아 있다).

이 어긋남은 **권한을 넓은 쪽이 아니라 좁은 쪽으로 잘못 적는다.** 문서를 믿으면 exe01 이
집행 도구(`agent_execute`, R3)를 쥘 수 없다고 읽고, 실제로 도는 bounded inner agent 를
없는 것으로 계산한다. `AGENTS.md` 의 문서 충돌 위계는 `docs/specs` 를 포트 패키지보다
**위**에 두므로, 충돌을 만난 사람과 에이전트는 낡은 쪽을 근거로 삼는다.

## 🔒 이 센서가 보는 것

표를 지우지 않고 **묶는다.** 표는 사람이 SPEC 을 읽을 때 한눈에 보는 값이라 지우면 그 값을
찾는 비용이 늘어난다. 대신 카탈로그를 정본으로 두고 표가 그것과 같은지 확인한다.

⚠️ 표에 없는 열(도구 목록·비용)은 보지 않는다. 여기서 잡는 것은 *"권위를 정하는 두 값"*
   (최대위험 등급과 판단 방식)이 두 자리에서 같은가 하나다.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.domain.services.capability_catalog import CAPABILITY_CATALOG  # noqa: E402

_SPEC = _ROOT / "docs" / "specs" / "TECH_SPEC.md"

# `| `id` | 기능 | 용도 | 데이터등급 | 최대위험 | 판단 방식 |`
_ROW = re.compile(r"^\|\s*`(\w+)`\s*\|([^|]*)\|([^|]*)\|([^|]*)\|([^|]*)\|([^|]*)\|")


def _catalog() -> dict[str, tuple[str, frozenset[str]]]:
    definitions = (
        CAPABILITY_CATALOG.values() if hasattr(CAPABILITY_CATALOG, "values") else CAPABILITY_CATALOG
    )
    found: dict[str, tuple[str, frozenset[str]]] = {}
    for definition in definitions:
        capability_id = getattr(definition, "capability_id", None) or definition.id
        tier = str(definition.max_risk_tier).split(".")[-1]
        found[capability_id] = (tier, frozenset(definition.decision_modes))
    return found


def _spec_rows() -> dict[str, tuple[str, frozenset[str]]]:
    """SPEC 표의 `최대위험`·`판단 방식` 두 열만 읽는다.

    🔒 굵게 표시(`**R4**`)는 강조일 뿐 값이 아니므로 벗긴다.
    """
    found: dict[str, tuple[str, frozenset[str]]] = {}
    for line in _SPEC.read_text(encoding="utf-8").splitlines():
        match = _ROW.match(line)
        if match is None:
            continue
        tier = re.sub(r"[^A-Za-z0-9]", "", match.group(5))
        modes = frozenset(
            token.strip() for token in match.group(6).replace("**", "").split(",") if token.strip()
        )
        found[match.group(1)] = (tier, modes)
    return found


def test_both_sides_are_actually_read() -> None:
    """🔒 양성 대조. 한쪽이 비면 아래 규칙이 공허하게 통과한다."""
    catalog = _catalog()
    rows = _spec_rows()
    assert len(catalog) >= 10, f"카탈로그를 {len(catalog)}개만 읽었다"
    assert len(rows) >= 10, (
        f"SPEC 표를 {len(rows)}행만 읽었다. 표 형식이 바뀌었으면 이 파서를 고쳐라"
    )
    assert "exe01" in catalog and "exe01" in rows, "양쪽에서 같은 id 를 못 찾는다"


def test_the_row_parser_reads_the_two_columns_that_grant_authority() -> None:
    """🔒 음성·양성 대조. 파서가 값을 못 읽으면 비교가 늘 참이 된다."""
    row = "| `zz01` | F01 | x | internal | **R4** | outer_graph, **typed_model** |"
    parsed = _ROW.match(row)
    assert parsed is not None, "표준 행 형식을 못 읽는다"
    tier = re.sub(r"[^A-Za-z0-9]", "", parsed.group(5))
    modes = {t.strip() for t in parsed.group(6).replace("**", "").split(",") if t.strip()}
    assert tier == "R4", f"굵게 표시를 벗기지 못한다: {tier!r}"
    assert modes == {"outer_graph", "typed_model"}, f"판단 방식을 못 가른다: {modes}"
    assert _ROW.match("| 그냥 문장이다 |") is None, "표가 아닌 줄을 행으로 읽는다"


def test_the_spec_table_grants_exactly_what_the_catalog_grants() -> None:
    """🚨 **정본 RED**: 두 자리가 서로 다른 권한을 말하면 안 된다.

    🔴 실측(2026-09-05). `exe01` 이 문서에서 `R2`/2종, 코드에서 `R3`/3종이었다. 코드가
       2026-08-26 에 올렸고 문서가 따라오지 않았다. 문서 충돌 위계가 `docs/specs` 를 위에
       두므로, 이 어긋남은 **낡은 쪽이 이기는** 형태다.
    """
    catalog = _catalog()
    rows = _spec_rows()

    divergent: list[str] = []
    for capability_id in sorted(set(catalog) & set(rows)):
        code_tier, code_modes = catalog[capability_id]
        doc_tier, doc_modes = rows[capability_id]
        if code_tier != doc_tier or code_modes != doc_modes:
            divergent.append(
                f"{capability_id}: 코드 {code_tier}/{sorted(code_modes)} "
                f"vs 문서 {doc_tier}/{sorted(doc_modes)}"
            )

    assert not divergent, (
        f"SPEC 표와 카탈로그가 다른 권한을 말한다: {divergent}. "
        "정본은 `src/domain/services/capability_catalog.py` 다. 표를 코드에 맞춰라."
    )


def test_neither_side_knows_a_capability_the_other_does_not() -> None:
    """🔒 한쪽에만 있는 id 는 위 비교가 조용히 건너뛴다.

    표에서 행을 지우면 그 capability 의 어긋남은 영원히 보이지 않는다.
    """
    catalog = set(_catalog())
    rows = set(_spec_rows())
    only_code = sorted(catalog - rows)
    only_doc = sorted(rows - catalog)
    assert not only_code, f"카탈로그에만 있고 SPEC 표에 없는 capability: {only_code}"
    assert not only_doc, f"SPEC 표에만 있고 카탈로그에 없는 capability: {only_doc}"
