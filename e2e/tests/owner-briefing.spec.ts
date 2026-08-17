/**
 * owner-briefing — 점주/본사 Manager Briefing 보드 (e2e/specs/owner-briefing.md)
 * PLAN_40C §F01-P1 표면 센서: 카드 1개/중복 0/summary 1줄/정직한 비가용까지만 담당.
 * dedupe·folding projection 불변식의 정본은 pytest(test/integration/test_briefing_projection_pg.py).
 * briefing upstream은 서버측 fetch라 브라우저 route 인터셉트가 불가 — E2E_MOCK=1 서버 훅
 * (web/lib/manager-briefing-e2e.ts)이 seed 갈래(briefing:*)별 고정 fixture를 반환한다.
 */
import { expect, test } from '../fixtures/seed-state';

const BOARD = '오늘 확인할 운영';
const DECISIONS = '내 결정이 필요한 일';
const IN_PROGRESS = 'Agent가 진행 중인 일';

test('pending approval 1건은 briefing 카드 1개로 렌더되고 승인 검토로 이어진다', async ({ page, seedTo }) => {
  await seedTo('briefing:approval-pending');
  await page.goto('/owner');

  const board = page.getByRole('region', { name: BOARD });
  const decisions = page.getByRole('region', { name: DECISIONS });
  const card = decisions.getByRole('article');

  await test.step('보드 헤더에 신선도 라벨과 기준 시각이 보인다', async () => {
    await expect(board).toBeVisible();
    await expect(board.getByText(/최신 자료 · 기준 /)).toBeVisible();
  });

  await test.step('결정 필요 카드가 정확히 1개다', async () => {
    await expect(card).toHaveCount(1);
    await expect(card.getByRole('link', { name: '성수점 우유 발주 단가 조정 승인' })).toBeVisible();
    await expect(card.getByText('이번 주 마진이 1.2%p 낮아질 수 있어 발주 단가 조정이 필요합니다.')).toBeVisible();
    await expect(card.getByText(/Agent가 원가 상승을 감지하고 대체 발주안을 준비했습니다 · 근거 3건/)).toBeVisible();
  });

  await test.step('카드 제목은 보드 전체에서 1회만 나타난다 (중복 카드 없음)', async () => {
    await expect(board.getByText('성수점 우유 발주 단가 조정 승인')).toHaveCount(1);
  });

  await test.step('실행 상태·status_basis·승인 검토 액션이 보인다', async () => {
    // 계약(OpenAPI) 어휘로 정합화 — ExecutionStatus 'not_executed' · StatusBasis 'APPROVAL'
    await expect(card.getByText('not_executed')).toBeVisible();
    await expect(card.getByText('근거: APPROVAL')).toBeVisible();
    await expect(card.getByRole('link', { name: '승인 검토' })).toBeVisible();
  });

  await test.step('헤더 카운트가 seed 건수와 일치한다 (결정 1 · 진행 중 1 · 매장 범위 1)', async () => {
    const counts = page.locator('dl.briefing-counts > div');
    await expect(counts.filter({ hasText: /^결정/ })).toHaveText(/결정\s*1/);
    await expect(counts.filter({ hasText: /^진행 중/ })).toHaveText(/진행 중\s*1/);
    await expect(counts.filter({ hasText: /^매장 범위/ })).toHaveText(/매장 범위\s*1/);
  });

  await test.step('승인 검토 클릭 → 새 셸 승인함 이동 (승인 실행은 owner-approval-shell flow 담당)', async () => {
    await card.getByRole('link', { name: '승인 검토' }).click();
    // 🔒 `/\/approvals$/` 로 두면 구 셸 `/approvals` 와 새 셸 `/notifications/approvals` 를
    //    **둘 다 통과시킨다** — 이동을 검증하지 못하는 단언이다. 경로 전체를 고정한다.
    await expect(page).toHaveURL(/\/notifications\/approvals$/);
  });
});

test('같은 case의 run+outbox technical event는 카드 1개에 근거로 합산된다', async ({ page, seedTo }) => {
  await seedTo('briefing:run-outbox-same-case');
  await page.goto('/owner');

  const board = page.getByRole('region', { name: BOARD });

  await test.step('해당 사안 카드가 보드 전체(결정+진행 중)에서 정확히 1개다', async () => {
    await expect(board.getByText('잠실점 소모품 발주 접수 확인 진행')).toHaveCount(1);
    await expect(board.getByRole('article')).toHaveCount(1);
  });

  await test.step('두 event가 근거 건수로 합산 반영된다 (N≥2, 카드 분리 없음)', async () => {
    await expect(board.getByRole('article').getByText(/근거 2건/)).toBeVisible();
  });

  await test.step('technical event 식별자(run:·outbox:)가 노출되지 않는다', async () => {
    await expect(board.getByText(/run:|outbox:/)).toHaveCount(0);
  });
});

test('정상 20건은 알림 20개가 아니라 summary 1줄로 접힌다', async ({ page, seedTo }) => {
  await seedTo('briefing:normal-folded');
  await page.goto('/owner');

  const board = page.getByRole('region', { name: BOARD });

  await test.step('결정·진행 섹션은 빈 상태 문구만 보인다', async () => {
    await expect(
      page.getByRole('region', { name: DECISIONS }).getByText('지금 결정할 일은 없습니다.'),
    ).toBeVisible();
    await expect(
      page.getByRole('region', { name: IN_PROGRESS }).getByText('현재 진행 중인 예외 업무가 없습니다.'),
    ).toBeVisible();
  });

  await test.step('footer 요약 1줄로 접힌다', async () => {
    await expect(board.getByText('정상 운영은 한 줄로 접었습니다.')).toBeVisible();
    await expect(board.getByText(/매장 \d+곳 · 관측 지표 20개/)).toBeVisible();
  });

  await test.step('보드 전체 카드 수 = 0 (정상 건이 카드로 펼쳐지지 않음)', async () => {
    await expect(board.getByRole('article')).toHaveCount(0);
  });
});

test('briefing 비가용이면 정직한 비가용 상태만 렌더한다 (음성 단언)', async ({ page, seedTo }) => {
  await seedTo('briefing:unavailable');
  await page.goto('/owner');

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
    await expect(page.getByRole('article')).toHaveCount(0);
    // 구 프로토타입 정적 지표가 운영 사실처럼 섞여 나오면 실패 (PLAN_40C).
    await expect(page.getByRole('region', { name: '핵심 지표' })).toHaveCount(0);
  });
});

test('/hq 동일 표면 smoke — 본사 대시보드에도 같은 briefing 보드가 렌더된다', async ({ page, seedTo }) => {
  await seedTo('briefing:approval-pending');
  await page.goto('/hq');

  await expect(page.getByRole('heading', { name: '본사 운영 대시보드', level: 1 })).toBeVisible();
  await expect(page.getByRole('region', { name: BOARD })).toBeVisible();
  // 컴포넌트 공유 — 세부 단언은 시나리오 1이 담당한다(과적합 방지).
  await expect(page.getByRole('region', { name: DECISIONS }).getByRole('article')).toHaveCount(1);
});
