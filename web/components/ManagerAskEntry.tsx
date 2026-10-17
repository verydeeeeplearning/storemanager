'use client';

/**
 * 매니저 입구 — 모든 점주 화면 우하단의 '매니저에게 물어보기' (PLAN70 Phase 8 8.7 2단계).
 *
 * 구 질문 패널(`AssistantPanel`)이 서 있던 자리다. 화면 안에서 답하지 않고 매니저 대화
 * (`/manager`)로 보낸다. 질문 문장 분류와 문장 다시 쓰기는 지웠으므로, 이 입구는 입력창도
 * 질문 전송도 갖지 않는다.
 *
 * 🔒 **입구는 `AppShell` 이 소유한다.** 화면마다 붙이면 34개 중 하나는 반드시 잊는다
 *    (`assistant-surfaces.test.ts`).
 *
 * 🔴 **포커스된 조작요소를 완전히 덮으면 비켜선다** (리뷰 D-02 · WCAG 2.2 AA 2.4.11).
 *    우하단에 떠 있는 링크가 `position: fixed` 라 스크롤 중간에도 표의 조작요소를 덮는다.
 *    마우스 클릭에는 반응하지 않고(`:focus-visible`), 키보드 포커스가 겹칠 때만 투명해진다.
 *    투명해도 탭 순서에는 남아서, 포커스를 받으면 되돌아온다(`visibility: hidden` 은 쓰지 않는다).
 */

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';

import { Icon } from '@/components/Icon';

export const MANAGER_ASK_ENTRY_TEXT = '매니저에게 물어보기';

function overlaps(a: DOMRect, b: DOMRect): boolean {
  return a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
}

export function ManagerAskEntry() {
  const entryRef = useRef<HTMLAnchorElement>(null);
  const [yielded, setYielded] = useState(false);

  useEffect(() => {
    const entry = entryRef.current;
    const rail = document.querySelector<HTMLElement>('.pos-rail');
    if (!entry || !rail) return;
    const position = () => {
      // Text enlargement can wrap tab labels. Use the actual bar rather than its minimum height.
      entry.style.bottom = window.innerWidth <= 768
        ? `calc(${rail.getBoundingClientRect().height}px + var(--s-3))` : '';
    };
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(position);
    observer?.observe(rail);
    window.addEventListener('resize', position);
    position();
    return () => { observer?.disconnect(); window.removeEventListener('resize', position); entry.style.bottom = ''; };
  }, []);

  useEffect(() => {
    const onFocusIn = (event: FocusEvent) => {
      const entry = entryRef.current;
      const target = event.target;
      if (!entry || !(target instanceof HTMLElement)) return;
      if (entry === target || entry.contains(target)) {
        setYielded(false);
        return;
      }
      // `:focus-visible` 미지원 환경에서는 비켜서지 않는다.
      let keyboard = false;
      try {
        keyboard = target.matches(':focus-visible');
      } catch {
        keyboard = false;
      }
      if (!keyboard) {
        setYielded(false);
        return;
      }
      setYielded(overlaps(entry.getBoundingClientRect(), target.getBoundingClientRect()));
    };
    const onFocusOut = (event: FocusEvent) => {
      // 포커스가 문서 밖으로 나가면(`relatedTarget` 없음) 비켜설 이유가 없다.
      if (event.relatedTarget === null) setYielded(false);
    };
    window.addEventListener('focusin', onFocusIn);
    window.addEventListener('focusout', onFocusOut);
    return () => {
      window.removeEventListener('focusin', onFocusIn);
      window.removeEventListener('focusout', onFocusOut);
    };
  }, []);

  return (
    <Link
      ref={entryRef}
      href="/manager"
      className="mgr-ask-entry"
      data-yield={yielded ? 'true' : undefined}
    >
      <span className="mgr-ask-entry-icon">
        <Icon name="help" size={18} />
      </span>
      <span className="mgr-ask-entry-label">{MANAGER_ASK_ENTRY_TEXT}</span>
    </Link>
  );
}
