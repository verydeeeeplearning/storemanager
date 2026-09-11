import { spawnSync } from 'node:child_process';

import { expect, test as reset } from '@playwright/test';

import { LIVE_ADMIN_DSN, LIVE_STORE_PREFIX } from '../harness';

/**
 * 이 실행의 출발 상태를 만든다 (PLAN_53 Phase 7).
 *
 * 🔒 **teardown 이 아니라 setup 이다.** 뒤에서 치우면 크래시한 실행은 치우지 않고, 다음
 *    실행은 남은 쓰레기 위에서 시작한다. 그러면 스위트는 자기가 만든 매장과 지난번이 남긴
 *    매장을 구별하지 못하고, 초록은 상태가 아니라 **운**에 대한 진술이 된다.
 *
 * 🔒 **접두사는 여기(TS)가 소유하고 Python 에 넘긴다.** 양쪽에 박아 두면 한쪽만 바뀌었을 때
 *    스크립트가 *아무것도 못 찾고 조용히 성공* 한다 — 지울 게 없는 것과 못 찾는 것이 같은
 *    모양이기 때문이다. 넘겨받는 쪽은 빈 값·짧은 값·와일드카드를 거부한다.
 */

reset('실 DB 를 이 실행의 출발 상태로 되돌린다', async () => {
  const result = spawnSync(
    process.platform === 'win32' ? 'uv.exe' : 'uv',
    ['run', 'python', 'scripts/e2e/reset_live_e2e.py', LIVE_STORE_PREFIX, LIVE_ADMIN_DSN],
    { encoding: 'utf8', shell: false, windowsHide: true },
  );

  const detail = `${result.stdout ?? ''}${result.stderr ?? ''}`.trim();

  // 🔒 실행 자체가 안 된 경우(uv 없음 등)를 "0건 삭제" 와 구별한다. 둘을 뭉치면
  //    리셋이 한 번도 돌지 않은 채 스위트가 계속 초록일 수 있다.
  expect(
    result.error ?? null,
    `리셋 스크립트를 실행하지 못했다 — uv 가 PATH 에 있는지 확인하라.\n${detail}`,
  ).toBeNull();
  expect(result.status, `리셋 스크립트가 실패했다:\n${detail}`).toBe(0);

  // 스크립트는 성공 시 삭제 건수를 찍는다. 이 줄이 없으면 우리가 기대한 스크립트가 아니다.
  expect(detail, `리셋 결과를 확인하지 못했다:\n${detail}`).toContain('라이브 E2E 리셋');
  // eslint-disable-next-line no-console -- 실행 로그에 남겨야 무엇이 지워졌는지 추적된다.
  console.log(detail);
});
