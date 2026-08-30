import { expect, test } from '@playwright/test';

import { LIVE_API_PORT, liveStoreName, probeOperations, probeStore, seedStore } from '../harness';

/**
 * F02 점검 · 업무 지시 관통 + 다점포 (PLAN_54 C5 Phase 7).
 *
 * ## 🔴 관통의 첫 두 걸음에는 화면이 없다
 *
 * C5 는 점검 세션의 **목록 → 상세 → 면제·재배정 → 증빙**을 다 열었다. 그런데 그 앞의 두
 * 걸음, **점검 템플릿을 만드는 화면**과 **세션을 만드는 화면**은 존재하지 않는다:
 *
 *   · `POST /v1/operations/templates`  BFF 있음(`operation-template`) · 화면 **0장**
 *   · `POST /v1/operations/sessions`   BFF 있음(`operation-session`)  · 화면 **0장**
 *
 * 그래서 점주는 오늘 세션을 만들 수 없고, Phase 5 의 빈 상태 문구가 그 사실을 정확히
 * 설명하면서도 갈 곳을 주지 못한다 — *"점검은 템플릿을 만든 뒤 영업일마다 생성됩니다."*
 *
 * 🔒 **그 화면을 여기서 지어내지 않는다.** `SPEC_화면_배선` 의 F02 인벤토리는 조회 2장
 *    (`E3c`·`F2`)뿐이고, PLAN_54 §0·§6-4 가 그 공백을 **설계 범위**로 규정하며 문구·화면
 *    결정을 황동건(기획·UIUX)에게 배치 선행 작업으로 할당해 두었다. 코딩이 대신할 자리가
 *    아니다. 공백 자체는 `test/harness/test_operation_authoring_surface_gap.py` 가 등재한다.
 *
 * ⇒ 이 spec 은 **없는 걸음을 제품 자신의 API 로 심고**(손으로 INSERT 하지 않는다 — 실
 *    검증·실 트리거를 지나야 한다), 화면이 소유한 구간부터 브라우저로 걷는다.
 *
 * ## 🔒 판정은 화면이 아니라 컬럼으로 한다
 *
 * 세션 화면이 "완료" 를 그려도 `operation_session_items.status` 가 그대로면 그것이 바로
 * 잡으려는 결함이다. 그래서 매 걸음 뒤 `probeOperations` 로 실 Postgres 를 되읽는다.
 */

const OTHER_STORE = liveStoreName('main');
const API = `http://127.0.0.1:${LIVE_API_PORT}`;
/** `scripts/run_local_dev_api.DEV_BEARER_TOKEN` — 이 API 가 통과시키는 유일한 토큰. */
const DEV_TOKEN = 'e2e-mock-access-token';
const ITEM_ID = 'fridge-temperature';
const ITEM_LABEL = '냉장고 온도 확인';

/** 오늘(서울). 🔒 UTC 로 자르면 한국 00~09시에 어제가 박혀 세션이 화면에서 사라진다. */
function seoulToday(): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul' }).format(new Date());
}

/**
 * 시드 매장 — **모듈 스코프에서 읽지 않는다.** 그러면 수집 시점에 파이썬 프로브가
 * 돌고, 그것은 `reset` 프로젝트보다 **앞**이다. 다른 spec 들도 전부 테스트 안에서
 * 읽는다(`04`·`05`).
 */
let SEED: ReturnType<typeof seedStore>;
let sessionId = '';
/** 점주의 **인증 주체 id**. 상수로 박지 않고 C5 Phase 6 이 연 문에서 받아 온다. */
let ownerId = '';

test.beforeAll(async ({ playwright }) => {
  SEED = seedStore();
  const api = await playwright.request.newContext({
    baseURL: API,
    extraHTTPHeaders: { authorization: `Bearer ${DEV_TOKEN}` },
  });
  const now = new Date();

  // 🔴 `assigneeId` 는 인증 주체 id 다. 그 값을 알려 주는 문이 C5 Phase 6 이전에는
  //    **하나도 없었다** — 여기서 그 문을 headless 로도 한 번 지난다.
  const members = await api.get(`/v1/control/assignable-members?storeId=${SEED.id}`);
  expect(members.status(), await members.text()).toBe(200);
  const items = (await members.json()).items as { assignee_id: string; is_self: boolean }[];
  ownerId = items.find((item) => item.is_self)?.assignee_id ?? '';
  expect(ownerId, '점주 자신이 배정 대상에 없다').not.toBe('');

  const template = await api.post('/v1/operations/templates', {
    data: {
      storeId: SEED.id,
      operationKind: 'open',
      effectiveFrom: now.toISOString(),
      timezone: 'Asia/Seoul',
      calendarRule: 'business-day',
      items: [
        {
          itemId: ITEM_ID,
          label: ITEM_LABEL,
          requiredRole: 'staff',
          dueOffsetMinutes: 30,
          severityOnMiss: 'critical',
          // 🔒 `acknowledgment` 하나만 요구한다. 사진을 요구하면 이 항목은 화면에서
          //    끝낼 수 없다 — 업로드 HTTP 라우트가 아직 없어서 `evidenceRef` 로 가리킬
          //    객체를 만들 수 없기 때문이다(C5 Phase 4 가 그 사실을 화면에 적는다).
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
      storeId: SEED.id,
      operationKind: 'open',
      businessDate: seoulToday(),
      templateVersion: 1,
      dueAt: new Date(now.getTime() + 3_600_000).toISOString(),
      // 🔒 **점주 자신에게 배정한다.** 브라우저 세션이 점주이고 `_EVIDENCE_ROLES` 에
      //    owner 가 있으므로, 한 사람이 걸을 수 있는 가장 짧은 관통이 된다.
      assignments: [{ itemId: ITEM_ID, assigneeId: ownerId }],
    },
  });
  expect(created.status(), await created.text()).toBe(201);
  sessionId = (await created.json()).data.sessionId;

  await api
    .post(`/v1/operations/sessions/${sessionId}/open?storeId=${SEED.id}`)
    .then(async (response) => expect(response.status(), await response.text()).toBe(200));
  await api.dispose();
});

test('허브 → 점검 목록 → 상세 → 증빙까지 끊기지 않는다 [C5 관통]', async ({ page }) => {
  // 🔴 Phase 5 이전에는 이 링크가 **0건**이었다 — 세션 화면은 주소를 직접 쳐야 도달했다.
  await page.goto('/ops/checklist-status');
  const list = page.getByRole('region', { name: '점검 세션' });
  await expect(list, '점검 목록이 허브 심화 화면에 없다').toBeVisible({ timeout: 15_000 });

  await list.getByRole('link', { name: new RegExp(seoulToday()) }).click();
  await expect(page).toHaveURL(new RegExp(`/ops/sessions/${sessionId}$`));

  // 🔒 "하지 않은 것" 과 "증빙이 오지 않은 것" 을 다르게 적는다.
  await expect(page.getByText(ITEM_LABEL)).toBeVisible();
  await expect(page.getByText('증빙 없음')).toBeVisible();

  const before = probeOperations(SEED.id);
  expect(before.sessions.open ?? 0, '세션이 개시 상태로 서 있지 않다').toBe(1);
  expect(before.items.missing ?? 0, '항목이 미제출 상태가 아니다').toBe(1);

  await page.getByRole('button', { name: '확인했습니다' }).click();

  // 🔒 화면이 바뀐 것만으로는 부족하다. 컬럼을 되읽는다.
  await expect(page.getByText('완료')).toBeVisible({ timeout: 15_000 });
  const after = probeOperations(SEED.id);
  expect(after.items.done ?? 0, `증빙을 냈는데 항목이 완료가 아니다: ${JSON.stringify(after)}`).toBe(
    1,
  );
  expect(after.items.missing ?? 0).toBe(0);

  // 🔴 **마지막 항목이 들어오면 세션이 스스로 다음 단계로 간다** (실측 2026-08-23).
  //    처음엔 `open` 에 머무를 줄 알고 단언했다가 이 자리에서 빨개졌다 — 제품이 옳고
  //    내 기대가 틀렸다. 그 전이는 화면 어디에도 안 적혀 있으므로 여기서 못박는다:
  //    점검이 "제출 받는 중" 에서 "판정 중" 으로 넘어간 것이고, 그 뒤 면제·예외 판정이
  //    붙는다. 이 값이 다시 `open` 이 되면 항목을 다 내도 세션이 안 닫힌다는 뜻이다.
  expect(after.sessions.assessing ?? 0, `세션이 평가 단계로 넘어가지 않았다: ${JSON.stringify(after.sessions)}`).toBe(1);
  expect(after.sessions.open ?? 0).toBe(0);
});

test('업무 지시가 화면에서 만들어지고 상태가 전진한다 [C5 Phase 6]', async ({ page }) => {
  await page.goto('/ops/tasks');

  // 🔴 이 선택지는 C5 Phase 6 이 연 `/api/assignable-members` 가 채운다. 그전에는
  //    `assigneeId`(인증 주체 id)를 알려 주는 문이 하나도 없어 폼을 만들 수 없었다.
  const assignee = page.getByLabel('누구에게');
  await expect(assignee, '배정 대상 선택지가 없다').toBeVisible({ timeout: 15_000 });

  await page.getByLabel('무엇을 할지').fill('마감 청소 확인');
  await assignee.selectOption(ownerId);
  await page.getByRole('button', { name: '업무 지시하기' }).click();

  await expect(page.getByText('마감 청소 확인')).toBeVisible({ timeout: 15_000 });
  expect(probeOperations(SEED.id).tasks.todo ?? 0, '지시가 DB 에 남지 않았다').toBe(1);

  await page.getByRole('button', { name: '진행 중 표시' }).click();

  await expect(page.getByRole('button', { name: '완료 표시' })).toBeVisible({ timeout: 15_000 });
  const advanced = probeOperations(SEED.id).tasks;
  expect(advanced.in_progress ?? 0, `상태가 전진하지 않았다: ${JSON.stringify(advanced)}`).toBe(1);
  expect(advanced.todo ?? 0).toBe(0);
});

test('🔒 다점포 — 선택한 매장이 무엇을 보여줄지 정한다', async ({ page }) => {
  // 🔴 `stores[0]` 을 쓰면 다점포 점주가 2호점을 영원히 못 본다. 그 실수는 화면이
  //    정상으로 보이기 때문에 눌러 봐도 드러나지 않는다 — 다른 매장의 데이터가
  //    **1호점 것으로** 뜨기 때문이다.
  const other = probeStore(OTHER_STORE);
  expect(other, `${OTHER_STORE} 가 없다 — 02 가 먼저 돌아야 한다`).toBeTruthy();

  await page.goto('/ops/tasks');
  // 쿠키를 심지 않고 **실제 전환 UI** 로 바꾼다(`POST /api/stores/select` 가 서버에서
  // 다시 검증한다). 손으로 심으면 그 검증을 건너뛴 상태를 테스트하는 셈이다.
  await page.getByRole('button', { name: new RegExp(SEED.name) }).click();
  // 🔴 종전에는 `getByRole('option')` 이었다 — PLAN_59 Phase 2 가 스위처의 목록상자 역할을
  //    내리며 그 이름이 사라졌다. 이 스위트는 CI 에 없어 손으로 부르지 않으면 조용하다.
  await page
    .locator('.pos-storepick-list')
    .getByRole('button', { name: new RegExp(OTHER_STORE) })
    .click();
  await expect(page.getByRole('button', { name: new RegExp(OTHER_STORE) })).toBeVisible({
    timeout: 15_000,
  });

  // 🔒 **부재는 오류가 아니다.** 이 매장에는 멤버십이 없으므로 배정 대상이 정말로 0명이다.
  //    그것을 장애 문구로 그리면 점주는 고칠 수 없는 것을 고치려 든다.
  await expect(page.getByText('아직 이 매장에 업무를 받을 사람이 없습니다')).toBeVisible({
    timeout: 15_000,
  });
  await expect(page.getByText('아직 지시한 업무가 없습니다')).toBeVisible();
  await expect(
    page.getByText('불러오지 못했습니다'),
    '부재를 장애로 그리고 있다',
  ).toHaveCount(0);

  await page.goto('/ops/checklist-status');
  await expect(page.getByText('아직 만들어진 점검이 없습니다')).toBeVisible({ timeout: 15_000 });

  // 🥇 **가장 강한 증거는 화면이 아니라 컬럼이다.** 앞 두 테스트가 시드 매장에 남긴 것이
  //    이 매장에는 없어야 한다 — 같은 테넌트인데도.
  const here = probeOperations(other!.id);
  expect(here.tasks, '다른 매장의 업무가 이 매장 것으로 세어졌다').toEqual({});
  expect(here.sessions, '다른 매장의 점검이 이 매장 것으로 세어졌다').toEqual({});

  // ⬜ 양성 대조 — 시드 매장에는 그대로 남아 있다. 이게 없으면 위 두 단언은
  //    "프로브가 아무것도 못 읽는다" 로도 통과한다.
  const seedSide = probeOperations(SEED.id);
  expect(seedSide.tasks.in_progress ?? 0).toBe(1);
  // ⚠️ **수명주기 값을 여기에 박지 않는다.** 이 테스트가 묻는 것은 *"어느 매장 것인가"*
  //    이지 *"어느 단계인가"* 가 아니다. 앞 테스트의 내부 상태에 결속하면, 그 전이가
  //    바뀔 때 다점포 검사가 무관한 이유로 빨개진다(실제로 `open` 을 박았다가 그랬다).
  const seedSessions = Object.values(seedSide.sessions).reduce((sum, n) => sum + n, 0);
  expect(seedSessions, '시드 매장의 점검까지 사라졌다 — 프로브가 아무것도 못 읽는 것이다').toBe(1);
});
