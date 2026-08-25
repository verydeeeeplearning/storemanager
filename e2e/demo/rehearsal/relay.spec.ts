import { spawnSync } from 'node:child_process';

import { expect, test, type Browser, type Page } from '@playwright/test';

import { DEMO_API_PORT, DEMO_STORE_COUNT, NEVER_REAL } from '../harness';

/**
 * 시연 릴레이 리허설 — `docs/biz/청솔로9_미팅_20260822/20_시연시나리오_전체_3역할릴레이.md` §8.
 *
 * ## 이 파일이 확인하는 것
 *
 * 시나리오는 **본사 → 점주 → 직원** 릴레이로 짜여 있고, 그 릴레이가 성립하려면
 * *각 막이 다음 사람의 화면을 실제로 바꿔야* 한다. 조각별 검증(`e2e/live/tests/`)은
 * 있지만 **이어붙인 것을 걸어 본 적이 없다.** 여기서 여섯 가지를 확인한다.
 *
 * | # | 확인 | 어느 막 |
 * |---|---|---|
 * | 1 | 점주가 `근거로 남기기` → **본사 알림함에 카드가 뜬다** | 막 2-1 |
 * | 2 | 점검 세션 → **직원 `/work` 오늘 할 일에 뜬다** | 막 2-3 → 3-2 |
 * | 3 | 직원 근무가능 입력 **전에는 확정 요청 버튼이 없고, 후에는 생긴다** | 막 3-3 |
 * | 4 | 확정 요청을 낸 점주에게 **자기 요청이 검토함에 안 뜬다** | 막 4-1 |
 * | 5 | 세 창의 **계정이 섞이지 않는다** | 전 구간 |
 * | 6 | **갈래 쿠키가 없다** = 화면 숫자가 실 DB 다 | 전 구간 |
 *
 * 🔒 **판정은 화면이 아니라 컬럼으로 한다.** 화면 문구는 조건이 따로 있고, 그 조건이
 *    컬럼과 어긋나는 것이 정확히 잡고 싶은 종류의 결함이다. `sql()` 이 되읽는다.
 *
 * 🔴 **이 스위트는 DB 를 바꾼다.** 돌린 뒤에는 시연 출발 상태가 아니다 —
 *    `13_테스트_가이드` §2 의 DB 재생성 → §3 재시드가 필요하다.
 */

test.describe.configure({ mode: 'serial' });

const API = `http://127.0.0.1:${DEMO_API_PORT}`;

/** `run_local_dev_api.py` 의 우회 토큰. 웹이 발급하는 값과 같아야 한다. */
const DEV_TOKEN = 'e2e-mock-access-token';
const INVITEE_ACCESS_TOKEN = 'e2e-mock-invitee-token';

/**
 * 🔴 **직원 신원은 매장에 못박혀 있다.** `run_local_dev_api.py` 가
 * `DEV_INVITEE_TOKEN → ProductIdentity(…, "staff", DEV_STORE_ID)` 로 푼다.
 * 즉 로컬에서 직원이 될 수 있는 매장은 **수성점 하나**다. 시나리오의 막 3 이
 * 수성점에서 일어나야 하는 이유가 이것이다(칠곡점이 아니다).
 */
const DEV_STORE_ID = '22222222-2222-4222-8222-222222222222';
const STAFF_STORE_NAME = '수성점';
const INVITEE_ACTOR_ID = '00000000-0000-4000-8000-0000000000b1';
const OWNER_ACTOR_ID = '00000000-0000-4000-8000-0000000000a1';

/**
 * 🔴 **원가를 근거로 남길 수 있는 매장도 수성점 하나다** (실측 2026-08-24).
 *
 * `margin_snapshots` INSERT 트리거(마이그레이션 `0086`)는 행위자에게
 * `membership.store_id = NEW.store_id` **또는** `store_id IS NULL`(테넌트 전체) 멤버십을
 * 요구한다. 그런데 로컬 시드(`seed_local_dev.py:86`)는 점주 멤버십을 **수성점에 매장
 * 범위로** 만든다 — 0086 의 주석이 적은 프로덕션 모양(`store_id IS NULL`)과 다르다.
 *
 * 그래서 칠곡점에서 `이 계산을 근거로 남기기` 를 누르면 42501 → 500 이 난다.
 * 트리거 술어를 직접 평가해 확인했다: 수성점 `t` · 칠곡점 `f`.
 *
 * ⚠️ **시나리오의 막 2 가 수성점이어야 하는 이유가 이것이다.** 칠곡점은 막 1(읽기)까지다.
 */
const MARGIN_STORE_NAME = STAFF_STORE_NAME;

const INVITEE_EMAIL = 'rehearsal-invitee@local.test';
const INVITEE_NAME = '리허설 직원';
const SECRET = process.env.E2E_TEST_SECRET ?? 'local-only';

// ── DB 되읽기 ────────────────────────────────────────────────────────────────

/**
 * `storeos_dev` 를 admin 으로 되읽는다.
 *
 * 🔒 **`docker exec` 를 쓴다.** 로컬에 `psql` 이 깔려 있다고 가정하지 않는다 —
 *    이 레포의 Postgres 는 컨테이너로만 뜬다.
 */
function sql(query: string): string[][] {
  const result = spawnSync(
    'docker',
    ['exec', 'storeos-db', 'psql', '-U', 'postgres', '-d', 'storeos_dev', '-tAF', '|', '-c', query],
    { encoding: 'utf8' },
  );
  if (result.status !== 0) {
    throw new Error(`psql 실패 (${result.status}): ${result.stderr || result.stdout}`);
  }
  return result.stdout
    .split('\n')
    .map((line) => line.trim())
    .filter((line) => line.length > 0)
    .map((line) => line.split('|'));
}

function count(table: string, where = 'true'): number {
  return Number(sql(`select count(*) from ${table} where ${where}`)[0][0]);
}

function storeIdOf(name: string): string {
  const rows = sql(`select id from stores where name = '${name}'`);
  if (rows.length !== 1) throw new Error(`매장 '${name}' 을 찾지 못했다 — 시연 시드를 확인하라`);
  return rows[0][0];
}

// ── 날짜 (서울 기준) ─────────────────────────────────────────────────────────

/** 🔴 영업일은 UTC 가 아니라 **서울 날짜**다. KST 00~09 시에 UTC 날짜를 쓰면 전날이 박힌다. */
function seoulToday(): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul' }).format(new Date());
}

/** 이번 주 월요일(서울). 주기 표가 `isodow=1` 을 CHECK 로 걸고 작성 화면도 그것만 준다. */
function seoulMonday(): string {
  const anchor = Date.parse(`${seoulToday()}T00:00:00Z`);
  const weekday = (new Date(anchor).getUTCDay() + 6) % 7;
  return new Date(anchor - weekday * 86_400_000).toISOString().slice(0, 10);
}

/**
 * 릴레이가 쓰는 첫 주 — **이번 주가 아니라 다음 주**다 (PLAN_56 Phase 7).
 *
 * 🔴 시연 시드가 이번 주에 주간 근무표(배정 20건·위반 1건·공석)를 만든다. 주기가 이미
 *    있는 주는 작성 화면의 "어느 주를 만들까요" 에 **나오지 않으므로**, 이번 주를 쓰면
 *    릴레이가 `did not find some options` 로 멈춘다 — 그 실패는 제품 결함처럼 보인다.
 *
 * 🔒 릴레이의 이야기는 *"직원이 근무 가능을 내고 점주가 확정을 요청한다"* 이고 **어느
 *    주인지는 이야기의 일부가 아니다.** 이번 주는 시드가 갖고, 릴레이는 그 다음 두 주를
 *    쓴다 — 두 자산이 서로를 덮지 않는다.
 */
const WEEK = new Date(Date.parse(`${seoulMonday()}T00:00:00Z`) + 7 * 86_400_000)
  .toISOString()
  .slice(0, 10);
/** 배정할 날 — 주기 주간의 수요일. 월요일을 쓰면 "오늘" 과 겹쳐 읽기 어렵다. */
const SHIFT_DAY = new Date(Date.parse(`${WEEK}T00:00:00Z`) + 2 * 86_400_000)
  .toISOString()
  .slice(0, 10);

/**
 * **막힌 쪽을 보여주는 주.** 아무도 근무 가능을 내지 않은 주기가 따로 있어야 한다 —
 * 위 R4 주석의 이유로 같은 주에서는 두 상태를 다 볼 수 없다.
 * 🔒 작성 화면은 앞으로 **4주**를 준다(`selectableWeeks(now, 4)`).
 */
const NEXT_WEEK = new Date(Date.parse(`${WEEK}T00:00:00Z`) + 7 * 86_400_000)
  .toISOString()
  .slice(0, 10);
const NEXT_SHIFT_DAY = new Date(Date.parse(`${NEXT_WEEK}T00:00:00Z`) + 2 * 86_400_000)
  .toISOString()
  .slice(0, 10);

// ── 세션 ─────────────────────────────────────────────────────────────────────

/**
 * 직원 창을 연다.
 *
 * 🔴 **무대에서 매직링크를 기다리지 않는다.** 초대 링크에서 `합류하기` 를 누르려면
 *    **먼저 로그인 세션이 있어야** 하므로, 시연에서도 이 걸음을 사전에 해 둔다
 *    (시나리오 §2 준비 6).
 */
async function openStaffWindow(browser: Browser, baseURL: string) {
  const context = await browser.newContext();
  const page = await context.newPage();
  const session = await page.request.post(`${baseURL}/api/test/session`, {
    data: { email: INVITEE_EMAIL, secret: SECRET, role: 'staff', accessToken: INVITEE_ACCESS_TOKEN },
  });
  expect(session.ok(), `직원 세션 발급 실패 (${session.status()})`).toBeTruthy();
  return { context, page };
}

/** 보고 있는 매장을 못박는다. 🔒 `test()` 마다 컨텍스트가 새로 생기므로 매번 다시 한다. */
async function selectStore(page: Page, storeId: string) {
  const response = await page.request.post('/api/stores/select', { data: { storeId } });
  expect(response.status(), await response.text()).toBe(200);
}

// ─────────────────────────────────────────────────────────────────────────────
// R0 — 전제 [체크 6]
// ─────────────────────────────────────────────────────────────────────────────

test('R0 [체크 6] 실 DB 를 보고 있다 — fixture 가 아니다', async ({ page }) => {
  await page.goto('/today');

  // 🔒 **부재만 보면 빈 화면도 통과한다.** 양성 대조를 함께 단언한다.
  await expect(
    page.getByText(`매장 ${DEMO_STORE_COUNT}곳`),
    '시연 시드가 없다 — `seed_cheongsolro9_demo.py` 를 먼저 돌려라',
  ).toBeVisible({ timeout: 20_000 });
  await expect(
    page.getByText(NEVER_REAL),
    'fixture 문구가 보인다 — 갈래 쿠키가 켜져 있거나 STOREOS_API_URL 이 빠졌다',
  ).toHaveCount(0);
});

// ─────────────────────────────────────────────────────────────────────────────
// R1 — 점주 입력이 본사 화면을 바꾼다 [체크 1] · 막 2-1
// ─────────────────────────────────────────────────────────────────────────────

test('R1 [체크 1] 점주가 원가를 근거로 남기면 본사 알림함에 카드가 생긴다', async ({ page }) => {
  const storeId = storeIdOf(MARGIN_STORE_NAME);
  const before = count('manager_cases', `store_id = '${storeId}'`);

  await selectStore(page, storeId);
  await page.goto('/store/margin');
  await expect(page.locator('.pos-head-title')).toContainText(MARGIN_STORE_NAME, {
    timeout: 20_000,
  });

  // 적자 메뉴를 넣는다 — 예외가 탐지돼야 카드가 만들어진다.
  const menuId = `REHEARSAL-${Date.now()}`;
  await page.getByLabel('메뉴 코드').fill(menuId);
  await page.getByLabel('메뉴 이름').fill('리허설 적자메뉴');
  await page.getByLabel('판매가 (원)').fill('3000');
  await page.getByLabel('한 개당 재료비 (원)').fill('3600');
  await page.getByLabel('오늘 판매 수량').fill('12');
  await page.getByRole('button', { name: '저장하고 마진 다시 계산' }).click();
  await expect(page.getByRole('status')).toContainText('기록했습니다', { timeout: 20_000 });

  // 🔴 **저장 직후 곧바로 누르지 않는다.** 저장은 `router.refresh()` 로 서버 트리를 다시
  //    읽는데, 그 재렌더 중에 누르면 근거 섹션의 상태 문구가 렌더되기 전에 날아간다 —
  //    화면은 **아무 말도 하지 않고** 백엔드에는 기록이 남는다(2026-08-24 실측: 30초
  //    타임아웃인데 `margin_snapshots` 는 1행이었다). 발표자에게는 "눌렀는데 반응이
  //    없다" 로 보이므로, 시연 대본도 **저장 → 새로고침 → 근거 남기기** 순서다.
  await page.reload();
  await expect(page.getByText('리허설 적자메뉴').first()).toBeVisible({ timeout: 20_000 });

  await page.getByRole('button', { name: '이 계산을 근거로 남기기' }).click();

  // 🔒 **실패는 `status` 가 아니라 `alert` 로 나온다.** 둘 중 **먼저 오는 쪽**을 기다린 뒤
  //    어느 쪽인지 판정한다. 성공만 기다리면 실패는 "타임아웃" 으로만 보이고 원인을 전혀
  //    가리키지 않는다(2026-08-24 실측 — 첫 실행이 정확히 그랬다. 트리거 42501 이었는데
  //    화면에 남아 있던 문구는 **앞 단계의 저장 성공**이었다).
  // 🔒 **`근거로 남기기` 섹션 안으로 좁힌다.** 페이지에는 비어 있는 `role=alert` 라이브
  //    영역이 따로 있어서, 문서 전체에서 찾으면 **빈 문자열이 즉시 잡힌다**(2026-08-24
  //    실측 — 두 번째 실행이 2.2 초 만에 "거절됐다: " 로 죽었다. 거절된 적이 없었다).
  const observe = page.locator('section[aria-labelledby="margin-observe-title"]');
  const alert = observe.getByRole('alert');
  const status = observe.getByRole('status');
  await expect(status.or(alert).first(), '근거 남기기가 아무 응답도 내지 않았다').toBeVisible({
    timeout: 30_000,
  });
  if ((await alert.count()) > 0) {
    throw new Error(`근거 남기기가 거절됐다: ${(await alert.first().innerText()).trim()}`);
  }

  // 🔴 **하루·한 매장에 하나다.** 열쇠가 `f05:observation:<매장>:<날짜>` 라 같은 날 두 번째
  //    누르면 *"이미 … 에 기록한 근거입니다"* 가 뜬다 — 거절이 아니라 **정상 동작**이지만,
  //    그러면 이 리허설도 시연도 *카드가 새로 생기는 장면*을 보여줄 수 없다.
  //    ⚠️ 리허설을 돌린 날 시연을 하면 발표자가 무대에서 이 문구를 본다.
  const sentence = (await status.first().innerText()).trim();
  if (!sentence.startsWith('근거를 남겼습니다')) {
    throw new Error(
      `오늘 이 매장에는 이미 기록이 있다 — 새 카드가 생기는 장면을 확인할 수 없다.\n`
        + `  화면 문구: ${sentence}\n`
        + `  조치: 리셋이 오늘 근거를 걷지 못했다 — scripts/reset_demo_runs.py 를 확인하라.`,
    );
  }
  await expect(status.first(), '알림함으로 보냈다고 말하지 않았다').toContainText(
    '알림함으로 보냈습니다',
  );

  // 🥇 화면이 아니라 컬럼이 답한다.
  const after = count('manager_cases', `store_id = '${storeId}'`);
  expect(after, '알림함 카드가 실 DB 에 만들어지지 않았다').toBeGreaterThan(before);

  // 그리고 본사 화면에서 **실제로 보인다.**
  await page.goto('/notifications');
  await expect(
    page.getByText(MARGIN_STORE_NAME).first(),
    '카드는 만들어졌는데 본사 알림함에 보이지 않는다',
  ).toBeVisible({ timeout: 20_000 });
});

// ─────────────────────────────────────────────────────────────────────────────
// R2 — 초대 → 합류 (막 2-4 → 3-1) · 뒤 단계의 선행
// ─────────────────────────────────────────────────────────────────────────────

test('R2 점주가 초대 링크를 만들고, 직원이 그것으로 합류한다', async ({ page, browser, baseURL }) => {
  await selectStore(page, DEV_STORE_ID);
  await page.goto('/settings/members');

  await page.locator('#invite-label').fill(INVITEE_NAME);
  await page.locator('#invite-role').selectOption('staff');
  await page.getByRole('button', { name: '초대 링크 만들기' }).click();

  // 링크는 화면에 뜬다. 🔒 DB 에서 토큰을 캐지 않는다 — 발표자가 무대에서 하는 것과
  //    같은 경로여야 이 리허설이 의미가 있다.
  // ⚠️ **`input` 의 값은 `hasText` 로 못 잡는다**(2026-08-24 실측 — 텍스트 필터로 찾다가
  //    20초 타임아웃). 링크는 `<input readOnly value={link}>` 라 `inputValue()` 로 읽는다.
  const linkField = page.locator('input[readonly]');
  await expect(linkField, '초대 링크가 화면에 나타나지 않았다').toBeVisible({ timeout: 20_000 });
  const linkText = await linkField.inputValue();
  expect(linkText, `초대 링크 형태가 아니다: ${linkText}`).toMatch(/\/invite\/[A-Za-z0-9_-]{16,}$/);
  const path = new URL(linkText).pathname;

  const staff = await openStaffWindow(browser, baseURL!);
  try {
    await staff.page.goto(path);
    await expect(
      staff.page.getByRole('heading', { name: '합류 정보를 확인해 주세요' }),
      '수락 폼이 아니라 다른 갈래가 떴다(미가용·거절·로그인 필요)',
    ).toBeVisible({ timeout: 20_000 });

    await staff.page.locator('#join-name').fill(INVITEE_NAME);
    await staff.page.locator('#join-birth').fill('1996-04-11');
    await staff.page.locator('#join-hire').fill(seoulToday());
    await staff.page.getByRole('checkbox').check();
    await staff.page.getByRole('button', { name: '합류하기' }).click();

    // 🔒 성공하면 화면을 **떠난다**(새 토큰을 받아야 직원 화면이 열리므로 전체 새로고침).
    await expect(staff.page, '합류 뒤에도 초대 화면에 남아 있다 — 수락이 실패했다').not.toHaveURL(
      /\/invite\//,
      { timeout: 20_000 },
    );
  } finally {
    await staff.context.close();
  }

  // 🔒 **세 표를 각각 센다.** `staff` 는 매장 컬럼이 없다(소속은 `tenant_memberships` 가
  //    들고 있다) — 합치면 어느 쪽이 빠졌는지 구별하지 못한다.
  expect(count('staff', `staff_id = '${INVITEE_ACTOR_ID}'`), '직원 행이 생기지 않았다').toBe(1);
  expect(
    count(
      'tenant_memberships',
      `user_id = '${INVITEE_ACTOR_ID}' and store_id = '${DEV_STORE_ID}' and role = 'staff' and status = 'active'`,
    ),
    '직원은 생겼는데 매장 소속이 붙지 않았다',
  ).toBe(1);
});

// ─────────────────────────────────────────────────────────────────────────────
// R3 — 점검 세션이 직원 화면에 뜬다 [체크 2] · 막 2-3 → 3-2
// ─────────────────────────────────────────────────────────────────────────────

test('R3 점검 세션은 점주 화면에서 열린다 — 그리고 직원 홈에는 뜨지 않는다', async ({
  page,
  browser,
  baseURL,
  playwright,
}) => {
  // 🔴 **템플릿·세션 생성 화면이 아직 없다.** 시연에서도 이 걸음은 사전 준비다
  //    (시나리오 §2 준비 7). 제품 자신의 API 로 심는다.
  const api = await playwright.request.newContext({
    baseURL: API,
    extraHTTPHeaders: { authorization: `Bearer ${DEV_TOKEN}` },
  });
  const itemId = `rehearsal-close-${Date.now()}`;
  const now = new Date();

  const template = await api.post('/v1/operations/templates', {
    data: {
      storeId: DEV_STORE_ID,
      operationKind: 'close',
      effectiveFrom: now.toISOString(),
      timezone: 'Asia/Seoul',
      calendarRule: 'business-day',
      items: [
        {
          itemId,
          label: '마감 사진 제출',
          requiredRole: 'staff',
          dueOffsetMinutes: 30,
          severityOnMiss: 'critical',
          evidenceRule: {
            allowedKinds: ['acknowledgment'],
            minimumCount: 1,
            acknowledgmentRequired: true,
          },
          privacyClass: 'internal',
        },
      ],
    },
  });
  expect(template.status(), await template.text()).toBe(201);

  const created = await api.post('/v1/operations/sessions', {
    data: {
      storeId: DEV_STORE_ID,
      operationKind: 'close',
      businessDate: seoulToday(),
      templateVersion: 1,
      dueAt: new Date(now.getTime() + 3_600_000).toISOString(),
      // 🔒 **직원에게 배정한다.** 점주에게 배정하면 직원 화면에 뜨는지를 못 잰다.
      assignments: [{ itemId, assigneeId: INVITEE_ACTOR_ID }],
    },
  });
  // 🔴 **매장·종류·날짜당 하나다.** 두 번째는 `operation_session_conflict`(409) 다 —
  //    결함이 아니라 불변식이다. 리허설을 두 번 돌리면 여기서 만난다.
  //    ⚠️ 시연 관점의 뜻: **리허설로 점검을 열었으면 그날 다시 못 연다.** DB 를 다시
  //    만들지 않으면 시연 당일 준비 7 이 409 로 막힌다.
  let sessionId: string;
  if (created.status() === 409) {
    const rows = sql(
      `select session_id from operation_sessions where store_id='${DEV_STORE_ID}' `
        + `and operation_kind='close' and business_date='${seoulToday()}'`,
    );
    expect(rows.length, '409 인데 오늘 세션이 DB 에 없다').toBe(1);
    sessionId = rows[0][0];
  } else {
    expect(created.status(), await created.text()).toBe(201);
    sessionId = (await created.json()).data.sessionId;
  }

  const opened = await api.post(`/v1/operations/sessions/${sessionId}/open?storeId=${DEV_STORE_ID}`);
  expect([200, 409], `개시가 200 도 409 도 아니다: ${await opened.text()}`).toContain(
    opened.status(),
  );
  await api.dispose();

  expect(count('operation_sessions', `store_id = '${DEV_STORE_ID}'`)).toBeGreaterThan(0);

  // ── 점주 화면에도 보이는가 (막 2-3)
  // ⚠️ **`/ops/checklist-status` 는 집계·목록이지 항목 화면이 아니다**(2026-08-24 실측 —
  //    항목 이름을 여기서 찾다가 20초 타임아웃). 발표자도 **목록에서 한 번 더 눌러야**
  //    항목이 나온다. 대본이 그 걸음을 빠뜨리면 무대에서 빈 화면을 보게 된다.
  await selectStore(page, DEV_STORE_ID);
  await page.goto('/ops/checklist-status');
  const sessions = page.getByRole('region', { name: '점검 세션' });
  await expect(sessions, '점검 세션 목록이 없다').toBeVisible({ timeout: 20_000 });
  await sessions.getByRole('link', { name: new RegExp(seoulToday()) }).first().click();
  await expect(page.getByText('마감 사진 제출').first(), '점검 상세에 항목이 없다').toBeVisible({
    timeout: 20_000,
  });

  // 🔴 **점검 항목은 직원 홈에 뜨지 않는다** (실측 2026-08-24). 여기서 직원 화면을 열어
  //    확인했고, 화면은 *"오늘 배정된 항목이 없습니다"* 였다 — 오류가 아니라 빈 목록이다.
  //    `/work` 의 `오늘 할 일` 은 이름이 `operations/daily-status` 인 문을 두드리지만
  //    그 안에서 읽는 표는 **`staff_tasks`** 다(`operations.py:1424`). 점검 세션 항목은
  //    그 표에 들어가지 않는다.
  //    ⚠️ 대본에서 *"점검을 열면 직원 화면에 뜹니다"* 라고 말하면 안 된다. 직원에게
  //    가는 것은 **업무 지시**다 — 그것이 아래 R3b 다.
  const staff = await openStaffWindow(browser, baseURL!);
  try {
    await staff.page.goto('/work');
    await expect(
      staff.page.getByRole('heading', { name: '오늘 할 일' }),
      '직원 홈에 `오늘 할 일` 섹션이 없다',
    ).toBeVisible({ timeout: 20_000 });
    await expect(
      staff.page.getByText('마감 사진 제출'),
      '점검 항목이 직원 홈에 떴다 — 이 리허설이 적어 둔 경계가 낡았다. `daily-status` 가 '
        + '`staff_tasks` 말고 다른 표도 읽게 됐다는 뜻이니 대본의 막 2-3 을 다시 써라.',
    ).toHaveCount(0);
  } finally {
    await staff.context.close();
  }
});

// ─────────────────────────────────────────────────────────────────────────────
// R3b — 직원에게 실제로 가는 것: 업무 지시 [체크 2] · 막 2-3 → 3-2
// ─────────────────────────────────────────────────────────────────────────────

test('R3b [체크 2] 점주가 지시한 업무가 직원 `오늘 할 일` 에 뜬다', async ({
  page,
  browser,
  baseURL,
}) => {
  const TASK = `리허설 마감 청소 ${Date.now()}`;

  await selectStore(page, DEV_STORE_ID);
  await page.goto('/ops/tasks');

  const assignee = page.getByLabel('누구에게');
  await expect(assignee, '배정 대상 선택지가 없다 — R2 가 먼저 돌아야 한다').toBeVisible({
    timeout: 20_000,
  });

  // 🔒 **직원에게** 배정한다. 점주 자신에게 주면 직원 화면에 뜨는지를 못 잰다 —
  //    상류가 `identity.role == 'staff'` 일 때 `assignee_id=%s` 로 좁히기 때문이다.
  const target = assignee.locator('option', { hasText: INVITEE_NAME });
  await expect(target, '합류한 직원이 배정 대상에 없다').toHaveCount(1);
  await assignee.selectOption((await target.getAttribute('value')) ?? '');
  await page.getByLabel('무엇을 할지').fill(TASK);
  await page.getByRole('button', { name: '업무 지시하기' }).click();

  await expect(page.getByText(TASK), '지시가 점주 화면에 나타나지 않았다').toBeVisible({
    timeout: 20_000,
  });
  expect(
    count('staff_tasks', `assignee_id = '${INVITEE_ACTOR_ID}' and title = '${TASK}'`),
    '지시가 실 DB 에 남지 않았다',
  ).toBe(1);

  // ── 그리고 **직원 화면에** 뜬다 ← 이것이 체크 2
  const staff = await openStaffWindow(browser, baseURL!);
  try {
    await staff.page.goto('/work');
    await expect(
      staff.page.getByText(TASK),
      '점주가 지시한 업무가 직원 `오늘 할 일` 에 뜨지 않는다 — 릴레이 ②→③ 이 끊겼다',
    ).toBeVisible({ timeout: 20_000 });
  } finally {
    await staff.context.close();
  }
});

// ─────────────────────────────────────────────────────────────────────────────
// R5b — 막힌 쪽 [체크 3 나머지 절반] · 막 3-3 의 마지막 대사
// ─────────────────────────────────────────────────────────────────────────────

test('R5b [체크 3 · 막힌 쪽] 아무도 안 낸 주는 확정 요청 문이 아예 없다', async ({ page }) => {
  // 🔒 **R4·R5 뒤에 둔다.** 이번 주 주기는 이미 `planning` 을 떠났으므로 지금 `planning`
  //    목록에는 이 새 주기 하나뿐이고, 그래야 초안 폼이 주기 선택을 감춘 채 이것을 고른다
  //    (`planning.length > 1` 일 때만 선택 칸이 뜬다 — `ScheduleAuthoring.tsx:182`).
  await createCycle(page, NEXT_WEEK);
  await fillAssignment(page, NEXT_SHIFT_DAY);
  await page.getByRole('button', { name: '초안 만들기' }).click();
  await expect(page.getByRole('heading', { name: /초안 v1/ })).toBeVisible({ timeout: 20_000 });

  // 🥇 **이 데모의 2번 장면이다.** 직원 제출이 없으면 초안은
  //    `blocking_inputs=['staff_availability']` 로 태어나 `approval_ready=false` 가 되고,
  //    확정 요청 버튼은 **렌더조차 되지 않는다.** 막은 게 아니라 *빠진 걸 아는* 것이다.
  await expect(
    page.getByRole('button', { name: '확정 승인 요청 보내기' }),
    '직원 제출이 없는데 확정 요청 문이 있다 — 막 3-3 의 대사가 성립하지 않는다',
  ).toHaveCount(0);
});

// ─────────────────────────────────────────────────────────────────────────────
// R4 — 직원이 안 내면 점주 버튼이 없다 [체크 3] · 막 3-3
// ─────────────────────────────────────────────────────────────────────────────

/** 배정 한 줄을 채운다. 담당자는 **상류가 준 값**으로 고른다 — 이름을 손으로 적으면 틀린다. */
async function fillAssignment(page: Page, day: string) {
  await page.getByRole('button', { name: '배정 한 줄 추가' }).click();
  const row = page.locator('li.sched-assign-row').first();
  await expect(row).toBeVisible();
  const assignee = row.locator('select');
  const invitee = assignee.locator('option', { hasText: INVITEE_NAME });
  await expect(invitee, '합류한 직원이 배정 대상에 없다 — R2 가 먼저 돌아야 한다').toHaveCount(1);
  await assignee.selectOption((await invitee.getAttribute('value')) ?? '');
  await row.getByPlaceholder('날짜').fill(day);
  await row.getByPlaceholder('시작').fill('09:00');
  await row.getByPlaceholder('끝').fill('18:00');
  await row.getByPlaceholder('휴게(분)').fill('60');
}

/** 주기를 만든다. 🔒 `planning` 주기가 **하나일 때만** 초안 폼이 주기 선택을 감춘다. */
async function createCycle(page: Page, week: string) {
  await selectStore(page, DEV_STORE_ID);
  await page.goto('/ops/schedule');
  await expect(page.getByRole('heading', { name: '근무표 작성' })).toBeVisible({ timeout: 20_000 });
  await page.getByLabel('어느 주를 만들까요').selectOption(week);
  await page.getByRole('button', { name: '근무 주기 만들기' }).click();
  await expect(page.getByText(`${week} 주`).first()).toBeVisible({ timeout: 20_000 });
}

test('R4 [체크 3 · 열린 쪽] 직원이 근무 가능을 내면 확정 요청 문이 나타난다', async ({
  page,
  browser,
  baseURL,
}) => {
  await createCycle(page, WEEK);

  // ── 직원이 먼저 낸다.
  // 🔴 **순서를 바꿀 수 없다** (실측 2026-08-24). 초안을 만들면 주기가 `planning` 을 떠나고
  //    (`schedule_cycle_cas_only` 0068 이 `planning → draft_ready → confirmed` 를 **단방향**
  //    으로 강제한다) 직원 입력 목록은 `status='planning'` 만 담는다(`schedules.py:3148`).
  //    즉 *"초안을 만들어 버튼이 없는 걸 보여준 뒤 직원이 낸다"* 는 **한 주 안에서 불가능**
  //    하다. 막힌 쪽은 아래 R5b 가 **다음 주 주기**로 따로 보여준다.
  const staff = await openStaffWindow(browser, baseURL!);
  try {
    await staff.page.goto('/work/schedule');
    await expect(
      staff.page.getByRole('heading', { name: '근무 가능 입력' }),
      '입력 창이 없다 — `planning` 주기를 못 찾았거나 직원이 이 매장 소속이 아니다',
    ).toBeVisible({ timeout: 20_000 });

    await staff.page.getByLabel(`${SHIFT_DAY} 근무 가능 여부`).selectOption('available');
    await staff.page.getByRole('button', { name: '근무 가능 입력 내기' }).click();
    await expect(staff.page.getByText('근무 가능 입력을 냈습니다')).toBeVisible({ timeout: 20_000 });
  } finally {
    await staff.context.close();
  }

  // ── 그러고 나서 점주가 초안을 만든다.
  await selectStore(page, DEV_STORE_ID);
  await page.goto('/ops/schedule');
  await fillAssignment(page, SHIFT_DAY);
  await page.getByRole('button', { name: '초안 만들기' }).click();

  await expect(
    page.getByText('확정 가능'),
    '초안이 확정 불가다 — 직원 제출이 배정 시간을 덮지 못했을 가능성이 높다',
  ).toBeVisible({ timeout: 20_000 });
  await expect(
    page.getByRole('button', { name: '확정 승인 요청 보내기' }),
    '직원이 냈는데도 확정 요청 문이 없다',
  ).toBeVisible();
});

// ─────────────────────────────────────────────────────────────────────────────
// R5 — 요청자는 자기 요청을 승인할 수 없다 [체크 4] · 막 4-1
// ─────────────────────────────────────────────────────────────────────────────

test('R5 [체크 4] 확정 요청을 낸 점주에게 그 요청이 검토함에 뜨지 않는다', async ({ page }) => {
  await selectStore(page, DEV_STORE_ID);
  await page.goto('/ops/schedule');

  const request = page.getByRole('button', { name: '확정 승인 요청 보내기' });
  await expect(request, '확정 요청 문이 없다 — R4 가 먼저 돌아야 한다').toBeVisible({
    timeout: 20_000,
  });
  await request.click();

  // 🔒 **화면이 정직하게 말한다.** 이 문구가 대본 막 3-3 의 마지막 대사 근거다.
  await expect(page.getByText('아직 승인 검토함에는 올라가지 않았습니다')).toBeVisible({
    timeout: 20_000,
  });

  expect(count('schedule_approval_preparations'), '확정 준비가 만들어지지 않았다').toBeGreaterThan(
    0,
  );

  // ── 그리고 점주 검토함에는 자기 요청이 없다.
  await page.goto('/notifications/approvals');
  const mine = count('approval_requests', `requester_actor_id = '${OWNER_ACTOR_ID}'`);
  if (mine > 0) {
    await expect(
      page.getByText('근무표'),
      `요청자 본인에게 자기 확정 요청이 노출됐다 — 4-eyes 가 깨졌다 (approval_requests ${mine}행)`,
    ).toHaveCount(0);
  }
});

// ─────────────────────────────────────────────────────────────────────────────
// R6 — 계정이 섞이지 않는다 [체크 5]
// ─────────────────────────────────────────────────────────────────────────────

test('R6 [체크 5] 점주 창과 직원 창이 서로의 화면을 열지 못한다', async ({
  page,
  browser,
  baseURL,
}) => {
  // 점주가 직원 화면을 열면 **고장이 아니라 설명**을 본다.
  await page.goto('/work');
  await expect(
    page.getByText('출퇴근은 직원 계정에서만 기록할 수 있습니다'),
    '점주가 직원 화면을 열었을 때 설명 문구가 없다',
  ).toBeVisible({ timeout: 20_000 });

  // 직원이 본사 브리핑을 열면 12곳 문장을 보지 못한다.
  const staff = await openStaffWindow(browser, baseURL!);
  try {
    await staff.page.goto('/today');
    await expect(
      staff.page.getByText(`매장 ${DEMO_STORE_COUNT}곳`),
      '직원 세션이 본사 브리핑의 12곳 문장을 본다 — 범위가 새고 있다',
    ).toHaveCount(0);
  } finally {
    await staff.context.close();
  }
});
