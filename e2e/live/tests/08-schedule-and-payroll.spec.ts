import { expect, test } from '@playwright/test';

import {
  INVITEE_ACCESS_TOKEN,
  LIVE_TICK_TOKEN,
  LIVE_WORKER_PORT,
  probeSchedules,
  seedStore,
} from '../harness';

/**
 * F03 근무표 관통 + F04 급여 어휘 (PLAN_54 C6 Phase 7).
 *
 * ## 이 파일이 처음으로 증명하는 것
 *
 * C6 는 다섯 걸음을 각각 열었다 — 상태 어휘(1)·점주 근태 입구(2)·직원 입력 창(3)·
 * 근무표 작성(4)·확정 승인 배선(5). 다섯 다 유닛과 파서 테스트가 있다. 그런데 **그 다섯이
 * 하나로 이어져 실 Postgres 까지 가는지는 아무도 본 적이 없었다.**
 *
 * 그리고 이 사슬은 특히 잘 끊긴다 — 걸음마다 **주체가 바뀌기** 때문이다:
 *
 *     점주: 주기 만들기 → 직원: 근무 가능 입력 → 점주: 초안 → 점주: 확정 요청
 *
 * 가운데 걸음이 빠지면 초안은 `blocking_inputs=['staff_availability']` 로 태어나고
 * `approval_ready=false` 가 된다. 그러면 확정 요청 버튼은 **아예 렌더되지 않는다** —
 * C6 Phase 5 가 만든 문이 화면에 존재하지 않게 된다. 즉 직원 쪽 걸음을 건너뛴 테스트는
 * 통과하면서 다섯 걸음 중 둘을 검증하지 못한다.
 *
 * ## 🔴 마지막 화살표는 지금 끊겨 있다 — 그것도 여기서 잰다
 *
 *     준비 + run 큐  →  ❓  →  approval_requests 행 (= 검토함에 뜨는 항목)
 *
 * peo01 을 구동할 결정론 경로가 PLAN_44 에서 제거된 뒤 다시 붙지 않았다
 * (`test/harness/test_prepared_decision_consumer.py` 가 그 사실을 들고 있다).
 * 그래서 `approvals` 는 **0 이어야 한다.** 이 단언은 *"안 된다"* 를 고정하는 것이 아니라
 * **배선되는 순간 빨개져서** 이 파일을 고치게 만드는 것이 목적이다.
 *
 * ## 🔒 판정은 화면이 아니라 컬럼으로 한다
 *
 * "확정 요청을 접수했습니다" 는 화면 문구다. 실제로 무엇이 생겼는지는 `probeSchedules` 가
 * 여섯 표를 각각 세어 답한다 — 준비만 생기고 run 이 안 생기는 부분 실패가 가능하므로
 * 합계 하나로는 구별할 수 없다.
 */

test.describe.configure({ mode: 'serial' });

/** 이번 주 월요일(서울). 🔒 주기 표가 `isodow=1` 을 CHECK 로 걸고, 작성 화면도 그것만 준다. */
function seoulMonday(): string {
  const today = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul' }).format(new Date());
  const anchor = Date.parse(`${today}T00:00:00Z`);
  const weekday = (new Date(anchor).getUTCDay() + 6) % 7;
  return new Date(anchor - weekday * 86_400_000).toISOString().slice(0, 10);
}

const WEEK = seoulMonday();
/** 배정할 날 — 주기 주간의 수요일. 월요일을 쓰면 "오늘" 과 겹쳐 읽기 어렵다. */
const SHIFT_DAY = new Date(Date.parse(`${WEEK}T00:00:00Z`) + 2 * 86_400_000)
  .toISOString()
  .slice(0, 10);

let SEED: ReturnType<typeof seedStore>;

test.beforeAll(() => {
  SEED = seedStore();
});

test('출발 상태에는 근무표가 하나도 없다', async () => {
  // 🔒 출발이 0 이어야 아래 1 이 "이번 실행이 만들었다" 를 뜻한다. `>= 1` 로 재면 지난
  //    실행이 남긴 주기 하나가 이번 실행의 무위를 덮는다.
  expect(probeSchedules(SEED.id), '리셋이 근무표 흔적을 지우지 않았다').toEqual({
    cycles: 0,
    drafts: 0,
    availability: 0,
    preparations: 0,
    runs: 0,
    approvals: 0,
    shifts: 0,
    attendance_records: 0,
  });
});

test('점주가 근무 주기를 만들면 직원의 입력 창이 열린다', async ({ page }) => {
  const selected = await page.request.post('/api/stores/select', { data: { storeId: SEED.id } });
  expect(selected.status(), await selected.text()).toBe(200);

  await page.goto('/ops/schedule');
  await expect(page.getByRole('heading', { name: '근무표 작성' })).toBeVisible({ timeout: 15_000 });

  // 🔴 이 화면은 C6 Phase 4 이전에 **초안을 보기만** 했다. BFF 라우트 두 개가 이미
  //    있는데 소비자가 0건이었고, 그 공백이 직원 쪽 입력 창까지 막고 있었다.
  await page.getByLabel('어느 주를 만들까요').selectOption(WEEK);
  await page.getByRole('button', { name: '근무 주기 만들기' }).click();

  await expect(page.getByText(`${WEEK} 주`).first()).toBeVisible({ timeout: 15_000 });
  expect(probeSchedules(SEED.id).cycles, '주기가 DB 에 남지 않았다').toBe(1);
});

test('직원이 근무 가능 입력을 낸다 — 이 걸음이 빠지면 확정 요청 문이 사라진다', async ({
  browser,
  baseURL,
}) => {
  // ⚠️ 이 스위트의 storageState 는 점주다. 근무 가능 입력은 **본인만** 낼 수 있으므로
  //    (`_self_access` 가 `staff.staff_id = actor` 를 JOIN 한다) 컨텍스트를 새로 만들어
  //    `05` 가 합류시킨 직원의 세션을 심는다.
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

    await staff.goto('/work/schedule');
    await expect(
      staff.getByRole('heading', { name: '근무 가능 입력' }),
      '입력 창이 없다 — `planning` 주기를 못 찾았거나 직원이 이 매장 소속이 아니다',
    ).toBeVisible({ timeout: 15_000 });

    // 🔒 하루만 "가능" 으로 둔다. 그 하루가 아래 배정과 겹쳐야 상류가 근거를
    //    `employee_submission` 으로 올려 준다 — 겹치지 않으면 가용성 위반이 붙는다.
    await staff.getByLabel(`${SHIFT_DAY} 근무 가능 여부`).selectOption('available');
    await staff.getByRole('button', { name: '근무 가능 입력 내기' }).click();

    await expect(staff.getByText('근무 가능 입력을 냈습니다')).toBeVisible({ timeout: 15_000 });
  } finally {
    await context.close();
  }

  expect(probeSchedules(SEED.id).availability, '제출이 DB 에 남지 않았다').toBe(1);
});

test('점주가 초안을 만들면 확정 가능이 되고, 확정 요청 문이 나타난다', async ({ page }) => {
  await page.goto('/ops/schedule');
  await expect(page.getByRole('heading', { name: '근무표 작성' })).toBeVisible({ timeout: 15_000 });

  await page.getByRole('button', { name: '배정 한 줄 추가' }).click();
  const row = page.locator('li.sched-assign-row').first();
  await expect(row).toBeVisible();

  // 🔒 담당자는 **상류가 준 사람**이다(`/api/assignable-members`). 이름을 손으로 적게
  //    하면 사용자는 100% 틀린다 — 그 값은 인증 주체 id 다.
  const assignee = row.locator('select');
  const invitee = assignee.locator('option', { hasText: '라이브 직원' });
  await expect(invitee, '합류한 직원이 배정 대상에 없다 — `05` 가 먼저 돌아야 한다').toHaveCount(
    1,
  );
  await assignee.selectOption((await invitee.getAttribute('value')) ?? '');
  await row.getByPlaceholder('날짜').fill(SHIFT_DAY);
  await row.getByPlaceholder('시작').fill('09:00');
  await row.getByPlaceholder('끝').fill('18:00');
  await row.getByPlaceholder('휴게(분)').fill('60');

  await page.getByRole('button', { name: '초안 만들기' }).click();
  await expect(page.getByRole('heading', { name: /초안 v1/ })).toBeVisible({ timeout: 15_000 });

  const made = probeSchedules(SEED.id);
  expect(made.drafts, '초안이 DB 에 남지 않았다').toBe(1);

  // 🔴 **여기가 사슬이 끊기는 자리다.** 직원 제출이 없으면 초안은
  //    `blocking_inputs=['staff_availability']` 로 태어나 `approval_ready=false` 가 되고,
  //    그러면 아래 버튼은 렌더조차 되지 않는다. 그 실패는 "버튼이 안 보인다" 로만
  //    보이고 원인을 전혀 가리키지 않으므로, 배지를 먼저 확인해 실패를 좁힌다.
  await expect(
    page.getByText('확정 가능'),
    '초안이 확정 불가다 — 직원 제출이 배정 시간을 덮지 못했을 가능성이 높다',
  ).toBeVisible();
});

test('확정 요청은 준비와 run 을 만들지만, 승인 검토함에는 아직 오르지 않는다', async ({
  page,
}) => {
  await page.goto('/ops/schedule');
  const request = page.getByRole('button', { name: '확정 승인 요청 보내기' });
  await expect(request, '확정 요청 문이 없다 — 초안이 확정 가능이 아니다').toBeVisible({
    timeout: 15_000,
  });
  await request.click();

  // 🔴 **`queued` 를 "검토함에 올라갔다" 로 쓰면 안 된다.** 상류의 그 상태 문구가 직접
  //    말한다: *"approval and outbox do not exist yet"*. 처음 이 화면을 만들 때 그것을
  //    성공으로 적었고, 점주는 빈 검토함 앞에서 기다리게 돼 있었다.
  await expect(page.getByText('아직 승인 검토함에는 올라가지 않았습니다')).toBeVisible({
    timeout: 15_000,
  });
  await expect(
    page.getByRole('link', { name: '승인 검토함 열기' }),
    '검토함 링크를 줬다 — 열어 봐야 아무것도 없다',
  ).toHaveCount(0);

  // 🥇 화면 문구가 아니라 컬럼이 답한다. 여섯을 각각 센다 — 준비만 생기고 run 이 안
  //    생기는 부분 실패가 가능하므로 합계 하나로는 구별할 수 없다.
  const after = probeSchedules(SEED.id);
  expect(after.preparations, '확정 준비가 만들어지지 않았다').toBe(1);
  expect(after.runs, '준비는 생겼는데 run 과 묶이지 않았다').toBe(1);
  expect(
    after.approvals,
    '승인 행이 생겼다 — F03 집행 루프가 배선됐다는 뜻이다. 좋은 일이지만 이 파일과 '
      + '`test/harness/test_prepared_decision_consumer.py` 의 서술이 낡았으니 함께 고쳐라. '
      + '그리고 위 화면 단언(“아직 올라가지 않았습니다”)도 그때는 틀린 말이 된다.',
  ).toBe(0);
});

/**
 * `/tick` 은 판정 기준이 아니다 — **DB 가 판정 기준이다** (실측 2026-08-24).
 *
 * 🔴 `/tick` 은 이 매장의 확정 요청과 무관한 두 정기 점검(checkpoint retention ·
 *    golden eval)도 같은 응답에 함께 묶는다. 그 둘이 이 로컬 DB(`storeos_live`)에
 *    없는 테이블을 찾다가 실패하면 `/tick` 전체가 500 을 낸다 — 그런데 내가 보려는
 *    효과(내 run 이 전진했는가)는 그 500 과 **무관하게 이미 커밋돼 있었다**(직접
 *    쿼리로 확인: `graph_runs.status='waiting_approval'`, `approval_requests` 1행).
 *    이 스위트 전체가 "화면 문구가 아니라 컬럼" 을 원칙으로 삼으면서 `/tick` 응답의
 *    HTTP status 를 판정 기준으로 쓰는 것은 그 원칙을 스스로 어기는 것이다 — 그래서
 *    호출은 하되 tick 의 성패는 묻지 않고, 뒤이어 컬럼을 읽는다.
 *
 * 🔴 **`/tick` 은 worker 앱이 소유한다** (PLAN_62 D62-04 · PLAN_70 D-56). 예전에는 api 포트로
 *    쏘았고 404 를 받았는데, 성패를 묻지 않아서 **tick 이 한 번도 돌지 않은 채** 뒤 단언만
 *    빨개졌다. 그래서 성패는 묻지 않되 **호출이 tick 에 닿았는지** 는 확인한다. tick 이 돌았다면
 *    200(정상) 또는 500(`tick_errors`, 위 주석의 정기 점검 실패)이다. 401(토큰 불일치)·404(표면
 *    오류)·503(미설정·드레인)은 tick 이 돌지 않았다는 뜻이다.
 */
async function runTick(page: import('@playwright/test').Page): Promise<void> {
  const response = await page.request.post(`http://127.0.0.1:${LIVE_WORKER_PORT}/tick`, {
    headers: { Authorization: `Bearer ${LIVE_TICK_TOKEN}` },
  });
  expect(
    [200, 500],
    `/tick 이 tick 에 닿지 못했다(HTTP ${response.status()}): ${await response.text()}`,
  ).toContain(response.status());
}

test('🔴 tick 을 굴리면 확정 요청이 검토함에 오른다 — 단 요청한 그 점주에게는 아니다 [M5 Exit ②]', async ({
  page,
}) => {
  // 🔴 이 테스트가 처음 확인하는 것 — 위 테스트의 주석이 적어 둔 "그 화살표는 끊겨
  //    있다" 는 2026-08-24 이전 서술이다. `test/harness/test_prepared_decision_consumer.py`
  //    ·`test_product_workflow_gateway_pg.py` 는 그 화살표(run 큐→검토함)의 배선이
  //    같은 날 되살아났다고 적고 있지만, **그것을 굴리는 `/tick` 호출**을 이 live E2E
  //    스위트가 실제로 해 본 적은 없었다. 여기서 처음 한다.
  const before = probeSchedules(SEED.id);
  expect(before.preparations, '앞 테스트의 확정 요청이 없다').toBe(1);

  await runTick(page);

  const afterTick = probeSchedules(SEED.id);
  expect(afterTick.approvals, 'tick 이 run 을 검토함 노출까지 밀지 못했다').toBeGreaterThanOrEqual(1);

  /**
   * 🔴 **여기서 `shifts` 로 더 가지 않는다 — 갈 수 없는 것이 옳다.**
   *
   * 이 검토함 항목의 `requester_actor_id` 는 방금 "확정 승인 요청 보내기" 를 누른 그
   * 점주(`DEV_ACTOR_ID`) 자신이다. `list_pending` 의 쿼리(`product_approvals.py:266`,
   * `AND approval.requester_actor_id <> %s`)는 요청자 자신을 검토 대상에서 **뺀다** —
   * 만든 사람이 스스로 승인하지 못하게 하는 maker-checker 다. 그리고 이것은 목록만의
   * 방어가 아니다 — `decide()` 를 id 를 알고 직접 불러도 `approval_reader.py:447`
   * (`if str(approval["requester_actor_id"]) == approver.id: ...`)이 같은 규칙을
   * 한 번 더 막는다(defense-in-depth). 즉 **이 라이브 스위트가 가진 단 하나의 점주
   * 정체성으로는 이 승인에 절대 도달할 수 없다** — 그것이 결함이 아니라 설계다.
   *
   * 그래서 여기서는 반대로 증명한다: 검토함에 **뜨지 않는 것**을 확인한다.
   */
  await page.goto('/notifications/approvals');
  const entry = page.getByRole('listitem').filter({ hasText: '근무표 확정' });
  await expect(
    entry,
    '요청한 점주 자신에게 그 요청이 검토 대상으로 보인다 — maker-checker 가 깨졌다',
  ).toHaveCount(0);
});

/**
 * 🔴 **`shifts` 는 이 세션에서 닫지 못했다 — 이유는 결함이 아니라 신원 하나뿐이라서다.**
 *
 * 위 테스트가 증명한 대로, 근무표 확정 승인은 요청자 자신을 제외한다(maker-checker).
 * `shifts` 행(→ M5 Exit ② 의 세 번째 조각)까지 보려면 **두 번째 관리자급 정체성**
 * (store_manager 또는 다른 owner)이 승인해야 한다 — `05` 의 직원 세션은 역할이
 * `staff` 라 `list_pending`/`decide` 둘 다 403 이라 대신할 수 없다.
 *
 * `reset_live_e2e.py._reset_schedules` 도 이 발견으로 전제가 하나 낡았다는 것을 알아
 * 둔다 — 그 함수 주석은 "판정은 늘 `schedule_approval_runtime_links` 를 지나므로
 * 남은 run 은 어떤 단언도 흔들지 못한다" 고 적었는데, 이 파일의 새 테스트는 그 링크
 * 표를 거치지 않고 `approval_requests` 를 직접 읽는다. 그래서 이 스위트를 반복
 * 실행하면 "근무표 확정" 대기 항목이 지워지지 않고 쌓인다(실측: 이 세션에서 3회
 * 실행 후 3행 — 위 테스트는 개수가 아니라 **존재 여부**만 보므로 영향받지 않는다).
 *
 * 다음 세션의 다음 걸음: 이 파일에 두 번째 관리자 세션(`role: 'store_manager'`,
 * 다른 `accessToken`)을 심는 헬퍼를 추가하고, 그 세션으로 승인해 `shifts` 를 끝까지
 * 본다. 그리고 `reset_live_e2e.py` 에 이 두 테이블의 스케줄 관련 행을 지우는 절을
 * 더한다(이 파일의 몫이 아니라 별도로 다룬다).
 */

test('직원이 출근·퇴근을 찍으면 근태 기록이 실 Postgres 에 남는다 [M5 Exit ②]', async ({
  browser,
  baseURL,
}) => {
  // ⚠️ clock-in/out 은 **본인만** — 05 가 합류시킨 직원 세션이 필요하다(위 근무 가능
  //    입력 테스트와 같은 패턴). 점주 세션으로는 백엔드가 403 이다(06 이 그것을 잰다).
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

    await staff.goto('/work');
    await expect(staff.getByRole('button', { name: '출근 찍기' })).toBeVisible({
      timeout: 15_000,
    });
    await staff.getByRole('button', { name: '출근 찍기' }).click();
    await expect(staff.getByText('출근이 기록되었습니다.')).toBeVisible({ timeout: 15_000 });

    await expect(staff.getByRole('button', { name: '퇴근 찍기' })).toBeVisible({
      timeout: 15_000,
    });
    await staff.getByRole('button', { name: '퇴근 찍기' }).click();
    await expect(staff.getByText('퇴근이 기록되었습니다.')).toBeVisible({ timeout: 15_000 });
  } finally {
    await context.close();
  }

  // 🔒 `attendance_records` 는 **퇴근**(clock-out)에서 생긴다 — 출근만으로는 아직
  //    `work_sessions` 한 행일 뿐이다(`operations.py`). 그래서 여기서 처음 1이 된다.
  expect(probeSchedules(SEED.id).attendance_records, '근태 기록이 DB 에 남지 않았다').toBe(1);
});

test('급여 화면은 점주에게 우리말로 말한다 [C6 급여 정직화]', async ({ page }) => {
  await page.goto('/labor');

  // 🔒 상태·차단 사유·경고·검토 상태 네 갈래가 전부 상류 코드였다. 급여는 점주가 가장
  //    불안해하는 화면이라, 금액이 가려진 이유를 못 읽으면 남는 인상은 "고장 났다" 다.
  const panel = page.locator('.content-grid');
  await expect(panel).toBeVisible({ timeout: 15_000 });
  await expect(
    page.getByText('전문가 검수 대기'),
    '상태가 우리말이 아니다 — `completion_language` 대신 영문 코드를 그리고 있다',
  ).toBeVisible({ timeout: 15_000 });

  // 🔴 상류는 "무엇을 하면 열리는지" 를 `available_actions` 로 계속 보내 왔는데 화면이
  //    한 번도 읽지 않았다. 막혔다는 말만 있고 푸는 방법이 없으면 기다릴 수밖에 없다.
  await expect(page.getByText('독립 노무 전문가의 검수 서명을 받으세요.')).toBeVisible();

  // 🔒 **금액이 왜 없는지**를 적는다. LAB-01 은 독립 노무 전문가의 서명 전까지 금액을
  //    내보내지 않는데, 이유가 안 보이면 점주에게는 그냥 고장 난 화면이다.
  await expect(
    page.getByText('독립 노무 전문가의 서명 검수가 아직 없습니다 — 금액은 그전까지 공개하지 않습니다.'),
  ).toBeVisible();

  // 🔒 그리고 실제로 금액이 새지 않는다.
  // ⚠️ `/원$/` 로 재지 않는다 — 그 정규식은 사이드바의 **"직원"** 에 걸린다(실측). 세는
  //    대상은 통화 표기(`1,234,000원`)이고, `krw()` 는 항상 천 단위 구분을 넣는다.
  await expect(page.getByText(/\d{1,3}(?:,\d{3})+원/), '검수 전인데 금액이 보인다').toHaveCount(0);
});
