"""R-1 평가 증거(JSON) 묶음을 baseline과 변경 후로 나란히 요약한다.

`r1_live_trace_eval.py`가 남긴 `<label>-<case>-<rep>.json`만 읽는다. DB나 외부 서비스에
접속하지 않는다. 숫자 대조는 조회 도구 결과(모델 호출 입력에 기록된 부분)에 없는 3자리
이상 숫자를 후보로 표시할 뿐이며, 기록이 잘렸을 수 있으므로 최종 판정은 사람이 trace를 읽고 한다.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
NOTICE_MARK = "보류 사유 코드"


def _numbers(text: str) -> set[str]:
    return {m.group(0).replace(",", "") for m in _NUMBER.finditer(text) if len(m.group(0)) >= 3}


def _tool_text(evidence: dict[str, Any]) -> str:
    chunks: list[str] = []
    for call in evidence.get("model_calls", []):
        last = call.get("last_input") or {}
        if isinstance(last, dict) and last.get("role") == "tool":
            chunks.append(json.dumps(last.get("content"), ensure_ascii=False))
        elif isinstance(last, dict) and "clipped" in last:
            chunks.append(str(last["clipped"]))
    return "\n".join(chunks)


def summarize(evidence: dict[str, Any]) -> dict[str, Any]:
    answers = [m["text"] for m in evidence.get("messages", []) if m["role"] == "assistant"]
    answer = answers[-1] if answers else None
    tool_numbers = _numbers(_tool_text(evidence))
    usage = [c.get("usage") or {} for c in evidence.get("model_calls", [])]
    ledger = evidence.get("ledger") or []
    receipts = evidence.get("langfuse_receipt") or {}
    return {
        "label": evidence["label"],
        "case": evidence["case"],
        "rep": evidence["rep"],
        "runner_module": evidence["code"]["runner_module"],
        "model_calls": len(evidence.get("model_calls", [])),
        "tools": [t["name"] for c in evidence.get("model_calls", []) for t in c["tool_calls"]],
        "published": answer is not None,
        "withheld_notice": bool(answer and NOTICE_MARK in answer),
        "answer": answer,
        "numbers_not_in_tool_results": sorted(_numbers(answer or "") - tool_numbers),
        "input_tokens": sum(int(u.get("input_tokens") or 0) for u in usage),
        "output_tokens": sum(int(u.get("output_tokens") or 0) for u in usage),
        "cost_krw": sum(float(row.get("actual_cost_krw") or 0) for row in ledger),
        "latency_ms": sum(int(c.get("elapsed_ms") or 0) for c in evidence.get("model_calls", [])),
        "run_status": [r["status"] for r in evidence.get("runs", [])],
        "trace_received": [bool(v.get("found")) for v in receipts.values()],
        "span_export_counts": evidence.get("span_export_counts"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    rows = [
        summarize(json.loads(p.read_text(encoding="utf-8")))
        for p in sorted(args.directory.glob("*-*-*.json"))
        if p.name != "summary.json"
    ]
    (args.directory / "summary.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    header = ["구분", "사례", "호출", "게시", "보류 안내", "입력 토큰", "출력 토큰", "비용(원)"]
    header += ["지연(ms)", "trace"]
    print("| " + " | ".join(header) + " |")
    print("|" + "---|" * len(header))
    for r in rows:
        received = bool(r["trace_received"]) and all(r["trace_received"])
        cells = [
            r["label"],
            f"{r['case']}-{r['rep']}",
            r["model_calls"],
            "예" if r["published"] else "아니오",
            "예" if r["withheld_notice"] else "아니오",
            r["input_tokens"],
            r["output_tokens"],
            f"{r['cost_krw']:.2f}",
            r["latency_ms"],
            "수신" if received else "미수신",
        ]
        print("| " + " | ".join(str(c) for c in cells) + " |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
