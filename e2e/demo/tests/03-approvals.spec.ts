import { type Locator, expect, test } from '@playwright/test';
import { rows } from '../../fixtures/table';

import { DEMO_PROPOSALS, ROUTES } from '../harness';

/**
 * **S3 — 승인 검토함. 차별점 1번** (`11_시연_시나리오` §1 S3, 2026-09-15 삭제 · 커밋 `4a171237`).
 *
 * 🔴 이 화면의 가치는 목록이 아니라 **버튼 문구**다. "에이전트는 제안만 하고 실행하지
 *    않는다" 를 말로 하면 주장이지만, 버튼에 `실행 없음` 이 박혀 있으면 증거다.
 *    그래서 이 spec 이 지키는 것은 개수가 아니라 **그 다섯 글자**다.
 */

test('S3-① 검토 대기 제안이 목록에 있다', async ({ page }) => {
  await page.goto(ROUTES.approvals);

  await expect(page.getByRole('heading', { name: /검토 대기/ })).toBeVisible();
  for (const title of DEMO_PROPOSALS) {
    await expect(page.getByText(title)).toBeVisible();
  }
});

test('S3-② 🔴 버튼이 "실행 없음" 을 명시한다', async ({ page }) => {
  await page.goto(ROUTES.approvals);

  const adopt = page.getByRole('button', { name: '제안 채택 (실행 없음)' });
  const reject = page.getByRole('button', { name: '제안 반려 (실행 없음)' });

  await expect(adopt.first()).toBeVisible();
  await expect(reject.first()).toBeVisible();
  await expect(adopt).toHaveCount(DEMO_PROPOSALS.length);
});

test('S3-③ 각 제안이 적용 매장과 근거를 밝힌다', async ({ page }) => {
  await page.goto(ROUTES.approvals);

  // 🔒 카드 → 표 (PLAN_55 Phase C2). `article, li, section` 은 표에서 아무것도
  //    맞히지 못한다 — 게다가 `.last()` 라 못 맞혀도 **가장 바깥 컨테이너**를 집어
  //    통과할 수 있었다. 행을 세는 쪽이 무엇을 보는지 분명하다.
  const card = rows(page.getByRole('table', { name: '검토 대기 항목' }))
    .filter({ hasText: DEMO_PROPOSALS[0] });
  await expect(card).toHaveCount(1);
  await expect(card).toContainText('수성점');
  // "채택해도 실행되지 않는다" 를 본문에서도 한 번 더 말한다.
  await expect(card).toContainText(/실제 실행은 하지 않습니다/);
});

/** 한 행의 근거 칸 하나. ⚠️ `hasText: '대기'` 는 다른 칸에도 걸리므로 앞머리로 못박는다. */
function basis(row: Locator, term: string): Locator {
  return row
    .locator('.approval-basis > div')
    .filter({ hasText: new RegExp(`^${term}`) })
    .locator('dd');
}

test('S3-④ 🔴 각 제안이 **결정 근거**를 밝힌다 (PLAN_56 Phase 5)', async ({ page }) => {
  /*
    🔴 이 화면은 **결정하는 자리인데 결정 근거가 없었다**(피드백 P6). 백엔드는 줄마다
       14가지를 보내는데 화면은 7가지만 그렸다 — 언제부터 기다렸는지, 누가 결정해야
       하는지, 사람이 올렸는지 에이전트가 올렸는지가 전부 버려졌다.
  */
  await page.goto(ROUTES.approvals);

  const row = rows(page.getByRole('table', { name: '검토 대기 항목' })).filter({
    hasText: DEMO_PROPOSALS[0],
  });
  await expect(row).toHaveCount(1);

  await expect(basis(row, '올린 주체')).toHaveText('사람이 화면에서 올림');
  await expect(basis(row, '결정 권한')).toHaveText('제안 검토자');
  // 🔒 대기 시간은 방금 시드했으니 분 단위다. 값이 아니라 **모양**을 잰다.
  await expect(basis(row, '접수')).toContainText(/\d+(분|시간|일)째 대기/);
  // 🔒 지문 8자리 — 이것이 "본 것과 같은 것을 승인한다" 를 만든다.
  await expect(basis(row, '근거 지문')).toHaveText(/^[0-9a-f]{8}$/);
});

test('S3-⑤ 🔴 **결정하지 않으면 어떻게 되는지**를 말한다', async ({ page }) => {
  /*
    🔴 계약에 없는 질문이라 아무도 답하지 않았다. 그런데 제안과 실행 승인은
       **답이 다르다** — 하나는 아무 일도 없고 하나는 실행이 멈춘 채 기다린다.
       둘을 같은 말로 적으면 *"승인 안 하면 알아서 되겠지"* 가 된다.
  */
  await page.goto(ROUTES.approvals);

  const row = rows(page.getByRole('table', { name: '검토 대기 항목' })).filter({
    hasText: DEMO_PROPOSALS[0],
  });
  await expect(basis(row, '안 하면')).toHaveText('아무 일도 일어나지 않습니다 — 제안은 그대로 남습니다');
  // 🔒 시연 시드는 제안 2건뿐이다 — 실행 승인 문구가 뜨면 종류를 잘못 읽은 것이다.
  await expect(row).not.toContainText('대기 상태로 남습니다');
});

test('S3-⑥ 🔴 제목과 근거가 **갈라져** 보인다', async ({ page }) => {
  /*
    🔴 제안이 실을 수 있는 자유 문장은 `action_preview` 하나뿐이라, 시드가
       `제목 — 근거` 로 싣고 화면이 가른다. 안 가르면 굵은 글씨 한 덩어리가 되어
       **제목이 어디까지인지 알 수 없다.**
  */
  await page.goto(ROUTES.approvals);

  const row = rows(page.getByRole('table', { name: '검토 대기 항목' })).filter({
    hasText: DEMO_PROPOSALS[0],
  });
  // 제목은 굵게, 근거는 보조줄로.
  await expect(row.locator('b')).toHaveText(DEMO_PROPOSALS[0]);
  await expect(row).toContainText('3개월 평균 대비 12% 올랐습니다');
  // 🥇 양성 대조 — 구분선이 화면에 그대로 남아 있으면 가르지 않은 것이다.
  await expect(row.locator('b')).not.toContainText('—');
});
