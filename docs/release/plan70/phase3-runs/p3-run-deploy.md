# PLAN_70 Phase 3 배포 설정 묶음 결과

작성 시작: 2026-10-08. 항목을 마칠 때마다 이 파일을 갱신합니다.
커밋 문구의 마지막 줄은 공통 지침의 'Claude Opus 5.5' 대신 시스템이 지정한 `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`를 썼습니다(실제로 일한 모델이기 때문입니다).

## D-56 로컬 worker 진입점 신설

- 커밋: `1b75af12` (`fix(plan70): D-56 ...`), 경로 10개.
- 재확인: D-25의 시드 쪽 수정(`92c82fdf`, 프로세스 안 `build_tick_runtime`)은 이미 들어와 있었고, 남은 호출은 `e2e/live/tests/08-schedule-and-payroll.spec.ts:215` 하나였습니다.

### RED

- `test/unit/deploy/test_tick_moved_to_worker.py`의 `_KNOWN_STALE_TICK_CALLERS`에서 08 스펙 등재를 먼저 지우고 실행했습니다. 실패 출력 핵심 줄:
  `AssertionError: api 표면으로 /tick 을 겨누는 호출이 있다(404): e2e/live/tests/08-schedule-and-payroll.spec.ts:[215]`
- 새 진입점의 가드 시험 `test/unit/test_local_dev_worker_guard.py`는 스크립트가 없어서 `FileNotFoundError: ...scripts\dev\run_local_dev_worker.py`로 17건 중 16건이 실패했습니다(이미지 COPY 목록 시험 1건만 초록).

### 수정한 위치

- `scripts/dev/run_local_dev_worker.py`(신규): 배포와 같은 `worker_main.app`을 `127.0.0.1:LOCAL_DEV_WORKER_PORT`(기본 8081)에 띄웁니다. `run_local_dev_api.py`의 구조(상수 토큰, `LocalDev...` 예외, `main()`)를 따릅니다. 가드는 다섯 겹입니다.
  1. 배포 이미지 COPY 목록에 없습니다.
  2. `APP_ENV=prod`(별칭 포함)면 환경을 바꾸기 전에 거부합니다.
  3. 상태 DB 이름이 `LOCAL_DEV_DATABASES`(정확한 이름 집합)에 없으면 거부합니다. worker의 tick은 api와 달리 모든 테넌트의 실행 대기 run을 claim하기 때문입니다.
  4. `TICK_AUTH_MODE=shared_secret`, `TICK_SHARED_SECRET=e2e-mock-tick-token`으로 덮어씁니다. 셸에 남은 `google_oidc`나 다른 시크릿이 이기지 못합니다.
  5. 바인딩 주소 `127.0.0.1`은 코드 상수입니다.
  artifact manifest는 api와 같은 `enable_local_run_producer`로 채웁니다. `worker_main`은 import 시점에 모듈 수준 `app`을 조립하므로 환경을 먼저 채우고 import합니다(시험이 이 순서 함정을 하위 프로세스로 고정합니다).
- `/tick` 인증과 시험 표면 규칙: 인증은 기존 `make_internal_authorizer`의 shared_secret 경로를 그대로 쓰고 새 인증 코드를 만들지 않았습니다. `/api/test/*`(운영에서 비활성)는 건드리지 않았으며 새 스크립트는 이미지에 실리지 않고 prod를 거부하므로 충돌이 없습니다.
- `e2e/live/harness.ts`: `LIVE_WORKER_PORT`(기본 8101, `STOREOS_LIVE_WORKER_PORT`), `LIVE_TICK_TOKEN` 추가.
- `playwright.live.config.ts`: worker 서버를 `webServer`에 추가(`reuseExistingServer: false`, 상태 DB만 전달, 서비스 DSN은 전달하지 않음). 준비 확인은 `/healthz`.
- `e2e/live/tests/08-schedule-and-payroll.spec.ts` `runTick`: worker 포트와 Bearer 토큰으로 호출합니다. tick의 성패는 묻지 않되 응답이 200 또는 500인지 확인합니다(401, 404, 503이면 tick이 돌지 않은 것이므로 그 자리에서 실패).
- `test/unit/deploy/test_tick_moved_to_worker.py`: `_KNOWN_STALE_TICK_CALLERS`를 빈 표로 비웠습니다(메커니즘은 유지).
- `test/unit/test_live_e2e_harness_contract.py`: 시험 2건 추가(하네스 토큰과 스크립트 상수 일치, 설정의 worker 서버와 스펙 포트 일치).
- `e2e/.env.example`(`STOREOS_LIVE_WORKER_PORT`, `test_e2e_env_keys_have_a_template`가 요구), `scripts/README.md`, `docs/agents/e2e-control.md` 갱신.

### 실행한 명령과 결과

- `pytest test_local_dev_worker_guard test_live_e2e_harness_contract test_tick_moved_to_worker test_e2e_env_keys_have_a_template test_scripts_are_runnable`: 110 passed.
- 이웃 시험 7개 파일(`test_local_dev_api_guard`, `test_manager_demo_guard`, `test_manager_e2e_harness_contract`, `test_demo_env_contract`, `test_demo_seed_failure_is_loud`, `test_agent_run_producer_wiring`, `test_e2e_suite_registry`): 100 passed.
- 변이 3건(하네스 토큰 변경, 설정의 worker 포트 변수 변경, 스펙을 api 포트로 되돌림)이 각각 해당 센서를 실패시켰고 원복 후 초록으로 돌아왔습니다(원복은 `cmp`로 확인).
- `ruff check`, `ruff format --check`, `pnpm run typecheck:e2e` 통과. 새 파일 2개의 `mypy` 통과.
- 스크립트를 가짜 DB 주소(`127.0.0.1:1/storeos_live`)로 직접 띄워 `/healthz` 200, 토큰 없음 401, 틀린 토큰 401을 확인했습니다. 고정 토큰 호출은 인증을 통과해 tick을 시작했고 DB가 없어 응답이 지연됐습니다(시험은 드레인 상태로 만들어 503으로 인증 통과만 확인).
- 전체 `mypy`는 `src/infrastructure/agents/work_engine.py:468`의 `Outbox.enqueue` 4건(다른 담당의 D-55 진행 중 변경)으로 실패합니다. 이 항목과 무관합니다.

### 후속 수정 (조정자 요청, D-51 센서)

- 커밋: `680065db`. `test/unit/test_local_dev_worker_guard.py`의 `subprocess.run(..., text=True)`에 `encoding="utf-8"`이 없어서 D-51 센서 `test/harness/test_text_io_names_its_encoding.py::test_the_subprocess_register_matches_the_measurement`가 실패했습니다(측정에 이 파일 1건이 더 잡힘). 센서의 등재 사전에 올리지 않고 호출에 `encoding="utf-8"`을 지정했습니다. 자식 환경에 이미 `PYTHONUTF8=1`을 주고 있어 부모와 자식 인코딩이 일치합니다.
- 실행: `pytest test/harness/test_text_io_names_its_encoding.py test/unit/test_local_dev_worker_guard.py` 20 passed, `ruff check`와 `ruff format --check` 통과.
- 이후 새로 쓰는 시험(D-38)도 `read_text`와 `subprocess`에 인코딩을 이름으로 적습니다.

### 실행하지 않은 것과 남은 문제

- 라이브 e2e(Playwright)와 PG 시험은 실행하지 않았습니다. PG 재실행 필요: 없음(이 항목은 PG를 쓰지 않습니다). 라이브 e2e 재실행 필요: `pnpm run e2e:live`의 08 스펙(tick 호출과 검토함 단언).
- 부작용: `...live`를 펼치는 설정(`playwright.hq*.config.ts`, `playwright.data-return.config.ts`)도 worker 서버를 함께 띄웁니다. `/tick`을 부르지 않는 스위트에서는 대기만 합니다. 기동 실패가 그 스위트를 막을 수 있으므로 첫 실행 때 확인이 필요합니다.
- `scripts/dev/run_manager_demo.py:57,271`의 '일반 dev API의 /tick' 문구는 낡았습니다(triage의 '마' 분류, 이 묶음 범위 밖). 이제 `run_local_dev_worker.py`를 안내하도록 고칠 수 있습니다.

### 계획서에 반영할 내용

- D-56 완료: 로컬 worker 진입점 `scripts/dev/run_local_dev_worker.py`(포트 8081, 라이브는 8101), 고정 tick 토큰, 라이브 e2e 08 스펙의 `runTick` 수정, 센서(`_KNOWN_STALE_TICK_CALLERS` 빈 표 + 하네스 계약 시험 2건 + 가드 시험 17건).
- 라이브 e2e 실행 증거는 아직 없음(사람이 `pnpm run e2e:live`를 돌려야 합니다).

## D-21a run_source_watch.py 포장

- 커밋: `5aeb2f7e` (`fix(plan70): D-21a ...`), 경로 3개.
- 재확인: HEAD의 `deploy/api/Dockerfile`에 `run_source_watch.py` COPY가 없었습니다(scripts COPY 14줄). `scripts/README.md`의 `run_recurring_billing.py` 행은 다른 담당이 이미 현재 사실로 고쳐 두었습니다.

### RED

- `test/unit/deploy/test_recurring_worker_packaging.py`에 `test_source_watch_worker_is_shipped_with_the_backend`를 먼저 더하고 실행했습니다. 실패 출력 핵심 줄:
  `AssertionError: assert WindowsPath('.../scripts/workers/run_source_watch.py') in {WindowsPath('.../scripts/checks/smoke_model_providers.py'), ...}` (1 failed, 2 passed).

### 수정한 위치

- `deploy/api/Dockerfile:27` 뒤(`run_sandbox_task.py` COPY 다음)에 `COPY scripts/workers/run_source_watch.py /app/scripts/workers/run_source_watch.py`와 설명 주석 2줄 추가.
- `scripts/README.md`의 `run_source_watch.py` 행과 경고 문단: '이미지에 없다'를 '이미지에 실리지만 실행 Job이 없다'로 고치고, 경고 문단은 `run_law_ingest.py`만 이미지에 없다는 내용으로 바꿨습니다. 법령 적재 COPY와 `.env.example`의 `LAW_INGEST_*` 문서화, Job과 Scheduler 정의는 하지 않았습니다(사용자 결정 대기).
- 시험: 위 새 시험 1건.

### digest 점검

- 이 Dockerfile은 실행 digest 번들 파일입니다(`src/infrastructure/runtime/executable_digest.py`의 `EXECUTABLE_BUNDLE_FILES`). 줄을 더해 배포가 계산하는 digest 값이 바뀝니다.
- 레포에 커밋된 digest 고정값은 찾지 못했습니다(`git grep`으로 `executable_digest` 근처의 64자리 16진수를 찾았고 합성 값 `ddd...`와 plan68 evidence JSON의 파일 해시만 나왔습니다). evidence JSON 중 `recurring-review-20261006/qualification.json:845`가 `deploy/api/Dockerfile`의 과거 해시를 갖고 있으나 어떤 시험도 이 파일들을 현재 트리와 비교하지 않습니다(`git grep`으로 확인). 따라서 멈추지 않고 진행했습니다.
- 로컬 dev DB의 `model_versions`에 시드된 digest는 소스가 바뀌면 어긋납니다. 로컬 리셋(`refresh_runtime_routes`)이 다시 맞춥니다(메모리 'executable_digest 핀이 로컬을 깨뜨린다').

### 실행한 명령과 결과

- `pytest test/unit/deploy` 전체 + `git grep -l executable_digest -- test`의 비PG 25개 파일 + `test_executable_digest` + `test_env_key_parity` + `test_deploy_surface` + `test_deploy_paths_exist`: COPY 전 기준선 819 passed, 5 skipped, 1 failed(새 RED 시험). COPY 후 820 passed, 5 skipped. 5 skipped는 전후 동일합니다.
- `test_local_dev_api_guard`, `test_local_dev_worker_guard`, `test_manager_demo_guard`: 75 passed.
- `ruff check`, `ruff format --check` 통과.

### PG 재실행 필요 / 계획서에 반영할 내용 / 남은 문제

- PG 재실행 필요: 없음. digest를 쓰는 PG 시험 파일(`test_run_queue_pg.py` 등)은 소스 트리에서 digest를 계산하므로 이 Dockerfile 변경 뒤에도 같은 계산을 쓰며, 고정값 비교가 없습니다. PG 묶음 담당이 이미 돌리는 중이면 영향이 없습니다.
- 계획서: D-21 중 '레포 안 1번(소스 감시 COPY)과 4·5번의 소스 감시 부분'은 완료. 법령 적재 COPY, `.env.example`의 `LAW_INGEST_*`, Job과 Scheduler 정의, 시크릿 `LAW_OC`는 사용자 결정 뒤로 남음.
- 남은 문제: 소스 감시를 실행할 Cloud Run Job과 Scheduler가 없어서 `/tick`의 '수집 멈춤' 판정은 배포 후에도 계속됩니다(`REMAINING_WORK_20260906.md` ext-pub-1).

## D-38 NEXT_PUBLIC_* 빌드 인자 센서

- 커밋: `3cc14ae6` (`fix(plan70): D-38 ...`), 경로 4개.
- 재확인: 웹이 `process.env.NEXT_PUBLIC_*`로 읽는 키는 5개(`SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `TOSS_CLIENT_KEY`, `OAUTH_PROVIDERS`, `MOCK_BILLING`)입니다. 배포 경로(Dockerfile ARG, 워크플로 `--build-arg`)에 없는 것은 `OAUTH_PROVIDERS`와 `MOCK_BILLING`이고, 후자는 부재가 올바른 운영 동작입니다.

### RED

- `test/unit/deploy/test_web_public_env_reaches_the_build.py`(신규)를 먼저 써서 실행했습니다. 실패 출력 핵심 줄:
  `NEXT_PUBLIC_OAUTH_PROVIDERS: 빠진 곳 = Dockerfile ARG, Dockerfile 빈 값 중단(test -n), 워크플로 env, 워크플로 필수 이름 목록, 워크플로 --build-arg` (1 failed, 8 passed). 나머지 8건은 탐침과 변이 대조라 처음부터 초록이어야 하는 시험입니다.

### 수정한 위치

- `deploy/web/Dockerfile`: `ARG NEXT_PUBLIC_OAUTH_PROVIDERS`, `ENV`, 빈 값이면 빌드 중단(`RUN test -n`), 로컬 빌드 예시(토스 키 누락도 함께 채움).
- `.github/workflows/web-deploy.yml`: `env:` 항목, 검증 단계의 필수 이름 목록, 값 모양 검사(`kakao`, `google`, `apple` 중 하나 이상, 대소문자와 공백 무시; 앱의 `startableProviders`와 같은 규칙), `docker build --build-arg`.
- `scripts/ops/emit_github_variables.py`: `UNDERIVABLE`에 `NEXT_PUBLIC_OAUTH_PROVIDERS`와 사유(20자 이상) 등재. 안 하면 `test_github_variable_coverage`가 실패합니다.
- 센서 구성: 웹이 읽는 키마다 다섯 배선 지점(Dockerfile ARG, Dockerfile `test -n` 중단, 워크플로 env, 필수 이름 목록, `--build-arg`)에 모두 있어야 합니다. 예외 `NOT_BAKED_ON_PURPOSE`는 `NEXT_PUBLIC_MOCK_BILLING` 하나이며 사유가 있고, 이 키가 배포 경로에 들어오면 실패합니다. 가짜 키 대조, 진짜 키의 배선 한 곳씩을 지우는 변이 대조 5건, 검증 단계 bash를 실제로 돌려 값 모양을 확인하는 8건(`kakao`, 대소문자, 공백, `naver`와 혼합은 통과; `naver`만, 모르는 이름, 쉼표만, 빈 값은 거부)을 둡니다.

### 실행한 명령과 결과

- `pytest test/unit/deploy` 전체 + `test_text_io_names_its_encoding` + `test_web_env_key_parity` + `test_deploy_paths_exist` + `test_deploy_surface`: 464 passed.
- 변이: 워크플로의 provider 허용 목록에 `naver`를 넣으면 'naver만' 시험이 실패하고 원복(`cmp` 확인) 후 초록입니다.
- `ruff check`, `ruff format --check`, 새 시험과 `emit_github_variables.py`의 `mypy` 통과.
- 실행하지 않은 것: `docker build`, 배포, GitHub 변수 등록, PG 시험.

### PG 재실행 필요 / 계획서에 반영할 내용 / 남은 문제

- PG 재실행 필요: 없음.
- 계획서: D-38의 레포 안 변경 1~4번 완료(Dockerfile, 워크플로, `UNDERIVABLE`, 새 센서). 5번(`REMAINING_WORK_20260906.md` web-wire-4 상태 갱신)은 공용 문서라 하지 않았습니다. D-40의 연동 문장대로 사람이 정할 GitHub 변수가 15개에서 16개가 됩니다.
- 남은 문제: 카카오 콘솔 설정과 GitHub `production` 변수 등록은 사람 몫이며 순서가 있습니다(아래). web-wire-2(`OAuthButtons.tsx` 재작성)가 이 키의 사용 방식을 바꾸면 ARG 배선은 유지되지만 값 규칙은 다시 봐야 합니다.

## 사람에게 보고할 내용

1. **이 변경을 합친 뒤에는 GitHub `production` 환경 변수 `NEXT_PUBLIC_OAUTH_PROVIDERS`를 등록하기 전까지 web 배포가 첫 검증에서 멈춥니다. 변수는 카카오 콘솔 설정이 끝난 뒤 등록해야 합니다.** 순서는 (a) Supabase 인증 콘솔에서 카카오 provider를 켜고 카카오 개발자 콘솔에 콜백 주소를 등록, (b) 그 뒤 `NEXT_PUBLIC_OAUTH_PROVIDERS=kakao`를 `production` 환경 변수로 등록, (c) web 배포를 실행하고 `/login`에 버튼이 보이는지 눈으로 확인입니다. 먼저 등록하면 버튼은 보이는데 눌렀을 때 실패합니다. 값에는 `kakao`, `google`, `apple` 중 하나 이상이 있어야 하고(`naver`만 적으면 검증 단계가 거부), 쉼표로 구분합니다.
2. **D-21a 후속**: 소스 감시 배치는 이제 api 이미지에 실리지만 실행할 Cloud Run Job과 Scheduler가 없습니다. 소스 감시가 돌지 않으면 운영에서 모든 소스가 '수집 멈춤'으로 판정됩니다. 법령 적재(`run_law_ingest.py`)를 출시 범위에 넣을지 결정해 주시면 COPY와 `.env.example`의 `LAW_INGEST_*` 문서화를 같은 커밋으로 합니다. Job과 Scheduler 정의, `LAW_OC` 시크릿 등록은 승인 뒤에 합니다.
3. **D-56 후속**: 라이브 e2e(`pnpm run e2e:live`)를 한 번 돌려 08 스펙의 tick 호출과 검토함 단언을 확인해 주세요. 이번에는 실행하지 않았습니다. 새 worker 서버는 `...live`를 펼치는 다른 설정(hq, data-return)도 함께 띄웁니다.
4. `deploy/api/Dockerfile`을 고쳐 실행 digest가 바뀝니다(레포에 고정값 없음). 로컬 dev DB의 라우트 digest는 리셋 스크립트가 다시 맞춥니다.
5. 커밋 문구의 공동 작성자 줄은 공통 지침의 Opus 5.5 대신 시스템이 지정한 Sonnet 5.5를 썼습니다.

## 커밋 목록

- `1b75af12` D-56, `680065db` D-56 후속(D-51 센서 인코딩), `5aeb2f7e` D-21a, `3cc14ae6` D-38.
