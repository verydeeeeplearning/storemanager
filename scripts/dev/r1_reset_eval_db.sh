#!/usr/bin/env bash
# R-1 평가용 DB를 처음 상태로 되돌린다. 평가 전용 컨테이너의 storeos_dev 하나만 대상으로 한다.
# 실패한 시도가 남긴 미처리 메시지와 run이 다음 평가를 오염시키므로 시도마다 실행한다.
set -euo pipefail

CONTAINER="storeos-r1-pg-20261015"
PORT="55470"
DB="storeos_dev"
ADMIN="postgresql://postgres:postgres@127.0.0.1:${PORT}/${DB}"

docker exec "$CONTAINER" psql -U postgres -d storeos -q -c "DROP DATABASE IF EXISTS ${DB} WITH (FORCE)"
docker exec "$CONTAINER" psql -U postgres -d storeos -q -c "CREATE DATABASE ${DB}"

export APP_ENV=dev STOREOS_LOCAL_MIGRATIONS=1 STOREOS_MIGRATION_DSN="$ADMIN"
uv run --frozen --no-sync python scripts/db/migrate_storeos.py
uv run --frozen --no-sync python scripts/db/setup_storeos_checkpointer.py
echo "== seed_local_dev"
uv run --frozen --no-sync python scripts/seed/seed_local_dev.py "$ADMIN" | tail -2
# seed_franchise_demo의 main()은 일부 함수가 인자와 무관하게 5433 포트의 개발 DB를 고정해서 쓰므로
# 호출하지 않는다. 매장 활성화만 필요하므로 인자 DSN만 쓰는 seed_stores만 부른다.
echo "== seed_stores"
uv run --frozen --no-sync python -c "
from scripts.seed.seed_franchise_demo import seed_stores
print(len(seed_stores('${ADMIN}')), 'stores')
"
echo "== seed_manager_demo"
uv run --frozen --no-sync python scripts/seed/seed_manager_demo.py "$ADMIN" | tail -3
