import { expect, test } from '../fixtures/seed-state';

/**
 * 직원 근태 이력·정정 신청 `F3b` · 더보기 `F3a` · 내 계정 `F3c`
 * (`docs/specs/SPEC_화면_배선.md` §7.1–7.3).
 *
 * 🔒 **이 파일이 `components/StaffAttendance.tsx`·`StaffAccount.tsx` 의 유일한 센서다.**
 *    vitest 가 `environment: 'node'` 라 컴포넌트를 렌더하지 않는다. 판정 규칙은
 *    `lib/attendance-history.ts` 가 유닛으로 고정하고, **그 규칙이 화면에 실제로 반영되는지**
 *    는 여기서만 확인한다.
 */

async function asStaff(page: import('@playwright/test').Page) {
  const response = await page.request.post('/api/test/session', {
    data: { secret: process.env.E2E_TEST_SECRET ?? 'local-only', email: 'e2e-staff', role: 'staff' },
  });
  expect(response.ok(), '직원 세션 발급 실패').toBeTruthy();
}

test('근태 이력이 최신 근무일부터 보인다 [F3b]', async ({ page, seedTo }) => {
  await asStaff(page);
  await seedTo('staff-attendance-month');
  await page.goto('/work/attendance');

  await expect(page.getByRole('heading', { name: /8월 14일/ })).toBeVisible();
  // 🔒 `record_missing` 은 "결근" 이 아니다 — 사실 확인 전 중립 상태이고, 결근으로 그리면
  //    직원은 자기가 무단결근으로 기록됐다고 읽는다.
  await expect(page.getByText('기록 없음', { exact: false }).first()).toBeVisible();
  await expect(page.getByText(/지각 12분/)).toBeVisible();
});

test('🔒 빈 달과 불러오기 실패를 다르게 말한다 [F3b]', async ({ page, seedTo }) => {
  await asStaff(page);
  await seedTo('staff-attendance-empty');
  await page.goto('/work/attendance');

  await expect(page.getByText('이 달에는 기록된 근무가 없습니다.')).toBeVisible();
  await expect(page.getByText(/불러오지 못했습니다/)).toHaveCount(0);
});

test('정정 폼은 사유가 없으면 제출을 막는다 [F3b]', async ({ page, seedTo }) => {
  await asStaff(page);
  await seedTo('staff-attendance-month');
  await page.goto('/work/attendance');

  await page.getByRole('button', { name: '정정 요청' }).first().click();
  const submit = page.getByRole('button', { name: '정정 요청 보내기' });
  await expect(submit).toBeDisabled();
  await expect(page.getByText('정정 사유를 적어 주세요.')).toBeVisible();
});

test('정정 요청을 접수하면 접수되었다고 말한다 [F3b]', async ({ page, seedTo }) => {
  await asStaff(page);
  await seedTo('staff-attendance-month');
  await page.goto('/work/attendance');

  await page.getByRole('button', { name: '정정 요청' }).first().click();
  await page.getByLabel('출근').fill('09:00');
  await page.getByLabel('사유').fill('지문 인식이 되지 않아 출근을 찍지 못했습니다');
  await page.getByRole('button', { name: '정정 요청 보내기' }).click();

  // 🔒 "반영되었습니다" 가 아니다 — 점주 승인 전이다.
  await expect(page.getByText(/접수했습니다/)).toBeVisible();
});

test('🔒 이미 접수된 정정이 있으면 재시도가 아니라 사실을 말한다 [F3b]', async ({ page, seedTo }) => {
  // 백엔드는 같은 근태 행에 열린 정정이 있으면 409 `record_conflict` 를 준다. 그런데
  // 정정 **목록** 엔드포인트가 없어 화면이 버튼을 미리 잠글 수 없다 — 이 갈래가 유일한
  // 방어다. 일반 실패로 접으면 직원은 될 때까지 다시 누른다.
  await asStaff(page);
  await seedTo('staff-attendance-conflict');
  await page.goto('/work/attendance');

  await page.getByRole('button', { name: '정정 요청' }).first().click();
  // 🔒 사유만으로는 제출되지 않는다 — `proposedChange` 가 비면 백엔드가 422 다.
  await page.getByLabel('출근').fill('09:00');
  await page.getByLabel('사유').fill('출근 기록이 빠졌습니다');
  await page.getByRole('button', { name: '정정 요청 보내기' }).click();

  await expect(page.getByText(/이미 접수된 정정 요청이 있습니다/)).toBeVisible();
  await expect(page.getByText(/다시 시도해 주세요/)).toHaveCount(0);
});

test('직원 셸에서 세 화면을 오갈 수 있다 [F3a]', async ({ page, seedTo }) => {
  // 🔴 `B0` 이전에는 `/work` 자체가 도달 불가였다. 만든 화면에 닿을 수 없으면 없는 것과 같다.
  await asStaff(page);
  await seedTo('staff-clock-idle');
  await page.goto('/work');

  await page.getByRole('navigation', { name: '직원 메뉴' }).getByRole('link', { name: '근태' }).click();
  await expect(page).toHaveURL(/\/work\/attendance$/);

  await page.getByRole('navigation', { name: '직원 메뉴' }).getByRole('link', { name: '더보기' }).click();
  await expect(page).toHaveURL(/\/work\/more$/);
  await expect(page.getByRole('heading', { name: '내 계정 · 소속' })).toBeVisible();
});

test('🔒 더보기에 "준비 중" 목록이 없고 만든 화면은 링크로 닿는다 [F3a]', async ({ page, seedTo }) => {
  // ⚠️ 2026-10-08 (PLAN_70 D-36): 예전에는 공석 지원·철회를 "준비 중" 으로 적고 있었다. 그 기능은
  //    이미 열려 있었으므로(`/work/vacancies/[vacancyId]` 와 BFF 응답·철회·이의) 직원에게 거짓을
  //    말하는 화면이었다. 이 시험은 그 거짓이 돌아오지 않는 것과, 만든 화면이 링크로 닿는 것을 본다.
  //    공석 응답 흐름은 시드 `staff-clock-idle` 에 공석이 없어 e2e 에서 열지 않고, vitest 가 맡는다
  //    (`app/work/vacancies/[vacancyId]/page.test.tsx`, `components/StaffAvailabilityReply*.test.tsx`).
  await asStaff(page);
  await seedTo('staff-clock-idle');
  await page.goto('/work/more');

  // 승격된 것은 눌러 갈 수 있어야 한다(사유 문구로 남아 있으면 안 된다).
  await expect(page.getByRole('link', { name: '근무표' })).toBeVisible();

  // 이미 만든 기능을 "준비 중" 이라고 적지 않는다.
  await expect(page.getByRole('heading', { name: '아직 준비 중' })).toHaveCount(0);
  await expect(page.getByText(/준비 중/)).toHaveCount(0);
});

test('내 계정에 소속 매장과 합류일이 보인다 [F3c]', async ({ page, seedTo }) => {
  await asStaff(page);
  await seedTo('staff-account');
  await page.goto('/work/account');

  await expect(page.getByRole('heading', { name: '성수점' })).toBeVisible();
  // ⚠️ 해는 들지 않는다 — A-14 이후 **올해 날짜는 해를 생략**한다. 둘 다 맞는 정규식으로
  //    두는 이유는, 이 테스트가 지키는 사실이 *합류일이 보이는가* 이지 *해가 붙는가* 가
  //    아니기 때문이다. 해를 박으면 해가 바뀌는 순간 통과가 거짓말이 된다.
  await expect(page.getByText(/(2026년 )?3월 2일 합류/)).toBeVisible();
  // 🔒 없는 능력을 암시하지 않는다 — 역할 전환은 백엔드가 다른 역할을 돌려주지 못한다.
  await expect(page.getByRole('button', { name: /역할 전환/ })).toHaveCount(0);
});

test('🔒 배정 없음과 불러오기 실패를 다르게 말한다 [F3c]', async ({ page, seedTo }) => {
  await asStaff(page);
  await seedTo('staff-account-unassigned');
  await page.goto('/work/account');

  await expect(page.getByText('아직 매장에 배정되지 않았습니다.')).toBeVisible();
  await expect(page.getByText(/불러오지 못했습니다/)).toHaveCount(0);
});
