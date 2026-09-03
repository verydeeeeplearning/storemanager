#!/usr/bin/env python3
"""Build LangChain Playbook source maps from local scrape artifacts."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

GENERATOR_VERSION = "langchain-playbook-tools/0.1.0"
DOC_LINK_RE = re.compile(r"\[([^\]]+)\]\((https://docs\.langchain\.com/[^)]+)\)")


def repo_root_from_out(out: Path) -> Path:
    # out defaults to archive/reference/Langchain/playbook/source-map.
    return out.resolve().parents[3]


def jsonl_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def topic_tags(text: str) -> list[str]:
    haystack = text.lower()
    rules = {
        "runtime_identity": ["runtime", "run", "thread", "state", "fault tolerance"],
        "policy_snapshot": ["policy", "auth", "permission"],
        "model_gateway": ["model neutrality", "llm", "model", "provider"],
        "tool_gateway": ["tool", "middleware", "harness"],
        "approval_outbox": ["approval", "outbox", "commit", "side effect"],
        "hitl_resume": ["human", "hitl", "interrupt", "time travel", "resume"],
        "trace_redaction": ["trace", "observability", "redaction", "pii", "feedback"],
        "eval_promotion": ["eval", "judge", "rubric", "backtest", "readiness"],
        "sandbox_execution": ["sandbox", "interpreter", "computer", "auth proxy"],
        "context_memory_vfs": ["context", "memory", "compression", "vfs"],
        "loop_engineering": ["loop", "harness", "deep agents", "agent architecture"],
        "subagents": ["multi-agent", "subagent", "deep agents"],
        "deployment_fleet": ["fleet", "managed", "deployment"],
        "mcp_a2a": ["mcp", "a2a"],
        "cost_budget": ["cost", "cheap", "spend", "budget", "predictable"],
        "capability_template": ["case", "customer", "built", "framework"],
    }
    tags = [tag for tag, needles in rules.items() if any(needle in haystack for needle in needles)]
    return sorted(set(tags)) or ["capability_template"]


def build_article_map(manifest_path: Path, repo_root: Path) -> list[dict]:
    rows = []
    generated_at = datetime.now(timezone.utc).isoformat()
    for row in jsonl_rows(manifest_path):
        slug = row["slug"]
        article_rel = Path("archive/reference/Langchain") / row["article_path"]
        metadata_rel = Path("archive/reference/Langchain") / row["metadata_path"]
        raw_rel = Path("archive/reference/Langchain") / row["raw_html_path"]
        image_dir_rel = Path("archive/reference/Langchain/articles") / slug / "images"
        image_dir = repo_root / image_dir_rel
        image_files = []
        if image_dir.exists():
            image_files = sorted(str((image_dir_rel / child.name).as_posix()) for child in image_dir.iterdir() if child.is_file())
        text = " ".join(
            [
                row.get("title", ""),
                row.get("slug", ""),
                row.get("date", ""),
                " ".join(row.get("categories", [])),
            ]
        )
        rows.append(
            {
                "id": f"article:{slug}",
                "slug": slug,
                "title": row.get("title", ""),
                "url": row.get("url", ""),
                "final_url": row.get("final_url", row.get("url", "")),
                "source_type": "langchain_blog_2026",
                "source_status": "local_full_content",
                "publication_date": row.get("publication_date") or row.get("date"),
                "publication_year": row.get("publication_year"),
                "categories": row.get("categories", []),
                "authors": row.get("authors", []),
                "topic_tags": topic_tags(text),
                "article_path": article_rel.as_posix(),
                "metadata_path": metadata_rel.as_posix(),
                "raw_html_path": raw_rel.as_posix(),
                "image_count": len(image_files),
                "image_paths": image_files,
                "evidence_roles_allowed": ["pattern", "failure_mode", "case_study"],
                "generator_version": GENERATOR_VERSION,
                "generated_at": generated_at,
            }
        )
    return rows


def build_docs_map(docs_path: Path) -> list[dict]:
    text = docs_path.read_text(encoding="utf-8")
    seen: dict[str, str] = {}
    for match in DOC_LINK_RE.finditer(text):
        title, url = match.group(1).strip(), match.group(2).strip()
        seen.setdefault(url, title)
    generated_at = datetime.now(timezone.utc).isoformat()
    rows = []
    for url, title in sorted(seen.items()):
        url_path = url.removeprefix("https://docs.langchain.com/")
        docs_id = "docs:" + hashlib.sha1(url_path.encode("utf-8")).hexdigest()[:12]
        rows.append(
            {
                "id": docs_id,
                "title": title,
                "url": url,
                "url_path": url_path,
                "source_type": "langchain_official_docs",
                "source_status": "docs_link_only",
                "topic_tags": topic_tags(f"{title} {url_path}"),
                "evidence_roles_allowed": ["discovery"],
                "relevance": 1,
                "generator_version": GENERATOR_VERSION,
                "generated_at": generated_at,
            }
        )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--articles", default="archive/reference/Langchain/manifest.jsonl")
    parser.add_argument("--docs", default="docs/llm.txt")
    parser.add_argument("--out", default="archive/reference/Langchain/playbook/source-map")
    args = parser.parse_args()

    out = Path(args.out)
    repo_root = repo_root_from_out(out)
    article_rows = build_article_map(Path(args.articles), repo_root)
    docs_rows = build_docs_map(Path(args.docs))
    write_jsonl(out / "article-map.jsonl", article_rows)
    write_jsonl(out / "docs-map.jsonl", docs_rows)
    print(json.dumps({"articles": len(article_rows), "docs_links": len(docs_rows), "out": str(out)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

