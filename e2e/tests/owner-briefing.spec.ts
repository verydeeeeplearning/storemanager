/**
 * owner-briefing — 점주/본사 Manager Briefing 보드 (e2e/specs/owner-briefing.md)
 * p8e2(2026-10-11, 사용자 결정): `[surface]` 키 `owner` 를 걷어내 시작 경로를 `/hq` 로 옮겼다.
 * `/hq` 는 같은 `BriefingBoard` 와 같은 서버 로더(`loadManagerBriefing`)를 쓰므로 보드 단언은 그대로다.
 * ⚠️ Playwright 로 아직 실행하지 않았다(작성만). 통합 담당이 실행해 확인한다.
 * PLAN_40C §F01-P1 표면 센서: 카드 1개/중복 0/summary 1줄/정직한 비가용까지만 담당.
 * dedupe·folding projection 불변식의 정본은 pytest(test/integration/test_briefing_projection_pg.py).
 * briefing upstream은 서버측 fetch라 브라우저 route 인터셉트가 불가 — E2E_MOCK=1 서버 훅
 * (web/lib/manager-briefing-e2e.ts)이 seed 갈래(briefing:*)별 고정 fixture를 반환한다.
 */
import { expect, test } from '../fixtures/seed-state';
import { nameCell, rows } from '../fixtures/table';

const BOARD = '오늘 확인할 운영';
const DECISIONS = '내 결정이 필요한 일';
const IN_PROGRESS = '자동으로 처리 중';

test('pending approval 1건은 briefing 카드 1개로 렌더되고 승인 검토로 이어진다', async ({ page, seedTo }) => {
  await seedTo('briefing:approval-pending');
  await page.goto('/hq');

  const board = page.getByRole('region', { name: BOARD });
  const decisions = page.getByRole('region', { name: DECISIONS });
  // 🔒 카드 → 표 (PLAN_55 Phase C1). `getByRole('row')` 는 머리 행도 세므로 본문만 집는다.
  const card = rows(decisions);

  await test.step('본사 대시보드 제목과 보드 헤더에 신선도 라벨과 기준 시각이 보인다', async () => {
    await expect(page.getByRole('heading', { name: '본사 운영 대시보드', level: 1 })).toBeVisible();
    await expect(board).toBeVisible();
    await expect(board.getByText(/최신 자료 · 기준 /)).toBeVisible();
  });

  await test.step('결정 필요 카드가 정확히 1개다', async () => {
    await expect(card).toHaveCount(1);
    // 🔒 **이름 칸으로 좁힌다.** 결정 칸의 링크도 접근 이름에 케이스 제목을 담게
    //    됐으므로(리뷰 A-21) 제목만으로 찾으면 둘이 잡힌다 — 그 실패는 strict mode
    //    위반이라 *"링크가 안 보인다"* 처럼 읽힌다.
    await expect(
      nameCell(card).getByRole('link', { name: '성수점 우유 발주 단가 조정 승인' }),
    ).toBeVisible();
    await expect(card.getByText('이번 주 마진이 1.2%p 낮아질 수 있어 발주 단가 조정이 필요합니다.')).toBeVisible();
    // 🔒 `근거 N건` 은 문장 끝에 붙어 있다가 **자기 열**로 나갔다 (PLAN_55 Phase C1).
    //    12개 매장을 횡으로 훑는 화면에서 문장 속 숫자는 세로로 비교되지 않는다.
    //    문장과 숫자를 **둘 다** 본다 — 한쪽만 보면 다른 한쪽이 사라져도 초록이다.
    await expect(card.getByText('Agent가 원가 상승을 감지하고 대체 발주안을 준비했습니다')).toBeVisible();
    await expect(decisions.getByRole('columnheader', { name: '근거' })).toBeVisible();
    await expect(card.getByRole('cell', { name: '3건' })).toBeVisible();
  });

  await test.step('카드 제목은 보드 전체에서 1회만 나타난다 (중복 카드 없음)', async () => {
    await expect(board.getByText('성수점 우유 발주 단가 조정 승인')).toHaveCount(1);
  });

  await test.step('실행 상태·status_basis·승인 검토 액션이 보인다', async () => {
    // 계약 어휘(ExecutionStatus 'not_executed')를 **사람 말로** 표시한다
    // (`web/lib/case-labels.ts`). 계약값 자체는 그대로이고 라벨만 붙는다. 매핑에 없는
    // 값은 원문이 그대로 나오므로 새 enum 이 조용히 숨지 않는다.
    await expect(card.getByText('아직 실행 안 함')).toBeVisible();
    // 🔴 `근거: 승인 기록`(StatusBasis)은 **카드 앞면에서 뺐다**. 사용자에게 의미가
    //    없는 개발자용 감사 정보라 카드가 한 번에 여섯 가지를 말하게 만들고 있었다.
    //    상세 화면(`ManagerCaseDetailSurface` 의 `상태 근거`)은 계속 표시한다.
    await expect(card.getByText('근거: 승인 기록')).toHaveCount(0);
    await expect(card.getByRole('link', { name: '승인 검토' })).toBeVisible();
  });

  await test.step('미실행 초안은 자동 처리로 세지 않고 별도 확인 영역에 유지한다', async () => {
    // 🔒 셀렉터를 `dl.briefing-counts` 구조에서 `.stat` 으로 옮겼다(PLAN_55 Phase 3).
    //    구조 이름을 고정하면 프리미티브로 옮길 때마다 **규칙은 지켜지는데 센서만** 빨개진다.
    const counts = page.locator('.stats .stat');
    await expect(counts.filter({ hasText: /^지금 볼 일/ })).toContainText(/지금 볼 일\s*1/);
    await expect(counts.filter({ hasText: /^자동 처리 중/ })).toContainText(/자동 처리 중\s*0/);
    await expect(counts.filter({ hasText: /^관리 매장/ })).toContainText(/관리 매장\s*1/);
    await expect(rows(page.getByRole('region', { name: IN_PROGRESS }))).toHaveCount(0);
    const waiting = page.getByRole('region', { name: '준비·응답·결과 확인' });
    await expect(rows(waiting)).toHaveCount(1);
    await expect(nameCell(rows(waiting)).getByRole('link', { name: '연남점 고객 문의 답변 초안 작성 중' })).toBeVisible();
    await expect(waiting.getByText('아직 실행 안 함')).toBeVisible();
  });

  await test.step('승인 검토 클릭 → 새 셸 승인함 이동 (승인 실행은 owner-approval-shell flow 담당)', async () => {
    await card.getByRole('link', { name: '승인 검토' }).click();
    // 🔒 (구 셸 `/approvals` 는 PLAN_70 GS 에서 삭제됐다 — 단언은 그대로 둔다.)
    //    `/\/approvals$/` 로 두면 구 셸 `/approvals` 와 새 셸 `/notifications/approvals` 를
    //    **둘 다 통과시킨다** — 이동을 검증하지 못하는 단언이다. 경로 전체를 고정한다.
    await expect(page).toHaveURL(/\/notifications\/approvals$/);
  });
});

test('같은 case의 run+outbox technical event는 카드 1개에 근거로 합산된다', async ({ page, seedTo }) => {
  await seedTo('briefing:run-outbox-same-case');
  await page.goto('/hq');

  const board = page.getByRole('region', { name: BOARD });

  await test.step('해당 사안 카드가 보드 전체(결정+진행 중)에서 정확히 1개다', async () => {
    await expect(board.getByText('잠실점 소모품 발주 접수 확인 진행')).toHaveCount(1);
    await expect(rows(board)).toHaveCount(1);
  });

  await test.step('두 event가 근거 건수로 합산 반영된다 (N≥2, 카드 분리 없음)', async () => {
    // 🔒 열 머리(`근거`)와 칸(`2건`)은 가로로 떨어져 있다 — 합친 문자열로는 잡힐 수 없다.
    await expect(board.getByRole('columnheader', { name: '근거' })).toBeVisible();
    await expect(rows(board).getByRole('cell', { name: '2건' })).toBeVisible();
  });

  await test.step('technical event 식별자(run:·outbox:)가 노출되지 않는다', async () => {
    await expect(board.getByText(/run:|outbox:/)).toHaveCount(0);
  });
});

test('정상 20건은 알림 20개가 아니라 summary 1줄로 접힌다', async ({ page, seedTo }) => {
  await seedTo('briefing:normal-folded');
  await page.goto('/hq');

  const board = page.getByRole('region', { name: BOARD });

  await test.step('결정·진행 섹션은 빈 상태 문구만 보인다', async () => {
    await expect(
      page.getByRole('region', { name: DECISIONS }).getByText('지금 결정할 일은 없습니다.'),
    ).toBeVisible();
    await expect(
      page.getByRole('region', { name: IN_PROGRESS }).getByText('지금 처리 중인 일은 없습니다.'),
    ).toBeVisible();
  });

  await test.step('정상 요약이 보드 상단 1줄로 접힌다', async () => {
    // 🔴 이 문장은 원래 **화면 맨 아래 작은 글씨**였다(`정상 운영은 한 줄로 접었습니다`).
    //    제품이 파는 주장이라 헤더 바로 아래로 올렸고, 우리 쪽 사정이 아니라 사용자
    //    쪽 문장으로 바꿨다.
    await expect(board.getByText(/매장 \d+곳 모두 정상입니다\./)).toBeVisible();
    // 🔴 **얼마나 줄였는지를 화면이 처음으로 말한다** (PLAN_54 C1 Phase 1).
    //    종전 문구(`정상 항목은 접어 뒀습니다`)는 *무엇을* 접었는지 말하지 않았다 —
    //    제품이 파는 주장이 "볼 것을 줄여 준다" 인데 그 크기를 한 번도 보여주지 않았다.
    await expect(
      board.getByText(/덜 급한 결정 3건 · 정상 매장 2곳 · 관측 지표 20개를 접어 뒀습니다/),
    ).toBeVisible();
  });

  await test.step('보드 전체 카드 수 = 0 (정상 건이 카드로 펼쳐지지 않음)', async () => {
    await expect(rows(board)).toHaveCount(0);
  });
});

test('briefing 비가용이면 정직한 비가용 상태만 렌더한다 (음성 단언)', async ({ page, seedTo }) => {
  await seedTo('briefing:unavailable');
  await page.goto('/hq');

  await test.step('비가용 status 섹션이 보인다', async () => {
    const unavailable = page
      .getByRole('status')
      .filter({ hasText: '실시간 운영 브리핑 연결을 기다리고 있어요' });
    await expect(unavailable).toBeVisible();
    await expect(
      unavailable.getByText('정적 예시 수치를 운영 사실처럼 표시하지 않습니다.'),
    ).toBeVisible();
  });

  await test.step('보드·카드·정적 예시 지표가 렌더되지 않는다', async () => {
    await expect(page.getByRole('region', { name: BOARD })).toHaveCount(0);
    await expect(rows(page.locator('body'))).toHaveCount(0);
    // 구 프로토타입 정적 지표가 운영 사실처럼 섞여 나오면 실패 (PLAN_40C).
    await expect(page.getByRole('region', { name: '핵심 지표' })).toHaveCount(0);
  });
});
