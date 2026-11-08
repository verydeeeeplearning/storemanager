> 2026-10-29 정리: 종료 고객과 폐쇄 환경의 식별정보를 제거했습니다. 아래 내용은 작성 당시의 기록입니다.

# PLAN_70 Phase 2 삭제 명세: 플래그·미연결 표시와 scripts·시험 지원 영역

상태: 완료했습니다. 기준은 HEAD `79001c46`, 브랜치 `codex/plan70-agent-manager`입니다. 레포 수정, 시험, 서버, DB, pnpm 실행은 하지 않았고 읽기와 검색(`git grep`, `git ls-files -z`, 파이썬 `ast` 정적 분석)만 사용했습니다. 대상은 목록 `docs/release/plan70/dead-code-inventory-20261007.md`의 §2.5, §4.5(4.5.1, 4.5.2, 4.5.3), §2.7(2.7.1, 2.7.2, 2.7.3), §4.7입니다.

## 요약

### 판정별 개수

번호가 붙은 항목은 33개입니다(1절 13개, 4절 3개, 5절 5개, 6절 3개, 7절 1개, 8절 8개). 1절은 1.1~1.7의 7개와 1.8의 6행(자격증명 게이트)으로 셉니다.

| 판정 | 개수 | 항목 |
|---|---|---|
| 삭제 | 11 | 1.1, 1.5, 1.6, 4.1, 5.1, 5.2, 5.3, 5.4, 5.5, 6.1, 8.6 |
| 삭제(확신 낮음) | 3 | 1.3, 6.3, 8.5 |
| 조건부 삭제 | 4 | 4.2, 4.3(소관 영역이 멤버 모듈을 지울 때), 8.3(PLAN_63 이전 폐기 확인), 1.8의 C-04 키 4개 행(인프라 영역 판정을 따름) |
| 보류 | 10 | 1.2, 1.4, 1.7, 6.2, 7.1, 8.1, 8.2, 8.7, 8.8, 1.8의 `DEEPSEEK_VISION_MODEL` 행 |
| 유지로 바뀜 | 5 | 8.4, 1.8의 C-01, C-02, C-03, C-06 행 |
| 이관, 이미 없음 | 0 | |

'보류' 10개 중 규칙 7에 따른 것은 1.2(soft memory 재사용), 1.4(D-33), 6.2(D-49), 1.8의 `DEEPSEEK_VISION_MODEL`(D-23, D-35) 4개이고, 나머지 6개(1.7, 7.1, 8.1, 8.2, 8.7, 8.8)는 이 명세의 판단이므로 11절에 사유와 필요한 결정을 적었습니다.

### 미연결 표시 U-01~U-21과 76개 모듈

| 대상 | 결과 |
|---|---|
| U-01~U-21 21묶음 | 모두 HEAD에 표시와 심볼이 그대로 있습니다(이미 없음 0). 이 영역에서 직접 지울 것은 0건입니다. 다른 영역 판정에 위임 14, 보류 3(U-05, U-06, U-14), 표시 정정 대상 4(U-03, U-12, U-19, U-21)입니다. |
| 도달 불가 `src` 모듈 76개 | 76개 모두 HEAD에 존재하고 HEAD에서도 도달 불가입니다. 목록의 다른 행에 대응하는 것 73개, 대응 행이 없어 4절에서 처리한 것 3개(`__init__.py`)입니다. 규칙 7 보류에 해당하는 것 3개(`notify_deadline.py`, `drivers/vision.py`, `evaluation/tenant_runtime.py`), 부록 A가 유지로 둔 것 2개(`golden_runner.py`, `ingest_metrics.py`), 목록 안에서 판정이 충돌하는 것 1개(`ingest_sales.py`)입니다. 목록 밖의 도달 불가 파일 4개(MCP)는 3.3에 적었습니다. |

### 지울 것과 고칠 것

| 구분 | 확정(삭제 11) | 삭제(확신 낮음 3) 추가분 | 조건부 4건 추가분 |
|---|---|---|---|
| 지울 코드 파일(전체) | 4개: `e2e/fixtures/surfaces.ts`, `scripts/dev/capture_surface.mjs`, `scripts/checks/terraform_gate.sh`, `src/application/agents/dtos/__init__.py` | 1개: `scripts/e2e/qa_collect_artifacts.py` | 4개: `scripts/db/migrate_supabase_to_cloudsql.py`, `src/infrastructure/persistence/data_migration.py`, `src/application/tools/__init__.py`, `src/domain/events/__init__.py` |
| 일부만 지우는 코드 | 심볼 4개(`DEMO_STORES`, `returnToStaffInspectionList`, `PACKAGE_PREFIX`, `composition_relative_paths`), 커넥터 플래그 어휘(`feature_flags.py`, `plan40_deploy_env.py`, `web/lib/feature-flags.ts`), `runtime.py`의 `allow_tenant_wide` 읽기 | fixture 3개(`test/conftest.py`) | 없음 |
| 지울 시험 | 시험 함수 4개(`test_no_outbound_connector_is_open_in_the_reviewed_posture`, `test_a_connector_cannot_ride_in_the_product_list`, `test_a_product_flag_cannot_ride_in_the_connector_list`, `test_connector_flags_stay_off`), 시험 파일 0개 | 없음 | 시험 파일 3개(Supabase 사슬), `application/tools`·`domain/events` 관련은 소관 영역 몫 |
| 고칠 센서·시험 | 8개: `test_env_key_parity.py`, `test_donor_reachability.py`, `test_plan40_flag_deploy_wiring.py`, `test_plan40_feature_flags.py`, `test_gcp_production_bootstrap.py`, `test_local_dev_api_guard.py`, `test_plan40_connector_boundaries.py`, `web/lib/feature-flags.test.ts` | 1개: `test_harness_selfcheck.py` | 1개: `test_legacy_inventory.py` |
| 고칠 설정·문서 | `.env.example`, `backend-deploy.yml`, `bootstrap-production.sh`, `production.env.example`, `emit_github_variables.py`, `scripts/README.md`, 계획서 2곳 | e2e 주석 2곳 | 계획·운영 문서 3개 파일(`PLAN_62`, `REMAINING_WORK_20260903.md`, `REMAINING_WORK_20260906.md`) |

### 목록과 달라진 점, 새로 확인한 점

1. 8.1과 8.2(`run_source_watch.py`, `run_law_ingest.py`)는 사용자 승인 범위(등급 3)에 들어 있지만 목록 4.7과 D-21이 '삭제 비권장, ext-pub-1 해소 전에는 지우면 안 됨'이라고 적어 보류했습니다. 지우기로 하면 쓸 명세는 8.1과 8.2에 있습니다.
2. 8.4(`build_demo_backup.mjs`)는 2026-10-04 커밋 `fef38474`가 일부러 고객 중립으로 고친 도구라 '유지로 바뀜'입니다.
3. 8.6(`terraform_gate.sh`)은 목록이 MANUAL(확실)로 봤으나 `.github/workflows/infra-drift.yml`의 `validate` 잡이 같은 검사를 하므로 대체된 중복으로 읽고 삭제로 판정했습니다.
4. 8.7(청구·비용 스크립트 3개)을 지우면 `src` 파일 8개가 도달 불가가 되어 승인 범위를 넘으므로 보류했습니다.
5. 8.3(Supabase 사슬)은 `REMAINING_WORK_20260906.md`의 열린 항목 3개(data-plane-6, 7, 8)가 도구를 지목해 조건부입니다.
6. 1.8의 자격증명 게이트 6개 중 4개(`TAVILY_API_KEY`, `LAW_OC`, `POS_SECRET_REFS_JSON`과 `REVIEW_WEBHOOK_SECRET_REFS_JSON`, `LAB01_TRUSTED_REVIEWER_KEYS_JSON`)는 운영 코드가 읽고 있어 '유지로 바뀜'입니다.
7. `e2e/fixtures/surfaces.ts`는 '단일 소유 목록'이라는 머리말과 달리 `readable-surfaces.spec.ts`의 목록(55개) 중 32개를 복사한 낡은 사본입니다(5.1).
8. 76개 중 `rbac.py`는 importer 5개 중 2개가 KEEP-P라 지울 수 없고, `ingest_sales.py`는 목록 3.1과 4.1이 충돌합니다(3.4의 K-1, 11절).
9. 목록의 76개와 이 명세의 분석(80개)은 MCP 4개 파일만큼 어긋납니다. 원인은 뿌리 정의의 차이로 추정합니다(3.3).
10. PLAN68 증거 JSON(`docs/release/plan68/evidence/**`)은 지울 파일 경로를 과거 해시 목록으로 적고 있으나 읽는 센서가 없어 고치지 않습니다.

## 절 목록

이 파일은 요약 바로 뒤에 10절(커밋 묶음)을 두고 0~9절, 11절 순서로 이어집니다.

- [x] 0. 읽은 자료와 규칙 요약
- [x] 1. §2.5와 §4.5.1 플래그, 배포 설정 키, 자격증명 게이트
- [x] 2. §4.5.2 U-01~U-21 대응표
- [x] 3. §4.5.3 도달 불가 `src` 모듈 76개 대조표
- [x] 4. 어느 절에도 없는 모듈의 삭제 명세
- [x] 5. §2.7.1 시험 지원 코드 삭제 명세
- [x] 6. §2.7.2 scripts와 자기점검 fixture 삭제 명세
- [x] 7. §2.7.3 판정하지 않은 범위
- [x] 8. §4.7 scripts·시험 지원 등급 3 삭제 명세
- [x] 9. 호출처 확인 결과
- [x] 10. 커밋 묶음 제안(요약 바로 뒤)
- [x] 11. 확신이 낮은 항목(맨 끝)



## 10. 커밋 묶음 제안

### 10.1 순서와 원칙

묶음은 '같은 커밋이어야 하는 변경'을 기준으로 나눴습니다. 센서 등재와 코드, 환경 변수 예시와 배포 정의처럼 한쪽만 고치면 다른 쪽이 실패하는 쌍은 항상 한 묶음에 넣었습니다. 아래 확인 명령은 제안일 뿐이며 이 명세에서는 실행하지 않았습니다. 각 묶음의 시험은 바뀐 파일과 영향받는 디렉터리만 지정했고 전체 스위트는 묶음 10개를 모두 끝낸 뒤 한 번 실행하는 것을 권합니다. `PG` 표시가 있는 시험은 공유 개발 DB를 쓰므로 다른 세션이 DB를 쓰는 동안에는 실행하지 않습니다. 커밋 본문 끝에는 이 환경이 지정한 `Co-Authored-By` 줄을 붙입니다.

보류 항목(1.2, 1.4, 1.7, 6.2, 7.1, 8.1, 8.2, 8.7, 8.8)과 '유지로 바뀜'(8.4, 1.8의 4행)은 묶음에 넣지 않았습니다. 3절의 76개 모듈은 소관 영역(a1, a2) 명세의 커밋에 속하며, 이 명세의 묶음 8이 그 영역과 만나는 지점만 적습니다.

| 묶음 | 내용 | 항목 | 확신 |
|---|---|---|---|
| 1 | 읽는 코드가 없는 환경 변수 6개 정리 | 1.1, 1.3 | 1.1 보통, 1.3 낮음(소유 계획 확인 1회) |
| 2 | `PROACTIVE_ALLOW_TENANT_WIDE` 읽기 제거 | 1.6 | 보통 |
| 3 | 커넥터 플래그 7개와 환경 변수 `PLAN40_ENABLED_CONNECTOR_FLAGS` 폐기 | 1.5 | 보통 |
| 4 | e2e 시험 지원의 쓰이지 않는 심볼 3종 | 5.1, 5.2, 5.3 | 높음 |
| 5 | Python 시험 지원의 쓰이지 않는 심볼 2종 | 5.4, 5.5 | 높음 |
| 6 | 호출처 0인 로컬 도구 2개 | 6.1, 8.6 | 보통 |
| 7 | 자기점검 전용 fixture 3개 | 6.3 | 낮음 |
| 8 | 빈 패키지 표식 `agents/dtos/__init__.py` | 4.1 | 높음 |
| 9 | QA 산출물 합산 도구 | 8.5 | 낮음 |
| 10 | Supabase → Cloud SQL 이전 사슬 | 8.3 | 낮음(조건부) |

### 10.2 묶음 1. 읽는 코드가 없는 환경 변수

| 열 | 내용 |
|---|---|
| 변경 파일 | `.env.example`(`:222`, `:264-269`, `:299`, `:348-351`과 앞 주석), `.github/workflows/backend-deploy.yml:798`(`|INNER_AGENT_MAX_TOOL_CALLS=3`만), `test/harness/test_env_key_parity.py`(`:549-561`의 5개 원소와 주석, `:563-585` docstring) |
| 커밋 제목 | `chore(plan70): 읽는 코드가 없는 환경 변수 6개를 예시와 배포 정의에서 지운다` |
| 확인 명령 | `uv run pytest test/harness/test_env_key_parity.py test/unit/deploy/test_backend_deploy_workflow.py -q`<br>`sed -n 798p .github/workflows/backend-deploy.yml \| tr '\|' '\n' \| grep -c INNER_AGENT`(결과가 `INNER_AGENT_MAX_TURNS` 1건)<br>`git grep -n -I -E "INNER_AGENT_MAX_TOOL_CALLS\|KP_GRAPH_STORAGE\|KP_EMBEDDING_ENDPOINT\|KP_RERANK_ENDPOINT\|KP_PARSER_BACKEND\|DEEP_AGENT_MAX_TOOL_CALLS" -- . ':!docs'`(0건) |
| 선행·종속 | 없음. 1.3의 소유 계획 확인이 '계획이 살아 있음'으로 나오면 1.3만 빼고 1.1만 커밋합니다. |

### 10.3 묶음 2. `PROACTIVE_ALLOW_TENANT_WIDE`

| 열 | 내용 |
|---|---|
| 변경 파일 | `src/infrastructure/composition/runtime.py:295-298`(주석 2줄과 `allow_tenant_wide=` 키워드), `.env.example:303` |
| 커밋 제목 | `refactor(plan70): 환경 변수로 켜던 테넌트 전체 허용 스위치의 읽기를 지운다` |
| 확인 명령 | `uv run ruff check src/infrastructure/composition/runtime.py && uv run mypy`<br>`uv run pytest test/unit/application/test_create_automation_run.py test/harness/test_env_key_parity.py -q`<br>PG: `uv run pytest test/integration/test_automation_creates_a_bound_run_pg.py test/integration/test_automation_to_graph_run_pg.py -q` |
| 선행·종속 | 묶음 1과 독립이지만 둘 다 `.env.example`을 고치므로 묶음 1을 먼저 둡니다. 게이트 매개변수 자체(`run_factory.py:249,292`)는 이 묶음에서 건드리지 않습니다. |

### 10.4 묶음 3. 커넥터 플래그

| 열 | 내용 |
|---|---|
| 변경 파일 | `src/infrastructure/api/feature_flags.py`, `src/infrastructure/api/plan40_deploy_env.py`, `.env.example:50-56`, `web/lib/feature-flags.ts`, `web/lib/feature-flags.test.ts`, `deploy/gcp/production.env.example:26-30`, `deploy/gcp/bootstrap-production.sh`, `.github/workflows/backend-deploy.yml:136,176`, `scripts/ops/emit_github_variables.py:99-102`, 시험 `test/unit/deploy/test_plan40_flag_deploy_wiring.py`, `test/unit/api/test_plan40_feature_flags.py`, `test/unit/deploy/test_gcp_production_bootstrap.py`, `test/unit/test_local_dev_api_guard.py`, `test/readiness/test_plan40_connector_boundaries.py`. 문서 `docs/plans/PLAN_49_mypaiso_frontend.md:604`, `docs/operations/REMAINING_WORK_20260906.md:1009-1012`. |
| 커밋 제목 | `refactor(plan70): 소비처가 없던 커넥터 플래그 7개와 배포 변수를 폐기한다` |
| 확인 명령 | `uv run pytest test/unit/deploy/test_plan40_flag_deploy_wiring.py test/unit/api/test_plan40_feature_flags.py test/unit/deploy/test_gcp_production_bootstrap.py test/unit/deploy/test_backend_deploy_workflow.py test/unit/deploy/test_github_variable_coverage.py test/unit/test_local_dev_api_guard.py test/readiness/test_plan40_connector_boundaries.py test/harness/test_env_key_parity.py -q`<br>`pnpm --dir web test:unit lib/feature-flags.test.ts`(vitest의 파일 필터)<br>`pnpm --dir web typecheck && bash -n deploy/gcp/bootstrap-production.sh`<br>`git grep -n -I "PLAN40_CONNECTOR_FLAGS\|PLAN40_ENABLED_CONNECTOR_FLAGS" -- . ':!docs'`(0건) |
| 선행·종속 | `readiness_manifest.json:468`의 `test_id`가 `test_plan40_connector_boundaries.py`의 함수 이름을 가리키므로 함수 이름을 바꾸지 않습니다. 전체 7곳(Python, 웹, 배포 3종, 시험, 문서)이 한 커밋이어야 합니다. |

### 10.5 묶음 4. e2e 시험 지원

| 열 | 내용 |
|---|---|
| 변경 파일 | `e2e/fixtures/surfaces.ts`(삭제), `e2e/demo/harness.ts:30-31`, `e2e/hq/hq03-execution-steps.ts:151-155` |
| 커밋 제목 | `chore(plan70): e2e 시험 지원의 쓰이지 않는 목록과 함수를 지운다` |
| 확인 명령 | `pnpm run typecheck:e2e`<br>`uv run pytest test/harness/test_operation_authoring_surface_gap.py test/unit/test_live_e2e_harness_contract.py -q`<br>`git grep -n -I -w -e PRODUCT_SURFACES -e NARROW_EXTRA_SURFACES -e NARROW_WIDTHS -e DEMO_STORES -e returnToStaffInspectionList -- . ':!docs'`(0건) |
| 선행·종속 | 없음. |

### 10.6 묶음 5. Python 시험 지원

| 열 | 내용 |
|---|---|
| 변경 파일 | `test/support/composition_source.py`(`:29-30`, `:48-50`) |
| 커밋 제목 | `chore(plan70): 시험 지원 모듈의 쓰이지 않는 상수와 함수를 지운다` |
| 확인 명령 | `uv run ruff check test/support/composition_source.py && uv run ruff format --check test/support/composition_source.py`<br>`uv run pytest test/harness/test_agent_container_wiring.py test/harness/test_agent_run_producer_wiring.py test/harness/test_readiness_gate_reachability.py test/harness/test_legacy_inventory.py -q` |
| 선행·종속 | 없음. 묶음 4와 합쳐도 되지만 시험 명령이 달라 나눴습니다. |

### 10.7 묶음 6. 호출처 0인 로컬 도구 2개

| 열 | 내용 |
|---|---|
| 변경 파일 | `scripts/dev/capture_surface.mjs`(삭제), `scripts/checks/terraform_gate.sh`(삭제), `scripts/README.md`(`:94` 제목 '(4)'를 '(3)'으로, `:99` 행 삭제) |
| 커밋 제목 | `chore(plan70): 호출처가 없는 화면 캡처 도구와 대체된 Terraform 로컬 게이트를 지운다` |
| 확인 명령 | `git grep -n -I -e capture_surface -e terraform_gate -- . ':!docs'`(0건)<br>`uv run pytest test/harness/test_scripts_are_runnable.py -q`<br>`uv run pytest test/unit/deploy/test_terraform_layout.py test/unit/deploy/test_infra_drift_gate.py -q` |
| 선행·종속 | 없음. `PLAN_62`의 게이트 서술은 고치지 않습니다. |

### 10.8 묶음 7. 자기점검 전용 fixture

| 열 | 내용 |
|---|---|
| 변경 파일 | `test/conftest.py`(`:757-765`, `:781-784`), `test/harness/test_harness_selfcheck.py`(`test_fixtures_wire`, `test_tenant_isolation_invariant`) |
| 커밋 제목 | `chore(plan70): 자기점검만 쓰던 시험 fixture 3개를 지역 값으로 바꾼다` |
| 확인 명령 | `uv run pytest test/harness/test_harness_selfcheck.py -q`<br>`uv run ruff check test/conftest.py test/harness/test_harness_selfcheck.py` |
| 선행·종속 | 없음. 이득이 작아 보류로 바꿔도 다른 묶음이 영향받지 않습니다. |

### 10.9 묶음 8. 빈 패키지 표식 `dtos/__init__.py`

| 열 | 내용 |
|---|---|
| 변경 파일 | `src/application/agents/dtos/__init__.py`(삭제), `test/harness/test_donor_reachability.py:153`(한 줄) |
| 커밋 제목 | `chore(plan70): 내용이 없는 dtos 패키지 표식을 지우고 도달성 센서 등재를 내린다` |
| 확인 명령 | `uv run pytest test/harness/test_donor_reachability.py test/harness/test_clean_arch_boundaries.py -q` |
| 선행·종속 | 없음. 4.2(`application/tools/__init__.py`)와 4.3(`domain/events/__init__.py`)는 소관 영역(a1)이 `commit.py`, `propose.py`, 이벤트 3모듈을 결정한 커밋에 같이 넣습니다. 이 묶음 밖입니다. |

### 10.10 묶음 9. QA 산출물 합산 도구

| 열 | 내용 |
|---|---|
| 변경 파일 | `scripts/e2e/qa_collect_artifacts.py`(삭제), `scripts/README.md`(`:73` 제목 '(5)'를 '(4)'로, `:80` 행 삭제), `e2e/qa/a11y/axe.spec.ts:68`, `e2e/qa/frontend/smoke.spec.ts:158`(주석 문장) |
| 커밋 제목 | `chore(plan70): 합산 도구가 없어진 QA 관측 파일 안내 주석을 고치고 도구를 지운다` |
| 확인 명령 | `pnpm run typecheck:e2e`<br>`git grep -n -I qa_collect_artifacts -- . ':!docs'`(0건) |
| 선행·종속 | 11절 질문('`e2e:qa`를 다시 실행하는가')에 '아니오'인 경우에만 진행합니다. |

### 10.11 묶음 10. Supabase → Cloud SQL 이전 사슬

| 열 | 내용 |
|---|---|
| 변경 파일 | `scripts/db/migrate_supabase_to_cloudsql.py`, `src/infrastructure/persistence/data_migration.py`, `test/integration/test_supabase_to_cloudsql_migration.py`, `test/unit/persistence/test_data_migration_guards.py`, `test/unit/persistence/test_data_migration_target_access.py`(모두 삭제), `test/harness/test_legacy_inventory.py:204`, 문서 `docs/plans/PLAN_62_production_platform_v2.md:783`, `docs/operations/REMAINING_WORK_20260903.md:199-227`, `REMAINING_WORK_20260906.md`의 data-plane-6, 7, 8, 10 |
| 커밋 제목 | `chore(plan70): 폐기한 Supabase 데이터 이전 도구와 시험을 지운다` |
| 확인 명령 | `uv run pytest test/harness/test_legacy_inventory.py test/harness/test_scripts_are_runnable.py -q`<br>`uv run ruff check . && uv run mypy`<br>`git grep -n -I -e data_migration -e migrate_supabase -e supabase_to_cloudsql -- . ':!docs'`(0건) |
| 선행·종속 | 8.3의 조건(PLAN_63 이전 계획 폐기 확인)이 충족된 뒤에만 진행합니다. 5개 파일과 센서 한 줄은 같은 커밋이어야 합니다. |

### 10.12 이 명세 밖에서 같이 움직여야 하는 것

- 3절의 76개 모듈을 지우는 a1, a2 커밋은 3.4의 K-1~K-6을 따라야 합니다. 특히 `rbac.py`(K-1), 사용 사례 하한(K-4), 센서 등재 줄(K-5)이 그 커밋에 들어가야 합니다.
- 4.2와 4.3의 `__init__.py` 두 개는 각각 `commit.py`와 `propose.py`, 이벤트 세 모듈을 지우는 커밋에 합류합니다.
- 8.7을 훗날 지우기로 하면 `BILLING_COLLECTION_ENABLED`와 `BILLING_PROVIDER_MODE`(1.7)도 그 커밋에 들어가야 합니다.

## 0. 읽은 자료와 규칙 요약

### 0.1 읽은 자료

- 공통 지침 `p2-brief.md`, 목록 `docs/release/plan70/dead-code-inventory-20261007.md`(§2.5, §2.7, §4.5, §4.7, §6, §7, §9, 부록 A), 근거 보고서 `evidence/dc-d-flags-staged.md`, `evidence/dc-g-scripts-tests.md`를 읽었습니다.
- 기준은 HEAD `79001c46`, 브랜치 `codex/plan70-agent-manager`입니다. 목록은 `codex/plan68-u05` 시점에 작성되어, 줄 번호는 이 명세의 HEAD 실측값을 우선합니다.
- 레포 수정, pytest, 서버, DB, pnpm 시험은 하지 않았습니다. 사용한 도구는 `git grep`(`--untracked` 포함), `git ls-files -z`, `sed`, 그리고 파이썬 `ast`로 만든 정적 import 그래프입니다(스크립트는 scratchpad `dg/`에 있습니다).

### 0.2 적용한 규칙

| 규칙 | 이 명세에서의 적용 |
|---|---|
| 사용자 승인 | '등급 3 제거'가 승인되었으므로 §4.5, §4.7의 등급 3 행은 삭제 명세를 씁니다. 승인이 있어도 규칙 7(보류 목록)에 해당하는 행은 보류합니다. 이 밖에 목록이 '삭제 대상 아님'으로 적었거나 새 근거가 나온 행은 8.0의 기준으로 보류하고 11절에 올렸습니다. |
| 규칙 7 보류 | D-33 `STOREOS_RUN_CHECKPOINTER_SETUP`, D-49 `scripts/tools/read_subagent_report.py`, 목록 §8의 soft memory 연동 키 `SOFT_MEMORY_RETENTION_MAX_AGE_SECONDS`, 등급 5 REDESIGN 표시 항목(`MANAGER_*` 플래그 12개, `e2e/manager/*`, `scripts/dev/run_manager_demo.py` 등)은 보류입니다. |
| 4.5.3의 76개 모듈 | 다른 영역(도메인·애플리케이션, 인프라) 명세가 판정합니다. 이 명세는 76개 각각이 어느 절의 어느 행에 대응하는지만 대조하고(§3), 어느 절에도 없는 모듈만 삭제 명세를 씁니다(§4). |
| 호출 확인 | `scripts/README.md`, 루트·`web/` `package.json`의 scripts, `.github/workflows/`, `deploy/**/Dockerfile`이 각 스크립트를 부르는지 별도로 확인했습니다(§9). |
| 문자열 참조 | `test/harness/` 센서가 이름 문자열이나 파일 텍스트를 읽는 경우를 따로 찾았습니다. 이 레포는 '호출자 0건' 판단이 여러 번 틀렸기 때문입니다. |

### 0.3 이번 조사에서 새로 확인한 공통 사실

| 번호 | 사실 | 영향 |
|---|---|---|
| F-1 | `test/harness/test_env_key_parity.py`는 양방향으로 키를 대조합니다. `src/`와 이미지에 실리는 스크립트가 읽는 키는 `.env.example`에 있어야 하고(`:268-274`), `.env.example`에 있는 키는 `.env*`와 `docs/`와 이 시험 파일을 뺀 추적·신규 파일 어딘가에 이름이 나와야 합니다(`:675-689`). 이름이 어디에도 없는 문서 키는 `_DEAD_DOCUMENTED_KEYS_AWAITING_HUMAN_DECISION`(`:549-561`)에 등재해야 하고, 등재된 키가 더 이상 죽은 키가 아니면 `:692-703`이 실패합니다. | 플래그나 키를 지울 때는 코드, `.env.example`, 배포 정의, 등재 집합을 같은 커밋에서 고쳐야 합니다. 코드만 지우고 `.env.example`을 남기면 `test_no_new_documented_key_goes_unread`가 실패하고, 등재 집합 항목만 남기면 `test_the_dead_key_register_does_not_outlive_the_problem`이 실패합니다. |
| F-2 | `test/support/deployed_code.py::shipped_scripts_outside_src`는 `deploy/**/Dockerfile*`의 COPY 줄에서 이미지에 실리는 스크립트를 판정하고, F-1의 시험과 `test_gate_scope_covers_the_image.py`가 그 결과를 읽습니다. | Dockerfile COPY 줄을 지우면 그 스크립트가 읽던 env 키가 F-1의 읽기 집합에서 빠집니다. 같은 키를 다른 코드가 읽지 않으면 `.env.example` 줄도 함께 지워야 합니다. |
| F-3 | `test/harness/test_agent_store_writer.py:48,114`는 `scripts/seed/seed_franchise_demo.py`를 `_NOT_PRODUCTION`에 등재하고 `_importers("scripts") == sorted(_NOT_PRODUCTION)`을 단언합니다. | 이 시연 시드를 지우면 이 센서의 양성 대조가 실패합니다. 시연 시드는 §8에서 보류합니다. |
| F-4 | `test/harness/test_legacy_inventory.py:204`가 `data_migration.py`를 `SUPABASE_SURFACES`에 `mention`으로 등재하고, `:242-243`의 `vanished` 단언이 '목록에 있으나 실재하지 않는 항목'을 실패로 봅니다. | `data_migration.py`를 지우면 이 등재 줄도 함께 지워야 합니다. |
| F-5 | `test/harness/test_declared_surface_has_a_runtime_path.py:221`은 use case 모듈 수가 40 이상이어야 한다고 단언합니다. 현재 `src/application/use_cases/`의 모듈은 54개이고, 4.5.3의 use case 레거시 19개가 모두 지워지면 35개가 됩니다. | 19개를 모두 지우는 커밋은 이 하한(`:221`)도 낮춰야 합니다. 이 행은 도메인·애플리케이션 영역 명세(a1)의 몫이며, 이 명세에서는 대조표(§3)에 표시만 합니다. |
| F-6 | 도달 불가 `src` 모듈은 목록의 76개 외에 HEAD 정적 분석에서 4개가 더 나옵니다. `src/infrastructure/agents/mcp_seam.py`, `agents/mcp/__init__.py`, `agents/mcp/handlers.py`, `agents/mcp/server.py`입니다. | 4.5.2의 U-01과 4.2 'MCP 인바운드 서버' 행이 이미 이 4개를 다룹니다(§3.3). |

## 1. §2.5와 §4.5.1 플래그, 배포 설정 키, 자격증명 게이트

### 1.0 플래그를 지울 때 함께 확인한 자리

| 자리 | HEAD 확인 결과 |
|---|---|
| 플래그 정의 `src/infrastructure/api/feature_flags.py` | PLAN40 어휘는 `PLAN40_FEATURE_FLAGS`(`:9-32`)와 `PLAN40_CONNECTOR_FLAGS`(`:35-45`) 두 집합뿐입니다. 커넥터 집합 정의의 줄 범위는 목록과 같은 `:35-45`입니다. 스냅샷 합집합은 `:66-72`, `__all__`은 `:192-197`입니다. |
| `.env.example`, `web/.env.example` | `.env.example`에는 PLAN40 플래그 전체와 `MANAGER_*`가 있습니다(`:11-67`). `web/.env.example`에는 이번 대상 키가 없습니다(`git grep`으로 확인했고 0건). |
| `deploy/` 아래 env 예시 | `deploy/gcp/production.env.example:25,30`이 `PLAN40_ENABLED_FEATURE_FLAGS`, `PLAN40_ENABLED_CONNECTOR_FLAGS`를 적고, `deploy/gcp/bootstrap-production.sh:130,146,155,571`이 두 변수를 허용·검증·발행합니다. `deploy/local/compose.yaml`에는 해당 키가 없습니다. |
| `.github/workflows/` env 목록 | `backend-deploy.yml:136`(job env), `:176`(필수 변수 목록), `:798`(Cloud Run `runtime_env` 한 줄에 `|`로 이어진 키들)입니다. 다른 워크플로에는 대상 키가 없습니다. |
| `test/harness/test_env_key_parity.py` | 0.3의 F-1 참조. 이 시험은 키가 `.env.example`에 있는 쪽과 레포 어딘가에 이름이 나오는 쪽을 양방향으로 대조합니다. |
| 연동 시험 | `test/unit/deploy/test_plan40_flag_deploy_wiring.py`, `test/unit/deploy/test_backend_deploy_workflow.py:117`, `test/unit/deploy/test_gcp_production_bootstrap.py:181`, `test/readiness/test_plan40_connector_boundaries.py`, `web/lib/feature-flags.test.ts`가 플래그 어휘와 배포 정의를 문자열로 읽습니다. |

### 1.1 `INNER_AGENT_MAX_TOOL_CALLS`

| 열 | 내용 |
|---|---|
| 목록 위치 | §2.5 첫 행(읽는 코드가 없는 배포 설정 키 2개 중 하나) |
| 판정 | 삭제 |
| 현재 위치 | `.env.example:299`, `.github/workflows/backend-deploy.yml:798`의 `runtime_env` 문자열 안(`|INNER_AGENT_MAX_TOOL_CALLS=3`, 바로 앞은 `INNER_AGENT_MAX_TURNS=4`) |
| 참조 확인 | `git grep -n -I -F INNER_AGENT_MAX_TOOL_CALLS`를 문서 포함 전체에 실행해 위 두 곳만 나왔습니다(운영 읽기 0건, 시험 0건, 센서 0건). 대소문자 무시 `inner_agent_max` 검색도 `INNER_AGENT_MAX_TURNS`(`parts.py:2026`)뿐이고, pydantic `Settings`(`settings.py:10-60`)에도 같은 이름의 필드가 없습니다. 도구 호출 상한은 정책의 `autonomy_limits["max_tool_calls"]`(`run_context.py:168`, `policy_hook.py:696`)가 정합니다. |
| 함께 지울 것 | 없음(시험이 이 키를 읽지 않습니다). |
| 함께 고칠 것 | `.env.example:299` 한 줄 삭제. `backend-deploy.yml:798`에서 `|INNER_AGENT_MAX_TOOL_CALLS=3`만 삭제(`INNER_AGENT_MAX_TURNS=4`와 `GRAPH_RECURSION_LIMIT=50`은 그대로 둡니다). 두 곳은 같은 커밋이어야 합니다. 워크플로에서만 지우고 `.env.example`을 남기면 F-1의 `test_no_new_documented_key_goes_unread`가 실패하고, `.env.example`만 지우면 워크플로 쪽 키가 남아 의미 없는 env가 계속 배포됩니다. |
| 위험 | 낮음. 한 줄짜리 `runtime_env` 문자열이라 구분자 `|`가 하나 남거나 빠지는 오류만 주의합니다. 편집 뒤 `sed -n 798p ... | tr '|' '\n' | grep -c INNER_AGENT`로 `INNER_AGENT_MAX_TURNS`만 1건 남는지 확인합니다. |

### 1.2 `SOFT_MEMORY_RETENTION_MAX_AGE_SECONDS`

| 열 | 내용 |
|---|---|
| 목록 위치 | §2.5 첫 행(같은 행의 두 번째 키), §8.5 |
| 판정 | 보류 |
| 현재 위치 | `.env.example:306`, `backend-deploy.yml:798`(`|SOFT_MEMORY_RETENTION_MAX_AGE_SECONDS=300`), 시험 `test/unit/deploy/test_backend_deploy_workflow.py:117`이 이 문자열을 단언합니다. |
| 참조 확인 | 읽는 코드는 0건입니다(보존 청소 훅 `tick_maintenance.py:36-96`에 구현체가 없고 D-43 참조). 다만 지침 규칙 7이 soft memory 재사용 후보(결정 6)를 지우지 않도록 정했고, 목록 §8.5가 이 키를 같은 기능과 연결된 항목으로 적습니다. |
| 함께 지울 것 | 보류이므로 없음. |
| 함께 고칠 것 | 보류이므로 없음. 훗날 삭제하게 되면 `test_backend_deploy_workflow.py:117` 단언 한 줄도 같이 지워야 합니다. |
| 위험 | 지금 지우면 soft memory 재사용 결정을 되돌릴 때 키와 시험 단언을 다시 만들어야 합니다. 키를 남기는 비용은 환경 변수 한 줄입니다. |

### 1.3 문서에만 있는 키 5개 `KP_GRAPH_STORAGE`, `KP_EMBEDDING_ENDPOINT`, `KP_RERANK_ENDPOINT`, `KP_PARSER_BACKEND`, `DEEP_AGENT_MAX_TOOL_CALLS`

| 열 | 내용 |
|---|---|
| 목록 위치 | §2.5 둘째 행 |
| 판정 | 삭제(소유 계획 확인 1회 필요, 11절 '확신이 낮은 항목' 참조) |
| 현재 위치 | `.env.example:222`(`KP_GRAPH_STORAGE`), `:264-269`(`KP_EMBEDDING_ENDPOINT`, `KP_RERANK_ENDPOINT`, `KP_PARSER_BACKEND`와 앞의 설명 주석 3줄), `:348-351`(`DEEP_AGENT_MAX_TOOL_CALLS`와 앞의 주석 3줄). 등재 집합 `test/harness/test_env_key_parity.py:549-561`. |
| 참조 확인 | 5개 모두 `git grep -n --untracked -I -F`로 전체를 찾아 `.env.example`, `test_env_key_parity.py`, 그리고 `DEEP_AGENT_MAX_TOOL_CALLS`의 설명 문서 `docs/plans/PLAN_64_agent_ready_remediation.md:284`에서만 나왔습니다. `src`, `scripts`, `web`, `deploy`, `infra`, `.github` 어디에도 이름이 없습니다(독립 확인을 했고 레포 등재 결과와 일치합니다). |
| 함께 지울 것 | 없음. |
| 함께 고칠 것 | (1) `.env.example`의 위 줄들을 삭제합니다. `KP_EMBEDDING_PROVIDER`(`:224`)는 코드가 읽으므로 남깁니다. (2) `test_env_key_parity.py:549-561`의 집합 원소 5개와 각 주석을 지워 집합을 비웁니다. 빈 집합으로 남기면 `test_no_new_documented_key_goes_unread`(`:675-689`)와 `test_the_dead_key_register_does_not_outlive_the_problem`(`:692-703`)이 모두 통과합니다. 등재 집합의 docstring(`:563-585`)은 '5개가 남았다'는 서술을 '비었다'로 고칩니다. 집합을 지우지 않고 빈 채로 두는 이유는, 다음 고아 키가 생길 때 같은 자리를 쓰게 하기 위해서입니다. (3) 두 편집은 같은 커밋이어야 합니다. 등재 집합만 지우고 `.env.example`을 남기면 5개가 즉시 '예상 밖 고아 키'가 되어 실패하고, `.env.example`만 지우고 등재를 남기면 stale 시험이 실패합니다. |
| 위험 | 시험 코드의 의도가 '지우는 것도 사람의 결정'이라고 적습니다(`:566-569`). `DEEP_AGENT_MAX_TOOL_CALLS`는 MON-03이 도구를 여는 날 되살릴 상한이고, `KP_*` 4개는 invpc 전환 시 쓸 설정입니다. 계획이 살아 있으면 보류로 바꿉니다. 삭제해도 런타임 동작은 바뀌지 않습니다(읽는 코드가 없기 때문입니다). |

### 1.4 `STOREOS_RUN_CHECKPOINTER_SETUP`

| 열 | 내용 |
|---|---|
| 목록 위치 | §2.5 셋째 행, 결함 D-33 |
| 판정 | 보류(규칙 7의 D-33) |
| 현재 위치 | 읽는 곳 `src/infrastructure/runtime/checkpointer.py:40-42,163`, 운영 `=0`(`backend-deploy.yml:798`), `.env.example:298`, 시험 `test/unit/test_checkpointer_setup.py`와 통합 시험의 `run_setup=True` |
| 참조 확인 | 목록의 서술(운영에서 1이 되면 `ValueError`)은 결함으로 분류된 항목이므로 지우지 않고 고칩니다. 이 명세는 위치만 확인했습니다. |
| 함께 지울 것 / 고칠 것 | 없음. D-33의 처리(켤 수 없는 스위치를 지울지, `run_setup`을 넘기게 고칠지)는 별도 결정입니다. |
| 위험 | 이 키를 지우면서 `test_checkpointer_setup.py`까지 함께 지우는 식으로 결함을 가리게 되는 위험이 있어 보류합니다. |

### 1.5 커넥터 플래그 7개 (P-04)

| 열 | 내용 |
|---|---|
| 목록 위치 | §4.5.1 첫 행 |
| 판정 | 삭제(다단계, 한 커밋으로 처리) |
| 현재 위치 | `src/infrastructure/api/feature_flags.py:35-45`(집합), `:66-72`(스냅샷과 `enabled`의 합집합), `:192-197`(`__all__`의 `PLAN40_CONNECTOR_FLAGS` 항목). `src/infrastructure/api/plan40_deploy_env.py:33,41,55-58,64-68,81-83`. `.env.example:50-56`. `web/lib/feature-flags.ts:17,43-49`. `deploy/gcp/production.env.example:26-30`. `deploy/gcp/bootstrap-production.sh:130,146,155,571`. `.github/workflows/backend-deploy.yml:136,176`. `scripts/ops/emit_github_variables.py:99-102`. 목록의 `plan40_deploy_env.py:32-35` 표기는 HEAD에서 `:33,41`로 옮겨 있습니다. |
| 참조 확인 | 이름을 `git grep -I -E`로 전체 검색해 소비 코드가 0건임을 확인했습니다(`feature_flags.py`는 어휘와 합집합뿐이고 `required_plan40_flag`는 커넥터를 반환하지 않습니다). 이름이 나오는 코드·시험·설정은 위 '현재 위치'와 아래 '함께 고칠 것'이 전부입니다. 시험이 문자열로 읽는 자리는 `web/lib/feature-flags.test.ts:20-41`(파이썬 원본에서 `PLAN40_CONNECTOR_FLAGS = frozenset(` 블록을 문자열로 추출), `test_plan40_flag_deploy_wiring.py`, `test_local_dev_api_guard.py:168-181`, `test_plan40_connector_boundaries.py`입니다. |
| 함께 지울 것 | 시험 함수 중 커넥터만 다루는 것: `test_plan40_flag_deploy_wiring.py`의 `test_no_outbound_connector_is_open_in_the_reviewed_posture`(`:128-142`), `test_a_connector_cannot_ride_in_the_product_list`(`:177-181`), `test_a_product_flag_cannot_ride_in_the_connector_list`(`:184-187`). `test_local_dev_api_guard.py::test_connector_flags_stay_off`(`:168-181`)는 함수 이름과 docstring이 커넥터를 전제하므로 함수째 지우고, 제품 플래그가 모두 켜졌는지 보는 반복문(`:182-183`)은 다른 시험으로 옮깁니다. |
| 함께 고칠 것 | **Python**: `feature_flags.py`에서 `PLAN40_CONNECTOR_FLAGS`와 합집합 3곳을 `PLAN40_FEATURE_FLAGS` 단독으로 바꿉니다. `plan40_deploy_env.py`는 `render_plan40_runtime_env`의 `connectors` 인자, `CONNECTOR_ENV_VAR`, `render_from_env`의 `_require(env, CONNECTOR_ENV_VAR)`, `_select`의 `tier`·`foreign` 분기를 제거합니다. **시험**: `test_plan40_flag_deploy_wiring.py`(`:28,41,56-57,66,77-82,86,110-121,174,198,204,221,225,265`)에서 커넥터 인자와 단언을 제거하고, 같은 파일 `:56`의 `len(PLAN40_CONNECTOR_FLAGS) >= 5` 하한을 지웁니다. `test_plan40_feature_flags.py:3-29`(`CONNECTOR_*` 사용 단언과 import), `test_gcp_production_bootstrap.py:181`(허용 목록 원소 1개), `test_local_dev_api_guard.py:168-181`. `test/readiness/test_plan40_connector_boundaries.py`는 파일을 지우지 않고 `WRITE_FLAGS`(`:14-19`)와 `.env.example` 기본값 단언(`:38-42`)만 지웁니다. 같은 함수가 금지 라우트 부재를 검증하고 `test/readiness/readiness_manifest.json:468`의 blocking 게이트 행이 그 `test_id`를 가리키므로 함수 이름과 `test_id`는 그대로 두거나, 이름을 바꾸면 manifest의 `test_id`도 같이 바꿉니다. **웹**: `web/lib/feature-flags.ts`의 목록 7줄과 주석(`:17`), `web/lib/feature-flags.test.ts`의 `connector` 추출·하한·일치 단언(`:33,38,41,45`)을 지웁니다. **배포**: `backend-deploy.yml:136,176`, `bootstrap-production.sh:130,146,155,571`, `production.env.example:26-30`, `emit_github_variables.py:99-102`에서 `PLAN40_ENABLED_CONNECTOR_FLAGS`를 제거하고, `test_gcp_production_bootstrap.py`와 `test_github_variable_coverage.py`가 읽는 목록과 어긋나지 않게 합니다. **문서**: `.env.example:50-56`, `docs/plans/PLAN_49_mypaiso_frontend.md:604`(변수 표), `docs/operations/REMAINING_WORK_20260906.md:1009-1012`(ext-flag-1)는 해당 줄을 '폐기'로 적습니다. `docs/plans/PLAN_40_agentic_manager_adoption_record.md:52-54`는 채택 기록이므로 고치지 않습니다. |
| 위험 | 플래그 이름이 `feature_flags.py` 한 곳에서 파이썬, 웹, 배포 스크립트 3곳으로 복제되어 있고 웹 시험이 파이썬 소스 문자열을 파싱하므로, 한쪽만 고치면 CI가 실패합니다. 반드시 한 커밋입니다. `deploy/gcp/bootstrap-production.sh`는 운영 환경 구성 스크립트라 편집 뒤 `bash -n deploy/gcp/bootstrap-production.sh`로 문법을 확인합니다(실행하지 않습니다). GitHub 환경 변수 `PLAN40_ENABLED_CONNECTOR_FLAGS`는 레포 밖이고 dc-d가 `gh variable list --env production`에서 값이 없음을 확인했으므로 코드가 지워진 뒤에는 필수 목록에서 빠져 배포가 막히지 않습니다. 다만 `REMAINING_WORK_20260906.md:1009-1012`는 '커넥터를 구현하는 날 플래그 소비 지점을 함께 만든다'를 약속으로 적으므로, 커넥터를 되살릴 때는 안전 어휘를 새로 만들어야 합니다. |

### 1.6 `PROACTIVE_ALLOW_TENANT_WIDE` (R-10)

| 열 | 내용 |
|---|---|
| 목록 위치 | §4.5.1 둘째 행 |
| 판정 | 삭제(환경 변수 읽기만 제거, 권한 게이트 매개변수는 유지) |
| 현재 위치 | 읽기 `src/infrastructure/composition/runtime.py:295-298`(`allow_tenant_wide=os.environ.get("PROACTIVE_ALLOW_TENANT_WIDE", "").lower() in {"1","true","on"}`), 게이트 `src/infrastructure/runtime/run_factory.py:249,292`, `src/application/automations/create_automation_run.py:56,121,141,153,162`, 문서 줄 `.env.example:303` |
| 참조 확인 | 이 환경 변수 이름은 `runtime.py:297`, `.env.example:303`, 문서 `docs/plans/PLAN_64_agent_ready_remediation.md:252-254`에서만 나옵니다. 켜는 곳은 운영 정의, 시험, 시연 어디에도 없습니다. `allow_tenant_wide` 매개변수를 `True`로 넘기는 곳은 시험뿐입니다(`test_automation_creates_a_bound_run_pg.py:159-180,291`, `test_automation_to_graph_run_pg.py:360`, `test_create_automation_run.py:82`). |
| 함께 지울 것 | 없음. 시험은 닫힌 상태(`False`)와 명시 허용(`True`)을 모두 다루므로 그대로 둡니다. |
| 함께 고칠 것 | `runtime.py:295-298`의 `allow_tenant_wide=` 키워드(`:297-298`)와 바로 위 2줄 주석(`:295-296`)을 지웁니다. `AutomationEventWorker`의 기본값이 `False`(`create_automation_run.py:153`)이므로 동작은 같습니다. `.env.example:303` 삭제. `PLAN_64:252-254`는 설계 기록이라 그대로 둡니다. F-1: 키가 `runtime.py`에서도 사라지고 `.env.example`에서도 사라지므로 `test_no_new_documented_key_goes_unread`는 영향이 없습니다. |
| 위험 | 이 값은 권한 예외 스위치입니다. 환경 변수를 지우면 운영자가 값을 켜도 효과가 없어지므로 '켜면 열린다'는 기대가 사라집니다. 기본이 닫힘이라 지금 동작은 같습니다. 게이트 매개변수 자체(`run_factory.py:292`)까지 지우는 2단계는 권한 경계를 건드리고 시험 3곳에 영향이 있어 이 단계에서는 권하지 않습니다. |

### 1.7 `BILLING_COLLECTION_ENABLED` (R-11)

| 열 | 내용 |
|---|---|
| 목록 위치 | §4.5.1 셋째 행, 결함 D-50, §4.7 청구 스크립트 행 |
| 판정 | 보류(청구 스크립트 묶음의 판정에 종속, 8.7 참조) |
| 현재 위치 | 읽기 `scripts/workers/run_recurring_billing.py:131`, 문서 키 `.env.example:335`, 시험 `test/integration/test_billing_worker_pg.py:136`, `test/unit/test_recurring_billing_job.py:25` |
| 참조 확인 | 읽는 곳은 위 스크립트 하나입니다. `deploy/api/Dockerfile:24`가 이 스크립트를 이미지에 싣지만 Job 정의는 없습니다(`.github`, `infra`에 `recurring_billing` 0건). |
| 함께 지울 것 / 고칠 것 | 8.7의 청구 스크립트 묶음을 승인하면 `.env.example:335`(`BILLING_COLLECTION_ENABLED=0`)도 같은 커밋에서 지웁니다. 스크립트와 시험이 모두 사라지면 이 이름이 `.env*`와 `docs/`를 뺀 레포 어디에도 남지 않아 F-1의 고아 키 시험이 실패하기 때문입니다. `BILLING_PROVIDER_MODE`(`.env.example:334`)도 읽는 곳이 같은지 그 시점에 다시 확인합니다. |
| 위험 | 8.7을 보류하면 이 키도 보류입니다. |

### 1.8 자격증명이 있어야 켜지는 외부 연결 (C-01 ~ C-06)

| 키 | 목록의 분류 | HEAD 확인 | 판정 |
|---|---|---|---|
| `TAVILY_API_KEY`(C-01) | KEEP-P 추정 | `settings.py:54`가 읽고 `runtime.py:2713-2724`가 조립합니다. `.env.example:237`, `composition/config.py:40`, `e2e/qa/harness.ts:69`(QA에서 비우는 목록), 시험 3곳이 이름을 갖습니다. 배포 비밀 목록에 없는 것은 배포 설정 공백이지 죽은 코드가 아닙니다. | 유지로 바뀜 |
| `LAW_OC`(C-02) | KEEP-P 확실 | `parts.py:1650`이 읽고 `runtime.py:636,756`이 부릅니다. `.env.example:187`, `live-adapter-checks.yml:117,131`, 시험 4곳이 이름을 갖습니다. `run_law_ingest.py`는 8.2에서 보류이고, 지우더라도 `build_law_driver`와 `ingest_corpus` 코드는 import 경로로 남습니다. | 유지로 바뀜 |
| `POS_SECRET_REFS_JSON`, `REVIEW_WEBHOOK_SECRET_REFS_JSON`(C-03) | KEEP-P 확실 | `parts.py:563,617`이 읽고 서명 웹훅 라우트가 살아 있습니다(`api/pos_webhooks.py`, `api/review_webhooks.py`). 비면 503 또는 401로 닫히는 것은 의도된 fail-closed 입니다. | 유지로 바뀜 |
| `LAB01_TRUSTED_REVIEWER_KEYS_JSON`(C-06) | KEEP-P 확실 | `lab01_rules.py:135`가 읽고 `backend-deploy.yml:519`, `infra/terraform/modules/runtime/main.tf:115`, `bootstrap-production.sh:103`, `test_backend_deploy_workflow.py:71`, `test_storeos_migrations.py:356`이 이름을 갖습니다. 사람 서명 게이트용입니다. | 유지로 바뀜 |
| `DATA_GO_KR_API_KEY`, `NTS_SERVICE_KEY`, `TOSSPLACE_ACCESS_TOKEN`, `CODEF_ACCESS_TOKEN`(C-04) | DEL-W 확실(POS는 KEEP-P) | 읽는 함수 `build_datagokr_grant_driver`(`parts.py:1625`), `build_nts_business_driver`(`:1716`), `build_pos_sales_driver`(`:1681,1690`)는 호출 0입니다. `.env.example:179,189,191,193`, 시험 라이브 skip 변수(`test_datagokr_grant_driver.py:103`, `test_pos_sales_driver.py:167`), QA 차단 목록 `e2e/qa/harness.ts:63-67`이 이름을 갖습니다. | 삭제(조건부). 코드 쪽은 인프라 영역 4.2 ①②③ 행이 판정하고, 그 함수가 지워지는 커밋에서 `.env.example`의 설명 주석과 키 줄도 함께 지웁니다. `e2e/qa/harness.ts:63-67`의 `BLOCKED_ENV` 항목은 방어용 목록이므로 남깁니다. |
| `DEEPSEEK_VISION_MODEL`(C-04) | DEL-W 확실 | 읽는 곳은 `build_vision_gateway`(`parts.py:3343`) 안뿐이고 `.env.example:231`, `test_vision_gateway_build.py:21,50`이 이름을 갖습니다. 결함 D-23, D-35의 vision 경로와 같은 대상입니다. | 보류(규칙 7, D-23·D-35) |


## 2. §4.5.2 미연결 표시 코드 U-01~U-21 대응표

### 2.1 읽는 방법

U-xx는 대부분 다른 영역(도메인·애플리케이션, 인프라, 웹)의 행과 같은 대상입니다. 아래 표의 'HEAD 확인'은 표시 문구와 핵심 심볼이 HEAD에도 그대로 있는지 `git grep`으로 다시 본 결과이고, '이 명세의 처리'는 이 영역에서 직접 지울 것이 있는지를 적습니다. 21건 모두 HEAD에서 표시 문구와 심볼이 그대로 있었습니다(이미 없음 0건).

### 2.2 대응표

| ID | HEAD 확인 | 목록의 대응 행(절) | 이 명세의 처리 |
|---|---|---|---|
| U-01 | `agents/mcp/server.py:126-130`이 `SystemExit`로 거부합니다. `create_server` 4줄, `mount_mcp` 1줄(정의), `load_store_os_tools` 2줄 모두 `src`·`scripts` 호출이 없습니다. 이 4개 파일(`mcp_seam.py`, `mcp/__init__.py`, `mcp/handlers.py`, `mcp/server.py`)은 4.5.3의 76개에 없으나 HEAD 정적 분석에서도 도달 불가입니다(0.3의 F-6). | 4.2 'MCP 인바운드 서버' | 직접 지울 것 없음. 인프라 영역 판정을 따릅니다. 센서 `test_donor_reachability.py:77-81`(`_AWAITING_CUTOVER`), `test_mcp_tier_gate.py`, `test_mcp_tenant_scope_pg.py`, `test_mcp_handlers.py`가 함께 움직입니다. |
| U-02 | `application/context.py`의 `spawn_subagent`, `build_context`, `ingest_untrusted`가 시험 외 호출 0건입니다. | 2.1.1 확실(선행 작업 필요) | 3절 대조표에서 다룹니다. 보안 시험 2개의 불변식을 `run_context` 경로 시험으로 먼저 옮깁니다. |
| U-03 | `subagent_authority.py:6-7`의 '아직 production에 배선되지 않았다'는 문구가 남아 있고, `build_analyst`, `build_searcher`는 `composition/runtime.py:2710-2724`에서 조립됩니다. 표시가 낡았습니다. | 결함 D-32 | 삭제 대상이 아니라 문구 정정 대상입니다. 이 영역에서는 지울 것이 없습니다. |
| U-04 | `instructions.py:165`의 `STAGED_EXECUTING_INSTRUCTIONS`가 있고, 읽는 곳은 `test/harness/test_approval_queue_producer.py:56,203-274`(시험)뿐입니다. | 4.2 'staged 지시문' | 직접 지울 것 없음. 인프라 영역 판정을 따릅니다. 이 센서가 `set(STAGED_EXECUTING_INSTRUCTIONS) == _STAGED_NEXT`를 단언하므로 지우면 센서를 함께 고쳐야 합니다. |
| U-05 | `capability_catalog.py:146-150`('Outer run admission is still closed'), `:395-397`(`STAGED_ADMISSION_CANDIDATES = frozenset({"mgr01"})`)이 그대로 있습니다. | 6절(등급 5) | 보류(REDESIGN). |
| U-06 | `owner is not wired yet`가 `manager_message_item_result.py:19`, `manager_message_item_results.py:76`, `manager_review_answer.py:64`, `manager_responsibility_repository.py:173`에, `responsibility wakeups are not wired`가 마이그레이션 `0145:47`, `0153:22`에, `0146`이 owner not wired 설명으로 있습니다. | 6절(등급 5) | 보류(REDESIGN). |
| U-07 | `KakaoNotifyDriver` 12줄, `kakao_alimtalk_send` 4줄, `dispatch_kakao` 5줄, `KAKAO_PILOT_TOPICS` 10줄이 그대로 있고, `kakao_alimtalk_send`는 센서 `test_excluded_scope.py:37`이 이름으로 읽습니다(부록 A). | 4.1 '카카오·외부 게시', 4.2 '카카오 알림톡 드라이버' | 직접 지울 것 없음. 사업 판단이 먼저입니다. |
| U-08 | `PostgresDeepAgentJobService` 6줄(정의 1, 시험·`__all__` 등). `api/deep_agent_jobs.py`는 4.5.3의 76개에 있습니다. | 2.2.2(등급 1 추정) | 3절 대조표에서 다룹니다. |
| U-09 | `build_online_eval_run_rule`, `route_eval_to_triage_inbox`, `unattended_guardrails_enforced`가 각각 6~7줄(정의와 시험)이고 운영 호출은 0입니다. | 4.1 '평가 승격·정지 규칙 계약' | 3절 대조표에서 다룹니다(`run_rule_policy.py`). |
| U-10 | `Mon03DossierDispatcher` 4줄, `DossierDispatcherPort` 1줄(정의뿐)입니다. | 2.1.1 확실 | 3절 대조표에서 다룹니다. |
| U-11 | `PolicyBoundNotifyPort` 4줄(정의와 시험)입니다. | 3.1 대체된 중복 | 3절 대조표에서 다룹니다. |
| U-12 | `InquiryPort` 9줄입니다. `web/components/SupportInquiry.tsx`가 실재합니다. 센서 `test_declared_surface_has_a_runtime_path.py:284`의 등재 사유('웹 화면이 아직 없다')가 낡았을 수 있습니다. | 4.1 '역할 계층 문의 라인', 결함 D-34 | 직접 지울 것 없음. 등재 사유 문구는 도메인·애플리케이션 영역에서 정정합니다. |
| U-13 | `propose_write` 15줄, `approve_request` 5줄, `reject_request` 1줄(정의뿐)입니다. | 2.1.1(`reject_request`), 4.1 '승인 도구 표면' | 3절 대조표에서 다룹니다(`tools/commit.py`, `tools/propose.py`, `rbac.py`). |
| U-14 | `build_vision_gateway` 10줄, `build_okf_openai_vision` 7줄, `build_runtime_model_gateway` 6줄, `build_manager_event_repository` 7줄, `build_manager_responsibility_repository` 6줄, `load_local_env` 21줄입니다. 운영 인입은 `build_okf_ingest_vision`(`runtime.py:3993`)을 씁니다. | 4.2 '사진 판정 사슬', 2.2.2, 6절, 결함 D-35 | `build_vision_gateway`·`DEEPSEEK_VISION_MODEL`은 보류(규칙 7, D-23·D-35). `load_local_env`는 KEEP-F(부록 A). 매니저 builder 2개는 보류(REDESIGN). |
| U-15 | `build_pos_sales_driver` 5줄, `build_nts_business_driver` 3줄, `build_datagokr_grant_driver` 5줄, `LawRefDriver` 6줄, `map_weather_items` 5줄, `map_region_item` 4줄입니다. | 4.2 '외부 공개·파트너 데이터 드라이버' ①~④, 3.2(`law_ref.py`) | 코드는 인프라 영역이 판정합니다. 이 명세는 1.8의 환경 변수 문서 줄(`.env.example:179,189,191,193`)만 따라서 정리합니다. |
| U-16 | 센서 `test_declared_surface_has_a_runtime_path.py`의 `_UNWIRED_USE_CASES`는 `:49-140`에 19개 등재입니다(docstring은 21개라 적어 D-41의 불일치도 그대로입니다). 4.5.3의 use case 레거시 19개와 이름이 일치합니다. | 3.1, 4.1 | 3절 대조표에서 19개 각각을 다룹니다. 하한 `:221`(40)은 0.3의 F-5를 따릅니다. |
| U-17 | `CachedSearcher` 6줄, `StoreSearchCache` 9줄입니다. `evaluation/`에는 `langfuse_client.py`, `langfuse_dataset.py`, `langfuse_eval.py`, `tenant_runtime.py`가 있습니다. | 4.1 '도너 학습 절반', 4.2 '외부 검색 캐시', 'Langfuse 실험 어댑터', '골든 평가 테넌트 워커 그룹' | 3절 대조표에서 다룹니다. `tenant_runtime.py`는 결함 D-20(골든 평가 분기)과 같은 묶음이라 보류 대상입니다. |
| U-18 | `release_gates.py`, `checkpoint_safety.py`, `governance.py`, `observability.py`가 `src/domain/services/`에 있고 `classify_changed_paths`는 10줄(정의·시험)입니다. | 4.1 '계약 전용 규칙 모음', '체크포인트 살균 규칙', 4.2 '배포 자동 분류기' | `release_gates.py`, `governance.py`, `observability.py`는 4.5.3의 76개에 없습니다(운영 도달). `checkpoint_safety.py`는 결함 D-01로 보류, `release_gates.py`의 시험은 D-14로 보류입니다. 4.5.3의 76개 중 이 U-18과 연결된 것은 3절의 `budget.py`, `business_sli.py`, `flywheel.py`, `gate_placement.py`, `golden_runner.py`, `grader.py`, `ingest_metrics.py`, `margin_explanation.py`, `progress.py`, `subagent.py`, `auto_deploy.py`입니다. |
| U-19 | `phase2_foundations.py`는 운영에 도달하는 모듈입니다(`api/pos_webhooks.py:22`가 `ingest_pos_webhook`을, `api/eval_promotion.py:23`, `api/automation.py:25`가 다른 함수를 import). 표시된 9개 함수는 `onboard_tenant`, `set_tenant_policy`, `move_store`, `merge_brand`, `issue_break_glass`, `use_break_glass`, `enforce_quota`, `dispatch_kakao`, `list_inbox`로 모듈 안의 일부입니다. | 4.1의 여러 행, 3.1 `list_inbox` | 목록의 'phase2_foundations.py(9개)'는 모듈이 아니라 그 안의 함수 9개입니다. 모듈은 4.5.3의 76개에 없습니다. `enforce_quota`는 결함 D-02로 보류입니다. |
| U-20 | `web/lib/surfaces.ts:194`의 `navigation`, `web/lib/use-draft.ts:31`의 `useDraft`(주석 언급 `use-unsaved-guard.ts:11`뿐)이 그대로 있습니다. | 2.4.1(웹 영역), 4.4 | 웹 영역 명세의 몫입니다. |
| U-21 | `web/lib/staff-nav.ts:92`의 `staffPending`, `web/app/work/more/page.tsx:51-66`의 `PendingWiring` 사용이 그대로 있습니다. 표시가 낡았습니다. | 결함 D-36 | 삭제 대상이 아니라 표시 정정 대상입니다. 웹 영역의 몫입니다. |

### 2.3 이 절에서 새로 확인한 정정

- U-19의 '모두 호출 0'은 모듈이 아니라 표시된 함수에 한정해서 읽어야 합니다. `phase2_foundations.py`의 다른 함수(`ingest_pos_webhook`, `propose_promotion`, `approve_promotion`, `evaluate_canary`, `fire_automation` 등)는 운영 라우트가 부릅니다. 모듈째 지우면 `api/pos_webhooks.py:22` 등이 깨집니다.
- U-16의 센서 등재는 `_UNWIRED_USE_CASES`이고 줄 범위는 `:49-140`입니다. 목록의 `:54-139`는 등재 항목이 시작하고 끝나는 줄 기준입니다.


## 3. §4.5.3 도달 불가 `src` 모듈 76개 대조표

### 3.1 방법과 결과

목록 4.5.3의 표에서 모듈 경로 76개를 중괄호를 풀어 정리했고, 76개 모두 HEAD에 파일이 있습니다. 같은 76개가 HEAD에서도 운영에서 도달 불가인지를 파이썬 `ast`로 만든 import 그래프로 다시 확인했습니다. 그래프의 뿌리는 `scripts/` 전체와, 배포 정의가 `python -m`이나 uvicorn으로 지목하는 `src` 모듈 6개(`api.main`, `api.ops_relay_main`, `api.plan40_deploy_env`, `api.sandbox_control_main`, `api.worker_main`, `runtime.artifact_manifest`)입니다. 뿌리 63개에서 `src` 파일 683개에 닿고, 닿지 못한 `src` 파일은 80개입니다. 목록의 76개는 전부 그 80개 안에 있고, 나머지 4개는 3.3에서 설명합니다.

표의 '대응 행'은 목록의 어느 절 어느 행이 이 모듈을 다루는지, '목록 등급·판정'은 그 행의 목록상 등급과 판정입니다. 표의 숫자 표기(3.1, 4.1, 2.1.1 등)는 목록의 절 번호이고, 메모의 'X import'는 이 모듈이 X를 import한다는 뜻입니다. 이 영역에서 판정을 새로 내리지 않고, 소관 영역 명세(도메인·애플리케이션은 a1, 인프라는 a2)가 판정합니다. 'src 안 importer / test importer'는 HEAD에서 집계한 `src` 안의 다른 모듈에서의 import 파일 수(모두 도달 불가 모듈입니다)와 `test/`·`e2e/`의 import 파일 수이고, 문자열로 경로를 읽는 센서는 메모에 적었습니다.

결과는 다음과 같습니다. 어느 절에도 직접 대응 행이 없는 모듈은 3개이고(`application/tools/__init__.py`, `application/agents/dtos/__init__.py`, `domain/events/__init__.py`) 4절에서 삭제 명세를 씁니다. 나머지 73개는 모두 목록의 어떤 행과 연결되어 있습니다. 규칙 7 보류에 해당하는 모듈은 3개(`use_cases/notify_deadline.py`의 D-03, `drivers/vision.py`의 D-23·D-35, `evaluation/tenant_runtime.py`의 D-20)이고, 부록 A가 유지로 둔 것은 2개(`golden_runner.py`, `ingest_metrics.py`)입니다. 목록 안에서 서로 다른 행이 같은 모듈에 충돌하는 판정을 내린 곳은 1곳(`use_cases/ingest_sales.py`)입니다.

### 3.2 대조표 (경로는 `src/` 생략)

| 번호 | 모듈 | 4.5.3 묶음 | 대응 행(절) | 목록 등급·판정 | src 안 importer / test importer | 메모 |
|---|---|---|---|---|---|---|
| 1 | `application/use_cases/alert_loss.py` | use case 레거시 | 3.1 'MON-02 마진: alert_loss.py 모듈' | 등급 2 추정(원본 `api/finance.py`) | 0 / 2 | 센서 `_UNWIRED_USE_CASES`에 이름으로 등재(REG ①) |
| 2 | `application/use_cases/compute_margin.py` | use case 레거시 | 3.1 'MON-02 마진: compute_margin.py 모듈' | 등급 2 확실(원본 `margin_calc.py::compute_margin_report`) | 0 / 3 | `PLAN_68A:114`(목록의 `:105`는 HEAD에서 이동)가 조회·계산 경계를 마진 조사 참고로 언급 |
| 3 | `application/use_cases/confirm_schedule.py` | use case 레거시 | 3.1 '근무 확정: confirm_schedule.py'(6절 참고 행 포함) | 등급 2 추정(원본 `api/schedules.py`) | 0 / 4 | `rbac` import. `PLAN_68C`가 시험 `test_confirm_schedule.py`를 회귀 기반으로 지정. `test/security/test_schedule_subject_scope.py:30`은 API가 이 모듈을 import하지 않음을 단언하므로 지워도 참 |
| 4 | `application/use_cases/detect_repeat_miss.py` | use case 레거시 | 4.1 '학습·통지 루프 (EXE-01, MON-03, PEO-01)' | 등급 3(KEEP-P 추정) | 0 / 2 | `events/manual_check_evaluated` import. 계획서 체크박스가 코드와 어긋남(D-17) |
| 5 | `application/use_cases/distribute_declaration.py` | use case 레거시 | 4.1 '배포·서류 엔진 호출자 대기'(+4.2 '진행 중 세션 어댑터') | 등급 3(KEEP-P 확실) | 0 / 3 | `rbac` import. `test_distribution_engine_gaps.py:34-46`의 `_AWAITING_CALLER`가 파일 경로를 문자열로 등재 |
| 6 | `application/use_cases/distribute_manual.py` | use case 레거시 | 4.1 '배포·서류 엔진 호출자 대기' | 등급 3(KEEP-P 확실) | 0 / 1 | `rbac` import. `test_work_plan_supersedes_manual.py:31`이 '존치'로 등재. `PLAN_61:1595-1596`이 지우지 말라고 적음 |
| 7 | `application/use_cases/draft_declaration_from_document.py` | use case 레거시 | 4.1 '배포·서류 엔진 호출자 대기' | 등급 3(KEEP-P 확실) | 0 / 1 | `declaration_draft` import. `_AWAITING_CALLER`에 경로 등재; 문자열 센서: `harness/test_distribution_engine_gaps.py` |
| 8 | `application/use_cases/emit_margin_signal.py` | use case 레거시 | 3.1 'MON-02 마진: emit_margin_signal.py 모듈과 domain/events/margin_signal.py' | 등급 2 추정 | 0 / 1 | `events/__init__`, `events/margin_signal` import |
| 9 | `application/use_cases/grade_manual_check.py` | use case 레거시 | 3.1 '수동 점검 채점 루프' | 등급 2 추정(원본 `judge_against_standard`) | 0 / 2 | `grader` import. `test_exe01_loop.py`가 세 모듈(`notify_missing`, `detect_repeat_miss`, `grade_manual_check`)을 한 루프로 묶음 |
| 10 | `application/use_cases/improve_matching.py` | use case 레거시 | 4.1 '학습·통지 루프' | 등급 3(KEEP-P 추정) | 0 / 2 | `events/grant_outcome`, `events/__init__` import |
| 11 | `application/use_cases/improve_scheduling.py` | use case 레거시 | 4.1 '학습·통지 루프' | 등급 3(KEEP-P 추정) | 0 / 1 |  |
| 12 | `application/use_cases/ingest_sales.py` | use case 레거시 | 3.1 'MON-02 마진: ingest_sales.py의 assess_input_quality와 모듈'(+4.1 'POS 매출 수집 배치') | 등급 2 추정과 등급 3(KEEP-P 추정)이 충돌 | 0 / 5 | 같은 모듈의 `ingest_sales_from_source`와 포트 `SalesSourcePort`를 4.1이 유지 후보로 둠. 모듈째 지우면 4.1 판정과 모순이라 함수 단위 분리가 선행. 3.6의 `sales_snapshots` 테이블과 연동 |
| 13 | `application/use_cases/notify_deadline.py` | use case 레거시 | 4.1 '학습·통지 루프'(결함 D-03) | 등급 3(KEEP-P 추정) + 규칙 7 보류 | 0 / 2 | D-03(마감 통지 미발송)은 '고칠 대상'이라 지우지 않음 |
| 14 | `application/use_cases/notify_missing.py` | use case 레거시 | 4.1 '학습·통지 루프' | 등급 3(KEEP-P 추정) | 0 / 3 |  |
| 15 | `application/use_cases/notify_payment_obligation.py` | use case 레거시 | 4.1 '지급의무 통지'(+4.6 `payment_obligations` 테이블) | 등급 3(DEL-W 추정) | 0 / 3 | entity 1개, service 2개 import. 테이블 정리는 DB 영역 |
| 16 | `application/use_cases/register_recipe.py` | use case 레거시 | 3.1 'MON-02 마진: register_menu_cost(register_recipe.py 모듈)' | 등급 2 확실 | 0 / 4 | `entities/recipe` import |
| 17 | `application/use_cases/register_staff.py` | use case 레거시 | 3.1 '직원 등록: register_staff.py'(결함 D-11) | 등급 2 추정 | 0 / 3 | D-11: `self_consent_ref` 필수 규칙이 라우트에도 있는지 확인한 뒤 제거 |
| 18 | `application/use_cases/run_labor_eligibility.py` | use case 레거시 | 4.1 'LAB-01 노무 서명 게이트' | 등급 3(KEEP-P 확실) | 0 / 1 | `labor_eligibility` import. `lab01_rules.py:24-39`의 `LAB01_REVIEW_PATHS`가 경로를 문자열로 등재 |
| 19 | `application/use_cases/suggest_parking_reserve.py` | use case 레거시 | 4.1 '세무 검토 패키지·직원 작업공간·점주 화면과 주차 적립' | 등급 3(DEL-W 추정) | 0 / 1 | 같은 이름이 `margin_calc.py`에도 있어 D-19의 중복 정의 6건에 해당 |
| 20 | `application/context.py` | application 계약 | 2.1.1 확실(선행 작업 필요) | 등급 1 확실 | 0 / 2 | 보안 시험 불변식 2개를 `run_context` 경로로 옮긴 뒤 삭제. `test_security_gate_scope.py` 기준선 214/846 조정 |
| 21 | `application/mon03_dossier.py` | application 계약 | 2.1.1 확실 | 등급 1 확실 | 0 / 1 | `capability_catalog.py`의 `async_job_kind="mon03_dossier"`는 남김 |
| 22 | `application/notify_boundary.py` | application 계약 | 3.1 '알림 경계: PolicyBoundNotifyPort와 모듈 notify_boundary.py' | 등급 2 추정 | 0 / 1 |  |
| 23 | `application/privileged.py` | application 계약 | 3.1 '특권 행위 인가: authorize_privileged_action' | 등급 2 추정 | 0 / 1 | D-10: `has_dry_run` 항목이 `src/`에 없음. 보안 기준선 영향 |
| 24 | `application/rbac.py` | application 계약 | 4.1 '승인 도구 표면' | 등급 3(DEL-W) | 5 / 2 | importer 5개가 모두 도달 불가: `tools/commit`, `tools/propose`, `use_cases/confirm_schedule`, `distribute_declaration`, `distribute_manual`. 이 5개 중 하나라도 남으면 `rbac.py`를 지울 수 없음 |
| 25 | `application/tools/__init__.py` | application 계약 | 대응 행 없음(독스트링 한 줄뿐인 패키지 파일) | 4절에서 처리 | 0 / 2 | 멤버 `commit.py`, `propose.py`가 모두 사라지면 패키지째 삭제 |
| 26 | `application/tools/commit.py` | application 계약 | 2.1.1(`reject_request` 확실) + 4.1 '승인 도구 표면'(`approve_request`) | 등급 1 확실 + 등급 3 | 0 / 1 | `rbac` import. `test_declared_surface_has_a_runtime_path.py:293,486`이 경로를 문자열로 등재. `test_approval_model.py`가 `approve_request` 사용 |
| 27 | `application/tools/propose.py` | application 계약 | 4.1 '승인 도구 표면' | 등급 3(DEL-W 확실) | 0 / 2 | `rbac` import. `test_id_gen_port_adapter.py`가 `propose_write` 사용(`UuidIdGen` 행과 한 덩어리); 문자열 센서: `harness/test_declared_surface_has_a_runtime_path.py` |
| 28 | `application/automations/run_rule_policy.py` | application 계약 | 4.1 '평가 승격·정지 규칙 계약 (PLAN_11, PLAN_33)'(결함 D-09) | 등급 3(DEL-W 추정) | 0 / 4 | `business_sli` import. D-09: 무인 실행 가드 4종이 `automation_scheduler`에 따로 있는지 확인한 뒤 제거 |
| 29 | `application/agents/use_cases/refresh_criteria.py` | application 계약 | 4.1 '도너 학습 절반 중 평가 기준 갱신·지표' | 등급 3(KEEP-P/DEL-S 추정) | 0 / 1 | `test_donor_reachability.py`의 `_SOURCE_HEALTH_AXIS` 항목 |
| 30 | `application/agents/use_cases/review_metrics.py` | application 계약 | 4.1 '도너 학습 절반 중 평가 기준 갱신·지표' | 등급 3 | 0 / 2 | `_SOURCE_HEALTH_AXIS` 항목; 문자열 센서: `harness/test_donor_reachability.py` |
| 31 | `application/agents/dtos/__init__.py` | application 계약 | 대응 행 없음(빈 패키지 표식) | 4절에서 처리 | 0 / 0 | `test_donor_reachability.py:153`의 `_PACKAGE_MARKERS`에 등재 |
| 32 | `domain/services/budget.py` | 도메인 순수 서비스 | 2.1.2 추정 '모듈 budget.py' | 등급 1 추정 | 1 / 3 | importer는 도달 불가 `subagent.py` 하나. 시험 `test_budget_evaluation.py` 전체 |
| 33 | `domain/services/business_sli.py` | 도메인 순수 서비스 | 4.1 '마진 설명·비즈니스 SLI (PLAN68 검증 자산)'(6절 참고 행) | 등급 3(KEEP-P 추정) | 1 / 3 | importer `run_rule_policy.py`(도달 불가). `PLAN_68C`가 `test_plan40_business_sli.py`를 기존 자산으로 지정 |
| 34 | `domain/services/declaration_draft.py` | 도메인 순수 서비스 | 4.1 '배포·서류 엔진 호출자 대기' | 등급 3(KEEP-P 추정) | 1 / 1 | importer `draft_declaration_from_document.py` |
| 35 | `domain/services/flywheel.py` | 도메인 순수 서비스 | 4.1 '평가 승격·정지 규칙 계약' | 등급 3(KEEP-P 추정) | 0 / 1 | D-15: 소비 지점이던 `kernel.py`가 이미 삭제됨 |
| 36 | `domain/services/gate_placement.py` | 도메인 순수 서비스 | 4.1 '평가 승격·정지 규칙 계약' | 등급 3(KEEP-P 추정) | 0 / 1 | D-15 |
| 37 | `domain/services/golden_runner.py` | 도메인 순수 서비스 | 부록 A 'run_golden_metrics(golden_runner.py)와 ingest_metrics.py'(+2.2.3 `load_golden_dir` 이관 행) | 부록 A 유지(KEEP-F 추정) | 1 / 1 | dc-d는 시험만 import한다고 보지만 dc-a1은 OKF 회귀 기준선 하니스로 판정. importer `okf/golden_loader.py`. 삭제 대상으로 올리지 않음 |
| 38 | `domain/services/grader.py` | 도메인 순수 서비스 | 3.1 '수동 점검 채점 루프' | 등급 2 추정 | 1 / 1 | `PLAN_03:179`의 `grade()` 결정은 순수 함수에 남음 |
| 39 | `domain/services/ingest_metrics.py` | 도메인 순수 서비스 | 부록 A | 부록 A 유지(KEEP-F 추정) | 1 / 1 | importer `golden_runner.py` |
| 40 | `domain/services/labor_eligibility.py` | 도메인 순수 서비스 | 4.1 'LAB-01 노무 서명 게이트' | 등급 3(KEEP-P 확실) | 1 / 2 |  |
| 41 | `domain/services/margin_explanation.py` | 도메인 순수 서비스 | 4.1 '마진 설명·비즈니스 SLI'(6절 참고 행) | 등급 3(KEEP-P 추정) | 0 / 1 | `PLAN_68C`가 `test_margin_explanation_grounding.py`를 원천 근거 eval로 지정 |
| 42 | `domain/services/payment_obligation.py` | 도메인 순수 서비스 | 4.1 '지급의무 통지' | 등급 3(DEL-W 추정) | 1 / 1 | entity import |
| 43 | `domain/services/payment_obligation_notice.py` | 도메인 순수 서비스 | 4.1 '지급의무 통지' | 등급 3(DEL-W 추정) | 1 / 0 | entity import. 시험 직접 import 0(use case 시험이 경유) |
| 44 | `domain/services/progress.py` | 도메인 순수 서비스 | 4.1 '평가 승격·정지 규칙 계약' | 등급 3(KEEP-P 추정) | 0 / 2 | D-15 |
| 45 | `domain/services/subagent.py` | 도메인 순수 서비스 | 2.1.1(`authorize_subagent_tool`) + 2.1.2(`debit_parent_ledger`, `plan_memory_egress`) | 등급 1 확실 + 추정 | 0 / 2 | `budget` import. D-16: PLAN_44의 '존치' 판정 재검토 |
| 46 | `domain/entities/payment_obligation.py` | 도메인 순수 서비스 | 4.1 '지급의무 통지' | 등급 3(DEL-W 추정) | 3 / 3 | importer 3개(`notify_payment_obligation`, `payment_obligation`, `payment_obligation_notice`)가 모두 도달 불가 |
| 47 | `domain/entities/recipe.py` | 도메인 순수 서비스 | 3.1 'MON-02 마진: domain/entities/recipe.py' | 등급 2 추정 | 1 / 6 | importer `register_recipe.py`. 시험 6파일이 import |
| 48 | `domain/events/__init__.py` | 도메인 순수 서비스 | 대응 행 없음(독스트링 한 줄뿐인 패키지 파일) | 4절에서 처리 | 3 / 5 | importer 3개(`detect_repeat_miss`, `emit_margin_signal`, `improve_matching`)가 모두 도달 불가 |
| 49 | `domain/events/grant_outcome.py` | 도메인 순수 서비스 | 4.1 '학습·통지 루프' | 등급 3(KEEP-P 추정) | 1 / 2 | importer `improve_matching.py` |
| 50 | `domain/events/manual_check_evaluated.py` | 도메인 순수 서비스 | 4.1 '학습·통지 루프' | 등급 3(KEEP-P 추정) | 1 / 2 | importer `detect_repeat_miss.py`. `PLAN_03:135`가 미체크 작업으로 적음 |
| 51 | `domain/events/margin_signal.py` | 도메인 순수 서비스 | 3.1 'MON-02 마진: emit_margin_signal.py 모듈과 domain/events/margin_signal.py' | 등급 2 추정 | 1 / 1 | importer `emit_margin_signal.py` |
| 52 | `domain/agents/interfaces/audit.py` | 도메인 순수 서비스 | 4.1 '도너 학습 절반 중 평가 기준 갱신·지표' | 등급 3 | 2 / 0 | importer `refresh_criteria`, `review_metrics`. `_SOURCE_HEALTH_AXIS` 항목; 문자열 센서: `harness/test_donor_reachability.py` |
| 53 | `domain/agents/interfaces/criteria.py` | 도메인 순수 서비스 | 4.1 '도너 학습 절반 중 평가 기준 갱신·지표' | 등급 3 | 1 / 0 | importer `refresh_criteria`; 문자열 센서: `harness/test_donor_reachability.py` |
| 54 | `domain/agents/value_objects/criteria_feedback.py` | 도메인 순수 서비스 | 4.1 '도너 학습 절반 중 평가 기준 갱신·지표' | 등급 3 | 2 / 1 | importer `refresh_criteria`, `interfaces/criteria`; 문자열 센서: `harness/test_donor_reachability.py` |
| 55 | `domain/agents/value_objects/metrics.py` | 도메인 순수 서비스 | 4.1 '도너 학습 절반 중 평가 기준 갱신·지표' | 등급 3 | 4 / 2 | importer 4개(`refresh_criteria`, `review_metrics`, `interfaces/audit`, `persistence/audit_repo`)가 모두 도달 불가; 문자열 센서: `harness/test_donor_reachability.py` |
| 56 | `infrastructure/agents/mcp_client.py` | 인프라 어댑터 | 4.2 'MCP 인바운드 서버'(U-01) | 등급 3(KEEP-P 추정) | 0 / 1 | `_AWAITING_CUTOVER` 항목; 문자열 센서: `harness/test_donor_reachability.py` |
| 57 | `infrastructure/agents/external/models.py` | 인프라 어댑터 | 3.2 '도너 모델 빌더(게이트웨이 우회 경로)' | 등급 2 확실(원본 `GatewayBoundModelFactory`) | 0 / 4 | `_DELIBERATELY_UNUSED` 항목(도달하면 우회 신호). `test_donor_reachability.py:383`의 시험과 live e2e 2개가 `build_review_model`을 씀 |
| 58 | `infrastructure/agents/external/search_cache.py` | 인프라 어댑터 | 4.2 '외부 검색 캐시'(+4.1 '외부 검색 캐시 포트') | 등급 3(KEEP-P 확실) | 0 / 1 | `_SEARCH_AXIS` 항목; 문자열 센서: `harness/test_donor_reachability.py` |
| 59 | `infrastructure/agents/persistence/audit_repo.py` | 인프라 어댑터 | 4.2 '도너 학습 절반 중 감사 어댑터' | 등급 3(KEEP-P 추정) | 0 / 1 | `_SOURCE_HEALTH_AXIS` 항목. `domain/agents/value_objects/metrics` import; 문자열 센서: `harness/test_donor_reachability.py` |
| 60 | `infrastructure/api/deep_agent_jobs.py` | 인프라 어댑터 | 2.2.2 추정 'PostgresDeepAgentJobService 모듈 전체'(U-08) | 등급 1 추정 | 0 / 2 | F06을 `grants.py`의 dossier 봉투로만 읽는 결정이 유지되는지 확인한 뒤 삭제. 시험 435줄 |
| 61 | `infrastructure/deploy/auto_deploy.py` | 인프라 어댑터 | 4.2 '배포 자동 분류기' | 등급 3(KEEP-P 추정) | 0 / 1 | `.infra/spec.md:597-600`(W10) |
| 62 | `infrastructure/drivers/law_ref.py` | 인프라 어댑터 | 3.2 '법제처 참조 드라이버(초기 설계) law_ref.py 전체' | 등급 2 추정(원본 `drivers/law.py`) | 0 / 1 | `PLAN_02:115,168-170` 문서 정정 |
| 63 | `infrastructure/drivers/region.py` | 인프라 어댑터 | 4.2 '외부 공개·파트너 데이터 드라이버 ④ 소진공 상권·기상 매퍼'(+4.1 값 객체) | 등급 3(DEL-T 추정, 애매) | 0 / 1 |  |
| 64 | `infrastructure/drivers/vision.py` | 인프라 어댑터 | 4.2 '사진 판정 사슬'(U-14, 결함 D-23·D-35) | 등급 3 + 규칙 7 보류 | 0 / 10 | `_vision_driver_satisfies_the_port`는 KEEP-F(부록 A). 계획서 체크가 자기신고라 보류 |
| 65 | `infrastructure/drivers/weather.py` | 인프라 어댑터 | 4.2 '외부 공개·파트너 데이터 드라이버 ④' | 등급 3(DEL-T 추정, 애매) | 0 / 1 |  |
| 66 | `infrastructure/evaluation/langfuse_client.py` | 인프라 어댑터 | 4.2 'Langfuse 실험 어댑터' | 등급 3(KEEP-P 확실) | 0 / 4 | `test_langfuse_boundary.py:129-170`의 등재 항목 |
| 67 | `infrastructure/evaluation/langfuse_dataset.py` | 인프라 어댑터 | 4.2 'Langfuse 실험 어댑터' | 등급 3(KEEP-P 확실) | 1 / 1 | importer `langfuse_client.py` |
| 68 | `infrastructure/evaluation/langfuse_eval.py` | 인프라 어댑터 | 4.2 'Langfuse 실험 어댑터' | 등급 3(KEEP-P 확실) | 0 / 3 |  |
| 69 | `infrastructure/evaluation/tenant_runtime.py` | 인프라 어댑터 | 4.2 '골든 평가 테넌트 워커 그룹'(U-17, 결함 D-20) | 등급 3 + 규칙 7 보류 | 0 / 1 | D-20: tick 골든 분기가 매번 오류를 남김. factory 배선 또는 정정이 먼저(PLAN_58:1253-1286의 3안) |
| 70 | `infrastructure/okf/adapter.py` | 인프라 어댑터 | 3.2 'FsOKFAdapter 그룹' | 등급 2 확실(원본 `AgeOKFAdapter`) | 0 / 1 | `backlinks`, `validate` import. D-24: AGE 어댑터에 타 테넌트 0건 격리 시험이 있는지 확인이 선행 |
| 71 | `infrastructure/okf/backlinks.py` | 인프라 어댑터 | 3.2 'FsOKFAdapter 그룹'(`build_backlink_index`) | 등급 2 추정 | 1 / 1 | importer `adapter.py`. `test_memory_citations_resolve.py:21`은 독스트링 언급뿐 |
| 72 | `infrastructure/okf/golden_loader.py` | 인프라 어댑터 | 2.2.3 이관 'load_golden_dir'(`golden_runner.py`와 한 묶음) | 등급 1 이관 | 0 / 1 | importer 0, 시험 `test_golden_runner.py` 4개 중 3개. dc-a1이 `golden_runner.py`를 KEEP-F로 둠(부록 A) |
| 73 | `infrastructure/okf/validate.py` | 인프라 어댑터 | 3.2 'FsOKFAdapter 그룹'(`validate.py` 전체) | 등급 2 확실 | 2 / 1 | importer `adapter.py`, `backlinks.py` |
| 74 | `infrastructure/persistence/rendered_result_store.py` | 인프라 어댑터 | 3.2 'PostgresRenderedResultStore' | 등급 2 추정(원본 `WorkPlan` 경로) | 0 / 1 | `test_work_plan_supersedes_manual.py:1-33`, 3.6의 `rendered_result` 계열과 연동 |
| 75 | `infrastructure/policy/static_policy_provider.py` | 인프라 어댑터 | 3.2 '정적 정책 공급자(시험 대역)' | 등급 2 이관 필요(삭제 아님) | 0 / 13 | 시험 10파일이 fixture로 씀. `test/` 보조 모듈로 이동 |
| 76 | `infrastructure/runtime/id_gen.py` | 인프라 어댑터 | 4.2 'UUID id 생성기'(+4.1 '승인 도구 표면') | 등급 3(DEL-W 추정) | 0 / 1 | `_uuid_id_gen_satisfies_the_port`는 KEEP-F(부록 A). `propose_write`와 한 덩어리 |

### 3.3 목록의 76개 밖에서 도달 불가로 나온 4개

이 명세의 분석(뿌리 63개)에서는 도달 불가 `src` 파일이 80개 나왔고, 목록의 76개 외에 `src/infrastructure/agents/mcp_seam.py`, `src/infrastructure/agents/mcp/__init__.py`, `mcp/handlers.py`, `mcp/server.py`가 더 있었습니다. 목록은 706개 중 630개가 도달한다고 적었으므로 706 - 630 = 76입니다. 두 분석의 차이는 뿌리의 정의에서 나온 것으로 추정합니다. `mcp/server.py`에 `if __name__ == "__main__":` 가드(`:133`)가 있어 목록의 분석이 이 파일을 뿌리로 집계한 것으로 보입니다. `server.py`가 `handlers`와 `mcp/__init__`을 최상위에서 import(`:29`)하고 `mcp_seam`을 함수 안에서 import(`:63`)하므로, 이 네 파일이 함께 도달로 잡혔다고 읽습니다.

이 네 파일은 이 명세에서 판정하지 않습니다. 4.2 'MCP 인바운드 서버'(U-01) 행과 인프라 영역 명세를 따릅니다. 다만 센서 `test_donor_reachability.py:77-81`의 `_AWAITING_CUTOVER`가 `mcp_seam`, `mcp_client`, `mcp/__init__`, `mcp/server`, `mcp/handlers` 다섯 항목을 같은 소유 계획(PLAN_45 Phase 5)으로 묶어 등재합니다. 따라서 3.2의 `mcp_client.py`와 이 네 파일은 같은 커밋에서 같은 판정을 받아야 합니다. 시험은 `test/unit/agents/infrastructure/test_mcp_handlers.py`, `test/unit/agents/test_mcp_tier_gate.py`, `test/integration/test_mcp_tenant_scope_pg.py`가 이 네 파일을 import합니다.

### 3.4 삭제 순서와 함께 움직이는 제약

| 번호 | 제약 | 근거 | 영향 |
|---|---|---|---|
| K-1 | `rbac.py`는 importer 5개가 모두 남아 있는 동안 지울 수 없습니다. importer는 `tools/commit.py`, `tools/propose.py`, `use_cases/confirm_schedule.py`, `use_cases/distribute_declaration.py`, `use_cases/distribute_manual.py`입니다. | `git grep -nw rbac -- src`로 확인했습니다. 그중 `distribute_declaration`, `distribute_manual`은 목록 4.1의 '배포·서류 엔진 호출자 대기' 행에서 KEEP-P 확실이고 `PLAN_61:1595-1596`이 지우지 말라고 적습니다. 4.1의 '승인 도구 표면' 행은 '승인 표면을 합칠지 접을지' 사용자 결정이 필요하다고 적습니다. | 4.1의 '승인 도구 표면' 행이 결정되고 `distribute_*` 두 모듈도 지워지기 전에는 `rbac.py`를 삭제 목록에 올리지 않습니다. 시험 `test/security/test_rbac_matrix.py`, `test_declaration_distribution_authority.py`가 `rbac`을 직접 import하므로 지울 때 이 두 시험의 처분도 정해야 합니다. 11절에 올립니다. |
| K-2 | `application/tools/__init__.py`는 `commit.py`와 `propose.py`가 둘 다 지워질 때만 지웁니다. | 두 파일이 패키지의 유일한 멤버입니다. | 4.2에서 같은 커밋 조건으로 다룹니다. |
| K-3 | `domain/events/__init__.py`는 `grant_outcome.py`, `manual_check_evaluated.py`, `margin_signal.py` 세 파일이 모두 지워질 때만 지웁니다. | 세 파일이 패키지의 유일한 멤버이고 importer `detect_repeat_miss`, `emit_margin_signal`, `improve_matching`이 모두 `events/__init__`도 함께 import합니다. `grant_outcome`, `manual_check_evaluated`는 목록 4.1에서 KEEP-P 추정입니다. | 두 모듈이 남으면 `__init__.py`도 남습니다. 4.3에서 다룹니다. |
| K-4 | 사용 사례 모듈 수가 40 미만이 되면 `test_the_use_case_import_graph_is_not_empty`가 실패합니다. | 현재 `src/application/use_cases/`의 추적 모듈은 54개이고 하한은 `test_declared_surface_has_a_runtime_path.py:221`의 `>= 40`입니다. | 15개 이상을 지우면 하한을 낮춰야 합니다. 4.5.3의 사용 사례 19개를 모두 지우면 35개입니다. 하한을 낮추는 편집은 소관 영역(a1) 명세에 있어야 하고, 이 명세는 위치만 표시합니다. |
| K-5 | 모듈을 지울 때 이름을 문자열로 등재한 센서 항목을 같은 커밋에서 지워야 합니다. | `_UNWIRED_USE_CASES`는 `:251`의 `stale` 단언이 등재 이름이 실제 미배선 목록에 없으면 실패시킵니다. `test_donor_reachability.py`의 `INTENDED_UNREACHABLE`은 `now_reachable = intended - unreachable` 방향이 실패시킵니다(지운 모듈은 `unreachable`에도 없으므로 '등재만 남은 것'으로 잡힙니다). | 3.2의 메모 열에 센서 이름이 적힌 모듈을 지우는 커밋은 해당 등재 줄을 함께 지웁니다. 단, `run_labor_eligibility`는 `test_declared_surface_has_a_runtime_path.py:528-532`가 `_UNWIRED_USE_CASES`에 있어야 한다고 단언하므로 4.1 'LAB-01'이 KEEP이면 그대로 둡니다. |
| K-6 | `golden_runner.py`, `ingest_metrics.py`는 부록 A가 유지로 두고, `okf/golden_loader.py`는 2.2.3이 '이관'으로 둡니다. | importer 관계는 `golden_loader` → `golden_runner` → `ingest_metrics`이고 시험 `test/unit/okf/test_golden_runner.py`가 로더를 씁니다. | 로더를 지우면 `golden_runner`는 영향이 없지만 `test_golden_runner.py` 4개 중 3개가 사라집니다. 2.2.3의 이관 여부는 a2 명세가 정합니다. |


## 4. 어느 절에도 대응 행이 없는 모듈 3개의 삭제 명세

목록 4.5.3은 이 3개를 'application 계약'과 'domain 계약' 묶음에 넣었지만, 3절의 대조에서 이들을 직접 다루는 다른 행은 없었습니다. 셋 모두 `__init__.py`이며 소유 영역 명세는 멤버 모듈을 판정하고 패키지 표식은 판정하지 않을 가능성이 크므로, 이 명세가 처분을 적습니다. PLAN68 증거 파일(`docs/release/plan68/evidence/**/freeze.json`, `source-manifest.json`, `qualification.json`)에는 이 경로들이 과거 시점의 파일 목록과 해시로 적혀 있습니다. 이 파일들을 읽는 센서는 없고(`test_plan68_verification_inventory.py:323`은 존재하지 않는 증거 경로를 만들어 거부 동작을 시험하는 줄입니다), 동결된 기록이므로 고치지 않습니다.

### 4.1 `src/application/agents/dtos/__init__.py`

| 열 | 내용 |
|---|---|
| 목록 위치 | §4.5.3 'application 계약' 묶음(`:537`). 대응하는 다른 행은 없습니다. |
| 판정 | 삭제(등급 3 승인 범위, 무조건) |
| 현재 위치 | 0바이트 파일 1개(추적됨). 같은 디렉터리에는 다른 파일이 없습니다. 상위 `src/application/agents/`에는 `use_cases/`와 `services/`가 남습니다. |
| 참조 확인 | `git grep -n -e "agents/dtos" -e "agents\.dtos"`를 `archive/reference`만 빼고 전체에 실행했습니다. 코드, 스크립트, 웹, 배포 정의에서는 0건이고, 센서 `test_donor_reachability.py:153` 한 줄(`_PACKAGE_MARKERS`), 문서 `docs/audits/diagnosis_20260827_원본/07_dead_code.md:82,323,326`(과거 진단 기록), PLAN68 증거 JSON 다수(동결 기록)가 이름을 갖습니다. 동적 import 문자열은 없습니다. 이 센서의 도달성 계산 범위는 `_DONOR_TREES`(도너 3개 트리)이며 `application/agents/dtos`가 그 안에 있어 등재가 필요했습니다. |
| 함께 지울 것 | 없음. 파일이 사라지면 디렉터리는 git에서 사라집니다. 로컬의 `__pycache__` 디렉터리는 추적되지 않으므로 지울 대상이 아닙니다. |
| 함께 고칠 것 | `test/harness/test_donor_reachability.py:153`의 `"src.application.agents.dtos.__init__": "패키지 표식",` 한 줄을 지웁니다. 같은 커밋이어야 합니다. 파일만 지우고 등재를 남기면 `test_unreachable_donor_modules_match_the_intended_list`의 `now_reachable` 방향(`:331`)이 실패합니다. |
| 위험 | 낮음. `src.application.agents.dtos`를 import하는 코드가 없으므로 동작이 바뀌지 않습니다. 네임스페이스 패키지 규칙으로 디렉터리가 없어도 Python 3은 import를 허용하므로, 나중에 `dtos` 모듈을 새로 만들 때는 `__init__.py` 없이도 동작하지만 이 레포 관례(다른 도너 패키지는 `__init__.py` 보유)에 맞추려면 그때 다시 만들고 `_PACKAGE_MARKERS`에 등재합니다. |

### 4.2 `src/application/tools/__init__.py`

| 열 | 내용 |
|---|---|
| 목록 위치 | §4.5.3 'application 계약' 묶음(`:537`), 연관 행은 4.1 '승인 도구 표면' |
| 판정 | 조건부 삭제(같은 커밋에서 `commit.py`, `propose.py`가 모두 삭제될 때) |
| 현재 위치 | 독스트링 한 줄(85바이트)만 있는 패키지 파일. 패키지 멤버는 `commit.py`, `propose.py` 둘뿐입니다. |
| 참조 확인 | `git grep -n -e "application/tools" -e "application\.tools"`를 `archive/reference`와 `docs`를 빼고 실행했습니다. import는 시험 둘(`test/unit/application/test_approval_model.py:8-9`, `test/unit/runtime/test_id_gen_port_adapter.py:22`)뿐이고, 문자열 센서는 `test_declared_surface_has_a_runtime_path.py:293,486`(사유 문장과 오류 메시지 안의 경로)입니다. `src/`, `scripts/`, `web/`, `deploy/`에서는 0건입니다. 다른 문서 언급은 `docs/plans/PLAN_01_foundation.md:268`(완료 체크 기록), 진단 문서 `07_dead_code.md:358`('후보')입니다. |
| 함께 지울 것 | `commit.py`, `propose.py`(3.2의 26번, 27번 행)가 먼저 판정됩니다. 그 판정이 '삭제'일 때 이 `__init__.py`를 같은 커밋에 넣습니다. 시험은 `test/unit/application/test_approval_model.py`(파일 전체가 이 두 도구를 시험), `test/unit/runtime/test_id_gen_port_adapter.py`의 `propose_write`를 쓰는 2개(목록 4.1이 '함께 지울 시험'으로 지정). |
| 함께 고칠 것 | `test_declared_surface_has_a_runtime_path.py`: `_PORTS_WITHOUT_AN_ADAPTER["ApprovalGate"]`(`:293`)의 사유 문장과 `test_the_adapterless_port_reasons_still_hold`(`:470-500`)는 `propose.py` 파일이 있다고 단언(`:484-488`)하므로 함께 삭제 또는 재작성합니다. 포트 `ApprovalGate`(`src/domain/interfaces/ports/state_runtime.py:224`)와 엔티티 `domain/entities/write.py`는 목록 4.1이 같은 묶음으로 둔 대상이며 소관은 a1 명세입니다. |
| 위험 | 중간. `commit.py`, `propose.py` 처분이 '사용자가 승인 표면을 합칠지 접을지 정해야 함'이라고 목록이 적은 행과 연결되어 있어, 결정이 없으면 이 파일은 지우지 않습니다. 둘 중 하나만 지우면 이 `__init__.py`는 남깁니다. |

### 4.3 `src/domain/events/__init__.py`

| 열 | 내용 |
|---|---|
| 목록 위치 | §4.5.3 'domain 계약' 묶음. 연관 행은 3.1 'MON-02 마진: emit_margin_signal.py 모듈과 domain/events/margin_signal.py', 4.1 '학습·통지 루프' |
| 판정 | 조건부 삭제(세 멤버 `grant_outcome.py`, `manual_check_evaluated.py`, `margin_signal.py`가 모두 지워질 때) |
| 현재 위치 | 독스트링 한 줄(74바이트)만 있는 패키지 파일. 멤버는 위 세 모듈입니다. |
| 참조 확인 | `git grep -n -e "domain/events" -e "domain\.events"`를 `archive/reference`와 `docs`를 빼고 실행했습니다. `src/`의 importer는 3개(`detect_repeat_miss.py:12`, `emit_margin_signal.py:12`, `improve_matching.py:14`)이고 모두 하위 모듈을 직접 import합니다(`from src.domain.events.<모듈> import ...`). 패키지 `__init__`의 심볼을 재수출해서 쓰는 곳은 없습니다. 시험 importer 5개: `test/e2e/test_exe01_loop.py`, `test_mon02.py`, `test_mon03_loop.py`, `test/unit/mon/test_grant_telemetry.py`, `test/unit/test_exe01_telemetry.py`. 센서나 배포 정의에서 이름이 나오는 곳은 없습니다. |
| 함께 지울 것 | 세 멤버가 모두 삭제될 때에 한해 위 시험 5개를 함께 정리합니다(소관 영역 명세의 몫이며, 이 시험들은 이벤트 정의에 직접 의존합니다). |
| 함께 고칠 것 | 없음(이 파일은 등재 센서에 이름이 없습니다). |
| 위험 | 3.4의 K-3와 같습니다. `grant_outcome.py`, `manual_check_evaluated.py`는 목록 4.1에서 KEEP-P 추정이므로, 학습·통지 루프가 유지되면 이 `__init__.py`도 남습니다. 지금 시점의 권고는 '삭제하지 않음, 소관 명세의 결정을 따름'입니다. |


## 5. §2.7.1 시험 지원 코드 DEL-0 5건

다섯 건 모두 HEAD에서 정의만 있고 사용처가 없음을 `git grep -n -I`로 다시 확인했습니다(`archive/reference` 제외, `docs/`·증거 JSON 포함). 아래 항목에서 '동결 기록'은 `docs/release/plan68/evidence/**`의 `freeze.json`, `source-manifest.json`, `qualification.json`이 과거 시점의 파일 목록과 해시로 경로를 적고 있다는 뜻이며, 이 파일들을 읽는 센서는 없고 고치지 않습니다.

### 5.1 `e2e/fixtures/surfaces.ts` 파일 전체

| 열 | 내용 |
|---|---|
| 목록 위치 | §2.7.1 첫 행 |
| 판정 | 삭제 |
| 현재 위치 | `e2e/fixtures/surfaces.ts`(29줄). `PRODUCT_SURFACES`(`:10`), `NARROW_EXTRA_SURFACES`(`:26`), `NARROW_WIDTHS`(`:29`)를 export합니다. |
| 참조 확인 | `PRODUCT_SURFACES`, `NARROW_EXTRA_SURFACES`, `NARROW_WIDTHS`, `fixtures/surfaces` 어느 이름도 정의 3줄 외에 코드나 설정에서 나오지 않습니다. 동결 기록 JSON 12개(`docs/release/plan68/evidence/...`)에 경로가 있습니다. 이 목록을 '한 곳이 소유한다'고 적은 파일 머리말과 달리 `e2e/tests/readable-surfaces.spec.ts`는 자체 `SURFACES` 배열을 쓰며(`:21` 이후, 경로 55개) 이 모듈을 import하지 않습니다. `e2e/tests/shell-narrow.spec.ts`도 import하지 않습니다. 이 파일의 목록은 32개이고 spec 목록 55개에 모두 들어 있으며, spec에만 있는 경로가 23개(`/manager`, `/ops/standards` 등)이므로 이미 낡은 사본입니다. 센서 중 `e2e/fixtures/*`를 열거하는 것은 없습니다(`test_live_e2e_harness_contract.py:897-919`는 `db.ts` 하나만 봅니다). |
| 함께 지울 것 | 없음. |
| 함께 고칠 것 | 없음. `readable-surfaces.spec.ts`의 '여기 없는 화면은 검사되지 않는다' 문구는 그 파일 자신의 `SURFACES`를 가리키므로 그대로 둡니다. |
| 위험 | 낮음. 지우면 '단일 소유 목록'이라는 오해가 사라집니다. 반대로 이 목록을 살려 두 spec이 import하게 만드는 길도 있으나, 그것은 삭제가 아니라 설계 변경이라 이 명세 범위 밖입니다. 검증은 `pnpm run typecheck:e2e`(실행하지 않음)입니다. |

### 5.2 `DEMO_STORES`

| 열 | 내용 |
|---|---|
| 목록 위치 | §2.7.1 둘째 행 |
| 판정 | 삭제 |
| 현재 위치 | `e2e/demo/harness.ts:30-31`(주석 1줄과 `export const DEMO_STORES = ['칠곡점', '해운대점', '수성점'] as const;` 1줄) |
| 참조 확인 | `git grep -n -I -w DEMO_STORES`가 정의 1줄과 문서만 출력합니다(코드 사용 0). 같은 파일의 `DEMO_CASES`(`:34`)는 매장 이름을 리터럴로 직접 적으므로 이 상수에 의존하지 않습니다. 센서 `test_live_e2e_harness_contract.py:695`는 같은 파일에서 `DEMO_STORE_ID`를 정규식 `^export const DEMO_STORE_ID = '...';$`로 찾으므로 `DEMO_STORES` 삭제와 무관합니다. |
| 함께 지울 것 | 없음. |
| 함께 고칠 것 | 없음. 삭제할 줄 바로 뒤의 빈 줄 1개도 정리합니다. |
| 위험 | 낮음. 단, `DEMO_CASES`가 '시연 시드가 만드는 케이스'로 매장 이름을 갖고 있어 매장 목록 상수가 없어도 시드와의 대조는 `DEMO_CASES`가 합니다. |

### 5.3 `returnToStaffInspectionList`

| 열 | 내용 |
|---|---|
| 목록 위치 | §2.7.1 셋째 행 |
| 판정 | 삭제 |
| 현재 위치 | `e2e/hq/hq03-execution-steps.ts:151-155`(함수 5줄) |
| 참조 확인 | 이름은 정의 1줄과 문서뿐입니다. 같은 파일의 다른 export는 `hq03-execution.spec.ts:14`, `hq-revision.spec.ts:9`, `hq-document-revision.spec.ts:7`이 import합니다. 이 파일의 텍스트를 읽는 센서 `test/harness/test_operation_authoring_surface_gap.py:86-93`는 `'이 기준으로 점검 생성'` 문구와 `.post/.put/.patch(... operations)` 부재만 단언하므로 이 함수 삭제와 무관합니다. |
| 함께 지울 것 | 없음. |
| 함께 고칠 것 | 없음. 함수가 쓰던 import(`expect`, `Page`)는 같은 파일의 다른 함수가 쓰므로 그대로 둡니다. |
| 위험 | 낮음. 파일 끝의 함수라 삭제 뒤 마지막 줄바꿈만 확인합니다. |

### 5.4 `PACKAGE_PREFIX`

| 열 | 내용 |
|---|---|
| 목록 위치 | §2.7.1 넷째 행 |
| 판정 | 삭제 |
| 현재 위치 | `test/support/composition_source.py:29-30`(주석 1줄과 `PACKAGE_PREFIX = "src/infrastructure/composition/"`) |
| 참조 확인 | `git grep -n -I -e PACKAGE_PREFIX`가 정의 1줄과 문서만 출력합니다. 이 모듈에는 `__all__`이 없고 파일 안에서도 쓰지 않습니다. 이 모듈을 import하는 시험 17개 파일(`test/harness/*`, `test/unit/*`)은 `composition_source`, `composition_trees`, `composition_definition`, `called_name`만 가져옵니다. |
| 함께 지울 것 | 없음. |
| 함께 고칠 것 | 없음. 다음 항목(5.5)과 같은 파일이라 같은 커밋에서 처리합니다. |
| 위험 | 낮음. |

### 5.5 `composition_relative_paths`

| 열 | 내용 |
|---|---|
| 목록 위치 | §2.7.1 다섯째 행 |
| 판정 | 삭제 |
| 현재 위치 | `test/support/composition_source.py:48-50`(함수 3줄과 앞뒤 빈 줄) |
| 참조 확인 | `git grep -n -I -e composition_relative_paths`가 정의 1줄과 문서만 출력합니다. 위 5.4와 같은 import 대조에서 이 이름을 가져오는 시험은 없습니다. 함수 본문이 쓰는 `ROOT`는 `PACKAGE`(`:27`)도 쓰므로 남깁니다. |
| 함께 지울 것 | 없음. |
| 함께 고칠 것 | 없음. 삭제 뒤 `uv run ruff check test/support/composition_source.py`로 미사용 import가 생기지 않았는지 확인합니다(실행하지 않음). 이 파일의 `ast`, `Path` import는 남은 함수가 계속 씁니다. |
| 위험 | 낮음. 모듈 독스트링의 '개체수 대조' 문구는 `composition_files()`의 최소 3개 검사(`:38-44`)를 가리키므로 이 삭제와 무관합니다. |

## 6. §2.7.2 scripts DEL-0·DEL-T와 자기점검 전용 fixture

### 6.1 `scripts/dev/capture_surface.mjs`

| 열 | 내용 |
|---|---|
| 목록 위치 | §2.7.2 첫 행 |
| 판정 | 삭제(확신 보통, 사람이 손으로 부르는 도구이므로 11절에 올림) |
| 현재 위치 | `scripts/dev/capture_surface.mjs`(64줄). `@playwright/test`의 `chromium`만 import합니다(`:14`). |
| 참조 확인 | `git grep -n -I -F capture_surface`를 전체에 실행하면 자기 머리말(`:9,35`), `scripts/README.md:99`, 동결 기록 JSON, 목록과 근거 보고서뿐입니다. 루트·`web/` `package.json`, `.github/workflows/`, `deploy/**/Dockerfile`, `infra/`, `test/`, `e2e/`, `.claude/`에는 0건입니다. 의존하는 `@playwright/test`는 e2e 전체가 쓰므로 사용되지 않는 패키지가 남지 않습니다. 마지막 변경은 2026-09-03 폴더 재편 커밋(`258cd250`)이어서 최근에 손본 흔적이 없습니다. |
| 함께 지울 것 | 없음(시험 참조 0건). |
| 함께 고칠 것 | `scripts/README.md`: `:94`의 제목 `dev/` 절 제목의 개수 `(4)`를 `(3)`으로, `:99`의 행을 삭제합니다. 색인 개수와 표 행 수가 맞아야 이 README를 읽는 사람이 어긋남을 의심하지 않습니다(README 안내 4번 '이 표에 한 줄 더한다'). |
| 위험 | 낮음. 레포는 '렌더 결과를 사람 눈으로 확인한다'는 규칙을 두고 있어 이 도구가 그 용도로 쓰일 수 있습니다. 같은 일은 Playwright MCP 스크린샷으로도 할 수 있어 대체 수단은 있습니다. |

### 6.2 `scripts/tools/read_subagent_report.py`

| 열 | 내용 |
|---|---|
| 목록 위치 | §2.7.2 둘째 행, 결함 D-49 |
| 판정 | 보류(규칙 7의 D-49) |
| 현재 위치 | `scripts/tools/read_subagent_report.py`(143줄), 시험 `test/unit/test_read_subagent_report.py`(135줄, 5건), 색인 `scripts/README.md:114` |
| 참조 확인 | 레포 안 호출자는 시험과 자기 사용법 머리말(`:22-24`)뿐이고, `docs/plans/PLAN_49_mypaiso_frontend.md:783,1505`가 이 경로를 '고정했다'고 적습니다. `docs/release/plan68/HANDOFF_next_agent_20261005.md:253`은 홈 사본 경로를 가리킵니다. 목록 D-49는 이 항목을 삭제가 아니라 '홈 사본과 맞출 대상'으로 분류했습니다. 이 명세는 위치만 확인했습니다. |
| 함께 지울 것 / 고칠 것 | 없음. |
| 위험 | 지우면 레포만 클론한 사람에게 회수 도구가 없어집니다. |

### 6.3 자기점검 전용 fixture `tenant_a`, `tenant_b`, `fake_state_repo`

| 열 | 내용 |
|---|---|
| 목록 위치 | §2.7.2 셋째~다섯째 행, 근거 보고서 §4의 7번 |
| 판정 | 삭제(시험 수정을 동반, 확신 낮음) |
| 현재 위치 | `test/conftest.py`의 `tenant_a`(`:757-760`), `tenant_b`(`:762-765`), `fake_state_repo`(`:781-784`). 각각 `@pytest.fixture` 줄 포함 4줄입니다. |
| 참조 확인 | `git grep -n -E` 로 세 이름을 `test/` 안에서 찾고 `usefixtures`, `getfixturevalue`, `parametrize` 사용을 따로 봤습니다. 소비자는 `test/harness/test_harness_selfcheck.py`의 `test_fixtures_wire`(`:44`, `tenant_a`와 `fake_state_repo`)와 `test_tenant_isolation_invariant`(`:77`, `tenant_a`와 `tenant_b`)뿐입니다. 다른 `conftest.py`에 같은 이름의 fixture는 없습니다. 이 파일의 머리말(`:1-6`)은 '테스트 인프라(픽스처·페이크·계약·마커)가 살아있다'를 증명하는 자기점검이라고 적습니다. 즉 이 세 fixture가 살아 있음을 증명하는 것이 유일한 소비입니다. |
| 함께 지울 것 | 없음. |
| 함께 고칠 것 | `test_harness_selfcheck.py`: (1) `test_fixtures_wire`에서 `fake_state_repo`와 `tenant_a` 인자를 빼고 `make_actor(role="tenant", tenant_id="tenant-a")`로 리터럴을 쓰며, `isinstance(fake_state_repo, InMemoryStateRepository)` 단언은 `InMemoryStateRepository()`를 직접 만들어 확인하거나 지웁니다. (2) `test_tenant_isolation_invariant`에서 인자를 빼고 함수 안에서 `tenant_a = "tenant-a"`, `tenant_b = "tenant-b"`로 선언합니다. 이 두 시험이 증명하려는 것(페이크 계약, 테넌트 격리)은 그대로입니다. 이 파일의 `make_actor`, `fake_approval_gate`는 여전히 conftest fixture를 증명합니다. |
| 위험 | 중간. 이 시험은 '하네스가 살아 있다'를 증명하는 의도적 센서입니다(`e2e/selftest`와 대응). 규모는 fixture 약 12줄이므로 얻는 것이 작고, 센서를 고치는 커밋은 센서가 약해지지 않았는지 사람이 한 번 봐야 합니다. 이득이 작아 보류로 바꿔도 다른 항목에 영향이 없습니다(11절). |

## 7. §2.7.3 이 영역에서 판정하지 않은 범위

### 7.1 `e2e/specs/*.md` 10개

| 열 | 내용 |
|---|---|
| 목록 위치 | §2.7.3 첫 항목 |
| 판정 | 보류(목록이 판정하지 않은 범위. 삭제 명세를 쓰지 않음) |
| 현재 위치 | `e2e/specs/` 10개: `agentops-panel`, `exe-01-manual-check`, `hq-dashboard`, `labor-correction`, `login`, `mon-02-margin`, `mon-03-grant-hunter`, `onboarding-grace`, `owner-briefing`, `peo-01-scheduler`(각 `.md`, 합계 385줄) |
| 참조 확인 | 디렉터리 전체는 `.claude/agents/e2e-planner.md:8,29`, `.claude/agents/e2e-generator.md:8`, `.claude/commands/e2e-plan.md:5,7`(와 `.codex/prompts/`의 같은 상대경로 사본), `docs/agents/e2e-control.md:276,454`가 산출 위치로 지목합니다. 개별 파일 단위로는 `e2e/tests/<id>.spec.ts`가 있는 것이 3개(`labor-correction`, `onboarding-grace`, `owner-briefing`)이고, 짝이 되는 spec이 없는 것이 7개(`agentops-panel`, `exe-01-manual-check`, `hq-dashboard`, `login`, `mon-02-margin`, `mon-03-grant-hunter`, `peo-01-scheduler`)입니다. 목록이 '다른 파일에서 파일명이 한 번도 언급되지 않는다'고 적은 5개 중 `login.md`는 `docs/llm.txt` 한 곳에서 언급되어 4개(`exe-01-manual-check`, `mon-02-margin`, `mon-03-grant-hunter`, `peo-01-scheduler`)만 해당합니다. `agentops-panel.md`와 `hq-dashboard.md`는 `docs/plans/PLAN_23_presentation.md:35-36`이 'spec stub'으로 적습니다. |
| 함께 지울 것 / 고칠 것 | 없음. |
| 위험 | 이 디렉터리는 에이전트 설정 미러(`.claude`와 `.codex/prompts`)가 가리키는 산출 위치이고 삭제는 계획서 작성 절차를 바꿉니다. 짝이 되는 spec이 없는 7개는 쓰이지 않은 계획 문서이므로 후보가 될 수 있으나 판정은 소관 영역(웹·e2e)의 몫이며 이 명세는 사실만 적습니다. |

### 7.2 검색의 한계

참조 검색은 파일명과 경로 문자열 기준입니다. 이 명세는 그 한계를 보완하려고 두 가지를 더 했습니다. 하나는 `test/harness/`, `test/unit/` 센서가 파일 텍스트를 읽는 경우를 따로 찾은 것입니다(5.3의 `test_operation_authoring_surface_gap.py:86`, 5.2의 `test_live_e2e_harness_contract.py:695` 등). 다른 하나는 모듈 import와 `importlib` 문자열을 AST와 `git grep -nw`로 이중 확인한 것입니다(3절, 8절). 동적으로 경로를 조립하는 호출(`test_live_e2e_harness_contract.py:60`의 `rglob(f"{name}.py")` 같은 것)은 이름 하나로 식별되지 않으므로, 8절의 호출처 확인 결과와 함께 읽어야 합니다.


## 8. §4.7 scripts·시험 지원 (등급 3)

### 8.0 판정 원칙과 결과 요약

이 절의 8개 묶음은 목록이 '삭제 여부를 사용자에게 물어야 한다'고 적은 것입니다. 사용자가 등급 3 제거를 승인했으므로 다음 기준으로 판정했습니다. 승인 범위 안에서 새 근거가 없는 항목은 삭제로 쓰고, 목록이 스스로 '삭제 대상 아님'으로 적었거나, 지우면 승인 목록 밖의 코드가 함께 죽거나, 최근에 의도를 갖고 손본 흔적이 있으면 보류로 쓰며 보류에도 지우기로 결정할 경우의 명세를 붙입니다. 보류는 규칙 7의 목록에 없는 판단이므로 11절에도 올립니다.

| 번호 | 항목 | 판정 | 핵심 근거 |
|---|---|---|---|
| 8.1 | `run_source_watch.py`와 시험 | 보류 | 목록 D-21이 'ext-pub-1 해소 전에는 지우면 안 됨'으로 적음. 이 CLI가 `composition.run_source_watch`의 유일한 운영 호출자 |
| 8.2 | `run_law_ingest.py` | 보류 | 같은 D-21. `ingest_law`, `ingest_corpus`의 유일한 CLI |
| 8.3 | Supabase → Cloud SQL 이전 사슬 | 조건부 삭제 | 승인 범위. 단 `REMAINING_WORK_20260906.md`의 열린 항목 3개가 이 도구를 지목하므로 폐기 확인 필요 |
| 8.4 | `build_demo_backup.mjs` | 유지로 바뀜(보류) | 2026-10-04 커밋 `fef38474`가 일반 고객 기준으로 일부러 고쳐 재사용 자산으로 남김 |
| 8.5 | `qa_collect_artifacts.py` | 삭제(확신 낮음) | 승인 범위. 살아 있는 `e2e:qa` 스위트의 합산 도구이므로 11절에 올림 |
| 8.6 | `terraform_gate.sh` | 삭제 | `infra-drift.yml`의 `validate` 잡이 같은 검사를 CI에서 수행 |
| 8.7 | 청구·비용 스크립트 3개 | 보류 | 목록이 MANUAL 확실로 분류. 지우면 청구 하위 시스템 8개 `src` 파일이 함께 도달 불가가 됨 |
| 8.8 | `seed_franchise_demo.py` | 보류 | 목록이 KEEP. `e2e:demo`·`e2e:rehearsal`의 선행 조건이고 시험 파일 8개가 읽음 |

### 8.1 `scripts/workers/run_source_watch.py`와 `test/unit/deploy/test_source_watch_entrypoint.py`

| 열 | 내용 |
|---|---|
| 목록 위치 | §4.7 첫 행, 결함 D-21(7절), 4.2 '외부 공개·파트너 데이터 드라이버 ⑤ 법령 인입 배치' |
| 판정 | 보류(D-21). 지우기로 결정할 경우의 명세는 아래에 둡니다. |
| 현재 위치 | 스크립트 105줄, 시험 180줄(함수 7개), 색인 `scripts/README.md:37`과 `⚠️` 문단(`:39-41`), 문서 `.env.example:274-275`의 주석이 이 스크립트를 소비자로 지목 |
| 참조 확인 | 루트·`web/` `package.json`, `.github/workflows/`, `deploy/**/Dockerfile`, `infra/`에서는 이 파일 이름이 0건입니다(Dockerfile COPY 없음, README가 '이미지에 없다'고 적음). 코드 참조는 시험 `test_source_watch_entrypoint.py`와 같은 이름의 함수를 가리키는 주석(`scripts/workers/run_grants_ingest.py:8,12,29`)뿐입니다. 스크립트가 쓰는 `src.infrastructure.batch_env`의 함수(`SERVICE_DSN_ENV`, `resolve_service_dsn` 등)는 `run_grants_ingest.py`(이미지에 실림)도 씁니다. 키 `STOREOS_SERVICE_DSN`은 `backend-deploy.yml:576,1197`, `reset_demo_runs.py:94`, `manage_cost_evidence.py:52`, `reconcile_model_budget.py:41`이 읽으므로 키 정리는 필요 없습니다. 함수 `composition.run_source_watch`(`runtime.py:569`, 재수출 `composition/__init__.py:292,504`)와 시험 `test/integration/agents/test_source_watch_assembly.py`는 이 스크립트와 별개로 남습니다. |
| 지운다면 함께 지울 것 | 스크립트, `test/unit/deploy/test_source_watch_entrypoint.py` 파일 전체 |
| 지운다면 함께 고칠 것 | `scripts/README.md`: `:24` 제목 '(8)'을 '(7)'로(8.2도 함께 지우면 '(6)'), `:37` 행 삭제, `:39-41`의 '마지막 둘' 문단 정정. `.env.example:274-275` 주석에서 `run_source_watch.py` 언급을 지우고 소비자를 다른 스크립트로 바꿉니다. `docs/operations/REMAINING_WORK_20260906.md:993-997`의 ext-pub-1 항목과 `docs/release/plan68/capability-routing-contract.md:150`(U6)을 '배치 폐기'로 닫습니다. 정적 도달 분석(스크립트를 뿌리에서 뺀 가상 제거)에서는 새로 도달 불가가 되는 `src` 파일이 0개입니다. 그러나 목록 D-21이 적은 대로 `composition.run_source_watch`, `ingest_corpus`, `ingest_law`, `build_okf_ingest_adapter`의 운영 호출자가 없어지는데 이것은 import 그래프가 아니라 호출 관계라서 센서가 발화하지 않습니다. |
| 위험 | 높음. 지우면 F06 coverage의 출처 감시 근거가 사라지고 '고쳐야 할 배포 연결 누락'이 '지워진 기능'으로 바뀝니다. |

### 8.2 `scripts/workers/run_law_ingest.py`

| 열 | 내용 |
|---|---|
| 목록 위치 | §4.7 둘째 행, 결함 D-21, 4.2 '법령 인입 배치' |
| 판정 | 보류(D-21) |
| 현재 위치 | 141줄, 색인 `scripts/README.md:36`과 같은 `⚠️` 문단 |
| 참조 확인 | 8.1과 같은 5개 위치에서 0건입니다. 다른 파일의 언급은 `scripts/workers/run_grants_ingest.py:33`('자매 진입점 ... 생겼다')뿐입니다. 시험의 파일명 참조는 0건입니다(`ingest_law`, `ingest_corpus` 자체는 다른 시험이 다룹니다). 이 스크립트가 읽는 `LAW_INGEST_TIERS`, `LAW_INGEST_MAX_ARTICLES`는 `.env.example`과 다른 어떤 파일에도 없어(F-1 대칭 시험에 영향 없음) 키 정리가 필요 없습니다. 문서 근거는 `docs/plans/PLAN_25_phase1_wbs.md:168-173,219`(로컬 수동 실행 안내), `REMAINING_WORK_20260906.md:790-796`(배포 연결 요구). |
| 지운다면 함께 지울 것 | 스크립트 파일 1개 |
| 지운다면 함께 고칠 것 | `scripts/README.md:36` 행과 `⚠️` 문단, 제목 개수. `scripts/workers/run_grants_ingest.py:33-34`의 '자매 진입점' 주석. `PLAN_25:168-173,219`의 실행 안내. 8.1과 같은 호출 관계 문제(`ingest_law`, `ingest_corpus`가 CLI를 잃음)가 있습니다. |
| 위험 | 높음. 법령 코퍼스를 다시 채울 수 있는 유일한 진입점입니다. |

### 8.3 Supabase → Cloud SQL 이전 사슬

| 열 | 내용 |
|---|---|
| 목록 위치 | §4.7 셋째 행, 4.2 'Supabase → Cloud SQL 이전 도구'(N37) |
| 판정 | 조건부 삭제(조건: `PLAN_63`의 데이터 이전 계획을 폐기하는지 사용자가 확인) |
| 현재 위치 | `scripts/db/migrate_supabase_to_cloudsql.py`(163줄), `src/infrastructure/persistence/data_migration.py`(513줄), 시험 `test/integration/test_supabase_to_cloudsql_migration.py`(321줄), `test/unit/persistence/test_data_migration_guards.py`(126줄), `test/unit/persistence/test_data_migration_target_access.py`(189줄). 합계 1,312줄입니다. |
| 참조 확인 | `git grep -n -I -e data_migration -e migrate_supabase -e supabase_to_cloudsql`을 `test`, `src`, `scripts`, `.github`, `deploy`, `infra`, `e2e`, `web`, `package.json`, `pyproject.toml`에 실행했습니다. 코드 참조는 스크립트의 import(`migrate_supabase_to_cloudsql.py:39`)와 시험 3개의 import뿐이고, 센서 참조는 `test/harness/test_legacy_inventory.py:204`의 `SUPABASE_SURFACES` 항목 하나입니다. 두 파일 모두 환경 변수를 읽지 않아 `.env.example` 정리는 없습니다. Dockerfile COPY, 색인 `scripts/README.md`에 없습니다. 가상 제거 분석에서 스크립트를 지우면 `data_migration.py` 하나만 새로 도달 불가가 됩니다. 마지막 변경은 2026-09-04(`7a641609`)입니다. 그러나 `docs/operations/REMAINING_WORK_20260906.md`의 data-plane-6(`이전 CLI가 이미지에 실리지 않음`), data-plane-7(`실데이터 이전 절차`), data-plane-8(`지식 플레인 데이터 이전`)이 아직 열린 항목으로 이 도구를 지목하고, `docs/plans/PLAN_63_supabase_exit_to_gcp.md:340-346`은 Phase C·E가 0%라고 적습니다. 같은 문서는 프로덕션 사용자가 0명이라 옮길 데이터가 시연 데이터뿐이라고 적습니다. |
| 함께 지울 것 | 위 5개 파일 전부(스크립트 1, `src` 1, 시험 3) |
| 함께 고칠 것 | `test/harness/test_legacy_inventory.py:204`의 `"src/infrastructure/persistence/data_migration.py": "mention",` 한 줄을 지웁니다. 지우지 않으면 `:242-243`의 `vanished` 단언이 '목록에 있으나 실재하지 않는 항목'으로 실패합니다(F-4). 문서는 `docs/plans/PLAN_62_production_platform_v2.md:783`(완료 체크 줄에 '폐기' 주석), `docs/operations/REMAINING_WORK_20260903.md:199-227`, `REMAINING_WORK_20260906.md`의 data-plane-6, 7, 8 항목과 data-plane-10의 근거 인용(`:337`, 두 파일 줄 인용)을 '도구 폐기'로 닫거나 고칩니다. `docs/audits/production_readiness_20260903/migration.md`는 과거 감사 기록이라 고치지 않습니다. |
| 위험 | 중간. 데이터 이전 도구를 지우면 나중에 Supabase 실데이터를 옮길 일이 생겼을 때 다시 만들어야 합니다. 감사 문서가 지적한 결함 8건(`migration.md`)도 함께 의미를 잃습니다. 위 열린 항목이 폐기가 아니라 '보류'라면 이 항목도 보류로 바꿉니다. |

### 8.4 `scripts/e2e/build_demo_backup.mjs`

| 열 | 내용 |
|---|---|
| 목록 위치 | §4.7 넷째 행 |
| 판정 | 유지로 바뀜(보류). 지우기로 결정하면 아래 명세를 따릅니다. |
| 현재 위치 | 271줄, 색인 `scripts/README.md:81` |
| 참조 확인 | 호출처는 색인과 자기 머리말뿐이고 `package.json`, 워크플로, Dockerfile, 시험에는 없습니다. 새로 확인한 사실은 `git log`입니다. 마지막 커밋 `fef38474`(2026-10-04, '종료 고객 고객 자료를 제거하고 데모를 일반 프랜차이즈 기준으로 바꾼다')가 이 스크립트를 고객 중립으로 일부러 고쳤습니다. `--out`, `--customer`, `--meeting`, `--scenario` 인자를 새로 받아 어느 고객사에나 쓰게 했고 고객 폴더 경로를 머리말에서 뺐습니다. 이는 고객사가 떠나도 재사용 가능한 자산은 남긴다는 결정과 맞습니다. 목록이 근거로 든 감사(`07_dead_code.md`)는 2026-08-27 기준이라 이 커밋보다 앞섭니다. |
| 지운다면 함께 지울 것 | 스크립트 파일 |
| 지운다면 함께 고칠 것 | `scripts/README.md:73` 제목 '(5)'를 줄이고 `:81` 행 삭제. `docs/plans/PLAN_58_demo_llm_activation.md:1011`의 미체크 항목 `8.7 백업 PDF 재생성`, `docs/plans/PLAN_54_completion_roadmap.md:86`의 '잔여 1건' 문장을 '폐기'로 고칩니다. `docs/release/plan68/baseline.json:482`는 과거 작업 트리 상태 기록이라 고치지 않습니다. |
| 위험 | 지우면 시연 노트북 고장에 대비하는 백업 PDF를 다시 만들 수단이 사라집니다. |

### 8.5 `scripts/e2e/qa_collect_artifacts.py`

| 열 | 내용 |
|---|---|
| 목록 위치 | §4.7 다섯째 행 |
| 판정 | 삭제(확신 낮음, 11절) |
| 현재 위치 | 185줄, 색인 `scripts/README.md:80` |
| 참조 확인 | 호출처는 색인, 자기 머리말, 코드 주석 2곳(`e2e/qa/a11y/axe.spec.ts:68`, `e2e/qa/frontend/smoke.spec.ts:158`), 문서 3곳(`docs/qa/matrix-frontend.md:158`, `docs/qa/report-20260824.md:386,563`)입니다. `package.json`, 워크플로, Dockerfile, `test/`에는 0건이고 Python import도 없습니다. 이 스크립트가 쓰는 `docs/qa/screen-states.json`, `docs/qa/a11y-findings.json`을 읽는 코드나 센서는 없습니다. 다만 `e2e:qa` 스위트(`package.json`의 `e2e:qa`, `playwright.qa.config.ts`)는 목록에서 KEEP이고, 그 스위트가 테스트마다 남기는 관측 파일을 합치는 것이 이 스크립트의 유일한 일입니다. 지우면 `e2e:qa`를 다시 실행해도 요약을 만들 수 없습니다. |
| 함께 지울 것 | 스크립트 파일 |
| 함께 고칠 것 | `scripts/README.md`: `:73` 제목 '(5)'를 '(4)'로, `:80` 행 삭제(8.4를 함께 지우면 '(3)'). `e2e/qa/a11y/axe.spec.ts:68`의 '합산은 `scripts/e2e/qa_collect_artifacts.py`.' 문장과 `e2e/qa/frontend/smoke.spec.ts:158`의 '합치는 것은 `scripts/e2e/qa_collect_artifacts.py` 가 한다.' 문장을 지우거나 '합산 도구는 폐기했다(2026-10)'로 바꿉니다. 둘 다 주석이라 동작은 같습니다. `docs/qa/*.json` 두 파일은 동결 산출물로 남깁니다. `docs/qa/matrix-frontend.md:158`, `report-20260824.md`는 과거 보고라 고치지 않습니다. |
| 위험 | 중간. 11절의 질문('`e2e:qa`를 앞으로 다시 실행하는가')에 '아니오'일 때만 안전합니다. |

### 8.6 `scripts/checks/terraform_gate.sh`

| 열 | 내용 |
|---|---|
| 목록 위치 | §4.7 여섯째 행 |
| 판정 | 삭제 |
| 현재 위치 | 51줄. 마지막 변경 2026-09-03(`46df6ba1`). 색인 `scripts/README.md`에는 없습니다(`checks/ (3)`은 이 스크립트를 세지 않음). |
| 참조 확인 | `package.json`, 워크플로, Dockerfile, `test/`, `e2e/`, `.claude/`에서 0건입니다. 문서 언급은 `docs/plans/PLAN_62_production_platform_v2.md:966,970,997`(Phase 게이트 서술)과 `REMAINING_WORK_20260906.md:495`(`ls scripts/checks/` 출력 인용)뿐입니다. 새로 확인한 사실은 이 스크립트의 검사가 `.github/workflows/infra-drift.yml`의 `validate` 잡(`:61-78`: `terraform fmt -check -recursive`, 모듈과 `envs/prod` 각각 `init -backend=false`와 `validate`)과 같다는 점입니다. 스크립트 머리말의 'CI에는 아직 등재하지 않는다'(`:11-13`)는 지금은 맞지 않습니다. `infra-drift.yml`이 같은 검사를 CI에서 실행하기 때문입니다. 이 스크립트가 GCP 접촉이 필요하지 않다고 적은 점도 워크플로와 같습니다. 대체 관계라서 목록의 MANUAL(확실)이 아니라 DEL-S로 읽습니다. |
| 함께 지울 것 | 스크립트 파일 |
| 함께 고칠 것 | 없음. `PLAN_62:966,970,997`은 당시 게이트를 기록한 문장이므로 고치지 않아도 되고, 고치려면 '`infra-drift.yml`의 `validate` 잡이 대체'라는 한 줄을 덧붙입니다. |
| 위험 | 낮음. 로컬에서 push 전에 실행해 보던 수단이 사라지지만 같은 명령 4개를 직접 입력하면 됩니다. |

### 8.7 청구·비용 스크립트 3개 `run_recurring_billing.py`, `manage_cost_evidence.py`, `reconcile_model_budget.py`

| 열 | 내용 |
|---|---|
| 목록 위치 | §4.7 일곱째 행, 1.7의 `BILLING_COLLECTION_ENABLED`(R-11, 결함 D-50) |
| 판정 | 보류 |
| 현재 위치 | `scripts/workers/run_recurring_billing.py`(154줄), `scripts/ops/manage_cost_evidence.py`(88줄), `scripts/ops/reconcile_model_budget.py`(77줄). 셋 다 `deploy/api/Dockerfile:24-26`이 이미지에 싣습니다. |
| 참조 확인 | 워크플로, `infra/`에 실행 Job이 없습니다(`.github`, `infra`에서 `recurring_billing` 0건). 색인 `scripts/README.md`에 행이 없습니다. 가상 제거 분석에서 셋을 모두 지우면 `src` 파일 8개가 새로 도달 불가가 됩니다. `src/domain/services/billing_policy.py`, `domain/services/cost_evidence.py`, `infrastructure/billing/{__init__,collection_worker,cost_evidence,policy,recurring}.py`, `infrastructure/drivers/recurring_billing.py`입니다. `run_recurring_billing.py`만 지워도 `billing/collection_worker.py`와 `drivers/recurring_billing.py` 2개가 도달 불가가 되고, 나머지 두 스크립트 각각은 새로 도달 불가가 되는 파일이 0개입니다. 이 8개 파일은 이 명세의 76개 목록(3절)에도 없고 인프라 영역 목록에도 없는 청구 하위 시스템이라, 승인된 등급 3 범위를 넘어섭니다. 문서 근거는 `docs/release/plan66/recurring-billing-worker.md:21`, `cost-evidence-operations.md:26,36,44`, `docs/operations/BILLING_RECONCILIATION.md:27-28`이며 PLAN66 상업화 범위가 줄면 DEL-T로 바뀐다고 목록이 적습니다. |
| 지운다면 함께 지울 것 | 스크립트 3개와 위 `src` 파일 8개, 시험 `test/unit/test_recurring_billing_job.py`, `test/integration/test_billing_worker_pg.py`, `test/unit/test_cost_evidence_cli.py`, `test/integration/test_cost_evidence_cli_pg.py`, `test/unit/deploy/test_recurring_worker_packaging.py`, `test/integration/test_budget_recovery_operator_pg.py`. 이 시험 6개 안에 청구와 무관한 시험이 섞여 있을 수 있으므로 파일 단위가 아니라 함수 단위로 확인합니다. |
| 지운다면 함께 고칠 것 | `deploy/api/Dockerfile:24-26`의 COPY 3줄. COPY 줄을 지우면 F-2의 `shipped_scripts_outside_src`가 이 스크립트들이 읽던 키를 읽기 집합에서 뺍니다. `BILLING_COLLECTION_ENABLED`(`.env.example:335`)와 `BILLING_PROVIDER_MODE`(`:334`)는 읽는 곳이 사라지므로 같은 커밋에서 지웁니다(1.7). 이미지에 실리는 `.py` 수의 하한(`test/unit/deploy/test_gate_scope_covers_the_image.py:47`, `>= 10`)은 COPY 22줄에서 19줄이 되어 계속 충족합니다. `test_recurring_worker_packaging.py`의 2개 시험은 이 COPY 줄의 존재를 단언하므로 위 시험 목록과 함께 지웁니다. |
| 위험 | 높음. 청구 하위 시스템 전체를 지우는 결정이 되므로 PLAN66 상업화 범위와 함께 정해야 합니다. |

### 8.8 `scripts/seed/seed_franchise_demo.py`

| 열 | 내용 |
|---|---|
| 목록 위치 | §4.7 여덟째 행 |
| 판정 | 보류 |
| 현재 위치 | 3,100줄, 색인 `scripts/README.md:62,70` |
| 참조 확인 | 스크립트·설정·e2e 참조: `scripts/e2e/reset_demo_runs.py:55`(import), `playwright.demo.config.ts:48`, `playwright.rehearsal.config.ts:28`, `e2e/demo/harness.ts`, `e2e/demo/tests/00-preflight.spec.ts:54`, `07-margin-drilldown.spec.ts`, `09-ops-hub-and-schedule.spec.ts`, `e2e/demo/rehearsal/relay.spec.ts`, `e2e/live/harness.ts`. 문서성 언급: `scripts/seed/seed_manager_demo.py:7,136`, `scripts/dev/manager_demo_gateway.py:52`(둘 다 등급 5 REDESIGN 대상이 같은 시드를 전제로 적음). 시험 파일 8개가 이 파일의 텍스트를 읽거나 import합니다: `test/harness/test_agent_store_writer.py`(`_NOT_PRODUCTION`, F-3), `test_goal_ref_parity.py`, `test_policy_vocabulary_parity.py`, `test/unit/agents/test_criteria_have_no_product_writer.py`, `test/unit/test_demo_seed_business_date.py`, `test_demo_seed_failure_is_loud.py`, `test_demo_seed_uses_the_product_path.py`, `test_live_e2e_harness_contract.py`. 가상 제거 분석에서 새로 도달 불가가 되는 `src` 파일은 0개입니다. |
| 지운다면 함께 지울 것 | 위 시험 파일 8개의 해당 단언과 `e2e/demo/**` 스위트, `scripts/e2e/reset_demo_runs.py`. 삭제 규모가 시연 스위트 전체라서 이 명세 범위를 넘습니다. |
| 지운다면 함께 고칠 것 | 이 명세는 쓰지 않습니다. |
| 위험 | 시연 스위트를 접기로 한 결정이 있을 때만 후보입니다. 등급 5에서 매니저 시연이 REDESIGN으로 보류된 상태에서 같은 시드를 지우면 되돌리기 어렵습니다. |


## 9. 스크립트 호출처 확인표

지침이 요구한 네 자리(`scripts/README.md`, `package.json`의 scripts, `.github/workflows/`, `deploy/**/Dockerfile`)와 `infra/`, 시험·센서, 코드와 문서를 스크립트별로 `git grep -n -I -F <파일명 또는 모듈 이름>`으로 확인한 결과입니다. 루트 `package.json`의 scripts는 `api:generate`가 `scripts/tools/generate_openapi_types.py`를 부르고 `e2e:*`가 Playwright 설정을 부를 뿐, 아래 스크립트를 직접 부르는 줄이 없습니다. `web/package.json`도 같습니다. 칸의 '0'은 해당 자리에서 검색 결과가 없다는 뜻이고, 숫자는 줄 번호입니다.

### 9.1 호출처 표

| 스크립트 | 8절 판정 | `scripts/README.md` | `package.json`(루트, `web/`) | `.github/workflows/` | `deploy/**/Dockerfile` | `infra/` | 시험·센서(이름 문자열, import) | 코드·문서 |
|---|---|---|---|---|---|---|---|---|
| `scripts/dev/capture_surface.mjs` | 삭제(6.1) | `:99` | 0 | 0 | 0 | 0 | 0 | 자기 머리말만 |
| `scripts/tools/read_subagent_report.py` | 보류(6.2) | `:114` | 0 | 0 | 0 | 0 | `test/unit/test_read_subagent_report.py`(경로 상수 `:21`, `spec_from_file_location`) | `docs/plans/PLAN_49_mypaiso_frontend.md:783,1505`, `docs/release/plan68/HANDOFF_next_agent_20261005.md:253`(홈 사본) |
| `scripts/workers/run_source_watch.py` | 보류(8.1) | `:37` | 0 | 0 | 0(COPY 없음) | 0 | `test/unit/deploy/test_source_watch_entrypoint.py`, `test/harness/test_scripts_are_runnable.py`(동적 열거) | `.env.example:274`, `scripts/workers/run_grants_ingest.py:8,12,29`(같은 이름 함수를 가리키는 주석) |
| `scripts/workers/run_law_ingest.py` | 보류(8.2) | `:36` | 0 | 0 | 0(COPY 없음) | 0 | `test_scripts_are_runnable.py`(동적 열거). 파일명 참조 시험 0 | `scripts/workers/run_grants_ingest.py:33` |
| `scripts/db/migrate_supabase_to_cloudsql.py` | 조건부 삭제(8.3) | 0(색인에 없음) | 0 | 0 | 0 | 0 | `test_scripts_are_runnable.py`(동적 열거). 시험 3개는 스크립트가 아니라 `data_migration.py`를 import | `docs/plans/PLAN_62_production_platform_v2.md:783`, `REMAINING_WORK_20260903.md:199-227`, `REMAINING_WORK_20260906.md`(data-plane-6, 7, 8) |
| `scripts/e2e/build_demo_backup.mjs` | 유지로 바뀜(8.4) | `:81` | 0 | 0 | 0 | 0 | 0 | `docs/plans/PLAN_54_completion_roadmap.md:86`, `PLAN_58_demo_llm_activation.md:1011`, `docs/release/plan68/baseline.json:482`(기록) |
| `scripts/e2e/qa_collect_artifacts.py` | 삭제(8.5) | `:80` | 0 | 0 | 0 | 0 | 0 | `e2e/qa/a11y/axe.spec.ts:68`, `e2e/qa/frontend/smoke.spec.ts:158`(주석), `docs/qa/matrix-frontend.md:158`, `docs/qa/report-20260824.md:386,563` |
| `scripts/checks/terraform_gate.sh` | 삭제(8.6) | 0(색인에 없음) | 0 | 0(`infra-drift.yml`이 같은 검사를 직접 실행) | 0 | 0 | 0 | `docs/plans/PLAN_62_production_platform_v2.md:966,970,997`, `docs/operations/REMAINING_WORK_20260906.md:495`(`ls` 인용) |
| `scripts/workers/run_recurring_billing.py` | 보류(8.7) | 0(색인에 없음) | 0 | 0 | `deploy/api/Dockerfile:24` | 0 | `test/unit/test_recurring_billing_job.py`, `test/integration/test_billing_worker_pg.py`, `test/unit/deploy/test_recurring_worker_packaging.py:9`, `test_scripts_are_runnable.py` | `docs/release/plan66/recurring-billing-worker.md:21` |
| `scripts/ops/manage_cost_evidence.py` | 보류(8.7) | 0(색인에 없음) | 0 | 0 | `deploy/api/Dockerfile:25` | 0 | `test/unit/test_cost_evidence_cli.py`, `test/integration/test_cost_evidence_cli_pg.py:111`, `test_scripts_are_runnable.py` | `docs/release/plan66/cost-evidence-operations.md:26,36,44` |
| `scripts/ops/reconcile_model_budget.py` | 보류(8.7) | 0(색인에 없음) | 0 | 0 | `deploy/api/Dockerfile:26` | 0 | `test/integration/test_budget_recovery_operator_pg.py`, `test/unit/deploy/test_recurring_worker_packaging.py:14`, `test_scripts_are_runnable.py` | `docs/operations/BILLING_RECONCILIATION.md:27-28` |
| `scripts/seed/seed_franchise_demo.py` | 보류(8.8) | `:62,70` | 0 | 0 | 0 | 0 | 8개 시험 파일(8.8 참조), `test_live_e2e_harness_contract.py`의 `_load("seed_franchise_demo")` 4회 | `playwright.demo.config.ts:48`, `playwright.rehearsal.config.ts:28`, `e2e/demo/**`, `e2e/live/harness.ts`, `scripts/e2e/reset_demo_runs.py:55`(import) |

### 9.2 표에 드러나지 않는 호출 경로

- 동적 열거 센서 `test/harness/test_scripts_are_runnable.py`는 `scripts/**/*.py` 중 `src`를 import하는 34개를 매개변수로 열거해 각각 모듈 본문을 실행합니다(`:65`). 8절의 스크립트 중 7개(`run_source_watch`, `run_law_ingest`, `migrate_supabase_to_cloudsql`, `run_recurring_billing`, `manage_cost_evidence`, `reconcile_model_budget`, `seed_franchise_demo`)가 여기에 들어갑니다. 지우면 해당 매개변수 시험이 사라질 뿐 실패하지 않습니다. 시연 시드를 뺀 6개를 모두 지워도 28개가 남아 하한 5(`:68`)를 충족합니다. 문자열 이름을 등재하지 않으므로 센서 수정은 없습니다.
- `test/unit/test_live_e2e_harness_contract.py:52-60`의 `_script_path(name)`은 `scripts/` 아래를 `rglob(f"{name}.py")`로 찾습니다. 호출 이름은 `hq02_distribution_probe`, `hq04_staff_b_probe`, `live_e2e_probe`, `reset_demo_runs`, `reset_live_e2e`, `run_local_dev_api`, `seed_franchise_demo`뿐이어서 8절의 삭제 대상과 겹치지 않습니다.
- `test/support/deployed_code.py::shipped_scripts_outside_src`가 `deploy/**/Dockerfile`의 COPY 줄로 판정하는 '이미지에 실리는 스크립트'는 8.7의 3개를 포함합니다. 하한(`test/unit/deploy/test_gate_scope_covers_the_image.py:47`, `>= 10`)은 COPY 22줄이어서 3줄을 빼도 충족합니다.
- 워크플로의 `scripts/` 호출은 `smoke_model_providers.py`, `smoke_worker_route.py`, `check_readiness_manifest.py`, `smoke_okf_worker_assembly.py` 등 다른 파일이며(`backend-deploy.yml:499,888,961`, `backend-tests.yml:280`, `ingest-worker-smoke.yml:21,52`, `live-adapter-checks.yml:77`) 이 명세의 삭제 대상은 없습니다.
- `docs/release/plan68/evidence/**`의 `freeze.json`, `source-manifest.json`, `qualification.json`은 위 스크립트와 3절·4절의 `__init__` 파일 경로를 과거 해시 목록으로 적고 있습니다. 이 파일을 읽는 센서는 없어(`git grep`으로 `test`, `scripts`, `.github`, `src`를 확인했고 `test_plan68_verification_inventory.py:323`은 존재하지 않는 증거 경로로 거부 동작을 시험하는 줄입니다) 고치지 않습니다.


## 11. 확신이 낮은 항목

### 11.1 사용자 결정이 필요한 항목

아래 항목은 사실 확인으로 정할 수 없고 사용자의 결정이 필요합니다. '확인 전 처리' 열은 결정이 날 때까지 이 명세가 권하는 상태입니다.

| 번호 | 항목 | 확신이 낮은 이유 | 필요한 결정 또는 확인 | 확인 전 처리 |
|---|---|---|---|---|
| L-1 | 8.1 `run_source_watch.py`, 8.2 `run_law_ingest.py` | 사용자가 등급 3 제거를 승인했지만 목록 4.7이 '삭제 비권장', '삭제 대상 아님'으로 적고 D-21이 'ext-pub-1 해소 전에는 지우면 안 됨'이라고 적었습니다. 규칙 7의 보류 목록에는 D-21이 없으므로 이 보류는 이 명세의 판단입니다. | 두 배치를 배포에 연결할지(ext-pub-1), 폐기할지. 폐기라면 8.1, 8.2의 '지운다면' 칸이 그대로 명세가 됩니다. | 보류. `composition.run_source_watch`, `ingest_corpus`, `ingest_law`가 운영 호출자를 잃는 것은 import 그래프 센서가 잡지 못합니다. |
| L-2 | 8.3 Supabase → Cloud SQL 이전 사슬 | `REMAINING_WORK_20260906.md`의 data-plane-6, 7, 8이 아직 열린 항목이고 `PLAN_63`의 Phase C·E가 0%입니다. 프로덕션 사용자가 0명이라 옮길 데이터가 시연 데이터뿐이라는 점은 폐기에 유리합니다. | `PLAN_63`의 실데이터 이전을 폐기하는지 | 묶음 10을 보류합니다. 코드는 2026-09-04 이후 변경이 없습니다. |
| L-3 | 8.4 `build_demo_backup.mjs` | 목록은 '시연이 끝났다면 후보'라고 적었으나 2026-10-04 커밋 `fef38474`가 이 스크립트를 일부러 고객 중립으로 고쳤습니다. 이 사실은 목록의 근거(2026-08-27 감사)보다 새롭습니다. | 데모 백업 PDF를 앞으로 만들 일이 없는지 | 유지로 둡니다. 지우려면 8.4의 '지운다면' 칸을 따릅니다. |
| L-4 | 8.5 `qa_collect_artifacts.py` | 살아 있는 `e2e:qa` 스위트가 남기는 관측 파일의 유일한 합산 수단이고, 그 산출물 2개(`docs/qa/screen-states.json`, `a11y-findings.json`)는 커밋되어 QA 문서가 인용합니다. | `e2e:qa`를 다시 돌릴 계획이 있는지. 있다면 보류, 없다면 묶음 9 진행. | 묶음 9 보류. |
| L-5 | 8.7 청구·비용 스크립트 3개 | 지우면 승인된 등급 3 목록에 없는 청구 하위 시스템 `src` 파일 8개가 함께 도달 불가가 됩니다. 목록은 'PLAN66 상업화 범위가 줄면 DEL-T'라고만 적습니다. | PLAN66 상업화 범위의 축소 여부와, 그에 따른 청구 하위 시스템 전체의 처분 | 보류. `BILLING_COLLECTION_ENABLED`(1.7)도 같은 결정에 종속입니다. |
| L-6 | 8.8 `seed_franchise_demo.py` | 목록이 KEEP으로 판정했습니다. 등급 5 REDESIGN 항목(`seed_manager_demo.py`, `manager_demo_gateway.py`)이 같은 시드를 전제로 적고, 시험 파일 8개가 이 파일을 읽습니다. | 시연 스위트(`e2e:demo`, `e2e:rehearsal`)를 접을지 | 보류. |
| L-7 | 1.3 문서에만 있는 키 5개 | 코드 읽기는 0건이지만 시험 코드가 '지우는 것도 사람의 결정'(`test_env_key_parity.py:566-569`)이라고 적고, `DEEP_AGENT_MAX_TOOL_CALLS`는 MON-03이 도구를 여는 날, `KP_*` 4개는 invpc 전환 때 되살릴 설정으로 적혀 있습니다. | 소유 계획(PLAN_64의 `DEEP_AGENT_MAX_TOOL_CALLS`, invpc 전환)이 살아 있는지 | 계획이 살아 있으면 해당 키만 빼고 묶음 1을 커밋합니다. |
| L-8 | 8.1~8.8과 별개로 §1.8 C-04 키 4개(`DATA_GO_KR_API_KEY`, `NTS_SERVICE_KEY`, `TOSSPLACE_ACCESS_TOKEN`, `CODEF_ACCESS_TOKEN`) | 코드(`build_datagokr_grant_driver` 등)가 인프라 영역(4.2 ①②③)에서 지워지는 커밋에 `.env.example` 줄이 따라가야 합니다. 그 영역의 판정이 '유지'로 나오면 이 키는 남습니다. | 인프라 영역(a2) 명세의 판정 | 이 명세는 키 줄을 먼저 지우지 않습니다. |

### 11.2 3절 대조에서 드러난 충돌과 선행 조건

| 번호 | 항목 | 내용 | 필요한 확인 |
|---|---|---|---|
| L-9 | `use_cases/ingest_sales.py` | 목록 3.1은 모듈을 대체된 중복(등급 2)으로, 목록 4.1은 같은 모듈의 `ingest_sales_from_source`와 포트 `SalesSourcePort`를 유지 후보(등급 3 KEEP-P)로 적습니다. 모듈째 지우면 4.1 판정과 모순입니다. | a1 명세가 함수 단위로 나눌지, 모듈째 둘지 정해야 합니다. |
| L-10 | `application/rbac.py` | 3.4의 K-1. 4.1 '승인 도구 표면'은 사용자 결정이 필요하고, importer인 `distribute_declaration`, `distribute_manual`은 4.1에서 KEEP-P 확실(`PLAN_61:1595-1596`이 지우지 말라고 적음)입니다. | 승인 표면을 합칠지 접을지(목록 4.1의 사용자 결정). 그 전에는 지우지 않습니다. |
| L-11 | `application/tools/__init__.py`, `domain/events/__init__.py` | 4.2, 4.3. 멤버 모듈의 처분에 종속입니다. | 소관 영역 결정 |
| L-12 | `golden_runner.py`, `ingest_metrics.py`, `okf/golden_loader.py` | 부록 A는 앞의 둘을 KEEP-F로, 2.2.3은 로더를 '이관'으로 적습니다. dc-d는 앞의 둘을 시험만 import하는 모듈로 집계한 반면 dc-a1은 OKF 회귀 기준선 하니스로 판정했습니다. | a1·a2 명세의 합의 |
| L-13 | MCP 5개 모듈(`mcp_client.py` + 3.3의 4개) | 목록의 76개와 이 명세의 분석(80개)이 4개 어긋납니다. 어긋난 원인(`mcp/server.py`의 `__main__` 가드를 뿌리로 집계한 것)은 추정입니다. 5개는 같은 소유 계획(PLAN_45 Phase 5)이고 센서 등재도 한 묶음입니다. | 인프라 영역(a2)이 5개를 한 판정으로 처리하는지 |
| L-14 | `drivers/region.py`, `drivers/weather.py` | 목록 4.2가 '등급 3(DEL-T 추정, 애매)'로 적었습니다. | a2 명세 |
| L-15 | 사용 사례 모듈 수의 하한 | 3.4의 K-4. 15개 이상을 지우면 `test_declared_surface_has_a_runtime_path.py:221`의 `>= 40`이 실패합니다. 하한을 낮추는 값은 이 명세가 정하지 않습니다. | a1 명세가 지울 개수를 확정한 뒤 값을 정합니다. |

### 11.3 이 명세 안의 판정에서 확신이 낮은 곳

| 번호 | 항목 | 확신이 낮은 이유 | 확인 방법 |
|---|---|---|---|
| L-16 | 6.1 `capture_surface.mjs` | 호출처 0이지만 사람이 손으로 부르는 도구라, 호출처 부재가 곧 불필요를 뜻하지 않습니다. 최근 변경도 없습니다. | 사용자가 한 줄로 답하면 됩니다. |
| L-17 | 6.3 fixture 3개 | 이득이 약 12줄이고, 의도적 자기점검 센서를 고칩니다. | 보류로 바꿔도 다른 묶음에 영향이 없습니다. |
| L-18 | 1.5 커넥터 플래그 | 목록 판정은 삭제입니다. 그러나 `REMAINING_WORK_20260906.md:1009-1012`가 '커넥터를 구현하는 날 플래그 소비 지점을 함께 만든다'를 약속으로 적습니다. 되살릴 때는 안전 어휘를 다시 만들어야 합니다. | 커넥터 구현 계획이 가까운 시일에 있는지 |
| L-19 | 1.6 `PROACTIVE_ALLOW_TENANT_WIDE` | 권한 예외 스위치의 읽기를 지웁니다. 기본값이 닫힘이라 동작은 같지만 권한 경계에 가깝습니다. 게이트 매개변수는 건드리지 않았습니다. | 보안 시험 `test/security/`와 위 PG 시험 2개의 통과 |
| L-20 | 8.6 `terraform_gate.sh` | 목록은 MANUAL 확실, 이 명세는 `infra-drift.yml`의 `validate` 잡과 같은 검사라는 근거로 DEL-S로 읽었습니다. 워크플로는 PR 경로 조건과 하루 한 번 일정에서만 실행됩니다. 로컬 즉시 검사를 원하면 명령 4개를 직접 입력해야 합니다. | 사용자가 로컬 게이트의 가치를 얼마나 두는지 |

### 11.4 분석의 한계

- 도달성은 파이썬 `ast`로 만든 정적 import 그래프입니다. 문자열로 만든 모듈 이름(`importlib.import_module(f"...")`), 설정 파일이 지목하는 모듈 경로, 플러그인 진입점은 그래프에 없습니다. 이를 보완하려고 `git grep -nw`로 이름을 한 번 더 찾았지만 모든 동적 경로를 배제하지는 못합니다.
- 뿌리는 `scripts/` 전체와 배포 정의가 `python -m`이나 uvicorn으로 지목한 6개 `src` 모듈입니다. 레포 밖(Cloud Scheduler, Cloud Run Job 정의, 운영자의 수동 실행)에서 호출하는 경로는 볼 수 없습니다.
- 줄 번호는 HEAD `79001c46`의 값이며 목록(`codex/plan68-u05` 시점)과 다른 곳은 본문에 HEAD 값을 적었습니다(예: `plan40_deploy_env.py`의 커넥터 줄 `:32-35`는 HEAD에서 `:33,41` 등).
- 시험, 서버, DB, pnpm 명령은 이 세션에서 실행하지 않았습니다. 10절의 확인 명령은 모두 제안이며 결과를 주장하지 않습니다.
- `git ls-files -z`로 한글 경로 추적 파일을 포함해 열거했고 `archive/reference/`는 제외했으며 `archive/mobile/`은 참조로 집계했습니다. 이번 대상 파일 중 한글 경로는 없었습니다.

