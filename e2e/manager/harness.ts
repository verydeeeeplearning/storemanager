import { spawnSync } from 'node:child_process';
import { managerTestChildEnv, managerTestDsn } from './dsn';

/**
 * PLAN68 M1 매니저 접수 E2E 하네스 — 브라우저 → BFF → FastAPI → 실 Postgres, 모델만 고정 응답.
 *
 * 🔒 **이 스위트의 초록은 배선의 증거이지 모델 품질의 증거가 아니다.** tick 은
 *    `scripts/dev/run_manager_demo.py tick` 을 하위 프로세스로 실행하고, 그 프로세스는
 *    `ManagerDemoGateway`(고정 응답)를 쓴다. 화면의 업무 요약 앞에 '고정 모델 시연:' 이 붙는
 *    것으로 그 사실이 드러난다.
 *
 * 🔒 **DB 는 전용 합성 DB(`storeos_dev_plan68_e2e`)다.** 시드(`seed_manager_demo.py`)는 멱등이고 대화·초안·
 *    결정 행을 지우지 않으므로 실행마다 행이 쌓인다. 그래서 단언은 이번 실행의 `RUN_TAG` 가
 *    든 메시지만 대상으로 한다. 기존 live 스위트(`storeos_live`)와 섞지 않는다.
 */

export const MANAGER_WEB_PORT = Number(process.env.STOREOS_MANAGER_E2E_WEB_PORT ?? 3120);
export const MANAGER_API_PORT = Number(process.env.STOREOS_MANAGER_E2E_API_PORT ?? 8120);
/** 실제 입력 화면의 한국 영업일과 seed·고정 모델이 같은 날짜를 사용한다. */
export const MANAGER_DEMO_BUSINESS_DATE = process.env.STOREOS_MANAGER_DEMO_BUSINESS_DATE?.trim()
  || new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Seoul' }).format(new Date());

/** 실제 dev DB와 분리한다. core PG pytest의 storeos_k05도 사용하지 않는다. */
export const MANAGER_APP_DSN = managerTestDsn(process.env.STOREOS_MANAGER_E2E_APP_DSN
  ?? 'postgresql://app:app@127.0.0.1:55468/storeos_dev_plan68_e2e');
export const MANAGER_ADMIN_DSN = managerTestDsn(process.env.STOREOS_MANAGER_E2E_ADMIN_DSN
  ?? 'postgresql://postgres:postgres@127.0.0.1:55468/storeos_dev_plan68_e2e');

/** 🔴 `127.0.0.1` 이 아니라 `localhost` 다. 이유는 `e2e/live/harness.ts` 의 `LIVE_BASE_URL`. */
export const MANAGER_BASE_URL = `http://localhost:${MANAGER_WEB_PORT}`;

/** `scripts/dev/run_local_dev_api.DEV_ACTOR_ID`·`DEV_STORE_ID` 와 같은 값. */
export const DEV_ACTOR_ID = '00000000-0000-4000-8000-0000000000a1';
export const DEV_STORE_ID = '22222222-2222-4222-8222-222222222222';

export const RUN_TAG = `${Date.now().toString(36)}${Math.floor(Math.random() * 1e4)}`;

/** 고정 Gateway 가 화면 요약 앞에 붙이는 표시(`manager_demo_gateway.DEMO_SUMMARY_PREFIX`). */
export const FIXED_MODEL_PREFIX = '고정 모델 시연:';

function uv(args: string[], env: Record<string, string>): string {
  const result = spawnSync(
    process.platform === 'win32' ? 'uv.exe' : 'uv',
    ['run', '--frozen', '--no-sync', 'python', ...args],
    {
      encoding: 'utf8',
      shell: false,
      windowsHide: true,
      env: { ...managerTestChildEnv({ ...process.env, ...env }, MANAGER_APP_DSN, MANAGER_ADMIN_DSN),
        PYTHONUTF8: '1', STOREOS_MANAGER_DEMO_BUSINESS_DATE: MANAGER_DEMO_BUSINESS_DATE },
      timeout: 120_000,
    },
  );
  if (result.error || result.status !== 0) {
    throw new Error(
      `${args[0]} 실패 (status=${result.status}): ${result.stderr ?? result.error?.message ?? ''}`,
    );
  }
  return result.stdout;
}

/** 시연 행(라우트·마진 원천·도구 정책)을 넣는다. 멱등이다. */
export function seedManagerDemo(): void {
  uv(['scripts/seed/seed_manager_demo.py', MANAGER_ADMIN_DSN], {});
}

/** U05 합성 authority는 이름이 고정된 별도 E2E DB에서만 다룬다. */
export function workControlFixture(command: string, runId?: string): string {
  return uv(['e2e/manager/fixtures/work_controls.py', command, MANAGER_ADMIN_DSN,
    ...(runId ? [runId] : [])], {});
}

/** Q03 oracle는 읽기 전용이며 준비 권한은 합성 E2E DB에만 넣는다. */
export function marginReobserveFixture(command: 'prepare' | 'probe', args: string[] = []): string {
  return uv(['e2e/manager/fixtures/margin_reobserve.py', command, MANAGER_ADMIN_DSN, ...args], {});
}

/**
 * 한 프로세스에서 매니저 메시지 tick 을 여러 번 실행한다. mgr01 이 아닌 실행 대상 run 이 있으면
 * 실행기가 거부하고, 그 거부는 여기서 예외가 된다. 조용히 건너뛰면 '초안이 안 나온다' 로만 보인다.
 *
 * 🔴 **tick 마다 프로세스를 새로 띄우면 진행하지 않는다**(2026-10-04 실측). 처리 receipt 의
 *    lease owner 는 프로세스마다 다르다(`build_manager_message_runtime` 의 owner). 따라서 새
 *    프로세스는 앞 프로세스가 잡은 메시지를 lease 가 끝날 때까지(기본 120초) `waiting` 으로
 *    건너뛰고, 이어받을 때마다 attempts 를 1 소모한다. 그래서 한 프로세스 안에서 반복하고,
 *    중단된 실행이 남긴 lease 가 빨리 풀리도록 이 스위트의 tick 만 lease 를 짧게 둔다.
 * 🔴 **짧은 lease 는 실행 시간보다 길어야 한다**(2026-10-10 실측). lease 가 10초일 때 스위트의
 *    첫 메시지 run 이 10.03초 걸려 `message processing claim is stale` 로 실패했다. 같은 실행의
 *    다른 메시지 run 은 5.6~5.8초였다. 따라서 첫 run 의 실측 시간의 약 3배인 30초로 둔다.
 */
export function runManagerTicks(count = 6): string {
  return uv(['scripts/dev/run_manager_demo.py', 'tick', '--loop', '0.5', '--count', String(count)], {
    DATABASE_URL: MANAGER_APP_DSN,
    MANAGER_MESSAGE_LEASE_SECONDS: '30',
  });
}

/**
 * 접수된 반복 책임을 읽기 전용으로 확인한다(PLAN70 7.1~7.3). 책임·회차·약속은 만들지 않는다.
 * 책임은 점주의 접수 -> 접수 트랜잭션의 인수 훅 -> tick 의 due pass 가 만든다.
 */
export function responsibilityFixture(originCaseId: string): string {
  return uv(['e2e/manager/fixtures/responsibilities.py', 'probe', MANAGER_ADMIN_DSN, originCaseId], {});
}

/**
 * 직원 연락 시험(PLAN70 7.4·7.5, 결정 7). `seed` 는 접수 전부터 있는 근무 사실(직원·결원)만 넣고,
 * `clock` 은 DB 시계 함수 하나만 고정·복원하며, `probe` 는 읽기 전용이다. 접수·Case·run·준비본·
 * 승인·발송은 만들지 않는다.
 */
export function staffContactFixture(command: 'seed' | 'clock' | 'probe', ...args: string[]): string {
  return uv(['e2e/manager/fixtures/staff_contact.py', command, MANAGER_ADMIN_DSN,
    ...(command === 'seed' ? [MANAGER_APP_DSN] : []), ...args], {});
}
