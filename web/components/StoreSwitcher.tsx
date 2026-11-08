'use client';

import { useRouter } from 'next/navigation';
import { type KeyboardEvent as ReactKeyboardEvent, useEffect, useRef, useState, useTransition } from 'react';

import { confirmLeave } from '@/lib/leave-guard';
import { storeBadge, type SwitchableStore } from '@/lib/store-context';

/**
 * 매장 스위처 `E0` — **상단 헤더** (PLAN_59 Phase 2 로 좌측 레일에서 옮겼다).
 *
 * 설계 목적 그대로: *"업장별 상태를 배지로 함께 보여 **왜 이 매장은 기능이 잠겨 있는지**를
 * 전환 시점에 바로 알게 한다."*
 *
 * 🔒 **잠긴 매장을 숨기지 않는다** — 설계의 *"미등록·진행 중 업장도 목록에 남긴다.
 *    숨기면 사용자가 진행 상황을 잃는다"*. `/store` 게이트 허브와 같은 원칙이다.
 *
 * 🔴 **D10 으로 뺀 것**: 명의자 동의 대기(`CONSENT_PENDING`)·등록 충돌 카드. 둘 다
 *    소멸한 개념이라 그리면 폐기한 흐름이 되살아난다(`SPEC` §7.5).
 */

/**
 * 상호를 마지막 공백에서 나눠 **앞부분만** 줄인다(webapp-upgrade R11).
 *
 * 🔴 끝에서 줄이면 '빵굽는언니 성수점'과 '빵굽는언니 합정점'이 320px 에서 똑같이 '빵…'이 되어
 *    지점을 가를 수 없었다. 지점을 가르는 말은 대개 마지막 낱말이므로 그 낱말을 남긴다.
 *    공백이 없는 이름은 지금처럼 끝에서 줄인다. 전체 이름은 버튼의 `title` 이 갖는다.
 */
export function StoreName({ name }: { name: string }) {
  const trimmed = name.trim();
  const cut = trimmed.lastIndexOf(' ');
  if (cut <= 0) return <span className="pos-storepick-name">{name}</span>;
  return (
    <span className="pos-storepick-name pos-storepick-name--split">
      <span className="pos-storepick-name-head">{trimmed.slice(0, cut)}</span>{' '}
      <span className="pos-storepick-name-tail">{trimmed.slice(cut + 1)}</span>
    </span>
  );
}

export function StoreSwitcher({
  stores,
  selectedId,
}: {
  stores: readonly SwitchableStore[];
  selectedId: string | null;
}) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [failed, setFailed] = useState(false);
  const [pending, startTransition] = useTransition();
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);

  /*
    🔴 **열린 목록에 Esc 도, 바깥 클릭도 없었다** (리뷰 D-05 · D-03 과 같은 형태).
       그리고 `role="listbox"` + `role="option"` 을 선언해 놓고 화살표·Home·End 가
       **하나도 구현돼 있지 않았다** — 스크린리더는 목록상자라고 안내하는데 그 역할이
       약속하는 조작이 없으면 사용자는 자기가 잘못 눌렀다고 생각한다.

    🔒 그래서 **역할을 실제 동작에 맞춰 내리고**(목록상자 → 펼침 버튼 + 버튼 목록)
       팝업이라면 당연히 있어야 할 것을 채운다: Esc 로 닫고 **트리거로 포커스를 돌려주며**,
       화살표로 항목 사이를 옮긴다. 버튼 목록이므로 Tab 도 그대로 동작한다.
  */
  useEffect(() => {
    if (!open) return undefined;
    function onKey(event: KeyboardEvent) {
      if (event.key !== 'Escape') return;
      event.preventDefault();
      setOpen(false);
      triggerRef.current?.focus();
    }
    function onPointer(event: MouseEvent) {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener('keydown', onKey);
    document.addEventListener('mousedown', onPointer);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('mousedown', onPointer);
    };
  }, [open]);

  /** 목록 안에서 위·아래·Home·End 로 항목을 옮긴다. */
  function moveFocus(event: ReactKeyboardEvent<HTMLUListElement>) {
    const keys = ['ArrowDown', 'ArrowUp', 'Home', 'End'];
    if (!keys.includes(event.key)) return;
    const items = [...(event.currentTarget.querySelectorAll<HTMLButtonElement>('button:not(:disabled)'))];
    if (items.length === 0) return;
    event.preventDefault();
    const at = items.indexOf(document.activeElement as HTMLButtonElement);
    const next = event.key === 'Home' ? 0
      : event.key === 'End' ? items.length - 1
        : event.key === 'ArrowDown' ? (at + 1 + items.length) % items.length
          : (at - 1 + items.length) % items.length;
    items[next]?.focus();
  }

  const selected = stores.find((store) => store.id === selectedId) ?? null;

  if (!selected) {
    return (
      <p className="pos-storepick-empty">
        등록된 매장이 없습니다
      </p>
    );
  }

  function switchTo(storeId: string) {
    if (storeId === selectedId) {
      setOpen(false);
      return;
    }
    // PLAN68 U03: 보내지 않은 내용을 잃게 되면 먼저 묻고, 거절하면 매장을 바꾸지 않는다.
    if (!confirmLeave()) return;
    startTransition(async () => {
      setFailed(false);
      try {
        const response = await fetch('/api/stores/select', {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify({ storeId }),
        });
        if (!response.ok) {
          setFailed(true);
          return;
        }
        setOpen(false);
        // 🔒 서버 컴포넌트가 전부 이 쿠키로 매장을 정하므로 **다시 그려야** 한다.
        //    클라이언트 상태만 바꾸면 헤더만 바뀌고 본문은 이전 매장 데이터로 남는다.
        router.refresh();
      } catch {
        setFailed(true);
      }
    });
  }

  const badge = storeBadge(selected);

  return (
    <div className="pos-storepick" ref={rootRef}>
      <button
        ref={triggerRef}
        type="button"
        className="pos-storepick-current"
        aria-expanded={open}
        disabled={pending}
        title={selected.name}
        onClick={() => setOpen((value) => !value)}
      >
        <StoreName name={selected.name} />
        <span className={`state-badge state-badge--${badge.tone === 'done' ? 'done' : badge.tone === 'err' ? 'error' : 'wait'}`}>
          {badge.label}
        </span>
      </button>

      {/* 🔒 배지만으로는 "왜"가 안 보인다. 전환 시점에 알게 하는 것이 이 화면의 목적이다. */}
      {!badge.unlocked ? <p className="pos-storepick-hint">{badge.hint}</p> : null}

      {open ? (
        <ul className="pos-storepick-list" aria-label="매장 선택" onKeyDown={moveFocus}>
          {stores.map((store) => {
            const item = storeBadge(store);
            return (
              <li key={store.id}>
                <button
                  type="button"
                  aria-current={store.id === selectedId ? true : undefined}
                  disabled={pending}
                  title={store.name}
                  onClick={() => switchTo(store.id)}
                >
                  <StoreName name={store.name} />
                  <span className={`state-badge state-badge--${item.tone === 'done' ? 'done' : item.tone === 'err' ? 'error' : 'wait'}`}>
                    {item.label}
                  </span>
                  <span className="reg-hint">{item.hint}</span>
                </button>
              </li>
            );
          })}
        </ul>
      ) : null}

      {failed ? (
        <p className="shell-warn" role="status">
          매장을 바꾸지 못했습니다. 잠시 후 다시 시도해 주세요.
        </p>
      ) : null}

      {open && stores.length > 1 ? (
        <p className="reg-hint">전환하면 운영·매장 화면이 모두 이 매장 기준으로 바뀝니다.</p>
      ) : null}
    </div>
  );
}
