# syntax=docker/dockerfile:1.9
# api 컨테이너 — FastAPI + (후속) LangGraph driver. PLAN_34 A.2.
# uv 멀티스테이지: 의존성 레이어 캐시 → 코드 복사. non-root, 시크릿 비-bake, frozen lock.
FROM python:3.12-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /app
# 의존성만 먼저 동기화(코드 변경에도 캐시 재사용)
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-dev
COPY . /app

FROM python:3.12-slim AS runtime
RUN useradd -m app
COPY --from=builder --chown=app:app /app /app
ENV PATH="/app/.venv/bin:$PATH"
USER app
WORKDIR /app
EXPOSE 8080
# 컨테이너 헬스체크 = liveness
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8080/healthz').status==200 else 1)"]
CMD ["uvicorn", "src.infrastructure.api.main:app", "--host", "0.0.0.0", "--port", "8080"]
