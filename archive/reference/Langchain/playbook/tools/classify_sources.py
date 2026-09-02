#!/usr/bin/env python3
"""Apply deterministic topic classification to Playbook source maps."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

GENERATOR_VERSION = "langchain-playbook-tools/0.1.0"

DEFAULT_KEYWORDS = {
    "runtime_identity": ["runtime", "run", "thread", "state", "fault tolerance", "checkpoint"],
    "policy_snapshot": ["policy", "auth", "permission", "oauth", "resource auth"],
    "model_gateway": ["model neutrality", "llm", "model", "provider", "gateway"],
    "tool_gateway": ["tool", "middleware", "harness", "mcp"],
    "approval_outbox": ["approval", "outbox", "commit", "side effect", "human-in-the-loop"],
    "hitl_resume": ["human", "hitl", "interrupt", "time travel", "resume"],
    "rls_multitenancy": ["tenant", "rls", "abac", "auth", "workspace"],
    "trace_redaction": ["trace", "observability", "redaction", "pii", "feedback", "otel"],
    "eval_promotion": ["eval", "judge", "rubric", "backtest", "readiness", "experiment"],
    "sandbox_execution": ["sandbox", "interpreter", "computer", "auth proxy", "harbor"],
    "context_memory_vfs": ["context", "memory", "compression", "store"],
    "loop_engineering": ["loop", "harness", "deep agents", "agent architecture"],
    "subagents": ["multi-agent", "subagent", "deep agents"],
    "deployment_fleet": ["fleet", "managed", "deployment", "agent server", "cron"],
    "mcp_a2a": ["mcp", "a2a", "json-rpc"],
    "cost_budget": ["cost", "cheap", "spend", "budget", "predictable"],
    "capability_template": ["case", "customer", "built", "framework", "skill"],
}


def load_taxonomy_keywords(path: Path) -> dict[str, list[str]]:
    """Load simple topic keywords from taxonomy.yml without external YAML deps."""
    if not path.exists():
        return DEFAULT_KEYWORDS
    text = path.read_text(encoding="utf-8")
    found: dict[str, list[str]] = {}
    for tag in DEFAULT_KEYWORDS:
        if f"  {tag}:" in text:
            words = set(DEFAULT_KEYWORDS[tag])
            words.add(tag.replace("_", " "))
            words.add(tag)
            found[tag] = sorted(words)
    return found or DEFAULT_KEYWORDS


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_jsonl(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def classify(row: dict, keywords: dict[str, list[str]]) -> tuple[list[str], int]:
    haystack = " ".join(
        str(row.get(key, ""))
        for key in ["title", "slug", "url_path", "url", "source_type"]
    ).lower()
    if row.get("categories"):
        haystack += " " + " ".join(row["categories"]).lower()
    tags = []
    score = 0
    for tag, words in keywords.items():
        hits = sum(1 for word in words if word in haystack)
        if hits:
            tags.append(tag)
            score += hits
    return sorted(set(tags)) or ["capability_template"], score


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-map", default="archive/reference/Langchain/playbook/source-map")
    parser.add_argument("--taxonomy", default="archive/reference/Langchain/playbook/taxonomy.yml")
    args = parser.parse_args()

    source_map = Path(args.source_map)
    keywords = load_taxonomy_keywords(Path(args.taxonomy))
    needs_review = []
    for name in ["article-map.jsonl", "docs-map.jsonl"]:
        path = source_map / name
        rows = read_jsonl(path)
        for row in rows:
            tags, score = classify(row, keywords)
            row["topic_tags"] = tags
            row["classification_score"] = score
            row["review_status"] = "classified" if score > 0 else "needs_review"
            row["classifier_version"] = GENERATOR_VERSION
            if row["review_status"] == "needs_review":
                needs_review.append({"id": row["id"], "title": row.get("title"), "source_map": name})
        write_jsonl(path, rows)
    write_jsonl(source_map / "needs_review.jsonl", needs_review)
    print(json.dumps({"classified": True, "needs_review": len(needs_review)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
