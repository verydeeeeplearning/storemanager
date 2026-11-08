> 2026-10-29 정리: 종료 고객과 폐쇄 환경의 식별정보를 제거했습니다. 아래 내용은 작성 당시의 기록입니다.

# PLAN_70 Phase 2 DB 객체 삭제 명세와 DROP migration 초안

상태: 작성 완료. 기준은 브랜치 `codex/plan70-agent-manager`, HEAD `79001c46`입니다. 정적 읽기만 했고 DB 접속, 시험 실행, 서버 기동, 레포 수정은 하지 않았습니다. 이 파일이 유일한 산출물입니다.

대상은 `docs/release/plan70/dead-code-inventory-20261007.md`의 §2.6, §3.6, §4.6이고, 근거 보고서는 `docs/release/plan70/evidence/dc-e-database.md`입니다.

## 절 목록

0. 요약 표
1. 확인한 전제 (HEAD 기준 사실)
2. 커밋 묶음 제안과 시험 명령
3. 객체별 명세 (O1~O12)
4. 제외 객체와 경계 확인
5. DROP migration 초안 SQL
6. 시험 fixture, 보안 시험, 새 시험 명세
7. 확신이 낮은 항목과 사용자 확인이 필요한 항목

## 0. 요약 표

| 항목 | 값 |
|---|---|
| 대상 목록 행 | §2.6 0행(표가 개수 요약뿐입니다), §3.6 6행, §4.6 3행. 합계 9행 |
| 삭제 판정 객체 | 18개. 표 8개, 함수 9개, 트리거 1개 |
| `유지로 바뀜` | 표 3개: `pos_connections`, `review_connections`, `telemetry` |
| `보류`(규칙 7) | 표 1개: `labor_calcs`(D-45) |
| `이관`, `이미 없음` | 0개 |
| migration 으로 지우는 코드 파일 | 0개. 새 SQL 파일 1개(`0177_plan70_drop_unused_db_objects.sql`)만 추가합니다 |
| DB 삭제 때문에 같은 묶음 또는 앞 묶음에서 지워야 하는 운영 코드 | 1개 파일: `src/infrastructure/persistence/rendered_result_store.py`(코드 쪽 명세 소관) |
| 지울 시험 | 시험 파일 1개(`test/integration/test_exe01_real_repo.py`, 함수 4개)와 시험 함수 1개(`test_rolling_old_function_terminal_is_audited_and_cannot_enter_v2_retry`). 합계 함수 5개 |
| 고칠 시험 | `test/integration/test_mcp_sandbox_audit_pg.py`(함수 1개 부분 수정), `test/integration/test_phase2_platform_schema.py`(3줄), `test/conftest.py`(8줄) |
| 고칠 운영 코드 | `src/infrastructure/persistence/supabase_repo.py` 허용 목록 6줄 |
| 고쳐야 하는 센서 | 없습니다. 센서 `test/integration/test_db_isolation_covers_every_table.py`는 `test/conftest.py` 목록을 고치면 충족됩니다. 보안 기준선 `test/harness/test_security_gate_scope.py`는 이 묶음에서 변하지 않습니다(6절에서 근거를 적었습니다) |
| 새로 쓸 시험 | `test/integration/test_plan70_phase2_dropped_db_objects_pg.py`(제안. 6.3) |
| 고칠 문서 | `docs/specs/내가게매니저_제품SPEC_v1.0.md:964`, `TESTING.md:170`과 `:503`, `docs/plans/PLAN_03_cap_EXE-01.md:170`, `docs/plans/PLAN_00_index.md:88`, `docs/plans/PLAN_36_cap_LAB-01.md:88`, `docs/plans/PLAN_44_agent_layer_removal.md:603,638`, `docs/plans/PLAN_45_donor_transplant.md:1092-1106`, `docs/operations/REMAINING_WORK_20260906.md:632-636` |

인벤토리와 다르게 확인한 점은 네 가지입니다.

1. 인벤토리 §3.6은 `test/security/test_mcp_sandbox_production_boundary.py:73-77`을 'ACL 시험이 이름 목록으로 검사한다'고 적었습니다. 실제 코드는 `0045_sandbox_retry_attempts.sql` 파일 본문만 읽는 문자열 단언입니다. 새 migration 이 0045를 고치지 않으므로 이 시험은 고칠 필요가 없습니다.
2. 인벤토리 §4.6은 `pos_connections`, `review_connections`, `telemetry`, `labor_calcs`를 '삭제 후보로 보면 안 된다'는 보고서 문구와 함께 등급 3 행에 넣었습니다. 앞의 3개는 운영 route 와 거버넌스 코드가 지금도 읽으므로 이 명세에서 `유지로 바뀜`으로 판정했습니다.
3. 인벤토리 §3.6의 `sales_snapshots`는 `ingest_sales.py` 전체가 아니라 그 파일의 `ingest_sales_from_source` 함수만 씁니다. 같은 파일의 `ingest_sales` 함수는 `sales` 표(유지)에 씁니다.
4. sandbox v1 함수는 `0045`가 롤링 배포 호환을 위해 일부러 남긴 래퍼입니다. 이 래퍼를 직접 호출하는 시험이 `test_mcp_sandbox_audit_pg.py`에 2곳 있어, 인벤토리의 '함께 지울 시험' 열보다 시험 수정 범위가 넓습니다.

## 1. 확인한 전제 (HEAD 기준 사실)

### 1.1 migration 번호와 적용 방식

- `src/infrastructure/persistence/migrations/`에 파일이 176개 있고 마지막은 `0176_manager_round_child_source_events.sql`입니다. `0177`은 없습니다(보존 브랜치 `backup/plan68-round-repin-wip-20261007`에만 `0177_manager_round_head_runtime_repin.sql`이 있습니다). 따라서 새 파일 번호는 `0177`로 제안합니다. 파일 이름이 달라 충돌하지는 않지만, 보존 브랜치의 0177이 나중에 합쳐질 가능성이 있으면 `0178`로 바꿔도 됩니다. 번호 연속성을 검사하는 센서는 찾지 못했습니다(`test/unit/deploy/test_storeos_migrations.py:35-45`는 정렬 순서와 일부 파일 이름 존재만 확인합니다).
- 적용기는 `scripts/db/migrate_storeos.py:126-171`입니다. 파일 이름 정렬 순서로 적용하고, 파일 이름별 SHA-256 checksum 을 `storeos_meta.schema_migrations`에 기록합니다. 이미 적용된 파일이 바뀌면 `migration checksum changed`로 실패합니다. 따라서 옛 파일을 고치지 않고 새 파일을 더하는 방식(PLAN_70 결정 1)이 유일하게 안전합니다. 한 번 적용된 새 파일도 고칠 수 없으므로, DB 묶음을 여러 커밋에 걸쳐 같은 파일에 덧붙이는 방식은 피해야 합니다.
- 각 파일은 `conn.transaction()` 안에서 한 번에 실행되므로 파일 안의 문장은 모두 한 트랜잭션입니다. 시험 fixture(`test/conftest.py:405-418`)는 `DROP SCHEMA public CASCADE`로 비운 뒤 migrations 전체를 정렬 순서로, 이어서 `contracts/*.sql`을 적용합니다.
- 계약 SQL(`src/infrastructure/persistence/contracts/`)은 `0048_runtime_executable_digest_contract.sql`과 `0087_policy_snapshot_delegation_v4_contract.sql` 두 개입니다. 이 두 파일과 `kp_migrations/`, `seeds/`에는 이 명세의 객체 이름이 한 건도 없습니다(`git grep -nw`로 확인했습니다). 따라서 DROP 때문에 계약 SQL 을 고칠 일은 없습니다.

### 1.2 배포 파이프라인에서의 위치

`.github/workflows/backend-deploy.yml:506-522`의 'Apply expand migrations' 단계가 `scripts/db/migrate_storeos.py`를 실행합니다. 이 단계는 새 리비전이 트래픽을 받기 전에 돌고, 그때 이전 리비전이 아직 서비스 중일 수 있습니다. 반대로 `contracts/`는 이전 리비전을 비운 뒤(`:1030` 'post-drain') 적용됩니다.

따라서 이전 리비전이 호출할 수 있는 객체를 지우는 일은 원칙상 `contracts/` 소관입니다. 이 명세에서 이전 리비전이 호출할 가능성이 있는 객체는 sandbox v1 함수 5개뿐입니다. 다음 두 사실 때문에 이번에는 `migrations/`에 두는 안을 기본으로 제안합니다.

- 인벤토리 §0.6은 운영 환경이 아직 한 번도 부팅에 성공한 적이 없다고 적었습니다(`docs/operations/GCP_ENVIRONMENT_STATUS.md:33`). 따라서 v1 을 부르는 이전 리비전이 서비스 중일 가능성이 없습니다.
- 앱 코드는 이미 `_v2`만 부릅니다(`src/infrastructure/sandbox/remote.py:188,263,331,344,363`).

운영에 v1 호출 리비전이 있을 수 있다고 판단되면, 5절 SQL 의 '그룹 C'(sandbox 함수)만 `contracts/0177_...sql`로 옮깁니다. 시험 fixture 는 contracts 를 마지막에 적용하므로 시험 결과는 같습니다.

### 1.3 공통 사실

- 표 8개는 모두 `FORCE ROW LEVEL SECURITY`와 `tenant_isolation` 정책을 가진 tenant 표이고, 7개는 `app` 롤에 DML 권한이 부여돼 있습니다. 예외는 `inner_model_results`이며 `0047:252`가 `app`의 권한을 모두 회수했습니다. `DROP TABLE`은 그 정책, 인덱스, 제약, 트리거, 권한을 함께 지웁니다.
- 이 명세의 객체를 참조하는 뷰는 없습니다. 뷰는 `current_consent_records` 하나뿐이고 `consent_records`를 읽습니다(유지).
- 이 명세의 표를 참조하는 FK 는 `messages → sessions` 하나뿐입니다. 나머지 표는 들어오는 FK 가 0건입니다(`git grep -nE "REFERENCES +<표>"`로 확인했습니다).
- 함수 정의 중 이름이 같은 과적재(overload)는 없습니다. 0040의 v1 5개를 0045가 같은 인자 형식으로 `CREATE OR REPLACE`했습니다.
- `FORCE ROW LEVEL SECURITY` 표는 RLS 를 우회하지 못하는 역할이 읽으면 오류 없이 0행으로 보입니다(`src/infrastructure/persistence/data_migration.py` 머리말이 같은 경고를 합니다). 운영 DB 행 수를 확인하는 사람은 superuser 또는 `BYPASSRLS` 역할을 써야 합니다. 5절 SQL 의 가드는 이 문제를 `row_security = off`로 막습니다.

## 2. 커밋 묶음 제안과 시험 명령

시험 명령은 실행하지 않고 적기만 했습니다. 전체 스위트는 Phase 2 끝에 1회만 돌립니다(`docs/HARNESS_PROTOCOL.md`의 '바뀐 파일과 영향받는 디렉터리만' 원칙).

| 묶음 | 내용 | 선행 조건 | 독립성 |
|---|---|---|---|
| DB-0. 사람 확인 (커밋 없음) | 로컬 PG 와 hosted DB 에서 표 8개의 행 수 확인(6.4의 질의), v1 sandbox 함수를 부르는 리비전이 없는지 확인 | 사용자 승인 | 이 확인이 끝나기 전에는 hosted DB 에 적용하지 않습니다(PLAN_70 Phase 2 품질 게이트) |
| DB-1. 코드 선행 묶음 (다른 명세 소관) | `rendered_result_store.py`와 `test/integration/test_exe01_real_repo.py` 삭제. `ingest_sales_from_source` 처분. `notify_payment_obligation.py` 처분 | 없음 | `rendered_results`를 지우는 DROP 은 반드시 이 묶음 뒤입니다. 나머지 둘은 PG 시험이 걸리지 않으므로 필수는 아니고 '코드와 DB 가 어긋나지 않게 하는' 권장 순서입니다 |
| DB-2. DROP migration 과 시험 (이 명세의 본 묶음) | 5절 SQL 을 `0177_plan70_drop_unused_db_objects.sql`로 추가. 6절의 fixture, 시험, 허용 목록 수정. 새 PG 시험 추가 | DB-1, DB-0 | RED 확인은 로컬에서만 하고(목록을 먼저 고치면 `test_db_isolation_covers_every_table`이 실패합니다), 커밋은 RED 를 남기지 않도록 GREEN 과 함께 1개로 만듭니다 |
| DB-3. 문서 정리 | 위 요약 표의 문서 줄에 'PLAN_70에서 제거, 필요하면 git 이력에서 복원'을 기록 | DB-2 | 독립 |

그룹 4개(A 표 4개, B 코드 쪽 표 3개, C sandbox 함수, D inner model replay)를 커밋마다 따로 지우려면 그룹마다 migration 파일을 1개씩(0177~0180) 만들어야 합니다. 이미 커밋한 migration 파일에 덧붙이면 다른 DB 에서 checksum 불일치가 납니다. Phase 8의 매니저 객체 DROP 은 그다음 번호를 씁니다. 이 명세는 파일 1개 안을 그룹 4개로 나눠 썼으므로, 분할할 때는 SQL 블록을 그대로 나누면 됩니다.

### 2.1 실행해야 할 시험 명령 (실행하지 않았음)

```
# RED 확인(목록만 먼저 고친 상태에서 실패해야 합니다)
uv run pytest test/integration/test_db_isolation_covers_every_table.py test/integration/test_plan70_phase2_dropped_db_objects_pg.py -q

# GREEN 확인(0177 추가 뒤)
uv run pytest test/integration/test_db_isolation_covers_every_table.py test/integration/test_plan70_phase2_dropped_db_objects_pg.py test/integration/test_phase2_platform_schema.py test/integration/test_mcp_sandbox_audit_pg.py test/integration/test_sandbox_outbox_dispatch_pg.py -q

# 모든 migration 을 읽는 센서와 마이그레이션 재생 시험
uv run pytest test/unit/deploy/test_storeos_migrations.py test/unit/deploy/test_postgres_regex_limits.py test/harness/test_no_blocking_uniqueness.py test/harness/test_notification_source_of_truth.py test/harness/test_null_store_membership_exemptions.py test/harness/test_numeric_readings_have_nowhere_to_land.py test/integration/test_consent_upgrade_consumers_pg.py test/integration/test_supabase_to_cloudsql_migration.py -q

# 보안 센서
uv run pytest test/security/test_mcp_sandbox_production_boundary.py test/harness/test_security_gate_scope.py -q

# 정적 검사
uv run ruff check test/conftest.py test/integration/test_mcp_sandbox_audit_pg.py test/integration/test_phase2_platform_schema.py src/infrastructure/persistence/supabase_repo.py
uv run ruff format --check test/integration/test_mcp_sandbox_audit_pg.py test/conftest.py src/infrastructure/persistence/supabase_repo.py
```

Phase 2 끝에는 `pnpm run verify:static`과 `pnpm run verify`를 1회 돌립니다. 표 8개가 사라지는 것은 스키마 계약 변경이므로 `uv run pytest test/integration -q`도 같은 시점에 1회 권장합니다.

## 3. 객체별 명세

공통 표기: `FORCE RLS`는 `ALTER TABLE ... FORCE ROW LEVEL SECURITY`입니다. 코드 참조 검색은 `git grep -nw "<이름>" -- . ':!archive/reference' ':!src/infrastructure/persistence/migrations' ':!docs/release/plan70' ':!docs/release/plan68/evidence'` 형식이고, 이름이 흔한 `sessions`, `messages`는 SQL 용례(`FROM|INTO|JOIN|TABLE|REFERENCES|TRUNCATE` 다음에 오는 이름, 따옴표 문자열)로 좁혀 따로 검색했습니다.

### O1. `messages` (표)

| 항목 | 내용 |
|---|---|
| 목록 위치 | §3.6 DB 행 1 (`messages`를 먼저 지움) |
| 판정 | 삭제 (그룹 A, 가장 먼저 지움) |
| 정의 | `0001_init.sql:203-211`. FK `(tenant_id, session_id) → sessions(tenant_id, id)`(`:210`), FK `tenant_id → tenants` |
| 이후 변경 | `0002_rls.sql:25` `GRANT ... ON ALL TABLES`(당시 표 전체). `0002_rls.sql:32-36` DO 루프(RLS ENABLE/FORCE, `tenant_isolation` 정책, 배열 `:35`). `0015_phase2_platform.sql:486-513` DO 루프(`ALTER POLICY tenant_isolation ... TO app`, `tenant_jwt_isolation` 정책 생성, 배열 `:493`). ALTER TABLE, 함수 재정의, 트리거 바인딩은 없습니다(0117의 두 DO 배열에 없음) |
| 참조하는 다른 DB 객체 | 들어오는 FK 0건, 뷰 0건, 함수 본문 0건, 트리거 0건. `git grep -nw messages -- migrations contracts seeds kp_migrations` 6줄 중 3줄(`0001:203`, `0002:35`, `0015:493`)이 정의와 정책 배열이고, 1줄(`0015:296`)은 `inquiry_threads`의 jsonb 컬럼 이름, 2줄(`0149_manager_worker_heartbeat.sql:1,4`)은 주석입니다 |
| 코드 참조 | `src/infrastructure/persistence/supabase_repo.py:45` 허용 목록 문자열 1건. `repo.query("messages")` 또는 `repo.insert("messages")` 호출 0건. 코드의 다른 `"messages"`는 LLM 대화 배열 키입니다(`src/infrastructure/model/gateway.py:323` 등) |
| 시험 fixture 목록 | `test/conftest.py:326` (`_DB_TABLES`) |
| 보안 시험 단언 | 없습니다(`test/security/`에 이름 0건) |
| 함께 지울 것 | `test/conftest.py:326` 한 줄 |
| 함께 고칠 것 | `supabase_repo.py:45` 한 줄. `docs/specs/내가게매니저_제품SPEC_v1.0.md:964`의 목록에서 `messages` 제거 |
| 위험 | `sessions` 보다 먼저 지워야 합니다(FK). 단어가 흔해 `-w` 검색에 노이즈가 많습니다 |

### O2. `sessions` (표)

| 항목 | 내용 |
|---|---|
| 목록 위치 | §3.6 DB 행 1 |
| 판정 | 삭제 (그룹 A) |
| 정의 | `0001_init.sql:192-201`. `UNIQUE (tenant_id, id)`가 `messages` FK 의 대상 키이고, FK `(tenant_id, store_id) → stores(tenant_id, id)`가 있습니다 |
| 이후 변경 | `0002_rls.sql:32-36`(배열 `:35`), `0015:486-513`(배열 `:493`)은 `messages`와 같습니다. 추가로 `0117_governance_lifecycle.sql:334-366`(`store_offboarding_write_fence`, 배열 `:340`)과 `:371-406`(`purged_resource_restore_fence`, 배열 `:377`)의 DO 블록이 `sessions`에 BEFORE INSERT OR UPDATE 트리거 2개를 붙입니다. 이 표에는 `tenant_id`, `store_id`, `id`가 모두 있으므로 두 조건을 만족합니다. 컬럼 조건은 `information_schema`로 판정하므로 실제 생성 여부는 DB에서 확인해야 합니다(추정) |
| 참조하는 다른 DB 객체 | 들어오는 FK 1건(`messages`, `0001:210`). 뷰 0건, 함수 본문 0건. 트리거 2개는 `DROP TABLE`과 함께 사라집니다. 트리거 함수 `app.reject_offboarded_store_write`, `app.reject_purged_resource_restore`는 다른 표에도 붙어 있어 유지합니다 |
| 코드 참조 | `supabase_repo.py:44` 허용 목록 문자열 1건. SQL 용례 검색(`FROM\|INTO\|JOIN\|TABLE\|REFERENCES\|TRUNCATE` 뒤 `sessions`)은 `0001`의 정의 2줄 외에 0건입니다. 코드의 `sessions` 는 모두 `operation_sessions` 표, `/v1/operations/sessions` 경로, JSON 키입니다(`scripts/e2e/live_e2e_probe.py:194`는 `operation_sessions`를 읽습니다) |
| 시험 fixture 목록 | `test/conftest.py:325` |
| 보안 시험 단언 | 없습니다. 0117 트리거를 검사하는 시험은 `sessions`를 이름으로 단언하지 않습니다(`git grep -nw sessions -- test/security` 노이즈를 제외하면 DB 표 용례 0건) |
| 함께 지울 것 | `test/conftest.py:325` |
| 함께 고칠 것 | `supabase_repo.py:44`. `docs/specs/내가게매니저_제품SPEC_v1.0.md:964` |
| 위험 | `DROP TABLE`은 FK 가 걸린 `tenants`, `stores`에 짧게 강한 잠금을 요구할 수 있습니다(추정. PostgreSQL 이 참조 대상 표의 FK 검사 트리거를 함께 지우기 때문입니다). 5절 SQL 은 `lock_timeout`을 걸었습니다 |

### O3. `break_glass_grants` (표)

| 항목 | 내용 |
|---|---|
| 목록 위치 | §3.6 DB 행 2 |
| 판정 | 삭제 (그룹 A) |
| 정의 | `0015_phase2_platform.sql:85-93` (FK `tenant_id → tenants`) |
| 이후 변경 | `0015:459-483` DO 루프(RLS ENABLE/FORCE, `tenant_isolation` 정책, `GRANT ... TO app`, 배열 `:464`). 이후 migration 에서 변경 0건 |
| 참조하는 다른 DB 객체 | 들어오는 FK 0건, 뷰 0건, 함수 본문 0건, 트리거 0건 |
| 코드 참조 | `supabase_repo.py:55` 허용 목록 문자열 1건. 도메인 객체와 use case(`phase2_foundations.py:136-205`의 `issue_break_glass`, `use_break_glass`)는 audit 콜백만 쓰고 이 표에 접근하지 않습니다. 이 use case 의 처분은 코드 쪽 명세(§4.1)가 정합니다 |
| 시험 fixture 목록 | `test/conftest.py:279`, `test/integration/test_phase2_platform_schema.py:18`(`_PHASE2_TABLES`) |
| 보안 시험 단언 | `test_phase2_tables_exist_with_forced_rls`가 이 표의 FORCE RLS 를 단언합니다(`:60-66`). 이 시험은 보안 마커가 없는 통합 시험입니다. 같은 파일의 보안 마커 시험 4개(`:110`, `:165`, `:220`, `:262`)는 이 표를 쓰지 않습니다 |
| 함께 지울 것 | `conftest.py:279`, `test_phase2_platform_schema.py:18` |
| 함께 고칠 것 | `supabase_repo.py:55` |
| 위험 | `_PHASE2_TABLES`에서 빼지 않으면 `{row["relname"]} == _PHASE2_TABLES` 단언이 실패합니다 |

### O4. `tax_review_packages` (표)

| 항목 | 내용 |
|---|---|
| 목록 위치 | §3.6 DB 행 2 |
| 판정 | 삭제 (그룹 A) |
| 정의 | `0015_phase2_platform.sql:268-277` |
| 이후 변경 | `0015:459-483` DO 루프(배열 `:468`). 이후 변경 0건 |
| 참조하는 다른 DB 객체 | 없음(O3과 같습니다) |
| 코드 참조 | `supabase_repo.py:70` 1건. `prepare_tax_review_package`(`phase2_operations.py:261`)는 DB 에 접근하지 않고 값 객체를 돌려줍니다 |
| 시험 fixture 목록 | `test/conftest.py:287`, `test_phase2_platform_schema.py:36` |
| 보안 시험 단언 | O3과 같습니다 |
| 함께 지울 것 / 고칠 것 | `conftest.py:287`, `test_phase2_platform_schema.py:36`, `supabase_repo.py:70` |
| 위험 | 없음. O3과 한 덩어리로 처리합니다 |

### O5. `rendered_results` (표)

| 항목 | 내용 |
|---|---|
| 목록 위치 | §3.6 DB 행 5 |
| 판정 | 삭제 (그룹 B). 단 코드 쪽 `rendered_result_store.py`와 PG 시험 파일을 먼저 지운 뒤여야 합니다 |
| 정의 | `0009_exe01_rendered.sql:5-11`(PK `(tenant_id, run_id)`), `:13-20`(RLS, 정책, `GRANT`) |
| 이후 변경 | `0015:486-513`의 jwt 정책 루프(배열 `:494`)만 있습니다 |
| 참조하는 다른 DB 객체 | 들어오는 FK 0건, 뷰 0건, 함수 본문 0건, 트리거 0건 |
| 코드 참조 | `src/infrastructure/persistence/rendered_result_store.py:61,74`(INSERT, SELECT). 그 모듈의 클래스 `PostgresRenderedResultStore`(`:49`)는 `git grep -nE "rendered_result_store\|PostgresRenderedResultStore" -- src scripts`에서 자기 파일 외 0건으로, 운영 조립(`composition/`)이 만들지 않습니다. 포트 `RenderedResultStore`(`src/domain/interfaces/ports/state_runtime.py:233`)와 `evaluate_manual_check.py`는 별개이며 그 처분은 코드 쪽 명세 소관입니다 |
| 시험 fixture 목록 | `test/conftest.py:313` |
| 보안 시험 단언 | 없습니다. 이 표를 실제 PG 로 검사하는 시험은 `test/integration/test_exe01_real_repo.py`(`pytestmark = integration`) 4개이고, 그중 `test_rendered_result_is_tenant_isolated`(`:123`)는 보안 마커가 없어 보안 기준선에 들어가지 않습니다 |
| 함께 지울 것 | `test/integration/test_exe01_real_repo.py` 파일 전체(함수 4개: `:76`, `:103`, `:123`, `:146`). `test/conftest.py:313` |
| 함께 고칠 것 | `TESTING.md:503`(EXE-01 행의 실PG 시험 이름). `docs/plans/PLAN_03_cap_EXE-01.md:170`, `docs/plans/PLAN_00_index.md:88` |
| 위험 | 파일을 안 지우면 이 시험 4개가 `UndefinedTable`로 실패합니다. `docs/audits/FINDINGS_21_divergence_20260718.md:433`은 과거 감사 기록이므로 고치지 않습니다 |

### O6. `sales_snapshots` (표)

| 항목 | 내용 |
|---|---|
| 목록 위치 | §3.6 DB 행 6 |
| 판정 | 삭제 (그룹 B) |
| 정의 | `0014_phase2_sales.sql:9-22`(FK `(tenant_id, store_id) → stores`), `:24-30`(RLS, 정책, `GRANT`) |
| 이후 변경 | `0015:486-513`의 jwt 정책 루프(배열 `:494`). 같은 `0014:3-7`의 `ALTER TABLE sales ADD COLUMN`은 `sales` 표(유지)의 변경이라 영향 없습니다 |
| 참조하는 다른 DB 객체 | 들어오는 FK 0건, 뷰 0건, 함수 본문 0건 |
| 코드 참조 | `src/application/use_cases/ingest_sales.py:100-101`(`ingest_sales_from_source` 함수의 `repo.insert("sales_snapshots", ...)`), `supabase_repo.py:30`. 같은 파일의 `ingest_sales`(`:46-70`)는 `sales`에 씁니다. 운영 조립은 두 함수를 부르지 않습니다(`test/harness/test_declared_surface_has_a_runtime_path.py:69-75`가 'POS 웹훅 `api/pos_webhooks.py`가 인입을 소유한다'고 등재) |
| 시험 fixture 목록 | `test/conftest.py:293`, `test/integration/test_phase2_platform_schema.py:23` |
| 보안 시험 단언 | `test_phase2_tables_exist_with_forced_rls`(O3과 같음) |
| 함께 지울 것 | `conftest.py:293`, `test_phase2_platform_schema.py:23` |
| 함께 고칠 것 | `supabase_repo.py:30`. 코드 쪽 명세가 `ingest_sales_from_source`를 지울 때 그 시험(`test/integration/test_ingest_sales_from_source.py`)의 `snapshot_row` 단언 2곳(`:46-47`, `:79-80`)도 함께 처리합니다 |
| 위험 | `test_ingest_sales_from_source.py`는 `InMemoryStateRepository`를 쓰므로 표를 지워도 이 시험은 실패하지 않습니다. 하지만 `ingest_sales_from_source`가 코드에 남으면 존재하지 않는 표를 가리키는 코드가 됩니다. 그래서 코드 정리와 같은 묶음 또는 앞 묶음이어야 합니다 |

### O7. `payment_obligations` (표)

| 항목 | 내용 |
|---|---|
| 목록 위치 | §4.6 DB 행 3 (지급의무 통지 테이블) |
| 판정 | 삭제 (그룹 B). 사용자가 등급 3 제거를 승인했습니다 |
| 정의 | `0013_lab01_calc_accuracy.sql:11-23`(`UNIQUE (tenant_id, idempotency_key)`), `:25-31`(RLS, 정책, `GRANT`) |
| 이후 변경 | `0015:486-513`의 jwt 정책 루프(배열 `:494`) |
| 참조하는 다른 DB 객체 | 들어오는 FK 0건, 뷰 0건, 함수 본문 0건 |
| 코드 참조 | `src/application/use_cases/notify_payment_obligation.py:91`(기본 인자 `completed_entity="payment_obligations"`), `supabase_repo.py:52`. 이 use case 를 부르는 시험 3개 파일(`test/unit/application/test_notify_payment_obligation.py`, `test/unit/application/test_payment_obligation_skip_completed.py`, `test/integration/test_payment_obligation_sweep.py`)은 모두 인메모리 대역을 씁니다(`test_payment_obligation_sweep.py:35-50`가 자체 `_Repo`). 하네스는 '라우트 0개'로 등재했습니다(`test_declared_surface_has_a_runtime_path.py:98`) |
| 시험 fixture 목록 | `test/conftest.py:310` |
| 보안 시험 단언 | 없습니다 |
| 함께 지울 것 | `conftest.py:310` |
| 함께 고칠 것 | `supabase_repo.py:52`. `docs/plans/PLAN_36_cap_LAB-01.md:88`('완료-스킵 실 기록(payment_obligations 테이블/outbox)은 후속 배선')에 'PLAN_70에서 제거'를 기록. `docs/operations/REMAINING_WORK_20260906.md:632-636` |
| 위험 | `PLAN_36`이 이 표를 앞으로 쓸 자리로 적었습니다. 사용자 승인 범위이므로 삭제로 판정하지만, 지급의무 통지를 다시 살리면 `0013:11-31`에서 복원해야 합니다 |

### O8. sandbox v1 함수 5개 (함수)

| 이름 | 0040 정의 | 0045 재정의 | 시그니처(DROP 에 쓰는 형식) | 호출 |
|---|---|---|---|---|
| `app.admit_sandbox_execution` | `0040:117` | `0045:619-678`(본문이 `admit_sandbox_execution_v2`를 부르고 `attempt_generation`이 1이 아니면 `'sandbox v1 worker cannot claim retry generation'` 예외) | `(uuid,uuid,uuid,text,text,text,text,text,jsonb,jsonb,jsonb,text,text,uuid,integer)` | 시험만 `test/integration/test_mcp_sandbox_audit_pg.py:314,566` |
| `app.heartbeat_sandbox_execution` | `0040:234` | `0045:680-694`(본문이 `heartbeat_sandbox_execution_v2`를 부름, `:691`) | `(uuid,uuid,text,uuid,integer)` | 0건 |
| `app.record_sandbox_teardown` | `0040:266` | `0045:696-711`(본문이 `record_sandbox_teardown_v2`를 부름) | `(uuid,uuid,text,uuid,text)` | 시험만 `:588` |
| `app.finalize_sandbox_execution` | `0040:315` | `0045:713-770`(자체 구현, `attempt_generation=1` 조건) | `(uuid,uuid,text,uuid,text,text,jsonb,text,jsonb)` | 시험만 `:598` |
| `app.recover_sandbox_execution` | `0040:373` | `0045:772-785`(본문이 `recover_sandbox_execution_v2`를 부름) | `(uuid,uuid,text,uuid)` | 0건 |

| 항목 | 내용 |
|---|---|
| 목록 위치 | §3.6 DB 행 3 |
| 판정 | 삭제 (그룹 C) |
| 이후 변경 | 권한은 `0040:401-429`가 `REVOKE ALL ... FROM PUBLIC`과 `GRANT EXECUTE ... TO app`을 걸었고, `0045:787-815`가 같은 문장을 다시 걸었습니다. 함수가 지워지면 권한도 함께 사라집니다. 이 5개를 부르는 다른 SQL 함수, 트리거, 정책은 없습니다(`git grep -nw`로 `0040`, `0045` 외 0건) |
| 참조하는 다른 DB 객체 | 표 `sandbox_executions`(`0034:4`), `sandbox_execution_attempts`(`0045:25`)를 읽고 쓰지만 이 표들은 유지합니다. 반환형 `public.sandbox_executions`(`recover`)는 표 타입을 쓸 뿐 의존을 만들지 않습니다 |
| 코드 참조 | 운영 코드는 `_v2`만 부릅니다(`src/infrastructure/sandbox/remote.py:188,263,331,344,363`). v1 이름 검색 결과는 시험 2개 파일뿐입니다 |
| 시험 fixture 목록 | 해당 없음(함수는 TRUNCATE 목록과 무관) |
| 보안 시험 단언 | `test/security/test_mcp_sandbox_production_boundary.py:73-79`는 `0045` 본문에서 `DROP FUNCTION app.<이름>`이 없고 `app.<이름>_v2`가 있음을 확인합니다. 0045 파일은 바뀌지 않으므로 계속 통과하고 고칠 필요가 없습니다. 보안 마커가 붙은 `test_sandbox_pg_admission_race_has_one_remote_effect_owner`(`test_mcp_sandbox_audit_pg.py:163`)는 v1을 부르지 않습니다 |
| 함께 고칠 것 | `test/integration/test_mcp_sandbox_audit_pg.py` 2곳. (1) `test_transient_terminal_retry_has_one_generation_owner_and_exact_success_replay`(`:210`)에서 v1 호출 블록 `with pytest.raises(ObjectNotInPrerequisiteState, match="sandbox v1 worker cannot claim retry generation")`(약 `:307-331`)과 그 앞의 `authority` 조회, `old_owner` 생성, 그 뒤 `fenced` 단언(`:332-337`)을 지웁니다. 이 블록이 쓰던 `lease_expires_at` 과거화 UPDATE(`:301-305`)는 뒤의 `store.admit(..., lease_owner=second.lease_owner)` 동작에 영향을 줄 수 있으므로 지우지 말고 시험으로 확인합니다. (2) `test_rolling_old_function_terminal_is_audited_and_cannot_enter_v2_retry`(`:498-623`, 파일 끝까지)를 통째로 지웁니다. 두 수정 뒤 `import json`(미사용)과 `ObjectNotInPrerequisiteState`(`:11` import 에서 미사용)를 ruff 로 정리합니다 |
| 위험 | v1 래퍼는 '옛 워커는 재시도 세대를 가져갈 수 없다'는 롤링 배포 방어를 가집니다. 지우면 옛 워커의 호출은 `function does not exist`로 실패합니다(차단은 유지됩니다). 운영 리비전이 v1을 부르는 상태가 아닌지 DB-0 에서 확인해야 합니다. 서명 있는 인자 목록을 `DROP FUNCTION`에 정확히 써야 합니다. 인자 형식이 틀리면 'function does not exist'로 migration 이 실패하므로 로컬 PG 시험에서 즉시 드러납니다 |

### O9. `app.heartbeat_sandbox_execution_v2` (함수)

| 항목 | 내용 |
|---|---|
| 목록 위치 | §3.6 DB 행 4 |
| 판정 | 삭제 (그룹 C, v1 5개를 지운 뒤) |
| 정의 | `0045_sandbox_retry_attempts.sql:383-`. 시그니처 `(uuid,uuid,text,uuid,integer,integer)` |
| 이후 변경 | `REVOKE`(`0045:822`), `GRANT`(`:841`). 이후 변경 0건 |
| 참조하는 다른 DB 객체 | 함수 본문 호출은 v1 래퍼 `heartbeat_sandbox_execution`(`0045:691`) 하나뿐이고 그 래퍼도 이 묶음에서 지웁니다. `LANGUAGE sql` 본문은 PostgreSQL 이 의존을 추적하지 않으므로 DB 가 순서를 강제하지 않지만, 의미상 v1을 먼저 지웁니다 |
| 코드 참조 | 0건. `git grep -n -i heartbeat -- src/infrastructure/sandbox` 결과 없음. 시험 0건 |
| 시험 fixture 목록 / 보안 시험 | 해당 없음 / 없음 |
| 위험 | 장기 실행 sandbox 의 lease 연장 기능이라 sandbox 제어 서비스가 나중에 쓸 수 있습니다(계획서에서 언급은 찾지 못했습니다). 필요해지면 `0045:383`에서 복원합니다 |

### O10. inner model replay (표 1, 함수 3, 트리거 1)

| 항목 | 내용 |
|---|---|
| 목록 위치 | §4.6 DB 행 1 |
| 판정 | 삭제 (그룹 D) |
| 정의 | 표 `inner_model_results` `0047_inner_model_result_replay.sql:5-28`(FK `(tenant_id, run_id) → graph_runs(tenant_id, run_id)`, `:18`), RLS와 정책 `:30-35`. 트리거 함수 `public.enforce_inner_model_result_immutability()` `:37-54`(스키마 없이 정의되어 `public`에 만들어집니다). 트리거 `inner_model_result_first_completion`(BEFORE UPDATE OR DELETE) `:56-58`. `app.claim_inner_model_result` `:60-144`. `app.complete_inner_model_result` `:146-250` |
| 이후 변경 | `0047` 이후 migration, contracts, seeds 에서 이름 0건입니다. 권한은 `0047:252-264`가 표에서 `PUBLIC, app, authenticated`의 모든 권한을 회수하고 함수 2개에만 `app`의 EXECUTE 를 부여했습니다 |
| 시그니처 | `claim`: `(uuid,uuid,text,text,text,jsonb,jsonb,text,bigint)`. `complete`: `(uuid,uuid,text,text,text,jsonb,jsonb,text,bigint,jsonb,text)`. 트리거 함수: `()` |
| 참조하는 다른 DB 객체 | 나가는 FK `graph_runs`뿐(들어오는 FK 0건). 뷰, 다른 함수 본문 0건 |
| 코드 참조 | 5개 이름 모두 `git grep -nw`로 `src`, `scripts`, `web`, `e2e`, `test` 0건이고 `test/conftest.py:215`만 있습니다. 시험 파일은 PLAN_44 가 이미 제거했습니다(`TESTING.md:170`의 취소선 항목) |
| 시험 fixture 목록 | `test/conftest.py:215` |
| 보안 시험 단언 | 없습니다 |
| 함께 지울 것 | `conftest.py:215` |
| 함께 고칠 것 | `TESTING.md:170`(취소선 줄에 'DB 객체도 PLAN_70에서 제거' 추가), `docs/plans/PLAN_44_agent_layer_removal.md:603,638`('보존 확정' 표에 PLAN_70 제거 기록), `docs/plans/PLAN_45_donor_transplant.md:1092-1106`(§7 보류 항목 '유지 쪽이 합리적' 초기 소견에 제거 사실을 기록) |
| 위험 | PLAN_44:641은 운영 DB 행 수를 미확인으로 기록했습니다. 로컬 개발 DB 는 0행이었습니다(`PLAN_44:632-641`). 5절 가드가 0행이 아니면 migration 을 멈춥니다. 또한 `PLAN_45 §7`은 model replay 를 '비용 사고 직결, 유지가 합리적'으로 적었습니다(7절에 확신 낮음으로 올렸습니다) |

### O11. 유지로 바뀜: `pos_connections`, `review_connections`, `telemetry` (표 3개)

| 표 | 정의 | 운영 코드가 읽는 곳 | 의존 DB 객체 |
|---|---|---|---|
| `pos_connections` | `0015:120` | `src/infrastructure/api/pos_webhooks.py:554,617`(웹훅 인증과 연결 조회), `src/infrastructure/api/manager.py:1673`, `src/infrastructure/governance/store.py:243,335,1116`, `return_artifact.py:121` | 들어오는 FK `pos_webhook_events (tenant_id, connection_id)`(`0021:21`). 컬럼 추가 `0021:4,7`, `0109:5`. 0117 트리거 2개 바인딩(`:343`, `:380`). 도메인 목록 `src/domain/services/governance.py`의 `pos_connection` 종류(`:44`, `:71`) |
| `review_connections` | `0095:16` | `src/infrastructure/api/review_webhooks.py:209`(웹훅 연결 조회) | 들어오는 FK `review_webhook_events (tenant_id, connection_id)`(`0095:50`). 정적 시험 `test/harness/test_review_webhook_wiring.py:89-101`이 `0095` 본문의 CREATE TABLE 과 RLS 배열을 단언 |
| `telemetry` | `0001:90` | `src/infrastructure/governance/store.py:261,350,375,1119`, `return_artifact.py:133`, 도메인 `governance.py:47,73`(`telemetry` 종류), `supabase_repo.py:34` | 0117 트리거 2개 바인딩 |

판정은 `유지로 바뀜`입니다. 이유는 다음과 같습니다.

1. 세 표를 지우면 살아 있는 웹훅 route 2개(POS, 리뷰)와 퇴점 반출·삭제 manifest(거버넌스)가 `UndefinedTable`로 실패합니다.
2. `pos_connections`와 `review_connections`는 지금 살아 있는 표(`pos_webhook_events`, `review_webhook_events`)가 FK 로 참조하므로, 지우려면 그 표와 웹훅 route 도 함께 지워야 합니다. 이는 등급 1~3 제거의 범위를 넘습니다.
3. 근거 보고서도 '삭제 후보로 보면 안 된다'고 적었고(`dc-e-database.md:153`), 인벤토리 §4.6도 같은 문구를 그대로 옮겼습니다.

사용자가 그래도 지우라고 하면 선행 작업은 다음과 같습니다. 이 목록은 판단을 위한 자료이고 이 명세의 DROP 에는 넣지 않았습니다.

- `pos_connections`: `pos_webhook_events` 표와 `api/pos_webhooks.py`의 인입 route, `manager.py:1673`의 조회, 거버넌스 `store.py`와 `return_artifact.py`의 `pos_connection` 항목, `governance.py`의 허용 종류, 관련 시험을 먼저 처분해야 합니다.
- `review_connections`: `review_webhook_events`와 `api/review_webhooks.py`, `.env.example:196`의 시크릿 설명, `test_review_webhook_wiring.py`, `test_review_webhook_pg.py`를 먼저 처분해야 합니다.
- `telemetry`: 거버넌스 manifest 종류 `telemetry`(도메인, 인프라)와 `store.py`, `return_artifact.py`의 목록 항목을 먼저 지워야 합니다.

### O12. 보류: `labor_calcs` (표)

D-45(노무 계산 센서가 항상 빈 결과를 읽음)로 분류된 항목이라 이 명세에서 지우지 않습니다. `capability_sensors.py:164`와 `tool_execution.py:511`이 지금도 읽습니다(`0001:111`, `test/conftest.py:317`, `supabase_repo.py:36`). 결함 처리 Phase 3의 결정에 따릅니다.

## 4. 제외 객체와 경계 확인

| 객체 | 처분 | 이유 |
|---|---|---|
| soft memory 표 3개(`agent_soft_memories`, `agent_soft_memory_events`, `soft_memory_retention_health`), 함수 10개, 공용 표 트리거 3개, 전용 트리거 2개 | 남김 | 결정 6. 인벤토리 §8 |
| `autonomy_state`(`0001:83`) | 남김 | D-42 결함 의심(쓰기만 있고 읽는 쪽이 빠진 기능) |
| `delegation_policy_revocations`, 함수 `enforce_delegation_revocation_insert_cas`, 트리거 2개 | 남김 | D-44 |
| `labor_calcs` | 남김 | D-45 (O12) |
| `manager_reassign_audit`, `agent_accepted_intent_family_provenance`, `manager_decision_signing_keys`, 함수 `fence_manager_decision_key_change`, 트리거 `manager_decision_key_change_fence`, 공용 Case 트리거 4개, `app.restrict_manager_case_update`, `manager_*`와 `agent_*` 전부 | 남김 | 등급 5. Phase 8 이 처리 |
| `incident_runbook_versions`, `customer_case_quarantine_refs`, `review_webhook_events`, `store_offboarding_events`, `inventory_items` | 남김 | 근거 보고서 §4가 '설계상 앱 밖 입력'이거나 '제거 불가(멱등 장부)'로 판정했고, §2.6, §3.6, §4.6 행에도 없습니다 |
| `current_consent_records`(뷰), `sandbox_executions`, `sandbox_execution_attempts`, `_v2` 함수 5개 | 남김 | 살아 있는 경로 |

이 명세의 DROP 이 다른 객체에 닿지 않는지 확인한 내용입니다.

- `sessions`에 붙는 0117 트리거 2개는 `app.reject_offboarded_store_write`, `app.reject_purged_resource_restore`를 부릅니다. 이 함수는 다른 표(`users`, `shifts`, `graph_runs` 등)에도 붙어 있으므로 유지됩니다.
- `pos_connections`, `telemetry`, `labor_calcs`에 붙은 같은 트리거는 표를 지우지 않으므로 그대로입니다.
- `inner_model_results`의 FK 는 `graph_runs`로 나가는 방향뿐입니다. 이 표를 지워도 `graph_runs`는 제약이 줄어들 뿐입니다.
- 공통 정책 함수 `app.current_tenant_id()`, 롤 `app`, `authenticated`는 다른 표가 계속 씁니다.

## 5. DROP migration 초안 SQL

파일 이름 제안은 `src/infrastructure/persistence/migrations/0177_plan70_drop_unused_db_objects.sql`입니다. 이 초안은 레포에 만들지 않았습니다. 문장 순서는 가드, 트리거, 함수, 표입니다(이 명세의 객체에 뷰는 없습니다). `CASCADE`를 쓰지 않았으므로 예상하지 못한 의존 객체가 있으면 migration 이 실패합니다.

```sql
-- PLAN_70 Phase 2: drop DB objects that no running code path reads or writes.
-- Inventory : docs/release/plan70/dead-code-inventory-20261007.md  (3.6, 4.6)
-- Evidence  : docs/release/plan70/evidence/dc-e-database.md
--
-- Forward-only.  Older migration files stay untouched (PLAN_70 decision 1).
-- Order: guard, triggers, functions, tables.  No CASCADE on purpose: an unexpected
-- dependent object must stop this migration instead of disappearing silently.
--
-- Kept on purpose (other PLAN_70 phases or live readers): pos_connections,
-- review_connections, telemetry, labor_calcs, autonomy_state,
-- delegation_policy_revocations, every soft memory object, every manager_* and
-- agent_* object.

SET LOCAL lock_timeout = '5s';

-- Group 0. Row guard.  FORCE ROW LEVEL SECURITY makes a role without BYPASSRLS see
-- 0 rows with no error, so row_security is switched off: such a role gets an error
-- here instead of a false 0.  Superuser and BYPASSRLS roles are not affected.
DO $$
DECLARE
  target_table text;
  row_total bigint;
BEGIN
  PERFORM set_config('row_security', 'off', true);
  FOREACH target_table IN ARRAY ARRAY[
    'messages', 'sessions', 'break_glass_grants', 'tax_review_packages',
    'rendered_results', 'sales_snapshots', 'payment_obligations',
    'inner_model_results'
  ] LOOP
    EXECUTE format('SELECT count(*) FROM public.%I', target_table) INTO row_total;
    IF row_total > 0 THEN
      RAISE EXCEPTION 'refusing to drop public.%: % row(s) present', target_table, row_total
        USING ERRCODE = '55000';
    END IF;
  END LOOP;
END
$$;

-- Group D (triggers). inner model replay.
DROP TRIGGER inner_model_result_first_completion ON public.inner_model_results;

-- Group C. sandbox v1 wrappers first, then the v2 function only they called.
DROP FUNCTION app.admit_sandbox_execution(
  uuid, uuid, uuid, text, text, text, text, text, jsonb, jsonb, jsonb, text, text, uuid, integer
);
DROP FUNCTION app.heartbeat_sandbox_execution(uuid, uuid, text, uuid, integer);
DROP FUNCTION app.record_sandbox_teardown(uuid, uuid, text, uuid, text);
DROP FUNCTION app.finalize_sandbox_execution(
  uuid, uuid, text, uuid, text, text, jsonb, text, jsonb
);
DROP FUNCTION app.recover_sandbox_execution(uuid, uuid, text, uuid);
DROP FUNCTION app.heartbeat_sandbox_execution_v2(uuid, uuid, text, uuid, integer, integer);

-- Group D (functions). inner model replay.
DROP FUNCTION app.claim_inner_model_result(
  uuid, uuid, text, text, text, jsonb, jsonb, text, bigint
);
DROP FUNCTION app.complete_inner_model_result(
  uuid, uuid, text, text, text, jsonb, jsonb, text, bigint, jsonb, text
);
DROP FUNCTION public.enforce_inner_model_result_immutability();

-- Group A. scaffolding tables (child first: messages -> sessions).
DROP TABLE public.messages;
DROP TABLE public.sessions;
DROP TABLE public.break_glass_grants;
DROP TABLE public.tax_review_packages;

-- Group B. tables whose only writers were modules that no entry point imports.
DROP TABLE public.rendered_results;
DROP TABLE public.sales_snapshots;
DROP TABLE public.payment_obligations;

-- Group D (table). inner model replay.
DROP TABLE public.inner_model_results;
```

### 5.1 SQL 설계 판단

- `IF EXISTS`를 쓰지 않았습니다. 모든 환경은 0001부터 순서대로 적용하므로 객체가 있어야 하고, 이름이나 인자 형식이 틀리면 시험에서 바로 실패해야 합니다. 환경마다 상태가 다를 수 있다고 판단하면 `IF EXISTS`를 붙여도 의미는 바뀌지 않습니다.
- 가드는 사람이 하는 '운영 행 수 확인'(PLAN_44:641, 인벤토리 §2.6)을 migration 이 대신 강제합니다. 표에 행이 있으면 migration 이 멈추고 배포가 중단됩니다(데이터 손실보다 안전한 쪽으로 틀립니다). 가드가 필요 없다고 정하면 `DO` 블록 전체를 지워도 나머지 문장은 그대로 동작합니다. 가드는 DB 에서 실행해 보지 못한 초안이므로 로컬 PG 에서 다음 세 가지를 확인해야 합니다. (1) 빈 표에서는 통과합니다. (2) 행을 1개 넣으면 `55000`으로 멈춥니다. (3) `BYPASSRLS`가 없는 소유자 롤로 실행하면 'query would be affected by row-level security policy' 오류가 납니다.
- 시험 `test_consent_upgrade_consumers_pg.py`는 0119 이후 migration 을 데이터가 들어 있는 DB 에 다시 적용합니다. 이 시험이 넣는 행(tenants, tenant_memberships, consent 표)은 가드 대상 표가 아니므로 통과해야 합니다.
- `SET LOCAL lock_timeout`은 `tenants`, `stores`, `graph_runs`가 FK 대상이라 `DROP TABLE`이 이 표들에 잠금 대기를 만들 수 있기 때문에 넣었습니다(추정). 5초 안에 잠금을 못 얻으면 migration 이 실패하고 트랜잭션이 되돌려집니다.
- 이 파일에는 `UNIQUE (...)`, `store_id IS NULL AND role`, `{n,m}` 정규식, `uq_store_claims_single_active` 문자열이 없습니다. 모든 migration 을 읽는 센서 6개(`test_no_blocking_uniqueness`, `test_notification_source_of_truth`, `test_null_store_membership_exemptions`, `test_numeric_readings_have_nowhere_to_land`, `test_postgres_regex_limits`, `test_consent_upgrade_consumers_pg`)의 패턴과 겹치지 않는 것을 코드를 읽어 확인했습니다.

### 5.2 롤백

DROP 은 데이터를 되돌릴 수 없습니다. 되돌리는 migration 은 `0001:192-211`, `0009:5-20`, `0013:11-31`, `0014:9-30`, `0015:85-93,268-277`과 그 RLS 정책, `0040`·`0045`의 함수 정의, `0047`의 정의를 복사해 새 번호로 추가해야 합니다. 행은 되살릴 수 없으므로 hosted DB 에 적용하기 전에 DB-0 의 행 수 확인과 `pg_dump --schema-only` 보관이 필요합니다. hosted DB 적용은 PLAN_70 범위 밖이며 별도 승인 대상입니다.

## 6. 시험 fixture, 보안 시험, 새 시험 명세

### 6.1 반드시 같은 커밋에서 고칠 목록

| 파일 | 줄(HEAD 기준) | 처리 | 안 하면 |
|---|---|---|---|
| `test/conftest.py` `_DB_TABLES` | `215`(`inner_model_results`), `279`(`break_glass_grants`), `287`(`tax_review_packages`), `293`(`sales_snapshots`), `310`(`payment_obligations`), `313`(`rendered_results`), `325`(`sessions`), `326`(`messages`) | 8줄 삭제 | `_DIRTY_PROBE`(`:438-440`)가 목록의 모든 표에 `SELECT 1 FROM <표>`를 실행하므로 표를 지우는 순간 **모든 DB 시험**이 `UndefinedTable`로 실패합니다. `test_the_isolation_list_has_no_ghosts`도 실패합니다 |
| `test/integration/test_phase2_platform_schema.py` `_PHASE2_TABLES` | `18`, `23`, `36` | 3줄 삭제(`break_glass_grants`, `sales_snapshots`, `tax_review_packages`). `pos_connections`(`:21`)는 유지 | `test_phase2_tables_exist_with_forced_rls`의 집합 동등 단언이 실패합니다 |
| `src/infrastructure/persistence/supabase_repo.py` `_ALLOWED_TABLES` | `30`, `44`, `45`, `52`, `55`, `70` | 6줄 삭제. `rendered_results`와 `inner_model_results`는 목록에 없습니다. `telemetry`(`:34`), `labor_calcs`(`:36`), `pos_connections`(`:58`)는 유지 | 실패하지 않습니다(허용 목록은 시험이 이름을 단언하지 않습니다). 하지만 존재하지 않는 표를 허용하는 목록이 남습니다 |
| `test/integration/test_mcp_sandbox_audit_pg.py` | 3절 O8 참조 | 함수 1개 부분 수정, 1개 삭제, import 정리 | v1 함수를 호출하는 시험 2곳이 `UndefinedFunction`으로 실패합니다 |
| `test/integration/test_exe01_real_repo.py` | 파일 전체 | 삭제 (DB-1 묶음) | 4개 시험이 `UndefinedTable`로 실패합니다 |

`test/conftest.py:49` 위쪽 주석이나 `_DB_TABLES` 앞뒤 주석은 표 개수를 적지 않았으므로 고칠 숫자가 없습니다. `test/integration/test_db_isolation_covers_every_table.py`의 단언(`:78-90`, `:92-103`)은 정본 목록(`conftest.py`)을 양방향으로 카탈로그와 비교하므로 파일 자체를 고칠 필요가 없습니다.

### 6.2 보안 시험이 이 객체를 단언하는지

- 보안 마커가 붙은 시험(`test/security/` 전체와 `@pytest.mark.security` 함수) 중 이 명세의 객체 이름을 단언하는 것은 없습니다. `git grep -nw`로 `test/security`에서 표 8개와 함수 9개, 트리거 1개의 이름을 검색한 결과, 실제 DB 객체를 가리키는 곳은 `test_mcp_sandbox_production_boundary.py:73-77`(0045 문자열 검사)뿐입니다. 나머지 히트는 `messages`와 `sessions`라는 일반 단어(LLM 메시지 배열, 인자 이름)입니다.
- 이 명세가 시험 함수 5개를 지우고 시험 1개를 부분 수정하지만, 모두 보안 마커가 없는 통합 시험입니다(`test_exe01_real_repo.py`와 `test_mcp_sandbox_audit_pg.py`는 `pytestmark = pytest.mark.integration`이고, 같은 파일의 보안 마커 함수는 `:163` 1개뿐이며 v1을 부르지 않습니다). 따라서 `test/harness/test_security_gate_scope.py`의 `_BASELINE_FILE_COUNT=214`, `_BASELINE_TEST_COUNT=846`은 DB 묶음에서 줄어들지 않습니다. 다른 명세가 보안 마커 시험을 지울 때 합산해서 판단합니다.
- 다음 센서는 이 객체 이름이나 migration 번호를 단언하지 않아 고칠 것이 없습니다: `test_declared_surface_has_a_runtime_path.py`(use case 이름만 등재, 표 이름은 문장 속에 없음), `test_donor_reachability.py`, `test_legacy_inventory.py`(`supabase_repo.py`를 파일 단위로만 'remove' 등재), `test_contract_enum_label_parity.py`(0015 본문을 읽지만 0015는 바뀌지 않습니다), `test_review_webhook_wiring.py`(유지하는 `review_connections`).

### 6.3 새 PG 시험 제안 (`test/integration/test_plan70_phase2_dropped_db_objects_pg.py`)

이 파일은 레포에 만들지 않았습니다. 6.1의 목록을 먼저 고친 상태에서 이 시험을 쓰면 RED 가 됩니다(표 8개가 아직 있으므로). 내용은 다음과 같습니다.

```python
pytestmark = pytest.mark.integration

_DROPPED_TABLES = (
    "messages", "sessions", "break_glass_grants", "tax_review_packages",
    "rendered_results", "sales_snapshots", "payment_obligations", "inner_model_results",
)
_DROPPED_FUNCTIONS = (
    "app.admit_sandbox_execution(uuid,uuid,uuid,text,text,text,text,text,jsonb,jsonb,jsonb,text,text,uuid,integer)",
    "app.heartbeat_sandbox_execution(uuid,uuid,text,uuid,integer)",
    "app.record_sandbox_teardown(uuid,uuid,text,uuid,text)",
    "app.finalize_sandbox_execution(uuid,uuid,text,uuid,text,text,jsonb,text,jsonb)",
    "app.recover_sandbox_execution(uuid,uuid,text,uuid)",
    "app.heartbeat_sandbox_execution_v2(uuid,uuid,text,uuid,integer,integer)",
    "app.claim_inner_model_result(uuid,uuid,text,text,text,jsonb,jsonb,text,bigint)",
    "app.complete_inner_model_result(uuid,uuid,text,text,text,jsonb,jsonb,text,bigint,jsonb,text)",
    "public.enforce_inner_model_result_immutability()",
)
_KEPT_TABLES = (
    "pos_connections", "review_connections", "telemetry", "labor_calcs", "autonomy_state",
    "delegation_policy_revocations", "agent_soft_memories", "agent_soft_memory_events",
    "soft_memory_retention_health", "sandbox_executions", "sandbox_execution_attempts",
    "pos_webhook_events", "review_webhook_events",
)
_KEPT_FUNCTIONS = (
    "app.admit_sandbox_execution_v2(uuid,uuid,uuid,text,text,text,text,text,jsonb,jsonb,jsonb,text,text,uuid,integer)",
    "app.mark_sandbox_execute_submitted_v2(uuid,uuid,text,uuid,integer)",
    "app.record_sandbox_teardown_v2(uuid,uuid,text,uuid,integer,text)",
    "app.finalize_sandbox_execution_v2(uuid,uuid,text,uuid,integer,text,text,jsonb,text,jsonb)",
    "app.recover_sandbox_execution_v2(uuid,uuid,text,uuid,integer)",
)
# 각 항목: SELECT to_regclass('public.<표>') IS NULL  /  SELECT to_regprocedure('<시그니처>') IS NULL
# 단언: 지운 표와 함수는 NULL(없음), 남긴 표와 함수는 NOT NULL(있음)
```

추가로 가드 시험을 넣을 수 있습니다. `test_consent_upgrade_consumers_pg.py:55-79`의 방식(별도 DB 를 만들어 `< 0177` 파일까지 적용하고, 표에 행을 1개 넣은 뒤 `0177` 본문을 실행)으로 `psycopg.errors.ObjectNotInPrerequisiteState`(`55000`)를 기대합니다. 이 시험은 `CREATE DATABASE` 권한이 필요하므로 로컬 전용입니다.

### 6.4 사람이 실행할 읽기 전용 확인 질의 (실행하지 않았음)

superuser 또는 `BYPASSRLS` 역할로 실행해야 합니다. 그렇지 않으면 `FORCE ROW LEVEL SECURITY` 때문에 모두 0으로 보입니다.

```sql
SELECT rolname, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user;
SELECT 'messages' AS tbl, count(*) FROM public.messages
UNION ALL SELECT 'sessions', count(*) FROM public.sessions
UNION ALL SELECT 'break_glass_grants', count(*) FROM public.break_glass_grants
UNION ALL SELECT 'tax_review_packages', count(*) FROM public.tax_review_packages
UNION ALL SELECT 'rendered_results', count(*) FROM public.rendered_results
UNION ALL SELECT 'sales_snapshots', count(*) FROM public.sales_snapshots
UNION ALL SELECT 'payment_obligations', count(*) FROM public.payment_obligations
UNION ALL SELECT 'inner_model_results', count(*) FROM public.inner_model_results;
-- 지울 함수에 걸린 권한과 존재 확인
SELECT p.oid::regprocedure FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
 WHERE n.nspname = 'app' AND p.proname ~ '^(admit|heartbeat|record|finalize|recover)_sandbox_|_inner_model_result$';
```

## 7. 확신이 낮은 항목과 사용자 확인이 필요한 항목

| 항목 | 확신 | 이유와 필요한 확인 |
|---|---|---|
| `pos_connections`, `review_connections`, `telemetry`를 삭제 범위에서 뺀 판정 | 높음(코드 증거), 단 사용자 승인 범위와 어긋남 | 사용자는 등급 1~3 제거를 승인했고 이 3개 표는 인벤토리 §4.6 행에 들어 있습니다. 하지만 지우면 운영 route 와 거버넌스 manifest 가 깨집니다. 사용자가 3개 표를 지우라고 확정하면 O11의 선행 작업(웹훅 route 2개, 이벤트 표 2개, 거버넌스 manifest 항목)을 별도 묶음으로 만들어야 합니다 |
| inner model replay(O10) 삭제 | 중간 | 호출처와 시험은 0건이고 사용자가 등급 3 제거를 승인했습니다. 그러나 `PLAN_45 §7`(`docs/plans/PLAN_45_donor_transplant.md:1092-1106`)의 초기 소견은 '비용 사고 직결, 유지가 합리적'이었습니다. 새 자율형 에이전트의 모델 호출에서 같은 장치가 필요한지는 PLAN_70 설계 문서에 언급이 없어 확인하지 못했습니다. 필요하다고 판단되면 O10을 이 migration 에서 빼도 나머지 그룹은 영향이 없습니다 |
| sandbox v1 함수(O8)와 `heartbeat_v2`(O9) 삭제 | 중간 | 앱은 `_v2`만 부르지만 v1 은 롤링 배포 호환 래퍼로 의도된 것입니다. 운영이 한 번도 부팅하지 않았다는 근거(`GCP_ENVIRONMENT_STATUS.md:33`, 인벤토리 §0.6)에 기댔습니다. 이전 리비전이 v1 을 부를 수 있다고 확인되면 `contracts/`로 옮기거나 삭제를 미뤄야 합니다 |
| 가드 `DO` 블록(`row_security = off` 사용) | 중간 | DB 에서 실행해 보지 못한 초안입니다. 소유자 롤이 `BYPASSRLS`가 없으면 migration 이 오류로 멈춥니다(오류가 맞는 동작입니다). Cloud SQL 의 migration 롤이 이 속성을 가지는지는 확인하지 못했습니다. 6.4의 첫 질의로 확인합니다 |
| `lock_timeout`과 잠금 대기 서술 | 낮음 | `DROP TABLE`이 FK 참조 대상 표(`tenants`, `stores`, `graph_runs`)에 강한 잠금을 요구한다는 서술은 PostgreSQL 동작에 대한 추정입니다. 로컬에서 `pg_locks`로 확인한 것이 아닙니다 |
| 0117 DO 블록이 `sessions`에 트리거를 실제로 만들었는지 | 중간 | 컬럼 조건 판정(`information_schema`)이라 DB 없이는 확정할 수 없습니다. `DROP TABLE`은 어느 쪽이든 문제없이 지웁니다 |
| `test_transient_terminal_retry_...`(`:210`)의 부분 수정 범위 | 중간 | v1 블록 앞뒤의 `UPDATE ... lease_expires_at` 과 `fenced` 단언이 이후 `store.admit(... lease_owner=second.lease_owner)` 동작에 영향을 주는지 시험을 돌려 보지 않고는 확정할 수 없습니다. 수정 뒤 이 파일 시험 전체를 돌려야 합니다 |
| `sales_snapshots`와 `payment_obligations`가 코드 쪽 명세와 같은 시점에 지워지는지 | 중간 | 두 표를 쓰는 use case 는 시험에서 인메모리 대역을 씁니다. 코드 쪽 명세가 `ingest_sales_from_source`와 `notify_payment_obligation.py`를 지우지 않기로 하면, 존재하지 않는 표를 가리키는 코드가 남습니다. 이 경우 두 표만 그룹에서 빼는 편이 안전합니다 |
| migration 번호 `0177` | 중간 | 보존 브랜치의 `0177_manager_round_head_runtime_repin.sql`과 번호가 겹칩니다. 이름이 달라 DB 충돌은 없고 정렬은 `manager_...`가 `plan70_...`보다 앞입니다. 혼동이 걱정되면 `0178`을 쓰고 `0177`을 비워 둡니다. 번호 연속성 센서는 찾지 못했습니다 |
| 이 목록이 완전한지(`git grep` 한계) | 중간 | 동적으로 조립한 표 이름(`FROM {table}`)은 `src/infrastructure/api/internal_operations.py:1482-1487` 등 확인 가능한 자리를 읽었고 이 명세의 이름은 없었습니다. 외부 BI, 수동 SQL, 레포 밖 배포 절차는 레포 검색으로 배제할 수 없습니다 |
| Supabase에서 Cloud SQL 로의 데이터 이전 스크립트 | 낮음 | `src/infrastructure/persistence/data_migration.py`는 원본과 대상 스키마가 이름과 컬럼 순서까지 같아야 합니다. 한쪽에만 0177이 적용되면 `assert_schemas_match`가 실패할 수 있습니다. 인벤토리 상 이 스크립트 자체가 처분 대상 후보이므로 순서만 유의합니다 |
