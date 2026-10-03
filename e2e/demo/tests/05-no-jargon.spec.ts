import { expect, test } from '@playwright/test';

import {
  DEMO_CASES,
  ROUTE_CONTENT_MARKER,
  ROUTES,
  SAFE_ROUTES,
  selectDemoStore,
} from '../harness';
import {
  INTERNAL_CODE,
  RAW_UUID,
  SNAKE_IDENTIFIER,
  registerJargonTest,
  registerUuidTest,
  visibleText,
} from '../jargon';
import { actionCell, rows } from '../../fixtures/table';

/**
 * **전 구간 — 내부 어휘가 사용자 표면으로 올라오지 않는다** (`10_UIUX_진단_개선계획` §2, 2026-09-15 삭제 · 커밋 `4a171237`).
 *
 * 🔒 **프로즈를 지키는 센서가 아니다.** 특정 문구가 *있는지* 가 아니라, **내부 식별자
 *    형태**가 화면에 노출되는지를 본다. 문구는 바뀌어도 되고 바뀌어야 한다 — 내부
 *    capability 코드가 보이는 것만 결함이다.
 *
 * ⚠️ 허용 예외는 목록으로 명시한다. 추적성의 증거로 **일부러 남긴 것**이 있고,
 *    그것을 구별하지 않으면 이 센서가 진짜 결함과 의도된 노출을 같은 것으로 만든다.
 */

/*
  🔒 **검사 본체는 `../jargon` 이 소유한다.** 여기서는 *어떤 라우트를 언제 보는지*만
     정한다 — 상태를 더럽히는 라우트(`SELF_CORRUPTING_ROUTES`)는 `14-…` 가 맨 뒤에서
     본다. 본체를 두 벌로 만들면 한쪽만 고쳐지고 둘 다 맞아 보인다.
*/
for (const [name, route] of SAFE_ROUTES) {
  registerJargonTest(name, route);
}

test('🔒 위 검사가 실제로 잡는지 (양성 대조)', () => {
  expect(INTERNAL_CODE.test('지원사업 매칭 MON-03')).toBe(true);
  expect(INTERNAL_CODE.test('마진 분석 · 확인 필요')).toBe(false);

  // 🔒 **실제로 화면에 떠 있던 두 값**으로 건다. 지어낸 값으로 걸면 진짜 유출 모양을
  //    비껴갈 수 있다 — 이 둘은 시연 캡처에서 눈으로 본 것이다.
  expect(SNAKE_IDENTIFIER.test('대상 agent_execute')).toBe(true);
  expect(SNAKE_IDENTIFIER.test('결정 권한 store_mgr')).toBe(true);
  expect(SNAKE_IDENTIFIER.test('매장 운영 · 매장 관리자 · 실행 승인')).toBe(false);

  // 🔴 이 두 줄이 없어서 `R3` 노출이 통과했다. **고치기 전 화면 문자열 그대로**를 넣는다 —
  //    지어낸 예시를 넣으면 정규식이 실제로 무엇을 만났는지 증명하지 못한다.
  expect(INTERNAL_CODE.test('재방문 쿠폰 발송 제안 수성점 R3')).toBe(true);
  expect(INTERNAL_CODE.test('재방문 쿠폰 발송 제안 수성점 외부에 나가는 작업')).toBe(false);

  // 🔒 나머지 두 축도 함께 고정한다 — 셋은 같은 종류의 내부 어휘다(TECH_SPEC §4.1).
  expect(INTERNAL_CODE.test('변경 불가 등급 T0')).toBe(true);
  expect(INTERNAL_CODE.test('자율성 L4 오토파일럿')).toBe(true);
});

test('브리핑에 영문 라벨이 남지 않았다', async ({ page }) => {
  await page.goto(ROUTES.today);
  // 같은 이유로 여기서도 먼저 렌더를 확인한다.
  await expect(page.getByText(ROUTE_CONTENT_MARKER.today).first()).toBeVisible();
  for (const jargon of ['Manager briefing', 'Live control plane', 'LIVE BFF', 'AGENT']) {
    await expect(page.getByText(jargon, { exact: false }), `영문 라벨: ${jargon}`).toHaveCount(0);
  }
});

/**
 * 🔴 **내부 식별자 원문** — 위 검사가 보는 것과 다른 종류다 (PLAN_56 Phase 8).
 *
 * 위 `INTERNAL_CODE` 는 capability 코드(`F02`·`R3`)만 본다. 그런데 시연 캡처를 열어 보니
 * 점검 현황의 `담당` 열이 **UUID 원문을 23줄** 찍고 있었다 — 그것은 그 패턴에 없다.
 *
 * 🥇 UUID 는 **어휘 목록이 필요 없다.** 형식이 곧 판정이라, 새 화면이 생겨도 자동으로
 *    검사된다(`[[sync-list-cannot-count-itself]]` 를 피한다).
 * 🔒 근거·추적성의 증거로 남는 참조(`delegation-policy:<uuid>:v3` 등)는 위 `ALLOWED` 가
 *    이미 걸러낸다 — 같은 필터를 쓴다.
 */
for (const [name, route] of SAFE_ROUTES) {
  registerUuidTest(name, route);
}

/**
 * 🔴 **`/cases/<id>` 는 `ROUTES` 에 넣을 수 없다** — id 가 실행마다 다르다. 그래서 위 두
 *    루프가 이 화면을 **한 번도 열지 않았다**. 리뷰는 여기서 `margin-snapshot:<UUID>` 를
 *    찾아냈는데, 그때 데모 스위트는 전부 초록이었다.
 *
 * ⚠️ **이 초록이 Z-01 을 증명하지는 않는다** (실측 2026-08-26). 마진 케이스로 지목한 뒤
 *    `refDisplay` 가 식별자를 접지 않도록 뮤테이션을 걸었는데 **초록이었다** — 시연
 *    테넌트의 그 케이스는 ref-only `확정 사실` 을 갖고 있지 않아 화면에 UUID 가 애초에
 *    없다. 리뷰가 본 화면은 로컬 개발 시드(`storeos_dev`)의 다른 케이스다.
 *    NO SIGNAL 은 *못 잡았다* 가 아니라 **그 조건이 없었다** 이다.
 *    관측 가능한 자리의 센서는 `web/lib/ref-display.test.ts` 다.
 *
 * 🔒 정적 목록에 못 넣는 화면은 **등재를 포기하는 대신 등재 방법을 바꾼다** — 도달해서
 *    같은 두 검사를 건다. 도달 경로는 `02-case-detail` 이 쓰는 것과 같다.
 */
test('케이스 상세에 내부 어휘·UUID 원문이 없다', async ({ page }) => {
  await page.goto(ROUTES.today);
  await selectDemoStore(page);
  await page.goto(ROUTES.today);
  /*
    🔴 **`.first()` 였다.** 그러면 시연 3건 중 어느 것이든 열리고, `확정 사실` 절이 없는
       케이스에 걸리면 검사가 **조용히 공허**해진다 — 첫 판이 정확히 그렇게 통과했다.
       리뷰 Z-01 이 본 것은 마진 케이스이고 그 절의 ref 는 마진 계산 경로가 만든다.
    🔒 `02-case-detail` 과 같은 키(매장 + 제목)로 지목한다.
  */
  const target = rows(page.getByRole('region', { name: '내 결정이 필요한 일' }))
    .filter({ hasText: DEMO_CASES[0].store })
    .filter({ hasText: DEMO_CASES[0].title });
  await actionCell(target).getByRole('link').click();
  await page.waitForURL(/\/cases\/[0-9a-f-]{36}$/);

  // 🔒 부재를 묻기 **전에** 본문이 실재함을 세운다 — 빈 화면에는 은어도 UUID 도 없다.
  // 🔒 **의도한 케이스가 맞는지 먼저 센다.** 아무 케이스나 열려도 통과하면 위 지목이
  //    무의미해진다.
  await expect(page.locator('.case-hero .case-hero-title')).toHaveText(DEMO_CASES[0].title);
  await expect(page.getByRole('heading', { name: '목표와 현재 판단' })).toBeVisible();

  const text = await visibleText(page);
  for (const [pattern, what] of [
    [INTERNAL_CODE, '내부 코드'],
    [SNAKE_IDENTIFIER, '영문 식별자'],
  ] as const) {
    const hit = text.match(pattern);
    expect(hit?.[0] ?? null, `케이스 상세에 ${what} 노출: ${hit?.[0]}`).toBeNull();
  }

  // 🔒 패턴은 `../jargon` 이 소유한다 — 사본을 두면 한쪽만 고쳐지고 둘 다 맞아 보인다.
  const uuids = text.match(RAW_UUID);
  expect(
    uuids ? Array.from(new Set(uuids)) : [],
    '케이스 상세에 내부 식별자가 그대로 보인다',
  ).toEqual([]);
});
