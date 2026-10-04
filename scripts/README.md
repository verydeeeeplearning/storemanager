# scripts/ 색인

용도별 7개 폴더다. 아래 표의 **소비자** 열이 "누가 이 파일을 부르는가"이고, 이것이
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

## workers/ — Cloud Run Job 진입점 (8)

주기 실행되는 배치다. 이미지에 실리는 것과 아닌 것이 갈린다.

| 파일 | 하는 일 | 소비자 |
|---|---|---|
| `refresh_agent_observations.py` | 관측 투영 갱신 | 배포 이미지 · CI |
| `run_automation_scheduler.py` | 자동화 스케줄러 | 배포 이미지 · CI |
| `run_dossier_worker.py` | MON-03 조사 워커 | 배포 이미지 · CI |
| `run_grants_ingest.py` | 지원금 공고 인입 | 배포 이미지 · CI |
| `run_okf_ingest_worker.py` | OKF 인입(`pending` 잡) | 배포 이미지 · CI |
| `run_okf_purge_worker.py` | OKF 파기(`purge_pending` 잡) | 배포 이미지 · CI |
| `run_law_ingest.py` | 법령 코퍼스 인입 | ⚠️ **이미지에 없다** |
| `run_source_watch.py` | 소스 감시 배치 | ⚠️ **이미지에 없다** |

⚠️ 마지막 둘은 `deploy/` 의 어떤 Dockerfile 에도 `COPY` 되지 않는다(2026-09-03 실측).
Cloud Run Job 을 만들어도 컨테이너 안에 실행 파일이 없다. 관련 배포 차단 항목은
`docs/operations/HANDOFF_20260819_GCP배포.md` 를 본다.

## db/ — 스키마 · 런타임 베이스라인 (4)

| 파일 | 하는 일 | 소비자 |
|---|---|---|
| `migrate_storeos.py` | state-plane 마이그레이션 적용 | 배포 이미지 · CI |
| `setup_storeos_checkpointer.py` | LangGraph 체크포인트 테이블 설치 | 배포 이미지 · CI |
| `bootstrap_storeos_runtime.py` | 없는 초기 런타임 베이스라인만 삽입 | 배포 이미지 · CI |
| `contract_runtime_executable_digest.py` | executable-digest DB 계약 활성화 | 배포 이미지 · CI |

🔴 **마이그레이션은 `storeos`(pytest) 에만 자동 적용된다.** `storeos_dev`·`storeos_live`·
`storeos_qa` 는 아무도 해 주지 않으므로 손으로 돌린다. 체크포인터는 마이그레이션과
별개라 따로 설치해야 한다. 안 하면 `/tick` 이 500 이고 브리핑은 "자동 처리 중 0" 만
말한다. 절차는 AGENTS.md §D·§E 에 있다.

## seed/ — 시드 (7+1)

| 파일 | 대상 DB | 비고 |
|---|---|---|
| `seed_local_dev.py` | `storeos_dev`·`storeos_live`·`storeos_qa` | 로컬 개발 기본 시드 |
| `seed_franchise_demo.py` | `storeos_dev` | 시연 시드(3,000줄). 제품 서비스 경로로만 쓴다. 지도 후보의 브랜드 이름은 `DEMO_BRAND_NAME` 으로 바꾼다. 화면의 서비스 이름, 로고, 색은 바뀌지 않는다 |
| `seed_manager_demo.py` | `storeos_dev`·`storeos_live`·`storeos_qa` | PLAN68 M1 매니저 시연 행(mgr01 라우트, 합성 서명 키, 마진 원천, 매니저 도구 정책). 기본 시드와 매장 활성화가 먼저다. ⚠️ 테넌트 정책에 매니저 도구 2개를 추가하므로, 그 DB에서는 일반 `run_local_dev_api.py` 대신 `run_manager_demo.py api`를 써야 다른 capability의 run 생성이 실패하지 않는다. 되돌리려면 `tenant_policies.allowed_tools`에서 `manager_margin_evidence`, `manager_margin_compute`를 지운다. mgr01 run 기록의 `model_name`은 허용 모델 정책 때문에 실 모델 이름으로 남으므로, 고정 모델 실행은 초안 요약의 '고정 모델 시연:' 접두어와 경고 로그로 구분한다 |
| `seed_qa_screens.py` | `storeos_qa` | 동적 라우트 ID. **API 를 탄다**(8300 에 dev API 필요) |
| `seed_qa_foreign_tenant.py` | `storeos_qa` | 교차테넌트 검사용 테넌트 B |
| `live_e2e_seed_grant.py` | `storeos_live` | 지원사업 매칭 상태 |
| `live_e2e_seed_campaign_opportunity.py` | `storeos_live` | 캠페인 기회 상태 |
| `_qa_guard.py` | — | 진입점 아님. QA 시드 둘이 공유하는 대상 DB 가드 |

🔒 `seed_franchise_demo.py` 는 raw `INSERT` 가 아니라 제품 서비스 메서드를 부른다.
`test/unit/test_demo_seed_uses_the_product_path.py` 가 AST 로 그것을 고정한다.

## e2e/ — 스위트 출발 상태 · 증거 (5)

| 파일 | 하는 일 |
|---|---|
| `reset_live_e2e.py` | `e2e:live` 출발 상태 생성(시작 시점, teardown 아님) |
| `reset_demo_runs.py` | 시연·리허설 출발 상태 되돌리기 · 실행 아티팩트 핀 갱신 |
| `live_e2e_probe.py` | 라이브 E2E 가 실 DB 에 남긴 것을 컬럼으로 되읽기 |
| `qa_collect_artifacts.py` | QA 스위트가 테스트마다 남긴 관측 파일 수집 |
| `build_demo_backup.mjs` | 시연 캡처를 백업 PDF 한 장으로 |

🔒 판정은 화면이 아니라 컬럼으로 한다. 화면의 "등록 완료" 와 `onboarding_state` 가
어긋나는 것이 바로 이 하네스가 잡으려는 결함이므로 둘을 각각 확인한다.

## checks/ — 롤아웃 게이트 (3)

| 파일 | 하는 일 | 소비자 |
|---|---|---|
| `check_readiness_manifest.py` | 매니페스트 행의 pytest 결과가 신선하지 않으면 실패 | CI |
| `smoke_model_providers.py` | 고정된 텍스트·임베딩 provider 가 응답하지 않으면 롤아웃 실패 | 배포 이미지 · CI |
| `smoke_okf_worker_assembly.py` | 인입 워커 이미지 **안에서** 조립이 서는지 | 배포 이미지 · CI |

## dev/ — 로컬 전용 (4)

| 파일 | 하는 일 |
|---|---|
| `run_local_dev_api.py` | 실 DB 데이터로 제품을 띄우는 개발 API. **인증을 우회한다** |
| `capture_surface.mjs` | 화면 한 장을 그림으로 남긴다(사람 눈 검사용, 손으로 부른다) |
| `run_manager_demo.py` | PLAN68 M1 시연 실행기. `api`(매니저 환경 dev API), `tick`(고정 모델 tick) |
| `manager_demo_gateway.py` | 진입점 아님. 고정 응답 모델 Gateway. 실 모델 증거가 아니다 |

🔒 `run_local_dev_api.py` 는 배포 이미지에 실리지 않고 `APP_ENV=prod` 면 조립 시점에
죽는다. `test/unit/test_local_dev_api_guard.py` 가 그 셋을 고정한다 — 이 파일을 손볼 때
그 테스트를 먼저 읽는다. 매니저 시연 파일 3개의 같은 가드는 `test/unit/test_manager_demo_guard.py` 가 고정한다.

## tools/ — 도구 (4)

| 파일 | 하는 일 | 소비자 |
|---|---|---|
| `generate_openapi_types.py` | FastAPI → 웹 TypeScript 계약 생성 | `pnpm api:generate` · `api:check` |
| `sign_lab01_approval.py` | 노무 독립 검수 뒤 Ed25519 분리 서명 생성 | 사람(검수자) |
| `todo_to_discord.py` | TODO 를 디스코드로 | CI |
| `read_subagent_report.py` | subagent 트랜스크립트에서 보고서 회수 | 개발 하네스 |

---

## 새 스크립트를 추가할 때

1. 용도에 맞는 폴더에 넣는다.
2. `src` 를 import 하면 위의 `parents[2]` preamble 을 붙인다.
3. 배포가 필요하면 `deploy/` 의 해당 Dockerfile 에 `COPY` 를 **직접 추가**한다 —
   `scripts/` 는 디렉터리 통째가 아니라 파일 단위로 복사된다.
4. 이 표에 한 줄 더한다.
