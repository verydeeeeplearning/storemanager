'use client';

import { usePathname } from 'next/navigation';
import { useEffect } from 'react';

/**
 * **목록으로 돌아오면 보던 자리로 돌아온다** (PLAN_59 Phase 6 · 리뷰 A-05).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-26)
 *
 * 1440×700 에서 `/today` 를 끝까지(`scrollTop 662/662`) 내리고 상세로 들어갔다가 뒤로
 * 오면 **0** 이 된다(`restored: false`). 브라우저는 스크롤 복원을 할 줄 알지만, 이 앱은
 * 페이지가 아니라 **`main.pos-content` 안쪽**이 스크롤되므로 그 기능이 걸리지 않는다.
 * 목록이 길수록 손해가 크다 — 12개 매장을 훑던 본사 점주는 매번 맨 위로 돌아간다.
 *
 * ## 🔒 왜 `sessionStorage` 인가
 *
 * 탭을 닫으면 사라져야 하는 값이다. `localStorage` 에 두면 어제 보던 자리가 오늘 아침에
 * 복원된다 — 그건 복원이 아니라 **이상한 초기 상태**다.
 *
 * ⚠️ **같은 주소로 돌아올 때만 복원한다.** 앞으로 가는 이동과 뒤로 오는 이동을 App Router
 *    에서 구별할 방법이 없으므로, 구별하는 대신 *"이 주소에서 마지막으로 보던 자리"* 라는
 *    한 가지 뜻만 갖게 한다. 처음 여는 주소에는 저장된 값이 없어 아무 일도 안 일어난다.
 */
export function ScrollMemory() {
  const pathname = usePathname();

  useEffect(() => {
    const el = document.getElementById('pos-content');
    if (!el) return;
    const key = `pos-scroll:${pathname}`;

    const saved = Number(sessionStorage.getItem(key) ?? '');
    if (Number.isFinite(saved) && saved > 0) {
      /*
        🔒 **한 프레임 뒤에 놓는다.** 마운트 시점에는 본문이 아직 자기 높이를 갖지 못해
           `scrollTop` 을 넣어도 상한에서 잘린다(0 이 된다). 레이아웃이 끝난 뒤가 맞다.
      */
      requestAnimationFrame(() => {
        el.scrollTop = saved;
      });
    }

    // 🔒 스크롤마다 쓰지 않는다 — 한 번 내릴 때 수십 번 발생한다. 마지막 값만 남기면 된다.
    let frame = 0;
    const onScroll = () => {
      if (frame) return;
      frame = requestAnimationFrame(() => {
        frame = 0;
        sessionStorage.setItem(key, String(el.scrollTop));
      });
    };
    el.addEventListener('scroll', onScroll, { passive: true });
    return () => {
      el.removeEventListener('scroll', onScroll);
      if (frame) cancelAnimationFrame(frame);
      // 🔒 떠나기 직전 값을 한 번 더 굳힌다 — 마지막 프레임이 취소되면 그 값이 사라진다.
      sessionStorage.setItem(key, String(el.scrollTop));
    };
  }, [pathname]);

  return null;
}
