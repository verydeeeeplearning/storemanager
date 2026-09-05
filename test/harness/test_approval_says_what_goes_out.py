"""검토함의 "내용" 칸이 **내용인가** (PLAN_54 C3 Phase 6).

## 무엇이 있었나 (실측 2026-08-22)

`product_approvals.list_pending` 은 두 갈래를 합쳐 하나의 검토함을 만든다.

| 갈래 | `action_preview` 의 출처 | 점주가 읽는 것 |
|---|---|---|
| 제안(`pending_writes`) | `diff->>'action'` | *"발주 승인"* — 진짜 내용 |
| 런타임(`approval_requests`) | **`target_kind`** | *"agent_execute"* — **도구 이름** |

두 갈래가 **같은 필드명**을 쓰기 때문에 계약(OpenAPI·타입)을 읽어서는 차이가 보이지
않는다. 화면도 정상적으로 렌더된다 — 글자가 있으니까. 이 레포가 반복해 겪은
*"UNION 으로 합친 목록은 보증이 약한 갈래로 떨어진다"* 의 또 한 번이다.

원인은 더 위에 있었다. `ApprovalBoundExecutor.stage` 가 도너 계약의 `action`·`detail`
(사람이 읽을 문장)을 sha256 으로 접고 **본문을 버렸고**, `approval_requests` 에는 그것을
담을 칸조차 없었다. 즉 질의가 `target_kind` 로 떨어진 것은 대안이 없어서였다.

## 이 센서가 하는 일

1. 질의가 도구 이름을 "내용" 이라 부르는 자리로 되돌아가지 못하게 한다.
2. 승인 행을 만드는 **production 경로**를 열거하고, 각자가 문장을 싣는지 확인한다.
   늘어나면 빨개진다 — 그때가 "이 경로도 무엇이 나가는지 말해야 하나" 를 묻는 시점이다.

🔒 문구가 아니라 **사실**을 검사한다. docstring·주석은 대상에서 걷어낸다 — 이 레포에서
   문자열 센서가 자기 설명문에 헛맞은 적이 여러 번 있다.
"""

from __future__ import annotations

import ast
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_SRC = _ROOT / "src"
_APPROVALS = _SRC / "infrastructure" / "api" / "product_approvals.py"
_SEAM = _SRC / "infrastructure" / "agents" / "executor_seam.py"
_STAGER = _SRC / "infrastructure" / "kernel" / "approval_reader.py"
_PREPARED_SEAM = _SRC / "infrastructure" / "agents" / "prepared_decision_seam.py"
_RESOLVER = _SRC / "infrastructure" / "runtime" / "schedule_approval.py"


def _code_only(path: Path) -> str:
    """docstring 을 걷어낸 소스 — 설명문이 검사를 통과시키지 못하게 한다."""

    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                body[0].value.value = ""
    return ast.unparse(tree)


def test_the_tool_name_is_never_served_as_the_content() -> None:
    """🔴 되돌아가기 쉬운 한 줄이다 — 컬럼이 NULL 이면 "채워 두자" 는 유혹이 온다.

    채우면 *"설명이 없다"* 와 *"설명이 이것이다"* 가 화면에서 구별되지 않는다.
    """

    code = _code_only(_APPROVALS)
    assert "target_kind AS action_preview" not in code, (
        "런타임 승인 갈래가 다시 도구 이름을 '내용' 으로 내보낸다 — 점주는 `agent_execute` "
        "와 64자리 해시를 보고 승인 여부를 정하게 된다."
    )
    assert "approval.action_preview" in code, (
        "런타임 갈래가 `action_preview` 컬럼을 읽지 않는다 — stager 가 문장을 저장해도 "
        "화면까지 오지 않는다(쓰는 곳은 있는데 읽는 곳이 없는 상태)."
    )


def test_both_branches_of_the_inbox_have_their_own_content_source() -> None:
    """🔒 한 목록의 두 갈래가 **각자** 내용을 갖는다.

    출처가 같아지면(둘 다 컬럼 하나를 가리키는 등) 한쪽이 조용히 빈 채로 합쳐질 수 있다.
    """

    code = _code_only(_APPROVALS)
    assert "diff->>'action' AS action_preview" in code, "제안 갈래의 내용 출처가 사라졌다"
    assert code.count("action_preview") >= 2, (
        "검토함 질의에서 `action_preview` 언급이 2회 미만이다 — 갈래 하나가 그 칸을 "
        "채우지 않고 있다는 뜻이고, 그 갈래는 화면에서 '내용 미기재' 로만 보인다."
    )


def test_every_production_path_that_creates_an_approval_says_what_goes_out() -> None:
    """⬜ **등재된 열거.** 승인 행을 만드는 경로가 늘면 여기서 멈춘다.

    지금은 둘이다:

    | 경로 | 무엇이 문장을 만드나 |
    |---|---|
    | `build_run_executor` → `ApprovalBoundExecutor.stage` | 도너의 `action`·`detail` |
    | `build_prepared_decision_driver` → `PreparedDecisionDriver` | **도메인**(resolver)이 만든다 |

    🔒 두 번째 경로는 문장을 **접합부가 지어내지 않는다.** F03 어휘는
       `PostgresSchedulePreparedDecisionResolver` 가 preparation 에서 만들고, 접합부는
       그것을 그대로 나른다 — 접합부가 지어내면 같은 어휘가 두 곳에 생긴다.
       (없으면 접합부가 `InvalidValue` 로 거부한다. 조용히 비지 않는다.)
    """

    callers = {
        path.relative_to(_ROOT).as_posix()
        for path in _SRC.rglob("*.py")
        if path != _STAGER and "stage_approval" in _code_only(path)
    }
    assert callers == {
        "src/infrastructure/agents/executor_seam.py",
        "src/infrastructure/agents/prepared_decision_seam.py",
        "src/infrastructure/composition/parts.py",
        "src/infrastructure/composition/runtime.py",
    }, (
        f"승인 stager 호출자가 {sorted(callers)} 로 바뀌었다. 새 경로가 생겼다면 그것이 "
        f"`action_preview` 를 싣는지 확인하고 이 목록을 갱신하라 — 싣지 않으면 그 승인은 "
        f"검토함에서 '내용 미기재' 로만 보인다."
    )

    seam = _code_only(_SEAM)
    assert "'action_preview'" in seam or '"action_preview"' in seam, (
        "집행 접합부가 요약을 싣지 않는다 — 도너의 `action`·`detail` 이 해시로만 남는다."
    )

    prepared = _code_only(_PREPARED_SEAM)
    assert "action_preview" in prepared, (
        "얼려 둔 결정 경로가 요약을 싣지 않는다 — 검토함에 `schedule_confirm` 과 "
        "64자리 해시만 뜬다."
    )
    # 🔒 문장의 **출처**가 도메인인지 함께 본다. 접합부가 f-string 으로 지어내기 시작하면
    #    F03 어휘가 두 곳에 생기고, 한쪽만 바뀌어도 아무도 모른다.
    assert "근무표" not in prepared, (
        "접합부가 F03 문구를 직접 만들고 있다 — 어휘는 resolver(도메인) 소유다."
    )
    assert "근무표" in _code_only(_RESOLVER), (
        "resolver 가 더 이상 문장을 만들지 않는다 — 그러면 접합부가 거부하고 승인이 끊긴다."
    )


def test_the_sentence_travels_inside_the_frozen_preview() -> None:
    """🔒 요약이 `preview_hash` **안**에 있어야 한다.

    밖에 있으면 승인 뒤 문구만 바꿔도 `expected_preview_hash` 대조를 통과한다 — 그러면
    점주가 읽고 누른 문장과 실제로 나가는 것이 다를 수 있다.

    ⚠️ 컬럼에 저장하는 것과 해시에 넣는 것은 **다른 일**이다. 저장만 하면 화면은 채워지고
       무결성은 비어 있다 — 그리고 그 상태는 화면상 완전히 정상으로 보인다.
    """

    tree = ast.parse(_STAGER.read_text(encoding="utf-8"))
    preview_assign = next(
        (
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name) and target.id == "preview" for target in node.targets
            )
        ),
        None,
    )
    assert preview_assign is not None, "`preview` JSON 조립을 찾지 못했다"
    rendered = ast.unparse(preview_assign)
    assert "'action_preview'" in rendered or '"action_preview"' in rendered, (
        "요약이 preview JSON 밖에 있다 — 저장은 되는데 `preview_hash` 가 그것을 보증하지 "
        "않는다. 화면은 멀쩡해 보이고 무결성만 빈다."
    )
