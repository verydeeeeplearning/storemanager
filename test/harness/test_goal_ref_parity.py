"""`goal:<slug>` 어휘가 백엔드가 실제로 만드는 것과 같은지 고정한다 (PLAN_54 C1 Phase 2).

🔴 케이스 상세의 **첫 필드**가 `goal:daily-store-operations` 로 떠 있었다. 브리핑 카드를
   눌러 들어온 사람이 가장 먼저 읽는 줄이다.

🔒 **웹 라벨 표가 정본을 앞서지도 뒤처지지도 않아야 한다.**
   · 뒤처지면(백엔드에 있는데 라벨이 없으면) 그 케이스만 영문으로 샌다.
   · 앞서면(라벨은 있는데 백엔드가 안 만들면) 죽은 분기라 번역한 셈이 아니다.

⚠️ **정본을 AST 로 읽는다.** `goal_ref="…"` 는 문자열 상수이므로 키워드 인자의 값에서
   직접 뽑는다. 정규식으로 파일을 긁으면 주석·docstring 안의 같은 문자열에 헛맞는다 —
   이 레포는 그 실수를 반복해 기록해 뒀다.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_SRC = _ROOT / "src"
_OPERATION_SESSION = _SRC / "domain" / "entities" / "operation_session.py"
_GOAL_LABELS = _ROOT / "web" / "lib" / "goal-labels.ts"

# 🔒 f-string 으로 조립되는 자리. AST 로는 조각만 보이므로 **어떤 enum 이 붙는지**를
#    여기 적고, 그 enum 값은 다시 AST 로 읽는다. 손으로 적는 것은 "무엇이 붙는가"
#    하나뿐이고, 붙는 값 자체는 정본에서 온다.
_TEMPLATED = (("goal:operation-session:", _OPERATION_SESSION, "OperationKind"),)


def _enum_values(path: Path, class_name: str) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            return {
                stmt.value.value
                for stmt in node.body
                if isinstance(stmt, ast.Assign)
                and isinstance(stmt.value, ast.Constant)
                and isinstance(stmt.value.value, str)
            }
    return set()


_SEED = _ROOT / "scripts" / "seed" / "seed_franchise_demo.py"

# 🔴 **시드만 만드는 목표.** `goal:daily-store-operations` 는 `src/` 어디에서도 나오지
#    않는다(2026-08-21 실측) — 시연에서 가장 많이 열리는 카드의 목표인데 production
#    projection 중 그것을 세우는 것이 없다. 시드는 `FeatureCaseProjection` 을 직접
#    조립해 심기 때문이다.
#
# 🔒 **공백을 센서로 등재한다.** 문서에 적으면 잊히고, 그냥 canon 에 합치면 "시드만
#    만든다"는 사실이 사라진다. 아래 검사가 이 목록을 **정확히** 대조하므로, production
#    이 이 목표를 세우기 시작하면 목록이 줄어야 하고 그때 빨개진다.
_SEED_ONLY = frozenset({"goal:daily-store-operations"})


def _goal_refs_in(root: Path) -> set[str]:
    """`goal:` 로 시작하는 **문자열 상수**를 AST 로 모은다."""
    refs: set[str] = set()
    paths = root.rglob("*.py") if root.is_dir() else [root]
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if node.value.startswith("goal:") and "{" not in node.value:
                    refs.add(node.value)
    return refs


def _production_goal_refs() -> set[str]:
    refs = _goal_refs_in(_SRC)
    for prefix, path, enum_name in _TEMPLATED:
        members = _enum_values(path, enum_name)
        assert members, f"{enum_name} 을 읽지 못했다 — 센서가 공허하다"
        refs |= {f"{prefix}{value}" for value in members}
        # 조각(`goal:operation-session:`)은 완성된 ref 가 아니므로 뺀다.
        refs.discard(prefix)
    return refs


#: 🔴 **웹이 만드는 목표** (PLAN_54 C9 Phase 6). 이 레포에서 목표는 언제나 백엔드가
#: 세웠는데, 준비실만 예외다 — `grants.py:1445` 는 `goal_ref` 를 패턴만 검증하고 호출자가
#: 준 값을 그대로 저장한다. 그래서 생산자가 `web/lib/dossier-actions.ts` 다.
#: 🔒 canon 에 조용히 합치지 않고 여기 적어 둔다. 백엔드가 이 목표를 세우기 시작하면
#:    아래 검사가 빨개져 목록을 줄이라고 말한다 — 시드 예외와 같은 규약이다.
_WEB_ORIGINATED: dict[str, Path] = {
    "goal:grant-application-preparation": _ROOT / "web" / "lib" / "dossier-actions.ts",
}


def _expanded_goal_refs() -> set[str]:
    """**화면에 실제로 도달할 수 있는** 목표 전부 = production + 우리 시드 + 웹이 만드는 것.

    ⚠️ 시드는 제품이 아니지만 **같은 화면에 뜬다.** 어휘를 production 으로만 좁히면
       시연에서만 영문이 뜨고, 그 실패는 제품 결함처럼 보인다.
    """
    return _production_goal_refs() | _goal_refs_in(_SEED) | set(_WEB_ORIGINATED)


def test_the_web_originated_goal_is_still_web_originated() -> None:
    """🔒 등재가 낡지 않게 붙든다.

    ① 그 파일이 실제로 그 문자열을 만들고 있는가 — 아니면 죽은 등재다.
    ② 백엔드가 같은 목표를 세우기 시작했는가 — 그러면 예외가 아니라 canon 이다.
    """
    for ref, path in _WEB_ORIGINATED.items():
        source = path.read_text(encoding="utf-8")
        assert f"'{ref}'" in source, f"`{path.name}` 이 더 이상 `{ref}` 를 만들지 않는다."
        assert ref not in _production_goal_refs(), (
            f"백엔드가 `{ref}` 를 세우기 시작했다 — 예외 목록에서 빼라."
        )


def _web_goal_labels() -> dict[str, str]:
    source = _GOAL_LABELS.read_text(encoding="utf-8")
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    source = re.sub(r"//[^\n]*", "", source)
    match = re.search(r"const\s+GOAL_LABEL\s*:\s*Record<string,\s*string>\s*=\s*\{", source)
    assert match, "`GOAL_LABEL` 표를 찾지 못했다 — 센서가 공허하다"

    depth, start, body = 0, match.end() - 1, ""
    for index in range(start, len(source)):
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
            if depth == 0:
                body = source[start + 1 : index]
                break
    return dict(re.findall(r"'(goal:[^']+)'\s*:\s*'([^']*)'", body))


def _web_goal_prefix_labels() -> dict[str, str]:
    """원천 ID를 붙여 만드는 목표의 접두어 표(`GOAL_PREFIX_LABEL`).

    🔒 PLAN_70 6.9: native 마감 Case 는 `goal:grant-deadline:<원천 UUID>` 를 세운다. AST 로는
       f-string 의 조각(`goal:grant-deadline:`)만 보이고, 붙는 값이 enum 이 아니라 ID 이므로
       `_TEMPLATED` 처럼 펼칠 수 없다. 따라서 조각 자체를 접두어 표와 대조한다.
    """
    source = _GOAL_LABELS.read_text(encoding="utf-8")
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    source = re.sub(r"//[^\n]*", "", source)
    match = re.search(
        r"const\s+GOAL_PREFIX_LABEL\s*:\s*Record<string,\s*string>\s*=\s*\{([^}]*)\}", source
    )
    assert match, "`GOAL_PREFIX_LABEL` 표를 찾지 못했다 — 센서가 공허하다"
    return dict(re.findall(r"'(goal:[^']+)'\s*:\s*'([^']*)'", match.group(1)))


def _all_web_goal_labels() -> dict[str, str]:
    return {**_web_goal_labels(), **_web_goal_prefix_labels()}


def test_id_suffixed_fragments_and_prefix_labels_match() -> None:
    """🔒 `:` 로 끝나는 조각은 접두어 표에만, 접두어 표의 키는 조각으로만 있어야 한다."""
    fragments = {ref for ref in _expanded_goal_refs() if ref.endswith(":")}
    assert "goal:grant-deadline:" in fragments, "native 마감 목표 조각을 읽지 못했다"
    assert fragments == set(_web_goal_prefix_labels())
    assert not {ref for ref in _web_goal_labels() if ref.endswith(":")}


def test_the_canon_is_not_empty() -> None:
    """🔒 공허한 통과 방지 — 아래 두 검사는 집합 차집합이다."""
    refs = _expanded_goal_refs()
    assert len(refs) >= 9, f"정본에서 goal ref 를 {len(refs)}개밖에 못 읽었다: {sorted(refs)}"
    assert "goal:operation-session:open" in refs, "f-string 조립 확장이 죽었다"
    assert _web_goal_labels(), "웹 라벨 표 추출이 죽었다"


def test_every_goal_the_backend_makes_has_a_korean_label() -> None:
    untranslated = _expanded_goal_refs() - set(_all_web_goal_labels())
    assert not untranslated, (
        f"라벨이 없는 목표: {sorted(untranslated)}. 이 케이스를 열면 상세의 **첫 줄**이 "
        f"영문 ref 로 뜬다 — 브리핑에서 눌러 들어온 사람이 가장 먼저 읽는 자리다."
    )


def test_web_does_not_invent_goals(  # noqa: D103 - 제목이 곧 설명이다
) -> None:
    invented = set(_all_web_goal_labels()) - _expanded_goal_refs()
    assert not invented, (
        f"백엔드가 만들지 않는 목표에 라벨이 달려 있다: {sorted(invented)}. 죽은 분기다."
    )


def test_labels_are_korean_sentences() -> None:
    hangul = re.compile(r"[가-힣]")
    for ref, label in _all_web_goal_labels().items():
        assert hangul.search(label), f"`{ref}` 의 라벨 '{label}' 에 한글이 없다"


def test_the_sensor_catches_a_missing_label() -> None:
    """🔒 양성 대조 — 추출이 죽으면 차집합이 조용히 비어 통과한다."""
    refs = _expanded_goal_refs()
    labels = set(_all_web_goal_labels())
    assert refs - (labels - {"goal:daily-store-operations"}) == {"goal:daily-store-operations"}


def test_which_goals_only_the_seed_makes_is_registered_not_forgotten() -> None:
    """🔒 **공백을 센서로 등재한다** (PLAN_54 C1 Phase 2 실측).

    시연에서 가장 많이 열리는 카드의 목표(`goal:daily-store-operations`)를 세우는
    production projection 이 **없다.** 시드가 `FeatureCaseProjection` 을 직접 조립해
    심기 때문이다. 즉 그 카드는 제품이 스스로 만들 수 없는 모양이다.

    ⚠️ 이것을 canon 에 조용히 합치면 그 사실이 사라진다. 목록으로 못박아 두면
    production 이 그 목표를 세우기 시작하는 날 **이 검사가 빨개져** 목록을 줄이라고 한다.
    """
    seeded = _goal_refs_in(_SEED)
    assert seeded, "시드에서 goal ref 를 하나도 못 읽었다 — 센서가 공허하다"

    actually_seed_only = seeded - _production_goal_refs()
    assert actually_seed_only == set(_SEED_ONLY), (
        f"시드만 만드는 목표 목록이 바뀌었다. 지금 {sorted(actually_seed_only)} · "
        f"등재된 것 {sorted(_SEED_ONLY)}. 줄었다면 production 이 그 목표를 세우기 "
        f"시작한 것이니 목록에서 빼라. 늘었다면 시드가 제품이 못 만드는 모양을 또 심은 "
        f"것이니, 시연에서만 보이는 화면을 만드는 중인지 확인하라."
    )


def test_unknown_goals_keep_their_raw_ref_instead_of_vanishing() -> None:
    """`grants.py:1445` 는 **호출자가 준** `goal_ref` 를 그대로 저장한다(패턴 검증만 한다).

    즉 어휘 밖의 값이 화면에 도달할 수 있다. 그때 빈칸으로 두면 *목표가 없는 케이스*처럼
    보이므로, 라벨러는 원문을 남겨야 한다.
    """
    source = _GOAL_LABELS.read_text(encoding="utf-8")
    assert "${ref}" in source, (
        "`goalLabel` 이 모르는 값의 원문을 남기지 않는다 — 어휘 밖 목표가 조용히 사라진다."
    )
