import { expect, test, type Page } from '@playwright/test';

import { INVITEE_ACCESS_TOKEN } from '../harness';

/**
 * B등급 화면 전수 — 실 백엔드로 **열리는가** (PLAN_60 P6.6 · 진단 R4).
 *
 * ## 🔴 무엇이 B등급인가
 *
 * 진단 03 이 화면 47장을 셋으로 갈랐다: **A**(실 PG 완주 실증) 20 · **B**(실 백엔드
 * 경로로 fetch 하지만 live 커버리지 없음) 24 · **D**(상류 호출 없음) 3.
 *
 * ⚠️ B 는 *"안 된다"* 가 아니라 **"모른다"** 다. 그리고 이 레포는 그 모름이 어떤 얼굴을
 * 하는지 이미 봤다 — `/today` 가 296번 500 을 내는 동안 스위트는 **40 passed** 였다
 * ([[graceful-degradation-hides-a-500]]). 화면이 잘 저하되면 실패가 정상 문구를 입는다.
 *
 * ## 🔒 그래서 두 가지를 **함께** 본다
 *
 * 1. **경로가 실제로 해석됐다** — `<title>` 이 그 화면의 것이다. 404·에러 바운더리면 다르다.
 * 2. **데이터 경로가 저하되지 않았다** — 그 화면 **자신의** 실패 문구가 0건이다.
 *
 * 🔴 둘 중 하나만 보면 각각 다른 거짓 초록이 난다. 제목만 보면 상류가 죽어도 통과하고
 *    (셸은 그려진다), 실패 문구만 보면 **404 페이지**도 통과한다(거기엔 그 문구가 없다).
 *
 * ⚠️ **빈 상태는 실패가 아니다.** *"아직 없습니다"* 는 실 백엔드가 정상적으로 0행을 준
 *    것이다. 여기서 세는 것은 *"못 불러왔다"* 뿐이다.
 *
 * ## 🔒 직원 화면은 **직원 세션**으로 연다
 *
 * 점주가 `/work` 를 열면 403 이 설명으로 그려진다(`06-registration-history`). 그 갈래로
 * 훑으면 *"열린다"* 는 초록이 나오지만 **실 데이터 경로는 한 번도 안 탄다.**
 *
 * 🔴 그래서 이 파일은 `05-invitation-completion` 이 만든 직원에 의존한다 — 파일명의
 *    숫자가 그 순서를 강제한다(`workers: 1` 직렬). 단독 실행하면 직원이 없어 빨개진다.
 */

type Screen = {
  /** 열 경로. */
  readonly path: string;
  /** 이 화면의 `<title>` — 경로가 실제로 해석됐는지의 증거. */
  readonly title: RegExp;
  /**
   * 이 화면 **자신의** 저하 문구. 뜨면 상류가 실패한 것이다.
   *
   * 🔒 화면마다 문구가 다르므로 공용 목록으로 접지 않는다 — 접으면 어느 화면이 무엇으로
   *    실패했는지 못 읽고, 더 나쁘게는 문구가 바뀐 화면이 **조용히 검사 대상에서 빠진다**.
   */
  readonly absent: readonly string[];
};

/** 어느 화면에서도 뜨면 안 되는 것 — Next 의 전역 에러 바운더리. */
const GLOBAL_FAILURE = '일시적인 오류입니다.';

const OWNER_SCREENS: readonly Screen[] = [
  { path: '/notifications', title: /알림함/, absent: ['알림을 불러오지 못했습니다.'] },
  { path: '/consent-terms', title: /약관 동의/, absent: [] },
  {
    path: '/onboarding/dday',
    title: /체험 기간 종료/,
    absent: ['현재 상태를 불러오지 못했습니다. 잠시 후 다시 확인해 주세요.'],
  },
  { path: '/ops', title: /운영/, absent: ['운영 자료를 불러오지 못했습니다.'] },
  { path: '/ops/attendance', title: /근태 정정/, absent: [] },
  { path: '/settings', title: /설정/, absent: [] },
  { path: '/settings/account', title: /계정/, absent: [] },
  {
    path: '/settings/billing',
    title: /결제 · 구독/,
    absent: ['결제 상태를 확인하지 못했습니다.'],
  },
  { path: '/settings/consents', title: /동의 관리/, absent: [] },
  { path: '/settings/notifications', title: /알림 설정/, absent: [] },
  { path: '/settings/policy', title: /자동 처리 권한/, absent: [] },
  { path: '/settings/stores', title: /업장 관리/, absent: ['매장 상태를 확인하지 못했습니다.'] },
  { path: '/store', title: /매장/, absent: [] },
  // 🔒 2026-10-07 (PLAN_70 Phase 2 GS): 여기 있던 '사건 현황을 불러오지 못했습니다…' 문구는 삭제한 구 표면
  //    (`IncidentOwnerSurface`, 키 incidents)의 것이었다. 이 화면은 범용 `FeatureScreenShell` 이라
  //    상류가 실패하면 `DeepSurfaceState` 가 `GLOBAL_FAILURE` 문구를 그리고, 그 문구는 모든 화면에서
  //    아래 `openAndAssert` 가 이미 0건을 단언한다. 같은 셸의 `/store/inquiries` 도 `absent: []` 다.
  { path: '/store/incidents', title: /사고 현황/, absent: [] },
  { path: '/store/inquiries', title: /고객 문의/, absent: [] },
  { path: '/support', title: /고객지원/, absent: [] },
];

const STAFF_SCREENS: readonly Screen[] = [
  { path: '/work', title: /오늘 근무/, absent: ['지금 근무 상태를 읽지 못해'] },
  { path: '/work/account', title: /내 계정/, absent: [] },
  { path: '/work/attendance', title: /근태 이력/, absent: [] },
  { path: '/work/incident', title: /사고 접수/, absent: [] },
  { path: '/work/support', title: /문의하기/, absent: [] },
];

async function openAndAssert(page: Page, screen: Screen): Promise<void> {
  const response = await page.goto(screen.path);
  expect(response?.status(), `${screen.path} 가 ${response?.status()} 를 줬다`).toBeLessThan(400);

  await expect(page, `${screen.path} 의 제목이 다르다 — 경로가 해석되지 않았다`).toHaveTitle(
    screen.title,
    { timeout: 20_000 },
  );

  for (const phrase of [...screen.absent, GLOBAL_FAILURE]) {
    await expect(
      page.getByText(phrase),
      `${screen.path} 가 저하 상태다 — 상류가 실패했다: "${phrase}"`,
    ).toHaveCount(0);
  }
}

test.describe('점주 표면', () => {
  for (const screen of OWNER_SCREENS) {
    test(`${screen.path} 가 실 백엔드로 그려진다`, async ({ page }) => {
      await openAndAssert(page, screen);
    });
  }
});

test('루트가 로그인으로 되돌리지 않는다', async ({ page }) => {
  // 🔴 여기가 대부분의 사용자가 실제로 들어오는 문이다. `loadOnboardingStatus` 나 동의
  //    조회가 실패하면 분기가 미인증 쪽으로 떨어져 **로그인 화면**이 뜬다 — 그리고 그것은
  //    *"아직 로그인 안 했다"* 와 구별되지 않는다.
  await page.goto('/');
  await expect(page, '루트가 로그인으로 되돌렸다 — 진입 분기의 상류를 확인하라').not.toHaveURL(
    /\/login/,
    { timeout: 20_000 },
  );
});

test.describe('직원 표면', () => {
  test('직원 세션으로 다섯 장이 전부 열린다', async ({ browser, baseURL }) => {
    const context = await browser.newContext();
    try {
      const staff = await context.newPage();
      const session = await staff.request.post(`${baseURL}/api/test/session`, {
        data: {
          email: 'live-invitee@local.test',
          secret: process.env.E2E_TEST_SECRET ?? 'local-only',
          role: 'staff',
          // 🔴 이 한 줄이 "다른 사람" 을 만든다. 빼면 점주 토큰이 실려 403 설명 갈래가
          //    뜨고, 그러면 이 테스트는 초록인데 **실 데이터 경로는 한 번도 안 탄다.**
          accessToken: INVITEE_ACCESS_TOKEN,
        },
      });
      expect(session.ok(), `직원 세션 발급 실패 (${session.status()})`).toBeTruthy();

      for (const screen of STAFF_SCREENS) {
        await openAndAssert(staff, screen);
      }
    } finally {
      await context.close();
    }
  });
});
