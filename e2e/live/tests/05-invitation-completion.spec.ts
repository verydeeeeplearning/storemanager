import { expect, test } from '@playwright/test';

import { INVITEE_ACCESS_TOKEN, probeInvitee, seedStore } from '../harness';

/**
 * 초대 완주 — 링크 발급 → 다른 사람이 수락 → 직원이 **실재하게 된다** (PLAN_54 C4 Phase 2).
 *
 * ## 이 파일이 처음으로 증명하는 것
 *
 * 백엔드는 이미 촘촘하다 — `test_staff_invitations_pg.py` 가 21개로 발급·수락·`staff` 행·
 * 이중수락·만료·취소·타테넌트 충돌을 덮는다. 웹도 컴포넌트·BFF·랜딩 페이지가 다 있다.
 * 그런데 **브라우저로 한 번도 걸어 본 적이 없었고, 걸을 수가 없었다**: 수락은 user-scope
 * 신원을 요구하는데 로컬 진입점이 그것을 주지 않아 요청이 반드시 인증에서 죽었다.
 * 백엔드 21개는 해석기를 직접 주입하므로 그 사실에 대해 아무 말도 하지 않는다.
 *
 * ## 걸음
 *
 *     점주: 구성원 화면 → 초대 링크 만들기 → 링크가 한 번 보인다
 *       → **다른 사람의 세션으로 바꾼다** → 그 링크를 연다 → 이름·생일·입사일·동의
 *       → 합류하기 → `users`·`staff`·`tenant_memberships` 세 행이 생긴다
 *
 * ## 🔒 판정은 화면이 아니라 **세 컬럼**으로
 *
 * "합류했습니다" 는 화면 문구다. `_accept` 는 users → staff → membership 을 순서대로
 * 만들고 **하나만 생기는 부분 실패**가 가능하므로, 합계 하나로는 그것을 구별할 수 없다.
 * 그래서 `probeInvitee()` 가 셋을 각각 센다.
 *
 * 🔴 특히 `staff.staff_id` 는 **인증 actor 와 같은 값이어야 한다.** 다르면 행은 둘 다
 *    생기는데 `schedules._self_access` 의 JOIN 이 비어, 직원은 403 을 보면서 화면에는
 *    "불러오지 못했습니다" 만 뜬다. 그 어긋남은 개수 단언으로는 잡히지 않는다.
 *
 * ## ⚠️ 세션을 바꾼다는 것
 *
 * 이 스위트의 storageState 는 점주다. 수락은 **다른 사람**이어야 하므로 컨텍스트를
 * 새로 만들고 초대받는 사람 세션을 심는다. 같은 사람으로 수락하면 백엔드가
 * `already_in_another_tenant` 로 막고, `users.tenant_id` 는 NOT NULL 단일값이라
 * **되돌릴 수 없다.**
 */

test.describe.configure({ mode: 'serial' });

const INVITEE_NAME = '라이브 직원';
const INVITEE_BIRTH = '1996-04-11';

function hireDate(): string {
  // 미래 입사일은 폼이 막는다(`max={today}`). 서울 날짜로 오늘을 쓴다.
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul' }).format(new Date());
}

test('출발 상태에는 초대받은 사람이 없다', async () => {
  const before = probeInvitee();

  // 🔒 출발이 0 이어야 아래 1 이 "이번 실행이 만들었다" 를 뜻한다. `>= 1` 로 재면
  //    지난 실행이 남긴 행 하나가 이번 실행의 무위를 덮는다.
  expect(before, '리셋이 초대 흔적을 지우지 않았다').toEqual({
    users: 0,
    staff: 0,
    memberships: 0,
    invitations: { pending: 0, accepted: 0 },
  });
});

test('점주가 초대 링크를 만들고, 다른 사람이 그것으로 합류한다', async ({ page, browser, baseURL }) => {
  const store = seedStore();
  expect(store.onboarding_state, '전제 위반: 시드 매장이 활성이 아니다').toBe('STORE_ACTIVE');

  // ── ① 점주가 링크를 만든다 ────────────────────────────────────────────────
  const selected = await page.request.post('/api/stores/select', { data: { storeId: store.id } });
  expect(selected.status(), await selected.text()).toBe(200);

  await page.goto('/settings/members');
  await expect(page.getByRole('heading', { name: /직원 초대/ })).toBeVisible({ timeout: 15_000 });

  await page.locator('#invite-label').fill(INVITEE_NAME);
  await page.getByRole('button', { name: '초대 링크 만들기' }).click();

  // 🔒 링크는 **지금만** 볼 수 있다(저장된 것은 sha256 이라 다시 못 만든다). 그래서
  //    여기서 못 집으면 이 실행은 되돌릴 수 없이 실패한다 — 그 사실이 화면 문구에도 있다.
  const linkField = page.locator('input[readonly]');
  await expect(linkField).toBeVisible({ timeout: 15_000 });
  const link = await linkField.inputValue();
  expect(link, `초대 링크 형태가 아니다: ${link}`).toMatch(/\/invite\/[A-Za-z0-9_-]{16,}$/);

  const issued = probeInvitee();
  expect(issued.invitations, '초대를 만들었는데 대기 중 초대가 없다').toEqual({
    pending: 1,
    accepted: 0,
  });
  expect(issued.staff, '발급만 했는데 직원이 생겼다 — 초대는 아직 수락되지 않았다').toBe(0);

  // ── ② **다른 사람**으로 바꿔 수락한다 ────────────────────────────────────
  const context = await browser.newContext();
  try {
    const invitee = await context.newPage();
    const session = await invitee.request.post(`${baseURL}/api/test/session`, {
      data: {
        email: 'live-invitee@local.test',
        secret: process.env.E2E_TEST_SECRET ?? 'local-only',
        role: 'staff',
        // 🔴 이 한 줄이 "다른 사람" 을 만든다. 빼면 점주 토큰이 실려 수락이
        //    `already_in_another_tenant` 로 막히고, 되돌릴 수 없다.
        accessToken: INVITEE_ACCESS_TOKEN,
      },
    });
    expect(session.ok(), `초대받는 사람 세션 발급 실패 (${session.status()})`).toBeTruthy();

    await invitee.goto(new URL(link).pathname);
    // 🔒 **이름으로 집는다.** 이름 없는 `getByRole('heading')` 은 이 페이지의 h1·h2 둘 다
    //    걸려 strict mode 위반이 되고, 더 나쁘게는 *어떤 갈래가 떴는지* 구별하지 못한다 —
    //    거절·미가용 갈래에도 h1 이 있으므로 "제목이 보인다" 는 아무것도 증명하지 않는다.
    await expect(
      invitee.getByRole('heading', { name: '합류 정보를 확인해 주세요' }),
      '수락 폼이 아니라 다른 갈래가 떴다(미가용·거절·로그인 필요)',
    ).toBeVisible({ timeout: 15_000 });

    await invitee.locator('#join-name').fill(INVITEE_NAME);
    await invitee.locator('#join-birth').fill(INVITEE_BIRTH);
    await invitee.locator('#join-hire').fill(hireDate());
    await invitee.getByRole('checkbox').check();
    await invitee.getByRole('button', { name: '합류하기' }).click();

    // 🔒 **성공하면 화면을 떠난다.** `join()` 은 `window.location.assign('/')` 로 전체
    //    새로고침을 건다 — 토큰에 방금 매장이 실렸으므로 새 토큰을 받아야 직원 화면이
    //    열리기 때문이다. 그래서 "상태 문구가 뜬다" 를 기다리면 **성공했을 때 오히려**
    //    타임아웃이 난다(실측 2026-08-22 — 합류는 됐는데 spec 이 실패했다).
    //    실패했을 때만 그 자리에 남으므로, 여기서 보는 것은 **떠났는가** 다.
    await expect(invitee, '합류 뒤에도 초대 화면에 남아 있다 — 수락이 실패했다').not.toHaveURL(
      /\/invite\//,
      { timeout: 15_000 },
    );
  } finally {
    await context.close();
  }

  // ── ③ 세 행이 **각각** 생겼는가 ──────────────────────────────────────────
  const after = probeInvitee();
  expect(after.users, '`users` 행이 없다 — 수락이 사람을 만들지 못했다').toBe(1);
  expect(after.staff, '`staff` 행이 없다 — 근무표·근태가 이 사람을 찾지 못한다').toBe(1);
  expect(
    after.memberships,
    '`tenant_memberships` 행이 없다 — 인가 근거가 없어 F그룹 전체가 403 이다',
  ).toBe(1);
  expect(after.invitations, '초대가 수락 상태로 넘어가지 않았다').toEqual({
    pending: 0,
    accepted: 1,
  });

  // ── ④ 점주가 **그 사람을 실제로 본다** (PLAN_54 C4 Phase 6) ──────────────
  //
  // 🔴 ③ 까지는 *컬럼*이 생겼다는 증거다. 그런데 2026-08-23 이전에는 그 행이 다 생겨도
  //    점주 화면에는 아무것도 나타나지 않았다 — 명부를 그릴 백엔드가 없어서
  //    `/settings/members` 는 *"아직 조회할 수 없습니다"* 만 적고 있었다. 즉 **DB 는
  //    초록인데 사람은 못 보는** 상태였고, ③ 만으로는 그것이 드러나지 않는다.
  await page.goto('/settings/members');
  const roster = page.getByRole('region', { name: '구성원 명부' });

  await expect(roster.getByText(INVITEE_NAME), '합류한 사람이 명부에 없다').toBeVisible({
    timeout: 15_000,
  });

  // 🔒 **점주 자신도 있어야 한다.** `staff` 를 INNER JOIN 하면 점주가 사라지는데
  //    (가입은 `staff` 행을 만들지 않는다) 그 증상은 오류가 아니라 조용한 결측이다.
  //    ⚠️ "나" 라는 글자를 찾지 않는다 — 한국어에서 그 한 글자는 아무 문장에나 들어 있고,
  //       점주에게 이름이 있으면 그 자리에 이름이 뜬다. **인원수**가 그 사실을 잰다.
  await expect(roster, '명부 인원이 2명이 아니다 — 점주나 합류자 한쪽이 빠졌다').toContainText(
    '2명',
  );
});

test('수락된 초대는 취소되지 않는다', async ({ page }) => {
  // 🔒 취소해도 그 사람은 이미 들어와 있다. 취소 버튼이 성공한 것처럼 보이면 점주는
  //    내보냈다고 믿는다 — 실제로는 계속 접근 가능하다.
  await page.goto('/settings/members');
  await expect(page.getByRole('heading', { name: /보낸 초대/ })).toBeVisible({ timeout: 15_000 });

  const revoke = page.getByRole('button', { name: /취소/ });
  if ((await revoke.count()) > 0) {
    await revoke.first().click();
    await expect(page.locator('.shell-warn')).toContainText('이미 수락된 초대는 취소할 수 없습니다');
  }

  // 🔒 무엇을 눌렀든 사람은 그대로 있어야 한다.
  expect(probeInvitee().memberships, '취소가 멤버십을 지웠다 — 취소는 내보내기가 아니다').toBe(1);
});
