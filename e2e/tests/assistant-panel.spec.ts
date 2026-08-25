/**
 * 대화 표면의 **레이아웃 불변식** (PLAN_55 Phase 5.C · SPEC v2 §19).
 *
 * 🔴 왜 이 spec 이 따로 생겼나 (실측 2026-08-25). 아래 두 결함이 `pnpm typecheck` ·
 *    웹 유닛 1,493 · `pnpm --dir web build` 를 **전부 통과했다**:
 *
 *      ① 4:3(1024×768)에서 시트가 **좌측 레일을 덮었다** — PoS 에는 하드웨어 뒤로가기가
 *         없어서 홈으로 가는 길이 화면에서 사라지면 사용자가 갇힌다(`AppShell.tsx:4`).
 *         전체화면을 거부한 이유가 정확히 그것인데, 시트로 바꾸며 `width:100vw` 로 둬
 *         **같은 위반을 다시 만들었다.**
 *      ② 결과가 길어지면 **입력이 위로 밀려 사라졌다**(`send.top = -152`).
 *         SPEC §3 은 *"입력 (항상 위)"* 라고 적었는데 패널 전체를 스크롤시켜 그걸 깼다.
 *
 * 🔒 둘 다 요소가 **존재하고 조작도 된다** — `toBeVisible()` 도, 클릭도 통과한다.
 *    잡으려면 **좌표를 재야** 한다(`clipped-layout-passes-every-sensor`).
 *
 * ⚠️ 이 spec 은 답변 내용을 검증하지 않는다. 그건 `AssistantPanel.test.tsx`(유닛 14개)와
 *    백엔드 pytest 가 소유한다. 여기서 재는 것은 **셸 안에서의 기하**뿐이다.
 */
import { expect, test } from '@playwright/test';

/** PoS 4:3 — 가장 좁고, 레일이 아이콘 전용으로 접히는 프리셋. */
const POS_43 = { width: 1024, height: 768 };

async function openPanel(page: import('@playwright/test').Page) {
  await page.goto('/today');
  const entry = page.locator('.asst-entry');
  await expect(entry).toBeVisible();
  await entry.click();
  await expect(page.locator('.asst-panel')).toBeVisible();
}

test('4:3 에서 패널이 좌측 레일을 덮지 않는다', async ({ page }) => {
  await page.setViewportSize(POS_43);
  await openPanel(page);

  const rail = await page.locator('.pos-rail').boundingBox();
  const panel = await page.locator('.asst-panel').boundingBox();
  expect(rail, '레일이 사라졌다 — 셸 자체가 깨졌다').not.toBeNull();
  expect(panel).not.toBeNull();

  // 🔒 패널 좌변 ≥ 레일 우변. 한 픽셀이라도 겹치면 홈 버튼이 가려질 수 있다.
  expect(
    panel!.x,
    `패널(x=${panel!.x})이 레일(우변=${rail!.x + rail!.width})을 덮는다 — ` +
      'PoS 에는 하드웨어 뒤로가기가 없다.',
  ).toBeGreaterThanOrEqual(rail!.x + rail!.width);
});

test('4:3 에서 패널이 헤더를 덮지 않는다', async ({ page }) => {
  await page.setViewportSize(POS_43);
  await openPanel(page);

  const head = await page.locator('.pos-head').boundingBox();
  const panel = await page.locator('.asst-panel').boundingBox();
  // 시트는 아래에서 올라온다 — 화면 제목이 계속 보여야 답과 화면을 함께 읽는다.
  expect(panel!.y).toBeGreaterThanOrEqual(head!.y + head!.height);
});

test('결과가 길어져도 입력이 화면에 남는다', async ({ page }) => {
  await page.setViewportSize(POS_43);
  await openPanel(page);

  const panel = page.locator('.asst-panel');
  // 🔒 결과 영역을 인위적으로 채운다 — 백엔드 없이도 "길어졌을 때"를 만들 수 있다.
  //    실제 답변 내용은 이 spec 의 관심사가 아니다.
  await panel.locator('.asst-result').evaluate((node) => {
    const filler = document.createElement('div');
    filler.style.height = '4000px';
    node.appendChild(filler);
  });

  // 🔴 **길게 만드는 것만으로는 부족하다.** 내용이 넘쳐도 `scrollTop` 은 0 이라 입력이
  //    아직 제자리에 있다 — 첫 판본이 이것 때문에 뮤테이션에 **NO SIGNAL** 이었다
  //    (2026-08-25). 결함은 "넘쳤다"가 아니라 **"넘친 것을 패널이 스크롤한다"** 이므로
  //    실제로 끝까지 밀어 본다. 고쳐진 상태에서는 `overflow:hidden` 이라 아무 일도 없다.
  const scrolled = await panel.evaluate((node) => {
    node.scrollTop = node.scrollHeight;
    return node.scrollTop;
  });
  expect(scrolled, '패널이 스크롤됐다 — 결과 영역만 스크롤해야 한다').toBe(0);

  const box = await panel.boundingBox();
  const send = await panel.locator('.asst-send').boundingBox();
  expect(send, '전송 버튼이 사라졌다').not.toBeNull();
  // 🔒 입력은 패널 **안**에 있어야 한다. 패널 전체를 스크롤시키면 위로 밀려 나간다.
  expect(
    send!.y,
    `전송 버튼(y=${send!.y})이 패널(y=${box!.y}) 밖으로 밀렸다 — 패널이 통째로 스크롤된다.`,
  ).toBeGreaterThanOrEqual(box!.y);
  expect(send!.y + send!.height).toBeLessThanOrEqual(box!.y + box!.height);
});

test('패널 안 어떤 요소도 가로로 잘리지 않는다', async ({ page }) => {
  await page.setViewportSize(POS_43);
  await openPanel(page);

  // 🔒 `scrollWidth - clientWidth` 만으론 못 잡는다 — 잘림(clip)이면 0 이다.
  //    모든 자손의 우변을 뷰포트와 대조한다.
  const clipped = await page.locator('.asst-panel').evaluate((panel) =>
    [...panel.querySelectorAll<HTMLElement>('*')]
      .filter((el) => {
        const r = el.getBoundingClientRect();
        // 표는 자기 안에서 가로 스크롤하는 것이 설계다 — 그 안쪽은 세지 않는다.
        if (el.closest('.tbl-wrap')) return false;
        return r.width > 0 && (r.right > window.innerWidth + 1 || r.left < -1);
      })
      .map((el) => `${el.tagName}.${el.className}`)
      .slice(0, 5),
  );
  expect(clipped, `뷰포트 밖으로 나간 요소: ${clipped.join(', ')}`).toEqual([]);
});

test('입구는 좁은 폭에서도 남는다', async ({ page }) => {
  // 🔒 라벨은 접혀도 **입구 자체는 사라지지 않는다** — 사라지면 기능이 도달 불가다.
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto('/today');
  await expect(page.locator('.asst-entry')).toBeVisible();
  const box = await page.locator('.asst-entry').boundingBox();
  // PoS 조작요소 하한. 장갑 낀 손으로도 눌러야 한다.
  expect(box!.height).toBeGreaterThanOrEqual(44);
});
