"""MkDocs build hooks for the LangChain handbook learning site.

This file is referenced from ``mkdocs.yml`` (``hooks:``). It does NOT modify any
source file on disk — it only transforms the in-memory markdown that MkDocs
renders, so the authoritative ``*.ko.md`` chapters stay byte-for-byte unchanged
(scaffold/round-trip safety per PLAN_30).

Responsibility: every chapter begins with a fenced ```json front-matter block
(machine metadata: id/title/source_refs/...). That block is useful for the
validate pipeline but ugly on a reading site, so we strip the single leading
```json fence before rendering.
"""

from __future__ import annotations

import re

# Matches a single leading ```json ... ``` fence at the very top of the document
# (optionally preceded by a BOM / whitespace). Non-greedy so it stops at the
# first closing fence.
_FRONT_MATTER = re.compile(r"^﻿?\s*```json\s*\n.*?\n```[ \t]*\n?", re.DOTALL)


def on_page_markdown(markdown: str, *, page=None, config=None, files=None) -> str:  # noqa: ANN001
    """Strip the leading ```json front-matter fence from each chapter."""
    return _FRONT_MATTER.sub("", markdown, count=1)
