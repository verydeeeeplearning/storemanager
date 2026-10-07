# 앱이 읽지도 쓰지도 않는 DB 객체 조사 (dc-e-database)

조사일은 2026-10-07이다. 대상은 `src/infrastructure/persistence/migrations/0001~0177`이며, 미추적 파일 `0177_manager_round_head_runtime_repin.sql`을 포함했다. 정적 읽기만 했고 DB 연결, 시험 실행, 서버 기동, git 쓰기, 레포 파일 수정은 하지 않았다. 이 보고서 파일과 임시 분석 스크립트(스크래치패드 `work/`)만 썼다.

분류 약어는 다음과 같다. LIVE는 앱이 읽고 쓴다는 뜻이다. WRITE_ONLY는 쓰기만 있고 읽는 곳이 없다는 뜻이다. READ_ONLY_EMPTY는 읽기만 있고 쓰는 곳이 없어 항상 빈 표라는 뜻이다. TEST_ONLY는 시험에서만 쓰거나, 운영 코드에서 도달하지 못하는 모듈에서만 쓰는 경우이다. NONE은 참조가 전혀 없다는 뜻이다. SCRIPT_ONLY는 `scripts/`의 시연용 seed에서만 쓰는 경우이다. REDESIGN(표에서는 R)은 migration 0139~0177의 `agent_*`, `manager_*` 객체이며 표시만 하고 삭제 판단은 하지 않았다. 확신은 '확실'(근거 줄을 직접 열어 확인함)과 '추정'(정적 분석으로 부재만 확인했고 외부 입력이나 운영 상태에 따라 달라질 수 있음)으로 구분했다.

## 1. 요약

### 1.1 객체 수

migration 177개를 문장 단위로 해석했다. `DROP TABLE`, `DROP VIEW`, `DROP FUNCTION`, `DROP SCHEMA`, `DROP TYPE`, `DROP SEQUENCE`, `RENAME`은 177개 파일 전체에 한 건도 없다. `DROP TRIGGER`는 정적 15건과 DO 블록 안의 동적 2건(`0117_governance_lifecycle.sql:355,395`)이 있고, 모두 같은 이름으로 다시 만들어진다(예: `0140_manager_intent_pipeline.sql:388`). 따라서 생성된 객체는 모두 살아 있다. 함수 정의는 290회(`CREATE OR REPLACE` 260회와 `CREATE` 30회)이고, 이름과 인자 수가 같은 재정의뿐이며 과적재(overload)나 시그니처 변경은 없다. 그래서 마지막 정의 243개만 살아 있다.

| 구분 | 살아 있는 수 | LIVE | WRITE_ONLY | READ_ONLY_EMPTY | TEST_ONLY | NONE | SCRIPT_ONLY |
|---|---|---|---|---|---|---|---|
| 테이블 | 262 | 237 | 8 | 8 | 3 | 6 | 0 |
| 뷰(`current_consent_records`) | 1 | 1 | 0 | 0 | 0 | 0 | 0 |
| 테이블+뷰 | 263 | 238 | 8 | 8 | 3 | 6 | 0 |
| SQL 함수(마지막 정의 기준) | 243 | 222 | 해당 없음 | 해당 없음 | 3 | 17 | 1 |
| 트리거 바인딩(정의 245개) | 339 | 324 | 해당 없음 | 해당 없음 | 해당 없음 | 14(발화 불가) | 1 |

트리거 정의 245개는 정적 `CREATE TRIGGER` 232개와 DO 블록 13개(`EXECUTE format('CREATE TRIGGER ...')`)이다. DO 블록 13개가 테이블 107곳에 붙어 바인딩은 모두 339개이다. `0117_governance_lifecycle.sql`의 DO 블록 2개(바인딩 54개)는 컬럼 존재 조건이 붙어 있어 실제 생성 수는 이보다 적을 수 있다(추정).

REDESIGN 범위(0139~0177의 `agent_*`, `manager_*`)는 테이블 47개, 함수 95개, 이 테이블에 붙은 트리거 바인딩 79개이다. 테이블은 LIVE 44, WRITE_ONLY 2(`manager_reassign_audit`, `agent_accepted_intent_family_provenance`), READ_ONLY_EMPTY 1(`manager_decision_signing_keys`, scripts 전용 seed)이다. 함수는 94개가 LIVE이고 1개(`fence_manager_decision_key_change`)가 SCRIPT_ONLY이다. 트리거는 78개가 발화 가능하고 1개가 SCRIPT_ONLY이다.

### 1.2 핵심 발견

1. **soft memory 하위체계 전체가 앱에서 끊겨 있으나 DB 객체는 남아 있다.** 테이블 3개(`agent_soft_memories`, `agent_soft_memory_events`, `soft_memory_retention_health`)를 읽는 코드가 없고, 함수 10개가 호출처 0건이다. PLAN_44가 Python 쪽을 지웠고(`src/infrastructure/composition/runtime.py:4179-4186` 주석, `docs/plans/PLAN_44_agent_layer_removal.md:594-646`) DB는 '보존 확정'으로 남겼다. 다만 트리거 3개(`initialize_soft_memory_retention_health`, `restrict_soft_memory_approval`, `restrict_soft_memory_consent_update`)는 공용 표(`tenants`, `approval_requests`, `consent_records`)에 걸려 지금도 발화한다.
2. **inner model replay(0047)가 호출처 0건이다.** 테이블 `inner_model_results`와 함수 3개가 NONE이다. PLAN_44:603, 638이 같은 결정(보존)을 기록한다.
3. **sandbox v1 함수 5개와 `heartbeat_sandbox_execution_v2`가 운영 호출처 0건이다.** 앱은 `_v2` 5개(`admit`, `mark_sandbox_execute_submitted`, `record_sandbox_teardown`, `finalize`, `recover`)만 호출한다(`src/infrastructure/sandbox/remote.py:188,263,331,344,363`). v1 중 3개는 시험만 호출하고(TEST_ONLY), `heartbeat` 계열 2개와 `recover` v1은 호출처가 전혀 없다.
4. **`autonomy_state`는 쓰기만 있고 읽는 코드가 없다.** 승급 승인이 이 표에 레벨을 쓰지만(`src/infrastructure/api/eval_promotion.py:1680,1732`), 판정에 쓰이는 자율도는 정책 스냅샷에서 오며(`src/infrastructure/composition/parts.py:3022-3032`, `src/infrastructure/composition/runtime.py:2470`) 이 표를 읽지 않는다. 기능 결함 가능성이 있어 단순 삭제 후보로 보면 안 된다.
5. **시험 전용 또는 도달 불가 모듈 전용 테이블 3개**는 `rendered_results`, `payment_obligations`, `sales_snapshots`이다. 접근이 진입점에서 import로 닿지 않는 모듈(`rendered_result_store.py`, `notify_payment_obligation.py`, `ingest_sales.py`)에만 있다.
6. **초기 scaffolding 테이블 4개가 어디에서도 쓰이지 않는다**: `sessions`, `messages`, `break_glass_grants`, `tax_review_packages`. `PostgresStateRepository` 허용 목록(`src/infrastructure/persistence/supabase_repo.py:44,45,55,70`)에만 이름이 있다.
7. **읽기만 있고 쓰는 코드가 없는 테이블 8개**는 두 부류이다. 앱 밖 입력이 설계에 들어 있는 부류(`incident_runbook_versions`, `delegation_policy_revocations`, `manager_decision_signing_keys`)와 생성 경로가 아직 없는 부류(`pos_connections`, `review_connections`, `labor_calcs`, `telemetry`)이다. 나머지 하나는 소프트 메모리 잔여물(`agent_soft_memories`)이다. 앞의 두 부류는 삭제 후보라기보다 미완 기능이거나 설계상 앱 밖 입력이다.

### 1.3 방법과 한계

- 테이블·뷰 참조는 세 방법으로 찾았다. (가) `src/`, `scripts/`의 Python 파일을 AST로 해석해 docstring과 주석을 제외한 문자열 상수에서 `FROM/JOIN/INSERT INTO/UPDATE/DELETE FROM/COPY` 패턴을 찾았다. 인접 문자열 연결(`"INSERT INTO " "x"`)도 합쳐서 본다. (나) `PostgresStateRepository`의 `repo.query("<테이블>")`, `repo.insert("<테이블>")` 호출을 AST로 따로 수집했다(허용 목록 `src/infrastructure/persistence/supabase_repo.py:19-73`, 51개 이름). (다) 변수로 테이블명을 받는 동적 SQL(`FROM {table}`, `sql.Identifier`)은 문자열 상수가 테이블명과 정확히 같은 위치를 수작업으로 확인했다(예: `src/infrastructure/api/internal_operations.py:1482-1487`, `src/infrastructure/governance/store.py`의 목록).
- SQL 함수는 마지막 정의 본문만 분석했다. 본문의 `FROM/JOIN/INSERT/UPDATE/DELETE`로 읽기·쓰기 표를 추출했고, 함수가 다른 함수를 부르는 관계, 트리거, RLS 정책, DO 블록 안의 정책, CHECK·기본값에서의 호출을 모두 참조로 셌다. 도달성은 앱 진입점에서 출발해 고정점 계산으로 구했다. 즉, 호출처가 죽은 함수 하나뿐이면 그 함수도 죽은 것으로 본다. 표가 쓰이지 않으면 그 표의 트리거 함수도 발화하지 않는다고 본다.
- 모듈 도달성은 진입점(`api/main.py`, `worker_main.py`, `sandbox_control_main.py`, `ops_relay_main.py`, `deploy/` 설정이 가리키는 모듈, `scripts/**`)에서 import를 따라 계산했다. 도달하지 못하는 `src/` 모듈은 76개이다. 그 모듈에서만 나온 접근은 TEST_ONLY로 분류했다.
- `test/`, `e2e/`의 접근은 분류에서 뺐고, 시험이 어떤 객체를 쓰는지는 따로 적었다. `web/`(Next.js)는 `.from()`, `.rpc()` 형태의 직접 DB 호출이 0건이고 인증 용도로만 supabase 클라이언트를 쓴다.
- 보이지 않는 것은 운영자가 수동으로 입력하는 SQL, 외부 BI 도구, 레포 밖 배포 절차, 운영 DB의 실제 행 수이다. 따라서 '읽기 전용 빈 표'는 코드 기준이며 운영 DB에는 행이 있을 수 있다(추정). 동적으로 이름을 조립하는 접근은 위 (다) 방법으로 보완했으나 누락 가능성이 남는다(추정).
- migration 디렉터리 밖 SQL이 있다. `src/infrastructure/persistence/contracts/0048_*`, `0087_*`(별도 contract 단계)는 함수 `enforce_runtime_executable_digest_columns`, `enforce_deep_agent_executable_digest`, `enforce_deep_agent_executable_digest_update`와 트리거 6개를 추가로 만든다. 모두 LIVE 표(`model_versions`, `promotion_proposals`, `automation_registry`, `deep_agent_jobs` 등)에 붙으므로 살아 있다고 보며(추정), 위 수치에는 넣지 않았다. `kp_migrations/`(별도 지식 DB)는 표 2개(`okf_embeddings`, `okf_source_audit`)만 만들고 둘 다 앱이 읽고 쓴다.

## 2. 테이블·뷰 표

### 2.1 LIVE가 아닌 객체 (25개)

경로는 레포 루트 기준이다. '읽기 없음'은 `src/`, `scripts/` 문자열, SQL 함수 본문, 정책에서 모두 0건이라는 뜻이다. 의존 객체 열에는 이 객체를 참조하는 FK, 트리거, 정책, 시험 정리 목록(`test/conftest.py`)을 적었다.

| 이름 | 생성 migration | 읽기 `파일:줄` | 쓰기 `파일:줄` | 분류 | 의존 객체 | 확신 |
|---|---|---|---|---|---|---|
| autonomy_state | 0001:83 | 읽기 없음. 시험만 `test/integration/test_eval_promotion_api_pg.py:1260,1353,1558,1922` | `src/infrastructure/api/eval_promotion.py:1680,1732`(승급 승인 때 UPSERT) | WRITE_ONLY | 이 표를 참조하는 FK 없음. 트리거 없음. 정책 `0002_rls.sql:28` DO 루프. 허용 목록 `supabase_repo.py:33`. `test/conftest.py:315` | 확실 |
| soft_memory_retention_health | 0046:8 | 읽기 없음. 읽는 함수 `soft_memory_retention_ready`(0046:168)는 호출처 0건 | 트리거 `initialize_soft_memory_retention_health`(0046:70, `tenants` AFTER INSERT)가 테넌트 생성마다 한 행을 넣는다. 0046:78-80이 기존 테넌트에도 일괄 삽입한다. 함수 `record_soft_memory_retention_success`(0046:82), `_failure`(0046:125)도 쓰지만 호출처 0건 | WRITE_ONLY(트리거 경유) | FK→tenants. 정책 `0046:50`. `test/conftest.py:213` | 확실 |
| customer_case_quarantine_refs | 0055:155 | 읽기 없음. app 롤의 SELECT를 의도적으로 회수했다(`0055:332`). 시험은 관리자 연결로 읽는다(`test/integration/test_customer_case_api_pg.py:211`) | `src/infrastructure/persistence/customer_case_repository.py:283` | WRITE_ONLY(설계상) | FK→customer_case_interactions, tenants. 동적 트리거 `customer_case_evidence_append_only`(0055:291). 정책 0055:308 DO 블록 | 확실 |
| review_webhook_events | 0095:40 | SELECT는 없다. 다만 `INSERT ... ON CONFLICT (tenant_id,platform,event_id) DO NOTHING RETURNING id`의 반환값으로 중복 이벤트를 판정한다(`src/infrastructure/api/review_webhooks.py:254-275`). 시험은 직접 읽는다(`test/integration/test_review_webhook_pg.py:138`) | `src/infrastructure/api/review_webhooks.py:257` | WRITE_ONLY(SELECT 기준), 실질은 멱등 장부 | FK→review_connections, tenants. 정책 0095:66 DO 블록. `test/conftest.py:260` | 확실(분류), 제거 불가(멱등 장부) |
| store_offboarding_events | 0117:115 | 읽기 없음. 시험만 `test/integration/test_governance_return_artifact_pg.py:239` | `src/infrastructure/governance/store.py:726`(`ON CONFLICT (tenant_id,idempotency_key) DO NOTHING`) | WRITE_ONLY(감사 이벤트 로그) | FK→store_offboarding_requests, stores, tenants. 트리거 `store_offboarding_events_append_only`(0117:319). 정책 0117:429 DO 블록. app 롤 SELECT, INSERT 부여(0117:452). `test/conftest.py:274` | 확실 |
| inventory_items | 0015:245 | 퇴점 반출·삭제 목록의 count뿐이다: `src/infrastructure/governance/store.py:196,295,1108`, `src/infrastructure/governance/return_artifact.py:74`. 업무 읽기 없음(`scripts/e2e/live_e2e_probe.py:311`은 e2e 확인용) | `src/infrastructure/api/internal_operations.py:929`(UPSERT) | WRITE_ONLY(업무 기준) | FK→stores, tenants. 동적 트리거 2개(0117:334,371). 정책 0015:459 DO 블록. `test/conftest.py:285` | 추정(governance 읽기를 읽기로 세면 LIVE) |
| manager_reassign_audit (R) | 0155:51 | 읽기 없음. 시험만 `test/integration/test_manager_instruction_conflicts_pg.py:215,470,592` | SQL 함수 `record_manager_reassign_request`(0155:175), `prepare_manager_reassign_apply`(0155:243), `finish_manager_reassign_apply`(0155:273)가 쓴다. 호출처 `src/infrastructure/persistence/manager_instruction_conflict_repository.py:129-131` | WRITE_ONLY | FK→manager_reassign_heads. 트리거 `reassign_audit_append_only`(0155:100). 정책 0155:68 DO 블록. `test/conftest.py:53`. 쓰기 함수 3개가 이 표에 의존 | 확실 |
| agent_accepted_intent_family_provenance (R) | 0156:67 | 읽기 없음. app·writer 롤에 SELECT가 부여되고(0156:101) 정책 `accepted_family_receipt`(0156:96)이 있으나 조회 코드가 없다. 시험만 `test/integration/test_manager_intent_families_pg.py:265` | 트리거 함수 `finish_intent_family_terminal`(0156:418)이 쓴다. 이 함수는 트리거 `accepted_intent_family_terminal@agent_accepted_intent_snapshots`와 `dismissed_intent_family_terminal@agent_intent_dismissals`에서 발화한다 | WRITE_ONLY | FK→agent_accepted_intent_snapshots. 동적 트리거 `private_family_immutable`(0156:441). `test/conftest.py:56` | 확실 |
| telemetry | 0001:90 | 거버넌스 반출·삭제 목록뿐이다: `src/infrastructure/governance/store.py:261,350,1119`, `src/infrastructure/governance/return_artifact.py:133` | 쓰기 없음(src, scripts, SQL 함수 모두 0건) | READ_ONLY_EMPTY | FK→tenants. 동적 트리거 2개는 쓰기가 없어 발화하지 않는다. 정책 0002:28, 0015:486, 0120:79 DO 블록. 도메인 목록 `src/domain/services/governance.py:47,73`. 허용 목록 `supabase_repo.py:34`. `test/conftest.py:292` | 확실 |
| labor_calcs | 0001:111 | `src/infrastructure/runtime/tool_execution.py:511`, `src/infrastructure/kernel/capability_sensors.py:164`(lab01 센서) | 쓰기 없음. `run_payroll`은 `payslips`에 쓴다(`src/application/use_cases/run_payroll.py:142`) | READ_ONLY_EMPTY | FK→stores, tenants. 동적 트리거 2개 발화 불가. 허용 목록 `supabase_repo.py:36`. `test/conftest.py:317` | 확실 |
| pos_connections | 0015:120 | `src/infrastructure/api/pos_webhooks.py:554,617`, `src/infrastructure/api/manager.py:1672`, 거버넌스 `store.py:243,335,1116`, `return_artifact.py:121` | 쓰기 없음. 시험만 `test/integration/test_pos_webhook_api_pg.py:63`, `test/integration/test_manager_case_api_pg.py:80`. 레포 문서도 같은 결론이다: `docs/operations/REMAINING_WORK_20260906.md:1029`('만드는 제품 경로가 0건', DBA 수동 INSERT 전제) | READ_ONLY_EMPTY | 이 표를 참조하는 FK: pos_webhook_events. 동적 트리거 2개 발화 불가. 정책 0015:459 DO 블록. `test/conftest.py:256` | 확실(코드), 추정(운영 DB) |
| review_connections | 0095:16 | `src/infrastructure/api/review_webhooks.py:208` | 쓰기 없음. 시험만 `test/integration/test_review_webhook_pg.py:61,263` | READ_ONLY_EMPTY | 이 표를 참조하는 FK: review_webhook_events. 정책 0095:66 DO 블록. `test/conftest.py:261` | 확실(코드), 추정(운영 DB) |
| incident_runbook_versions | 0058:5 | `src/infrastructure/api/incidents.py:966`, `src/infrastructure/persistence/incident_repository.py:282,334` | 쓰기 없음. app 롤의 INSERT·UPDATE·DELETE를 회수했다(`0058:308`). 시험만 `test/security/test_incident_rbac_rls.py:63`. 감사 문서가 이 설계를 언급한다: `docs/audits/AUDIT_remaining_plan_20260817.md:239` | READ_ONLY_EMPTY(설계상 앱 밖 입력) | 이 표를 참조하는 FK: incidents. 동적 트리거 `incident_history_append_only`(0058:271)는 이 표에서 발화 불가. 정책 0058:286 DO 블록. `test/conftest.py:116` | 확실 |
| delegation_policy_revocations | 0064:65 | `src/infrastructure/outbox/aggregate_dispatch.py:352`, `src/infrastructure/persistence/delegation_policy_repository.py:255` | 쓰기 없음. app 롤에 SELECT만 부여(`0064:181-182`). 시험만 `test/integration/test_delegation_policy_pg.py:295`, `test/security/test_dispatch_revoked_membership.py:221` | READ_ONLY_EMPTY(설계상 앱 밖 입력, 추정) | FK→tenants. 트리거 `delegation_revocation_insert_cas`(0064:153, 함수 호출처 0건), `delegation_policy_revocations_append_only`(0064:159). 정책 0064:163 DO 블록. `test/conftest.py:201` | 확실(코드), 추정(설계 의도) |
| agent_soft_memories | 0031:7 | 읽는 쪽은 호출처 0건 함수들과, 발화하는 트리거 함수 `restrict_soft_memory_approval`(0041:407)뿐이다. 이 함수는 `target_kind='soft_memory'`일 때만 읽는데 그런 승인을 만드는 코드가 없다(`src/infrastructure/kernel/approval_expiry.py:77`은 오히려 제외한다) | 쓰기 없음. app 롤의 INSERT·UPDATE 회수(`0041:482-484`). 쓰는 함수 `insert_soft_memory_proposal`, `activate_soft_memory`, `tombstone_soft_memory`, `withdraw_soft_memory_consent`, `expire_soft_memories`는 호출처 0건 | READ_ONLY_EMPTY(하위체계 제거됨) | FK→자기 자신, approval_requests, consent_records, tenants, users. 이 표를 참조하는 FK: agent_soft_memory_events. 트리거 `restrict_soft_memory_update`(0031:132). 정책 `soft_memory_subject_read`. `test/conftest.py:212` | 확실 |
| manager_decision_signing_keys (R) | 0139:934 | SQL 함수 `require_manager_decision_proof`(0139:967)가 읽는다. `scripts/seed/seed_manager_demo.py:196,250` | `scripts/seed/seed_manager_demo.py:190`(시연 seed)만. `src/`에 쓰는 코드 0건. app 롤 ALL 회수(`0139:938`) | READ_ONLY_EMPTY(SCRIPT_ONLY) | FK→tenants. 트리거 `manager_decision_key_change_fence`(0139:950, 함수 `fence_manager_decision_key_change`). 시험 쓰기 `test/integration/test_manager_decisions_pg.py:114`. `test/conftest.py:85` | 추정(운영 키 입력 절차가 레포 밖일 수 있음) |
| rendered_results | 0009:5 | `src/infrastructure/persistence/rendered_result_store.py:74` | 같은 파일 `:61`. 이 모듈은 운영 코드에서 import되지 않고 `PostgresRenderedResultStore`는 시험에서만 생성된다(`test/integration/test_exe01_real_repo.py:69-73,147`). `evaluate_manual_check`를 부르는 곳이 `rendered_store` 인자를 넘기지 않는다 | TEST_ONLY | FK→tenants. 정책 0015:486 DO 블록. `test/conftest.py:313` | 확실 |
| payment_obligations | 0013:11 | `src/application/use_cases/notify_payment_obligation.py:105`(기본 인자 `completed_entity="payment_obligations"`) | 같은 파일 `:113`. 이 use case의 호출처는 시험뿐이고(`test/unit/application/test_notify_payment_obligation.py:54`), 하네스 시험이 '라우트 0개'로 등재한다(`test/harness/test_declared_surface_has_a_runtime_path.py:98`) | TEST_ONLY | FK→tenants. 정책 0015:486. 허용 목록 `supabase_repo.py:52`. `test/conftest.py:310` | 확실 |
| sales_snapshots | 0014:9 | 읽기 없음 | `src/application/use_cases/ingest_sales.py:100-101`. 이 use case는 운영 코드에서 import되지 않는다(시험 importer 5개) | TEST_ONLY | FK→stores, tenants. 정책 0015:486. 허용 목록 `supabase_repo.py:30`. `test/conftest.py:293`, `test/integration/test_phase2_platform_schema.py:23` | 확실 |
| sessions | 0001:192 | 없음(허용 목록 문자열만 `supabase_repo.py:44`) | 없음 | NONE | 이 표를 참조하는 FK: messages(0001:203). 동적 트리거 2개(0117) 발화 불가. 정책 0002:28, 0015:486. `test/conftest.py:325` | 확실 |
| messages | 0001:203 | 없음(허용 목록 문자열만 `supabase_repo.py:45`). 코드의 `"messages"`는 모두 LLM 대화 배열 키이다 | 없음 | NONE | FK→sessions, tenants. 정책 0002:28, 0015:486. `test/conftest.py:326` | 확실 |
| break_glass_grants | 0015:85 | 없음(허용 목록 문자열만 `supabase_repo.py:55`) | 없음 | NONE | FK→tenants. 정책 0015:459 DO 블록. `test/conftest.py:279`, `test/integration/test_phase2_platform_schema.py:18` | 확실 |
| tax_review_packages | 0015:268 | 없음(허용 목록 문자열만 `supabase_repo.py:70`) | 없음 | NONE | FK→tenants. 정책 0015:459 DO 블록. `test/conftest.py:287`, `test/integration/test_phase2_platform_schema.py:36` | 확실 |
| agent_soft_memory_events | 0031:65 | 없음 | 없음. app 롤 INSERT 회수(`0041:482`). 쓰는 함수 5개는 호출처 0건 | NONE | FK→agent_soft_memories, tenants, users. 트리거 `soft_memory_event_append_only`(0031:143). 정책 `soft_memory_event_subject_read`. `test/conftest.py:211` | 확실 |
| inner_model_results | 0047:5 | 없음 | 없음. app 롤 ALL 회수(`0047:252`). 쓰는 함수 `claim_inner_model_result`(0047:60), `complete_inner_model_result`(0047:146)는 호출처 0건 | NONE | FK→graph_runs. 트리거 `inner_model_result_first_completion`(0047:56). 정책 `tenant_isolation`. `test/conftest.py:215` | 확실 |

### 2.2 DROP을 검토할 때의 묶음과 의존 순서

migration 파일은 forward-only이므로 제거하려면 새 migration에서 DROP해야 한다. 판단은 하지 않고 의존 관계만 정리한다. 레포는 PLAN_44에서 소프트 메모리와 model replay를 '보존 확정(보류)'으로 기록했고(`docs/plans/PLAN_44_agent_layer_removal.md:624-646`), 재개 조건이 `docs/plans/PLAN_45_donor_transplant.md:1092-1093,1105-1106`에 있다. PLAN_44:641은 운영 DB 행 수가 미확인이라고 적는다. 따라서 아래 묶음은 운영 행 수 확인과 사람 승인이 선행되어야 한다.

| 묶음 | 포함 객체 | DROP 순서에서 먼저 처리할 의존 | 시험·코드 쪽 후속 수정 |
|---|---|---|---|
| A. soft memory | 테이블 `agent_soft_memory_events`, `agent_soft_memories`, `soft_memory_retention_health`. 함수 10개 | (1) 공용 표에 걸린 트리거 3개를 먼저 제거한다: `initialize_soft_memory_retention_health`(0046:70, tenants), `restrict_soft_memory_approval`(0041:448, approval_requests), `restrict_soft_memory_consent_update`(0041:478, consent_records). (2) `agent_soft_memory_events`, `agent_soft_memories` 순서로 제거한다(FK). (3) 함수를 제거한다. 다른 migration에는 이 객체를 참조하는 곳이 없다(0031, 0041, 0046 밖에서 `soft_memory` 검색 0건) | `test/conftest.py:211-213`. 보존 청소 훅 `src/infrastructure/runtime/tick_maintenance.py:36-96`, `src/infrastructure/composition/runtime.py:2748,2786,3162,3395` |
| B. inner model replay | 테이블 `inner_model_results`, 함수 `claim_inner_model_result`, `complete_inner_model_result`, `enforce_inner_model_result_immutability` | 트리거 `inner_model_result_first_completion`을 먼저 제거하고 테이블을 제거한다. FK는 `graph_runs`로 나가는 방향뿐이라 다른 표가 의존하지 않는다 | `test/conftest.py:215` |
| C. sandbox 함수 | `admit_sandbox_execution`, `heartbeat_sandbox_execution`, `record_sandbox_teardown`, `finalize_sandbox_execution`, `recover_sandbox_execution`, `heartbeat_sandbox_execution_v2` | 호출 관계는 v1이 v2를 부르는 방향뿐이다(`admit`, `heartbeat`, `record_teardown`, `recover`). 따라서 v1을 먼저 제거하고 v2를 제거한다. 테이블 의존은 없다 | v1 3개는 시험이 직접 호출한다: `test/integration/test_mcp_sandbox_audit_pg.py:314,566,588,598`. ACL 시험이 이름 목록으로 검사한다: `test/security/test_mcp_sandbox_production_boundary.py:73-77` |
| D. scaffolding 4개 | `messages`(먼저), `sessions`, `break_glass_grants`, `tax_review_packages` | `messages`가 `sessions`를 참조하므로 `messages`를 먼저 제거한다. 0117의 동적 트리거는 `sessions`에 붙어 있어 표와 함께 사라진다 | `supabase_repo.py:44,45,55,70` 허용 목록. `test/conftest.py:279,287,325,326`. `test/integration/test_phase2_platform_schema.py:18,36` |
| E. 도달 불가 모듈 전용 | `rendered_results`, `payment_obligations`, `sales_snapshots` | 다른 객체가 의존하지 않는다. 코드 쪽 모듈(`rendered_result_store.py`, `notify_payment_obligation.py`, `ingest_sales.py`)을 먼저 정리해야 한다 | `test/conftest.py:293,310,313`. `test/integration/test_exe01_real_repo.py`, `test/integration/test_phase2_platform_schema.py:23` |

## 3. 함수·트리거 표

### 3.1 LIVE가 아닌 SQL 함수 (21개)

'호출처 0건'은 `src/`, `scripts/`의 문자열 상수, 다른 SQL 함수 본문, 트리거, 정책, DO 블록, CHECK·기본값, `test/`를 모두 검색한 결과이다. 트리거 함수는 그 트리거가 붙은 표가 쓰이지 않으면 발화하지 않으므로 죽은 것으로 보았다.

| 이름 | 마지막 정의 | 호출처 | 분류 | 확신 |
|---|---|---|---|---|
| insert_soft_memory_proposal | 0041:37 | 0건 | NONE | 확실 |
| activate_soft_memory | 0041:141 | 0건 | NONE | 확실 |
| tombstone_soft_memory | 0041:255 | 0건 | NONE | 확실 |
| withdraw_soft_memory_consent | 0041:312 | 0건 | NONE | 확실 |
| expire_soft_memories | 0041:368 | 0건. 호출 훅 `retention_sweeper.sweep_expired`(`src/infrastructure/runtime/tick_maintenance.py:85`)는 있으나 구현체가 `src/`에 없고 주입하는 곳이 없다(`src/infrastructure/composition/runtime.py:4179-4186`) | NONE | 확실 |
| record_soft_memory_retention_success | 0046:82 | 0건 | NONE | 확실 |
| record_soft_memory_retention_failure | 0046:125 | 0건. `tick_maintenance.py:94-96`의 `record_retention_failure`는 객체 메서드 호출이며 이 SQL 함수가 아니다 | NONE | 확실 |
| soft_memory_retention_ready | 0046:168 | 0건. 주석에서만 언급된다(`src/infrastructure/composition/runtime.py:4183`) | NONE | 확실 |
| restrict_soft_memory_update | 0031:81 | 트리거 `restrict_soft_memory_update`(0031:132). 붙은 표 `agent_soft_memories`에 쓰기가 없어 발화하지 않는다 | NONE(트리거 함수) | 확실 |
| reject_soft_memory_event_mutation | 0031:136 | 트리거 `soft_memory_event_append_only`(0031:143). 붙은 표 `agent_soft_memory_events`에 쓰기가 없다 | NONE(트리거 함수) | 확실 |
| claim_inner_model_result | 0047:60 | 0건 | NONE | 확실 |
| complete_inner_model_result | 0047:146 | 0건 | NONE | 확실 |
| enforce_inner_model_result_immutability | 0047:37 | 트리거 `inner_model_result_first_completion`(0047:56). 붙은 표 `inner_model_results`에 쓰기가 없다 | NONE(트리거 함수) | 확실 |
| admit_sandbox_execution | 0045:619 | 시험만: `test/integration/test_mcp_sandbox_audit_pg.py:314,566`. 앱은 `admit_sandbox_execution_v2`를 호출한다(`src/infrastructure/sandbox/remote.py:188`) | TEST_ONLY | 확실 |
| record_sandbox_teardown | 0045:696 | 시험만: `test/integration/test_mcp_sandbox_audit_pg.py:588`. 앱은 `_v2`(`remote.py:331`) | TEST_ONLY | 확실 |
| finalize_sandbox_execution | 0045:713 | 시험만: `test/integration/test_mcp_sandbox_audit_pg.py:598`. 앱은 `_v2`(`remote.py:344`) | TEST_ONLY | 확실 |
| heartbeat_sandbox_execution | 0045:680 | 0건. `test/security/test_mcp_sandbox_production_boundary.py:74`는 이름 목록(ACL 검사)일 뿐 호출이 아니다. 본문이 `_v2`를 부른다(0045:691) | NONE | 확실 |
| recover_sandbox_execution | 0045:772 | 0건. 같은 시험 `:77`은 이름 목록이다. 앱은 `_v2`(`remote.py:363`) | NONE | 확실 |
| heartbeat_sandbox_execution_v2 | 0045:383 | 0건. 호출하는 것은 죽은 v1 래퍼 `heartbeat_sandbox_execution`(0045:691)뿐이다. 앱에는 heartbeat 호출이 없다(`src/infrastructure/sandbox/`에서 'heartbeat' 검색 0건) | NONE | 확실 |
| enforce_delegation_revocation_insert_cas | 0064:115 | 트리거 `delegation_revocation_insert_cas`(0064:153). 붙은 표 `delegation_policy_revocations`에 쓰기가 없다 | NONE(트리거 함수) | 확실 |
| fence_manager_decision_key_change (R) | 0139:939 | 트리거 `manager_decision_key_change_fence`(0139:950). 붙은 표 `manager_decision_signing_keys`는 시연 seed만 쓴다(`scripts/seed/seed_manager_demo.py:190`) | SCRIPT_ONLY | 추정 |

### 3.2 발화하지 않거나 실질 분기가 죽은 트리거

바인딩 339개 중 14개는 붙은 표에 쓰기가 없어 발화하지 않는다. 1개는 scripts 전용 표에 붙어 있다. 표 아래쪽 3개는 발화하지만 실질 분기가 죽은 소프트 메모리 잔여물이다.

| 이름@표 | 생성 | 호출처 또는 발화 조건 | 분류 | 확신 |
|---|---|---|---|---|
| restrict_soft_memory_update@agent_soft_memories | 0031:132 | 표에 쓰기 없음(함수 NONE) | 발화 불가 | 확실 |
| soft_memory_event_append_only@agent_soft_memory_events | 0031:143 | 표에 쓰기 없음 | 발화 불가 | 확실 |
| inner_model_result_first_completion@inner_model_results | 0047:56 | 표에 쓰기 없음 | 발화 불가 | 확실 |
| delegation_revocation_insert_cas@delegation_policy_revocations | 0064:153 | 표에 쓰기 없음 | 발화 불가 | 확실 |
| delegation_policy_revocations_append_only@delegation_policy_revocations | 0064:159 | 표에 쓰기 없음. 함수 `reject_delegation_policy_mutation`은 쓰기가 있는 `delegation_policy_versions`에도 붙어 있으므로 함수 자체는 LIVE | 발화 불가 | 확실 |
| incident_history_append_only@incident_runbook_versions | 0058:271(DO 블록) | 표에 쓰기 없음. 같은 DO 블록의 다른 4개 표는 발화한다 | 발화 불가 | 확실 |
| store_offboarding_write_fence@labor_calcs, sessions, telemetry, pos_connections | 0117:334(DO 블록) | 4개 표 모두 쓰기 없음. 같은 DO 블록의 나머지 표는 발화한다 | 발화 불가(4바인딩) | 확실(바인딩 존재는 컬럼 조건에 따름, 추정) |
| purged_resource_restore_fence@labor_calcs, sessions, telemetry, pos_connections | 0117:371(DO 블록) | 위와 같음 | 발화 불가(4바인딩) | 확실(바인딩 존재는 추정) |
| manager_decision_key_change_fence@manager_decision_signing_keys (R) | 0139:950 | 표를 시연 seed만 쓴다 | SCRIPT_ONLY | 추정 |
| initialize_soft_memory_retention_health@tenants | 0046:70 | 테넌트 INSERT마다 발화해 `soft_memory_retention_health`에 한 행을 넣는다. 그 표를 읽는 곳이 없다 | 발화하나 결과가 읽히지 않음 | 확실 |
| restrict_soft_memory_approval@approval_requests | 0041:448 | 모든 승인 INSERT·UPDATE에서 발화하나 본문이 `target_kind <> 'soft_memory'`이면 즉시 반환한다(0041:414-416). 그런 승인을 만드는 코드가 없다 | 발화하나 분기 죽음 | 확실 |
| restrict_soft_memory_consent_update@consent_records | 0041:478 | 동의 UPDATE에서 발화하나 `purpose='agent_soft_memory'`가 아니면 즉시 반환한다(0041:459-462). 그 purpose를 쓰는 코드는 확인하지 못했다 | 발화하나 분기 죽음 | 추정 |

### 3.3 LIVE인 함수·트리거

LIVE 함수 222개와 트리거 정의 245개의 전수 목록은 부록 B, C에 있다.

## 4. 판단이 애매한 항목과 이유

1. **`review_webhook_events`, `store_offboarding_events`는 SELECT가 없지만 제거할 수 없다.** 두 표 모두 `ON CONFLICT ... DO NOTHING`으로 멱등성을 지킨다. 앞의 표는 `RETURNING id`의 유무로 중복 이벤트를 판정하므로(`src/infrastructure/api/review_webhooks.py:254-275`) 읽기 효과가 있다. 뒤의 표는 반환값을 쓰지 않는 감사 로그이다(`src/infrastructure/governance/store.py:720-740`). 기계적 분류로는 둘 다 WRITE_ONLY이지만 앞의 표는 사실상 LIVE로 보는 편이 맞다(확실).
2. **`customer_case_quarantine_refs`는 설계상 write-only이다.** app 롤에서 SELECT를 회수했으므로(`0055:331-332`) 읽는 코드가 없는 것이 의도이다. 삭제 후보가 아니다(확실).
3. **`autonomy_state`는 기능 결함으로 보인다.** 웹 BFF 주석은 승급 승인이 이 표의 레벨을 올려 판정에서 사람 확인을 뺀다고 설명하지만(`web/lib/manager-bff.ts:518-520`, `web/lib/promotions.ts:6-9`), 판정 쪽 자율도는 `ctx.policy.autonomy_level`(기본 L3)에서만 오고(`src/infrastructure/composition/parts.py:3022-3032`) 이 표를 읽는 코드가 어디에도 없다. 쓰는 쪽만 있으므로 '지울 표'가 아니라 '읽는 쪽이 빠진 기능'일 가능성이 높다(추정). 의도는 PLAN_61 P8 담당에게 확인해야 한다.
4. **`inventory_items`는 읽기를 어떻게 세느냐에 따라 분류가 달라진다.** 읽는 곳은 퇴점 반출·삭제 목록의 count와 반출 소스 목록뿐이다(`src/infrastructure/governance/store.py:196,295,1108`, `src/infrastructure/governance/return_artifact.py:74`). 업무 화면이 이 표를 읽지 않는다. 거버넌스 읽기를 읽기로 세면 LIVE이다(추정).
5. **READ_ONLY_EMPTY 8개는 '죽었다'가 아니라 '쓰는 곳이 코드 밖'일 수 있다.**
   - `incident_runbook_versions`는 app 롤의 쓰기 권한을 일부러 회수했다(`0058:308`). 검토를 거친 runbook을 앱 밖에서 넣는 설계이다(확실).
   - `delegation_policy_revocations`는 app 롤에 SELECT만 부여했다(`0064:181-182`). 철회 행을 넣는 별도 역할이 있을 것으로 보이나 그 코드는 레포에서 찾지 못했다(추정).
   - `manager_decision_signing_keys`는 app 롤 권한을 모두 회수했고(`0139:938`) 쓰는 곳은 시연 seed 하나이다(`scripts/seed/seed_manager_demo.py:190`). 운영 키 절차가 레포 밖일 수 있다(추정).
   - `pos_connections`는 레포 문서가 이미 '쓰는 제품 경로 0건, DBA 수동 INSERT 전제'로 기록했다(`docs/operations/REMAINING_WORK_20260906.md:1029`). 같은 상태인 `review_connections`도 미완 기능일 가능성이 높다(추정). 삭제 후보로 보면 안 된다.
   - `labor_calcs`, `telemetry`는 읽는 곳은 있으나 쓰는 곳이 코드 어디에도 없다. `labor_calcs`는 lab01 센서가 매번 빈 결과를 읽는다(`src/infrastructure/kernel/capability_sensors.py:164`). `telemetry`는 거버넌스 목록에서만 읽는다(확실).
   - `agent_soft_memories`는 쓰는 함수가 모두 호출처 0건이다. 앱 롤에서 쓰기 권한도 회수됐다(`0041:482-484`)(확실).
6. **소프트 메모리, model replay, sandbox v1은 PLAN_44가 '보존'으로 정한 객체이다.** 이 보고서는 호출처 0건만 확인한다. PLAN_44:641은 운영 DB 행 수가 미확인이라고 적었고, 재개 조건은 PLAN_45 §7(`docs/plans/PLAN_45_donor_transplant.md:1092-1093`)에 있다. 삭제 여부를 정하려면 운영 행 수를 먼저 확인해야 한다(확실). sandbox v1 함수는 PLAN_44의 대상이 아니며 `_v2` 도입(0045)으로 남은 잔여물이다(추정).
7. **`restrict_soft_memory_approval`, `restrict_soft_memory_consent_update`, `initialize_soft_memory_retention_health`는 LIVE로 센다.** 이 셋은 공용 표의 쓰기마다 발화한다. 다만 앞의 둘은 소프트 메모리 값이 들어올 때만 의미 있는 분기를 타고, 뒤의 하나는 아무도 읽지 않는 표에 한 행씩 넣는다. 함수 수 집계에서는 LIVE이고, 실질로는 소프트 메모리 잔여물이다(확실).
8. **같은 함수가 살아 있는 표와 죽은 표에 함께 붙은 경우(예: `reject_delegation_policy_mutation`)는 LIVE로 센다.** 트리거 바인딩에서만 죽은 쪽을 따로 표시했다.
9. **0117의 DO 블록 2개(`store_offboarding_write_fence`, `purged_resource_restore_fence`)는 표 27개 목록에 컬럼 존재 조건을 붙여 트리거를 만든다.** 바인딩 수 54개는 상한이며, 컬럼 조건 때문에 일부 표(예: `notification_deliveries`는 `store_id` 컬럼이 없음, `operation_sessions`와 `customer_cases`는 `id`·`track_id`·`run_id`가 없음)에는 붙지 않을 수 있다(추정). 컬럼 파싱이 근사치이므로 정확한 생성 수는 운영 DB에서 확인해야 한다.
10. **`current_consent_records`는 뷰이며 읽기 전용이 정상이다.** `GRANT SELECT,UPDATE`가 걸려 있으나(`0125:44`) 앱의 쓰기는 0건이다. 읽는 곳이 7곳(`src/infrastructure/api/grants.py:986,1518`, `src/infrastructure/api/growth.py:638,974`, `src/infrastructure/api/operation_sessions.py:1881` 등)이므로 LIVE(뷰)로 분류했다(확실).
11. **migration 디렉터리 밖 SQL이 있다.** `contracts/0048_*`, `0087_*`은 별도 contract 단계 스크립트(`scripts/db/contract_runtime_executable_digest.py`)로 실행되는 것으로 보이며, 적용 여부는 운영 DB에 달렸다. 위 집계에서 제외했다(추정). 또한 `contracts/0087_policy_snapshot_delegation_v4_contract.sql:23`이 `enforce_graph_run_executable_digest`를 다시 정의하므로, contract 적용 후에는 migration 쪽 정의(`0087_policy_snapshot_delegation_v4.sql:107`)가 덮어써진다.
12. **`scripts/`만 쓰는 객체는 표 기준으로 1개뿐이다.** `scripts/`를 빼고 `src/`만 센 경우 분류가 달라지는 표는 `manager_decision_signing_keys` 하나이다. 나머지 표는 `src/`만으로도 같은 분류이다(확실).
13. **허용 목록(`supabase_repo.py:19-73`)은 접근 가능성이지 사용이 아니다.** 목록 51개 이름 중 `sessions`, `messages`, `break_glass_grants`, `tax_review_packages`는 `repo.query/insert` 호출처가 없다. 호출은 모두 문자열 상수 엔티티이며 모델이 고르는 변수가 아니다(`src/infrastructure/runtime/tool_execution.py:164-172`는 위임 래퍼이다)(확실).

## 부록 A. LIVE 테이블·뷰 전수 (238개)

경로 약어는 `si/` = `src/infrastructure/`, `sa/` = `src/application/`, `sd/` = `src/domain/`, `sc/` = `scripts/`이다. 읽기·쓰기 열에는 근거 1건만 적었다. `(scripts)`는 `src/`에 근거가 없고 `scripts/`에만 있다는 뜻이고, `이름() 마이그레이션:줄`은 살아 있는 SQL 함수가 읽거나 쓴다는 뜻이다. R은 REDESIGN(0139~0177 `agent_*`, `manager_*`)이다.

| 이름 | 생성 | 읽기 근거 | 쓰기 근거 | R |
|---|---|---|---|---|
| tenants | 0001:6 | si/api/onboarding.py:526 | si/api/onboarding.py:1619 |  |
| stores | 0001:14 | si/agents/persistence/observation_source.py:78 | si/api/onboarding.py:597 |  |
| users | 0001:23 | si/api/invitations.py:582 | si/api/control_plane.py:724 |  |
| manual_checks | 0001:34 | sa/use_cases/judge_manual_check.py:67 | sa/use_cases/receive_manual_photo.py:37 |  |
| shifts | 0001:48 | si/api/operations.py:694 | si/runtime/schedule_approval.py:505 |  |
| sales | 0001:60 | si/api/finance.py:578 | si/api/finance.py:1850 |  |
| pending_writes | 0001:71 | si/api/dashboard.py:279 | si/api/product_approvals.py:197 |  |
| grants_catalog | 0001:101 | sa/use_cases/ingest_grants.py:50 | sa/use_cases/ingest_grants.py:75 |  |
| grant_applications | 0001:122 | si/runtime/tool_execution.py:555 | sa/use_cases/match_and_draft.py:87 |  |
| reviews | 0001:132 | si/api/growth.py:730 | si/api/growth.py:698 |  |
| review_replies | 0001:143 | si/api/growth.py:784 | si/api/growth.py:759 |  |
| campaigns | 0001:155 | si/api/growth.py:1133 | si/api/growth.py:1099 |  |
| orders | 0001:165 | si/api/internal_operations.py:1051 | si/api/internal_operations.py:947 |  |
| forecasts | 0001:175 | si/api/internal_operations.py:839 | si/api/internal_operations.py:813 |  |
| locations | 0001:185 | si/api/growth.py:2043 | si/api/growth.py:2017 |  |
| audit_log | 0001:213 | si/api/invitations.py:550 | si/api/control_plane.py:598 |  |
| graph_runs | 0003:4 | si/api/dashboard.py:107 | si/evaluation/shadow_runtime.py:450 |  |
| graph_checkpoints | 0003:17 | si/governance/store.py:253 | si/kernel/approval_expiry.py:142 |  |
| approval_requests | 0003:29 | si/api/dashboard.py:132 | si/kernel/approval_expiry.py:121 |  |
| graph_resumes | 0003:52 | si/api/manager.py:1824 | si/kernel/run_state_store.py:446 |  |
| outbox | 0003:65 | si/api/dashboard.py:132 | si/kernel/approval_reader.py:853 |  |
| driver_calls | 0003:84 | si/api/manager.py:1709 | si/outbox/worker.py:291 |  |
| menu_costs | 0006:5 | si/api/finance.py:568 | si/api/finance.py:1643 |  |
| work_sessions | 0007:5 | si/api/operations.py:765 | sa/use_cases/record_attendance.py:84 |  |
| attendance_records | 0007:24 | sa/use_cases/record_attendance.py:105 | sa/use_cases/record_attendance.py:85 |  |
| labor_rate_set | 0008:5 | sa/use_cases/run_payroll.py:94 | si/persistence/lab01_rules.py:426 |  |
| payslips | 0008:19 | si/api/operations.py:1969 | sa/use_cases/run_payroll.py:142 |  |
| staff | 0010:6 | si/api/control_plane.py:459 | si/api/invitations.py:609 |  |
| okf_ingest_jobs | 0011:5 | si/api/knowledge.py:207 | si/governance/store.py:1410 |  |
| holiday_calendar | 0013:33 | sa/use_cases/run_payroll.py:61 | si/persistence/lab01_rules.py:473 |  |
| tenant_memberships | 0015:62 | si/api/authz.py:84 | si/api/control_plane.py:576 |  |
| tenant_policies | 0015:75 | si/api/control_plane.py:213 | si/api/control_plane.py:237 |  |
| consent_records | 0015:95 | si/api/control_plane.py:307 | project_consent_event() 0119:91 |  |
| notification_deliveries | 0015:107 | si/api/manager.py:1824 | si/drivers/notify.py:85 |  |
| pos_webhook_events | 0015:134 | si/api/finance.py:578 | si/api/pos_webhooks.py:699 |  |
| eval_datasets | 0015:145 | si/api/eval_promotion.py:656 | si/api/eval_promotion.py:617 |  |
| eval_runs | 0015:158 | si/api/dashboard.py:152 | si/evaluation/runtime_eval.py:746 |  |
| model_versions | 0015:173 | si/api/dashboard.py:165 | si/api/eval_promotion.py:805 |  |
| promotion_decisions | 0015:184 | si/runtime/canary.py:460 | si/api/eval_promotion.py:1309 |  |
| automation_inbox | 0015:197 | si/api/automation.py:377 | si/api/automation.py:357 |  |
| social_posts | 0015:209 | si/api/growth.py:855 | si/api/growth.py:816 |  |
| customer_segments | 0015:224 | si/api/growth.py:1056 | si/api/growth.py:1013 |  |
| store_metrics | 0015:234 | si/api/dashboard.py:143 | si/api/internal_operations.py:732 |  |
| franchise_roadmaps | 0015:258 | si/api/internal_operations.py:1582 | si/api/internal_operations.py:1558 |  |
| staff_tasks | 0015:279 | si/api/operation_sessions.py:2251 | si/api/operations.py:1688 |  |
| inquiry_threads | 0015:291 | si/api/internal_operations.py:1627 | si/api/internal_operations.py:1641 |  |
| promotion_proposals | 0019:40 | si/api/dashboard.py:173 | si/api/eval_promotion.py:1179 |  |
| customer_profiles | 0020:50 | si/api/growth.py:638 | si/api/growth.py:941 |  |
| customer_segment_members | 0020:66 | si/api/growth.py:1175 | si/api/growth.py:1036 |  |
| location_scenarios | 0020:76 | si/api/growth.py:2125 | si/api/growth.py:2099 |  |
| tenant_daily_run_usage | 0023:4 | si/api/control_plane.py:280 | si/runtime/tenant_quota.py:97 |  |
| tenant_run_quota_charges | 0023:12 | si/runtime/tenant_quota.py:81 | si/runtime/tenant_quota.py:73 |  |
| automation_registry | 0024:5 | si/api/automation.py:309 | si/api/automation.py:449 |  |
| model_budget_reservations | 0026:4 | si/api/dashboard.py:210 | si/model/budget_ledger.py:555 |  |
| agent_tool_authorizations | 0029:53 | si/evaluation/experiment_gate.py:344 | si/runtime/tool_call_store.py:131 |  |
| agent_trace_baselines | 0030:12 | si/observability/runtime_trace.py:500 | si/observability/runtime_trace.py:486 |  |
| agent_trajectory_events | 0030:29 | si/evaluation/golden_jobs.py:87 | si/observability/runtime_trace.py:409 |  |
| runtime_canary_assignments | 0030:140 | si/api/eval_promotion.py:706 | si/runtime/canary.py:715 |  |
| runtime_canary_evidence | 0030:166 | si/api/eval_promotion.py:1541 | si/runtime/canary.py:371 |  |
| eval_golden_cases | 0030:198 | si/api/eval_promotion.py:879 | si/evaluation/runtime_eval.py:466 |  |
| eval_case_results | 0030:226 | si/evaluation/experiment_gate.py:344 | si/evaluation/runtime_eval.py:793 |  |
| eval_run_evidence | 0030:243 | si/evaluation/experiment_gate.py:326 | si/evaluation/runtime_eval.py:810 |  |
| deep_agent_jobs | 0033:5 | si/agents/deep_agent_jobs.py:303 | si/agents/deep_agent_jobs.py:277 |  |
| deep_agent_results | 0033:206 | si/agents/deep_agent_jobs.py:533 | si/agents/deep_agent_jobs.py:557 |  |
| deep_agent_job_events | 0033:248 | si/agents/deep_agent_jobs.py:690 | si/agents/deep_agent_jobs.py:698 |  |
| sandbox_executions | 0034:4 | admit_sandbox_execution_v2() 0045:232 | admit_sandbox_execution_v2() 0045:232 |  |
| runtime_canary_evidence_consumptions | 0035:6 | si/api/eval_promotion.py:1556 | si/api/eval_promotion.py:1742 |  |
| eval_golden_case_scopes | 0036:29 | si/api/eval_promotion.py:879 | si/evaluation/runtime_eval.py:496 |  |
| golden_eval_jobs | 0036:55 | si/api/eval_promotion.py:914 | si/evaluation/golden_jobs.py:188 |  |
| eval_experiment_specs | 0038:4 | si/evaluation/experiment_gate.py:285 | insert_eval_experiment_spec() 0038:204 |  |
| eval_experiment_reviews | 0038:45 | si/evaluation/experiment_gate.py:413 | insert_eval_experiment_review() 0038:267 |  |
| eval_experiment_evidence | 0038:63 | si/evaluation/experiment_gate.py:539 | si/evaluation/experiment_gate.py:504 |  |
| eval_candidate_attestations | 0043:4 | si/api/eval_promotion.py:566 | si/api/eval_promotion.py:541 |  |
| runtime_feedback_events | 0043:141 | si/api/eval_promotion.py:764 | si/api/eval_promotion.py:735 |  |
| sandbox_execution_attempts | 0045:25 | enforce_sandbox_execution_transition() 0045:83 | record_sandbox_execution_attempt() 0045:209 |  |
| manager_cases | 0051:5 | si/api/manager.py:1709 | si/persistence/manager_case_repository.py:82 |  |
| manager_case_events | 0051:84 | si/persistence/manager_case_repository.py:639 | si/persistence/manager_case_repository.py:113 |  |
| manager_case_links | 0051:111 | si/api/manager.py:1709 | si/persistence/manager_case_repository.py:737 |  |
| attendance_corrections | 0054:9 | si/api/operations.py:974 | si/api/operations.py:1143 |  |
| attendance_correction_events | 0054:40 | si/api/operations.py:974 | si/api/operations.py:1051 |  |
| customer_cases | 0055:5 | si/api/growth.py:1317 | si/persistence/customer_case_repository.py:61 |  |
| customer_case_interactions | 0055:50 | si/persistence/customer_case_repository.py:208 | si/persistence/customer_case_repository.py:244 |  |
| customer_case_drafts | 0055:77 | si/persistence/customer_case_repository.py:323 | si/persistence/customer_case_repository.py:252 |  |
| customer_case_manual_attestations | 0055:100 | si/persistence/customer_case_repository.py:344 | si/persistence/customer_case_repository.py:260 |  |
| customer_case_provider_receipts | 0055:118 | si/api/manager.py:1750 | si/persistence/customer_case_repository.py:267 |  |
| customer_case_resolutions | 0055:134 | si/persistence/customer_case_repository.py:376 | si/persistence/customer_case_repository.py:274 |  |
| inventory_policies | 0056:8 | si/api/internal_operations.py:450 | si/api/internal_operations.py:508 |  |
| inventory_snapshots | 0056:33 | si/api/internal_operations.py:606 | si/api/internal_operations.py:573 |  |
| order_proposal_versions | 0056:54 | si/api/internal_operations.py:1051 | si/api/internal_operations.py:993 |  |
| order_proposal_exports | 0056:90 | si/api/internal_operations.py:1487 (동적 FROM {table}, 목록 1482-1484) | si/api/internal_operations.py:1244 |  |
| manual_order_attestations | 0056:110 | si/api/internal_operations.py:1487 (동적 FROM {table}, 목록 1482-1484) | si/api/internal_operations.py:1324 |  |
| order_arrival_events | 0056:133 | si/api/internal_operations.py:1487 (동적 FROM {table}, 목록 1482-1484) | si/api/internal_operations.py:1410 |  |
| approved_action_steps | 0057:45 | si/outbox/aggregate_dispatch.py:232 | si/kernel/approval_reader.py:895 |  |
| incidents | 0058:32 | si/persistence/incident_repository.py:208 | si/persistence/incident_repository.py:60 |  |
| incident_facts | 0058:79 | si/persistence/incident_repository.py:215 | si/persistence/incident_repository.py:140 |  |
| incident_step_attestations | 0058:107 | si/persistence/incident_repository.py:233 | si/persistence/incident_repository.py:157 |  |
| incident_closure_attestations | 0058:129 | si/persistence/incident_repository.py:249 | si/persistence/incident_repository.py:173 |  |
| incident_events | 0058:155 | si/persistence/incident_repository.py:265 | si/persistence/incident_repository.py:190 |  |
| schedule_cycles | 0059:8 | si/api/schedules.py:1597 | si/api/schedules.py:1726 |  |
| schedule_draft_versions | 0059:35 | si/api/schedules.py:1907 | si/api/schedules.py:1978 |  |
| schedule_vacancies | 0059:71 | si/api/schedules.py:2631 | si/api/schedules.py:2608 |  |
| grant_dossier_cases | 0060:5 | si/agents/dossier_producer.py:214 | si/agents/dossier_link_seam.py:65 |  |
| grant_dossier_questions | 0060:57 | si/agents/dossier_producer.py:214 | si/api/grants.py:1591 |  |
| grant_dossier_answers | 0060:78 | si/agents/dossier_producer.py:214 | si/api/grants.py:1665 |  |
| grant_dossier_document_candidates | 0060:100 | si/api/grants.py:851 | si/api/grants.py:1608 |  |
| grant_dossier_document_selections | 0060:118 | si/api/grants.py:851 | si/api/grants.py:1708 |  |
| grant_dossier_artifacts | 0060:132 | si/api/grants.py:870 | si/api/grants.py:2037 |  |
| grant_dossier_reviews | 0060:168 | restrict_grant_dossier_update() 0060:285 | si/api/grants.py:1811 |  |
| grant_dossier_manual_attestations | 0060:187 | si/api/grants.py:893 | si/api/grants.py:1862 |  |
| grant_dossier_supplements | 0060:202 | si/api/grants.py:911 | si/api/grants.py:1923 |  |
| grant_dossier_results | 0060:221 | si/api/grants.py:1355 | si/api/grants.py:2085 |  |
| campaign_opportunities | 0061:9 | si/api/growth.py:1500 | si/api/growth.py:1473 |  |
| campaign_plan_versions | 0061:41 | si/api/growth.py:1734 | si/api/growth.py:1812 |  |
| manual_campaign_result_attestations | 0061:85 | si/api/growth.py:1878 | si/api/growth.py:1918 |  |
| campaign_observations | 0061:131 | si/api/growth.py:1998 | si/api/growth.py:1951 |  |
| operation_templates | 0062:4 | si/api/operation_sessions.py:654 | si/api/operation_sessions.py:772 |  |
| operation_template_items | 0062:24 | si/api/operation_sessions.py:663 | si/api/operation_sessions.py:791 |  |
| operation_sessions | 0062:55 | si/api/operation_sessions.py:77 | si/api/operation_sessions.py:1011 |  |
| operation_session_items | 0062:94 | si/api/operation_sessions.py:77 | si/api/operation_sessions.py:986 |  |
| operation_item_evidence | 0062:137 | si/api/operation_sessions.py:909 | si/api/operation_sessions.py:2014 |  |
| operation_session_audit_events | 0062:180 | si/api/operation_sessions.py:1100 | si/api/operation_sessions.py:2094 |  |
| operation_notification_previews | 0062:211 | si/api/operation_sessions.py:1120 | si/api/operation_sessions.py:2289 |  |
| schedule_availability_versions | 0063:4 | si/api/schedules.py:1391 | si/api/schedules.py:1673 |  |
| schedule_vacancy_artifacts | 0063:30 | si/api/schedules.py:1321 | si/api/schedules.py:1559 |  |
| schedule_approval_preparations | 0063:71 | si/api/schedules.py:3499 | si/api/schedules.py:3647 |  |
| delegation_policy_versions | 0064:4 | si/persistence/delegation_policy_repository.py:98 | si/persistence/delegation_policy_repository.py:134 |  |
| margin_snapshots | 0066:5 | si/api/finance.py:1236 | si/api/finance.py:1323 |  |
| margin_exceptions | 0066:56 | si/api/finance.py:1208 | si/api/finance.py:1388 |  |
| schedule_approval_runtime_links | 0068:4 | si/api/schedules.py:3774 | si/api/schedules.py:3761 |  |
| schedule_confirmations | 0068:20 | si/api/schedules.py:3531 | si/runtime/schedule_approval.py:471 |  |
| proactive_service_principals | 0069:5 | si/persistence/manager_repository_access.py:72 | si/runtime/automation_provisioning.py:171 |  |
| proactive_service_principal_audit | 0069:25 | lock_proactive_service_principal() 0069:145 | audit_proactive_service_principal_transition() 0069:84 |  |
| agent_store | 0072:16 | si/agents/store_seam.py:115 | si/agents/store_seam.py:136 |  |
| watch_source_health | 0073:26 | si/agents/persistence/watch_repo.py:51 | si/agents/persistence/watch_repo.py:38 |  |
| watch_detection_queue | 0073:38 | si/agents/persistence/watch_repo.py:66 | si/agents/persistence/watch_repo.py:75 |  |
| billing_subscriptions | 0074:60 | si/api/feature_entitlements.py:20 | si/api/onboarding.py:966 |  |
| store_map_candidates | 0075:17 | si/api/onboarding.py:465 | si/api/onboarding.py:492 |  |
| redacted_summaries | 0078:10 | si/api/redacted_summaries.py:140 | si/api/redacted_summaries.py:110 |  |
| staff_invitations | 0080:19 | si/api/invitations.py:367 | si/api/invitations.py:339 |  |
| notification_preferences | 0081:16 | si/api/notification_preferences.py:91 | si/api/notification_preferences.py:125 |  |
| okf_upload_events | 0084:14 | si/api/knowledge.py:176 | si/api/knowledge.py:188 |  |
| store_onboarding_events | 0089:17 | si/api/onboarding.py:799 | si/api/onboarding.py:774 |  |
| menu_variable_costs | 0090:30 | si/api/finance.py:610 | si/api/finance.py:1724 |  |
| store_fixed_costs | 0090:69 | si/api/finance.py:626 | si/api/finance.py:1774 |  |
| manual_check_judgments | 0092:42 | sa/use_cases/judge_manual_check.py:74 | sa/use_cases/judge_manual_check.py:90 |  |
| model_spend_events | 0096:17 | si/api/dashboard.py:210 | si/model/budget_reconciliation.py:455 |  |
| work_plan_gates | 0099:61 | si/persistence/work_plan_repository.py:93 | si/persistence/standards_writer.py:105 |  |
| work_item_groundings | 0101:18 | si/persistence/confirmation_candidates.py:74 | si/persistence/standard_confirmations.py:47 |  |
| standard_confirmations | 0103:23 | si/persistence/confirmation_candidates.py:80 | si/persistence/standard_confirmations.py:40 |  |
| declaration_distributions | 0105:11 | si/persistence/declaration_distributions.py:140 | si/persistence/declaration_distributions.py:37 |  |
| declaration_distribution_targets | 0105:30 | si/persistence/declaration_inbox.py:199 | si/persistence/declaration_distributions.py:45 |  |
| standard_revision_reviews | 0105:48 | si/persistence/document_revisions.py:312 | si/persistence/declaration_distributions.py:58 |  |
| sandbox_control_requests | 0107:47 | si/persistence/sandbox_control_ledger.py:52 | si/persistence/sandbox_control_ledger.py:141 |  |
| billing_subscription_operations | 0110:27 | si/api/onboarding.py:932 | si/api/onboarding.py:1055 |  |
| tenant_monthly_model_budget_reservations | 0111:5 | si/model/budget_reconciliation.py:127 | si/model/budget_reconciliation.py:491 |  |
| model_budget_reconciliation_queue | 0112:24 | si/model/budget_reconciliation.py:165 | si/model/budget_reconciliation.py:136 |  |
| billing_charges | 0113:8 | si/api/onboarding.py:1390 | si/billing/policy.py:307 |  |
| pos_reconciliation_operations | 0114:10 | si/api/pos_reconciliation.py:279 | si/api/pos_reconciliation.py:438 |  |
| pos_reconciliation_links | 0114:49 | si/api/pos_reconciliation.py:293 | si/api/pos_reconciliation.py:461 |  |
| billing_policy_revisions | 0115:7 | si/billing/policy.py:170 | si/billing/policy.py:190 |  |
| billing_store_lifecycle_events | 0115:69 | si/billing/policy.py:288 | si/billing/policy.py:273 |  |
| billing_period_charge_inputs | 0115:98 | si/billing/collection_worker.py:163 | si/billing/policy.py:425 |  |
| commercial_cost_evidence | 0116:6 | si/billing/cost_evidence.py:264 | si/billing/cost_evidence.py:238 |  |
| commercial_cost_allocations | 0116:52 | si/billing/cost_evidence.py:313 | si/billing/cost_evidence.py:372 |  |
| commercial_cost_reports | 0116:96 | si/billing/cost_evidence.py:493 | si/billing/cost_evidence.py:457 |  |
| consent_term_revisions | 0117:9 | si/governance/consent.py:94 | si/governance/store.py:445 |  |
| consent_event_history | 0117:28 | si/api/control_plane.py:307 | si/governance/consent.py:177 |  |
| consent_current_projection | 0117:48 | si/api/control_plane.py:307 | project_consent_event() 0119:91 |  |
| store_offboarding_requests | 0117:89 | si/governance/store.py:743 | si/governance/store.py:676 |  |
| store_offboarding_manifest_items | 0117:132 | si/governance/return_artifact.py:272 | si/governance/store.py:694 |  |
| governance_purge_requests | 0117:152 | si/governance/store.py:1129 | si/governance/store.py:1066 |  |
| governance_purge_items | 0117:177 | si/governance/store.py:1135 | si/governance/store.py:1084 |  |
| governance_purge_tombstones | 0117:202 | si/governance/store.py:1723 | si/governance/store.py:1478 |  |
| governance_purge_reconciliations | 0117:221 | si/governance/store.py:1627 | si/governance/store.py:1635 |  |
| inquiry_events | 0118:53 | si/api/internal_operations.py:2038 | si/api/internal_operations.py:2105 |  |
| inquiry_messages | 0118:79 | si/api/internal_operations.py:2148 | si/api/internal_operations.py:2130 |  |
| governance_purge_effects | 0120:8 | si/governance/store.py:1182 | si/governance/store.py:1453 |  |
| okf_purge_receipts | 0120:21 | si/governance/store.py:1328 | si/okf/ingest_processor.py:264 |  |
| billing_collection_authorizations | 0121:3 | si/api/onboarding.py:1399 | si/billing/collection_worker.py:135 |  |
| billing_collection_dispatch_attempts | 0123:19 | si/billing/collection_worker.py:218 | si/billing/collection_worker.py:271 |  |
| okf_purge_admissions | 0126:3 | si/governance/store.py:1154 | si/okf/ingest_processor.py:149 |  |
| okf_purge_admission_receipts | 0126:19 | si/governance/store.py:1154 | si/okf/ingest_processor.py:258 |  |
| hq_work_plan_drafts | 0127:24 | si/persistence/document_revisions.py:321 | si/persistence/work_plan_drafts.py:145 |  |
| hq_work_plan_reviews | 0127:43 | si/persistence/work_plan_authoring.py:425 | si/persistence/work_plan_authoring.py:535 |  |
| hq_work_plan_publications | 0127:59 | si/persistence/document_revisions.py:321 | si/persistence/work_plan_authoring.py:730 |  |
| declaration_acknowledgements | 0128:3 | si/persistence/declaration_inbox.py:43 | si/persistence/declaration_inbox.py:422 |  |
| operation_session_replacements | 0134:2 | si/api/operation_sessions.py:1142 | si/persistence/operation_session_versions.py:211 |  |
| document_page_manifests | 0136:3 | si/persistence/document_revisions.py:65 | si/persistence/document_revisions.py:60 |  |
| standard_document_sources | 0136:34 | si/persistence/document_revisions.py:202 | si/persistence/document_revisions.py:219 |  |
| document_revision_requests | 0136:102 | si/persistence/document_revisions.py:210 | si/persistence/document_revisions.py:272 |  |
| standard_document_review_decisions | 0136:172 | si/persistence/document_revisions.py:350 | si/persistence/document_revisions.py:487 |  |
| store_return_artifacts | 0137:3 | si/governance/return_artifact.py:344 | si/governance/return_artifact.py:363 |  |
| agent_conversations | 0139:13 | si/persistence/conversation_repository.py:156 | si/persistence/conversation_repository.py:262 | R |
| agent_conversation_stores | 0139:30 | si/persistence/conversation_repository.py:164 | si/persistence/conversation_repository.py:278 | R |
| agent_conversation_contents | 0139:38 | si/persistence/conversation_repository.py:363 | si/persistence/conversation_repository.py:317 | R |
| agent_conversation_messages | 0139:54 | si/persistence/conversation_repository.py:638 | si/persistence/conversation_repository.py:442 | R |
| agent_message_processing | 0139:72 | si/persistence/conversation_repository.py:685 | si/persistence/conversation_repository.py:458 | R |
| agent_conversation_commands | 0139:99 | si/persistence/conversation_repository.py:185 | si/persistence/conversation_repository.py:209 | R |
| agent_manager_events | 0139:445 | si/persistence/manager_event_repository.py:100 | si/persistence/manager_event_repository.py:134 | R |
| agent_responsibilities | 0139:550 | si/persistence/manager_responsibility_repository.py:114 | si/persistence/manager_responsibility_repository.py:294 | R |
| agent_responsibility_commands | 0139:621 | si/persistence/manager_responsibility_repository.py:241 | si/persistence/manager_responsibility_repository.py:338 | R |
| agent_action_decisions | 0139:741 | si/persistence/manager_decision_repository.py:252 | append_manager_decision() 0139:987 | R |
| agent_action_heads | 0139:779 | si/persistence/manager_decision_repository.py:823 | select_manager_decision() 0139:1008 | R |
| agent_decision_selections | 0139:793 | si/persistence/manager_decision_repository.py:952 | select_manager_decision() 0139:1008 | R |
| agent_intent_drafts | 0140:13 | si/persistence/manager_decision_repository.py:272 | si/persistence/manager_intent_repository.py:542 | R |
| agent_intent_revisions | 0140:29 | si/persistence/manager_decision_repository.py:272 | si/persistence/manager_intent_repository.py:559 | R |
| agent_intent_publications | 0140:44 | si/persistence/manager_intent_repository.py:407 | si/persistence/manager_intent_repository.py:593 | R |
| agent_intent_publication_items | 0140:59 | si/persistence/manager_intent_acceptance_repository.py:801 | si/persistence/manager_intent_repository.py:609 | R |
| agent_intent_commands | 0140:223 | si/persistence/manager_intent_acceptance_repository.py:232 | append_manager_intent_command() 0140:370 | R |
| agent_accepted_intent_snapshots | 0140:237 | si/persistence/manager_accepted_goal_projection.py:31 | append_accepted_manager_intent() 0140:335 | R |
| agent_accepted_intent_links | 0140:276 | si/persistence/manager_accepted_goal_projection.py:31 | si/persistence/manager_intent_acceptance_repository.py:763 | R |
| agent_message_interpretations | 0140:586 | si/persistence/manager_interpretation_repository.py:155 | si/persistence/manager_interpretation_repository.py:230 | R |
| agent_manager_work_evidence | 0140:727 | si/persistence/manager_intent_acceptance_repository.py:1056 | si/persistence/manager_work_evidence.py:252 | R |
| agent_manager_plan_results | 0140:820 | si/persistence/manager_plan_results.py:79 | si/persistence/manager_plan_results.py:156 | R |
| agent_manager_message_run_requests | 0140:987 | si/persistence/manager_message_run_handoff.py:37 | si/persistence/manager_message_run_handoff.py:88 | R |
| agent_manager_message_item_results | 0143:2 | link_manager_intent_candidate() 0156:278 | si/persistence/manager_intent_repository.py:125 | R |
| agent_intent_dismissals | 0144:4 | si/persistence/manager_intent_acceptance_repository.py:479 | si/persistence/manager_intent_acceptance_repository.py:725 | R |
| agent_wakeup_commitments | 0145:5 | si/persistence/manager_source_event_store.py:394 | si/persistence/wakeup_repository.py:226 | R |
| agent_wakeup_claims | 0147:3 | si/persistence/manager_source_event_store.py:453 | si/persistence/wakeup_claim_repository.py:212 | R |
| agent_manager_recheck_results | 0148:42 | si/runtime/manager_recheck_consumer.py:416 | si/persistence/manager_wakeup_store.py:100 | R |
| agent_manager_worker_heartbeats | 0149:8 | manager_worker_last_success() 0149:73 | record_manager_worker_heartbeat() 0172:250 | R |
| agent_source_event_receipts | 0150:7 | si/persistence/manager_source_event_store.py:155 | si/persistence/manager_source_event_store.py:110 | R |
| agent_manager_reassessment_results | 0154:11 | si/persistence/manager_reassessment_store.py:242 | si/persistence/manager_reassessment_store.py:194 | R |
| manager_reassign_heads | 0155:5 | si/persistence/manager_instruction_conflict_repository.py:269 | record_manager_reassign_request() 0155:175 | R |
| manager_reassign_requests | 0155:31 | si/persistence/manager_instruction_conflict_repository.py:286 | record_manager_reassign_request() 0155:175 | R |
| agent_intent_families | 0156:3 | si/persistence/manager_intent_family_repository.py:184 | reserve_manager_intent_correction() 0156:201 | R |
| agent_intent_correction_reservations | 0156:19 | si/persistence/manager_intent_family_repository.py:234 | reserve_manager_intent_correction() 0156:201 | R |
| agent_intent_family_candidates | 0156:36 | si/persistence/manager_intent_family_repository.py:184 | reserve_manager_intent_correction() 0156:201 | R |
| agent_intent_family_adoptions | 0156:54 | si/persistence/manager_intent_family_repository.py:550 | adopt_manager_intent_candidate() 0156:327 | R |
| schedule_participant_acknowledgements | 0161:3 | si/persistence/schedule_acknowledgements.py:204 | si/persistence/schedule_acknowledgements.py:279 |  |
| manager_vacancy_contact_preparations | 0164:3 | si/kernel/run_queue.py:152 | si/persistence/manager_contact_preparations.py:271 | R |
| manager_vacancy_contact_runtime_links | 0165:3 | si/kernel/run_queue.py:152 | si/persistence/manager_contact_preparations.py:688 | R |
| manager_vacancy_contact_receipts | 0166:4 | si/api/schedules.py:4432 | si/outbox/manager_contact_app.py:258 | R |
| manager_vacancy_contact_availability_observations | 0166:41 | si/outbox/manager_contact_app.py:157 | si/outbox/manager_contact_app.py:106 | R |
| agent_accepted_responsibility_snapshots | 0170:3 | si/persistence/manager_decision_repository.py:541 | append_accepted_manager_responsibility() 0173:10 | R |
| agent_accepted_responsibility_links | 0170:47 | si/persistence/manager_intent_acceptance_repository.py:633 | si/persistence/manager_intent_acceptance_repository.py:749 | R |
| agent_responsibility_rounds | 0172:8 | si/persistence/manager_decision_repository.py:541 | append_manager_responsibility_round() 0172:168 | R |
| current_consent_records (뷰) | 0125:19 | si/api/grants.py:986 | (뷰) |  |

## 부록 B. LIVE SQL 함수 전수 (222개)

호출처 열은 앱 호출 1건(경로 약어는 부록 A와 같다), 또는 `trigger:이름@표`(그 표가 쓰이는 트리거), `policy:이름@표`, `called-by:함수`, `ddl:`(CHECK·기본값)이다. `외 N`은 다른 근거가 N건 더 있다는 뜻이다. R은 REDESIGN이다.

| 이름 | 마지막 정의 | 호출처 | R |
|---|---|---|---|
| admit_sandbox_execution_v2 | 0045:232 | si/sandbox/remote.py:183 |  |
| adopt_manager_intent_candidate | 0156:327 | si/persistence/manager_intent_family_repository.py:126 | R |
| append_accepted_manager_intent | 0140:335 | si/persistence/manager_decision_repository.py:233 | R |
| append_accepted_manager_responsibility | 0173:10 | si/persistence/manager_decision_repository.py:234 | R |
| append_manager_decision | 0139:987 | si/persistence/manager_decision_repository.py:231 | R |
| append_manager_intent_command | 0140:370 | si/persistence/manager_decision_repository.py:235 | R |
| append_manager_responsibility_round | 0172:168 | si/persistence/manager_decision_repository.py:236 | R |
| audit_proactive_service_principal_transition | 0069:84 | trigger:proactive_service_principal_audit_append@proactive_service_principals |  |
| can_read_document_manifest | 0136:12 | policy:document_manifests_read@document_page_manifests 외 5 |  |
| cancel_wakeups_when_case_leaves_monitoring | 0153:47 | trigger:manager_case_cancels_monitoring_wakeup@manager_cases | R |
| current_actor_id | 0015:36 | si/api/operation_sessions.py:1142 |  |
| current_actor_role | 0015:44 | si/api/operation_sessions.py:1142 |  |
| current_tenant_id | 0015:14 | called-by:admit_sandbox_execution_v2 외 142 |  |
| due_manager_messages | 0141:5 | si/persistence/manager_message_processing.py:458 | R |
| enforce_billing_charge_terminal_state | 0113:60 | trigger:billing_charge_terminal_state@billing_charges |  |
| enforce_deep_agent_event_sequence | 0033:267 | trigger:deep_agent_event_sequence@deep_agent_job_events |  |
| enforce_deep_agent_job_transition | 0033:141 | trigger:deep_agent_job_transition@deep_agent_jobs |  |
| enforce_deep_agent_parent_freeze | 0033:87 | trigger:deep_agent_parent_freeze@deep_agent_jobs |  |
| enforce_deep_agent_result_insert | 0033:227 | trigger:deep_agent_result_insert_guard@deep_agent_results |  |
| enforce_delegation_policy_insert_cas | 0064:80 | trigger:delegation_policy_insert_cas@delegation_policy_versions |  |
| enforce_eval_dataset_attestation | 0043:67 | trigger:eval_dataset_attestation_insert@eval_datasets |  |
| enforce_golden_eval_completion | 0036:143 | trigger:golden_eval_completion_guard@golden_eval_jobs |  |
| enforce_golden_eval_job_transition | 0036:108 | trigger:golden_eval_job_transition@golden_eval_jobs |  |
| enforce_graph_run_executable_digest | 0087:107 | trigger:graph_runs_executable_digest_guard@graph_runs |  |
| enforce_graph_run_execution_mode_immutable | 0036:12 | trigger:graph_run_execution_mode_immutable@graph_runs |  |
| enforce_graph_run_snapshot_immutability | 0027:4 | trigger:graph_run_snapshot_immutability@graph_runs |  |
| enforce_model_budget_first_settlement | 0026:46 | trigger:model_budget_first_settlement@model_budget_reservations |  |
| enforce_outer_run_retry_freeze | 0108:21 | trigger:outer_run_retry_freeze@graph_runs |  |
| enforce_promotion_maker_checker | 0038:585 | trigger:promotion_maker_checker@promotion_proposals |  |
| enforce_promotion_proposal_immutability | 0038:603 | trigger:promotion_proposal_immutability@promotion_proposals |  |
| enforce_sandbox_control_transition | 0107:113 | trigger:sandbox_control_requests_transition@sandbox_control_requests |  |
| enforce_sandbox_execution_transition | 0045:83 | trigger:sandbox_execution_transition@sandbox_executions |  |
| enforce_tenant_monthly_model_budget_settlement | 0111:52 | trigger:tenant_monthly_model_budget_first_settlement@tenant_monthly_model_budget_reservations |  |
| enforce_trajectory_sequence | 0030:78 | trigger:trajectory_sequence@agent_trajectory_events |  |
| f02_has_store_role | 0098:30 | called-by:f02_operation_dependencies_satisfied 외 49 |  |
| f02_operation_dependencies_satisfied | 0131:4 | si/api/operation_sessions.py:899 |  |
| f61_declaration_shape | 0106:22 | si/runtime/run_factory.py:95 |  |
| fence_manager_decision_head | 0139:861 | trigger:manager_decision_head_fence@agent_action_heads | R |
| fence_manager_responsibility_update | 0139:593 | trigger:manager_responsibility_update_fence@agent_responsibilities | R |
| fence_manager_source_publication | 0139:487 | trigger:manager_source_publication_fence@agent_manager_events | R |
| finalize_sandbox_execution_v2 | 0045:515 | si/sandbox/remote.py:344 |  |
| finish_intent_family_terminal | 0156:418 | trigger:accepted_intent_family_terminal@agent_accepted_intent_snapshots 외 1 | R |
| finish_manager_reassign_apply | 0155:273 | si/persistence/manager_instruction_conflict_repository.py:131 | R |
| guard_agent_grant_draft_immutability | 0029:28 | trigger:grant_applications_agent_draft_immutable@grant_applications |  |
| guard_approved_action_step_mutation | 0162:8 | trigger:approved_action_steps_guard@approved_action_steps |  |
| guard_declaration_content_append | 0128:237 | trigger:distributed_items_sealed@operation_template_items 외 1 |  |
| guard_distribution_header_insert | 0128:253 | trigger:distribution_header_seals_targets@declaration_distributions |  |
| guard_distribution_target_insert | 0128:289 | trigger:distribution_target_snapshot_guard@declaration_distribution_targets |  |
| guard_document_review_decision | 0136:210 | trigger:document_review_decision_guard@standard_revision_reviews |  |
| guard_document_source_insert | 0136:78 | trigger:document_source_verified@standard_document_sources |  |
| guard_executed_declaration_append | 0130:20 | trigger:executed_items_sealed@operation_template_items 외 1 |  |
| guard_graph_run_stop_audit | 0067:64 | trigger:graph_runs_stop_audit_guard@graph_runs |  |
| guard_hq_draft_update | 0127:81 | trigger:hq_draft_update_guard@hq_work_plan_drafts |  |
| guard_intent_family_terminal | 0156:404 | trigger:accepted_intent_family_current@agent_accepted_intent_snapshots 외 2 | R |
| guard_manager_case_reassign_hold | 0155:306 | trigger:manager_case_reassign_hold@manager_cases 외 1 | R |
| guard_manager_reassign_head_mutation | 0155:103 | trigger:manager_reassign_head_closed_writer@manager_reassign_heads | R |
| guard_operation_item_dependencies | 0131:74 | trigger:operation_session_items_dependencies@operation_session_items |  |
| guard_operation_session_declaration_pin | 0130:37 | trigger:operation_session_declaration_pin@operation_sessions |  |
| guard_operation_session_predecessor | 0133:24 | trigger:operation_session_predecessor_immutable@operation_sessions |  |
| guard_proactive_service_principal_transition | 0069:39 | trigger:proactive_service_principal_transition_guard@proactive_service_principals |  |
| initialize_soft_memory_retention_health | 0046:54 | trigger:initialize_soft_memory_retention_health@tenants |  |
| insert_eval_experiment_review | 0038:267 | si/evaluation/experiment_gate.py:305 |  |
| insert_eval_experiment_spec | 0038:204 | si/evaluation/experiment_gate.py:238 |  |
| link_manager_intent_candidate | 0156:278 | si/persistence/manager_intent_family_repository.py:125 | R |
| list_tick_tenants | 0039:4 | si/composition/config.py:254 |  |
| lock_brand_declaration_insert | 0127:14 | trigger:brand_declaration_scope_lock@operation_templates |  |
| lock_declaration_content | 0128:220 | si/api/operation_sessions.py:1340 |  |
| lock_manager_correlation | 0139:481 | si/persistence/manager_event_repository.py:50 | R |
| lock_proactive_service_principal | 0069:145 | si/runtime/automation_worker.py:25 |  |
| manager_acceptance_owner_lookup | 0140:316 | si/persistence/manager_intent_acceptance_repository.py:206 | R |
| manager_content_retention | 0139:161 | trigger:agent_content_retention@agent_conversation_contents | R |
| manager_conversation_member | 0139:116 | called-by:manager_acceptance_owner_lookup 외 6 | R |
| manager_conversation_owner | 0139:125 | policy:conversation_scope_insert@agent_conversation_stores 외 1 | R |
| manager_conversation_scope_complete | 0139:141 | trigger:agent_conversation_scope_complete@agent_conversations 외 1 | R |
| manager_conversation_update_guard | 0139:179 | trigger:agent_conversation_update_guard@agent_conversations | R |
| manager_conversation_visible | 0139:132 | called-by:reserve_manager_intent_correction 외 19 | R |
| manager_current_source_basis | 0139:1066 | si/persistence/manager_decision_repository.py:797 | R |
| manager_decision_envelope | 0139:956 | si/persistence/manager_decision_repository.py:227 | R |
| manager_intent_handoff_metadata | 0140:324 | si/persistence/manager_decision_repository.py:377 | R |
| manager_intent_visible | 0140:71 | policy:private_intent_owner@agent_intent_drafts 외 6 | R |
| manager_processing_update_guard | 0139:207 | trigger:agent_processing_update_guard@agent_message_processing | R |
| manager_reassign_value_hash | 0155:146 | called-by:record_manager_reassign_request 외 1 | R |
| manager_recheck_owner | 0153:62 | si/persistence/manager_wakeup_store.py:286 | R |
| manager_recurring_schedule_valid | 0169:2 | called-by:append_accepted_manager_responsibility 외 4 | R |
| manager_repository_scope_allowed | 0139:410 | called-by:manager_current_source_basis 외 30 | R |
| manager_responsibility_acceptance_lookup | 0170:134 | si/persistence/manager_intent_acceptance_repository.py:322 | R |
| manager_responsibility_handoff_metadata | 0170:142 | si/persistence/manager_decision_repository.py:365 | R |
| manager_responsibility_round_handoff_metadata | 0174:125 | si/persistence/manager_decision_repository.py:372 | R |
| manager_responsibility_round_owner | 0172:138 | si/persistence/manager_responsibility_round_store.py:129 | R |
| manager_round_child_owner | 0175:10 | si/persistence/manager_wakeup_store.py:289 | R |
| manager_round_child_source_event_targets | 0176:10 | si/persistence/manager_source_event_store.py:319 | R |
| manager_schedule_reply_targets | 0168:3 | si/persistence/manager_source_event_store.py:309 | R |
| manager_source_event_targets | 0151:14 | si/persistence/manager_source_event_store.py:316 | R |
| manager_worker_last_success | 0149:73 | si/persistence/manager_worker_heartbeat.py:50 | R |
| mark_sandbox_execute_submitted_v2 | 0045:417 | si/sandbox/remote.py:263 |  |
| prepare_eval_candidate_attestation | 0043:27 | trigger:eval_candidate_attestation_identity@eval_candidate_attestations |  |
| prepare_manager_reassign_apply | 0155:243 | si/persistence/manager_instruction_conflict_repository.py:130 | R |
| prepare_runtime_feedback_event | 0043:171 | trigger:runtime_feedback_identity@runtime_feedback_events |  |
| preserve_purge_approval | 0120:99 | trigger:governance_purge_approval_immutable@governance_purge_requests |  |
| project_consent_event | 0119:91 | trigger:consent_event_history_projection_trigger@consent_event_history |  |
| protect_product_consent_projection | 0119:111 | trigger:protect_product_consent_projection@consent_records |  |
| record_manager_reassign_request | 0155:175 | si/persistence/manager_instruction_conflict_repository.py:129 | R |
| record_manager_worker_heartbeat | 0172:250 | si/persistence/manager_worker_heartbeat.py:41 | R |
| record_sandbox_execution_attempt | 0045:209 | trigger:sandbox_execution_attempt_record@sandbox_executions |  |
| record_sandbox_teardown_v2 | 0045:463 | si/sandbox/remote.py:331 |  |
| recover_sandbox_execution_v2 | 0045:590 | si/sandbox/remote.py:361 |  |
| reject_agent_tool_authorization_mutation | 0029:83 | trigger:agent_tool_authorizations_immutable@agent_tool_authorizations |  |
| reject_append_only_mutation | 0030:5 | trigger:agent_trace_baselines_append_only@agent_trace_baselines 외 14 |  |
| reject_attendance_correction_mutation | 0054:150 | trigger:attendance_correction_request_append_only@attendance_corrections 외 1 |  |
| reject_billing_policy_mutation | 0115:162 | trigger:billing_policy_revisions_append_only@billing_policy_revisions 외 3 |  |
| reject_case_insert_into_frozen_eval_dataset | 0038:495 | trigger:eval_golden_cases_reject_frozen_dataset_insert@eval_golden_cases |  |
| reject_commercial_cost_mutation | 0116:158 | trigger:commercial_cost_evidence_append_only@commercial_cost_evidence 외 2 |  |
| reject_customer_case_evidence_mutation | 0055:280 | trigger:customer_case_evidence_append_only@customer_case_interactions 외 5 |  |
| reject_declaration_acknowledgement_mutation | 0128:59 | trigger:declaration_acknowledgements_immutable@declaration_acknowledgements |  |
| reject_deep_agent_delete | 0033:195 | trigger:deep_agent_jobs_no_delete@deep_agent_jobs 외 2 |  |
| reject_delegation_policy_mutation | 0064:138 | trigger:delegation_policy_versions_append_only@delegation_policy_versions |  |
| reject_dismissed_intent_acceptance | 0144:50 | trigger:accepted_snapshot_not_dismissed@agent_accepted_intent_snapshots | R |
| reject_f02_append_only_mutation | 0062:264 | trigger:operation_templates_append_only@operation_templates 외 6 |  |
| reject_f02_delete | 0062:276 | trigger:operation_sessions_no_delete@operation_sessions 외 1 |  |
| reject_f07_evidence_mutation | 0056:157 | trigger:f07_append_only@inventory_policies 외 6 |  |
| reject_f10_evidence_mutation | 0061:172 | trigger:f10_append_only@campaign_opportunities 외 4 |  |
| reject_governance_mutation | 0117:242 | trigger:consent_term_revisions_append_only@consent_term_revisions 외 9 |  |
| reject_grant_dossier_evidence_mutation | 0060:533 | trigger:grant_dossier_case_no_delete@grant_dossier_cases 외 9 |  |
| reject_hq_review_mutation | 0127:102 | trigger:hq_review_immutable@hq_work_plan_reviews 외 2 |  |
| reject_incident_history_mutation | 0058:259 | trigger:incident_history_append_only@incident_facts 외 3 |  |
| reject_inquiry_history_mutation | 0118:102 | trigger:inquiry_events_append_only@inquiry_events 외 1 |  |
| reject_manager_case_audit_mutation | 0051:221 | trigger:manager_case_event_append_only@manager_case_events 외 3 |  |
| reject_manager_event_mutation | 0139:500 | trigger:agent_manager_event_immutable@agent_manager_events 외 19 | R |
| reject_margin_observation_mutation | 0066:133 | trigger:margin_observation_append_only@margin_snapshots 외 2 |  |
| reject_offboarded_store_write | 0120:117 | trigger:store_offboarding_write_fence@users 외 22 |  |
| reject_pos_reconciliation_mutation | 0114:97 | trigger:pos_reconciliation_operations_append_only@pos_reconciliation_operations 외 1 |  |
| reject_proactive_service_principal_audit_mutation | 0069:109 | trigger:proactive_service_principal_audit_immutable@proactive_service_principal_audit |  |
| reject_purged_resource_restore | 0120:138 | trigger:purged_resource_restore_fence@users 외 22 |  |
| reject_sandbox_execution_attempt_mutation | 0045:66 | trigger:sandbox_execution_attempt_no_mutation@sandbox_execution_attempts |  |
| reject_sandbox_execution_delete | 0034:78 | trigger:sandbox_execution_no_delete@sandbox_executions |  |
| reject_schedule_proposal_mutation | 0059:109 | trigger:schedule_draft_versions_append_only@schedule_draft_versions 외 11 |  |
| reject_untrusted_labor_review_change | 0037:100 | trigger:labor_rate_set_review_service_role_only@labor_rate_set 외 1 |  |
| require_accepted_intent_bundle | 0170:437 | trigger:accepted_command_bundle@agent_intent_commands 외 4 | R |
| require_atomic_intent_correction_publication | 0156:382 | trigger:atomic_intent_correction_publication@agent_intent_publications | R |
| require_atomic_intent_family_candidate | 0156:368 | trigger:atomic_intent_family_candidate@agent_intent_drafts | R |
| require_atomic_intent_publication | 0140:122 | trigger:atomic_intent_publication@agent_intent_drafts | R |
| require_current_intent_family_head | 0156:178 | si/persistence/manager_intent_family_repository.py:213 | R |
| require_current_manager_policy | 0139:524 | si/persistence/manager_responsibility_repository.py:85 | R |
| require_distribution_target_set | 0128:320 | trigger:distribution_targets_atomic@declaration_distributions 외 1 |  |
| require_initial_intent_claim | 0140:79 | trigger:initial_intent_claim@agent_intent_drafts | R |
| require_intent_dismissal_binding | 0144:21 | trigger:intent_dismissal_binding@agent_intent_dismissals | R |
| require_intent_family_fence | 0156:105 | called-by:require_current_intent_family_head 외 4 | R |
| require_intent_family_sources | 0156:117 | called-by:require_current_intent_family_head 외 3 | R |
| require_intent_publication_integrity | 0143:111 | trigger:intent_publication_integrity@agent_intent_publications 외 2 | R |
| require_intent_revision_binding | 0169:166 | trigger:intent_revision_binding@agent_intent_revisions | R |
| require_manager_decision_proof | 0139:967 | called-by:append_manager_decision 외 11 | R |
| require_manager_head_selection | 0139:883 | trigger:manager_head_selection_required@agent_action_heads | R |
| require_manager_intent_case_snapshot | 0140:500 | trigger:accepted_case_snapshot@manager_cases | R |
| require_manager_interpretation_claim | 0169:28 | trigger:manager_interpretation_claim@agent_message_interpretations | R |
| require_manager_message_item_result | 0146:12 | trigger:manager_message_item_source@agent_manager_message_item_results | R |
| require_manager_message_run_request | 0140:1005 | trigger:manager_message_run_request@agent_manager_message_run_requests | R |
| require_manager_plan_result_claim | 0142:135 | trigger:manager_plan_result_claim@agent_manager_plan_results | R |
| require_manager_reassign_atomic_application | 0155:363 | trigger:manager_reassign_application_atomic@manager_reassign_heads | R |
| require_manager_reassign_current | 0155:153 | called-by:record_manager_reassign_request 외 1 | R |
| require_manager_responsibility_round_case | 0172:54 | trigger:responsibility_round_case@manager_cases | R |
| require_manager_work_evidence_source | 0169:120 | trigger:manager_work_evidence_source@agent_manager_work_evidence | R |
| require_new_promotion_experiment_evidence | 0038:529 | trigger:promotion_requires_experiment_evidence@promotion_proposals |  |
| require_purge_effect | 0120:52 | trigger:governance_purge_item_requires_effect@governance_purge_items |  |
| require_recheck_commitment | 0147:180 | trigger:manager_case_recheck_matches_ledger@manager_cases 외 1 | R |
| require_responsibility_command_audit | 0170:337 | trigger:manager_responsibility_requires_audit@agent_responsibilities | R |
| require_session_replacement_record | 0134:86 | trigger:session_replacement_required@operation_sessions |  |
| require_source_receipt_start | 0150:42 | trigger:source_receipt_start@agent_source_event_receipts | R |
| require_wakeup_claim_start | 0147:31 | trigger:wakeup_claim_start@agent_wakeup_claims | R |
| require_wakeup_commitment_binding | 0172:75 | trigger:wakeup_commitment_binding@agent_wakeup_commitments | R |
| reserve_manager_intent_correction | 0156:201 | si/persistence/manager_intent_family_repository.py:124 | R |
| restrict_approval_caller_update | 0159:35 | trigger:restrict_approval_caller_update@approval_requests |  |
| restrict_approval_envelope_update | 0057:112 | trigger:restrict_approval_envelope_update@approval_requests |  |
| restrict_customer_case_update | 0055:170 | trigger:restrict_customer_case_update@customer_cases |  |
| restrict_eval_dataset_mutation | 0043:93 | trigger:eval_dataset_restrict_update@eval_datasets 외 1 |  |
| restrict_grant_dossier_update | 0060:285 | trigger:restrict_grant_dossier_update@grant_dossier_cases |  |
| restrict_graph_run_store_update | 0015:408 | trigger:restrict_graph_run_store_update@graph_runs |  |
| restrict_incident_update | 0058:181 | trigger:restrict_incident_update@incidents |  |
| restrict_manager_case_update | 0151:78 | trigger:restrict_manager_case_update@manager_cases |  |
| restrict_manager_contact_approval_preview_update | 0157:54 | trigger:restrict_manager_contact_approval_preview_update@approval_requests | R |
| restrict_outbox_envelope_update | 0067:42 | trigger:restrict_outbox_envelope_update@outbox |  |
| restrict_product_proposal_update | 0015:338 | trigger:restrict_product_proposal_update@pending_writes |  |
| restrict_server_eval_run_mutation | 0043:124 | trigger:eval_runs_reject_server_evidence_mutation@eval_runs |  |
| restrict_soft_memory_approval | 0041:407 | trigger:restrict_soft_memory_approval@approval_requests |  |
| restrict_soft_memory_consent_update | 0041:452 | trigger:restrict_soft_memory_consent_update@consent_records |  |
| restrict_source_receipt_update | 0150:56 | trigger:source_receipt_transition@agent_source_event_receipts | R |
| restrict_staff_task_update | 0015:731 | trigger:restrict_staff_task_update@staff_tasks |  |
| restrict_wakeup_claim_update | 0158:19 | trigger:wakeup_claim_transition@agent_wakeup_claims | R |
| restrict_wakeup_commitment_update | 0145:69 | trigger:wakeup_commitment_close_only@agent_wakeup_commitments | R |
| retire_manager_message | 0139:345 | si/persistence/manager_message_processing.py:481 | R |
| schedule_current_employee | 0167:3 | called-by:schedule_vacancy_own_candidate 외 3 |  |
| schedule_current_manager | 0167:13 | policy:schedule_artifact_private_read@schedule_vacancy_artifacts 외 1 | R |
| schedule_vacancy_own_candidate | 0167:49 | si/api/schedules.py:1295 |  |
| schedule_vacancy_own_reviews | 0167:66 | si/api/schedules.py:4423 |  |
| select_manager_decision | 0139:1008 | si/persistence/manager_decision_repository.py:232 | R |
| storeos_checkpoint_current_tenant | 0028:37 | si/runtime/checkpointer.py:132 |  |
| storeos_checkpoint_thread_tenant | 0028:8 | si/runtime/checkpointer.py:131 |  |
| storeos_install_checkpoint_rls | 0028:67 | si/runtime/checkpointer.py:89 |  |
| valid_reviewed_contact_window | 0163:4 | ddl:tbl:manager_vacancy_contact_preparations 외 1 | R |
| validate_accepted_decision_handoff | 0142:8 | trigger:accepted_decision_handoff@agent_action_decisions | R |
| validate_attendance_correction_event_chain | 0054:84 | trigger:validate_attendance_correction_event_chain@attendance_correction_events |  |
| validate_eval_experiment_evidence_insert | 0038:307 | trigger:eval_experiment_evidence_server_derived@eval_experiment_evidence |  |
| validate_eval_experiment_review_actor | 0038:164 | trigger:eval_experiment_review_actor@eval_experiment_reviews |  |
| validate_eval_experiment_spec_actor | 0038:124 | trigger:eval_experiment_spec_actor@eval_experiment_specs |  |
| validate_grant_dossier_case_insert | 0060:246 | trigger:validate_grant_dossier_case_insert@grant_dossier_cases |  |
| validate_grant_dossier_evidence_insert | 0060:390 | trigger:validate_grant_dossier_evidence_insert@grant_dossier_answers 외 7 |  |
| validate_manager_business_capability_binding | 0171:7 | trigger:manager_business_capability_binding@agent_action_decisions | R |
| validate_manager_case_child_scope | 0051:126 | trigger:validate_manager_case_event_scope@manager_case_events 외 1 |  |
| validate_manager_contact_availability_observation | 0166:53 | trigger:manager_contact_availability_exact@manager_vacancy_contact_availability_observations | R |
| validate_manager_contact_receipt | 0166:111 | trigger:manager_contact_receipt_exact@manager_vacancy_contact_receipts | R |
| validate_manager_contact_runtime_link | 0165:17 | trigger:manager_vacancy_contact_runtime_links_exact_binding@manager_vacancy_contact_runtime_links | R |
| validate_manager_decision_binding | 0139:811 | trigger:manager_decision_binding@agent_action_decisions | R |
| validate_margin_observation_insert | 0086:17 | trigger:validate_margin_snapshot_insert@margin_snapshots 외 1 |  |
| validate_operation_session_item_update | 0062:340 | trigger:operation_session_items_contract@operation_session_items |  |
| validate_operation_session_update | 0132:7 | trigger:operation_sessions_cas@operation_sessions |  |
| validate_product_consent_event | 0125:46 | trigger:validate_product_consent_event@consent_event_history |  |
| validate_replacement_publication | 0135:24 | trigger:session_replacement_publication_binding@operation_session_replacements |  |
| validate_responsibility_command_binding | 0139:641 | trigger:manager_responsibility_command_binding@agent_responsibility_commands | R |
| validate_responsibility_decision_handoff | 0170:239 | trigger:responsibility_decision_handoff@agent_action_decisions | R |
| validate_round_decision_handoff | 0177:17 | trigger:round_decision_handoff@agent_action_decisions | R |
| validate_schedule_cycle_update | 0160:19 | trigger:schedule_cycle_cas_only@schedule_cycles |  |
| validate_session_replacement | 0134:47 | trigger:session_replacement_identity@operation_session_replacements |  |
| verify_distribution_target_set | 0128:303 | called-by:require_distribution_target_set |  |

## 부록 C. 트리거 정의 전수 (245개)

정적 `CREATE TRIGGER` 232개와 DO 블록 13개이다. '발화 가능 n/m'은 DO 블록이 붙은 표 m개 중 쓰기가 있는 표가 n개라는 뜻이다. R은 REDESIGN이다.

| 이름 | 표 | 함수 | 생성 | 상태 | R |
|---|---|---|---|---|---|
| restrict_product_proposal_update | pending_writes | restrict_product_proposal_update | 0015:404 | 발화 가능 |  |
| restrict_graph_run_store_update | graph_runs | restrict_graph_run_store_update | 0015:425 | 발화 가능 |  |
| restrict_approval_envelope_update | approval_requests | restrict_approval_envelope_update | 0015:455 | 발화 가능 |  |
| restrict_staff_task_update | staff_tasks | restrict_staff_task_update | 0015:752 | 발화 가능 |  |
| restrict_outbox_envelope_update | outbox | restrict_outbox_envelope_update | 0016:58 | 발화 가능 |  |
| model_budget_first_settlement | model_budget_reservations | enforce_model_budget_first_settlement | 0026:56 | 발화 가능 |  |
| graph_run_snapshot_immutability | graph_runs | enforce_graph_run_snapshot_immutability | 0027:18 | 발화 가능 |  |
| grant_applications_agent_draft_immutable | grant_applications | guard_agent_grant_draft_immutability | 0029:47 | 발화 가능 |  |
| agent_tool_authorizations_immutable | agent_tool_authorizations | reject_agent_tool_authorization_mutation | 0029:90 | 발화 가능 |  |
| agent_trace_baselines_append_only | agent_trace_baselines | reject_append_only_mutation | 0030:25 | 발화 가능 |  |
| trajectory_sequence | agent_trajectory_events | enforce_trajectory_sequence | 0030:97 | 발화 가능 |  |
| trajectory_append_only | agent_trajectory_events | reject_append_only_mutation | 0030:100 | 발화 가능 |  |
| runtime_canary_assignment_append_only | runtime_canary_assignments | reject_append_only_mutation | 0030:160 | 발화 가능 |  |
| runtime_canary_evidence_append_only | runtime_canary_evidence | reject_append_only_mutation | 0030:192 | 발화 가능 |  |
| eval_golden_cases_append_only | eval_golden_cases | reject_append_only_mutation | 0030:264 | 발화 가능 |  |
| eval_case_results_append_only | eval_case_results | reject_append_only_mutation | 0030:267 | 발화 가능 |  |
| eval_run_evidence_append_only | eval_run_evidence | reject_append_only_mutation | 0030:270 | 발화 가능 |  |
| restrict_soft_memory_update | agent_soft_memories | restrict_soft_memory_update | 0031:132 | 발화 불가 |  |
| soft_memory_event_append_only | agent_soft_memory_events | reject_soft_memory_event_mutation | 0031:143 | 발화 불가 |  |
| deep_agent_parent_freeze | deep_agent_jobs | enforce_deep_agent_parent_freeze | 0033:137 | 발화 가능 |  |
| deep_agent_job_transition | deep_agent_jobs | enforce_deep_agent_job_transition | 0033:191 | 발화 가능 |  |
| deep_agent_jobs_no_delete | deep_agent_jobs | reject_deep_agent_delete | 0033:202 | 발화 가능 |  |
| deep_agent_result_insert_guard | deep_agent_results | enforce_deep_agent_result_insert | 0033:241 | 발화 가능 |  |
| deep_agent_results_append_only | deep_agent_results | reject_deep_agent_delete | 0033:244 | 발화 가능 |  |
| deep_agent_event_sequence | deep_agent_job_events | enforce_deep_agent_event_sequence | 0033:285 | 발화 가능 |  |
| deep_agent_job_events_append_only | deep_agent_job_events | reject_deep_agent_delete | 0033:288 | 발화 가능 |  |
| sandbox_execution_transition | sandbox_executions | enforce_sandbox_execution_transition | 0034:74 | 발화 가능 |  |
| sandbox_execution_no_delete | sandbox_executions | reject_sandbox_execution_delete | 0034:85 | 발화 가능 |  |
| runtime_canary_evidence_consumption_append_only | runtime_canary_evidence_consumptions | reject_append_only_mutation | 0035:26 | 발화 가능 |  |
| graph_run_execution_mode_immutable | graph_runs | enforce_graph_run_execution_mode_immutable | 0036:22 | 발화 가능 |  |
| eval_golden_case_scopes_append_only | eval_golden_case_scopes | reject_append_only_mutation | 0036:43 | 발화 가능 |  |
| golden_eval_job_transition | golden_eval_jobs | enforce_golden_eval_job_transition | 0036:139 | 발화 가능 |  |
| golden_eval_completion_guard | golden_eval_jobs | enforce_golden_eval_completion | 0036:169 | 발화 가능 |  |
| golden_eval_jobs_no_delete | golden_eval_jobs | reject_append_only_mutation | 0036:172 | 발화 가능 |  |
| labor_rate_set_review_service_role_only | labor_rate_set | reject_untrusted_labor_review_change | 0037:129 | 발화 가능 |  |
| holiday_calendar_review_service_role_only | holiday_calendar | reject_untrusted_labor_review_change | 0037:133 | 발화 가능 |  |
| eval_experiment_specs_append_only | eval_experiment_specs | reject_append_only_mutation | 0038:110 | 발화 가능 |  |
| eval_experiment_evidence_append_only | eval_experiment_evidence | reject_append_only_mutation | 0038:113 | 발화 가능 |  |
| eval_experiment_reviews_append_only | eval_experiment_reviews | reject_append_only_mutation | 0038:116 | 발화 가능 |  |
| eval_experiment_spec_actor | eval_experiment_specs | validate_eval_experiment_spec_actor | 0038:160 | 발화 가능 |  |
| eval_experiment_review_actor | eval_experiment_reviews | validate_eval_experiment_review_actor | 0038:200 | 발화 가능 |  |
| eval_experiment_evidence_server_derived | eval_experiment_evidence | validate_eval_experiment_evidence_insert | 0038:491 | 발화 가능 |  |
| eval_golden_cases_reject_frozen_dataset_insert | eval_golden_cases | reject_case_insert_into_frozen_eval_dataset | 0038:512 | 발화 가능 |  |
| promotion_requires_experiment_evidence | promotion_proposals | require_new_promotion_experiment_evidence | 0038:581 | 발화 가능 |  |
| promotion_maker_checker | promotion_proposals | enforce_promotion_maker_checker | 0038:599 | 발화 가능 |  |
| promotion_proposal_immutability | promotion_proposals | enforce_promotion_proposal_immutability | 0038:641 | 발화 가능 |  |
| restrict_soft_memory_approval | approval_requests | restrict_soft_memory_approval | 0041:448 | 발화 가능 |  |
| restrict_soft_memory_consent_update | consent_records | restrict_soft_memory_consent_update | 0041:478 | 발화 가능 |  |
| eval_candidate_attestation_identity | eval_candidate_attestations | prepare_eval_candidate_attestation | 0043:55 | 발화 가능 |  |
| eval_candidate_attestations_append_only | eval_candidate_attestations | reject_append_only_mutation | 0043:58 | 발화 가능 |  |
| eval_dataset_attestation_insert | eval_datasets | enforce_eval_dataset_attestation | 0043:114 | 발화 가능 |  |
| eval_dataset_restrict_update | eval_datasets | restrict_eval_dataset_mutation | 0043:117 | 발화 가능 |  |
| eval_dataset_reject_delete | eval_datasets | restrict_eval_dataset_mutation | 0043:120 | 발화 가능 |  |
| eval_runs_reject_server_evidence_mutation | eval_runs | restrict_server_eval_run_mutation | 0043:137 | 발화 가능 |  |
| runtime_feedback_identity | runtime_feedback_events | prepare_runtime_feedback_event | 0043:218 | 발화 가능 |  |
| runtime_feedback_events_append_only | runtime_feedback_events | reject_append_only_mutation | 0043:221 | 발화 가능 |  |
| sandbox_execution_attempt_no_mutation | sandbox_execution_attempts | reject_sandbox_execution_attempt_mutation | 0045:73 | 발화 가능 |  |
| sandbox_execution_attempt_record | sandbox_executions | record_sandbox_execution_attempt | 0045:228 | 발화 가능 |  |
| initialize_soft_memory_retention_health | tenants | initialize_soft_memory_retention_health | 0046:70 | 발화 가능 |  |
| inner_model_result_first_completion | inner_model_results | enforce_inner_model_result_immutability | 0047:56 | 발화 불가 |  |
| validate_manager_case_event_scope | manager_case_events | validate_manager_case_child_scope | 0051:145 | 발화 가능 |  |
| validate_manager_case_link_scope | manager_case_links | validate_manager_case_child_scope | 0051:148 | 발화 가능 |  |
| restrict_manager_case_update | manager_cases | restrict_manager_case_update | 0051:217 | 발화 가능 |  |
| manager_case_event_append_only | manager_case_events | reject_manager_case_audit_mutation | 0051:231 | 발화 가능 |  |
| manager_case_link_append_only | manager_case_links | reject_manager_case_audit_mutation | 0051:234 | 발화 가능 |  |
| graph_runs_executable_digest_guard | graph_runs | enforce_graph_run_executable_digest | 0052:146 | 발화 가능 |  |
| validate_attendance_correction_event_chain | attendance_correction_events | validate_attendance_correction_event_chain | 0054:161 | 발화 가능 |  |
| attendance_correction_request_append_only | attendance_corrections | reject_attendance_correction_mutation | 0054:164 | 발화 가능 |  |
| attendance_correction_event_append_only | attendance_correction_events | reject_attendance_correction_mutation | 0054:167 | 발화 가능 |  |
| restrict_customer_case_update | customer_cases | restrict_customer_case_update | 0055:276 | 발화 가능 |  |
| approved_action_steps_guard | approved_action_steps | guard_approved_action_step_mutation | 0057:204 | 발화 가능 |  |
| restrict_incident_update | incidents | restrict_incident_update | 0058:255 | 발화 가능 |  |
| schedule_draft_versions_append_only | schedule_draft_versions | reject_schedule_proposal_mutation | 0059:157 | 발화 가능 |  |
| schedule_vacancies_append_only | schedule_vacancies | reject_schedule_proposal_mutation | 0059:160 | 발화 가능 |  |
| schedule_cycle_cas_only | schedule_cycles | validate_schedule_cycle_update | 0059:163 | 발화 가능 |  |
| validate_grant_dossier_case_insert | grant_dossier_cases | validate_grant_dossier_case_insert | 0060:281 | 발화 가능 |  |
| restrict_grant_dossier_update | grant_dossier_cases | restrict_grant_dossier_update | 0060:386 | 발화 가능 |  |
| grant_dossier_case_no_delete | grant_dossier_cases | reject_grant_dossier_evidence_mutation | 0060:544 | 발화 가능 |  |
| operation_templates_append_only | operation_templates | reject_f02_append_only_mutation | 0062:438 | 발화 가능 |  |
| operation_template_items_append_only | operation_template_items | reject_f02_append_only_mutation | 0062:441 | 발화 가능 |  |
| operation_item_evidence_append_only | operation_item_evidence | reject_f02_append_only_mutation | 0062:444 | 발화 가능 |  |
| operation_session_audit_append_only | operation_session_audit_events | reject_f02_append_only_mutation | 0062:447 | 발화 가능 |  |
| operation_notification_previews_append_only | operation_notification_previews | reject_f02_append_only_mutation | 0062:450 | 발화 가능 |  |
| operation_sessions_no_delete | operation_sessions | reject_f02_delete | 0062:453 | 발화 가능 |  |
| operation_session_items_no_delete | operation_session_items | reject_f02_delete | 0062:456 | 발화 가능 |  |
| operation_sessions_cas | operation_sessions | validate_operation_session_update | 0062:459 | 발화 가능 |  |
| operation_session_items_contract | operation_session_items | validate_operation_session_item_update | 0062:462 | 발화 가능 |  |
| schedule_availability_versions_append_only | schedule_availability_versions | reject_schedule_proposal_mutation | 0063:116 | 발화 가능 |  |
| schedule_vacancy_artifacts_append_only | schedule_vacancy_artifacts | reject_schedule_proposal_mutation | 0063:119 | 발화 가능 |  |
| schedule_approval_preparations_append_only | schedule_approval_preparations | reject_schedule_proposal_mutation | 0063:122 | 발화 가능 |  |
| delegation_policy_insert_cas | delegation_policy_versions | enforce_delegation_policy_insert_cas | 0064:150 | 발화 가능 |  |
| delegation_revocation_insert_cas | delegation_policy_revocations | enforce_delegation_revocation_insert_cas | 0064:153 | 발화 불가 |  |
| delegation_policy_versions_append_only | delegation_policy_versions | reject_delegation_policy_mutation | 0064:156 | 발화 가능 |  |
| delegation_policy_revocations_append_only | delegation_policy_revocations | reject_delegation_policy_mutation | 0064:159 | 발화 불가 |  |
| validate_margin_snapshot_insert | margin_snapshots | validate_margin_observation_insert | 0066:126 | 발화 가능 |  |
| validate_margin_exception_insert | margin_exceptions | validate_margin_observation_insert | 0066:129 | 발화 가능 |  |
| graph_runs_stop_audit_guard | graph_runs | guard_graph_run_stop_audit | 0067:104 | 발화 가능 |  |
| schedule_approval_runtime_links_append_only | schedule_approval_runtime_links | reject_schedule_proposal_mutation | 0068:101 | 발화 가능 |  |
| schedule_confirmations_append_only | schedule_confirmations | reject_schedule_proposal_mutation | 0068:104 | 발화 가능 |  |
| proactive_service_principal_transition_guard | proactive_service_principals | guard_proactive_service_principal_transition | 0069:118 | 발화 가능 |  |
| proactive_service_principal_audit_append | proactive_service_principals | audit_proactive_service_principal_transition | 0069:122 | 발화 가능 |  |
| proactive_service_principal_audit_immutable | proactive_service_principal_audit | reject_proactive_service_principal_audit_mutation | 0069:126 | 발화 가능 |  |
| sandbox_control_requests_transition | sandbox_control_requests | enforce_sandbox_control_transition | 0107:147 | 발화 가능 |  |
| outer_run_retry_freeze | graph_runs | enforce_outer_run_retry_freeze | 0108:39 | 발화 가능 |  |
| tenant_monthly_model_budget_first_settlement | tenant_monthly_model_budget_reservations | enforce_tenant_monthly_model_budget_settlement | 0111:74 | 발화 가능 |  |
| billing_charge_terminal_state | billing_charges | enforce_billing_charge_terminal_state | 0113:87 | 발화 가능 |  |
| pos_reconciliation_operations_append_only | pos_reconciliation_operations | reject_pos_reconciliation_mutation | 0114:108 | 발화 가능 |  |
| pos_reconciliation_links_append_only | pos_reconciliation_links | reject_pos_reconciliation_mutation | 0114:111 | 발화 가능 |  |
| billing_policy_revisions_append_only | billing_policy_revisions | reject_billing_policy_mutation | 0115:173 | 발화 가능 |  |
| billing_store_lifecycle_events_append_only | billing_store_lifecycle_events | reject_billing_policy_mutation | 0115:176 | 발화 가능 |  |
| billing_period_charge_inputs_append_only | billing_period_charge_inputs | reject_billing_policy_mutation | 0115:179 | 발화 가능 |  |
| commercial_cost_evidence_append_only | commercial_cost_evidence | reject_commercial_cost_mutation | 0116:169 | 발화 가능 |  |
| commercial_cost_allocations_append_only | commercial_cost_allocations | reject_commercial_cost_mutation | 0116:172 | 발화 가능 |  |
| commercial_cost_reports_append_only | commercial_cost_reports | reject_commercial_cost_mutation | 0116:175 | 발화 가능 |  |
| consent_event_history_projection_trigger | consent_event_history | project_consent_event | 0117:85 | 발화 가능 |  |
| consent_term_revisions_append_only | consent_term_revisions | reject_governance_mutation | 0117:313 | 발화 가능 |  |
| consent_event_history_append_only | consent_event_history | reject_governance_mutation | 0117:316 | 발화 가능 |  |
| store_offboarding_events_append_only | store_offboarding_events | reject_governance_mutation | 0117:319 | 발화 가능 |  |
| store_offboarding_manifest_items_append_only | store_offboarding_manifest_items | reject_governance_mutation | 0117:322 | 발화 가능 |  |
| governance_purge_tombstones_append_only | governance_purge_tombstones | reject_governance_mutation | 0117:325 | 발화 가능 |  |
| governance_purge_reconciliations_append_only | governance_purge_reconciliations | reject_governance_mutation | 0117:328 | 발화 가능 |  |
| inquiry_events_append_only | inquiry_events | reject_inquiry_history_mutation | 0118:118 | 발화 가능 |  |
| inquiry_messages_append_only | inquiry_messages | reject_inquiry_history_mutation | 0118:122 | 발화 가능 |  |
| validate_product_consent_event | consent_event_history | validate_product_consent_event | 0119:88 | 발화 가능 |  |
| protect_product_consent_projection | consent_records | protect_product_consent_projection | 0119:125 | 발화 가능 |  |
| governance_purge_effects_append_only | governance_purge_effects | reject_governance_mutation | 0120:40 | 발화 가능 |  |
| okf_purge_receipts_append_only | okf_purge_receipts | reject_governance_mutation | 0120:42 | 발화 가능 |  |
| governance_purge_item_requires_effect | governance_purge_items | require_purge_effect | 0120:96 | 발화 가능 |  |
| governance_purge_approval_immutable | governance_purge_requests | preserve_purge_approval | 0120:112 | 발화 가능 |  |
| immutable_collection_authorization | billing_collection_authorizations | reject_billing_policy_mutation | 0121:29 | 발화 가능 |  |
| okf_purge_admissions_append_only | okf_purge_admissions | reject_governance_mutation | 0126:36 | 발화 가능 |  |
| okf_purge_admission_receipts_append_only | okf_purge_admission_receipts | reject_governance_mutation | 0126:38 | 발화 가능 |  |
| brand_declaration_scope_lock | operation_templates | lock_brand_declaration_insert | 0127:20 | 발화 가능 |  |
| hq_draft_update_guard | hq_work_plan_drafts | guard_hq_draft_update | 0127:99 | 발화 가능 |  |
| hq_review_immutable | hq_work_plan_reviews | reject_hq_review_mutation | 0127:107 | 발화 가능 |  |
| hq_publication_immutable | hq_work_plan_publications | reject_hq_review_mutation | 0127:109 | 발화 가능 |  |
| declaration_acknowledgements_immutable | declaration_acknowledgements | reject_declaration_acknowledgement_mutation | 0128:64 | 발화 가능 |  |
| distributed_items_sealed | operation_template_items | guard_declaration_content_append | 0128:248 | 발화 가능 |  |
| distributed_gates_sealed | work_plan_gates | guard_declaration_content_append | 0128:250 | 발화 가능 |  |
| distribution_header_seals_targets | declaration_distributions | guard_distribution_header_insert | 0128:271 | 발화 가능 |  |
| distribution_header_immutable | declaration_distributions | reject_f02_append_only_mutation | 0128:273 | 발화 가능 |  |
| distribution_target_snapshot_guard | declaration_distribution_targets | guard_distribution_target_insert | 0128:300 | 발화 가능 |  |
| distribution_targets_atomic | declaration_distributions | require_distribution_target_set | 0128:336 | 발화 가능 |  |
| distribution_target_changes_atomic | declaration_distribution_targets | require_distribution_target_set | 0128:338 | 발화 가능 |  |
| work_plan_gates_immutable | work_plan_gates | reject_f02_append_only_mutation | 0128:347 | 발화 가능 |  |
| executed_items_sealed | operation_template_items | guard_executed_declaration_append | 0130:32 | 발화 가능 |  |
| executed_gates_sealed | work_plan_gates | guard_executed_declaration_append | 0130:34 | 발화 가능 |  |
| operation_session_declaration_pin | operation_sessions | guard_operation_session_declaration_pin | 0130:54 | 발화 가능 |  |
| operation_session_items_dependencies | operation_session_items | guard_operation_item_dependencies | 0131:92 | 발화 가능 |  |
| operation_session_predecessor_immutable | operation_sessions | guard_operation_session_predecessor | 0133:32 | 발화 가능 |  |
| session_replacement_immutable | operation_session_replacements | reject_hq_review_mutation | 0134:44 | 발화 가능 |  |
| session_replacement_identity | operation_session_replacements | validate_session_replacement | 0134:83 | 발화 가능 |  |
| session_replacement_required | operation_sessions | require_session_replacement_record | 0134:113 | 발화 가능 |  |
| session_replacement_publication_binding | operation_session_replacements | validate_replacement_publication | 0135:42 | 발화 가능 |  |
| document_source_verified | standard_document_sources | guard_document_source_insert | 0136:99 | 발화 가능 |  |
| document_review_decision_guard | standard_revision_reviews | guard_document_review_decision | 0136:224 | 발화 가능 |  |
| agent_conversation_scope_complete | agent_conversations | manager_conversation_scope_complete | 0139:154 | 발화 가능 | R |
| agent_conversation_stores_complete | agent_conversation_stores | manager_conversation_scope_complete | 0139:157 | 발화 가능 | R |
| agent_content_retention | agent_conversation_contents | manager_content_retention | 0139:173 | 발화 가능 | R |
| agent_conversation_update_guard | agent_conversations | manager_conversation_update_guard | 0139:202 | 발화 가능 | R |
| agent_processing_update_guard | agent_message_processing | manager_processing_update_guard | 0139:281 | 발화 가능 | R |
| manager_source_publication_fence | agent_manager_events | fence_manager_source_publication | 0139:494 | 발화 가능 | R |
| agent_manager_event_immutable | agent_manager_events | reject_manager_event_mutation | 0139:503 | 발화 가능 | R |
| manager_responsibility_update_fence | agent_responsibilities | fence_manager_responsibility_update | 0139:616 | 발화 가능 | R |
| manager_responsibility_command_binding | agent_responsibility_commands | validate_responsibility_command_binding | 0139:658 | 발화 가능 | R |
| manager_responsibility_command_immutable | agent_responsibility_commands | reject_manager_event_mutation | 0139:660 | 발화 가능 | R |
| manager_responsibility_requires_audit | agent_responsibilities | require_responsibility_command_audit | 0139:700 | 발화 가능 | R |
| manager_decision_binding | agent_action_decisions | validate_manager_decision_binding | 0174:35 | 발화 가능 | R |
| manager_decision_immutable | agent_action_decisions | reject_manager_event_mutation | 0139:856 | 발화 가능 | R |
| manager_selection_immutable | agent_decision_selections | reject_manager_event_mutation | 0139:858 | 발화 가능 | R |
| manager_decision_head_fence | agent_action_heads | fence_manager_decision_head | 0139:881 | 발화 가능 | R |
| manager_head_selection_required | agent_action_heads | require_manager_head_selection | 0139:901 | 발화 가능 | R |
| manager_decision_key_change_fence | manager_decision_signing_keys | fence_manager_decision_key_change | 0139:950 | scripts 전용 | R |
| initial_intent_claim | agent_intent_drafts | require_initial_intent_claim | 0140:93 | 발화 가능 | R |
| intent_revision_binding | agent_intent_revisions | require_intent_revision_binding | 0140:120 | 발화 가능 | R |
| atomic_intent_publication | agent_intent_drafts | require_atomic_intent_publication | 0140:139 | 발화 가능 | R |
| intent_publication_integrity | agent_intent_publications | require_intent_publication_integrity | 0140:175 | 발화 가능 | R |
| intent_publication_item_integrity | agent_intent_publication_items | require_intent_publication_integrity | 0140:177 | 발화 가능 | R |
| accepted_decision_handoff | agent_action_decisions | validate_accepted_decision_handoff | 0140:428 | 발화 가능 | R |
| accepted_command_bundle | agent_intent_commands | require_accepted_intent_bundle | 0140:494 | 발화 가능 | R |
| accepted_snapshot_bundle | agent_accepted_intent_snapshots | require_accepted_intent_bundle | 0140:496 | 발화 가능 | R |
| accepted_link_bundle | agent_accepted_intent_links | require_accepted_intent_bundle | 0140:498 | 발화 가능 | R |
| accepted_case_snapshot | manager_cases | require_manager_intent_case_snapshot | 0140:512 | 발화 가능 | R |
| manager_business_capability_binding | agent_action_decisions | validate_manager_business_capability_binding | 0140:577 | 발화 가능 | R |
| manager_interpretation_claim | agent_message_interpretations | require_manager_interpretation_claim | 0140:705 | 발화 가능 | R |
| manager_work_evidence_source | agent_manager_work_evidence | require_manager_work_evidence_source | 0140:800 | 발화 가능 | R |
| manager_plan_result_claim | agent_manager_plan_results | require_manager_plan_result_claim | 0140:949 | 발화 가능 | R |
| manager_message_run_request | agent_manager_message_run_requests | require_manager_message_run_request | 0140:1049 | 발화 가능 | R |
| manager_message_item_source | agent_manager_message_item_results | require_manager_message_item_result | 0143:93 | 발화 가능 | R |
| immutable_message_item_result | agent_manager_message_item_results | reject_manager_event_mutation | 0143:104 | 발화 가능 | R |
| mixed_message_item_publication | agent_manager_message_item_results | require_intent_publication_integrity | 0143:163 | 발화 가능 | R |
| intent_dismissal_binding | agent_intent_dismissals | require_intent_dismissal_binding | 0144:35 | 발화 가능 | R |
| intent_dismissal_immutable | agent_intent_dismissals | reject_manager_event_mutation | 0144:37 | 발화 가능 | R |
| accepted_snapshot_not_dismissed | agent_accepted_intent_snapshots | reject_dismissed_intent_acceptance | 0144:59 | 발화 가능 | R |
| wakeup_commitment_binding | agent_wakeup_commitments | require_wakeup_commitment_binding | 0145:65 | 발화 가능 | R |
| wakeup_commitment_close_only | agent_wakeup_commitments | restrict_wakeup_commitment_update | 0145:88 | 발화 가능 | R |
| manager_case_cancels_monitoring_wakeup | manager_cases | cancel_wakeups_when_case_leaves_monitoring | 0145:105 | 발화 가능 | R |
| wakeup_claim_start | agent_wakeup_claims | require_wakeup_claim_start | 0147:45 | 발화 가능 | R |
| wakeup_claim_transition | agent_wakeup_claims | restrict_wakeup_claim_update | 0147:82 | 발화 가능 | R |
| manager_case_recheck_matches_ledger | manager_cases | require_recheck_commitment | 0147:194 | 발화 가능 | R |
| source_receipt_start | agent_source_event_receipts | require_source_receipt_start | 0150:52 | 발화 가능 | R |
| source_receipt_transition | agent_source_event_receipts | restrict_source_receipt_update | 0150:103 | 발화 가능 | R |
| manager_case_source_wait_matches_ledger | manager_cases | require_recheck_commitment | 0151:168 | 발화 가능 | R |
| reassign_request_append_only | manager_reassign_requests | reject_manager_case_audit_mutation | 0155:98 | 발화 가능 | R |
| reassign_audit_append_only | manager_reassign_audit | reject_manager_case_audit_mutation | 0155:100 | 발화 가능 | R |
| manager_reassign_head_closed_writer | manager_reassign_heads | guard_manager_reassign_head_mutation | 0155:143 | 발화 가능 | R |
| manager_case_reassign_hold | manager_cases | guard_manager_case_reassign_hold | 0155:357 | 발화 가능 | R |
| manager_case_assignment_hold | manager_case_events | guard_manager_case_reassign_hold | 0155:359 | 발화 가능 | R |
| manager_reassign_application_atomic | manager_reassign_heads | require_manager_reassign_atomic_application | 0155:379 | 발화 가능 | R |
| atomic_intent_family_candidate | agent_intent_drafts | require_atomic_intent_family_candidate | 0156:379 | 발화 가능 | R |
| atomic_intent_correction_publication | agent_intent_publications | require_atomic_intent_correction_publication | 0156:401 | 발화 가능 | R |
| accepted_intent_family_current | agent_accepted_intent_snapshots | guard_intent_family_terminal | 0156:413 | 발화 가능 | R |
| dismissed_intent_family_current | agent_intent_dismissals | guard_intent_family_terminal | 0156:415 | 발화 가능 | R |
| accepted_intent_family_terminal | agent_accepted_intent_snapshots | finish_intent_family_terminal | 0156:436 | 발화 가능 | R |
| dismissed_intent_family_terminal | agent_intent_dismissals | finish_intent_family_terminal | 0156:438 | 발화 가능 | R |
| restrict_manager_contact_approval_preview_update | approval_requests | restrict_manager_contact_approval_preview_update | 0157:71 | 발화 가능 | R |
| restrict_approval_caller_update | approval_requests | restrict_approval_caller_update | 0159:52 | 발화 가능 |  |
| schedule_participant_acknowledgements_immutable | schedule_participant_acknowledgements | reject_schedule_proposal_mutation | 0161:61 | 발화 가능 |  |
| manager_vacancy_contact_preparations_append_only | manager_vacancy_contact_preparations | reject_schedule_proposal_mutation | 0164:79 | 발화 가능 | R |
| manager_vacancy_contact_runtime_links_exact_binding | manager_vacancy_contact_runtime_links | validate_manager_contact_runtime_link | 0165:40 | 발화 가능 | R |
| manager_vacancy_contact_runtime_links_append_only | manager_vacancy_contact_runtime_links | reject_schedule_proposal_mutation | 0165:43 | 발화 가능 | R |
| manager_contact_availability_exact | manager_vacancy_contact_availability_observations | validate_manager_contact_availability_observation | 0166:86 | 발화 가능 | R |
| manager_contact_availability_immutable | manager_vacancy_contact_availability_observations | reject_schedule_proposal_mutation | 0166:88 | 발화 가능 | R |
| manager_contact_receipt_exact | manager_vacancy_contact_receipts | validate_manager_contact_receipt | 0166:192 | 발화 가능 | R |
| manager_contact_receipt_immutable | manager_vacancy_contact_receipts | reject_schedule_proposal_mutation | 0166:194 | 발화 가능 | R |
| responsibility_decision_handoff | agent_action_decisions | validate_responsibility_decision_handoff | 0170:275 | 발화 가능 | R |
| accepted_responsibility_snapshot_bundle | agent_accepted_responsibility_snapshots | require_accepted_intent_bundle | 0170:530 | 발화 가능 | R |
| accepted_responsibility_link_bundle | agent_accepted_responsibility_links | require_accepted_intent_bundle | 0170:532 | 발화 가능 | R |
| accepted_responsibility_family_current | agent_accepted_responsibility_snapshots | guard_intent_family_terminal | 0170:534 | 발화 가능 | R |
| responsibility_round_immutable | agent_responsibility_rounds | reject_manager_event_mutation | 0172:41 | 발화 가능 | R |
| responsibility_round_case | manager_cases | require_manager_responsibility_round_case | 0172:68 | 발화 가능 | R |
| round_decision_handoff | agent_action_decisions | validate_round_decision_handoff | 0174:119 | 발화 가능 | R |
| customer_case_evidence_append_only | 6개 테이블(DO 블록) | reject_customer_case_evidence_mutation | 0055:291 | 발화 가능 |  |
| f07_append_only | 6개 테이블(DO 블록) | reject_f07_evidence_mutation | 0056:169 | 발화 가능 |  |
| incident_history_append_only | 5개 테이블(DO 블록) | reject_incident_history_mutation | 0058:271 | 발화 가능 4/5 |  |
| validate_grant_dossier_evidence_insert | 8개 테이블(DO 블록) | validate_grant_dossier_evidence_insert | 0060:514 | 발화 가능 |  |
| grant_dossier_evidence_append_only | 9개 테이블(DO 블록) | reject_grant_dossier_evidence_mutation | 0060:548 | 발화 가능 |  |
| f10_append_only | 4개 테이블(DO 블록) | reject_f10_evidence_mutation | 0061:184 | 발화 가능 |  |
| margin_observation_append_only | 2개 테이블(DO 블록) | reject_margin_observation_mutation | 0066:144 | 발화 가능 |  |
| store_offboarding_write_fence | 27개 테이블(DO 블록) | reject_offboarded_store_write | 0117:334 | 발화 가능 23/27 |  |
| purged_resource_restore_fence | 27개 테이블(DO 블록) | reject_purged_resource_restore | 0117:371 | 발화 가능 23/27 |  |
| intent_metadata_immutable | 4개 테이블(DO 블록) | reject_manager_event_mutation | 0140:180 | 발화 가능 | R |
| accepted_intent_immutable | 3개 테이블(DO 블록) | reject_manager_event_mutation | 0140:289 | 발화 가능 | R |
| private_family_immutable | 4개 테이블(DO 블록) | reject_manager_event_mutation | 0156:441 | 발화 가능 | R |
| accepted_responsibility_immutable | 2개 테이블(DO 블록) | reject_manager_event_mutation | 0170:60 | 발화 가능 | R |
