> 2026-10-29 정리: 종료 고객과 폐쇄 환경의 식별정보를 제거했습니다. 아래 내용은 작성 당시의 기록입니다.

# scripts/ 와 시험 지원 코드의 쓸모없는 항목 조사

상태: 완료. 기준일 2026-10-07, 브랜치 codex/plan68-u05. 대상은 `git ls-files -z` 와 미추적 파일 전체이며 `archive/reference/` 와 `tmp/` 는 제외했다. 레포 파일은 수정하지 않았다.

조사 방법은 다음과 같다. 스크립트마다 파일명과 경로로 `git grep --untracked` 를 실행해 CI, Dockerfile, Terraform, package.json, Playwright 설정, 다른 스크립트, 시험, 문서의 참조를 모았다. Python 시험 지원 코드는 AST 로 `from test.fakes import ...` 같은 import 와 모듈 속성 접근을 열거했고, fixture 는 함수 인자와 `usefixtures` 를 열거했다. TS 지원 코드는 export 이름마다 다른 파일의 단어 경계 일치를 셌다.

## 1. 요약

### 1.1 scripts/ (추적 파일 60개, README 제외)

| 분류 | 건수 | 파일 | 줄 수 |
|---|---|---|---|
| KEEP | 35 | CI, Dockerfile, Terraform, package.json, Playwright 설정 또는 e2e 명세에서 실행된다 | 해당 없음 |
| MANUAL | 18 | 자동 실행처는 없고 `docs/**` 나 e2e 명세가 수동 실행으로 안내한다 | 해당 없음 |
| REDESIGN | 4 | PLAN68 매니저 시연 도구. 표시만 한다 | 840 |
| DEL-0 | 1 (추정) | `scripts/dev/capture_surface.mjs` | 64 |
| DEL-T | 2 | `scripts/tools/read_subagent_report.py`(추정), `scripts/workers/run_source_watch.py`(확실하지만 삭제 비권장) | 143 + 105 |

### 1.2 시험 지원 코드

| 분류 | 건수 | 항목 |
|---|---|---|
| DEL-0 (확실) | 5 | `e2e/fixtures/surfaces.ts` 전체, `DEMO_STORES`, `returnToStaffInspectionList`, `PACKAGE_PREFIX`, `composition_relative_paths` |
| DEL-T (추정) | 3 | conftest fixture `tenant_a`, `tenant_b`, `fake_state_repo`. 하네스 자기점검 시험 하나만 쓴다 |
| 나머지 | 전부 사용 중 | `test/fakes.py` 의 모든 클래스, conftest 의 나머지 fixture 19개, `test/` 의 helper 모듈, `web/test-support/`, `web/test/`, e2e 지원 코드 |

시험 파일 안에 정의된 fixture 273개는 AST 검사에서 소비자가 없는 것이 0건이었다.

### 1.3 예상 삭제 줄 수

| 구분 | 줄 수 | 근거 |
|---|---|---|
| 확실한 DEL-0 (시험 지원 코드) | 약 45 | surfaces.ts 29, DEMO_STORES 3, returnToStaffInspectionList 6, PACKAGE_PREFIX 3, composition_relative_paths 4 |
| 추정 DEL-0 | 64 | capture_surface.mjs |
| 추정 DEL-T | 약 288 | read_subagent_report.py 143 와 그 시험 135, 자기점검 전용 fixture 약 10 |
| 합계 (권고 가능한 범위) | 약 400 | |
| 사용자 결정에 따른 조건부 후보 | 약 2,100 | 4절 참고. migrate_supabase_to_cloudsql.py 사슬 1,312, build_demo_backup.mjs 271, qa_collect_artifacts.py 185, terraform_gate.sh 51, run_source_watch.py 와 시험 285 |

핵심 결론은 두 가지다. 첫째, `scripts/` 의 60개 중 필요 근거가 없는 파일은 DEL-0 1개(`capture_surface.mjs`, 추정)와 DEL-T 1개(`read_subagent_report.py`, 추정)뿐이다. CI 나 배포 이미지에서 실행되지 않는 나머지 18개는 운영자 수동 도구로 문서화돼 있어 MANUAL 로 분류했고, `run_source_watch.py` 는 시험만 검사하지만 배포 연결 대상이라 삭제를 권하지 않는다. 둘째, 시험 지원 코드는 거의 전부 쓰이고, 죽은 것은 export 5개와 fixture 3개 수준이다.

## 2. scripts 표 (추적 파일 60개)

범례: CI = `.github/workflows`, IMG = `deploy/*/Dockerfile` 의 COPY, TF = `infra/terraform` 의 Cloud Run Job 정의, PW = `playwright*.config.ts`, T = 시험이 import 하거나 파일 내용을 검사함.

공통 주의 1: `test/harness/test_scripts_are_runnable.py:57-71` 은 `src` 를 import 하는 모든 `scripts/**/*.py` 를 동적으로 열거해 import 만 해 본다. 모든 스크립트에 똑같이 적용되므로 개별 스크립트의 실행처 근거로 쓰지 않았고 아래 T 열에도 넣지 않았다.

공통 주의 2: `src/infrastructure/runtime/executable_digest.py:25-29` 의 `EXECUTABLE_BUNDLE_FILES` 는 스크립트 5개(bootstrap_storeos_runtime, contract_runtime_executable_digest, migrate_storeos, setup_storeos_checkpointer, smoke_model_providers)를 이미지 digest 대상으로 고정한다. 이 5개는 지우면 digest 계약이 깨진다.

| 파일 | 실행처 `파일:줄` | 분류 | 확신 | 비고 |
|---|---|---|---|---|
| scripts/checks/check_readiness_manifest.py | `.github/workflows/backend-tests.yml:280` | KEEP | 확실 | T: `test/readiness/test_readiness_fresh_results.py:11-13` |
| scripts/checks/smoke_langfuse_delivery.py | 자동 실행처 없음. `docs/operations/LANGFUSE_SELFHOST_OBSERVABILITY_RUNBOOK.md:64,78` 이 수동 실행으로 안내 | MANUAL | 확실 | T: `test/unit/deploy/test_langfuse_delivery_smoke_contract.py:10`. `docs/release/plan66/completion-claim-audit.md:19` 가 배포 workflow 연결이 없다고 스스로 적는다 |
| scripts/checks/smoke_model_providers.py | `.github/workflows/backend-deploy.yml:499`, `live-adapter-checks.yml:77` | KEEP | 확실 | IMG `deploy/api/Dockerfile:29`, digest 번들 |
| scripts/checks/smoke_okf_worker_assembly.py | `.github/workflows/ingest-worker-smoke.yml:52` | KEEP | 확실 | IMG `deploy/local/ingest-worker/Dockerfile:84` |
| scripts/checks/smoke_worker_route.py | `.github/workflows/backend-deploy.yml:888,961` | KEEP | 확실 | IMG `deploy/api/Dockerfile:30` |
| scripts/checks/terraform_gate.sh | 자동 실행처 없음. 파일 머리말 `:11-13` 이 'CI 에는 아직 등재하지 않는다'고 적는다. `.github/workflows/infra-drift.yml:61` 은 `terraform fmt` 만 직접 실행한다. 문서는 `docs/plans/PLAN_62_production_platform_v2.md:970` 의 게이트로 안내 | MANUAL | 확실 | 시험 참조 없음(`test/unit/deploy/test_terraform_layout.py` 는 이 파일을 호출하지 않는다). 51줄 |
| scripts/db/bootstrap_storeos_runtime.py | `.github/workflows/backend-deploy.yml:554`, TF `infra/terraform/modules/runtime/main.tf:136` | KEEP | 확실 | IMG `deploy/api/Dockerfile:15`, digest 번들 |
| scripts/db/contract_runtime_executable_digest.py | `.github/workflows/backend-deploy.yml:1043` | KEEP | 확실 | IMG `deploy/api/Dockerfile:16`, digest 번들 |
| scripts/db/migrate_kp.py | 직접 실행처 없음. `scripts/ops/provision_db_credentials.py:359` 가 `apply_migrations` 를 import 한다(운영 수동 도구 사슬) | MANUAL | 확실 | T: `test/unit/deploy/test_kp_migration_runner.py:23`. 지식 플레인 VM 마이그레이션 경로(`infra/terraform/modules/data/main.tf:248` 주석) |
| scripts/db/migrate_storeos.py | `.github/workflows/backend-deploy.yml:517`, `deploy/local/compose.yaml:46`, TF `main.tf:106` | KEEP | 확실 | IMG, digest 번들, 다른 스크립트 2개가 import(`contract_runtime_executable_digest.py:14`, `setup_storeos_checkpointer.py:12`) |
| scripts/db/migrate_supabase_to_cloudsql.py | 실행처 없음. IMG 에도 없다(`docs/operations/REMAINING_WORK_20260906.md:358-362` 가 확인). 안내는 `docs/plans/PLAN_62_production_platform_v2.md:783`, `docs/operations/REMAINING_WORK_20260903.md:199-227` | MANUAL | 추정 | 시험이 이 스크립트를 import 하지 않고 `src/infrastructure/persistence/data_migration.py` 만 검사한다(`test/integration/test_supabase_to_cloudsql_migration.py:26`). 운영 사용자가 0명이라 옮길 대상이 시연 데이터뿐이다(REMAINING_WORK:364-367). 4절 참고. 163줄 |
| scripts/db/setup_storeos_checkpointer.py | `.github/workflows/backend-deploy.yml:535`, TF `main.tf:122` | KEEP | 확실 | IMG `deploy/api/Dockerfile:28`, digest 번들 |
| scripts/dev/capture_surface.mjs | 실행처 없음. `scripts/README.md:99` 색인과 자기 docstring(`:9,35`)만 있다. `docs/` 에는 실행 안내가 없다(언급은 전부 `docs/release/plan68/evidence/*freeze*.json` 해시 목록) | DEL-0 | 추정 | 64줄. 사람 눈 검사용 수동 도구라고 README 가 적어서 MANUAL 로 볼 수도 있다. 4절 참고 |
| scripts/dev/manager_demo_gateway.py | `scripts/dev/run_manager_demo.py:78`, `scripts/seed/seed_manager_demo.py:52`, `scripts/e2e/manager_test_profile.py:8` 가 import | REDESIGN | 확실 | PLAN68 매니저 시연의 고정 응답 Gateway. T: `test/unit/test_manager_demo_guard.py:28`. 179줄 |
| scripts/dev/run_local_dev_api.py | PW `playwright.demo.config.ts:136`, `playwright.live.config.ts:97`, `playwright.qa.config.ts:146`, `playwright.rehearsal.config.ts:80` | KEEP | 확실 | 시드와 probe 15곳 이상이 상수를 import. 491줄 |
| scripts/dev/run_manager_demo.py | PW `playwright.manager.config.ts:68` 이 `e2e/manager/fixtures/start_api.py` 를 실행하고 그 파일이 import(`start_api.py:12`). `e2e/manager/harness.ts:89` 가 `run_manager_demo.py tick` 을 실행 | REDESIGN | 확실 | PLAN68 시연 실행기. `e2e:manager` 가 쓴다. 자율형 재설계 대상이라 표시만 한다. 340줄 |
| scripts/e2e/build_demo_backup.mjs | 실행처 없음. `docs/plans/PLAN_54_completion_roadmap.md:86`, `docs/plans/PLAN_58_demo_llm_activation.md:1011` 이 '백업 PDF 재생성'으로 수동 실행 안내 | MANUAL | 확실 | 271줄. 이전 감사 `docs/audits/diagnosis_20260827_원본/07_dead_code.md:126-143` 가 '보존(자산)'으로 판정했다 |
| scripts/e2e/hq02_distribution_probe.py | `e2e/hq/hq02-distribution-helper.ts:14` (`e2e:hq02`, `e2e:data-return`) | KEEP | 확실 | T: `test/unit/test_live_e2e_harness_contract.py:33`. 다른 probe 4개가 import |
| scripts/e2e/hq03_execution_probe.py | `e2e/hq/hq03-execution.spec.ts:29`, `e2e/hq/hq-document-revision.spec.ts:90` | KEEP | 확실 | T: `test/unit/test_hq03_execution_probe_scope.py:4` |
| scripts/e2e/hq04_staff_b_probe.py | `e2e/hq/hq04-staff-b-helper.ts:23` | KEEP | 확실 | T: `test/integration/test_hq04_staff_b_auth_pg.py:21`, `test_hq04_staff_b_reset_pg.py:17`. `reset_live_e2e.py:57` 이 import |
| scripts/e2e/hq_authoring_probe.py | `e2e/hq/hq-standard-authoring.spec.ts:9` (`playwright.hq.config.ts:13`, `e2e:hq`) | KEEP | 확실 | |
| scripts/e2e/hq_revision_probe.py | `e2e/hq/hq-revision.spec.ts:27` (`e2e:hq-revision`) | KEEP | 확실 | |
| scripts/e2e/live_e2e_probe.py | `e2e/live/harness.ts:338` (`e2e:live`) | KEEP | 확실 | T: `test/unit/test_live_e2e_harness_contract.py:290` |
| scripts/e2e/manager_test_profile.py | `e2e/manager/fixtures/start_api.py:13`, `margin_reobserve.py:15`, `work_controls.py:15` 가 import | REDESIGN | 확실 | 33줄. PLAN68 매니저 E2E 의 연결과 가드. T: `test/unit/test_manager_demo_guard.py:341` |
| scripts/e2e/process_document_revision_fixture.py | `e2e/hq/hq-document-revision.spec.ts:11` (`e2e:hq-document`) | KEEP | 확실 | |
| scripts/e2e/qa_collect_artifacts.py | 자동 실행처 없음. `docs/qa/report-20260824.md:563` 이 수동 명령으로 안내한다. e2e 명세는 주석으로만 언급(`e2e/qa/a11y/axe.spec.ts:68`, `e2e/qa/frontend/smoke.spec.ts:158`) | MANUAL | 확실 | `scripts/README.md:97` 색인. 시험 참조 없음. 185줄 |
| scripts/e2e/reset_demo_runs.py | `e2e/demo/fixtures/reset.setup.ts:32` (`e2e:demo`, `e2e:rehearsal`) | KEEP | 확실 | T 다수(`test/unit/test_live_e2e_harness_contract.py:596` 등) |
| scripts/e2e/reset_live_e2e.py | `e2e/live/fixtures/reset.setup.ts:22` (`e2e:live`, `e2e:hq-revision`) | KEEP | 확실 | T 다수. 다른 스크립트 4개가 import |
| scripts/ops/emit_github_variables.py | 자동 실행처 없음. `docs/operations/GCP_ENVIRONMENT_STATUS.md:154` 가 수동 실행으로 안내 | MANUAL | 확실 | T: `test/unit/deploy/test_github_variable_coverage.py:41`. Terraform 주석 3곳(`infra/terraform/envs/prod/outputs.tf:76,137`, `modules/runtime/outputs.tf:34`)이 소비자로 지목 |
| scripts/ops/import_manual_sales_csv.py | 실행처 없음. `docs/release/plan66/local-continuation-20260911.md:44` 가 수동 실행으로 안내 | MANUAL | 확실 | T: `test/unit/test_manual_sales_csv.py:8`, `test/integration/test_manual_sales_csv_pg.py:5`. POS 연동 전 임시 입력 경로(같은 문서 :16) |
| scripts/ops/manage_cost_evidence.py | 자동 실행처 없음. `docs/release/plan66/cost-evidence-operations.md:26,36,44` 가 수동 실행으로 안내 | MANUAL | 확실 | IMG `deploy/api/Dockerfile:25` 에 실려 있으나 Job 이 없다. T: `test/unit/test_cost_evidence_cli.py:10`, `test/integration/test_cost_evidence_cli_pg.py:25` |
| scripts/ops/propose_fix.py | `.github/workflows/ops-remediation.yml:157` | KEEP | 확실 | T: `test/unit/ops/test_propose_fix_refusal.py:25` |
| scripts/ops/provision_db_credentials.py | 자동 실행처 없음. `docs/operations/GCP_ENVIRONMENT_STATUS.md:99`, `docs/operations/PRODUCTION_READINESS_20260903.md:326,347` 이 수동 실행으로 안내. Terraform 주석 `infra/terraform/modules/data/kp_startup.sh.tftpl:25` | MANUAL | 확실 | T: `test/unit/deploy/test_db_credential_provisioning.py:30`. 432줄 |
| scripts/ops/put_secrets.py | 실행처 없음. `docs/operations/GCP_ENVIRONMENT_STATUS.md:98,172` 가 수동 실행으로 안내 | MANUAL | 확실 | 시험 참조 없음. 113줄 |
| scripts/ops/reconcile_model_budget.py | 자동 실행처 없음. `docs/operations/BILLING_RECONCILIATION.md:27-28` 이 수동 실행으로 안내 | MANUAL | 확실 | IMG `deploy/api/Dockerfile:26`. T: `test/unit/deploy/test_recurring_worker_packaging.py:14`, `test/integration/test_budget_recovery_operator_pg.py:67` |
| scripts/ops/remediation_gate.py | `.github/workflows/ops-remediation.yml:84` | KEEP | 확실 | 시험의 파일명 직접 참조는 없고 워크플로를 통해서만 실행된다 |
| scripts/ops/seed_structural_config.py | 실행처 없음. `docs/operations/GCP_ENVIRONMENT_STATUS.md:100` 이 표에서 '구조 설정을 심는다'로 나열 | MANUAL | 확실 | 시험 참조 없음. 96줄. 값을 출력하는 도구다(자기 docstring `:9`) |
| scripts/seed/_qa_guard.py | `seed_qa_screens.py:40`, `seed_qa_foreign_tenant.py:22` 가 import | KEEP | 확실 | 21줄 |
| scripts/seed/_qa_operation_screens.py | `seed_qa_screens.py:41` 이 import | KEEP | 확실 | T: `test/unit/test_qa_operation_screens_seed.py:14` |
| scripts/seed/live_e2e_seed_campaign_opportunity.py | `e2e/live/harness.ts:295` | KEEP | 확실 | |
| scripts/seed/live_e2e_seed_grant.py | `e2e/live/harness.ts:318` | KEEP | 확실 | |
| scripts/seed/seed_franchise_demo.py | 자동 실행 없음. `playwright.demo.config.ts:48` 과 `e2e/demo/tests/00-preflight.spec.ts:54` 가 선행 수동 실행으로 안내. `reset_demo_runs.py:55` 가 import | KEEP | 확실 | 3,100줄. T 다수(`test/unit/test_demo_seed_*`, `test/harness/test_goal_ref_parity.py:46` 등) |
| scripts/seed/seed_local_dev.py | 자동 실행 없음. `docs/agents/e2e-control.md:213` 등이 선행 수동 실행으로 안내. e2e 명세 다수가 선행 조건으로 지목 | KEEP | 확실 | T: `test/harness/test_agent_run_producer_wiring.py:189` 등 |
| scripts/seed/seed_manager_demo.py | `e2e/manager/harness.ts:64` (`e2e:manager` 의 seed 단계) | REDESIGN | 확실 | PLAN68 매니저 시연 시드. T: `test/unit/test_manager_demo_guard.py:30`. 288줄 |
| scripts/seed/seed_qa_foreign_tenant.py | 자동 실행 없음. `docs/agents/e2e-control.md:213` 이 `e2e:qa` 선행 절차로 안내. 값은 `e2e/qa/api/01-idor.spec.ts` 가 소비 | MANUAL | 확실 | 시험 참조 없음. 78줄 |
| scripts/seed/seed_qa_screens.py | 자동 실행 없음. `e2e/qa/screens.manifest.ts:90` 이 선행 수동 실행으로 안내 | MANUAL | 확실 | T: `test/unit/test_qa_grant_seed_access.py:37` |
| scripts/tools/generate_openapi_types.py | `package.json:9-10`, `web/package.json:9-10` (`api:generate`, `api:check`, `verify:web`) | KEEP | 확실 | T: `test/unit/api/test_openapi_types_generation.py:8` |
| scripts/tools/read_subagent_report.py | 실행처 없음. 개발 하네스용 | DEL-T | 추정 | T: `test/unit/test_read_subagent_report.py:21` (135줄). 실제 사용본은 `C:\Users\aquap\.claude\tools\read_subagent_report.py` 이며 `docs/release/plan68/HANDOFF_next_agent_20261005.md:253` 과 전역 CLAUDE.md 가 그 경로를 지목한다. 레포 사본에는 `--write-content` 옵션이 0건이고 홈 사본에는 3건이라 구버전이다 |
| scripts/tools/sign_lab01_approval.py | 실행처 없음. `docs/release/lab01/README.md:17` 이 검수자의 수동 실행으로 안내 | MANUAL | 확실 | 시험 참조 없음. 105줄. `docs/release/lab01/2026-approval.json.example:15` 가 생성기로 지목 |
| scripts/tools/todo_to_discord.py | `.github/workflows/todo-digest.yml:31` | KEEP | 확실 | 시험 참조 없음. 스킬 문서 `.claude/skills/todo-extract/SKILL.md:61` |
| scripts/workers/refresh_agent_observations.py | `.github/workflows/backend-deploy.yml:1106`, TF `main.tf:181` | KEEP | 확실 | IMG `deploy/api/Dockerfile:20` |
| scripts/workers/run_automation_scheduler.py | `.github/workflows/backend-deploy.yml:1204`, TF `main.tf:195` | KEEP | 확실 | IMG `deploy/api/Dockerfile:21` |
| scripts/workers/run_dossier_worker.py | `.github/workflows/backend-deploy.yml:1068`, TF `main.tf:169` | KEEP | 확실 | IMG `deploy/api/Dockerfile:22` |
| scripts/workers/run_grants_ingest.py | `.github/workflows/backend-deploy.yml:574`, TF `main.tf:152` | KEEP | 확실 | IMG `deploy/api/Dockerfile:23` |
| scripts/workers/run_law_ingest.py | 실행처 없음. `docs/plans/PLAN_25_phase1_wbs.md:168-173,219` 가 로컬 수동 실행으로 안내. IMG 에도 없다(`scripts/README.md:36`) | MANUAL | 확실 | 시험의 파일명 참조 0건. 법령 코퍼스 적재 진입점이며 `docs/operations/REMAINING_WORK_20260906.md:790-796` 이 배포 연결을 요구 중이라 삭제 대상이 아니다. 141줄 |
| scripts/workers/run_okf_ingest_worker.py | `.github/workflows/backend-deploy.yml:1144`, TF `main.tf:213` | KEEP | 확실 | IMG `deploy/local/ingest-worker/Dockerfile:81` |
| scripts/workers/run_okf_purge_worker.py | `.github/workflows/backend-deploy.yml:1155`, TF `main.tf:259`, ENTRYPOINT `deploy/local/ingest-worker/Dockerfile:113` | KEEP | 확실 | |
| scripts/workers/run_recurring_billing.py | 자동 실행처 없음. `docs/release/plan66/recurring-billing-worker.md:21` 이 수동 실행으로 안내하고, 같은 문서가 이 CLI 의 존재는 Scheduler 배포 증거가 아니라고 적는다 | MANUAL | 확실 | IMG `deploy/api/Dockerfile:24` 에 실려 있으나 `infra`, `.github` 에 recurring_billing 참조가 0건이라 Job 이 없다. T: `test/unit/test_recurring_billing_job.py:4`, `test/integration/test_billing_worker_pg.py:16` |
| scripts/workers/run_sandbox_task.py | `.github/workflows/backend-deploy.yml:1250`, TF `main.tf:239` | KEEP | 확실 | IMG `deploy/api/Dockerfile:27` |
| scripts/workers/run_source_watch.py | 실행처 없음. IMG 에도 없다(`scripts/README.md:37`). `.env.example:274` 가 소비자로 지목 | DEL-T | 확실 | T: `test/unit/deploy/test_source_watch_entrypoint.py:46` (180줄). 그러나 삭제 대상이 아니다. `docs/operations/REMAINING_WORK_20260906.md:995-997` 과 `docs/release/plan68/capability-routing-contract.md:150` 이 배포 연결 누락으로 지적하는 기능이다. 4절 참고. 105줄 |

보조 발견 1: `scripts/workers/run_manager_wakeups.py` 는 존재하지 않는다. `docs/plans/PLAN_68_agent_first_manager.md:301`(D68-18)은 이 파일을 '수동·시험 진입점'으로 적지만 `docs/release/plan68/k06-implementation-plan-20261004.md:98` 이 만들지 않았다고 기록한다. 계획서의 문장이 낡았다.

보조 발견 2: `scripts/README.md` 색인이 낡았다. 'ops/' 폴더 10개 파일의 설명이 없고, `scripts/e2e/` 의 hq probe 6개와 `manager_test_profile.py`, `scripts/workers/` 의 `run_recurring_billing.py` 와 `run_sandbox_task.py` 가 표에 없다. 헤더는 '7개 폴더'라고 적지만 실제로는 `checks`, `db`, `dev`, `e2e`, `ops`, `seed`, `tools`, `workers` 8개다.

## 3. 시험 지원 코드 표

### 3.1 삭제 후보 (DEL-0, DEL-T)

| `파일:줄` | 심볼 | 사용처 | 분류 | 확신 |
|---|---|---|---|---|
| `e2e/fixtures/surfaces.ts:1-29` | `PRODUCT_SURFACES`, `NARROW_EXTRA_SURFACES`, `NARROW_WIDTHS` (파일 전체) | 사용처 0. 레포 전체 검색에서 정의 3곳 외 일치가 없다. 이 목록을 추출했다고 적힌 `e2e/tests/readable-surfaces.spec.ts` 는 `:21` 에 자체 `SURFACES` 배열을 쓰고 `:16-19` 에서 이 모듈을 import 하지 않는다. `e2e/tests/shell-narrow.spec.ts:17` 도 import 하지 않는다 | DEL-0 | 확실 |
| `e2e/demo/harness.ts:30-31` | `DEMO_STORES` | 사용처 0. 같은 파일의 `DEMO_CASES`(`:34`)는 쓰인다 | DEL-0 | 확실 |
| `e2e/hq/hq03-execution-steps.ts:151-155` | `returnToStaffInspectionList` | 사용처 0. 같은 파일의 다른 export 8개는 `hq03-execution.spec.ts:14`, `hq-revision.spec.ts:9`, `hq-document-revision.spec.ts:7` 이 쓴다 | DEL-0 | 확실 |
| `test/support/composition_source.py:30` | `PACKAGE_PREFIX` | 사용처 0, 파일 내부 사용 0. docstring 의 '개체수 대조'도 이 상수를 쓰지 않는다 | DEL-0 | 확실 |
| `test/support/composition_source.py:48-50` | `composition_relative_paths` | 사용처 0, 파일 내부 사용 0 | DEL-0 | 확실 |
| `test/conftest.py:758` | fixture `tenant_a` | `test/harness/test_harness_selfcheck.py:44,77` 두 함수만 쓴다. 이 시험은 fixture 가 살아 있는지 확인하는 자기점검이다 | DEL-T | 추정 |
| `test/conftest.py:763` | fixture `tenant_b` | `test/harness/test_harness_selfcheck.py:77` 하나만 쓴다 | DEL-T | 추정 |
| `test/conftest.py:782` | fixture `fake_state_repo` | `test/harness/test_harness_selfcheck.py:44` 하나만 쓴다 | DEL-T | 추정 |

### 3.2 `test/fakes.py` (전부 사용 중)

| `파일:줄` | 심볼 | 사용처 (import 하는 시험 파일 수) | 분류 | 확신 |
|---|---|---|---|---|
| `test/fakes.py:38` | `FakeActor` | 7개 파일(`test/conftest.py:13`, `test/e2e/test_peo01_loop.py:36` 등) | KEEP | 확실 |
| `test/fakes.py:46` | `FakeTenantScope` | 47개 파일 | KEEP | 확실 |
| `test/fakes.py:54` | `InMemoryStateRepository` | 23개 파일 | KEEP | 확실 |
| `test/fakes.py:83` | `_Request` | `InMemoryApprovalGate` 내부(`:93,100,120`) | KEEP | 확실 |
| `test/fakes.py:90` | `InMemoryApprovalGate` | `test/conftest.py:13`, `test/harness/test_harness_selfcheck.py:15` | KEEP | 확실 |
| `test/fakes.py:130` | `FakeSensor` | `test/unit/application/test_capability_tick_fakes.py:7` 한 곳 | KEEP | 확실 |
| `test/fakes.py:142` | `FakeModelGateway` | 4개 파일(`test/e2e/test_work_engine_three_patterns.py:27` 등) | KEEP | 확실 |
| `test/fakes.py:243` | `FakeOutbox` | `test/unit/application/test_capability_tick_fakes.py:7` 한 곳 | KEEP | 확실 |
| `test/fakes.py:255` | `FakeSalesSource` | `test/integration/test_ingest_sales_from_source.py:11` 한 곳 | KEEP | 확실 |
| `test/fakes.py:306` | `InMemoryRenderedResultStore` | 4개 파일 | KEEP | 확실 |
| `test/fakes.py:318` | `InMemoryPhotoStorage` | 11개 파일 | KEEP | 확실 |
| `test/fakes.py:358` | `PassthroughImageSanitizer` | 9개 파일 | KEEP | 확실 |
| `test/fakes.py:28` | `WRITE_PATH_TRANSITIONS` | `test/unit/domain/test_write_path.py:21` (도메인 전이 규칙과의 parity 센서) | KEEP | 확실 |
| `test/fakes.py:24` | `_AUTO_STRUCTURED_OUTPUT` | `FakeModelGateway` 내부(`:151,189`) | KEEP | 확실 |
| `test/fakes.py:18-22` | `CrossTenantAccess`, `IllegalTransition`, `PermissionDenied` (재노출) | `test/harness/test_harness_selfcheck.py:15` 가 `test.fakes` 에서 import 한다 | KEEP | 확실 |

### 3.3 `test/conftest.py` 의 fixture (함수 수는 해당 fixture 를 인자로 받는 함수의 수)

| `파일:줄` | 심볼 | 사용처 | 분류 | 확신 |
|---|---|---|---|---|
| `test/conftest.py:392` | `pg_migrated` (session) | 함수 8개와 `usefixtures` 1곳 | KEEP | 확실 |
| `test/conftest.py:444` | `clean_db` | 함수 13개 | KEEP | 확실 |
| `test/conftest.py:469` | `pg_admin` | 함수 1,172개 | KEEP | 확실 |
| `test/conftest.py:479` | `app_conn_factory` | 함수 903개 | KEEP | 확실 |
| `test/conftest.py:490` | `sandbox_control_conn_factory` | `test/security/test_sandbox_control_ledger_rls.py:65` 등 함수 8개 | KEEP | 확실 |
| `test/conftest.py:501` | `pg_repo` | 함수 31개 | KEEP | 확실 |
| `test/conftest.py:508` | `admin_conn_factory` | 함수 379개 | KEEP | 확실 |
| `test/conftest.py:519` | `platform_repo` | `test/integration/test_agent_tool_execution_pg.py:19`, `test_bizinfo_ingest_live.py:18`, `test_mon03_real_repo.py:65` | KEEP | 확실 |
| `test/conftest.py:527` | `platform_scope` | 위 `platform_repo` 와 같은 3곳 | KEEP | 확실 |
| `test/conftest.py:535` | `run_store` | 함수 50개 | KEEP | 확실 |
| `test/conftest.py:542` | `scope_a` | 함수 168개 | KEEP | 확실 |
| `test/conftest.py:572` | `kp_okf_adapter` | 함수 22개 | KEEP | 확실 |
| `test/conftest.py:631` | `kp_app_conn_factory` | 함수 10개 | KEEP | 확실 |
| `test/conftest.py:648` | `kp_writer_conn_factory` | 함수 9개 | KEEP | 확실 |
| `test/conftest.py:663` | `outbox_service` | 함수 17개 | KEEP | 확실 |
| `test/conftest.py:670` | `make_approval` | 함수 26개 | KEEP | 확실 |
| `test/conftest.py:703` | `seed_tenants` | 함수 592개 | KEEP | 확실 |
| `test/conftest.py:768` | `make_actor` | `test/harness/test_harness_selfcheck.py:44`, `test/integration/test_manual_distribute.py:26`, `test/unit/application/test_approval_model.py:13` | KEEP | 확실 |
| `test/conftest.py:787` | `fake_approval_gate` | `test/harness/test_harness_selfcheck.py:44`, `test/unit/application/test_approval_model.py:13` | KEEP | 확실 |
| `test/conftest.py:726,742` | `pytest_configure`, `pytest_collection_modifyitems` | pytest 가 자동 호출한다. `awaiting_impl` 과 `live` 마커를 처리한다 | KEEP | 확실 |
| `test/conftest.py:348,359,552,563,607,626` | `_pg_available`, `_claim_db_or_fail`, `_kp_available`, `_kp_fake_embed`, `_apply_kp_migrations`, `_require_pg` | 모두 파일 안에서 정의 외 1회 이상 사용 | KEEP | 확실 |

`test/conftest.py` 외에는 `conftest.py` 가 없다(추적 파일 전체 검색 결과 1개).

### 3.4 `test/` 의 helper 모듈

| `파일:줄` | 심볼 | 사용처 | 분류 | 확신 |
|---|---|---|---|---|
| `test/builders.py` | `make_identity`(99개 파일), `make_policy`(93), `make_run_context`(55), `make_model_usage`(28), `make_tool_call`(17), `make_model_request`(17), `make_sync_decision`(7), `make_policy_snapshot_ref`(5), `make_automation`(4), `make_trigger_spec`(3), `_TENANT`(1) | 모든 심볼이 1개 파일 이상에서 import 된다 | KEEP | 확실 |
| `test/manager_case_support.py:1-76` | `make_case_change` | 19개 파일. `e2e/manager/fixtures/work_controls.py:23` 도 import 한다 | KEEP (PLAN68 매니저 사례 관련, REDESIGN 영향권) | 확실 |
| `test/okf_lightrag_stub.py` | `LIGHTRAG_TEXT_TABLES`, `ensure_lightrag_tables`, `grant_reader_select`, `LIGHTRAG_STATUS_TABLE`, `_STATUS_COLUMNS` | 앞 3개는 `test/security/test_okf_kp_rls.py:11`, `test/integration/test_okf_at_rest_wiring.py:42` 가 쓰고, 뒤 2개는 파일 내부에서 쓴다 | KEEP | 확실 |
| `test/web_reachability.py` | `code`, `strip_imports`, `web_sources`, `mounted`, `reachable_from_screens` | `test/harness/test_inventory_screen_composition.py:21`, `test_inventory_write_callers.py:24-26`, `test_case_action_callers.py:35` | KEEP | 확실 |
| `test/support/composition_source.py` | `composition_source`(9개 파일), `composition_trees`(7), `composition_definition`(2), `called_name`(1), `composition_files`(내부 4회) | 위 3.1 의 두 심볼 외 전부 사용 | KEEP | 확실 |
| `test/support/deployed_code.py` | `shipped_scripts_outside_src`(3개 파일), `shipped_relative_paths`, `mypy_roots`, `ROOT`, `PYPROJECT`(각 1), `shipped_python_paths`, `_copy_sources`(내부) | `test/unit/deploy/test_gate_scope_covers_the_image.py:37`, `test/harness/test_env_key_parity.py:19`, `test/unit/deploy/test_recurring_worker_packaging.py:5` 등 | KEEP | 확실 |
| `test/support/interrupts.py` | `InterruptingGraph`(2개 파일), `ACTION`, `DETAIL`(각 2), `Interrupt`, `Task`, `Snapshot`, `execution_interrupt`(각 1), `STORE_ID`(내부) | `test/integration/test_c3_delegation_chain_pg.py:67`, `test/unit/agents/test_interrupt_becomes_an_approval_row.py:51`, `test/unit/agents/test_tick_driver_composition.py:32` | KEEP | 확실 |
| `test/support/models.py` | `ScriptedChatModel`(18개 파일), `tool_call_message`(15), `final_message`(15) | `test/e2e/agents/test_hitl_apps.py:30` 등 | KEEP | 확실 |
| `test/fixtures/*.json`, `test/unit/domain/fixtures/*.json` | 데이터 파일 4개 | 각 파일을 파일명으로 1곳씩 참조한다 | KEEP | 확실 |
| `test/data/golden/*.json` | 데이터 파일 6개 | 파일명 참조는 없으나 `test/unit/okf/test_golden_runner.py:14` 가 디렉터리를 통째로 읽는다 | KEEP | 확실 |

### 3.5 `web/` 시험 지원 코드

| `파일:줄` | 심볼 | 사용처 | 분류 | 확신 |
|---|---|---|---|---|
| `web/test-support/consent.pg.integration.test.ts` | 시험 파일(지원 코드 아님) | `test/integration/test_consent_bff_pg.py:63` 이 vitest 로 실행하고, `web/vitest.config.ts:33` 의 `**/*.test.ts` 에도 걸린다 | KEEP | 확실 |
| `web/test-support/manager-briefing.pg.integration.test.ts` | 시험 파일 | `test/integration/test_next_bff_fastapi_pg.py:40` | KEEP | 확실 |
| `web/test-support/manager-degraded.pg.integration.test.ts` | 시험 파일 | `test/integration/test_next_bff_fastapi_pg.py:41` | KEEP | 확실 |
| `web/test/briefing-fixture.ts` | `briefingItem`, `briefingFixture` | `web/components/BriefingBoard.test.tsx:13` 등 3개 파일 | KEEP | 확실 |
| `web/test/manager-contact-fixture.ts` | `managerContactFixture` | 시험 6개 파일 | KEEP | 확실 |
| `web/test/operation-standards-revision-fixtures.ts` | export 9개(`TEMPLATE`, `STORE`, `OTHER_STORE`, `stores`, `manualBody`, `source`, `head`, `jsonResponse`, `saved`) | 시험 3개 파일이 합쳐서 9개 전부 import | KEEP | 확실 |
| `web/test/setup-dom.ts` | 설정 파일 | `web/vitest.config.ts:43` | KEEP | 확실 |

### 3.6 `e2e/` 의 fixture, harness, helper

| `파일:줄` | 심볼 | 사용처 | 분류 | 확신 |
|---|---|---|---|---|
| `e2e/fixtures/surfaces.ts` | 3.1 참고 | 사용처 0 | DEL-0 | 확실 |
| `e2e/fixtures/clipping.ts`, `db.ts`, `focus-ring.ts`, `offscreen.ts`, `readable.ts`, `seed-state.ts`, `table-geometry.ts`, `table.ts`, `touch-targets.ts` | 모든 함수 export | 각 export 가 다른 파일 1곳 이상에서 쓰이거나 같은 파일 안에서 쓰인다. 타입만 내보내고 파일 안에서만 쓰는 export(`CLIP_TOLERANCE_PX`, `FocusReport` 등)가 있으나 삭제 이득이 없다 | KEEP | 확실 |
| `e2e/fixtures/auth.setup.ts` | 설정 | `playwright.config.ts:36-38` 의 `setup` 프로젝트 | KEEP | 확실 |
| `e2e/demo/harness.ts` | 17개 export | 3.1 의 `DEMO_STORES` 외 전부 사용 | KEEP | 확실 |
| `e2e/demo/jargon.ts` | export 6개 | 전부 사용 | KEEP | 확실 |
| `e2e/demo/fixtures/auth.setup.ts`, `reset.setup.ts` | 설정 | `playwright.demo.config.ts:82-88` | KEEP | 확실 |
| `e2e/hq/hq02-distribution-helper.ts` | export 26개 | 전부 사용(내부 전용 7개 포함) | KEEP | 확실 |
| `e2e/hq/hq03-execution-steps.ts` | export 9개 | 3.1 의 1개 외 전부 사용 | KEEP | 확실 |
| `e2e/hq/hq04-staff-b-helper.ts` | export 5개 | 전부 사용 | KEEP | 확실 |
| `e2e/live/harness.ts` | export 33개 | 전부 사용 | KEEP | 확실 |
| `e2e/live/fixtures/auth.setup.ts`, `reset.setup.ts` | 설정 | `playwright.live.config.ts:78-84`, `playwright.hq-revision.config.ts:11` | KEEP | 확실 |
| `e2e/manager/dsn.ts`, `flow.ts`, `harness.ts` | export 22개 | 전부 사용 | REDESIGN | 확실 |
| `e2e/manager/fixtures/start_api.py`, `margin_reobserve.py`, `work_controls.py`, `seed.setup.ts` | 설정과 fixture | `playwright.manager.config.ts:56,68`, `e2e/manager/harness.ts:69,75` | REDESIGN | 확실 |
| `e2e/qa/global-setup.ts`, `harness.ts`, `screens.manifest.ts`, `fixtures/auth.setup.ts` | 설정과 helper | `playwright.qa.config.ts:54,77`, `e2e/qa/a11y/axe.spec.ts:8` 등 | KEEP | 확실 |
| `e2e/qa/llm-stub.mjs` | 스텁 서버 | `playwright.qa.config.ts:130` | KEEP | 확실 |
| `e2e/selftest/run-selftest.cjs` | 자기점검 | `package.json:34` (`e2e:selftest`) | KEEP | 확실 |

범위 밖 메모: `e2e/specs/*.md` 10개(385줄)는 e2e-planner 에이전트가 만드는 계획서이며 코드가 아니다. `.claude/agents/e2e-generator.md:8` 과 `docs/agents/e2e-control.md:454` 가 이 디렉터리를 참조하므로 이번 조사에서 판정하지 않았다. 10개 중 5개는 파일명이 다른 파일에서 한 번도 언급되지 않는다(exe-01-manual-check, login, mon-02-margin, mon-03-grant-hunter, peo-01-scheduler).

## 4. 판단이 애매한 항목과 이유

1. **`scripts/workers/run_source_watch.py` (DEL-T, 확실)**: 규칙상 시험만 이 파일을 검사하고 실행처가 없다. 그러나 `docs/operations/REMAINING_WORK_20260906.md:995-997` 이 이 파일이 어느 Dockerfile 에도 복사되지 않는 것을 결함으로 지적하고, `docs/release/plan68/capability-routing-contract.md:150`(U6)이 이 배치가 운영에서 정기 실행되는지 확인하지 못했다고 적는다. 삭제하면 F06 coverage 근거가 사라지므로 삭제 대상이 아니라 배포 연결 대상이다. 삭제 시 `test/unit/deploy/test_source_watch_entrypoint.py`(180줄)도 함께 지워야 한다.

2. **`scripts/tools/read_subagent_report.py` (DEL-T, 추정)**: 실제 사용본은 홈 디렉터리의 `read_subagent_report.py` 다. 전역 CLAUDE.md 와 `docs/release/plan68/HANDOFF_next_agent_20261005.md:253` 이 그 경로를 지목하고, 홈 사본에만 `--write-content` 가 있다. 레포 사본은 `test/unit/test_read_subagent_report.py` 5건이 고정한다. 레포 사본을 홈 사본과 맞추는 쪽이 삭제보다 안전한지는 사용자가 정해야 한다. 팀원이 레포만 클론하는 경우에는 레포 사본이 유일한 사본이 된다.

3. **`scripts/dev/capture_surface.mjs` (DEL-0, 추정)**: 실행처가 없고 `docs/` 안내도 없으나 `scripts/README.md:99` 가 '사람 눈 검사용, 손으로 부른다'고 설명한다. 이 레포는 렌더 결과를 사람 눈으로 확인하는 규칙을 별도로 두고 있어(메모리 색인의 '산출물은 눈으로 열어야 한다') 이 도구를 MANUAL 로 볼 여지가 있다. 64줄이라 보존 비용이 작다.

4. **`scripts/db/migrate_supabase_to_cloudsql.py` (MANUAL, 추정)**: 이 스크립트는 이미지에 실리지 않아 문서가 정한 실행 경로로는 돌릴 수 없고(`REMAINING_WORK_20260906.md:358-362`), 운영 사용자가 0명이라 옮길 대상이 시연 데이터뿐이다(같은 문서 :364-367). 스크립트를 지우면 `src/infrastructure/persistence/data_migration.py`(513줄)를 import 하는 곳이 시험뿐이 되고(`src` 안의 다른 사용처 0건), 그 시험 3개(`test/integration/test_supabase_to_cloudsql_migration.py` 321줄, `test/unit/persistence/test_data_migration_guards.py` 126줄, `test_data_migration_target_access.py` 189줄)도 연쇄적으로 쓸모가 없어진다. 사슬 전체는 약 1,312줄이다. 이전 계획이 취소됐는지는 사용자 결정이 필요하다.

5. **MANUAL 중 삭제 여부를 사용자에게 물어야 하는 것**: `scripts/checks/terraform_gate.sh`(51줄)는 자기 머리말이 CI 에 넣지 않는다고 밝히고, GCP 접촉이 보류돼 있다(D62-12). `scripts/e2e/build_demo_backup.mjs`(271줄)는 이전 감사가 '보존(자산)'으로 판정했으나 그 감사는 2026-08-27 기준이다. `scripts/e2e/qa_collect_artifacts.py`(185줄)는 2026-08-24 QA 라운드 보고서 한 곳만 수동 명령으로 안내한다. 이 셋은 문서가 수동 도구로 안내하므로 분류는 MANUAL 이지만, 해당 시연과 QA 라운드가 끝났다면 삭제 후보가 된다.

6. **배포 이미지에는 있으나 Job 이 없는 스크립트 3개**: `run_recurring_billing.py`, `manage_cost_evidence.py`, `reconcile_model_budget.py` 는 `deploy/api/Dockerfile:24-26` 에 COPY 되지만 `infra/terraform` 과 `.github/workflows` 에는 이들을 실행하는 Job 이 없다. 운영 문서(`docs/release/plan66/recurring-billing-worker.md`, `docs/operations/BILLING_RECONCILIATION.md`)가 수동 실행으로 안내하므로 MANUAL 로 분류했다. 다만 Scheduler 배포 증거가 없다는 문서 자신의 경고가 있어 PLAN66 상업화 범위가 줄면 DEL-T 로 바뀔 수 있다.

7. **자기점검 전용 fixture 3개 (DEL-T, 추정)**: `tenant_a`, `tenant_b`, `fake_state_repo` 는 `test/harness/test_harness_selfcheck.py` 하나만 쓴다. 이 시험은 fixture 가 살아 있음을 증명하는 용도라고 docstring(`:1-6`)이 밝히므로 순환 근거다. 삭제하려면 그 시험의 `test_fixtures_wire`(`:44`)와 `test_tenant_isolation_invariant`(`:77`)도 고쳐야 하고, 이 자기점검이 Playwright `e2e/selftest` 와 대응하는 의도적 센서라서 규모(약 10줄) 대비 이득이 작다.

8. **REDESIGN 표시 범위**: 이번 조사에서 PLAN68 매니저 관련으로 표시한 것은 `scripts/dev/manager_demo_gateway.py`(179줄), `scripts/dev/run_manager_demo.py`(340줄), `scripts/e2e/manager_test_profile.py`(33줄), `scripts/seed/seed_manager_demo.py`(288줄)와, 지원 코드의 `e2e/manager/*`(11개 파일), `test/manager_case_support.py`(76줄)다. `web/test/manager-contact-fixture.ts` 와 `web/test/briefing-fixture.ts` 도 매니저 화면 시험이 쓰지만 판단하지 않았다. 존재하지 않는 `run_manager_wakeups.py` 는 계획서 쪽 정정 대상이다.

9. **`scripts/seed/seed_franchise_demo.py` (KEEP, 3,100줄)**: 레포에서 가장 큰 스크립트이며 `e2e:demo`, `e2e:rehearsal` 선행 조건이다. 시험 센서 10곳 이상이 이 파일의 텍스트를 읽는다(`test/unit/test_demo_seed_uses_the_product_path.py:27`, `test/harness/test_goal_ref_parity.py:46` 등). 시연 스위트를 접으면 가장 큰 삭제 대상이 되지만, 그 경우 센서도 함께 정리해야 하므로 이번에는 KEEP 으로 두었다.

10. **검색의 한계**: 참조 검색은 파일명과 경로 문자열 기준이다. 동적으로 경로를 조립해 스크립트를 부르는 코드(`test/unit/test_live_e2e_harness_contract.py:60` 의 `rglob(f"{name}.py")` 같은 것)는 이름 하나를 정확히 식별하지 못할 수 있다. 위 분류에서 실행처가 없다고 한 항목은 모두 파일명 전체 일치와 모듈 import(`scripts.x.y`) 양쪽을 확인했다. 시험 안에서 정의한 helper 함수와 fixture 는 이번 범위에 넣지 않고 fixture 만 AST 로 확인했다.
