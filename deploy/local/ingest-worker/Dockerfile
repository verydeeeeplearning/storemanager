# OKF 인입 워커 — RAG-Anything(MinerU + LightRAG)로 멀티모달 문서를 변형·인입 (PLAN_32 · PLAN_34 D34-10).
#
# 어떤 형식(PDF·이미지·표·수식)이든 MinerU `backend=pipeline`(완전 로컬·egress 0)로 파싱→LightRAG 4스토어
# 인입. 운영은 Cloud Run Job(별도 컴퓨트), 이 이미지는 로컬 개발 전용.
#
# ⚠ 핵심: CPU-only torch를 먼저 고정해 raganything가 deepseek-cuda-* 스택(멀티-GB)을 끌어오지 않게 한다
# (이미지 ~6-10GB → ~2-3GB). device="cpu"·backend="pipeline"과 정합(PLAN_32 D7).
FROM python:3.12-slim

# opencv/이미지 처리 런타임 시스템 의존(libGL 등) — slim 베이스에 없음.
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1; \
    rm -rf /var/lib/apt/lists/*

# 1) CPU-only torch 먼저 설치 → 이후 raganything가 이미 충족된 torch를 보고 CUDA 변형을 건너뜀.
RUN pip install --no-cache-dir torch==2.12.1 torchvision==0.27.1 \
        --index-url https://download.pytorch.org/whl/cpu

# 2) RAG-Anything 스택 버전 핀(PLAN_32 P0 lockfile — raganything/lightrag/mineru 동결).
RUN pip install --no-cache-dir \
        raganything==1.3.1 lightrag-hku==1.5.4 mineru==3.4.0

# 3) psycopg — 워커가 storeos-db(okf_ingest_jobs) claim/status에 사용(호스트 어댑터와 동일 드라이버).
RUN pip install --no-cache-dir "psycopg[binary]>=3.2"

# 4) 🔴 **우리 `src/` 가 실제로 쓰는 패키지** (실측 2026-08-19).
#    이 이미지는 `src/` 를 싣지만 `src/` 의 의존은 안 싣고 있었다. 그래서 추출 LLM 이
#    구성조차 안 됐다 — `ModuleNotFoundError: No module named 'langchain_deepseek'` 가
#    LightRAG 의 doc_status.error_msg 에만 적히고 잡은 성공으로 닫혔다.
#
#    🔒 **버전 지정자는 `pyproject.toml` 과 글자 그대로 같아야 한다.** 여기서 조금씩
#    흘러가면 워커가 호스트와 다른 라이브러리로 같은 코드를 돌리게 되고, 그 차이는
#    프로덕션 첫 요청에서만 드러난다. `test_worker_image_deps_match_pyproject` 가 고정한다.
#    ⚠️ `openai` 를 명시하는 이유: 안 적으면 pip 이 3.x 를 골라 우리 핀을 벗어날 수 있다.
#    2026-10-10 D2-2: Decisions API(openai 3.26 이상)를 쓰므로 핀을 `>=3.26,<4` 로 올렸다.
RUN pip install --no-cache-dir \
        "langchain-deepseek>=1,<2" \
        "langchain-core>=1.4,<2" \
        "openai>=3.26,<4"

# PYTHONUTF8: slim 베이스 C locale에서 한국어 stdout 인코딩 크래시 방지(UnicodeEncodeError).
ENV MINERU_MODEL_SOURCE=huggingface \
    PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    LANG=C.UTF-8

# 5) 🔴 **파서 모델을 빌드 시점에 굽는다** (실측 2026-08-19).
#
#    ⚠️ **처음 인용한 측정은 이 경로의 값이 아니었다.** 316.2s/29.4s 는 MinerU 기본
#    backend(`hybrid-engine`, VLM `MinerU2.5-Pro-2605-1.2B`)에서 잰 값이고, 아래에서
#    핀하는 것은 `pipeline`(`PDF-Extract-Kit-1.0`)이다. 옳은 결론을 틀린 근거로 받치고
#    있었으므로 pipeline 경로로 다시 쟀다:
#
#        네트워크 차단(`--network none`) 파싱  19.6s   · 캐시 2.5 GB (레이어 2.6 GB)
#
#    굽지 않으면 이 19.6s 앞에 다운로드가 통째로 붙는다 — Cloud Run Job 은 인스턴스가
#    매번 새로 뜨므로 문서 한 건마다다. (hybrid-engine 에서 그 비용은 287s 였다.)
#
#    ⚠️ 나가는 것은 **가중치 요청**이지 테넌트 문서가 아니다 — 유출이 아니라
#    *통제 밖 의존*으로 센다(`PLAN_32:38`·`PLAN_32A:15`). 과장하지 않는다.
#
#    🔴 **`-m pipeline` 이 맞으려면 런타임도 pipeline 이어야 한다.** 예전 이 자리의
#    주석은 *"backend=pipeline 고정"* 이라고 적었지만 **코드가 그것을 설정하지 않았다** —
#    MinerU 기본값은 `hybrid-engine` 이고, 네트워크를 끊은 프로브가 그것을 드러냈다
#    (VLM `MinerU2.5-Pro-2605-1.2B` 를 받으려다 실패). 핀은 `raganything_ingest` 가 진다.
RUN mineru-models-download -s huggingface -m pipeline

# 🥇 **"받아 놨다" 가 아니라 "없이도 된다" 가 증거다.** 오프라인을 강제해 두면 캐시가
#    빠졌을 때 조용히 재다운로드하는 대신 **큰 소리로 실패**한다.
#    ⚠️ 이 줄은 반드시 프리페치 **뒤**에 온다 — 앞에 두면 프리페치가 자기 발을 밟는다.
ENV HF_HUB_OFFLINE=1 \
    HF_HUB_DISABLE_TELEMETRY=1

WORKDIR /app

# 🔴 여기까지가 2026-08-18 이전 상태였다 — 이미지는 있고 **돌릴 루프가 없었다.**
#    파기(purge) 루프를 먼저 이었고(비용 0이라 회계 결정을 기다릴 이유가 없었다), 결정 (c)로
#    인입 회계가 정해진 뒤 인입 루프도 이었다.
COPY src /app/src
COPY scripts/workers/run_okf_purge_worker.py /app/scripts/workers/run_okf_purge_worker.py
COPY scripts/workers/run_okf_ingest_worker.py /app/scripts/workers/run_okf_ingest_worker.py
# 조립 스모크 — CI 가 이미지 안에서 돌린다(PLAN_52 Phase 3). 실행 번들이 아니므로
# 다이제스트에 영향이 없다(allowlist 는 src/ 트리와 명시된 8파일뿐).
COPY scripts/checks/smoke_okf_worker_assembly.py /app/scripts/checks/smoke_okf_worker_assembly.py

# 🔴 **실행 번들 allowlist 전부가 이미지에 있어야 한다** (실측 2026-08-19).
#    `_ingest_identity` → `current_executable_digest()` 는 `EXECUTABLE_BUNDLE_FILES`
#    (pyproject.toml·uv.lock·deploy/api/Dockerfile·scripts 6종·lab01 review-package)를
#    **전부 읽어** 다이제스트를 만든다. 하나라도 없으면 `ExecutableDigestError` 로 죽고,
#    인입 워커는 run context 를 **조립조차 못 한다**.
#
#    이것이 왜 안 들켰나: pytest 는 레포 루트에서 도니 그 파일들이 항상 있다. 이미지
#    안에서만 없다 — 그래서 스위트가 4,343건 초록인 채로 워커는 한 번도 못 떴다.
#    `deploy/api/Dockerfile` 은 같은 목록을 이미 정확히 담고 있었다(줄 14–24).
COPY pyproject.toml uv.lock /app/
COPY deploy/api/Dockerfile /app/deploy/api/Dockerfile
COPY scripts/db/bootstrap_storeos_runtime.py /app/scripts/db/bootstrap_storeos_runtime.py
COPY scripts/db/contract_runtime_executable_digest.py /app/scripts/db/contract_runtime_executable_digest.py
COPY scripts/workers/run_agent_dispatcher.py /app/scripts/workers/run_agent_dispatcher.py
COPY scripts/db/migrate_storeos.py /app/scripts/db/migrate_storeos.py
COPY scripts/db/migration_compatibility.py /app/scripts/db/migration_compatibility.py
COPY scripts/db/setup_storeos_checkpointer.py /app/scripts/db/setup_storeos_checkpointer.py
COPY scripts/checks/smoke_model_providers.py /app/scripts/checks/smoke_model_providers.py
COPY docs/release/lab01 /app/docs/release/lab01

# 한 번 돌고 끝난다(Cloud Run Job 의 실행 모델). 주기는 Scheduler 가 소유한다.
#
# ⚠️ **이 이미지는 워커 둘을 담지만 기본 실행은 파기 하나다.** 인입 잡은 command 를
#    덮어써서 돈다 — Cloud Run Job 정의가 그것을 소유한다(PLAN_34 A.12):
#
#        --command python --args /app/scripts/workers/run_okf_ingest_worker.py
#
#    🔒 둘을 한 프로세스로 합치지 않는다: 인입은 모델을 부르고 분 단위로 걸리는데, 그 뒤에
#    파기가 줄 서면 파기 지연이 인입 지연에 묶인다(GDPR 요청이 임베딩을 기다린다).
ENTRYPOINT ["python", "/app/scripts/workers/run_okf_purge_worker.py"]
