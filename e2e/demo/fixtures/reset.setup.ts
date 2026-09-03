import { spawnSync } from 'node:child_process';

import { expect, test as reset } from '@playwright/test';

import { DEMO_ADMIN_DSN } from '../harness';

/**
 * 이 실행의 **출발 상태**를 만든다 (PLAN_56 Phase 4).
 *
 * ## 🔴 스위트가 자기 발등을 찍고 있었다
 *
 * 시연 스위트를 **두 번째로 돌리면** 브리핑 2건이 빨개졌다(실측 2026-08-25). 제품 표면을
 * 열면 로컬 run 생산자가 `graph_runs` 를 만들고, 스위트가 끝날 때 Playwright 가 API 를
 * 죽이면 **진행 중이던 run 이 `created` 로 영원히 남는다**. 그 한 줄이 다음 실행의
 * 브리핑에서 `자동 처리 중 1` 이 되고 초록 띠가 `3곳` → `4곳` 으로 바뀐다.
 *
 * 첫 실행이 초록인 것은 **빈 DB 에 대한 진술**이었다 —
 * `[[ambient-state-makes-local-green-lie]]` 의 두 번째 얼굴이다.
 *
 * ## 🔒 teardown 이 아니라 setup 이다
 *
 * 크래시한 실행은 뒤처리를 하지 않는다. 뒤에서 치우면 다음 실행의 초록이 상태가 아니라
 * **운**에 대한 진술이 된다 (`e2e/live/fixtures/reset.setup.ts` 와 같은 이유).
 *
 * ## 🔒 DSN 은 여기(TS)가 소유하고 Python 에 넘긴다
 *
 * 양쪽에 박아 두면 한쪽만 바뀌었을 때 스크립트가 **엉뚱한 DB 에서 0건을 닫고 조용히
 * 성공**한다 — 지울 게 없는 것과 못 찾는 것이 같은 모양이기 때문이다.
 */

reset('시연 DB 를 이 실행의 출발 상태로 되돌린다', async () => {
  const result = spawnSync('uv', ['run', 'python', 'scripts/e2e/reset_demo_runs.py'], {
    encoding: 'utf8',
    shell: process.platform === 'win32',
    env: { ...process.env, STOREOS_SERVICE_DSN: DEMO_ADMIN_DSN },
  });

  const detail = `${result.stdout ?? ''}${result.stderr ?? ''}`.trim();

  // 🔒 실행 자체가 안 된 경우(uv 없음 등)를 "0건" 과 구별한다. 둘을 뭉치면 리셋이 한 번도
  //    돌지 않은 채 스위트가 계속 초록일 수 있다.
  expect(
    result.error ?? null,
    `리셋 스크립트를 실행하지 못했다 — uv 가 PATH 에 있는지 확인하라.\n${detail}`,
  ).toBeNull();
  expect(result.status, `리셋 스크립트가 실패했다:\n${detail}`).toBe(0);
  expect(detail, `리셋 결과를 확인하지 못했다:\n${detail}`).toContain('시연 E2E 리셋');
  // eslint-disable-next-line no-console -- 실행 로그에 남겨야 무엇이 닫혔는지 추적된다.
  console.log(detail);
});
