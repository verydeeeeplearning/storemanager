"""Canonical executable-bundle digest contract.

The version labels frozen into a run are human-managed routing labels.  This
digest is the machine-verifiable binding to the exact runtime semantics shipped
in an image, so it deliberately has a single, non-negotiable representation.
"""

from __future__ import annotations

import re
from typing import TypeGuard

EXECUTABLE_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$", re.ASCII)


def is_executable_digest(value: object) -> TypeGuard[str]:
    """Return whether *value* is a canonical lower-case SHA-256 reference."""

    return isinstance(value, str) and EXECUTABLE_DIGEST_RE.fullmatch(value) is not None


def require_executable_digest(value: object, *, name: str = "executable_digest") -> str:
    """Validate and return a canonical executable digest."""

    if not is_executable_digest(value):
        raise ValueError(f"{name} must be canonical sha256:<64 lowercase hex>")
    return value
