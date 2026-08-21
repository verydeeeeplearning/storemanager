"""웹의 **라벨 표**가 백엔드 enum 정본과 같은 어휘를 쓰는지 고정한다 (PLAN_54 x3).

🔴 **왜 이 파일이 따로 생겼나** (2026-08-21). 아홉 묶음 중 다섯이 각자
   `test_feature_view_vocabulary_parity.py` 를 넓히겠다고 적었다. 그 파일은 웹이 **비교하는
   리터럴**(`data.x === '...'`)을 본다 — 다른 병이다. 여기서 보는 것은 웹이 **번역하는 키**
   (`const X_LABEL: Record<string, string>`)이고, 증상이 정반대다:

     비교 리터럴이 틀리면 → 분기가 한쪽으로 고정돼 **화면이 통째로** 빈다.
     라벨 키가 틀리면    → 그 값이 올 때만 **영문 은어가 한 줄** 샌다.

   뒤엣것은 화면이 정상으로 보이므로 아무도 모른다. 실측(2026-08-21):
   `LIST_STATE_LABEL` 이 `IncidentState` 6개 중 3개, `CustomerCaseState` 12개 중 2개만
   번역하고, 계약에 **없는 값 `mitigating` 을 지어냈다.**

🔒 **몫별로 센다.** 합계 하한(`len(all) >= 40`)은 한쪽이 늘고 한쪽이 줄면 상쇄되어
   무력하다 — 이 레포가 *"리팩터가 센서를 실명시킨다"* 에서 배운 것이다. 그래서 쌍마다
   백엔드 개수·웹 개수를 **정확히** 못박는다(`== N`). 계약이 늘면 이 숫자가 빨개지고,
   그때 **라벨과 숫자를 함께** 갱신하는 것이 그 작업의 일부가 된다.

🔒 **대조 대상을 센서가 재구성하지 않는다.** 백엔드는 AST 로, 웹은 소스 파일에서 읽는다.
   여기서 기대 목록을 손으로 적으면 검사가 아니라 정의가 된다.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]

_MANAGER_VO = _ROOT / "src" / "domain" / "value_objects" / "manager.py"
_INCIDENT = _ROOT / "src" / "domain" / "entities" / "incident.py"
_CUSTOMER_CASE = _ROOT / "src" / "domain" / "entities" / "customer_case.py"
_RUNTIME_CONTROL = _ROOT / "src" / "domain" / "interfaces" / "ports" / "runtime_control.py"
_MANAGER_CONTRACTS = _ROOT / "src" / "infrastructure" / "api" / "manager_contracts.py"

_CASE_LABELS = _ROOT / "web" / "lib" / "case-labels.ts"
_FEATURE_VIEWS = _ROOT / "web" / "lib" / "feature-views.ts"


# ─────────────────────────────────────────────────────────────────────────────
# 정본 추출 — 백엔드 StrEnum 값
# ─────────────────────────────────────────────────────────────────────────────
def _enum_values(path: Path, class_name: str) -> set[str]:
    """`class X(StrEnum): A = "a"` 의 **값**을 AST 로 읽는다.

    🔒 정규식으로 긁지 않는다 — 이 레포는 주석·docstring 안의 같은 문자열에 헛맞는
       문자열 센서를 이미 여러 번 만들었다. AST 는 주석을 보지 않는다.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef) or node.name != class_name:
            continue
        values: set[str] = set()
        for stmt in node.body:
            if isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Constant):
                if isinstance(stmt.value.value, str):
                    values.add(stmt.value.value)
        return values
    return set()


# ─────────────────────────────────────────────────────────────────────────────
# 대조 대상 추출 — 웹 라벨 표
# ─────────────────────────────────────────────────────────────────────────────
def _strip_ts_comments(source: str) -> str:
    """⚠️ 주석을 먼저 걷어낸다 — 이 레포의 주석에는 **틀렸던 옛 값**이 설명으로 인용된다."""
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    return re.sub(r"//[^\n]*", "", source)


def _label_map(path: Path, name: str) -> dict[str, str]:
    """`const NAME: Record<string, string> = { key: '값', … }` 를 읽는다."""
    source = _strip_ts_comments(path.read_text(encoding="utf-8"))
    match = re.search(rf"const\s+{name}\s*:\s*Record<string,\s*string>\s*=\s*\{{", source)
    if match is None:
        return {}

    depth = 0
    start = match.end() - 1
    body = ""
    for index in range(start, len(source)):
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
            if depth == 0:
                body = source[start + 1 : index]
                break

    entries: dict[str, str] = {}
    for key, value in re.findall(r"([A-Za-z_][A-Za-z0-9_]*)\s*:\s*\n?\s*'([^']*)'", body):
        entries[key] = value
    return entries


# ─────────────────────────────────────────────────────────────────────────────
# 쌍 정의
# ─────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Pair:
    """한 라벨 표와 그것이 번역해야 하는 백엔드 enum 들."""

    label: str
    web_file: Path
    web_map: str
    web_size: int
    """🔒 몫별 하한 — 정확히 이 개수여야 한다. 합계로 세면 상쇄되어 무력하다."""
    required: tuple[tuple[Path, str, int], ...]
    """(파일, enum 이름, **그 enum 의 값 개수**) — 전부 라벨이 있어야 한다."""
    permitted: tuple[tuple[Path, str, int], ...] = field(default=())
    """웹 표에 있어도 되지만 **없어도 되는** 출처(다른 봉투에서 흘러올 수 있는 값)."""


_PAIRS: tuple[Pair, ...] = (
    Pair(
        label="케이스 주의도 (UserAttention)",
        web_file=_CASE_LABELS,
        web_map="ATTENTION_LABEL",
        web_size=4,
        required=((_MANAGER_VO, "UserAttention", 4),),
    ),
    Pair(
        label="케이스 생애주기 (CaseLifecycle)",
        web_file=_CASE_LABELS,
        web_map="LIFECYCLE_LABEL",
        web_size=10,
        required=((_MANAGER_VO, "CaseLifecycle", 10),),
    ),
    Pair(
        label="실행 상태 (ExecutionStatus)",
        web_file=_CASE_LABELS,
        web_map="EXECUTION_LABEL",
        web_size=15,
        required=((_MANAGER_VO, "ExecutionStatus", 15),),
    ),
    Pair(
        label="상태 근거 (StatusBasis)",
        web_file=_CASE_LABELS,
        web_map="BASIS_LABEL",
        web_size=6,
        required=((_MANAGER_VO, "StatusBasis", 6),),
    ),
    Pair(
        label="행동 위험도 (ActionRiskTier)",
        web_file=_CASE_LABELS,
        web_map="RISK_TIER_LABEL",
        web_size=5,
        required=((_RUNTIME_CONTROL, "ActionRiskTier", 5),),
    ),
    Pair(
        label="목록 종류 (IncidentType · CustomerCaseType)",
        web_file=_FEATURE_VIEWS,
        web_map="LIST_KIND_LABEL",
        web_size=8,
        required=(
            (_INCIDENT, "IncidentType", 6),
            (_CUSTOMER_CASE, "CustomerCaseType", 2),
        ),
    ),
    Pair(
        # 🔴 실측으로 **여기서** 결함이 나왔다. 두 상태기계를 한 표가 번역하는데
        #    각각 절반도 못 덮고 있었고, 계약에 없는 `mitigating` 이 섞여 있었다.
        label="목록 상태 (IncidentState · CustomerCaseState)",
        web_file=_FEATURE_VIEWS,
        web_map="LIST_STATE_LABEL",
        web_size=21,
        required=(
            (_INCIDENT, "IncidentState", 6),
            (_CUSTOMER_CASE, "CustomerCaseState", 12),
        ),
        # `parseListView` 는 `state` 가 없으면 `severity` 로 떨어진다. 그 봉투도
        # 사람 말로 떨어져야 하지만, 두 요약 DTO 는 `state` 를 항상 실어 보내므로
        # **요구하지 않고 허용만** 한다.
        permitted=((_MANAGER_VO, "CaseSeverity", 5),),
    ),
    Pair(
        label="실행 범위 (EffectCapability)",
        web_file=_FEATURE_VIEWS,
        web_map="EFFECT_LABEL",
        web_size=5,
        required=((_MANAGER_VO, "EffectCapability", 5),),
    ),
)


def _required_values(pair: Pair) -> set[str]:
    values: set[str] = set()
    for path, name, expected in pair.required:
        members = _enum_values(path, name)
        assert len(members) == expected, (
            f"{pair.label}: 정본 {name} 이 {expected}개일 줄 알았는데 {len(members)}개다. "
            f"계약이 바뀌었으면 **라벨 표와 이 숫자를 함께** 갱신하라 — 숫자만 고치면 "
            f"새 값이 영문으로 샌다."
        )
        values |= members
    return values


def _allowed_values(pair: Pair) -> set[str]:
    values = _required_values(pair)
    for path, name, expected in pair.permitted:
        members = _enum_values(path, name)
        assert len(members) == expected, (
            f"{pair.label}: 허용 출처 {name} 이 {expected}개가 아니라 {len(members)}개다."
        )
        values |= members
    return values


# ─────────────────────────────────────────────────────────────────────────────
# 검사
# ─────────────────────────────────────────────────────────────────────────────
def test_every_label_map_is_extracted() -> None:
    """🔒 공허한 통과 방지 — 아래 두 검사는 집합 연산이라 추출이 0건이면 그냥 통과한다."""
    for pair in _PAIRS:
        entries = _label_map(pair.web_file, pair.web_map)
        assert len(entries) == pair.web_size, (
            f"{pair.label}: `{pair.web_map}` 이 {pair.web_size}개일 줄 알았는데 "
            f"{len(entries)}개를 읽었다 ({sorted(entries)}). 표가 바뀌었으면 이 숫자도 "
            f"함께 바꾼다 — 몫별로 세지 않으면 한쪽이 줄어도 합계가 가려 준다."
        )


def test_web_does_not_invent_values_the_backend_never_sends() -> None:
    """지어낸 키는 **영원히 죽은 분기**다 — 그런 값은 오지 않으므로 아무도 못 알아챈다."""
    for pair in _PAIRS:
        web = set(_label_map(pair.web_file, pair.web_map))
        invented = web - _allowed_values(pair)
        assert not invented, (
            f"{pair.label}: 웹 `{pair.web_map}` 에 계약에 없는 키가 있다: {sorted(invented)}. "
            f"이 키는 절대 매칭되지 않으므로 번역한 셈이 아니다."
        )


def test_every_contract_value_has_a_korean_label() -> None:
    """번역이 빠진 값은 **그 값이 올 때만** 영문 은어로 샌다 — 화면은 정상으로 보인다."""
    for pair in _PAIRS:
        entries = _label_map(pair.web_file, pair.web_map)
        untranslated = _required_values(pair) - set(entries)
        assert not untranslated, (
            f"{pair.label}: 계약값 {sorted(untranslated)} 에 라벨이 없다. "
            f"이 값이 오는 순간 `{pair.web_map}` 은 원문을 그대로 화면에 흘린다."
        )


def test_labels_are_actually_korean() -> None:
    """라벨 자리에 원문을 복사해 두면 위 두 검사는 통과하고 화면은 그대로 영문이다."""
    hangul = re.compile(r"[가-힣]")
    for pair in _PAIRS:
        for key, value in _label_map(pair.web_file, pair.web_map).items():
            assert hangul.search(value), (
                f"{pair.label}: `{key}` 의 라벨 '{value}' 에 한글이 없다 — "
                f"키를 그대로 옮겨 적은 것이 아닌지 확인하라."
            )


def test_the_sensor_catches_an_invented_key_and_a_missing_label() -> None:
    """🔒 양성 대조 — 집합 차집합은 추출이 죽으면 조용히 통과한다. 두 방향 다 증명한다."""
    lifecycle = _enum_values(_MANAGER_VO, "CaseLifecycle")
    assert lifecycle, "정본 추출이 죽었다"

    # ① 지어낸 키 방향: 계약에 없는 값은 차집합에 남는다.
    assert {"mitigating"} - lifecycle == {"mitigating"}, (
        "'mitigating' 이 계약에 생겼다면 이 양성 대조를 다른 값으로 바꿔라"
    )
    # ② 빠진 라벨 방향: 라벨 표에서 하나를 빼면 차집합에 남는다.
    labels = set(_label_map(_CASE_LABELS, "LIFECYCLE_LABEL"))
    assert labels, "웹 추출이 죽었다"
    assert lifecycle - (labels - {"resolved"}) == {"resolved"}


def _inline_dict_key_values(path: Path, function: str, key: str) -> set[str]:
    """`def <function>(…): … {"<key>": "a" if c else "b"} …` 의 **문자열 값**을 AST 로 읽는다.

    ⚠️ 모든 계약값이 `StrEnum` 인 것은 아니다. 재고 품목 상태는 응답을 만드는 자리에서
       조건식으로 **인라인 생성**된다. 정본이 없다고 대조를 포기하면 그 표만 센서 밖에
       남는데, 하필 이 값은 *"판단 불가"* 와 *"발주 제안 가능"* 을 가르는 자리다.

    🔒 함수로 범위를 좁힌다 — 같은 파일의 다른 엔드포인트(`get_order_proposal`)가
       `proposal_ready` 를 **다른 뜻으로** 쓰고 `legacy_unversioned` 를 함께 낸다.
       파일 전체를 긁으면 그 값이 섞여 들어와 대조가 조용히 넓어진다.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or node.name != function:
            continue
        values: set[str] = set()
        for inner in ast.walk(node):
            if not isinstance(inner, ast.Dict):
                continue
            for dict_key, dict_value in zip(inner.keys, inner.values, strict=True):
                if not (isinstance(dict_key, ast.Constant) and dict_key.value == key):
                    continue
                for leaf in ast.walk(dict_value):
                    if isinstance(leaf, ast.Constant) and isinstance(leaf.value, str):
                        values.add(leaf.value)
        return values
    return set()


def test_inventory_item_state_labels_match_what_the_endpoint_emits() -> None:
    """재고 품목 상태는 `StrEnum` 이 아니라 응답 조립부에서 인라인으로 만들어진다."""
    backend = _inline_dict_key_values(
        _ROOT / "src" / "infrastructure" / "api" / "internal_operations.py",
        "inventory_status",
        "status",
    )
    assert backend == {"blocked", "proposal_ready"}, (
        f"`inventory_status()` 가 내는 상태가 {sorted(backend)} 로 바뀌었다. "
        f"`INVENTORY_STATE_LABEL` 을 함께 갱신하라."
    )

    web = _label_map(_FEATURE_VIEWS, "INVENTORY_STATE_LABEL")
    assert len(web) == 2, f"`INVENTORY_STATE_LABEL` 이 2개가 아니라 {len(web)}개다: {sorted(web)}"
    assert set(web) == backend, (
        f"재고 품목 상태 어휘가 어긋났다 — 웹 {sorted(web)} vs 백엔드 {sorted(backend)}"
    )


def test_completion_status_gap_is_registered_not_forgotten() -> None:
    """🔒 **공백을 센서로 등재한다.** `completion_status` 는 계약이 `str` 이라 대조할 정본이
    없다 — 그래서 위 표에 넣지 못했다. 문서에 적으면 잊히므로 여기 단언으로 남긴다.

    누군가 `Literal[...]` 로 좁히는 날 이 검사가 빨개지고, 그때 `COMPLETION_LABEL` 을
    위 `_PAIRS` 로 옮기는 것이 그 작업의 일부가 된다.
    """
    tree = ast.parse(_MANAGER_CONTRACTS.read_text(encoding="utf-8"))
    annotations = [
        node.annotation
        for node in ast.walk(tree)
        if isinstance(node, ast.AnnAssign)
        and isinstance(node.target, ast.Name)
        and node.target.id == "completion_status"
    ]
    assert len(annotations) == 1, "completion_status 선언이 하나가 아니다 — 표면이 갈렸다"
    assert isinstance(annotations[0], ast.Name) and annotations[0].id == "str", (
        "completion_status 가 더 이상 맨 `str` 이 아니다. 정본이 생겼으니 "
        "`COMPLETION_LABEL` 을 `_PAIRS` 에 등재하고 이 검사를 지워라."
    )
