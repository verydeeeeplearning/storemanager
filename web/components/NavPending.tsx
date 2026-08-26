'use client';

import { useLinkStatus } from 'next/link';

/**
 * **누른 링크가 "가는 중" 이라고 말한다** (PLAN_59 Phase 5 · 리뷰 E-02).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-26)
 *
 * 이 앱은 대부분의 화면을 **서버에서** 그린다(`/today`·`/ops`·`/store/margin` 은 클라이언트
 * `/api/*` 호출이 0건, 문서 요청 하나뿐). 그 이동 요청에 6초 지연을 주입하고 레일 링크를
 * 눌렀더니 **클릭 후 200 / 1,500 / 4,000 / 5,800ms 네 시점 모두 화면이 그대로**였다 —
 * 움직이는 요소 0 · `role=status` 0 · `aria-busy` 0 · `progressbar` 0.
 * 6초 동안 사용자에게 도착한 신호가 **하나도 없었다.**
 *
 * ⚠️ 그때 스크린샷의 레일에 옅은 배경이 있었지만 그것은 클릭 인지가 아니라 **마우스가
 *    얹혀 있어서 생긴 `:hover`** 다. 활성 표시(주황 면)는 5.8초 내내 이전 화면에 있었다.
 *    터치 패널이라면 그 옅은 배경조차 없다.
 *
 * ## 🔒 진행률을 지어내지 않는다
 *
 * 이 레포가 이미 적어 둔 원칙이다 — *"정지한 회색 한 줄은 '멈췄다' 로도 읽히므로 숨쉬는
 * 점 세 개를 붙인다 — 진행률을 지어내지 않으면서 살아 있음만 보인다."* 여기서도 같다:
 * 몇 %인지 말하지 않고 **누른 것이 접수됐다**는 것만 보인다.
 *
 * 🔒 **`useLinkStatus` 는 `<Link>` 의 자손에서만 값을 준다.** 링크 밖에서 부르면 늘
 *    `pending: false` 라 아무 일도 일어나지 않는다 — 오류 없이 조용히.
 */
export function NavPending() {
  const { pending } = useLinkStatus();
  if (!pending) return null;
  return <span className="pos-nav-pending" role="status" aria-busy="true" aria-label="이동하는 중" />;
}
