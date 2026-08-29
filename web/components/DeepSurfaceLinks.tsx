import Link from 'next/link';

import { type DeepSurfaceHub, deepSurfacesFor } from '@/lib/deep-surfaces';

/**
 * 허브 아래 **심화 화면**으로 들어가는 문 (PLAN_60 P6.1 · A8).
 *
 * ## 🔴 이 컴포넌트가 없는 동안 화면 6장이 도달 불가였다
 *
 * 백엔드도 BFF 도 화면도 전부 있는데 **링크가 없었다.** URL 을 직접 치면 멀쩡히 뜨므로
 * 어떤 스위트도 말하지 않았다 — 증상이 오류가 아니라 **부재**다.
 *
 * ## 🔒 두 허브가 **같은 마크업**을 쓴다
 *
 * 각자 적으면 다음 재설계 때 한쪽만 고쳐지고 둘 다 맞아 보인다(이 레포가 표 선택자에서
 * 이미 겪었다 — `e2e/fixtures/table.ts` 가 그래서 생겼다).
 *
 * ⚠️ **문구를 여기서 짓지 않는다.** 링크 문구는 `DEEP_SURFACES` 가 소유하고, 그것이
 *    도착 화면 제목과 같은지는 `deep-surfaces.test.ts` 가 대조한다 — *보기* 를 약속하고
 *    *확정* 화면을 연 적이 있다(리뷰 A-09).
 */
export function DeepSurfaceLinks({ hub }: { readonly hub: DeepSurfaceHub }) {
  const items = deepSurfacesFor(hub);
  // 🔒 빈 목록이면 제목까지 지운다. 비어 있는 섹션 머리글은 "여기 뭔가 있어야 하는데
  //    안 나온다" 로 읽혀서, 아무것도 없는 것보다 나쁘다.
  if (items.length === 0) return null;
  return (
    // 🔒 `/ops` 의 기존 영역과 **같은 래퍼 클래스**를 쓴다 — 새 클래스를 만들면
    //    스타일이 없어 이 섹션만 카드 밖으로 튄다(전 스위트는 그래도 초록이다).
    <section className="ops-area" aria-labelledby="deep-surfaces-heading">
      <h2 id="deep-surfaces-heading">더 보기</h2>
      <ul className="hub-grid">
        {items.map((item) => (
          <li key={item.key} className="hub-card" data-unlocked="true">
            <b>
              <Link href={`/${item.key}`}>{item.label}</Link>
            </b>
            <p className="hub-card-desc">{item.summary}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}
