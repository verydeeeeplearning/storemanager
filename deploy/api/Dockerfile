# syntax=docker/dockerfile:1.9
# api 컨테이너 — FastAPI + active LangGraph agent runtime. PLAN_34/PLAN_39.
# uv 멀티스테이지: 의존성 레이어 캐시 → 코드 복사. non-root, 시크릿 비-bake, frozen lock.
FROM python:3.12.13-slim-trixie@sha256:423ed6ab25b1921a477529254bfeeabf5855151dc2c3141699a1bfc852199fbf AS builder
COPY --from=ghcr.io/astral-sh/uv:0.10.0@sha256:78a7ff97cd27b7124a5f3c2aefe146170793c56a1e03321dd31a289f6d82a04f /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /app
# 의존성만 먼저 동기화(코드 변경에도 캐시 재사용)
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-dev
# Runtime image contains executable backend code and the exact reviewed LAB-01 evidence only.
COPY src /app/src
COPY scripts/db/bootstrap_storeos_runtime.py /app/scripts/db/bootstrap_storeos_runtime.py
COPY scripts/db/contract_runtime_executable_digest.py /app/scripts/db/contract_runtime_executable_digest.py
COPY scripts/db/migrate_storeos.py /app/scripts/db/migrate_storeos.py
COPY scripts/db/migration_compatibility.py /app/scripts/db/migration_compatibility.py
# 🔴 이 줄이 없어서 공고 인입이 **이미지에 없었다** (PLAN_54 C9 Phase 7 실측).
#    `scripts/` 는 파일 단위로만 복사되므로, Job 을 만들어도 실행 파일이 없다.
COPY scripts/workers/refresh_agent_observations.py /app/scripts/workers/refresh_agent_observations.py
COPY scripts/workers/run_automation_scheduler.py /app/scripts/workers/run_automation_scheduler.py
COPY scripts/workers/run_agent_dispatcher.py /app/scripts/workers/run_agent_dispatcher.py
COPY scripts/workers/run_dossier_worker.py /app/scripts/workers/run_dossier_worker.py
COPY scripts/workers/run_grants_ingest.py /app/scripts/workers/run_grants_ingest.py
COPY scripts/workers/run_recurring_billing.py /app/scripts/workers/run_recurring_billing.py
COPY scripts/ops/manage_cost_evidence.py /app/scripts/ops/manage_cost_evidence.py
COPY scripts/ops/reconcile_model_budget.py /app/scripts/ops/reconcile_model_budget.py
COPY scripts/workers/run_sandbox_task.py /app/scripts/workers/run_sandbox_task.py
# 소스 감시 배치(PLAN_70 D-21). 이 줄이 없으면 Job 을 만들어도 실행 파일이 없고, 한 번도 돌지 않은
# 감시는 모든 소스를 '수집 멈춤'으로 판정한다. 법령 적재(run_law_ingest.py)는 출시 범위가 정해진 뒤에 넣는다.
COPY scripts/workers/run_source_watch.py /app/scripts/workers/run_source_watch.py
COPY scripts/db/setup_storeos_checkpointer.py /app/scripts/db/setup_storeos_checkpointer.py
COPY scripts/checks/smoke_model_providers.py /app/scripts/checks/smoke_model_providers.py
COPY scripts/checks/smoke_worker_route.py /app/scripts/checks/smoke_worker_route.py
COPY docs/release/lab01 /app/docs/release/lab01
# Startup recomputes the executable digest from image bytes.  Keep the exact
# dependency contract in the runtime image instead of trusting an env claim.
COPY pyproject.toml uv.lock /app/
COPY deploy/api/Dockerfile /app/deploy/api/Dockerfile

FROM cgr.dev/chainguard/wolfi-base@sha256:771146c2dfc880902a185f060c3db5571473c46b267edd98c3119c83068dfb61 AS runtime
# The Debian runtime currently carries unfixed HIGH/CRITICAL OS CVEs.  Keep the
# build toolchain in the disposable builder and install only the pinned CPython
# runtime into a minimal Wolfi image.  The symlink preserves uv's absolute venv
# interpreter target created in the builder stage.
# SQLite 3.54.1 is built against glibc 2.44. Keep its base ABI and package paired.
RUN apk add --no-cache python-3.12=3.12.13-r10 sqlite-libs=3.54.1-r0 tzdata=2026c-r0 \
    && mkdir -p /usr/local/bin \
    && ln -s /usr/bin/python3.12 /usr/local/bin/python3
COPY --from=builder --chown=65532:65532 /app /app
ENV PATH="/app/.venv/bin:$PATH"
USER 65532:65532
WORKDIR /app
# Catch rolling repository ABI drift during build, before an API import can fail.
RUN python -c "import sqlite3, ssl; assert sqlite3.connect(':memory:').execute('SELECT 1').fetchone() == (1,); print(sqlite3.sqlite_version, ssl.OPENSSL_VERSION)"
EXPOSE 8080
# 컨테이너 헬스체크 = liveness
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8080/healthz').status==200 else 1)"]
CMD ["uvicorn", "src.infrastructure.api.main:app", "--host", "0.0.0.0", "--port", "8080"]
