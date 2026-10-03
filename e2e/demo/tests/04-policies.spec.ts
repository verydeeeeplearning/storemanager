import { expect, test } from '@playwright/test';

import { rows } from '../../fixtures/table';

import { ROUTES } from '../harness';

/**
 * **S4 — 자동 처리 권한. 차별점 2번** (`11_시연_시나리오` §1 S4, 2026-09-15 삭제 · 커밋 `4a171237`).
 *
 * ⚠️ **기본 선택으로는 override 가 안 보인다.** 테넌트 기본값만 뜬다. 시연에서 기능을
 *    `체크리스트` 로 바꿔야 체인이 나타나므로, 그 조작을 여기서도 그대로 재현한다 —
 *    문서에만 적어 두면 시연자가 그 한 단계를 잊는다.
 */

test('S4-① 설정에서 눌러 도달하고, 도달해도 셸이 바뀌지 않는다', async ({ page }) => {
  // 🔴 시연에서 이 화면을 URL 로 열지 않는다 — 대표 앞에서는 눌러서 간다.
  await page.goto(ROUTES.settings);
  await page.getByRole('link', { name: '자동 처리 권한' }).click();
  await expect(page).toHaveURL(/\/settings\/policy$/);

  await test.step('제목이 한 가지 이름이다', async () => {
    await expect(page.getByRole('heading', { level: 1, name: '자동 처리 권한' })).toBeVisible();
    // `위임`(delegation)은 내부 도메인 어휘다.
    await expect(page.getByText('정책 · 위임'), '구 이름이 남아 있다').toHaveCount(0);
  });

  await test.step('🔒 셸이 그대로다 — 구 `[surface]` 네비로 새지 않았다', async () => {
    // 구 셸의 표식. 하나라도 보이면 `/policies` 로 새어 시연 흐름이 끊긴 것이다.
    await expect(page.getByText('Workspace')).toHaveCount(0);
    await expect(page.getByRole('navigation', { name: '주요 메뉴' })).toBeVisible();
  });
});

test('S4-② 지금 적용 중인 정책이 한글 운영 문장으로 보인다', async ({ page }) => {
  await page.goto(ROUTES.policies);

  await expect(page.getByRole('heading', { name: '지금 적용 중인 정책' })).toBeVisible();
  // 서버 기본값이 영문(`Ask before acting; …`)이던 것을 한글 운영 문장으로 덮었다.
  // ⚠️ 같은 문장이 세 곳에 있다 — 현재 정책 본문 · 달라진 항목 목록 · 저장 폼의 기본값.
  //    (폼이 현재 값으로 채워져 있는 것은 의도된 동작이다.) 현재 정책 본문으로 좁힌다.
  await expect(
    page.getByRole('paragraph').filter({ hasText: '본사 확인 없이 매장에 나가는 조치를 만들지 않는다' }).first(),
  ).toBeVisible();
});

test('S4-③ 🔴 기능을 체크리스트로 바꾸면 override 체인이 나타난다', async ({ page }) => {
  await page.goto(ROUTES.policies);

  const feature = page.getByLabel('기능');
  await expect(feature).toBeVisible();
  await feature.selectOption({ label: '체크리스트' });

  await test.step('상속 기본값과 달라진 항목이 나온다', async () => {
    await expect(page.getByRole('heading', { name: '상속 기본값과 달라진 항목' })).toBeVisible();
  });

  await test.step('변경 이력이 쌓인다 — 덮어쓰지 않는다', async () => {
    await expect(page.getByRole('heading', { name: /변경 이력/ })).toBeVisible();
    // ⚠️ `v1` 은 정책 ref(`…:v1`)·근거 목록·되돌리기 select 에도 들어 있다.
    //    이력 항목의 제목만 본다.
    await expect(page.getByRole('strong').filter({ hasText: /^v1 · / }).first()).toBeVisible();
  });
});

test('S4-④ 🔒 정책 화면에 영문 은어가 없다', async ({ page }) => {
  await page.goto(ROUTES.policies);

  // 종전 문구: `source` · `허용 A0` · `hard deny` · `revocation epoch` · `digest` ·
  //            `Append-only version 이력` · `새 version 저장`
  for (const jargon of ['hard deny', 'revocation epoch', 'Append-only', '새 version 저장']) {
    await expect(page.getByText(jargon, { exact: false }), `은어 노출: ${jargon}`).toHaveCount(0);
  }
  // 🔒 `절대 금지` 는 이제 **세 자리**에 있다 — 요약 정의어(`<dt>`) · 변경분
  //    강조(`<strong>`) · 입력 라벨. 셋 다 옳은 자리라 하나로 줄이지 않고
  //    `.first()` 로 존재만 확인한다.
  await expect(page.getByText('절대 금지').first()).toBeVisible();
  /*
    🔴 **여기는 은어를 *요구*하고 있었다.** `권한 회수 차수` 는 `epoch` 을 한글로
       옮긴 것일 뿐 점주가 쓰는 말이 아니다 — `lib/policy-identity.ts` 가 그것을
       은어로 명시하고 `revocationLabel()` 로 사람 말을 만든다(PLAN_55 Phase 4).
       *"영문 은어가 없다"* 는 이름의 테스트가 은어의 **존재**를 단언하고 있었다.
  */
  await expect(page.getByText('권한 회수', { exact: true })).toBeVisible();
  await expect(page.getByText('권한 회수 차수'), '은어가 되살아났다').toHaveCount(0);
});

test('S4-⑤ 🔴 기능 열 개가 한 표에 나온다 (PLAN_56 Phase 4)', async ({ page }) => {
  await page.goto(ROUTES.policies);

  const matrix = page.getByRole('table', { name: '기능별 자동 처리 권한' });
  await expect(matrix).toBeVisible();

  await test.step('열 줄이다 — 한 기능도 빠지지 않는다', async () => {
    /*
      🔴 이 화면은 `<select>` 로 **한 번에 한 기능**만 보여 줬다. 대표가 묻는 것은
         *"어디까지 맘대로 하나"* 이고 그 답은 열 개를 나란히 놓아야 나온다.
      🔒 응답이 열 건이라서 열 줄인 것이 아니다 — `policyMatrix` 가 **항상** 열 줄을
         만든다. 사라진 줄은 "괜찮다" 처럼 읽히기 때문이다.
    */
    await expect(rows(matrix)).toHaveCount(10);
  });

  await test.step('기능마다 자동 처리 정도가 다르다', async () => {
    // 전부 같으면 이 표는 아무 말도 하지 않는다 — 시연의 요점이 "기능마다 다르다" 다.
    const cells = await matrix.locator('tbody tr .chart-heat').allInnerTexts();
    expect(cells).toHaveLength(10);
    expect(new Set(cells.map((text) => text.trim())).size).toBeGreaterThan(1);
  });

  await test.step('🔒 물려받은 것과 따로 정한 것을 구별한다', async () => {
    // 둘을 같게 그리면 *"이 기능은 내가 정했다"* 가 화면에서 사라진다.
    await expect(matrix.getByText('따로 정함').first()).toBeVisible();
    await expect(matrix.getByText('기본값 상속').first()).toBeVisible();
  });

  await test.step('🔴 빈칸을 통과로 읽지 않는다고 화면이 직접 말한다', async () => {
    // 이 한 줄이 없으면 표를 처음 보는 사람이 빈 칸을 "제한 없음" 으로 읽는다.
    await expect(
      page.getByText('제한이 없다는 뜻이 아닙니다', { exact: false }),
    ).toBeVisible();
  });
});

test('S4-⑥ 🔴 한도·보고·보관이 화면에 뜬다 (그전에는 저장할 때만 읽혔다)', async ({ page }) => {
  await page.goto(ROUTES.policies);

  await page.getByLabel('기능').selectOption({ label: '재고·발주' });

  const detail = page.locator('.canary-summary');
  await expect(detail).toBeVisible();

  await test.step('스스로 정할 수 있는 한도가 숫자로 나온다', async () => {
    /*
      🔴 백엔드는 `thresholds`·`a1_bundle_limits` 를 계속 보내고 있었고 화면은
         **저장 payload 를 되돌려 보낼 때만** 읽었다(`latest?.thresholds ?? {}`).
         그래서 `contract-coverage` 래칫에도 "읽음" 으로 잡혔다 — 그 센서의 사각지대다.
      🔒 그래서 이 단언은 **화면 텍스트**를 본다.
    */
    await expect(detail).toContainText('1회 발주 금액');
    await expect(detail).toContainText('300,000원');
    await expect(detail).toContainText('품절까지 남은 시간');
  });

  await test.step('보고 주기·보고 순서·보관 기간도 사람 말이다', async () => {
    await expect(detail).toContainText('매일 오전 9시');
    // 🔴 `담당자 → 점주` 였다. 이 테넌트의 `owner` 는 **가맹 본사**이고 셸 배지·명부가
    //    이미 그렇게 부르는데 보고 순서만 다른 이름을 썼다 — 한 제품이 같은 사람을 두
    //    이름으로 불렀다(리뷰 F-04). 앱이 사실을 얻은 쪽이므로 spec 을 고친다.
    await expect(detail).toContainText('담당자 → 본사 관리자');
    await expect(detail).toContainText('일');
  });

  await test.step('🔒 내부 키가 화면에 새지 않는다', async () => {
    const body = await page.locator('body').innerText();
    for (const key of ['order_amount_krw', 'stockout_hours', 'daily_09', 'retention_days']) {
      expect(body, `내부 키가 노출됐다: ${key}`).not.toContain(key);
    }
  });
});

test('S4-⑦ 🔒 변경 이력이 누구 결재인지까지 말한다 (UUID 로 말하지 않는다)', async ({ page }) => {
  await page.goto(ROUTES.policies);
  await page.getByLabel('기능').selectOption({ label: '체크리스트' });

  const timeline = page.locator('.case-timeline');
  await expect(timeline).toBeVisible();

  // v1 → v2 두 줄. "덮어쓰지 않고 쌓인다" 가 말이 아니라 화면으로 증명되는 자리다.
  await expect(timeline.locator('li')).toHaveCount(2);
  // 최신이 위다.
  await expect(timeline.locator('li').first()).toContainText('v2');
  await expect(timeline.locator('li').first()).toContainText('v1 을 대체');
  await expect(timeline.locator('li').first()).toContainText('이 기능 전체');
  await expect(timeline.locator('li').first()).toContainText('승인');

  /*
    🔴 `created_by`·`approved_by` 는 actor UUID 다. 그대로 그리면 마진 화면에서 막 고친
       결함(`원가 근거 — menu_cost:c93d3fef-…`)을 여기서 되풀이한다.
  */
  await expect(timeline, '이력에 원시 행 id 가 떠 있다').not.toContainText(
    /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/,
  );
});
