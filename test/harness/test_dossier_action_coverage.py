"""준비실 조치가 **부를 수 있는 것만** 그리는가 (PLAN_54 C9 Phase 6).

세 가지를 함께 고정한다. 셋 다 *"화면은 할 수 있다고 하는데 백엔드는 아니다"* 라는 같은
병의 다른 얼굴이다 — 이 레포는 동의 철회에서 100% 실패하는 버튼을 만든 적이 있다.

① **동의의 모양** — `create_dossier` 는 `purpose='grant_application_preparation' AND
   channel='product' AND status='granted'` 인 본인 동의를 요구한다. 기존 동의 화면은
   `channel: 'web'` 을 쓰므로, 그것을 그대로 재사용하면 동의는 저장되는데 준비 시작은
   **영원히 거부**된다. 그리고 화면에는 *"권한이 없습니다"* 로만 보인다.

② **조치 덮개** — 봉투가 주는 조치(`available_actions`) 하나하나가 *구현됐거나*
   **왜 못 하는지 등재**돼 있어야 한다. 빠뜨리면 그 조치만 조용히 사라지고, 사라진
   버튼은 아무 신호도 내지 않는다.

③ **에이전트 공백** — 준비실의 `dossier_researching`·`artifacts` 는 tick 안의 조사
   생산자가 채운다. 그 생산자가 고르는 조건과 우리가 만드는 준비실의 모양이 어긋나면,
   준비는 만들어지는데 **영원히 조사되지 않는다.**
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

from test.support.composition_source import composition_source

_ROOT = Path(__file__).resolve().parents[2]
_GRANTS_PY = _ROOT / "src" / "infrastructure" / "api" / "grants.py"
_PRODUCER_PY = _ROOT / "src" / "infrastructure" / "agents" / "dossier_producer.py"
_PROFILE_PY = _ROOT / "src" / "domain" / "services" / "grant_profile_facts.py"
_ACTIONS_TS = _ROOT / "web" / "lib" / "dossier-actions.ts"

#: 봉투가 주지만 **화면이 부를 수 없는** 조치와 그 이유.
_UNSUPPORTED: dict[str, str] = {}


def _ts(path: Path) -> str:
    """주석을 걷어낸 TS 본문 — 설명문에 헛맞지 않게."""
    source = path.read_text(encoding="utf-8")
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    return re.sub(r"//[^\n]*", "", source)


def _sql_literals(function: str) -> set[str]:
    """그 함수가 실행하는 SQL 문자열 조각 전부(주석은 AST 가 보지 않는다)."""
    tree = ast.parse(_GRANTS_PY.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or node.name != function:
            continue
        return {
            inner.value
            for inner in ast.walk(node)
            if isinstance(inner, ast.Constant) and isinstance(inner.value, str)
        }
    return set()


def _offered_actions() -> set[str]:
    tree = ast.parse(_GRANTS_PY.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or node.name != "_dossier_envelope":
            continue
        found: set[str] = set()
        for inner in ast.walk(node):
            if (
                isinstance(inner, ast.Call)
                and isinstance(inner.func, ast.Attribute)
                and inner.func.attr == "append"
                and isinstance(inner.func.value, ast.Name)
                and inner.func.value.id == "actions"
            ):
                for arg in inner.args:
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        found.add(arg.value)
        return found
    return set()


def _supported_actions() -> set[str]:
    body = _ts(_ACTIONS_TS)
    match = re.search(r"SUPPORTED_ACTIONS\s*=\s*\[(.*?)\]", body, re.DOTALL)
    assert match, "`SUPPORTED_ACTIONS` 를 못 찾았다 — 이름이 바뀌었으면 센서도 따라가라."
    return set(re.findall(r"'([a-z_]+)'", match.group(1)))


def _builds_a_safe_fact_ref(path: Path, *, excluded_functions: tuple[str, ...] = ()) -> bool:
    """그 파일이 `safe-fact:...` 문자열을 **만드는가**.

    🔴 첫 시도는 `"safe-fact:" in source` 였고 **주석·docstring 에 헛맞았다**(실측):
       `dossier_draft_seam.py` 와 `dossier_producer.py` 는 그 접두사를 *설명으로* 인용한다.
       이 레포가 반복해 기록한 *"설명은 대상 안에 산다"* 그대로다.

    🔒 그래서 AST 로 본다. 제외하는 것 셋:
       · docstring / 홀로 선 문자열 — 설명이다.
       · 검증기 인자(`prefixes=`·`pattern=`) — **받는** 쪽이지 만드는 쪽이 아니다.
       · 정확히 `"safe-fact:"` 인 상수 — 접두사 자체일 뿐 값이 아니다.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    # 파일 전체를 제외하지 않습니다. 같은 파일에 새 답변 생산자가 추가되면 잡아야 합니다.
    tree.body = [
        node
        for node in tree.body
        if not (isinstance(node, ast.FunctionDef) and node.name in excluded_functions)
    ]
    docstrings: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            docstrings.add(id(node.value))
    guarded: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Attribute) and node.func.attr == "startswith":
                guarded.update(id(arg) for arg in node.args if isinstance(arg, ast.Constant))
                guarded.update(
                    id(item)
                    for arg in node.args
                    if isinstance(arg, ast.Tuple)
                    for item in arg.elts
                    if isinstance(item, ast.Constant)
                )
            for keyword in node.keywords:
                if keyword.arg in {"prefixes", "pattern"}:
                    guarded.update(id(inner) for inner in ast.walk(keyword.value))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) in docstrings or id(node) in guarded:
                continue
            if node.value.startswith("safe-fact:") and node.value != "safe-fact:":
                return True
        if isinstance(node, ast.JoinedStr):
            head = node.values[0] if node.values else None
            if (
                isinstance(head, ast.Constant)
                and isinstance(head.value, str)
                and head.value.startswith("safe-fact:")
            ):
                return True
    return False


def test_safe_fact_scan_separates_literal_prefix_readers_from_new_producers(tmp_path) -> None:
    reader = tmp_path / "reader.py"
    reader.write_text('known = ref.startswith("safe-fact:store-profile:")', encoding="utf-8")
    assert not _builds_a_safe_fact_ref(reader)
    reader.write_text('ref = f"safe-fact:answer:{value}"', encoding="utf-8")
    assert _builds_a_safe_fact_ref(reader)
    reader.write_text('ref = "safe-fact:answer:fixed"', encoding="utf-8")
    assert _builds_a_safe_fact_ref(reader)


# ─────────────────────────────────────────────────────────────────────────────
# ① 동의의 모양
# ─────────────────────────────────────────────────────────────────────────────
def test_the_consent_the_screen_records_is_the_one_the_backend_looks_up() -> None:
    """🔴 `channel` 하나가 어긋나면 시작 버튼이 **100% 거부**된다."""
    sql = " ".join(sorted(_sql_literals("_create_dossier_with_cursor")))
    assert "consent_records" in sql, "동의 조회 SQL 을 못 읽었다 — 센서가 공허하다."

    body = _ts(_ACTIONS_TS)
    match = re.search(r"DOSSIER_CONSENT\s*=\s*\{(.*?)\}", body, re.DOTALL)
    assert match, "`DOSSIER_CONSENT` 를 못 찾았다."
    declared = dict(re.findall(r"(\w+):\s*'([^']*)'", match.group(1)))

    for field in ("purpose", "channel", "status"):
        value = declared.get(field)
        assert value, f"동의 상수에 `{field}` 가 없다."
        assert f"{field}='{value}'" in sql, (
            f"화면이 기록하는 `{field}='{value}'` 가 백엔드 조회 조건에 없다. "
            f"조회는 이 SQL 이 정본이다 — 어긋나면 동의는 저장되는데 시작은 영원히 거부다."
        )


def test_the_screen_does_not_reuse_the_generic_web_consent_channel() -> None:
    """🔒 양성 대조 — 기존 동의 화면의 `channel: 'web'` 을 쓰면 이 검사가 잡는다."""
    sql = " ".join(sorted(_sql_literals("_create_dossier_with_cursor")))
    assert "channel='web'" not in sql, (
        "백엔드가 `web` 채널도 받게 됐다면 이 양성 대조를 다른 값으로 바꿔라."
    )


# ─────────────────────────────────────────────────────────────────────────────
# ② 조치 덮개
# ─────────────────────────────────────────────────────────────────────────────
def test_every_offered_action_is_wired_or_registered() -> None:
    offered = _offered_actions()
    assert len(offered) == 7, (
        f"봉투가 주는 조치가 {sorted(offered)} 로 바뀌었다 — 구현하거나 이유와 함께 등재하라."
    )
    supported = _supported_actions()

    unaccounted = sorted(offered - supported - set(_UNSUPPORTED))
    assert not unaccounted, (
        f"그리지도 않고 이유도 없는 조치: {unaccounted}. 사라진 버튼은 아무 신호도 내지 않는다."
    )
    invented = sorted(supported - offered)
    assert not invented, f"봉투가 주지 않는 조치를 그린다: {invented}. 누르면 100% 실패다."
    stale = sorted(set(_UNSUPPORTED) - offered)
    assert not stale, f"계약에 없는 조치가 이유 목록에 남아 있다: {stale}."
    # 🔒 등재된 것과 구현된 것이 겹치면 둘 중 하나가 거짓이다.
    both = sorted(supported & set(_UNSUPPORTED))
    assert not both, f"구현했는데 '못 한다' 로도 등재돼 있다: {both}."


def test_safe_answers_have_one_value_bound_producer_and_a_real_ui_body() -> None:
    assert "answer_safe_facts" not in _UNSUPPORTED
    producers = sorted(
        path.relative_to(_ROOT).as_posix()
        for path in (_ROOT / "src").rglob("*.py")
        if _builds_a_safe_fact_ref(
            path, excluded_functions=("grant_profile_facts",) if path == _PROFILE_PY else ()
        )
    )
    assert producers == ["src/domain/services/grant_answer_facts.py"]
    form = (_ROOT / "web/components/GrantDossierFactAnswers.tsx").read_text("utf-8")
    assert "factAnswersBody(" in form and "write.send(request)" in form
    assert "case 'answer_safe_facts':" in _ts(_ACTIONS_TS)


def test_the_profile_projection_is_present_and_does_not_construct_an_answer_body() -> None:
    tree = ast.parse(_PROFILE_PY.read_text(encoding="utf-8"))
    functions = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "grant_profile_facts"
    ]
    assert len(functions) == 1 and _builds_a_safe_fact_ref(_PROFILE_PY)
    calls = [node for node in ast.walk(functions[0]) if isinstance(node, ast.Call)]
    names = {node.func.id for node in calls if isinstance(node.func, ast.Name)}
    assert "ContextFact" in names
    assert not names.intersection({"SafeFactAnswerBody", "GrantDossierAnswersBody"})
    assert not any(keyword.arg == "source_sha256" for node in calls for keyword in node.keywords)


def test_excluding_profile_projection_still_detects_a_new_builder_in_the_same_file(
    tmp_path: Path,
) -> None:
    path = tmp_path / "producer.py"
    profile = "def _profile_facts():\n    return f'safe-fact:store-profile:{1}'\n"
    path.write_text(profile, encoding="utf-8")
    assert _builds_a_safe_fact_ref(path)
    assert not _builds_a_safe_fact_ref(path, excluded_functions=("_profile_facts",))
    path.write_text(
        profile + "def answer_fact():\n    return f'safe-fact:answer:{2}'\n", encoding="utf-8"
    )
    assert _builds_a_safe_fact_ref(path, excluded_functions=("_profile_facts",))


# ─────────────────────────────────────────────────────────────────────────────
# ③ 에이전트 공백
# ─────────────────────────────────────────────────────────────────────────────
def test_what_we_create_is_what_the_research_producer_picks_up() -> None:
    """🔴 준비는 만들어지는데 **영원히 조사되지 않는** 상태를 막는다.

    조사 착수는 모델 판단이 아니라 결정론적 조회다(`PostgresResearchReadyCases`). 조건이
    셋이고, 우리가 만드는 준비실이 그 셋을 만족해야 한다:

      · `state='matched_candidate'`  ← 질문이 없으면 생성 직후 이 상태다
      · `deep_agent_job_id IS NULL`  ← 새 케이스는 당연히 참
      · 미답변 질문 0건               ← **`missing_fact_fields` 를 비워 보내는 이유**

    ⚠️ 화면이 질문을 만들기 시작하면(=`missing_fact_fields` 를 채우면) 그 준비실은
       `answer_safe_facts` 없이는 절대 조사 단계로 못 간다. 이 검사가 그 짝을 붙든다.
    """
    producer = _PRODUCER_PY.read_text(encoding="utf-8")
    assert "matched_candidate" in producer, "조사 대상 조회를 못 읽었다 — 센서가 공허하다."
    assert "deep_agent_job_id IS NULL" in producer
    assert "grant_dossier_answers" in producer, "미답변 질문 조건이 사라졌다 — 짝을 다시 보라."

    body = _ts(_ACTIONS_TS)
    match = re.search(r"missing_fact_fields:\s*(\[[^\]]*\])", body)
    assert match, "생성 본문에서 `missing_fact_fields` 를 못 찾았다."
    assert match.group(1).strip() == "[]", (
        "화면이 질문을 만들기 시작했다. 그러면 `answer_safe_facts` 없이는 조사 단계로 갈 수 "
        "없어 준비실이 멈춘다 — `_UNSUPPORTED` 를 먼저 해소하라."
    )


def test_the_research_producer_is_actually_wired_into_the_tick() -> None:
    """🔒 생산자가 조립돼 있어야 한다.

    🔴 조립이 빠지면 조사는 *"아직 안 됐다"* 로 보이고 그 상태는 영원히 끝나지 않는다 —
       이 레포는 승인 대기열에서 정확히 그 상태를 겪었다(조각은 다 있고 조립만 없었다).
    """
    source = composition_source()
    assert "build_dossier_research" in source, "조사 생산자 빌더가 사라졌다."
    # 🔒 `조각.` 접두어는 선택이다 (ARCH-5 분할 뒤 조각을 가로지르는 호출 모양).
    assert re.search(r"research_for=(?:\w+\.)?build_dossier_research\(", source), (
        "빌더는 있는데 tick 드라이버에 넘기지 않는다 — 만들어 두고 부르지 않는 상태다."
    )
