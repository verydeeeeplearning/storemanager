"""공급자를 설치하지 않은 서버를 ready로 띄우지 않습니다."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI

from agents.shared.encryption import validate_storage_startup
from agents.shared.factory import GraphServerNotConfigured, require_graph_provider
from agents.shared.storage_stream import StorageDeadlineMiddleware


@asynccontextmanager
async def lifespan(app: Any) -> AsyncIterator[None]:
    try:
        require_graph_provider()
    except GraphServerNotConfigured:
        if not os.environ.get("STOREOS_SEOUL_API_URL"):
            raise
        from agents.shared.bootstrap import configure_remote_native_from_env

        configure_remote_native_from_env()
        require_graph_provider()
    validate_storage_startup()
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(StorageDeadlineMiddleware)
