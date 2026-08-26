/**
 * today-briefing — 새 셸의 F01 브리핑과 긴급 인터럽트 (PLAN_49 M4)
 *
 * 보드 자체의 투영 규약(중복 병합·접기)은 `owner-briefing.spec.ts` 가 소유한다.
 * 이 spec 은 **새 셸(`/today`)에 같은 보드가 닿았는지**와 M4 가 새로 더한 것 —
 * 긴급 인터럽트(`42` §3)·자동 종결 투명 노출(L4) — 만 담당한다.
 *
 * briefing upstream 은 서버측 fetch라 브라우저 route 인터셉트가 불가 —
 * E2E_MOCK=1 서버 훅(web/lib/manager-briefing-e2e.ts)이 seed 갈래별 fixture를 반환한다.
 */
import { expect, test } from '../fixtures/seed-state';
import { nameCell, rows } from '../fixtures/table';

test('새 셸에서 브리핑 보드가 그대로 렌더된다', async ({ page, seedTo }) => {
  await seedTo('briefing:approval-pending');
  await page.goto('/today');

  await test.step('셸과 보드가 함께 선다', async () => {
    await expect(page.getByRole('navigation', { name: '주요 메뉴' })).toBeVisible();
    await expect(page.getByRole('heading', { name: '오늘 확인할 운영' })).toBeVisible();
  });

  await test.step('결정 카드가 자기 상세로 이어진다', async () => {
    const decisions = page.getByRole('region', { name: '내 결정이 필요한 일' });
    // 🔒 **이름 칸으로 좁힌다** — 결정 칸 링크도 접근 이름에 케이스 제목을 담는다
    //    (리뷰 A-21). 제목만으로 찾으면 둘이 잡혀 strict mode 위반이 난다.
    await expect(
      nameCell(rows(decisions)).getByRole('link', { name: '성수점 우유 발주 단가 조정 승인' }),
    ).toBeVisible();
  });
});

test('긴급 사고는 진행 중이어도 상단 배너로 침투한다 [42 §3]', async ({ page, seedTo }) => {
  await seedTo('briefing:urgent-incident');
  await page.goto('/today');

  const alert = page.getByRole('alert', { name: /긴급 — 지금 확인이 필요합니다/ });

  await test.step('배너가 보이고 1탭으로 진입한다', async () => {
    await expect(alert).toBeVisible();
    await expect(alert.getByRole('link', { name: '주방 안전 사고 접수' })).toBeVisible();
  });

  await test.step('🔒 신고를 대신하지 않는다고 고지한다', async () => {
    await expect(alert).toContainText('119');
    await expect(alert).toContainText('대신하지 않습니다');
  });

  await test.step('🔒 끌 수 없다 — 배너 안에 버튼이 없다', async () => {
    await expect(alert.getByRole('button')).toHaveCount(0);
  });

  await test.step('🔒 자동 종결을 숨기지 않는다 (L4 투명 노출)', async () => {
    const autoClosed = page.getByRole('region', { name: '자동 종결' });
    await expect(autoClosed).toContainText('5건');
    await expect(autoClosed).toContainText('숨기지 않고');
  });
});

test('긴급이 없으면 배너도 없다 (음성 단언)', async ({ page, seedTo }) => {
  await seedTo('briefing:approval-pending');
  await page.goto('/today');

  // 공허한 통과 방지 — 페이지 자체는 렌더됐다.
  await expect(page.getByRole('heading', { name: '오늘', level: 1 })).toBeVisible();
  await expect(page.getByRole('alert', { name: /긴급 — 지금 확인이 필요합니다/ })).toHaveCount(0);
});

test('자동 종결 값을 모르면 0 이라고 말하지 않는다', async ({ page, seedTo }) => {
  // 🔒 전용 갈래를 쓴다. 백엔드 계약이 이 필드를 **필수**로 만든 뒤(PLAN_53 Phase 2)
  //    일반 갈래는 항상 숫자를 실어 보내므로, 그것으로는 이 fail-safe 에 도달할 수 없다.
  //    도달할 수 없는 방어는 테스트되지 않은 방어다.
  await seedTo('briefing:auto-closed-unknown');
  await page.goto('/today');

  const autoClosed = page.getByRole('region', { name: '자동 종결' });
  await expect(autoClosed).toContainText('확인하지 못했습니다');
  await expect(autoClosed).not.toContainText('0건');
});
