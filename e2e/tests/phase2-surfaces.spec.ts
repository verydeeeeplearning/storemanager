import { expect, test } from '../fixtures/seed-state';

test('Phase 2 성장·예측·발주·AgentOps 표면', async ({ page, seedTo }) => {
  await seedTo('phase2-ready');
  // WP3-B 전환: /reviews는 F08 '고객 케이스' LIVE BFF 표면으로 개칭됐다.
  const surfaces = [
    ['/reviews', '고객 케이스'], ['/social', 'SNS 콘텐츠'], ['/campaigns', '고객 캠페인'],
    ['/monitoring', '매장 모니터링'], ['/forecast', '수요·인력 예측'], ['/location', '상권·입지 브리프'],
    ['/orders', '재고·발주 추천'], ['/franchise', '프랜차이즈 로드맵'], ['/tax', '세무 검토 패키지'],
    ['/hq', '본사 운영 대시보드'], ['/agent-ops', 'AgentOps 제어면'],
  ] as const;
  for (const [path, heading] of surfaces) {
    await page.goto(path);
    await expect(page.getByRole('heading', { name: heading })).toBeVisible();
  }
  // WP3-B 전환: /orders는 LIVE BFF 표면이라 구 프로토타입 '발주안 채택 요청' 버튼이 없다.
  // 기존 커버 의도(발주는 자동 실행 없음)는 자동발주 금지 guardrail(음성 단언)로 유지한다.
  await page.goto('/orders');
  await expect(page.getByRole('button', { name: '발주안 채택 요청' })).toHaveCount(0);
  await expect(page.getByText(/자동발주는 제공하지 않습니다/)).toBeVisible();
});

test('문의와 동의는 로컬 제안이 아니라 운영 API 프록시로 기록된다', async ({ page, seedTo }) => {
  await seedTo('phase2-ready');

  await page.goto('/inquiries');
  await page.getByLabel('내용').fill('근태 정정 절차를 확인해 주세요.');
  await page.getByRole('button', { name: /문의 보내기/ }).click();
  await expect(page.getByRole('status')).toContainText('문의가 담당 역할의 검토함에 접수되었습니다.');
  await expect(page.getByLabel('내용')).toHaveValue('');
  await page.getByRole('button', { name: '내 문의 요청' }).click();
  const inquiryList = page.getByRole('region', { name: '내 문의 목록' });
  await expect(inquiryList).toContainText('근태 정정 절차 확인');
  await expect(page.getByRole('status')).toContainText('내 문의 1건을 불러왔습니다.');

  await page.goto('/consent');
  const location = page.getByRole('button', { name: /위치 동의함/ });
  await location.click();
  await expect(page.getByRole('status')).toContainText('위치 동의가 철회되었습니다.');
  await expect(page.getByRole('button', { name: /위치 동의 안 함/ })).toBeVisible();
});

test('ops Run inspector는 redacted 집계만 읽기 전용으로 표시한다', async ({ page, seedTo }) => {
  await seedTo('phase2-ready');

  // ManagerBriefingSurface 전환(PLAN_40C F01-P1): /owner·/hq는 더 이상 Run inspector를
  // 렌더하지 않는다(홈 표면은 owner-briefing.spec.ts 담당). 잔여 위젯이 섞이면 실패.
  for (const path of ['/owner', '/hq']) {
    await page.goto(path);
    await expect(page.getByRole('group', { name: '읽기 전용 Run inspector' })).toHaveCount(0);
  }

  await page.goto('/agent-ops');
  const inspector = page.getByRole('group', { name: '읽기 전용 Run inspector' });
  await expect(inspector).toBeVisible();
  await expect(inspector.getByRole('table', { name: '최근 Run 메타데이터' })).toBeVisible();
  await expect(inspector.getByRole('button')).toHaveCount(0);
  await expect(inspector.getByRole('row', { name: /RUN 01 MON-03 완료 기록됨/ })).toBeVisible();
  await expect(inspector.getByLabel('R3 승인 2건')).toBeVisible();
  await expect(inspector.getByLabel('Outbox 대기 1건')).toBeVisible();
  await expect(inspector.getByRole('region', { name: 'Canary와 승급 상태' })).toContainText('MON-03');
  await expect(inspector.getByRole('region', { name: 'Canary와 승급 상태' })).toContainText('통과');
  // 🔴 이 칸은 오래 백엔드에서 하드코딩된 `null` 이었다(PLAN_60 P5.3). 숫자가 보이는지까지
  //    확인한다 — 집계가 없으면 '집계 없음' 이 뜨고, 그것은 '0원' 과 다른 말이어야 한다.
  await expect(page.getByText('1,240원', { exact: true })).toBeVisible();
  await expect(page.getByText('run:demo-001', { exact: true })).toHaveCount(0);
  await expect(page.getByText('11111111-1111-1111-1111-111111111111', { exact: true })).toHaveCount(0);
  await expect(page.getByText('candidate:private-v18', { exact: true })).toHaveCount(0);
  await expect(page.getByText('model:private-v18', { exact: true })).toHaveCount(0);
});
