> 2026-10-29 정리: 종료 고객과 폐쇄 환경의 식별정보를 제거했습니다. 아래 내용은 작성 당시의 기록입니다.

# PLAN68 시험 환경 인벤토리

작성일 2026-10-04. 근거는 `docs/plans/PLAN_68C_agent_manager_verification.md` §4(P68-Q01)다. 이 문서는 PLAN68 검증에 쓰는 시험 환경을 층별로 정리하고, PLAN_68C §4 작업 4의 L1 preflight 항목을 각 환경이 실제로 확인하는지 적는다. 이 문서의 서술은 저장소의 설정 파일, 하네스 코드, 실행 기록을 읽어 확인한 사실이며, 이 문서를 작성하면서 PG·브라우저 시험은 실행하지 않았다. 따라서 '현재 상태' 열의 통과 기록은 각 행에 적은 기존 기록을 인용한 것이고, 작성 시점의 재실행 결과가 아니다.

층의 정의는 `docs/release/plan68/acceptance-matrix.json`의 `evidence_layer`와 같다. 먼저 L0은 DB 없이 실행하는 단위·계약 시험이다. 다음으로 L1은 로컬 실 PostgreSQL과 로컬 웹·API를 쓰는 시험이다. 마지막으로 L2는 목표 배포 환경, L3은 현장(실제 매장·실제 기기)이다. 대조표의 `evidence_layer`는 `test/harness/test_plan68_verification_inventory.py`가 이 어휘와 근거 조건을 검사한다.

## 1. 환경 표

| 이름 | 층 | 실행 명령 | 필요한 서비스와 DB | 준비 확인 항목 | 현재 상태 |
|---|---|---|---|---|---|
| L0 pytest | L0 | `uv run --frozen --no-sync pytest <파일>` (전체는 `pnpm run verify:sensors` = `uv run pytest test`) | 없음. PG fixture를 쓰는 시험은 PG가 없으면 skip한다 | `STOREOS_REQUIRE_PG`를 설정하지 않는다. 설정하면 PG 부재가 skip이 아니라 실패가 된다 | 상시 실행. 2026-10-04 이 작업에서 harness 2개 파일만 실행했다(보고서 참조) |
| L1 PG pytest | L1 | 위와 같은 명령에 아래 환경 변수를 지정한다. 한 번에 1개 pytest 프로세스만 실행한다 | Docker 컨테이너 `storeos-plan68-db-20261003`, `127.0.0.1:55468`, postgres 16.15. 작업별 비공개 DB: `storeos_plan68_intake`, `storeos_u04`, `storeos_k05`, `storeos_m1fix`. 같은 서버의 `storeos_dev`는 기록상 시연과 manager E2E에 쓰였다. 따라서 `storeos_dev`를 pytest DSN으로 지정하면 `pg_migrated`가 schema를 지우고 시연 시드도 함께 사라진다 | `STOREOS_TEST_ADMIN_DSN`, `STOREOS_TEST_APP_DSN`, `STOREOS_TEST_SANDBOX_CONTROL_DSN`을 같은 DB로 지정하고 `STOREOS_REQUIRE_PG=1`을 설정한다. `test/conftest.py`의 `pg_migrated`가 세션마다 advisory lock을 잡은 뒤 `DROP SCHEMA public CASCADE`, 전체 migration, contracts SQL을 다시 적용한다 | `storeos_plan68_intake`의 통과 기록은 `implementation-status.json`과 `evidence/*.xml`에 있다. `storeos_u04`는 `m1-text-demo-execution-plan-20261004.md` 100행, `storeos_k05`는 `implementation-status.json`에 사용 기록이 있다. `storeos_m1fix`는 저장소 문서에서 사용 기록을 찾지 못했으며 존재 여부는 미확인이다 |
| 웹 vitest | L0 | `cd web; pnpm vitest run <파일>` (전체는 `pnpm --dir web test:unit`) | 없음. `web/vitest.config.ts`가 `.test.ts`는 node, `.test.tsx`는 jsdom 프로젝트로 실행한다 | 없음. 네트워크·DB를 쓰지 않는다 | 상시 실행 대상(`pnpm run verify:web`). 이 작업에서는 실행하지 않았다 |
| Playwright manager suite | L1 | `pnpm run e2e:manager` (= `playwright test --config=playwright.manager.config.ts`) | 웹 3120, API 8120(`STOREOS_MANAGER_E2E_WEB_PORT`, `STOREOS_MANAGER_E2E_API_PORT`로 변경 가능). DB 기본값은 `e2e/manager/harness.ts`의 `postgresql://app:app@127.0.0.1:5433/storeos_dev`(app)와 `postgresql://postgres:postgres@127.0.0.1:5433/storeos_dev`(admin)이며, 다른 서버는 `STOREOS_MANAGER_E2E_APP_DSN`, `STOREOS_MANAGER_E2E_ADMIN_DSN`으로 지정한다. 모델은 고정 응답 `ManagerDemoGateway`다 | `storeos_dev`가 마이그레이션되고 `seed_local_dev.py`, `seed_franchise_demo.py`가 실행된 상태여야 한다. `seed` 프로젝트가 `seed_manager_demo.py`를 실행하고 `/api/test/session`으로 점주 세션을 만든다. 실행 중인 `pnpm dev`를 먼저 중지해야 한다 | 2026-10-04 55468 서버의 `storeos_dev`에서 시드 1개와 흐름 5개 통과 기록이 `m1-text-demo-execution-plan-20261004.md` 103행에 있다. 기계가 읽는 결과 파일은 확인하지 못했다. CI에서는 실행하지 않는다 |
| 기존 live E2E | L1 | `pnpm run e2e:live` (= `playwright test --config=playwright.live.config.ts`) | 웹 3100, API 8100. DB `postgresql://postgres:postgres@127.0.0.1:5433/storeos_live`(`STOREOS_LIVE_ADMIN_DSN`, `STOREOS_LIVE_APP_DSN`로 변경 가능) | 리셋 setup이 `scripts/e2e/reset_live_e2e.py`로 테넌트 단위 정리를 하고, `scripts/e2e/live_e2e_probe.py`로 DB를 되읽는다. 매니저 허가 플래그를 켜지 않으므로 PLAN68 매니저 흐름은 이 스위트로 검증할 수 없다 | PLAN68 요구사항에 연결된 live 시험은 아직 없다. 이 작업에서는 실행하지 않았다 |
| L2 GCP | L2 | 미정 | 목표 배포 환경. 인계 문서는 `docs/operations/GCP_ENVIRONMENT_STATUS.md`다 | 미정 | 보류. PLAN68 기능의 목표 환경 배포와 시험 기록은 없다 |
| 실기 모바일 | L3 | 미정(PLAN_68C §5 'M1 모바일 텍스트 smoke' 절차) | 실제 iOS Safari, Android Chrome 기기 | 기기 종류, OS·브라우저, IME, 화면 녹화 또는 절차 기록, 접수 ID, 별도 DB 되읽기를 남겨야 한다 | 미검증. desktop Playwright의 좁은 화면 결과로 대체하지 않는다 |

## 2. L1 preflight 항목별 확인 현황

PLAN_68C §4 작업 4는 L1 시험 전에 6가지(DB 대상, schema·checkpointer, role, 현재 서버 소유, fixture sentinel, 시험 endpoint gate)를 확인하고, 실패하면 제품 흐름을 시작하지 않도록 요구한다. 아래 표는 각 L1 환경의 기존 코드가 그 항목을 자동으로 확인하는지 적는다. '확인하지 않음'은 코드에 해당 검사가 없다는 뜻이고, '미확인'은 이 문서 작성에서 검사 여부나 값을 확정하지 못했다는 뜻이다. 따라서 '확인하지 않음'인 항목은 실행자가 수동으로 확인해야 한다.

| 항목 | L1 PG pytest (`test/conftest.py`) | Playwright manager suite | 기존 live E2E |
|---|---|---|---|
| DB 대상 | 확인하지 않음. `conftest.py`는 DSN의 host·dbname을 검사하지 않고, 기본값은 `127.0.0.1:5433/storeos`다. 따라서 환경 변수를 빠뜨리면 5433의 공유 DB를 초기화한다. `evidence/qa-baseline-local-pg-preparation.md`도 같은 한계를 기록했다 | 부분 확인. `seed_manager_demo.py`와 `run_manager_demo.py`는 DB 이름이 `LOCAL_DEV_DATABASES`(`storeos_dev`, `storeos_live`, `storeos_qa`)에 없으면 실행하지 않는다. 반면 host·port는 확인하지 않는다. `test/unit/test_manager_e2e_harness_contract.py`가 기본 DSN이 로컬 dev DB인지 정적으로 확인한다 | 부분 확인. `reset_live_e2e.py`가 허용 DB 외에는 리셋을 거부하고, `test/unit/test_live_e2e_harness_contract.py`가 그 거부와 데모 DB 분리를 정적으로 확인한다 |
| schema·checkpointer | schema는 확인한다. `pg_migrated`가 세션마다 schema를 다시 만들고 migration과 contracts SQL을 적용하므로 schema 버전은 작업 트리와 같다. checkpointer 표는 migration에 없고 시험이 `setup()`으로 만들며, `clean_db`가 존재할 때만 비운다. 세션 시작 시 checkpointer 존재는 확인하지 않는다 | 확인하지 않음. `storeos_dev`의 migration 적용 여부와 checkpointer 설치 여부를 시험 전에 검사하는 코드가 없다. 미적용이면 tick 단계에서 실패할 수 있다. 현재 `storeos_dev`의 schema 버전은 미확인이다 | 확인하지 않음. `storeos_live`의 migration·checkpointer 상태를 시험 전에 검사하는 코드는 찾지 못했다 |
| role | 부분 확인. `app_conn_factory`는 `STOREOS_TEST_APP_DSN`의 role을 그대로 쓰고 NOBYPASSRLS 속성을 fixture에서 검사하지 않는다. 반면 매니저 대화 repository는 BYPASSRLS 연결을 거부하며 `test_repository_rejects_bypassrls_connection_even_for_the_correct_private_owner`가 그 동작을 확인한다 | 확인하지 않음. API 서버는 `MANAGER_APP_DSN`을 `DATABASE_URL`로 받지만 role 속성은 시험 전에 검사하지 않는다 | 확인하지 않음 |
| 현재 서버 소유 | 부분 확인. advisory lock(`_DB_SESSION_LOCK`)이 같은 DB를 쓰는 pytest 세션 2개의 동시 실행을 실패로 만든다. 반면 55468 컨테이너가 PLAN68 전용인지(label, container ID)는 확인하지 않는다 | 부분 확인. `reuseExistingServer: false`와 전용 포트로 기존 dev 서버 재사용을 막는다. 반면 DB 서버 소유와 다른 작업의 동시 실행은 확인하지 않는다 | 부분 확인. 매니저 suite와 같은 방식으로 웹·API 서버 재사용을 막는다 |
| fixture sentinel | 해당 없음. pytest는 웹 fixture 모드를 쓰지 않는다 | 부분 확인. `agent-intake.spec.ts`의 시험 2개가 검토 카드에 '고정 모델 시연:' 접두사가 있는지 단언한다. 이 문자열은 `web/`에 없고 서버 tick 결과에서만 오므로, 그 2개 시험은 화면이 실 백엔드 결과를 보여 준다는 간접 확인이 된다. 반면 `agent-conversation.spec.ts`의 시험 3개와 seed 단계에는 live suite의 `NEVER_REAL` 같은 fixture 전용 sentinel 단언이 없다 | 확인한다. `e2e/live/harness.ts`의 `NEVER_REAL`('연남점')이 화면에 보이면 fixture가 켜진 것으로 보고, `00-harness.spec.ts`가 실 백엔드를 보는지 확인한다 |
| 시험 endpoint gate | 해당 없음 | 확인한다. `web/app/api/test/session/route.ts`가 `NODE_ENV=production`이거나 `E2E_MOCK`이 '1'이 아니면 404를 반환하고 `E2E_TEST_SECRET`을 요구한다. 운영 차단은 `run_manager_demo.py`의 `refuse_in_production`과 `test/unit/test_manager_demo_guard.py`가 함께 확인한다 | 확인한다. 같은 `/api/test/session` 경로를 쓰므로 같은 gate가 적용된다 |

## 3. 남은 확인 항목

먼저 L1 PG pytest의 DB 대상 확인이 가장 큰 공백이다. 그 이유는 환경 변수 3개 중 하나라도 빠지면 기본값 5433의 다른 DB에 `DROP SCHEMA`를 실행하고, 그 실패가 무관한 시험에서 나타나기 때문이다. 따라서 PLAN_68C §4 작업 4의 preflight를 코드로 구현하려면, `pg_migrated`가 schema를 지우기 전에 host·port·dbname 허용 목록과 role 속성을 확인해야 한다. 이 변경은 `test/conftest.py` 수정이므로 이번 작업 범위에 포함하지 않았다.

다음으로 Playwright manager suite는 `storeos_dev`의 schema와 checkpointer 상태를 시험 전에 확인하지 않는다. 또한 이 suite의 실행 결과는 서술 기록만 있고 JUnit 같은 결과 파일이 없으므로, 대조표의 `latest_run_id`에 연결할 수 없다. 마지막으로 `execution-log.jsonl`에는 `run_id` 필드가 없으므로, 앞으로 실행 기록을 남길 때 `run_id`와 대상 요구사항 ID를 함께 적어야 대조표가 그 기록을 참조할 수 있다.
