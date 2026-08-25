"""시연 정책이 쓰는 키가 **화면 어휘에 전부 있는가** (PLAN_56 Phase 4).

## 🔴 왜 이 파일이 있나

위임 정책의 `thresholds` 와 `a1_bundle_limits` 는 계약상 **자유 키**(`Mapping[str, int]`)다.
백엔드 어디에도 이 키를 소비하는 코드가 없다 — 즉 **정본이 두 곳으로 갈라져 있다**:

* 값을 만드는 곳 = `scripts/seed_cheongsolro9_demo.py` (Python)
* 뜻을 붙이는 곳 = `web/lib/feature-vocab.ts` (TypeScript)

한쪽만 고치면 **시연 화면에 영문 키가 그대로 뜬다**. `margin_drop_pp` 같은 문자열이
대표 앞 화면에 박히는 것이 정확히 이 실패의 모습이다.

## 🔒 센서는 경계 양쪽에 닿는 언어에 둔다

이 레포는 *"센서가 경계를 못 넘는다"* 를 이미 겪었다 — 목록은 TS 인데 분류기가 Python 이라
약속한 센서가 **존재할 수 없었다**. pytest 는 두 파일을 다 텍스트로 읽을 수 있으므로
여기가 그 자리다.

## 🔒 선언된 목록을 믿지 않는다

키 목록을 시드에 상수로 적어 두고 그것을 대조하면 **세 번째 정본**이 생기고, 목록이
본문과 어긋나는 순간 센서는 어긋난 목록을 통과시킨다(`sync-list-cannot-count-itself`).
그래서 여기서는 시드의 **실제 요청 본문**을 AST 로 훑어 키를 모은다.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_SEED = _ROOT / "scripts" / "seed_cheongsolro9_demo.py"
_VOCAB = _ROOT / "web" / "lib" / "feature-vocab.ts"

#: 정책 요청 본문에서 **키 이름이 곧 어휘**인 필드.
_MAPPING_FIELDS = ("thresholds", "a1_bundle_limits")
#: 정책 요청 본문에서 **값이 곧 어휘**인 필드.
_LIST_FIELDS = ("digest_schedule", "escalation_chain")


def _seed_policy_bodies() -> list[ast.Dict]:
    """`seed_policies()` 안의 정책 요청 본문(dict 리터럴)만 모은다."""
    tree = ast.parse(_SEED.read_text(encoding="utf-8"))
    function = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "seed_policies"
    )
    return [
        node
        for node in ast.walk(function)
        if isinstance(node, ast.Dict)
        and any(isinstance(key, ast.Constant) and key.value == "scope_kind" for key in node.keys)
    ]


def _entry(body: ast.Dict, field: str) -> ast.expr | None:
    for key, value in zip(body.keys, body.values, strict=True):
        if isinstance(key, ast.Constant) and key.value == field:
            return value
    return None


def _seed_terms() -> dict[str, set[str]]:
    """시드가 실제로 쓰는 어휘 — 필드별로 모은다."""
    terms: dict[str, set[str]] = {field: set() for field in _MAPPING_FIELDS + _LIST_FIELDS}
    for body in _seed_policy_bodies():
        for field in _MAPPING_FIELDS:
            value = _entry(body, field)
            if isinstance(value, ast.Dict):
                terms[field].update(
                    key.value
                    for key in value.keys
                    if isinstance(key, ast.Constant) and isinstance(key.value, str)
                )
        for field in _LIST_FIELDS:
            value = _entry(body, field)
            if isinstance(value, ast.List):
                terms[field].update(
                    item.value
                    for item in value.elts
                    if isinstance(item, ast.Constant) and isinstance(item.value, str)
                )
    return terms


def _vocab_keys(const_name: str) -> set[str]:
    """`feature-vocab.ts` 의 사전 리터럴에서 키를 뽑는다.

    ⚠️ 못 찾으면 **빈 집합이 아니라 실패**다. 이름이 바뀌었는데 0개가 돌아오면 아래
       단언이 전부 공허하게 통과한다(`register-gaps-as-sensors`).
    """
    source = _VOCAB.read_text(encoding="utf-8")
    match = re.search(rf"const {const_name}: Record<[^>]+> = \{{(.*?)\n\}};", source, re.DOTALL)
    assert match is not None, f"{const_name} 사전을 못 찾았다 — 이름이 바뀌었나"
    return set(re.findall(r"^\s{2}([A-Za-z_][A-Za-z0-9_]*)\s*:", match.group(1), re.MULTILINE))


_VOCAB_OF = {
    "thresholds": "POLICY_LIMIT",
    "a1_bundle_limits": "POLICY_LIMIT",
    "digest_schedule": "DIGEST_SCHEDULE_LABEL",
    "escalation_chain": "ESCALATION_ROLE_LABEL",
}


def test_seed_writes_policies_worth_reading() -> None:
    """양성 대조 — 시드가 한도를 하나도 안 쓰면 아래 단언이 전부 공허하다."""
    terms = _seed_terms()
    assert len(_seed_policy_bodies()) >= 4, "정책 본문을 못 뽑았다 — 시드 구조가 바뀌었나"
    assert len(terms["thresholds"]) >= 3, terms["thresholds"]
    assert terms["a1_bundle_limits"], "묶음 상한이 비었다 — 화면의 그 칸이 영원히 빈다"
    assert terms["digest_schedule"], terms["digest_schedule"]


@pytest.mark.parametrize("field", _MAPPING_FIELDS + _LIST_FIELDS)
def test_every_seeded_term_has_a_korean_label(field: str) -> None:
    """🔴 사전에 없는 키를 시드가 쓰면 **시연 화면에 영문이 뜬다.**"""
    missing = sorted(_seed_terms()[field] - _vocab_keys(_VOCAB_OF[field]))
    assert not missing, (
        f"{field} 의 {missing} 에 한글 라벨이 없다 — "
        f"web/lib/feature-vocab.ts 의 {_VOCAB_OF[field]} 에 추가하라"
    )


def test_vocab_dictionaries_are_not_empty() -> None:
    """🔒 사전 쪽 양성 대조 — 정규식이 빗나가면 위 검사가 전부 통과한다."""
    for const_name, expected in (
        ("POLICY_LIMIT", "margin_drop_pp"),
        ("DIGEST_SCHEDULE_LABEL", "daily_09"),
        ("ESCALATION_ROLE_LABEL", "owner"),
    ):
        keys = _vocab_keys(const_name)
        assert expected in keys, f"{const_name} 에서 {expected} 를 못 뽑았다: {sorted(keys)}"
