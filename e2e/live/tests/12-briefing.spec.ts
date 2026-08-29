import { expect, test } from '@playwright/test';

/**
 * 브리핑이 실 백엔드에서 **실제로 그려지는가** (진단 A9 후속 · 2026-08-29).
 *
 * ## 🔴 왜 이 파일이 생겼나 — 40 passed 인데 서버가 296번 터지고 있었다
 *
 * 마이그레이션 하나가 `storeos_live` 에 안 들어간 상태로 `e2e:live` 를 돌렸더니
 * 서버 로그에 `psycopg.errors.UndefinedColumn: column note.title does not exist` 가
 * **296번** 찍혔는데 스위트는 **40 passed** 였다.
 *
 * 🔒 원인은 단순했다: **`/today` 를 여는 live spec 이 하나도 없었다.** 제품의 정문이
 *    무검증이라, 브리핑이 500 을 내도 아무 spec 이 그것을 밟지 않는다.
 *
 * ⚠️ 그리고 화면은 **조용히 저하**된다 — `BriefingBoard` 가 `briefing === null` 이면
 *    *"실시간 운영 브리핑 연결을 기다리고 있어요"* 를 그린다. 그것은 옳은 저하이지만,
 *    사람이 안 보면 *"기다리는 중"* 과 *"백엔드가 깨졌다"* 가 같은 화면이다
 *    ([[red-gate-hides-defects]] 의 사촌: 실패가 정상 문구를 입는다).
 *
 * ## 이 파일이 잡는 것
 *
 * 브리핑 조립은 `graph_runs`·`approval_requests`·`outbox`·`driver_calls`·
 * `notification_deliveries`·`store_metrics` 를 한 질의로 엮는다. 그중 **하나라도**
 * 스키마가 어긋나면 여기서 저하 문구가 뜬다 — 즉 이 spec 하나가 그 표들의 배선을
 * 통째로 지킨다.
 */

test('브리핑이 실 백엔드에서 그려진다 — 저하 문구가 아니다', async ({ page }) => {
  await page.goto('/today');

  // 🔒 **저하 문구를 먼저 본다.** 뒤 단언이 먼저 실패하면 이유가 "요소가 없다" 로만
  //    보이고, 그것은 백엔드가 깨진 것과 화면이 바뀐 것을 구별하지 못한다.
  await expect(
    page.getByRole('status', { name: '브리핑 연결 상태' }),
    '브리핑이 저하 상태다 — 실 백엔드 질의가 실패했거나 마이그레이션이 안 들어갔다',
  ).toHaveCount(0, { timeout: 20_000 });

  const board = page.getByRole('region', { name: '오늘 확인할 운영' });
  await expect(board, '브리핑 보드가 없다').toBeVisible({ timeout: 20_000 });

  // 🔒 자동 종결 수는 브리핑이 **실제로 왔을 때만** 숫자가 된다. 못 읽으면 화면이
  //    *"확인하지 못했습니다"* 로 바뀌므로, 이 문구의 부재가 조립 성공의 증거다.
  await expect(
    page.getByText('자동 종결 건수를 확인하지 못했습니다.'),
    '브리핑을 못 읽었다 — 상류 질의를 확인하라',
  ).toHaveCount(0);
});
