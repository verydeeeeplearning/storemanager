"""평가 실행 증거(JSON)의 자기 일관성 검사 (PLAN71 R0, trace → 회귀 사례).

평가 실행기(`scripts/dev/r1_live_trace_eval.py`)는 사례 한 건마다 run 상태, 게시된 메시지,
모델 호출, 도구 거부 기록, trace 수신 결과를 JSON 하나로 남긴다. 이 모듈은 그 JSON을 읽어
**증거가 끊기지 않았는지**와 **제품 동작에 문제가 보이는지**를 닫힌 코드로 알려 준다.

- `integrity`: 관측이나 기록이 끊겨 실행 결과를 판단할 수 없다. 센서는 이 구분에서 실패한다.
- `outcome`: 증거는 온전하고 제품 동작에 문제가 보인다. 사람이 읽고 판단한다.

판정 문장은 운영자가 쓴 상수다. 증거에는 사용자 발화와 모델 답변이 들어 있으므로 그 내용을
판정 문장에 되풀이하지 않는다. 증거에 없는 항목은 위반으로 세지 않고 검사를 건너뛴다.
옛 증거에는 `tool_denials`와 수신 결과의 `termination_reasons`가 없다.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from src.domain.interfaces.ports.tool_execution import TOOL_DENY_REASON_CODES
from src.domain.value_objects.run_state import TERMINAL_STATES, RunStatus

Severity = Literal["integrity", "outcome"]

_TERMINAL = frozenset(str(s.value) for s in TERMINAL_STATES)


@dataclass(frozen=True)
class EvidenceFinding:
    """증거 한 건에서 찾은 문제. `code`는 닫힌 어휘이고 `detail`은 고정 문장이다."""

    code: str
    severity: Severity
    detail: str


def load_evidence(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def check_run_evidence(evidence: Mapping[str, Any]) -> tuple[EvidenceFinding, ...]:
    findings: list[EvidenceFinding] = []
    findings.extend(_trace_findings(evidence))
    findings.extend(_denial_findings(evidence))
    findings.extend(_outcome_findings(evidence))
    return tuple(findings)


def _integrity(code: str, detail: str) -> EvidenceFinding:
    return EvidenceFinding(code, "integrity", detail)


def _outcome(code: str, detail: str) -> EvidenceFinding:
    return EvidenceFinding(code, "outcome", detail)


def _trace_findings(evidence: Mapping[str, Any]) -> list[EvidenceFinding]:
    found: list[EvidenceFinding] = []
    receipts: Mapping[str, Any] = evidence.get("langfuse_receipt") or {}
    recorded = {row["trace_id"] for row in evidence.get("trajectory") or [] if row.get("trace_id")}
    expected = recorded | set(receipts)
    if not expected or any(not (receipts.get(t) or {}).get("found") for t in expected):
        found.append(
            _integrity(
                "trace_not_received",
                "기록한 trace 중 외부 저장소가 받았다고 확인한 것이 아닌 항목이 있다.",
            )
        )
    counts = evidence.get("span_export_counts")
    if isinstance(counts, Mapping) and int(counts.get("failed") or 0) > 0:
        found.append(_integrity("span_export_failed", "span 내보내기가 실패한 건이 있다."))
    if evidence.get("trace_flushed") is False:
        found.append(_integrity("trace_not_flushed", "종료 전에 trace 내보내기를 비우지 못했다."))
    return found


def _denial_findings(evidence: Mapping[str, Any]) -> list[EvidenceFinding]:
    denials = evidence.get("tool_denials")
    if not isinstance(denials, list):
        return []
    found: list[EvidenceFinding] = []
    codes = [row.get("reason_code") for row in denials]
    if any(code not in TOOL_DENY_REASON_CODES for code in codes):
        found.append(
            _integrity(
                "denial_without_code",
                "도구 거부 기록에 등록된 사유 코드가 없는 항목이 있다.",
            )
        )
    registered = {code for code in codes if code in TOOL_DENY_REASON_CODES}
    reasons = _collected_trace_reasons(evidence)
    if reasons is not None and registered - reasons:
        found.append(
            _integrity(
                "denial_code_not_in_trace",
                "감사 기록의 거부 사유 코드가 trace에 나타나지 않는다.",
            )
        )
    statuses = {str(run.get("status")) for run in evidence.get("runs") or []}
    if not denials and RunStatus.POLICY_DENIED.value in statuses:
        found.append(
            _outcome(
                "policy_denied_without_tool_denial",
                "run이 정책 거부로 끝났지만 도구 거부 기록이 없다. 도구 밖의 권한 거부일 수 있다.",
            )
        )
    return found


def _collected_trace_reasons(evidence: Mapping[str, Any]) -> set[str] | None:
    """수신 결과가 사유를 수집한 경우에만 값을 돌려준다. 수집하지 않았으면 None."""

    receipts: Mapping[str, Any] = evidence.get("langfuse_receipt") or {}
    collected = [r["termination_reasons"] for r in receipts.values() if "termination_reasons" in r]
    if not collected:
        return None
    return {str(reason) for reasons in collected for reason in reasons}


def _outcome_findings(evidence: Mapping[str, Any]) -> list[EvidenceFinding]:
    runs = evidence.get("runs") or []
    if not runs:
        return []
    found: list[EvidenceFinding] = []
    terminal = all(str(run.get("status")) in _TERMINAL for run in runs)
    if not terminal:
        found.append(_outcome("run_not_terminal", "종료 상태가 아닌 run이 남아 있다."))
    answered = any(m.get("role") == "assistant" for m in evidence.get("messages") or [])
    if terminal and not answered:
        found.append(
            _outcome("no_user_reply", "run이 모두 끝났지만 사용자에게 게시된 답변이 없다.")
        )
    return found
