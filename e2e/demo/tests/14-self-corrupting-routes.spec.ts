import { expect, test } from '@playwright/test';

import { ROUTES, SAFE_ROUTES, SELF_CORRUPTING_ROUTES } from '../harness';
import { registerJargonTest, registerUuidTest } from '../jargon';

/**
 * **여는 것만으로 상태를 바꾸는 라우트 — 맨 뒤에서 본다** (실측 2026-08-30 `e2e:demo`).
 *
 * ## 🔴 무엇이 있었나
 *
 * `4836764`(2026-08-27)가 `campaigns` 를 `ROUTES` 에 등재하면서 `05-no-jargon` 의 전수
 * 루프가 `/store/campaigns` 를 열게 됐다. 그 화면은 열리는 즉시 제품이
 * `캠페인 기회 검토 필요` 케이스를 만든다(설계다 — 추천은 검토 대상이니까). 브리핑은
 * `_cap_nonurgent` 로 결정 카드를 3개로 자르므로 **시드한 것이 밀려난다.**
 *
 * 결과: 테스트 **#52**(`05` › campaigns)가 만든 케이스 2건이 테스트 **#80**(`06` 기한
 * 지남)을 빨갛게 만들었다. 실패 문구는 *"기한이 지난 항목이 없다 — 시드를 다시 돌려라"*
 * 라 **시드 결함처럼** 읽혔지만, 시드는 옳았고 스위트가 자기 앞을 지운 것이다.
 *
 * 🥇 `06` 의 주석이 이 일을 **미리 적어 뒀다** — *"`05-no-jargon` 이 캠페인 라우트를
 *    등재하면 … 같은 함정이 그쪽으로 옮겨간다. 되살릴 때는 스위트 시작 시점의 상태
 *    리셋을 함께 만들어야 한다."* 등재는 됐고 짝은 만들어지지 않았다. 그리고
 *    `e2e:demo` 는 CI 에 없어 사흘 동안 아무도 몰랐다
 *    ([[redesign-goes-stale-in-three-suites]]).
 *
 * ## 🔒 처방 — 라우트를 빼지 않고 **순서를 정한다**
 *
 * 검사는 그대로 다 돈다. 다만 상태에 기대는 spec(`00`~`13`)이 끝난 **뒤**에 본다.
 * 파일명의 숫자가 상태 설계다(`e2e:live` 와 같은 규칙).
 *
 * ⚠️ 여기서 만들어진 케이스는 **다음 실행의 출발 상태를 더럽힌다.** 그것은
 *    `reset` 프로젝트가 스위트 **시작 시점**에 치운다 — 뒤처리가 아니라 앞처리여야
 *    다음 실행의 초록이 운에 대한 진술이 되지 않는다.
 */

for (const name of SELF_CORRUPTING_ROUTES) {
  registerJargonTest(name, ROUTES[name]);
  registerUuidTest(name, ROUTES[name]);
}

test('🔒 목록이 실제와 어긋나지 않는다 — 등재만 하고 검사를 잃지 않는다', () => {
  /*
    🔴 **이 단언이 없으면 목록이 조용히 무력해진다.** 누가 `SELF_CORRUPTING_ROUTES` 를
       비우면 위 루프가 0건이 되고, 이 파일은 **초록인 채로 아무것도 검사하지 않는다** —
       그리고 `05` 는 그 라우트를 다시 돌기 시작해 같은 함정이 되살아난다.
    🔒 그래서 세 가지를 함께 고정한다: 목록이 비어 있지 않을 것 · 이름이 실재하는
       라우트일 것 · `SAFE_ROUTES` 와 합치면 `ROUTES` 전체가 될 것(=검사에서 빠진
       라우트가 하나도 없을 것).
  */
  expect(SELF_CORRUPTING_ROUTES.length, '목록이 비었다 — 위 루프가 아무것도 검사하지 않는다').toBeGreaterThan(0);

  for (const name of SELF_CORRUPTING_ROUTES) {
    expect(ROUTES[name], `${name} 는 ROUTES 에 없다 — 목록이 낡았다`).toBeTruthy();
  }

  const covered = [...SAFE_ROUTES.map(([name]) => name), ...SELF_CORRUPTING_ROUTES].sort();
  expect(covered, '전수 검사에서 빠진 라우트가 있다').toEqual(Object.keys(ROUTES).sort());
});
