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
  return <ElementScrollMemory containerId="pos-content" storageKey={`pos-scroll:${pathname}`} />;
}

export function ElementScrollMemory({ containerId, storageKey, ready = true, followLatest = false, anchorId }: {
  containerId: string; storageKey: string; ready?: boolean; followLatest?: boolean; anchorId?: string;
}) {
  useEffect(() => {
    const el = document.getElementById(containerId);
    if (!el || !ready) return;
    let saved: string | null = null;
    let tail = followLatest;
    try {
      saved = sessionStorage.getItem(storageKey);
      if (saved !== null) tail = sessionStorage.getItem(`${storageKey}:tail`) === '1';
    } catch { /* Scroll positions are optional; blocked storage must not close the app. */ }
    const offset = saved !== null && Number.isFinite(Number(saved)) && Number(saved) >= 0 ? Number(saved) : 0;
    let restoring = true;
    let anchorResolved = false;
    let moving = false;
    let frame = 0;
    let moveFrame = 0;
    const persist = () => {
      try {
        sessionStorage.setItem(storageKey, String(restoring ? offset : el.scrollTop));
        sessionStorage.setItem(`${storageKey}:tail`, tail ? '1' : '0');
      } catch { /* Position metadata can be discarded without losing message drafts. */ }
    };
    const position = () => {
      const anchor = anchorId && !anchorResolved ? document.getElementById(anchorId) : null;
      if (anchor && el.contains(anchor)) {
        el.scrollTop += anchor.getBoundingClientRect().top - el.getBoundingClientRect().top;
        anchor.focus({ preventScroll: true });
        anchorResolved = true; restoring = false; tail = false;
        return;
      }
      if (!restoring && !(followLatest && tail)) return;
      moving = true;
      const max = Math.max(0, el.scrollHeight - el.clientHeight);
      el.scrollTop = followLatest && tail ? max : Math.min(offset, max);
      if (tail || offset <= max || !followLatest) restoring = false;
      if (moveFrame) cancelAnimationFrame(moveFrame);
      moveFrame = requestAnimationFrame(() => { moving = false; moveFrame = 0; });
    };
    const interact = () => { restoring = false; moving = false; tail = false; };
    const onScroll = () => {
      if (!moving) { restoring = false; tail = el.scrollHeight - el.clientHeight - el.scrollTop < 48; }
      if (frame) return;
      frame = requestAnimationFrame(() => { frame = 0; persist(); });
    };
    frame = requestAnimationFrame(() => { frame = 0; position(); });
    el.addEventListener('scroll', onScroll, { passive: true });
    el.addEventListener('wheel', interact, { passive: true });
    el.addEventListener('touchstart', interact, { passive: true });
    el.addEventListener('pointerdown', interact, { passive: true });
    el.addEventListener('keydown', interact);
    const observer = followLatest && typeof ResizeObserver !== 'undefined' ? new ResizeObserver(position) : null;
    observer?.observe(el);
    if (el.firstElementChild) observer?.observe(el.firstElementChild);
    return () => {
      el.removeEventListener('scroll', onScroll);
      el.removeEventListener('wheel', interact);
      el.removeEventListener('touchstart', interact);
      el.removeEventListener('pointerdown', interact);
      el.removeEventListener('keydown', interact);
      observer?.disconnect();
      if (frame) cancelAnimationFrame(frame);
      if (moveFrame) cancelAnimationFrame(moveFrame);
      persist();
    };
  }, [containerId, storageKey, ready, followLatest, anchorId]);

  return null;
}
