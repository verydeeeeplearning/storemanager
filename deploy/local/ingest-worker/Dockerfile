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

# MinerU 모델은 런타임에 다운로드(huggingface). backend=pipeline 고정, http-client 금지(egress, PLAN_32 D7).
# PYTHONUTF8: slim 베이스 C locale에서 한국어 stdout 인코딩 크래시 방지(UnicodeEncodeError).
ENV MINERU_MODEL_SOURCE=huggingface \
    PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    LANG=C.UTF-8

WORKDIR /app

# 🔴 여기까지가 2026-08-18 이전 상태였다 — 이미지는 있고 **돌릴 루프가 없었다.**
#    파기(purge) 루프를 먼저 이었고(비용 0이라 회계 결정을 기다릴 이유가 없었다), 결정 (c)로
#    인입 회계가 정해진 뒤 인입 루프도 이었다.
COPY src /app/src
COPY scripts/run_okf_purge_worker.py /app/scripts/run_okf_purge_worker.py
COPY scripts/run_okf_ingest_worker.py /app/scripts/run_okf_ingest_worker.py

# 한 번 돌고 끝난다(Cloud Run Job 의 실행 모델). 주기는 Scheduler 가 소유한다.
#
# ⚠️ **이 이미지는 워커 둘을 담지만 기본 실행은 파기 하나다.** 인입 잡은 command 를
#    덮어써서 돈다 — Cloud Run Job 정의가 그것을 소유한다(PLAN_34 A.12):
#
#        --command python --args /app/scripts/run_okf_ingest_worker.py
#
#    🔒 둘을 한 프로세스로 합치지 않는다: 인입은 모델을 부르고 분 단위로 걸리는데, 그 뒤에
#    파기가 줄 서면 파기 지연이 인입 지연에 묶인다(GDPR 요청이 임베딩을 기다린다).
ENTRYPOINT ["python", "/app/scripts/run_okf_purge_worker.py"]
