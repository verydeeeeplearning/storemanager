import { expect, test } from '../fixtures/seed-state';

/**
 * 직원 "오늘 근무" `/work` (PLAN_49 직원 웹 표면 · 첫 슬라이스).
 *
 * 🔒 **이 파일이 `components/StaffToday.tsx` 의 유일한 센서다.** 이 레포의 vitest 는
 *    `environment: 'node'` 라 컴포넌트를 렌더하지 않는다. 판정 규칙은
 *    `lib/attendance-clock.ts` 에서 유닛으로 고정하고, **그 규칙이 화면에 실제로
 *    반영되는지**는 여기서만 확인한다.
 */

async function asStaff(page: import('@playwright/test').Page) {
  // `/api/test/session` 은 role 을 받는다(기본 owner). 직원 갈래를 보려면 명시해야 한다.
  const response = await page.request.post('/api/test/session', {
    data: { secret: process.env.E2E_TEST_SECRET ?? 'local-only', email: 'e2e-staff', role: 'staff' },
  });
  expect(response.ok(), '직원 세션 발급 실패').toBeTruthy();
}

test('🔒 직원이 도메인 루트로 들어오면 직원 홈에 착지한다 [B0]', async ({ page, seedTo }) => {
  // 🔴 2026-08-17 이전에는 루트가 역할과 무관하게 `/today`(점주 셸)로 보냈고,
  //    `/work` 로 가는 링크가 앱 코드에 0건이라 **직원은 URL 을 아는 사람만** 자기
  //    화면에 갈 수 있었다. 만들어 놓고 닿지 못하는 상태였다.
  await asStaff(page);
  await seedTo('onboarding:active');
  await page.goto('/');
  await expect(page).toHaveURL(/\/work$/);
});

test('점주는 같은 루트에서 점주 홈으로 갈린다 [B0]', async ({ page, seedTo }) => {
  // 세션 기본 role 이 owner 다. 같은 입구가 역할로 갈리는지 — 한쪽만 보면 분기가
  // 아니라 상수여도 통과한다.
  await seedTo('onboarding:active');
  await page.goto('/');
  await expect(page).toHaveURL(/\/today$/);
});

test('결제가 필요한 점주는 D-day 로 간다 [B0]', async ({ page, seedTo }) => {
  await seedTo('onboarding:payment-required');
  await page.goto('/');
  await expect(page).toHaveURL(/\/onboarding\/dday$/);
});

test('아직 출근 전이면 출근 버튼이 보인다', async ({ page, seedTo }) => {
  await asStaff(page);
  await seedTo('staff-clock-idle');
  await page.goto('/work');

  await expect(page.getByText('아직 출근 전입니다.')).toBeVisible();
  await expect(page.getByRole('button', { name: '출근 찍기' })).toBeEnabled();
  await expect(page.getByRole('button', { name: '퇴근 찍기' })).toHaveCount(0);
});

test('근무 중이면 퇴근 버튼으로 바뀌고 출근 시각이 보인다', async ({ page, seedTo }) => {
  await asStaff(page);
  await seedTo('staff-clock-working');
  await page.goto('/work');

  await expect(page.getByText('근무 중입니다.')).toBeVisible();
  await expect(page.getByRole('button', { name: '퇴근 찍기' })).toBeEnabled();
  await expect(page.getByRole('button', { name: '출근 찍기' })).toHaveCount(0);
  // 서버가 찍은 시각을 한국시간으로 보여준다(23:58Z = 익일 08:58 KST).
  await expect(page.getByText('08:58')).toBeVisible();
});

test('🔒 퇴근을 마쳤으면 어떤 찍기 버튼도 주지 않는다', async ({ page, seedTo }) => {
  // 같은 날 두 번째 세션이 생기면 근태가 어긋나고 정정 요청으로만 풀린다.
  await asStaff(page);
  await seedTo('staff-clock-done');
  await page.goto('/work');

  await expect(page.getByText('오늘 근무를 마쳤습니다.')).toBeVisible();
  await expect(page.getByRole('button', { name: /찍기/ })).toHaveCount(0);
  await expect(page.getByText(/정정을 요청/)).toBeVisible();
});

test('🔒 점주 계정에는 출퇴근 버튼 대신 이유가 보인다', async ({ page, seedTo }) => {
  // 백엔드 `_CLOCK_ROLES = frozenset({"staff"})` 라 점주가 누르면 403 이다.
  // 세션 기본 role 이 owner 이므로 여기서는 직원 세션을 만들지 않는다.
  await seedTo('staff-clock-idle');
  await page.goto('/work');

  await expect(page.getByText('아직 출근 전입니다.')).toBeVisible();
  await expect(page.getByRole('button', { name: '출근 찍기' })).toHaveCount(0);
  await expect(page.getByText(/직원 계정에서만/)).toBeVisible();
});

test('U07 로그아웃 직원 요청은 인증 전에 같은 canonical 요청 경로만 로그인으로 보존한다', async ({ page, context }) => {
  // Unlike the historical session-first flows above, this scenario enters without auth cookies.
  await context.clearCookies();
  const cookies = await context.cookies();
  expect(cookies.some((cookie) => cookie.name === 'storeos_e2e_session' || cookie.name.startsWith('sb-'))).toBe(false);
  const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
  const target = `/work/vacancies/${id}`;
  const reads: string[] = [];
  const writes: string[] = [];
  page.on('request', (request) => {
    const path = new URL(request.url()).pathname;
    if (path.startsWith('/api/vacancies/')) {
      if (request.method() === 'GET') reads.push(path);
      else writes.push(path);
    }
  });
  await test.step('실제 private proxy가 actor/store/query를 버리고 요청 경로만 보존한다', async () => {
    await page.goto(`${target}?actor_id=synthetic-foreign&store_id=synthetic-foreign&next=https://foreign.synthetic.invalid`);
    await expect(page).toHaveURL(/\/login(?:\?|$)/);
    const url = new URL(page.url());
    expect(url.pathname).toBe('/login');
    expect(url.searchParams.getAll('next')).toEqual([target]);
    expect(url.searchParams.has('actor_id')).toBe(false);
    expect(url.searchParams.has('store_id')).toBe(false);
    expect(url.href).not.toContain('synthetic-foreign');
    expect(url.href).not.toContain('foreign.synthetic.invalid');
  });
  await test.step('인증 이전에는 요청 내용·응답 controls·자동 self transport가 없다', async () => {
    await expect(page.getByRole('heading', { name: '내 대체근무 응답' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: '근무 요청 검토 요청' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: '가능' })).toHaveCount(0);
    expect(reads).toEqual([]);
    expect(writes).toEqual([]);
  });
  // SDK-mock unit tests cover both return callbacks. No provider/email round-trip is claimed here.
});
