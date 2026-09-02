"""시연 정책이 쓰는 키가 **화면 어휘에 전부 있는가** (PLAN_56 Phase 4).

## 🔴 왜 이 파일이 있나

위임 정책의 `thresholds` 와 `a1_bundle_limits` 는 계약상 **자유 키**(`Mapping[str, int]`)다.
백엔드 어디에도 이 키를 소비하는 코드가 없다 — 즉 **정본이 두 곳으로 갈라져 있다**:

* 값을 만드는 곳 = `scripts/seed/seed_cheongsolro9_demo.py` (Python)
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
_SEED = _ROOT / "scripts" / "seed" / "seed_cheongsolro9_demo.py"
_VOCAB = _ROOT / "web" / "lib" / "feature-vocab.ts"
#: 역할 이름표의 단일 출처 (PLAN_59 Phase 8 · 리뷰 F-04).
_ROLE_LABEL = _ROOT / "web" / "lib" / "role-label.ts"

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


def _vocab_keys(source_file: Path, const_name: str) -> set[str]:
    """TS 사전 리터럴에서 키를 뽑는다.

    ⚠️ 못 찾으면 **빈 집합이 아니라 실패**다. 이름이 바뀌었는데 0개가 돌아오면 아래
       단언이 전부 공허하게 통과한다(`register-gaps-as-sensors`).

    🔴 파일이 `feature-vocab.ts` 로 **고정**돼 있었다. 라벨이 다른 파일로 옮겨 가면
       그 사실이 이 센서에게는 *사라진 것*으로 보인다 — 파일도 인자로 받는다.
    """
    source = source_file.read_text(encoding="utf-8")
    match = re.search(rf"const {const_name}: Record<[^>]+> = \{{(.*?)\n\}};", source, re.DOTALL)
    assert match is not None, f"{const_name} 사전을 못 찾았다 — 이름이 바뀌었나"
    return set(re.findall(r"^\s{2}([A-Za-z_][A-Za-z0-9_]*)\s*:", match.group(1), re.MULTILINE))


#: 🔴 값이 **문자열 하나**였다 (PLAN_59 Phase 8 · 리뷰 F-04 이전).
#:
#:    `escalation_chain` 의 라벨은 한때 `ESCALATION_ROLE_LABEL` 한 곳에 있었다. 역할
#:    이름표가 다섯 벌로 흩어진 것을 한 표(`ROLE_LABEL`)로 모으면서, 보고 순서에만
#:    있는 키(`manager`·`hq`)만 `feature-vocab.ts` 에 남고 겹치는 키는 단일 출처로
#:    내려갔다. 그러자 이 센서가 **이름을 못 찾아** 죽었다 — 지키던 문장
#:    (*시드 용어가 전부 한글 이름을 갖는다*)은 그대로 참인데도.
#:
#: 🔒 그래서 **출처를 여럿 받는다.** 이름 하나에 매어 두면 다음 재배치 때 또 죽는다
#:    ([[refactor-blinds-the-sensor]]).
_VOCAB_OF: dict[str, tuple[tuple[Path, str], ...]] = {
    "thresholds": ((_VOCAB, "POLICY_LIMIT"),),
    "a1_bundle_limits": ((_VOCAB, "POLICY_LIMIT"),),
    "digest_schedule": ((_VOCAB, "DIGEST_SCHEDULE_LABEL"),),
    "escalation_chain": (
        (_VOCAB, "ESCALATION_ONLY_LABEL"),
        (_ROLE_LABEL, "ROLE_LABEL"),
    ),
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
    known: set[str] = set()
    for source_file, const_name in _VOCAB_OF[field]:
        known |= _vocab_keys(source_file, const_name)
    missing = sorted(_seed_terms()[field] - known)
    where = " · ".join(f"{path.name} 의 {name}" for path, name in _VOCAB_OF[field])
    assert not missing, f"{field} 의 {missing} 에 한글 라벨이 없다 — {where} 에 추가하라"


def test_vocab_dictionaries_are_not_empty() -> None:
    """🔒 사전 쪽 양성 대조 — 정규식이 빗나가면 위 검사가 전부 통과한다."""
    for source_file, const_name, expected in (
        (_VOCAB, "POLICY_LIMIT", "margin_drop_pp"),
        (_VOCAB, "DIGEST_SCHEDULE_LABEL", "daily_09"),
        # 🔴 `ESCALATION_ROLE_LABEL` · `owner` 였다. 그 키는 단일 출처로 내려갔고
        #    보고 순서 전용 키만 여기 남는다(리뷰 F-04).
        (_VOCAB, "ESCALATION_ONLY_LABEL", "manager"),
        (_ROLE_LABEL, "ROLE_LABEL", "owner"),
    ):
        keys = _vocab_keys(source_file, const_name)
        assert expected in keys, f"{const_name} 에서 {expected} 를 못 뽑았다: {sorted(keys)}"
