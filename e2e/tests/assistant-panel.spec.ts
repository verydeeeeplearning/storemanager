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

/**
 * 패널·입구가 이동 경로(레일 또는 하단 탭바)와 **한 픽셀도 겹치지 않는가**.
 *
 * 🔒 축을 고르지 않는다. 레일은 넓은 프리셋에서 세로 기둥, ≤768px 에서 가로 탭바다 —
 *    "좌변 ≥ 우변" 같은 한 축짜리 부등식은 한쪽 프리셋에서 반드시 틀린 말이 된다.
 */
async function expectNoOverlap(page: import('@playwright/test').Page, at: string) {
  const rail = await page.locator('.pos-rail').boundingBox();
  const panel = await page.locator('.asst-panel').boundingBox();
  const entry = await page.locator('.asst-entry').boundingBox();
  expect(rail, `${at}: 레일이 사라졌다 — 셸 자체가 깨졌다`).not.toBeNull();
  expect(panel, `${at}: 패널이 없다`).not.toBeNull();

  const overlaps = (a: NonNullable<typeof rail>, b: NonNullable<typeof rail>) =>
    a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
  const rect = (b: NonNullable<typeof rail>) =>
    `x=${Math.round(b.x)}..${Math.round(b.x + b.width)} y=${Math.round(b.y)}..${Math.round(b.y + b.height)}`;

  expect(
    overlaps(panel!, rail!),
    `${at}: 패널(${rect(panel!)})이 이동 경로(${rect(rail!)})와 겹친다 — ` +
      'PoS 에도 모바일에도 하드웨어 뒤로가기가 없다.',
  ).toBe(false);
  // 입구도 같은 규칙을 받는다 — 열기 전에 이미 탭 하나를 덮고 있으면 패널을 열 수조차 없다.
  if (entry) {
    expect(
      overlaps(entry, rail!),
      `${at}: 대화 입구(${rect(entry)})가 이동 경로(${rect(rail!)})와 겹친다.`,
    ).toBe(false);
  }
}

test('4:3 에서 패널이 좌측 레일을 덮지 않는다', async ({ page }) => {
  await page.setViewportSize(POS_43);
  await openPanel(page);
  await expectNoOverlap(page, '1024×768');

  const rail = await page.locator('.pos-rail').boundingBox();
  const panel = await page.locator('.asst-panel').boundingBox();
  // 🔒 이 프리셋에서는 축까지 못박는다 — 레일이 세로 기둥이므로 좌변 ≥ 우변이 참이어야 한다.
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

/* ───────────────────────────────────────────────────────────────────────────
   우하단 앵커 (PLAN_58 Phase A1 · 사용자 요구 2026-08-26)

   🔴 **위치만 옮긴다 — 형태는 안 바꾼다.** `AssistantPanel.tsx` 머리말이 우하단을
      거부한 이유는 *원형 버블*이 무엇을 물을 수 있는지 안 알려 주기 때문이다. 라벨을
      단 채로 옮기면 그 성질이 안 생긴다(PLAN_58 §2.3).

   🔒 위 다섯 단언은 **그대로 통과해야 한다.** 우하단 카드는 레일·헤더에서 더 멀어지므로
      약화가 아니라 강화다 — 하나라도 빨개지면 그건 이 이전이 뭔가를 부순 것이다.
   ─────────────────────────────────────────────────────────────────────────── */

/** 두 사각형이 1px 이라도 겹치는가. */
function overlaps(a: { x: number; y: number; width: number; height: number }, b: typeof a) {
  return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
}

test('입구가 우하단 사분면에 앵커된다', async ({ page }) => {
  await page.setViewportSize(POS_43);
  await page.goto('/today');
  const box = await page.locator('.asst-entry').boundingBox();
  expect(box, '입구가 없다').not.toBeNull();

  // 🔒 중심점으로 잰다 — 라벨 길이에 따라 좌변이 화면 절반을 넘어올 수 있고, 그건
  //    "우하단이 아니다" 가 아니라 그냥 긴 라벨이다.
  const cx = box!.x + box!.width / 2;
  const cy = box!.y + box!.height / 2;
  expect(cx, `입구 중심 x=${cx} 가 화면 좌측 절반에 있다`).toBeGreaterThan(POS_43.width / 2);
  expect(cy, `입구 중심 y=${cy} 가 화면 상단 절반에 있다`).toBeGreaterThan(POS_43.height / 2);
});

test('입구가 헤더 안에 있지 않다 — 셸 크롬에서 떨어져 나왔다', async ({ page }) => {
  await page.setViewportSize(POS_43);
  await page.goto('/today');
  // 🔒 좌표가 아니라 **소속**을 묻는다. 헤더 안에 두고 `transform` 으로 내리면 위 단언은
  //    통과하는데 헤더 폭을 계속 먹어 제목이 좁아진다 — 그것이 이전의 실제 대가였다.
  const inHead = await page.locator('.asst-entry').evaluate((el) => !!el.closest('.pos-head'));
  expect(inHead, '입구가 아직 `.pos-head` 안에 있다').toBe(false);
});

test('패널이 입구를 가리지 않는다 — 열어도 닫을 곳이 보인다', async ({ page }) => {
  await page.setViewportSize(POS_43);
  await openPanel(page);

  const entry = await page.locator('.asst-entry').boundingBox();
  const panel = await page.locator('.asst-panel').boundingBox();
  expect(entry, '패널을 열자 입구가 사라졌다 — 토글이 한 방향이 된다').not.toBeNull();
  expect(
    overlaps(panel!, entry!),
    `패널(y=${panel!.y}..${panel!.y + panel!.height})이 입구(y=${entry!.y})를 덮는다`,
  ).toBe(false);
});

test('패널이 우하단에 뜨고 본문 아래를 다 먹지 않는다', async ({ page }) => {
  await page.setViewportSize(POS_43);
  await openPanel(page);

  const panel = await page.locator('.asst-panel').boundingBox();
  // 🔒 떠 있는 카드다 — 화면 우측 절반 안에서 시작하고, 아래로 뷰포트를 넘지 않는다.
  expect(panel!.x, '패널이 화면 좌측 절반까지 넓다').toBeGreaterThan(POS_43.width / 2);
  expect(panel!.y + panel!.height, '패널 아래가 뷰포트 밖이다').toBeLessThanOrEqual(
    POS_43.height + 1,
  );
});

/*
  🔴 **아래 둘은 첫 판본이 실제로 어긴 것들이다** (실측 2026-08-26). 위 단언은 전부
     통과하는 상태에서 어겼다 — 위치는 맞는데 *덮고 있었다*.
*/

test('입구가 본문 위에 떠서 마지막 줄을 가리지 않는다', async ({ page }) => {
  await page.setViewportSize(POS_43);
  await page.goto('/today');
  await expect(page.locator('.asst-entry')).toBeVisible();

  // 🔒 본문을 **끝까지 내린다.** 스크롤 전에는 마지막 줄이 입구 근처에 없어서 아무 일도
  //    안 일어난다 — 첫 판본을 잡은 것은 정확히 이 한 줄이다.
  await page.locator('.pos-content').evaluate((el) => {
    el.scrollTop = el.scrollHeight;
  });

  // 입구 한가운데에서 아래로 훑어 무엇이 깔려 있는지 본다. `fixed` 라 겹쳐도
  // `boundingBox` 비교로는 안 잡히고, 클릭도 입구가 먹어서 조용하다.
  const covered = await page.locator('.asst-entry').evaluate((entry) => {
    const r = entry.getBoundingClientRect();
    const scroller = document.querySelector('.pos-content');
    return (
      document
        .elementsFromPoint(r.x + r.width / 2, r.y + r.height / 2)
        .filter((el) => !entry.contains(el))
        // 🔒 스크롤 상자 **자신**은 세지 않는다 — 그건 화면 전체 높이라 언제나 밑에 있다.
        //    가려서 문제가 되는 것은 그 **안의 내용**이다.
        .filter((el) => el !== scroller && scroller?.contains(el))
        .map((el) => `${el.tagName}.${(el as HTMLElement).className || ''}`)
        .slice(0, 3)
    );
  });
  expect(
    covered,
    `입구가 본문 요소를 덮고 있다: ${covered.join(', ')} — ` +
      '`.pos-content` 의 아래 여백이 입구 자리를 비워 둬야 한다.',
  ).toEqual([]);
});

test('모바일에서도 패널이 이동 경로를 덮지 않는다', async ({ page }) => {
  /*
    🔴 **이 단언은 축을 바꿨다** (PLAN_59 Phase 2). 종전에는 `패널.x >= 레일.우변` 으로
       **가로**만 봤다 — 레일이 세로 기둥이었기 때문이다. ≤768px 에서 레일이 하단 탭바로
       누우면 그 부등식은 375px 폭 전체를 요구하게 되어 **기하적으로 의미가 없어진다.**

    🔒 지키려던 사실은 그대로다: *"이동 경로가 패널에 가려지면 안 된다 — PoS 에도
       모바일에도 하드웨어 뒤로가기가 없어서 홈으로 가는 길이 사라지면 갇힌다."*
       그래서 축이 아니라 **겹침 자체**로 다시 적는다. 이 형태는 두 프리셋에서 다 성립한다.

    ⚠️ `elementFromPoint` 로는 못 잰다 — dev 서버의 `NEXTJS-PORTAL` 배지가 좌하단에
       떠 있어 탭바 첫 칸을 가로챈다(제품이 아니라 개발 표시다).
  */
  await page.setViewportSize({ width: 375, height: 812 });
  await openPanel(page);
  await expectNoOverlap(page, '375px');
});

/*
  🔴 **아래 넷은 리뷰 D-02·D-03 이 잡은 것들이다** (P1 · 실측 2026-08-26).

     D-02 — `/settings/policy` 의 `자세히` 버튼에 키보드 포커스를 주면 그 상자의
            **25/25 격자점 전부**가 `.asst-entry` 로 되읽혔다. 완전히 덮인 것이다
            (WCAG 2.2 AA 2.4.11 Focus Not Obscured).
     D-03 — 패널을 닫으면 포커스가 `<body>` 로 사라졌다. 진입 버튼은 **마지막 탭
            정거장**이라, 한 번 여닫으면 지나온 18개를 다시 밟아야 했다
            (WCAG 2.2 A 2.4.3 Focus Order).

  ⚠️ 위쪽 *'입구가 본문 위에 떠서 마지막 줄을 가리지 않는다'* 는 **문서 끝**만 본다.
     D-02 는 스크롤 중간에서도 일어난다 — `position: fixed` 라 그 자리는 늘 덮인다.
*/

/** 입구와 **정확히 같은 자리**에 조작요소를 하나 놓는다. 제품에서 실제로 그런 자리가
 *  생기는 것이 D-02 이므로, 여기서는 그 조건을 **만들어서** 잰다. */
async function plantProbeUnderEntry(
  page: import('@playwright/test').Page,
  options: { zIndex?: number; offset?: { x: number; y: number } } = {},
) {
  const raw = await page.locator('.asst-entry').boundingBox();
  expect(raw, '입구가 없다 — 셸이 깨졌다').not.toBeNull();
  const box = {
    ...raw!,
    x: raw!.x + (options.offset?.x ?? 0),
    y: raw!.y + (options.offset?.y ?? 0),
    zIndex: options.zIndex ?? 1,
  };
  await page.evaluate((r) => {
    const probe = document.createElement('button');
    probe.id = 'd02-probe';
    probe.type = 'button';
    probe.textContent = '자세히';
    probe.style.cssText = [
      'position:fixed',
      `left:${r.x}px`,
      `top:${r.y}px`,
      `width:${r.width}px`,
      `height:${r.height}px`,
      `z-index:${r.zIndex}`,
    ].join(';');
    document.body.appendChild(probe);
  }, box);
  return box;
}

test('키보드 포커스가 입구 밑에 들어오면 입구가 비켜선다', async ({ page }) => {
  await page.setViewportSize(POS_43);
  await page.goto('/today');
  const entry = page.locator('.asst-entry');
  await expect(entry).toBeVisible();
  const box = await plantProbeUnderEntry(page);

  // 키보드 모달리티를 켠 뒤 포커스를 준다 — `:focus-visible` 이 성립해야 비켜선다.
  await page.keyboard.press('Tab');
  await page.locator('#d02-probe').evaluate((el) => (el as HTMLElement).focus());
  await expect(entry, '입구가 비켜서지 않았다').toHaveAttribute('data-yield', 'true');

  // 🔒 진짜 검사는 좌표다 — 그 자리를 되읽으면 **덮개가 아니라 포커스된 것**이 나와야 한다.
  const top = await page.evaluate(
    (r) => {
      const el = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
      return el ? `${el.tagName}#${el.id}` : null;
    },
    box,
  );
  expect(top, `포커스된 요소가 여전히 덮여 있다: ${top}`).toBe('BUTTON#d02-probe');
});

test('🔒 마우스로 누른 것에는 비켜서지 않는다 (음성 대조 — 모달리티)', async ({ page }) => {
  /*
    🔒 양성 대조만 달면 탐지기가 **반대쪽으로 넘어간다** — 누른 버튼까지 사라지면
       *"방금 누른 것이 없어졌다"* 로 읽힌다. 이 결함은 키보드 사용자의 것이다.

    🔴 **첫 판본은 `el.focus()` 를 '마우스'로 삼았다가 빨개졌다.** 그건 마우스가 아니라
       스크립트 포커스이고, Chromium 은 거기에 `:focus-visible` 을 **성립시킨다**.
       제품이 아니라 탐침이 틀린 것이었다([[mutation-instrument-lies]]).

    ⚠️ 진짜 마우스로 누르려면 탐침이 입구 **위**에 있어야 클릭이 닿는다. 겹침은 그대로
       유지되므로 겹침 게이트는 통과하고 **모달리티만** 달라진다 — 그게 이 대조다.
  */
  await page.setViewportSize(POS_43);
  await page.goto('/today');
  await expect(page.locator('.asst-entry')).toBeVisible();
  await plantProbeUnderEntry(page, { zIndex: 100 });

  await page.locator('#d02-probe').click();
  await expect(page.locator('#d02-probe')).toBeFocused();
  await expect(
    page.locator('.asst-entry'),
    '마우스로 누른 것에도 비켜섰다 — 누른 것이 사라진다',
  ).not.toHaveAttribute('data-yield', 'true');
});

test('🔒 겹치지 않는 곳의 포커스에는 비켜서지 않는다 (음성 대조 — 겹침)', async ({ page }) => {
  // 게이트가 둘(겹침 · 모달리티)인데 대조가 하나면 나머지 하나는 **어느 방향으로도**
  // 검증되지 않는다.
  await page.setViewportSize(POS_43);
  await page.goto('/today');
  await expect(page.locator('.asst-entry')).toBeVisible();
  await plantProbeUnderEntry(page, { offset: { x: -600, y: -400 } });

  await page.keyboard.press('Tab');
  await page.locator('#d02-probe').evaluate((el) => (el as HTMLElement).focus());
  await expect(page.locator('#d02-probe')).toBeFocused();
  await expect(
    page.locator('.asst-entry'),
    '겹치지도 않는데 비켜섰다 — 입구가 아무 때나 사라진다',
  ).not.toHaveAttribute('data-yield', 'true');
});

test('Esc 로 닫으면 포커스가 입구로 돌아온다', async ({ page }) => {
  await page.setViewportSize(POS_43);
  await openPanel(page);
  await expect(page.locator('.asst-input'), '열 때 입력칸으로 안 갔다').toBeFocused();

  await page.keyboard.press('Escape');
  await expect(page.locator('.asst-panel')).toHaveCount(0);
  await expect(
    page.locator('.asst-entry'),
    '포커스가 <body> 로 사라졌다 — 사용자는 탭 정거장 18개를 다시 밟아야 한다',
  ).toBeFocused();
});

test('닫기 버튼으로 닫아도 포커스가 입구로 돌아온다', async ({ page }) => {
  // ⚠️ 경로가 둘이다. 하나만 고치면 나머지 하나가 조용히 남는다 — 리뷰도 둘을 따로 쟀다.
  await page.setViewportSize(POS_43);
  await openPanel(page);
  await page.locator('.asst-close').click();
  await expect(page.locator('.asst-panel')).toHaveCount(0);
  await expect(page.locator('.asst-entry')).toBeFocused();
});
