#!/usr/bin/env python3
"""Validate the Store OS LangChain Harness Engineering Playbook."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

INVALID_DOC_LINK_ONLY_ROLES = {"api_semantics", "implementation_contract", "security_requirement", "binding_contract"}
GROUNDED_SOURCE_STATUSES = {"local_full_content", "local_contract"}
SRC_TOKEN_RE = re.compile(r"\[src:\s*([^\]]+)\]")
CONTRACT_TOKEN_RE = re.compile(r"\[contract:\s*([^\]]+)\]")
ARTICLE_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def strip_code_spans(text: str) -> str:
    """Remove fenced + inline code so citation-FORMAT examples shown in code
    (e.g. the CH-00 reading guide documenting `[src: <slug>]`) are not treated
    as live citations. Real citations belong in prose, not code."""
    text = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)
    text = re.sub(r"`[^`]*`", " ", text)
    return text


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_json(path: Path, obj: object) -> None:
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def repo_root_from_playbook(root: Path) -> Path:
    return root.resolve().parents[2]


def safe_repo_path(repo_root: Path, rel_path: str) -> Path | None:
    if not rel_path:
        return repo_root
    candidate = Path(rel_path)
    if candidate.is_absolute():
        return None
    root = repo_root.resolve()
    target = (root / candidate).resolve()
    try:
        target.relative_to(root)
    except ValueError:
        return None
    return target


def exists(repo_root: Path, rel_path: str) -> bool:
    target = safe_repo_path(repo_root, rel_path)
    return bool(target and target.exists())


def safe_playbook_path(root: Path, rel_path: str) -> Path | None:
    if not rel_path:
        return root
    candidate = Path(rel_path)
    if candidate.is_absolute():
        return None
    playbook_root = root.resolve()
    target = (playbook_root / candidate).resolve()
    try:
        target.relative_to(playbook_root)
    except ValueError:
        return None
    return target


def validate_source_refs(owner: str, refs: list[dict], repo_root: Path, errors: list[str]) -> None:
    for ref in refs:
        if ref.get("source_status") == "docs_link_only" and ref.get("evidence_role") in INVALID_DOC_LINK_ONLY_ROLES:
            errors.append(f"{owner} misuses docs_link_only evidence role: {ref.get('evidence_role')}")
        local_path = ref.get("local_path")
        if local_path and not exists(repo_root, local_path):
            errors.append(f"{owner} has unresolved source ref: {local_path}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="archive/reference/Langchain/playbook")
    args = parser.parse_args()
    root = Path(args.root)
    repo_root = repo_root_from_playbook(root)
    errors: list[str] = []
    warnings: list[str] = []

    article_rows = read_jsonl(root / "source-map/article-map.jsonl")
    docs_rows = read_jsonl(root / "source-map/docs-map.jsonl")
    card_rows = read_jsonl(root / "cards/index.jsonl")
    chapter_rows = read_jsonl(root / "playbooks/index.jsonl")
    checklist_rows = read_jsonl(root / "checklists/index.jsonl")
    manifest_rows = read_jsonl(root / "manifest.jsonl")
    handbook_rows = read_jsonl(root / "handbook/index.jsonl")
    needs_review_rows = read_jsonl(root / "source-map/needs_review.jsonl")

    if len(article_rows) != 107:
        errors.append(f"article-map row count is {len(article_rows)}, expected 107")
    if len({row.get("url") for row in docs_rows}) != 930:
        errors.append(f"docs-map unique URL count is {len({row.get('url') for row in docs_rows})}, expected 930")

    for row in article_rows:
        for key in ["article_path", "metadata_path", "raw_html_path"]:
            if not exists(repo_root, row.get(key, "")):
                errors.append(f"missing article source path: {row.get(key)}")
    for row in docs_rows:
        if row.get("source_status") == "docs_link_only" and row.get("evidence_roles_allowed") != ["discovery"]:
            errors.append(f"docs_link_only row has invalid evidence roles: {row.get('id')}")

    # docs-map false-green guard (official-docs harness audit):
    # docs-map rows are discovery-only external URLs with no local_path, so `ok: true`
    # does NOT mean an agent can resolve official API signatures on disk. Surface the gap.
    docs_unresolved = sum(1 for row in docs_rows if not row.get("local_path"))
    if docs_unresolved:
        warnings.append(
            f"docs-map: {docs_unresolved}/{len(docs_rows)} rows have no local_path "
            "(discovery-only external URLs). Offline agents cannot resolve official API signatures from them; "
            "use a live docs source (context7 MCP / WebFetch) for API verification. docs_link_only is discovery only."
        )

    for collection_name, rows in [("manifest", manifest_rows), ("cards", card_rows), ("chapters", chapter_rows), ("checklists", checklist_rows), ("handbook", handbook_rows)]:
        collection_ids = []
        for row in rows:
            row_id = row.get("id")
            if not row_id:
                errors.append(f"{collection_name} row missing id")
            collection_ids.append(row_id)
            path = row.get("path")
            target = safe_playbook_path(root, path) if path else None
            if path and not target:
                errors.append(f"{collection_name} row path escapes playbook root: {path}")
            elif path and not target.exists():
                errors.append(f"{collection_name} row points to missing path: {path}")
        collection_dupes = sorted({row_id for row_id in collection_ids if row_id and collection_ids.count(row_id) > 1})
        if collection_dupes:
            errors.append(f"duplicate ids in {collection_name}: {collection_dupes}")
    all_primary_ids = [row.get("id") for row in card_rows + chapter_rows + checklist_rows + handbook_rows if row.get("id")]
    duplicate_ids = sorted({row_id for row_id in all_primary_ids if all_primary_ids.count(row_id) > 1})
    if duplicate_ids:
        errors.append(f"duplicate ids: {duplicate_ids}")

    for card in card_rows:
        if card.get("status") in {"accepted", "adapted"} and card.get("confidence") == "low":
            errors.append(f"implementation-ready card has low confidence: {card.get('id')}")
        if card.get("status") in {"accepted", "adapted"} and not card.get("local_contract_refs"):
            errors.append(f"implementation-ready card missing local_contract_refs: {card.get('id')}")
        for ref in card.get("local_contract_refs", []):
            if not exists(repo_root, ref.get("path", "")):
                errors.append(f"card {card.get('id')} has unresolved local contract ref: {ref.get('path')}")
        validate_source_refs(f"card {card.get('id')}", card.get("source_refs", []), repo_root, errors)

    for chapter in chapter_rows:
        if not chapter.get("local_contract_refs"):
            errors.append(f"chapter missing local_contract_refs: {chapter.get('id')}")
        for ref in chapter.get("local_contract_refs", []):
            if not exists(repo_root, ref.get("path", "")):
                errors.append(f"chapter {chapter.get('id')} has unresolved local contract ref: {ref.get('path')}")
        validate_source_refs(f"chapter {chapter.get('id')}", chapter.get("source_refs", []), repo_root, errors)

    # Handbook chapters: general-purpose, so grounding is enforced via >=1 local article/contract
    # source_ref (not a mandatory Store OS contract), plus a citation lint over the authored body.
    ungrounded_chapters = 0
    docs_link_only_misuse = 0
    for chapter in handbook_rows:
        cid = chapter.get("id")
        refs = chapter.get("source_refs", [])
        if not any(ref.get("source_status") in GROUNDED_SOURCE_STATUSES for ref in refs):
            ungrounded_chapters += 1
            errors.append(f"handbook chapter ungrounded (needs >=1 local article/contract source_ref): {cid}")
        validate_source_refs(f"handbook {cid}", refs, repo_root, errors)
        for ref in chapter.get("local_contract_refs", []):
            if not exists(repo_root, ref.get("path", "")):
                errors.append(f"handbook {cid} has unresolved local contract ref: {ref.get('path')}")
        body_path = safe_playbook_path(root, chapter.get("path", "")) if chapter.get("path") else None
        if body_path and body_path.exists():
            prose = strip_code_spans(body_path.read_text(encoding="utf-8"))
            for token in SRC_TOKEN_RE.findall(prose):
                tok = token.strip()
                if tok.startswith("docs/llm.txt") or "source-map/docs-map" in tok:
                    docs_link_only_misuse += 1
                    errors.append(f"handbook {cid} cites docs_link_only as src evidence (discovery only): {tok}")
                elif ARTICLE_SLUG_RE.match(tok):
                    if not exists(repo_root, f"archive/reference/Langchain/articles/{tok}/article.md"):
                        errors.append(f"handbook {cid} has unknown article slug in src citation: {tok}")
                elif "/" in tok:
                    if tok.startswith("archive/reference/Langchain/articles/") and not tok.endswith("/article.md"):
                        errors.append(f"handbook {cid} article citation must point to /article.md: {tok}")
                    elif not exists(repo_root, tok):
                        errors.append(f"handbook {cid} has unresolved src citation: {tok}")
                else:
                    errors.append(f"handbook {cid} has malformed src citation (use [src: <article-slug>] or a repo path ending /article.md): {tok}")
            for token in CONTRACT_TOKEN_RE.findall(prose):
                tok = token.strip()
                if not exists(repo_root, tok):
                    errors.append(f"handbook {cid} has unresolved contract citation: {tok}")

    lookup = root / "lookup.yml"
    if not lookup.exists():
        errors.append("lookup.yml missing")
    else:
        lookup_text = lookup.read_text(encoding="utf-8")
        for rel in ["cards/LC-GATEWAY-001.md", "cards/LC-HITL-001.md", "cards/LC-EVAL-001.md"]:
            if rel not in lookup_text:
                errors.append(f"lookup.yml missing route to {rel}")

    coverage = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "articles": len(article_rows),
        "docs_links": len({row.get("url") for row in docs_rows}),
        "cards": len(card_rows),
        "chapters": len(chapter_rows),
        "checklists": len(checklist_rows),
        "handbook_chapters": len(handbook_rows),
        "ungrounded_chapters": ungrounded_chapters,
        "docs_link_only_misuse": docs_link_only_misuse,
        "manifest_items": len(manifest_rows),
        "needs_review": len(needs_review_rows),
        "duplicate_ids": duplicate_ids,
        "unresolved_refs": [error for error in errors if "unresolved" in error or "missing" in error],
        "errors": errors,
        "warnings": warnings,
    }
    write_json(root / "coverage-report.json", coverage)
    (root / "coverage-report.md").write_text(
        "# Playbook Coverage Report\n\n"
        f"- generated_at: {coverage['generated_at']}\n"
        f"- articles: {coverage['articles']}\n"
        f"- docs_links: {coverage['docs_links']}\n"
        f"- cards: {coverage['cards']}\n"
        f"- chapters: {coverage['chapters']}\n"
        f"- checklists: {coverage['checklists']}\n"
        f"- handbook_chapters: {coverage['handbook_chapters']}\n"
        f"- ungrounded_chapters: {coverage['ungrounded_chapters']}\n"
        f"- docs_link_only_misuse: {coverage['docs_link_only_misuse']}\n"
        f"- needs_review: {coverage['needs_review']}\n"
        f"- duplicate_ids: {len(duplicate_ids)}\n"
        f"- unresolved_refs: {len(coverage['unresolved_refs'])}\n"
        f"- errors: {len(errors)}\n",
        encoding="utf-8",
        newline="\n",
    )

    if errors:
        print(json.dumps({"ok": False, "errors": errors}, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps({"ok": True, "coverage": coverage}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
