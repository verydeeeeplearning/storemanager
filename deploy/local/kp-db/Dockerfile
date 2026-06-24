# 지식 플레인(OKF/RAG-Anything) 로컬 개발 DB — PG16 + pgvector + Apache AGE
# 베이스: pgvector/pgvector:pg16 (pgvector 내장) → Apache AGE(PG16 릴리스)만 추가 빌드.
# 운영(PLAN_34 A.12)은 GCE self-host. 이 이미지는 로컬 개발 전용.
FROM pgvector/pgvector:pg16

# AGE 빌드 의존 (C 확장 — flex/bison/server-dev). 빌드 후 제거해 이미지 경량화.
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends \
        build-essential git ca-certificates flex bison \
        postgresql-server-dev-16; \
    git clone --depth 1 --branch release/PG16/1.5.0 \
        https://github.com/apache/age.git /tmp/age; \
    cd /tmp/age; \
    make PG_CONFIG=/usr/bin/pg_config; \
    make install PG_CONFIG=/usr/bin/pg_config; \
    cd /; rm -rf /tmp/age; \
    apt-get purge -y --auto-remove build-essential git flex bison postgresql-server-dev-16; \
    rm -rf /var/lib/apt/lists/*

# 신규 데이터 볼륨 최초 기동 시 1회 실행 (확장 활성화)
COPY initdb/ /docker-entrypoint-initdb.d/
