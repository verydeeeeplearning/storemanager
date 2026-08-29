/**
 * deep-surfaces — 라이브 화면 6장이 **허브에서 실제로 눌린다** (PLAN_60 P6.1 · A8)
 *
 * ## 🔴 왜 유닛 센서만으로는 부족한가
 *
 * `web/lib/deep-surfaces.test.ts` 는 레지스트리가 **정합한지**만 본다 — 키가 실재하고,
 * 허브가 유효하고, 배치가 BFF 네임스페이스 규칙을 따르는지. 그런데 그 레지스트리를
 * **아무도 렌더하지 않아도** 그 열 건은 전부 통과한다. 정확히
 * [[readers-without-a-writer]] 의 축소판이고, 이 6장이 오래 숨어 있던 이유도 같다:
 * 백엔드·BFF·화면이 다 있는데 **문이 없었고**, 부재는 오류를 내지 않는다.
 *
 * 🔒 그래서 이 spec 은 **브라우저에서 링크를 본다.** 목록이 아니라 화면이 정본이다.
 */
import { expect, test } from '../fixtures/seed-state';

/** `DEEP_SURFACES` 와 같은 내용 — 여기서 import 하지 않는 이유는 아래 주석. */
const HUBS = [
  {
    path: '/ops',
    links: [
      { label: '인건비·노무 요약', href: '/labor' },
      { label: '매장 모니터링', href: '/monitoring' },
      { label: '수요·인력 예측', href: '/forecast' },
      { label: '프랜차이즈 로드맵', href: '/franchise' },
    ],
  },
  {
    path: '/store',
    links: [
      { label: 'SNS 콘텐츠', href: '/social' },
      { label: '상권·입지 브리프', href: '/location' },
    ],
  },
] as const;

// 🔒 **레지스트리를 import 하지 않는다.** 그러면 이 spec 이 "레지스트리가 자기 자신과
//    같다" 만 확인하게 되고, 문구를 잘못 바꿔도 함께 따라가 조용히 통과한다. 사람이
//    읽을 수 있는 값을 여기 적어 두는 것이 이 파일의 요점이다 — 어긋나면 둘 중 하나가
//    틀렸다는 뜻이고, 그때 화면을 열어 보게 된다.

for (const hub of HUBS) {
  test(`${hub.path} 허브에서 심화 화면으로 들어가는 문이 보인다`, async ({ page, seedTo }) => {
    await seedTo('briefing:approval-pending');
    await page.goto(hub.path);

    const section = page.getByRole('region', { name: '더 보기' });
    await expect(section).toBeVisible();

    for (const link of hub.links) {
      const anchor = section.getByRole('link', { name: link.label });
      // 🔒 `toBeVisible` 은 대비를 보지 않는다 — 그쪽은 `readable-surfaces.spec.ts` 가
      //    표면 단위로 잰다. 여기서는 **존재와 목적지**를 본다.
      await expect(anchor).toBeVisible();
      await expect(anchor).toHaveAttribute('href', link.href);
    }
  });
}

test('링크가 실제로 그 화면을 연다 — 목적지가 404 가 아니다', async ({ page, seedTo }) => {
  // 🔴 [[existence-check-is-not-correctness]]: `href` 가 맞는 것과 그 주소가 화면을
  //    여는 것은 다른 사실이다. 한 장만 실제로 눌러 본다(나머지는 같은 `[surface]`
  //    라우트를 타므로 이 한 번이 그 라우트 전체를 증명한다).
  await seedTo('briefing:approval-pending');
  await page.goto('/ops');
  await page.getByRole('region', { name: '더 보기' }).getByRole('link', { name: '인건비·노무 요약' }).click();
  await expect(page).toHaveURL(/\/labor$/);
  await expect(page.getByRole('heading', { name: '인건비·노무 요약' })).toBeVisible();
});
