# PLAN68 전용 로컬 PG 준비안 — 아직 실행하지 않음

2026-10-03 읽기 전용 조사. 실제 설치 이미지 postgres:16.15의 ID는 1a6ab3f5345e이고 deploy/local/compose.yaml의 State DB는 postgres:16이다. 새 전용 환경은 기존 container/volume을 재사용하지 않고 설치된 16.15를 --pull=never로 사용하는 안이다.

| 항목 | 제안 |
|---|---|
| Container | storeos-plan68-db-20261003 |
| 새 named volume | storeos_plan68_pgdata_20261003 |
| Publish | 127.0.0.1:55468 → container 5432 |
| pytest 전용 DB | storeos_plan68_test |
| live UI DB | 필요 시 같은 새 서버 안의 별도 storeos_plan68_live. pytest DB와 공유하지 않음 |
| 타 프로젝트 | lens-m2-local-postgres-1/55433 등 기존 DB는 사용하지 않음 |

**확인된 guard 한계:** test/conftest.py는 DSN의 허용 host/dbname을 검사하지 않는다. SELECT 1 성공 후 advisory lock을 잡고 public schema를 초기화한다. 이 lock은 동시 세션을 막을 뿐 잘못된 대상 접속을 막지 않는다. scripts/db/migrate_storeos.py의 migration_dsn도 local opt-in과 DSN 존재만 검사하므로, 실행 전 별도의 정확한 대상 확인이 필요하다.

통합 담당자가 container·volume 이름의 부재와 port 55468 비점유를 확인한 뒤에만 아래 준비안을 실행한다. 기존 이름이 있으면 제거/재사용하지 말고 그 소유권을 확인하거나 새 이름을 고른다. 아래 명령은 이 문서 작성에서 실행하지 않았다.

~~~powershell
docker container inspect --format '{{.Id}}' storeos-plan68-db-20261003
docker volume inspect --format '{{.Name}}' storeos_plan68_pgdata_20261003
Get-NetTCPConnection -LocalPort 55468 -State Listen -ErrorAction SilentlyContinue
~~~

앞의 두 inspect는 미존재 오류가 기대값이고, port 결과는 빈 목록이 기대값이다. 기대 상태를 확인하기 전 기동하지 않는다.

~~~powershell
docker run --name storeos-plan68-db-20261003 --pull=never --label storeos.purpose=plan68-local-test --publish 127.0.0.1:55468:5432 --env POSTGRES_USER=postgres --env POSTGRES_PASSWORD=postgres --env POSTGRES_DB=storeos_plan68_test --mount type=volume,source=storeos_plan68_pgdata_20261003,target=/var/lib/postgresql/data --detach postgres:16.15
docker exec storeos-plan68-db-20261003 pg_isready -U postgres -d storeos_plan68_test
~~~

위 비밀번호는 저장소의 기존 local-only fixture 관례이며 실제 사용자/운영 비밀번호가 아니다. 외부 바인딩·실데이터 사용으로 확대하지 않는다.

시험 shell에서 세 DSN을 반드시 함께 지정한다. localhost의 IPv6 우회 대신 127.0.0.1을 사용한다. 이 값은 명시한 새 DB 밖으로 확장하지 않는다.

~~~powershell
$env:STOREOS_TEST_ADMIN_DSN = 'postgresql://postgres:postgres@127.0.0.1:55468/storeos_plan68_test'
$env:STOREOS_TEST_APP_DSN = 'postgresql://app:app@127.0.0.1:55468/storeos_plan68_test'
$env:STOREOS_TEST_SANDBOX_CONTROL_DSN = 'postgresql://sandbox_control:sandbox_control@127.0.0.1:55468/storeos_plan68_test'
$env:STOREOS_REQUIRE_PG = '1'
$env:STORE_OS_LIVE_TESTS = '0'
~~~

실행 직전 parsed DSN의 host=127.0.0.1, port=55468, dbname=storeos_plan68_test 및 세 DSN 대상 일치를 확인해야 한다. 자격증명 전체를 로그로 출력하지 않는다. conftest의 pg_migrated는 최초 fixture 실행에서 source migration과 contract SQL을 적용하므로 **실 PG 시험 실행 자체가 새 시험 DB의 파괴적 초기화**라는 사실을 인수한다. 동시에 다른 pytest 세션을 실행하지 않는다.

live DB는 별도로 생성·마이그레이션하고 setup_storeos_checkpointer.py를 적용해야 한다. 순서·migration 0139 번호는 root가 소유하며 이 준비안은 새 migration을 만들거나 적용하지 않는다. 전체 suite의 KP fixture에는 별도의 독립 KP DB와 KP_DATABASE_URL/KP_APP_DATABASE_URL도 필요하다. State PG 하나로 AGE/pgvector 검증까지 준비됐다고 주장하지 않는다.
