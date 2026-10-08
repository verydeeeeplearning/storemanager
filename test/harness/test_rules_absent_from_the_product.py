"""제품에 아직 없는 규칙을 공백으로 등재한다 (PLAN_70 Phase 3 D-14, 2026-10-08).

## 무엇이 있었나

`src/domain/services/release_gates.py` 에는 시험만 부르는 사본 함수가 있었다. 출시 게이트 행
여러 개가 그 사본의 시험 위에 서 있었고, 사본의 임계값은 제품이 실제로 쓰는 값과 달랐다
(채택 표본 30건과 50건, Wilson 하한 0.80과 0.90). 사용자가 2026-10-08 에 권고 B 로 정해 사본과
사본 시험을 지웠다. 그 사본 중 일부는 **제품에 같은 규칙이 없었다**. 사본과 시험이 사라지면
'이 규칙이 제품에 없다'는 사실이 코드에서 보이지 않게 되고, 다음 사람은 규칙이 있다고 읽는다.

## 이 센서가 하는 일

- 아래 등재 사전의 규칙을 식별하는 이름(함수 이름, 매개변수 이름)이 `src/` 어디에도 없음을
  확인한다. 누가 그 규칙을 실제로 구현하면 이 시험이 빨개진다. 그때 할 일은 등재를 지우고 그 규칙을
  실제 경로에서 재는 시험을 쓰는 것이다. 이 사전은 늘리라고 있는 것이 아니라 줄이라고 있다.
- `release_gates.py` 가 제품이 부르는 함수만 갖는지 확인한다. 시험만 부르는 사본을 다시 두면
  같은 문제가 되풀이된다.

## 하지 않는 일

- 그 규칙이 제품에 있어야 하는지 정하지 않는다. 그것은 제품 판단이다(개인정보 목적 외 이용 금지는
  제품 어디에서 강제할지 사용자가 따로 정한다).
- 🔒 이름이 없다는 사실은 규칙이 없다는 증명이 아니다. 다른 이름으로 구현하면 이 센서는 모른다.
  그래서 각 등재에 사람이 동작으로 확인한 근거(사유)를 함께 적는다.
"""

from __future__ import annotations

import ast
import functools
from dataclasses import dataclass
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_SRC = _ROOT / "src"
_SCRIPTS = _ROOT / "scripts"
_RELEASE_GATES = _SRC / "domain" / "services" / "release_gates.py"


@dataclass(frozen=True)
class _AbsentRule:
    what: str
    removed: str
    why_absent: str
    names: tuple[str, ...]


_ABSENT_RULES: dict[str, _AbsentRule] = {
    "purpose_limitation": _AbsentRule(
        what=(
            "민감 자료(confidential, restricted)를 수집한 목적과 다른 목적에 쓰지 못하게 막는 규칙"
        ),
        removed=(
            "`release_gates.can_reuse_for_purpose` 와 `test_consent_and_purpose.py::"
            "test_tax_or_sensitive_data_cannot_be_reused_for_unrelated_purpose`"
        ),
        why_absent=(
            "개인정보 목적 외 이용 금지에 해당하는 규칙이다. 모델 호출에는 목적(ModelPurpose)이 "
            "결속되어 있으나 자료를 수집한 목적과 이용하려는 목적을 비교해 막는 코드는 `src/` 에 "
            "없다(2026-10-08 `git grep` 으로 확인). 제품 어디에서 강제할지는 사용자가 따로 정한다."
        ),
        names=(
            "can_reuse_for_purpose",
            "collected_purpose",
            "requested_purpose",
            "purpose_limitation",
        ),
    ),
    "eval_sample_retention": _AbsentRule(
        what=(
            "오류가 난 run, 비용이 1,000원 이상인 run, 평가 점수가 0.8 미만인 run 은 반드시 "
            "보존하고 정상 run 은 표본으로만 보존하는 규칙"
        ),
        removed=(
            "`release_gates.retain_eval_sample` 와 "
            "`test_eval_sampling_retention.py::test_errors_high_cost_and_low_eval_are_retained_"
            "while_normal_runs_are_sampled`"
        ),
        why_absent=(
            "온라인 평가의 표본 비율 검증(`build_online_eval_run_rule` 의 `sampling_rate`)과 "
            "보존 등급 정책은 있으나, 오류·고비용·저점수 run 을 표본과 무관하게 남기는 판정은 "
            "제품에 없었다(사본만 이 규칙을 가졌다)."
        ),
        names=("retain_eval_sample", "sample_bucket"),
    ),
    "monthly_cost_model": _AbsentRule(
        what="점포 수와 요금표로 월 비용, 월 매출, 총마진을 계산하는 산식",
        removed="`release_gates.monthly_cost_model` 와 `test/unit/test_cost_model.py`",
        why_absent=(
            "요금 수치(기본료, 점포당 요금)를 사람이 정하지 않아 이 산식을 부르는 제품 코드가 "
            "없다(REMAINING_WORK_20260906.md gate-8)."
        ),
        names=("monthly_cost_model", "gross_margin_krw"),
    ),
    "unattended_amount_cap_and_night_send_block": _AbsentRule(
        what="무인 실행에서 금액 상한을 넘기면 막고, 야간(22시부터 8시 전)에는 발송을 막는 규칙",
        removed=(
            "`release_gates.autonomy_guardrail` 와 `test/unit/test_guardrails.py`. 선언 표만 "
            "검사하던 `run_rule_policy.unattended_guardrails_enforced` 는 D-09 에서 지웠다."
        ),
        why_absent=(
            "금액이 걸린 자율 행동이 지금 없고(발주 집행 함수는 Phase 2 에서 지웠다), 직원 연락은 "
            "점주가 검토한 시간창만 지킨다. 끄기와 하루 실행 한도만 실제 경로에 있다. 캠페인 "
            "계획의 8시~21시 발송 창(`campaign_send_window.py`)은 무인 실행 규칙이 아니다."
        ),
        names=("autonomy_guardrail", "night_send_block", "amount_cap_krw"),
    ),
}


def _identifiers_in_source(source: str) -> set[str]:
    """이름, 속성, 인자, 정의, import 별칭과 문자열 상수(정확히 일치할 때)를 모은다."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Name):
            found.add(node.id)
        elif isinstance(node, ast.Attribute):
            found.add(node.attr)
        elif isinstance(node, ast.arg):
            found.add(node.arg)
        elif isinstance(node, ast.keyword) and node.arg:
            found.add(node.arg)
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            found.add(node.name)
        elif isinstance(node, ast.alias):
            found.update(part for part in node.name.split("."))
            if node.asname:
                found.add(node.asname)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            found.add(node.value)
    return found


def _tree_identifiers(root: Path, *, skip: Path | None = None) -> set[str]:
    found: set[str] = set()
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts or path == skip:
            continue
        found |= _identifiers_in_source(path.read_text(encoding="utf-8"))
    return found


@functools.cache
def _src_identifiers() -> frozenset[str]:
    return frozenset(_tree_identifiers(_SRC))


def test_the_scan_reads_src_and_recognises_a_planted_name() -> None:
    """🔒 양성 대조. 정본이 부르는 `_identifiers_in_source` 와 `_src_identifiers` 를 그대로 부른다.

    스캔이 아무것도 못 읽으면 아래 '없다'는 단언이 공허하게 통과한다.
    """
    identifiers = _src_identifiers()
    assert len(identifiers) > 5_000, f"src 에서 이름을 {len(identifiers)}개만 읽었다"
    for known in ("assert_tenant", "readiness_gate", "prompt_injection_decision"):
        assert known in identifiers, f"`{known}` 이 src 에 있는데 스캔이 못 찾았다"

    planted = _identifiers_in_source(
        "def can_reuse_for_purpose(*, collected_purpose):\n"
        "    return collected_purpose == requested_purpose\n"
    )
    for name in ("can_reuse_for_purpose", "collected_purpose", "requested_purpose"):
        assert name in planted, f"심은 이름 `{name}` 을 스캔이 못 찾았다"


def test_a_rule_registered_as_absent_is_still_absent() -> None:
    """🚨 정본 RED. 등재한 규칙의 이름이 `src/` 에 나타나면 등재가 낡은 것이다.

    빨개지면 할 일: 규칙을 실제로 구현했다면 이 사전에서 그 항목을 지우고, 그 규칙을 실제 경로에서
    재는 시험(보안 규칙이면 보안 표시)을 쓴다. 이름이 우연히 겹친 것이라면 `names` 를 더 구체적인
    이름으로 좁힌다.
    """
    identifiers = _src_identifiers()
    outlived = {
        key: sorted(set(rule.names) & identifiers)
        for key, rule in _ABSENT_RULES.items()
        if set(rule.names) & identifiers
    }
    assert not outlived, (
        f"공백으로 등재한 규칙의 이름이 src 에 나타났다: {outlived}. "
        "규칙을 구현했다면 등재를 지우고 실제 경로 시험을 쓴다."
    )


def test_every_registration_states_what_was_removed_and_why_it_is_absent() -> None:
    """🔒 사유가 빈 등재는 공백을 기록하는 것이 아니라 가리는 것이다."""
    assert "purpose_limitation" in _ABSENT_RULES, (
        "개인정보 목적 외 이용 금지 공백 등재가 빠졌다. 이 규칙은 사용자가 제품 어디에서 "
        "강제할지 따로 정하기로 했다(PLAN_70 Phase 3 D-14)."
    )
    for key, rule in _ABSENT_RULES.items():
        assert len(rule.what) >= 20, f"{key}: 무슨 규칙인지 적어라"
        assert len(rule.removed) >= 20, f"{key}: 지운 사본과 시험을 적어라"
        assert len(rule.why_absent) >= 40, f"{key}: 제품에 없다고 본 근거를 적어라"
        assert rule.names and all(len(name) >= 8 for name in rule.names), (
            f"{key}: 식별 이름이 너무 짧으면 우연히 겹친다"
        )


def test_release_gates_holds_only_functions_the_product_calls() -> None:
    """🥇 사본이 되돌아오지 않게 한다. 시험만 부르는 함수는 이 모듈에 두지 않는다.

    D-14 의 원인은 시험만 부르는 사본이 출시 게이트의 증거가 된 것이다. 이 모듈의 최상위 함수와
    클래스는 모두 `src/`(자기 파일 제외)나 `scripts/` 가 부르는 이름이어야 한다.
    """
    tree = ast.parse(_RELEASE_GATES.read_text(encoding="utf-8"))
    defined = {
        node.name
        for node in tree.body
        if isinstance(node, ast.FunctionDef | ast.ClassDef) and not node.name.startswith("_")
    }
    assert defined, "release_gates.py 에서 정의를 하나도 못 읽었다"

    callers = _tree_identifiers(_SRC, skip=_RELEASE_GATES) | _tree_identifiers(_SCRIPTS)
    test_only = sorted(defined - callers)
    assert not test_only, (
        f"release_gates.py 에 제품이 부르지 않는 정의가 있다: {test_only}. 시험만 부르는 사본은 "
        "출시 게이트의 증거가 될 수 없다. 실제 구현을 시험하거나, 제품에 없는 규칙이면 "
        "이 파일의 `_ABSENT_RULES` 에 공백으로 등재하라."
    )
