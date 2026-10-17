# scripts/ 색인

용도별 8개 폴더다. 아래 표의 **소비자** 열이 "누가 이 파일을 부르는가"이고, 이것이
스크립트를 옮기거나 지울 때 무엇이 깨지는지를 결정한다.

> 🔒 **경로를 바꾸면 337곳이 따라온다.** 개별 스크립트를 경로로 가리키는 참조가
> `docs/` 127, `test/` 46, `deploy/` 37, CI 20곳 등에 흩어져 있다. 폴더를 옮길 때는
> Dockerfile 의 파일 단위 `COPY`, CI 명령, 그리고 Dockerfile 내용을 단언하는 테스트를
> 함께 고쳐야 한다.

> 🔴 **`ROOT` 깊이는 `parents[2]` 다.** `python scripts/<그룹>/<파일>.py` 로 부르면
> `sys.path[0]` 이 repo 루트가 아니라 스크립트가 있는 폴더다. `src` 를 import 하는
> 스크립트는 전부 아래 preamble 을 갖는다. 빠뜨리면 `ModuleNotFoundError: No module
> named 'src'` 가 나고, `test/harness/test_scripts_are_runnable.py` 가 그것을 잡는다.
>
> ```python
> ROOT = Path(__file__).resolve().parents[2]
> if str(ROOT) not in sys.path:
>     sys.path.insert(0, str(ROOT))
> ```

---

## workers/ — Cloud Run Job 진입점

주기 실행되는 배치다. 이미지에 실리는 것과 아닌 것이 갈린다.

| 파일 | 하는 일 | 소비자 |
|---|---|---|
| `refresh_agent_observations.py` | 관측 투영 갱신 | 배포 이미지 · CI |
| `run_automation_scheduler.py` | 자동화 스케줄러 | 배포 이미지 · CI |
| `run_dossier_worker.py` | MON-03 조사 워커 | 배포 이미지 · CI |
| `run_grants_ingest.py` | 지원금 공고 인입 | 배포 이미지 · CI |
| `run_okf_ingest_worker.py` | OKF 인입(`pending` 잡) | 배포 이미지 · CI |
| `run_okf_purge_worker.py` | OKF 파기(`purge_pending` 잡) | 배포 이미지 · CI |
| `run_recurring_billing.py` | BIL-03 정기 청구 Job 진입점 | ⚠️ 이미지에 실리지만 실행 Job 이 없다(Scheduler 배포 전, `docs/release/plan66/recurring-billing-worker.md`). Job 설계는 PLAN_66 후속으로 둔다(2026-10-08 PLAN_70 결정 Q-MA-2) |
| `run_sandbox_task.py` | 샌드박스 러너. Cloud Run Job 안에서 신뢰할 수 없는 명령을 실행한다(PLAN_65 Phase 4) | 배포 이미지 · CI(`backend-deploy.yml`, `infra/terraform/modules/runtime/main.tf`) |
| `run_law_ingest.py` | 법령 코퍼스 인입 | ⚠️ **이미지에 없다** |
| `run_source_watch.py` | 소스 감시 배치 | ⚠️ 이미지에 실리지만 실행 Job 이 없다(`deploy/api/Dockerfile`, PLAN_70 D-21). Job 과 Scheduler 는 사용자 승인 뒤에 만든다. 감시가 한 번도 돌지 않으면 모든 소스가 '수집 멈춤'으로 판정된다 |

⚠️ `run_law_ingest.py` 는 `deploy/` 의 어떤 Dockerfile 에도 `COPY` 되지 않는다(2026-09-03 실측).
Cloud Run Job 을 만들어도 컨테이너 안에 실행 파일이 없다. 법령 적재를 출시 범위에 넣을지는
사용자 결정이 남아 있다(PLAN_70 D-21). 관련 배포 차단 항목은 `docs/operations/HANDOFF_20260819_GCP배포.md` 를 본다.

## db/ — 스키마 · 런타임 베이스라인

| 파일 | 하는 일 | 소비자 |
|---|---|---|
| `migrate_storeos.py` | state-plane 마이그레이션 적용 | 배포 이미지 · CI |
| `setup_storeos_checkpointer.py` | LangGraph 체크포인트 테이블 설치 | 배포 이미지 · CI |
| `bootstrap_storeos_runtime.py` | 없는 초기 런타임 베이스라인만 삽입 | 배포 이미지 · CI |
| `contract_runtime_executable_digest.py` | executable-digest DB 계약 활성화 | 배포 이미지 · CI |
| `migrate_kp.py` | 지식 플레인(kp) 마이그레이션 러너 | Terraform data 모듈(`infra/terraform/modules/data/main.tf`) |
| `migrate_supabase_to_cloudsql.py` | Supabase 데이터를 Cloud SQL 로 이전(PLAN_62 Phase 7) | 사람(레포 안 코드 호출처 없음) |

🔴 **마이그레이션은 `storeos`(pytest) 에만 자동 적용된다.** `storeos_dev`·`storeos_live`·
`storeos_qa` 는 아무도 해 주지 않으므로 손으로 돌린다. 체크포인터는 마이그레이션과
별개라 따로 설치해야 한다. 안 하면 `/tick` 이 500 이고 브리핑은 "자동 처리 중 0" 만
말한다. 절차는 AGENTS.md §D·§E 에 있다.

## seed/ — 시드

| 파일 | 대상 DB | 비고 |
|---|---|---|
| `seed_local_dev.py` | `storeos_dev`·`storeos_live`·`storeos_qa` | 로컬 개발 기본 시드 |
| `seed_franchise_demo.py` | `storeos_dev` | 시연 시드(3,000줄). 제품 서비스 경로로만 쓴다. 지도 후보의 브랜드 이름은 `DEMO_BRAND_NAME` 으로 바꾼다. 화면의 서비스 이름, 로고, 색은 바뀌지 않는다 |
| `seed_manager_demo.py` | `storeos_dev`·`storeos_live`·`storeos_qa` | PLAN68 M1 매니저 시연 행(mgr01 라우트, 마진 원천, 매니저 도구 정책). 옛 합성 서명 키 행은 PLAN_70 Phase 8 8.3 후속(migration 0291)이 키 표와 함께 지웠다. 기본 시드와 매장 활성화가 먼저다. ⚠️ 테넌트 정책에 매니저 도구 2개를 추가하므로, 그 DB에서는 일반 `run_local_dev_api.py` 대신 `run_manager_demo.py api`를 써야 다른 capability의 run 생성이 실패하지 않는다. 되돌리려면 `tenant_policies.allowed_tools`에서 `manager_margin_evidence`, `manager_margin_compute`를 지운다. mgr01 run 기록의 `model_name`은 허용 모델 정책 때문에 실 모델 이름으로 남으므로, 고정 모델 실행은 초안 요약의 '고정 모델 시연:' 접두어와 경고 로그로 구분한다 |
| `seed_qa_screens.py` | `storeos_qa` | 동적 라우트 ID. **API 를 탄다**(8300 에 dev API 필요) |
| `seed_qa_foreign_tenant.py` | `storeos_qa` | 교차테넌트 검사용 테넌트 B |
| `live_e2e_seed_grant.py` | `storeos_live` | 지원사업 매칭 상태 |
| `live_e2e_seed_campaign_opportunity.py` | `storeos_live` | 캠페인 기회 상태 |
| `_qa_guard.py` | — | 진입점 아님. QA 시드 둘이 공유하는 대상 DB 가드 |
| `_qa_operation_screens.py` | — | 진입점 아님. 현재 제품 API 로 QA 운영 화면을 만든다. `seed_qa_screens.py` 가 import 한다 |

🔒 `seed_franchise_demo.py` 는 raw `INSERT` 가 아니라 제품 서비스 메서드를 부른다.
`test/unit/test_demo_seed_uses_the_product_path.py` 가 AST 로 그것을 고정한다.

## e2e/ — 스위트 출발 상태 · 증거

| 파일 | 하는 일 |
|---|---|
| `reset_live_e2e.py` | `e2e:live` 출발 상태 생성(시작 시점, teardown 아님) |
| `reset_demo_runs.py` | 시연·리허설 출발 상태 되돌리기 · 실행 아티팩트 핀 갱신 |
| `live_e2e_probe.py` | 라이브 E2E 가 실 DB 에 남긴 것을 컬럼으로 되읽기 |
| `build_demo_backup.mjs` | 시연 캡처를 백업 PDF 한 장으로 |
| `hq02_distribution_probe.py`, `hq03_execution_probe.py`, `hq04_staff_b_probe.py`, `hq_authoring_probe.py`, `hq_revision_probe.py` | HQ 브라우저 검증 보조. 출발 상태 준비와 읽기 전용 증거 조회(소비자: `e2e/hq/*.spec.ts` 와 `e2e/hq/*-helper.ts`) |
| `manager_test_profile.py` | 격리 매니저 E2E 프로파일의 접속과 가드(소비자: `e2e/manager/fixtures/*.py`, `test/unit/test_manager_demo_guard.py`) |
| `manager_native_oracle.py` | native 매니저 브라우저 시험의 읽기 전용 oracle. 원천, run, 영수증, Case를 만들어 내지 않고 DB에 있는 것만 읽는다 |
| `process_document_revision_fixture.py` | 문서 개정 브라우저 시험의 로컬 공급자 대역(소비자: `e2e/hq/hq-document-revision.spec.ts`, `e2e/SSOT.md`) |

🔒 판정은 화면이 아니라 컬럼으로 한다. 화면의 "등록 완료" 와 `onboarding_state` 가
어긋나는 것이 바로 이 하네스가 잡으려는 결함이므로 둘을 각각 확인한다.

## checks/ — 롤아웃 게이트

| 파일 | 하는 일 | 소비자 |
|---|---|---|
| `check_readiness_manifest.py` | 매니페스트 행의 pytest 결과가 신선하지 않으면 실패 | CI |
| `smoke_model_providers.py` | 고정된 텍스트·임베딩 provider 가 응답하지 않으면 롤아웃 실패 | 배포 이미지 · CI |
| `smoke_okf_worker_assembly.py` | 인입 워커 이미지 **안에서** 조립이 서는지 | 배포 이미지 · CI |
| `smoke_langfuse_delivery.py` | self-host Langfuse 합성 trace 점검(PLAN_66 OBS-03/04) | 레포 안 코드 호출처 없음(시험 `test/unit/deploy/test_langfuse_delivery_smoke_contract.py`, 문서 언급) |
| `smoke_worker_route.py` | Cloud Run 내부 Job 에서 tick worker 의 readiness 와 route 확인 | 배포 이미지 · CI(`backend-deploy.yml`) |

## dev/ — 로컬 전용

| 파일 | 하는 일 |
|---|---|
| `run_local_dev_api.py` | 실 DB 데이터로 제품을 띄우는 개발 API. **인증을 우회한다** |
| `run_local_dev_worker.py` | 배포와 같은 worker 앱(`worker_main.app`)을 루프백 포트(`LOCAL_DEV_WORKER_PORT`, 기본 8081)에 띄운다. `/tick` 은 api 앱에 없으므로 라이브 e2e(`playwright.live.config.ts`)가 이 서버의 `/tick` 을 고정 토큰으로 부른다. 로컬 개발 DB 밖이면 기동을 거부한다 |
| `local_fake_toss.py` | 반복 청구 worker의 로컬 수동 실행용 토스 승인·조회 모의 서버. 루프백에만 열리고 `APP_ENV=prod`이면 시작하지 않는다. 토스의 실제 동작 증거가 아니다. 절차는 `docs/operations/RECURRING_BILLING_LOCAL_RUN.md` |
| `run_manager_demo.py` | 매니저 시연 실행기. `api`(매니저 환경 dev API), `tick`(고정 모델 tick). native 매니저 조건으로 `MANAGER_AGENT_ENABLED=1`을 켠다(PLAN_70 Phase 8에서 옛 단계 플래그는 지웠다) |
| `manager_plan70_demo.py` | 진입점 아님. native 매니저 시연의 합성 모델 Gateway(`Plan70DemoGateway`)와 새 loopback DB 지원. 기존 시연 DB는 건드리지 않는다 |
| `decision_live_check.py` | OpenAI Decisions API 라이브 확인(PLAN_71 dm1). 합성 문장 하나로 predicate, choice, score를 한 번씩 묻는다. `--dry-run`은 네트워크 없이 확인한다 |
| `langsmith_live_check.py` | LangSmith 라이브 확인(PLAN_71 C08). 합성 run을 운영과 같은 sink로 격리 project 하나에만 보내고 수신을 읽는다 |
| `manager_demo_gateway.py` | 진입점 아님. 고정 응답 모델 Gateway. 실 모델 증거가 아니다. 지운 옛 단계(해석, 계획, 재판단)의 출력 스키마에만 답하므로 native 시연에는 쓸 수 없다. 정리 여부는 사용자 결정으로 남아 있다 |

🔒 `run_local_dev_api.py` 는 배포 이미지에 실리지 않고 `APP_ENV=prod` 면 조립 시점에
죽는다. `test/unit/test_local_dev_api_guard.py` 가 그 셋을 고정한다 — 이 파일을 손볼 때
그 테스트를 먼저 읽는다. 매니저 시연 파일 3개의 같은 가드는 `test/unit/test_manager_demo_guard.py` 가 고정한다.
`local_fake_toss.py` 의 가드(이미지에 없음, prod 거부, 루프백 바인딩, `test_sk_` 키만 허용)는 `test/unit/test_local_fake_toss.py` 가 고정한다.
`run_local_dev_worker.py` 의 가드(이미지에 없음, prod 거부, 로컬 개발 DB 이름 집합, 고정 tick 토큰, 루프백 바인딩)는
`test/unit/test_local_dev_worker_guard.py` 가 고정하고, 라이브 하네스와의 토큰·포트 일치는
`test/unit/test_live_e2e_harness_contract.py` 가 고정한다.

## tools/ — 도구

| 파일 | 하는 일 | 소비자 |
|---|---|---|
| `generate_openapi_types.py` | FastAPI → 웹 TypeScript 계약 생성 | `pnpm api:generate` · `api:check` |
| `sign_lab01_approval.py` | 노무 독립 검수 뒤 Ed25519 분리 서명 생성 | 사람(검수자) |
| `todo_to_discord.py` | TODO 를 디스코드로 | CI |
| `read_subagent_report.py` | subagent 트랜스크립트에서 보고서 회수(`--writes`, `--write-content` 로 Write 내용까지). 정본은 이 파일이고 홈 사본은 복사본 | 개발 하네스 |

## ops/ — 운영 도구

배포, 비밀, 비용 회계처럼 운영자가 실행하거나 워크플로가 부르는 도구다.

`decision_shadow_report.py`는 `STOREOS_SERVICE_DSN`으로 run 없는 Decision 감사 기록을 읽습니다. `uv run --frozen --no-sync python -m scripts.ops.decision_shadow_report --tenant-id <테넌트 UUID> --days 7`로 실행하며 provider를 호출하지 않습니다. 일치율·확률 구간은 보여 주지만 운영 임계값을 대신 정하지 않습니다.

| 파일 | 하는 일 | 소비자 |
|---|---|---|
| `emergency_stop.py` | 한 회사의 승인된 미발송 발송을 막는 운영자 긴급 정지(`delegation_policy_revocations` 에 다음 epoch 행). 기본은 읽기 전용 점검이고 `--apply` 로만 쓴다 | 사람이 직접 실행(절차 `docs/operations/EMERGENCY_STOP_RUNBOOK.md`). 이미지에 싣지 않는다 |
| `emit_github_variables.py` | 배포 워크플로가 읽는 GitHub 변수를 Terraform 출력에서 파생 | `infra/terraform/envs/prod/outputs.tf` 와 `test/unit/deploy/` 시험 |
| `import_manual_sales_csv.py` | 기존 인증된 수동 매출 API 로 CSV 를 재생(POS 연동이 아니다) | 사람이 직접 실행(코드 호출처 없음, 시험 2개) |
| `manage_cost_evidence.py` | 승인된 원천 증거와 배분을 기록하고 불변 비용 보고서를 만든다 | 사람이 직접 실행하는 운영 CLI. 이미지에 실리지만 Job 이 없다 |
| `reconcile_model_budget.py` | 모델 예산 회계를 조회하거나 재시도한다(provider 호출 없음) | 사람이 직접 실행하는 운영 CLI. 이미지에 실리지만 Job 이 없다 |
| `propose_fix.py` | 결함 이슈 하나를 읽고 수정안을 작업 트리에 적는다. 커밋과 push 는 워크플로가 한다 | `.github/workflows/ops-remediation.yml` |
| `remediation_gate.py` | 이슈 하나를 읽어 자동 대응을 기동할지 판정 | `.github/workflows/ops-remediation.yml` |
| `provision_db_credentials.py` | Cloud SQL 역할 비밀번호를 발급하고 DSN 을 Secret Manager 에 저장 | Terraform data 모듈(`infra/terraform/modules/data`) |
| `put_secrets.py` | Secret Manager 에 값을 넣는다. 값은 화면과 로그에 남기지 않는다 | 사람(코드 호출처 없음) |
| `seed_structural_config.py` | 비밀이 아닌 구조적 설정값을 Secret Manager 에 넣는다 | 사람(코드 호출처 없음) |

⚠️ `manage_cost_evidence.py`, `reconcile_model_budget.py`, `run_recurring_billing.py` 는 `deploy/api/Dockerfile` 이 `COPY` 하지만 이 파일을 실행하는 Job 이 없다. 앞의 둘은 `docs/operations/BILLING_RECONCILIATION.md` 가 사람이 실행하는 CLI 로 적으므로 Job 이 없는 것이 설계에 맞다. `run_recurring_billing.py` 는 `docs/release/plan66/recurring-billing-worker.md` 가 별도 Cloud Run Job 의 주기 실행을 요구하는데 그 Job 이 레포에 없다. 2026-10-08 PLAN_70 결정(Q-MA-2)으로 상업화 범위는 유지하고, Scheduler Job 설계는 PLAN_66 후속으로 둔다. `Dockerfile` 은 executable digest 의 입력이므로 주석 한 줄도 고치지 않는다.

---

## 새 스크립트를 추가할 때

1. 용도에 맞는 폴더에 넣는다.
2. `src` 를 import 하면 위의 `parents[2]` preamble 을 붙인다.
3. 배포가 필요하면 `deploy/` 의 해당 Dockerfile 에 `COPY` 를 **직접 추가**한다 —
   `scripts/` 는 디렉터리 통째가 아니라 파일 단위로 복사된다.
4. 이 표에 한 줄 더한다.
