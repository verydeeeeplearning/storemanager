"""실행 증거(JSON)를 회귀 센서로 읽는다 (PLAN71 R0, trace → 회귀 사례).

## 무엇을 고정하나

평가 실행기가 남기는 증거 한 건은 run 상태, 사용자에게 게시된 메시지, 모델 호출, 거부 기록,
trace 수신 결과를 한 곳에 모은다. 이 증거가 **스스로 앞뒤가 맞는지** 기계가 확인한다.

| 구분 | 뜻 | 예 |
|---|---|---|
| `integrity` | 증거나 관측이 끊겼다. 결과를 판단할 수 없다 | trace 미수신, 사유 코드 누락 |
| `outcome` | 증거는 온전하고 제품 동작에 문제가 보인다 | 사용자에게 답이 가지 않았다 |

R0 S1 이전에는 거부가 감사 기록에도 trace에도 사유 없이 남았다. 이 센서는 그 모양을 증거
수준에서 다시 잡는다.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from src.infrastructure.evaluation.run_evidence import (
    EvidenceFinding,
    check_run_evidence,
    load_evidence,
)

_REPO = Path(__file__).resolve().parents[3]
_RUNS = _REPO / "docs" / "release" / "plan71" / "runs"


def _evidence(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "label": "candidate",
        "case": "A",
        "rep": 1,
        "runs": [{"run_id": "r1", "status": "completed", "last_failure": None}],
        "messages": [
            {"sequence": 1, "role": "user", "text": "질문"},
            {"sequence": 2, "role": "assistant", "text": "답변"},
        ],
        "model_calls": [],
        "trajectory": [{"event_name": "agent.run", "n": 1, "trace_id": "trace:r1"}],
        "trace_flushed": True,
        "span_export_counts": {"succeeded": 10, "failed": 0},
        "langfuse_receipt": {"trace:r1": {"found": True, "termination_reasons": []}},
    }
    base.update(overrides)
    return base


def _codes(evidence: dict[str, Any]) -> set[str]:
    return {f.code for f in check_run_evidence(evidence)}


def _denied_run() -> dict[str, Any]:
    return {
        "runs": [{"run_id": "r1", "status": "policy_denied", "last_failure": "{}"}],
        "messages": [{"sequence": 1, "role": "user", "text": "질문"}],
    }


def test_a_consistent_evidence_has_no_findings():
    assert check_run_evidence(_evidence()) == ()


# ── 관측 증거가 끊긴 경우 ────────────────────────────────────────────────────────────


def test_unreceived_trace_is_an_integrity_finding():
    evidence = _evidence(langfuse_receipt={"trace:r1": {"found": False, "error": "HTTPError:404"}})
    [finding] = check_run_evidence(evidence)
    assert (finding.code, finding.severity) == ("trace_not_received", "integrity")


def test_missing_receipt_for_a_recorded_trace_is_an_integrity_finding():
    assert "trace_not_received" in _codes(_evidence(langfuse_receipt={}))


def test_failed_span_export_is_an_integrity_finding():
    evidence = _evidence(span_export_counts={"succeeded": 4, "failed": 2})
    assert "span_export_failed" in _codes(evidence)


def test_unflushed_exporter_is_an_integrity_finding():
    assert "trace_not_flushed" in _codes(_evidence(trace_flushed=False))


# ── 거부 사유 코드 (R0 S1) ──────────────────────────────────────────────────────────


def _denial(code: str | None) -> dict[str, Any]:
    return {
        "action": "tool_policy.deny",
        "tool_name": "manager_margin_evidence",
        "reason_code": code,
    }


def test_denial_without_a_code_is_an_integrity_finding():
    evidence = _evidence(**_denied_run(), tool_denials=[_denial(None)])
    assert "denial_without_code" in _codes(evidence)


def test_denial_with_an_unregistered_code_is_an_integrity_finding():
    evidence = _evidence(**_denied_run(), tool_denials=[_denial("made_up_code")])
    assert "denial_without_code" in _codes(evidence)


def test_denial_code_missing_from_the_trace_is_an_integrity_finding():
    evidence = _evidence(
        **_denied_run(),
        tool_denials=[_denial("tool_quota_exceeded")],
        langfuse_receipt={"trace:r1": {"found": True, "termination_reasons": ["policy_denied"]}},
    )
    assert "denial_code_not_in_trace" in _codes(evidence)


def test_denial_code_present_in_audit_and_trace_is_clean_for_integrity():
    evidence = _evidence(
        **_denied_run(),
        tool_denials=[_denial("tool_quota_exceeded")],
        langfuse_receipt={
            "trace:r1": {
                "found": True,
                "termination_reasons": ["policy_denied", "tool_quota_exceeded"],
            }
        },
    )
    severities = {f.severity for f in check_run_evidence(evidence)}
    assert "integrity" not in severities


def test_trace_check_is_skipped_when_the_receipt_did_not_collect_reasons():
    """옛 증거는 수신 결과에 `termination_reasons`가 없다. 없는 것을 위반으로 세지 않는다."""
    evidence = _evidence(
        **_denied_run(),
        tool_denials=[_denial("tool_quota_exceeded")],
        langfuse_receipt={"trace:r1": {"found": True}},
    )
    assert "denial_code_not_in_trace" not in _codes(evidence)


def test_denial_checks_are_skipped_when_denials_were_not_collected():
    assert not {"denial_without_code", "denial_code_not_in_trace"} & _codes(
        _evidence(**_denied_run())
    )


def test_policy_denied_run_without_any_tool_denial_is_an_outcome_finding():
    """도구 거부가 아닌 `PermissionDenied`도 이 상태가 된다. 위반이 아니라 확인할 사항이다."""
    evidence = _evidence(**_denied_run(), tool_denials=[])
    [finding] = [f for f in check_run_evidence(evidence) if f.code.startswith("policy_denied")]
    assert (finding.code, finding.severity) == ("policy_denied_without_tool_denial", "outcome")


# ── 제품 동작 ───────────────────────────────────────────────────────────────────────


def test_terminal_run_without_a_reply_is_an_outcome_finding():
    evidence = _evidence(
        runs=[{"run_id": "r1", "status": "policy_denied", "last_failure": "{}"}],
        messages=[{"sequence": 1, "role": "user", "text": "질문"}],
    )
    [finding] = [f for f in check_run_evidence(evidence) if f.code == "no_user_reply"]
    assert finding.severity == "outcome"


def test_running_run_is_not_reported_as_missing_a_reply():
    evidence = _evidence(
        runs=[{"run_id": "r1", "status": "running", "last_failure": None}],
        messages=[{"sequence": 1, "role": "user", "text": "질문"}],
    )
    codes = _codes(evidence)
    assert "no_user_reply" not in codes
    assert "run_not_terminal" in codes


def test_finding_detail_never_echoes_message_text():
    """증거에는 사용자 발화나 답변이 들어 있다. 판정 문장은 그 내용을 되풀이하지 않는다."""
    evidence = _evidence(
        messages=[{"sequence": 1, "role": "user", "text": "민감한 질문 내용"}],
        runs=[{"run_id": "r1", "status": "failed", "last_failure": "{}"}],
    )
    for finding in check_run_evidence(evidence):
        assert "민감한" not in finding.detail


def test_finding_is_a_closed_token_with_an_authored_sentence():
    [finding] = check_run_evidence(_evidence(trace_flushed=False))
    assert isinstance(finding, EvidenceFinding)
    assert finding.code == "trace_not_flushed"
    assert finding.detail


# ── 저장된 실제 증거 ─────────────────────────────────────────────────────────────────

#: 중단·잘림이 보고서에 기록된 증거 폴더다. 센서가 아니라 사유와 함께 제외한다.
_DOCUMENTED_EXCLUSIONS = {
    "stage1-gate-truncated": "월 예산 gate가 닫혀 실행이 잘렸다(R-1 보고서 3.1)",
    "stage2-aborted-provider-retry": "공급자 오류 재시도 대기 중 중단했다(R-1 보고서 3.2)",
}

# 원본의 수신 미확인 기록도 음성 회귀로 검사한다. 수신 성공으로 바꾸거나 제외하지 않는다.
_RECORDED_MISSING_RECEIPTS = {
    "r5-reminders-20261019/native-notify-traces/candidate-N-1.json": ["HTTPError:404"],
    "r5-reminders-20261019/native-notify-traces/candidate-N-5.json": [
        "TimeoutError:",
        "TimeoutError:",
    ],
}


def _stored_evidence_files() -> list[Path]:
    return sorted(
        p
        for p in _RUNS.rglob("*-?-?.json")
        if p.parent.name not in _DOCUMENTED_EXCLUSIONS and "first-run-" not in str(p)
    )


def test_stored_real_run_evidence_is_found():
    """경로나 이름 규칙이 바뀌어 센서가 빈 목록을 통과하지 못하게 한다."""
    assert len(_stored_evidence_files()) >= 20
    assert set(_RECORDED_MISSING_RECEIPTS) <= {
        path.relative_to(_RUNS).as_posix() for path in _stored_evidence_files()
    }


@pytest.mark.parametrize(
    "path", _stored_evidence_files(), ids=lambda p: f"{p.parent.name}/{p.name}"
)
def test_stored_real_run_evidence_matches_its_recorded_integrity_outcome(path: Path):
    evidence = load_evidence(path)
    codes = [f.code for f in check_run_evidence(evidence) if f.severity == "integrity"]
    missing = _RECORDED_MISSING_RECEIPTS.get(path.relative_to(_RUNS).as_posix())
    if missing is None:
        assert codes == []
    else:
        receipts = list(evidence["langfuse_receipt"].values())
        assert all(receipt["found"] is False for receipt in receipts)
        assert sorted(receipt["error"] for receipt in receipts) == missing
        assert codes == ["trace_not_received"]


def test_load_evidence_reads_utf8_json(tmp_path: Path):
    path = tmp_path / "candidate-A-1.json"
    path.write_text(json.dumps(_evidence(), ensure_ascii=False), encoding="utf-8")
    assert load_evidence(path)["case"] == "A"
