"""OKF conformance 검증 — permissive 소비 모델 (PLAN_01 Phase 7 · SPEC §6.5 · 진단 B).

conformance의 단 하나의 hard rule: frontmatter가 parse되고 `type`이 비어있지 않을 것(§9).
미지 type/필드/broken link는 **거부하지 않는다**(permissive) — warning으로만 수집한다.
pyyaml 의존 없이 단순 `key: value` frontmatter만 파싱한다(thin adapter 원칙).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_FENCE = "---"
# `[[concept_id]]` 위키링크 — validate(링크 추출)·backlinks(역인덱스) 공용 SSOT.
LINK_PATTERN = re.compile(r"\[\[([^\]]+)\]\]")


@dataclass(frozen=True)
class OKFConformance:
    ok: bool
    type: str
    frontmatter: dict[str, str]
    body: str
    links: tuple[str, ...] = ()
    warnings: tuple[str, ...] = field(default_factory=tuple)


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """`---` 펜스 사이의 단순 `key: value`를 dict로, 나머지를 body로 분리."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != _FENCE:
        return {}, text
    fm: dict[str, str] = {}
    body_start = len(lines)
    for i in range(1, len(lines)):
        if lines[i].strip() == _FENCE:
            body_start = i + 1
            break
        if ":" in lines[i]:
            key, _, value = lines[i].partition(":")
            fm[key.strip()] = value.strip()
    return fm, "\n".join(lines[body_start:])


def validate_concept(text: str) -> OKFConformance:
    """conformance 검증. type 비면 ok=False, 그 외는 permissive(미지 type/필드/broken link)."""
    fm, body = parse_frontmatter(text)
    concept_type = fm.get("type", "").strip()
    links = tuple(LINK_PATTERN.findall(body))
    if not concept_type:
        return OKFConformance(
            ok=False,
            type="",
            frontmatter=fm,
            body=body,
            links=links,
            warnings=("type이 비어있음 — conformance 위반(§9)",),
        )
    # permissive: 미지 type/필드/broken link는 거부하지 않고 통과(소비 모델).
    return OKFConformance(ok=True, type=concept_type, frontmatter=fm, body=body, links=links)
