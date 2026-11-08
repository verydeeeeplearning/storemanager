> 2026-10-29 정리: 종료 고객과 폐쇄 환경의 식별정보를 제거했습니다. 아래 내용은 작성 당시의 기록입니다.

# PLAN_70 Phase 2 DB 객체 삭제 실행 기록 (p2-run-db)

상태: 완료. DB-0 확인, DB-2 커밋 `395fad3c`, DB-3 커밋 `a04550a4`

## DB-0 로컬 행 수 확인 (커밋 없음)

명령: `docker exec storeos-plan68-db-20261003 psql -U postgres -d storeos_dev -At -c "SET row_security = off; SELECT '<표>', count(*) FROM public.<표>;"` (읽기 전용). 접속 역할은 `postgres`(superuser, BYPASSRLS)입니다. hosted DB에는 접속하지 않았습니다.

| 표 | 로컬 dev DB 행 수 | 이번 삭제 대상 |
|---|---|---|
| messages | 0 | 예 |
| sessions | 0 | 예 |
| break_glass_grants | 0 | 예 |
| tax_review_packages | 0 | 예 |
| sales_snapshots | 0 | 예 |
| payment_obligations | 0 | 예 |
| rendered_results (참고) | 0 | 아니오(O5 유지) |
| inner_model_results (참고) | 0 | 아니오(O10 유지) |

참고 두 줄은 삭제 대상이 아니지만 같은 질의 형식으로 읽기만 했습니다. 다른 DB(`storeos_k05` 등)는 시험이 매번 다시 만들므로 세지 않았습니다.

### 참조 재확인 (`git grep -nw`, `src` `scripts` `test`, migrations 제외)

| 표 | 남은 참조 | 판정 |
|---|---|---|
| messages | `supabase_repo.py:45` 허용 목록, `test/conftest.py:326` 격리 목록. 나머지 히트는 모두 LLM 대화 배열 키(`raw_payload["messages"]`, `state["messages"]` 등)이며 SQL 용례(`FROM INTO JOIN TABLE REFERENCES TRUNCATE UPDATE` 뒤)는 0건 | 삭제 |
| sessions | `supabase_repo.py:44`, `test/conftest.py:325`. 나머지는 `operation_sessions`, `/v1/operations/sessions` 경로, JSON 키. SQL 용례 0건 | 삭제 |
| break_glass_grants | `supabase_repo.py:55`, `test/conftest.py:279`, `test_phase2_platform_schema.py:18` | 삭제 |
| tax_review_packages | `supabase_repo.py:70`, `test/conftest.py:287`, `test_phase2_platform_schema.py:36` | 삭제 |
| sales_snapshots | `supabase_repo.py:30`, `test/conftest.py:293`, `test_phase2_platform_schema.py:23` | 삭제 |
| payment_obligations | `supabase_repo.py:52`, `test/conftest.py:310` | 삭제 |
| sandbox v1 함수 5개 | `test/integration/test_mcp_sandbox_audit_pg.py:314,566,588,598`(호출), `test/security/test_mcp_sandbox_production_boundary.py:73-77`(0045 파일 본문 문자열 검사) | 삭제. 0045 파일은 바뀌지 않으므로 보안 센서는 그대로 통과 |

운영 코드가 이 표를 읽거나 쓰는 곳은 없습니다(C2 `ingest_sales_from_source` 삭제, C8a `issue_break_glass`·`prepare_tax_review_package` 삭제, C9 `notify_payment_obligation` 삭제로 모두 사라졌습니다). `.github`, `web`, `e2e`, `.env.example`에서도 4개 표 이름이 나오지 않았습니다. 유지로 바뀐 항목은 없습니다.

### 사람이 할 일 (hosted DB)

- hosted DB에 0177을 적용하기 전에 superuser 또는 `BYPASSRLS` 역할로 위 6개 표의 행 수를 확인해야 합니다. 질의는 명세 `p2-manifest-db.md` 6.4절을 쓰되 `rendered_results`, `inner_model_results` 줄은 뺍니다. `FORCE ROW LEVEL SECURITY` 때문에 일반 역할은 0으로 보입니다.
- migration 가드(`row_security = off`)가 migration 역할에서 동작하는지(역할이 `BYPASSRLS` 또는 superuser인지) 확인해야 합니다. Cloud SQL의 migration 역할 속성은 이 작업에서 확인하지 못했습니다.
- sandbox v1 함수 5개를 호출하는 이전 리비전이 서비스 중이 아닌지 확인해야 합니다. 운영 환경이 한 번도 부팅하지 않았다는 근거(`GCP_ENVIRONMENT_STATUS.md`)에 기댄 판단입니다.
- 적용 전 `pg_dump --schema-only` 보관을 권고합니다. hosted DB 적용은 PLAN_70 범위 밖이며 별도 승인 대상입니다.

## DB-2 DROP migration과 시험 (커밋 1개)

- 커밋: `395fad3c` (6개 파일, 277 추가 184 삭제)
- 추가한 파일: `src/infrastructure/persistence/migrations/0177_plan70_drop_unused_db_objects.sql`, `test/integration/test_plan70_phase2_dropped_db_objects_pg.py`
- 0177의 내용: 행 수 가드(`row_security = off`, 표 6개, 행이 있으면 `55000`), 함수 5개 DROP, 표 6개 DROP(`messages` 먼저). `CASCADE`와 `IF EXISTS`는 쓰지 않았습니다. 명세 초안에서 남기는 객체(`rendered_results`, `inner_model_results`와 그 함수 3개와 트리거, `heartbeat_sandbox_execution_v2`)를 뺐습니다. 트리거 DROP 문장은 초안의 inner model 트리거 하나뿐이었으므로 이번 파일에는 트리거 DROP이 없습니다(`sessions`에 붙은 0117 트리거 2개는 표와 함께 사라집니다).
- 고친 fixture와 허용 목록: `test/conftest.py` `_DB_TABLES`에서 6줄(`break_glass_grants`, `tax_review_packages`, `sales_snapshots`, `payment_obligations`, `sessions`, `messages`), `test_phase2_platform_schema.py` `_PHASE2_TABLES`에서 3줄, `supabase_repo.py` `_ALLOWED_TABLES`에서 6줄. `rendered_results`(`conftest.py:313`)와 `inner_model_results`(`conftest.py:215`)는 남겼습니다.
- `test_mcp_sandbox_audit_pg.py`: `test_transient_terminal_retry_has_one_generation_owner_and_exact_success_replay`에서 v1 호출 블록과 `authority` 조회, `old_owner`, `fenced` 단언을 지웠습니다. `lease_expires_at` 과거화 UPDATE는 남기고, 만료된 lease를 같은 owner가 다시 admit해도 세대가 2로 유지되는 단언(`second.attempt_generation == 2`) 1개를 더했습니다. `test_rolling_old_function_terminal_is_audited_and_cannot_enter_v2_retry`(보안 표시 없음)는 통째로 지웠습니다. 미사용 import(`json`, `ObjectNotInPrerequisiteState`)를 정리했습니다. 이 파일의 보안 표시 시험(`test_sandbox_pg_admission_race_has_one_remote_effect_owner`)은 그대로입니다.
- 새 PG 시험 구성: 지운 표 6개는 없음(6건), 남긴 표 18개는 있음(18건, `rendered_results`, `inner_model_results`, `pos_connections`, `review_connections`, `telemetry`, `labor_calcs`, `autonomy_state`, `delegation_policy_revocations`, soft memory 표 3개, `sandbox_executions`, `sandbox_execution_attempts`, `pos_webhook_events`, `review_webhook_events`, `sales`, `operation_sessions`, `inquiry_messages`), v1 함수는 이름 기준으로 어떤 시그니처도 없음, `_v2` 함수 5개와 `heartbeat_sandbox_execution_v2`, inner model replay 함수 2개는 있고 `app` 역할이 실행 가능, inner model 트리거 함수와 트리거는 있음. 행 수 가드는 별도 DB를 만들지 않고 임시 표를 만든 트랜잭션 안에서 migration 파일의 DO 블록을 꺼내 실행한 뒤 되돌립니다(빈 표 통과 1건, 표마다 행 1개를 넣으면 `55000`으로 멈춤 6건, `FORCE RLS` 표를 `app` 역할이 세면 0이 나오지만 가드는 `InsufficientPrivilege`로 멈춤 1건).
- RED: 목록과 새 시험을 먼저 고친 상태에서 `test_db_isolation_covers_every_table.py`와 새 시험을 실행해 16 failed를 확인했습니다. 격리 센서는 '테스트 격리 목록에 없는 표: break_glass_grants, messages, payment_obligations, sales_snapshots, sessions, tax_review_packages'로 실패했습니다. 이어서 migration을 추가해 통과시켰습니다.
- 가드 시험이 비어 있지 않은지 변이 확인: 임시로 migration의 `set_config('row_security','off',true)` 줄을 지우고 RLS 시험을 실행하자 `DID NOT RAISE InsufficientPrivilege`로 실패했고, 파일을 되돌린 뒤 통과를 확인했습니다.
- 재확인 결과 유지로 바뀐 항목은 없습니다.

## 확인 (시험 명령 실행 결과)

모든 명령은 `PYTHONUTF8=1`과 공통 지침의 PG DSN(로컬 55468 `storeos_k05`)으로 한 번에 한 프로세스만 실행했습니다.

| 단계 | 명령 | 결과 |
|---|---|---|
| RED | `pytest test_db_isolation_covers_every_table.py test_plan70_phase2_dropped_db_objects_pg.py` (목록과 새 시험만 먼저 고친 상태) | 16 failed (격리 센서 2, 새 시험 14) |
| GREEN | `pytest test_db_isolation_covers_every_table.py test_plan70_phase2_dropped_db_objects_pg.py test_phase2_platform_schema.py test_mcp_sandbox_audit_pg.py test_sandbox_outbox_dispatch_pg.py` | 53 passed |
| migration을 읽는 센서와 재생 시험 | `test_storeos_migrations`, `test_postgres_regex_limits`, `test_no_blocking_uniqueness`, `test_notification_source_of_truth`, `test_null_store_membership_exemptions`, `test_numeric_readings_have_nowhere_to_land`, `test_consent_upgrade_consumers_pg`, `test_supabase_to_cloudsql_migration` | 52 passed |
| 보안 센서 | `test_mcp_sandbox_production_boundary`, `test_security_gate_scope` | 8 passed, 1 failed. 실패는 `test_the_baseline_has_not_drifted_far_behind_reality`(실측 956건 대 기준 846건)로 기준선 실패입니다. 이 묶음은 보안 표시 시험을 지우지 않았고 기준선 상수도 고치지 않았습니다 |
| 저장소 어댑터를 쓰는 시험 | `test_legacy_inventory`, `test_capability_tables`, `test_labor_rate_schema`, `test_manual_capture`, `test_manual_check_judgment_pg`, `test_mon03_real_repo`, `test_peo01_real_repo`, `test_peo02_persistence`, `test_repo_jsonb`, `test_rls_isolation`, `test/security/test_cross_tenant`, `test_lab01_persistence`, `test_exe01_real_repo`(유지한 `rendered_results` 확인) | 75 passed, 2 skipped |
| 실제 적용기 | `scripts/db/migrate_storeos.py`의 `apply_migrations`를 임시 로컬 DB 2개에 적용(스크립트 `work-db/apply_check.py`, 확인 뒤 DB 삭제) | 빈 표에서는 0177만 적용되고 재실행하면 건너뜀(177개 기록). `sessions`에 행 1개가 있으면 `refusing to drop public.sessions: 1 row(s) present`로 멈추고 장부에 0177이 기록되지 않으며 표와 v1 함수가 그대로 남음 |
| 정적 검사 | `uv run ruff check`, `ruff format --check`(바꾼 py 5개), `uv run mypy` | 통과, 697 source files 이슈 없음 |
| 보조 | `test_review_package.py`(`LAB01_REVIEW_PATHS`에 0013이 있으나 0013은 바뀌지 않음), `test_testing_md_paths_exist.py` | 8 passed |
| 종합 | `pytest test/harness` (두 커밋 뒤) | 713 passed, 2 skipped, 3 failed. 3건은 `test_env_key_parity`, `test_security_gate_scope` 기준선 표류, `test_tracked_binary_assets_stay_bounded`로 모두 기준선 실패입니다 |

전체 스위트(`pnpm run verify`, `verify:full`, `pytest test` 전체)는 공통 지침대로 실행하지 않았습니다.

## DB-3 문서 (커밋 1개)

- 커밋: `a04550a4` (3개 파일, 5 추가 3 삭제). 문서는 작업 트리가 CRLF라서 바이트 단위로 줄바꿈을 보존하는 스크립트로 고쳤습니다(PLAN_36은 원래 CRLF와 LF가 섞여 있고 고친 줄만 바뀌었습니다).
- 고친 문서
  - `docs/specs/내가게매니저_제품SPEC_v1.0.md` §7.1: `sessions, messages 등도 동일 패턴` 목록 뒤에 '2026-10-07 PLAN_70 개정' 문단을 추가했습니다(P2-Q5). 삭제한 표 6개와 정의가 남은 migration 번호(0001, 0013, 0014, 0015)를 적었습니다. 원문은 지우지 않았습니다.
  - `docs/plans/PLAN_36_cap_LAB-01.md:88`: `payment_obligations 테이블/outbox는 후속 배선` 줄 끝에 DROP 사실과 복원 위치(0013)를 덧붙였습니다.
  - `docs/operations/REMAINING_WORK_20260906.md`: impl-unwired-1(630행)의 PLAN_70 표기에 `sales_snapshots` DROP, impl-unwired-2(635행)의 PLAN_70 표기에 `payment_obligations` DROP을 덧붙였습니다.
- 명세 요약 표의 '고칠 문서' 중 고치지 않은 것과 이유
  - `TESTING.md:170`, `docs/plans/PLAN_44_agent_layer_removal.md:603,638`, `docs/plans/PLAN_45_donor_transplant.md:1092-1106`: inner model replay를 설명하는 줄입니다. 사용자 결정 P2-Q8로 그 객체를 남겼으므로 사실이 바뀌지 않았습니다.
  - `TESTING.md:503`, `docs/plans/PLAN_03_cap_EXE-01.md:170`, `docs/plans/PLAN_00_index.md:88`: `rendered_results`와 `test_exe01_real_repo.py`를 설명하는 줄입니다. O5를 남겼고 `test_exe01_real_repo.py`도 그대로 통과하므로 고치지 않았습니다.
  - `docs/audits`, `docs/reviews`, `docs/research`, `docs/release/plan68/evidence`는 과거 기록이라 고치지 않았습니다.

## 명세와 달랐던 점

- 지운 범위를 사용자 결정대로 좁혔습니다. 명세 초안의 `rendered_results`, `inner_model_results`와 그 함수 3개와 트리거, `heartbeat_sandbox_execution_v2`는 migration에서 뺐습니다. 그래서 초안의 `DROP TRIGGER` 문장이 없어졌고 가드의 표 목록은 8개에서 6개가 됐습니다.
- 명세 6.1의 `conftest.py` 8줄은 6줄만 지웠습니다(`inner_model_results`, `rendered_results` 줄 유지). `supabase_repo.py` 허용 목록은 명세대로 6줄입니다.
- 명세 6.3의 새 PG 시험은 남긴 객체 목록을 `rendered_results`, `inner_model_results`, inner model 함수와 트리거, `heartbeat_sandbox_execution_v2`까지 넓혔습니다. 가드 시험은 별도 DB(`CREATE DATABASE`) 대신 임시 표를 만든 트랜잭션을 되돌리는 방식으로 써서 일반 시험 권한으로 돕니다.
- `test_transient_terminal_retry_...`의 `lease_expires_at` 과거화 UPDATE는 명세의 불확실 항목(7절)이었습니다. 지우지 않고 남겨도 같은 owner의 재admit이 세대 2를 유지하는 것을 확인했습니다(시험 통과).

## 남은 문제와 사람이 할 일

1. hosted DB 적용 전 행 수 확인(위 DB-0 절의 '사람이 할 일' 4건)은 아직 하지 않았습니다. 0177은 가드가 있어 행이 있으면 멈추지만, 가드가 migration 역할(`BYPASSRLS`)에서 동작하는지는 hosted에서 확인하지 못했습니다.
2. migration 번호: 보존 브랜치 `backup/plan68-round-repin-wip-20261007`에 `0177_manager_round_head_runtime_repin.sql`이 있습니다. 이름이 달라 DB 충돌은 없지만 그 브랜치를 합치면 같은 번호의 파일 2개가 생깁니다. 정렬 순서는 `manager_...`가 `plan70_...`보다 앞입니다. 합치기로 하면 번호를 정리해야 합니다.
3. `test/security/test_mcp_sandbox_production_boundary.py:73-77`은 0045 파일 본문에서 v1 함수 이름을 문자열로 검사합니다. 0045는 바뀌지 않아 통과하지만, v1이 이제 DB에 없다는 사실은 새 PG 시험 `test_sandbox_v1_wrappers_are_gone_under_every_signature`가 지킵니다.
4. 보안 기준선 상수(`test_security_gate_scope.py`)는 고치지 않았습니다. 이 묶음은 보안 표시 시험을 지우지 않았습니다.
5. 롤백은 새 migration으로 `0001:192-211`, `0013:11-31`, `0014:9-30`, `0015:85-93,268-277`, `0040`, `0045:619-785` 정의를 복사해야 합니다. 행은 되살릴 수 없습니다.
