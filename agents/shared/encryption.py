"""내장 암호화 설정을 검사합니다. 암호화 알고리즘·saver는 구현하지 않습니다."""

from __future__ import annotations

import os
from collections.abc import Mapping
from importlib.metadata import PackageNotFoundError, version

from agents.shared.factory import GraphServerNotConfigured
from agents.shared.payloads import PRIVATE_STATE_KEYS
from agents.shared.storage import require_storage_services

AES_JSON_KEYS = PRIVATE_STATE_KEYS | frozenset(
    {
        "input",
        "config",
        "context",
        "command",
        "resume",
        "values",
        "output",
        "kwargs",
        "langgraph_auth_user",
    }
)


def validate_encryption(environ: Mapping[str, str]) -> None:
    key = environ.get("LANGGRAPH_AES_KEY", "")
    if len(key.encode()) not in (16, 24, 32):
        raise GraphServerNotConfigured("storage encryption requires a valid AES key")
    configured = {
        name.strip()
        for name in environ.get("LANGGRAPH_AES_JSON_KEYS", "").split(",")
        if name.strip()
    }
    if not AES_JSON_KEYS <= configured:
        raise GraphServerNotConfigured("storage encryption is missing required JSON fields")
    if environ.get("LANGGRAPH_ENCRYPTION"):
        raise GraphServerNotConfigured("this project uses built-in AES, not a custom encryptor")
    if (
        environ.get("LANGGRAPH_RUNTIME_EDITION") == "inmem"
        and environ.get("LANGGRAPH_DISABLE_FILE_PERSISTENCE") != "true"
    ):
        raise GraphServerNotConfigured(
            "local in-memory checkpoints do not prove AES at rest; disable local file persistence"
        )
    try:
        version("pycryptodome")
    except PackageNotFoundError:
        raise GraphServerNotConfigured("storage encryption dependency is missing") from None


def validate_storage_startup() -> None:
    require_storage_services()
    validate_encryption(os.environ)
