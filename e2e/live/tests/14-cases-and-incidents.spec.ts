import { expect, test, type Page } from '@playwright/test';

import { INVITEE_ACCESS_TOKEN } from '../harness';

/**
 * 문의·사고: **접수한 것이 상세로 열리는가** (PLAN_60 P6.6 · 진단 R4).
 *
 * ## 🔴 왜 sweep 으로 못 덮나
 *
 * `13-screen-sweep` 은 정적 경로만 훑는다. B등급 24장 중 **상세 두 장**은 동적 세그먼트라
 * (`/store/inquiries/{caseId}` · `/store/incidents/{incidentId}`) 열 대상이 먼저 있어야
 * 한다. 그리고 그 대상은 시드가 아니라 **제품이 만든다** — 그래서 이 파일은 상세를
 * 확인하는 김에 만드는 경로까지 함께 관통한다.
 *
 * ## 🔒 목록의 링크로 들어간다 — id 를 조립하지 않는다
 *
 * `page.goto('/store/inquiries/' + id)` 로 가면 **목록이 그 링크를 실제로 걸어 주는지**를
 * 건너뛴다. 이 레포는 그 종류의 공백을 이미 겪었다 — 화면은 있는데 가는 문이 없어
 * 도달 불가였던 `[surface]` 여섯 장(진단 A8).
 *
 * ## ⚠️ 사고는 **직원이** 접수한다
 *
 * 백엔드 `_REPORT_ROLES` 에 `staff` 가 있고 그것이 `/work/incident` 의 존재 이유다.
 * 점주 세션으로 접수하려 하면 권한 갈래가 뜨고, 그러면 이 테스트는 *"화면이 열린다"* 만
 * 확인하고 **사고는 하나도 안 생긴다.**
 *
 * 🔴 그래서 `05-invitation-completion` 이 만든 직원에 의존한다 — 파일명의 숫자가 그
 *    순서를 강제한다(`workers: 1` 직렬). 단독 실행하면 직원이 없어 빨개진다.
 */

const LOAD_FAILURE = '불러오지 못했습니다';

async function firstDetailLink(page: Page, prefix: string) {
  return page.locator(`a[href^="${prefix}/"]`).first();
}

test('점주가 남긴 문의가 목록을 거쳐 상세로 열린다', async ({ page }) => {
  await page.goto('/store/inquiries');
  await expect(page).toHaveTitle(/고객 문의/, { timeout: 20_000 });

  // 🔒 폼은 접혀 있다. 여는 버튼부터가 이 화면의 제품 경로다.
  const open = page.getByRole('button', { name: '문의 등록' });
  if (await open.isVisible().catch(() => false)) {
    await open.click();
  }

  const body = `라이브 스위트 문의 ${Date.now().toString(36)}`;
  await page.locator('#intake-channel').fill('매장 전화');
  await page.locator('#intake-body').fill(body);
  await page.getByRole('button', { name: '등록하기' }).click();

  await expect(
    page.getByText('등록했습니다. 목록에서 눌러 답변을 준비할 수 있습니다.'),
    '문의 등록이 실 백엔드에 닿지 않았다',
  ).toBeVisible({ timeout: 20_000 });

  // 🔒 **목록을 다시 읽는다.** 등록 직후의 화면 문구는 클라이언트 상태이지 저장의 증거가
  //    아니다 — 새로고침해서 서버가 그것을 돌려주는지 본다.
  await page.reload();
  const link = await firstDetailLink(page, '/store/inquiries');
  await expect(
    link,
    '등록은 됐다는데 목록에 상세 링크가 없다 — 저장됐는지, 링크가 걸리는지 둘 다 의심하라',
  ).toBeVisible({ timeout: 20_000 });

  await link.click();
  await expect(page).toHaveTitle(/문의 상세/, { timeout: 20_000 });
  await expect(page, '상세 경로로 이동하지 않았다').toHaveURL(/\/store\/inquiries\/[^/]+$/);
  await expect(
    page.getByText(LOAD_FAILURE),
    '문의 상세가 저하 상태다 — 상류 `/v1/customer-cases/{id}` 를 확인하라',
  ).toHaveCount(0);
});

test('직원이 접수한 사고가 점주 목록을 거쳐 상세로 열린다', async ({ page, browser, baseURL }) => {
  const context = await browser.newContext();
  try {
    const staff = await context.newPage();
    const session = await staff.request.post(`${baseURL}/api/test/session`, {
      data: {
        email: 'live-invitee@local.test',
        secret: process.env.E2E_TEST_SECRET ?? 'local-only',
        role: 'staff',
        accessToken: INVITEE_ACCESS_TOKEN,
      },
    });
    expect(session.ok(), `직원 세션 발급 실패 (${session.status()})`).toBeTruthy();

    await staff.goto('/work/incident');
    await expect(staff).toHaveTitle(/사고 접수/, { timeout: 20_000 });
    // ⚠️ 소속 매장이 없으면 폼 대신 안내가 뜬다 — 그 갈래는 `05` 가 안 돌았다는 뜻이다.
    await expect(
      staff.getByText('소속된 매장이 없어 접수할 수 없습니다.'),
      '직원에게 소속 매장이 없다 — 05-invitation-completion 이 먼저 돌아야 한다',
    ).toHaveCount(0);

    await staff.locator('#incident-type').selectOption({ index: 1 });
    await staff
      .locator('#incident-summary')
      .fill(`라이브 스위트 사고 ${Date.now().toString(36)} — 홀 담당자가 확인했습니다.`);
    // 🔒 `null`(안 물어봄)과 `false`(아니라고 답함)를 제품이 구분한다. 눌러서 답한다.
    await staff.getByRole('button', { name: '지금은 위험하지 않습니다' }).click();
    await staff.getByRole('button', { name: '접수하기' }).click();

    await expect(
      staff.getByRole('heading', { name: '접수했습니다' }),
      '사고 접수가 실 백엔드에 닿지 않았다',
    ).toBeVisible({ timeout: 20_000 });
  } finally {
    await context.close();
  }

  // ── 점주 쪽에서 보이는가 ────────────────────────────────────────────────
  await page.goto('/store/incidents');
  await expect(page).toHaveTitle(/사고 현황/, { timeout: 20_000 });
  const link = await firstDetailLink(page, '/store/incidents');
  await expect(
    link,
    '직원이 접수했는데 점주 목록이 비어 있다 — 매장 경계나 읽기 경로를 확인하라',
  ).toBeVisible({ timeout: 20_000 });

  await link.click();
  await expect(page).toHaveTitle(/사고 상세/, { timeout: 20_000 });
  await expect(page, '상세 경로로 이동하지 않았다').toHaveURL(/\/store\/incidents\/[^/]+$/);
  await expect(
    page.getByText(LOAD_FAILURE),
    '사고 상세가 저하 상태다 — 상류 `/v1/incidents/{id}` 를 확인하라',
  ).toHaveCount(0);
});

/**
 * 점주가 사고 상세에서 사실을 더하고 직접 인수한다 (P71-F017 후보 2).
 *
 * 작성만 했고 실행하지 않았다. 통합 담당이 W 에서 실행한다. 앞 시험이 직원 접수로 만든
 * 사고를 쓰므로 파일 안의 순서에 의존한다.
 *
 * 확인하는 것은 화면의 문구가 아니라 새로 고친 뒤 서버가 돌려주는 사고 기록(타임라인)이다.
 * 두 조치 모두 외부로 연락하지 않으므로 외부 호출 대역은 필요 없다.
 */
test('점주가 사고 상세에서 사실을 추가하고 직접 인수한다', async ({ page }) => {
  await page.goto('/store/incidents');
  const link = await firstDetailLink(page, '/store/incidents');
  await expect(link, '앞 시험이 접수한 사고가 점주 목록에 없다').toBeVisible({ timeout: 20_000 });
  await link.click();
  await expect(page).toHaveTitle(/사고 상세/, { timeout: 20_000 });

  // 접수 직후에는 인수 칸이 없고 확인이 그 일을 한다. 이미 확인된 사고면 건너뛴다.
  const acknowledge = page.getByRole('button', { name: '확인하고 맡기' });
  if (await acknowledge.isVisible().catch(() => false)) {
    await expect(page.getByRole('button', { name: '직접 인수하기' })).toHaveCount(0);
    await acknowledge.click();
    await expect(page.getByText('확인했습니다. 이제 종결할 수 있습니다.')).toBeVisible({
      timeout: 20_000,
    });
  }

  // ── 사실 추가 ────────────────────────────────────────────────────────────
  await page.locator('#incident-fact-status').selectOption('known');
  await page
    .locator('#incident-fact-text')
    .fill(`라이브 스위트 사실 ${Date.now().toString(36)} 홀 담당자가 현장을 직접 확인했습니다.`);
  await page.getByRole('button', { name: '사실 추가하기' }).click();
  await expect(
    page.getByText('사실을 추가했습니다.'),
    '사실 추가가 실 백엔드에 닿지 않았다',
  ).toBeVisible({ timeout: 20_000 });

  // ── 직접 인수 ────────────────────────────────────────────────────────────
  await page.locator('#incident-takeover-reason').fill('담당자가 현장에 없어 직접 맡습니다.');
  await page.getByRole('button', { name: '직접 인수하기' }).click();
  await expect(
    page.getByText('이 사고를 직접 맡았습니다.'),
    '인수가 실 백엔드에 닿지 않았다',
  ).toBeVisible({ timeout: 20_000 });

  // 새로 고친 뒤 서버가 기록한 타임라인에 두 사건이 모두 있다.
  await page.reload();
  await expect(page.getByText('사실이 추가됨').first()).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText('사람이 직접 맡음').first()).toBeVisible({ timeout: 20_000 });
});
