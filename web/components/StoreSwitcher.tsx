'use client';

import { useRouter } from 'next/navigation';
import { useState, useTransition } from 'react';

import { storeBadge, type SwitchableStore } from '@/lib/store-context';

/**
 * 매장 스위처 `E0` — 좌측 레일 상단 (설계 `42` §1.1 의 `storepick` 자리).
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
    <div className="pos-storepick">
      <button
        type="button"
        className="pos-storepick-current"
        aria-expanded={open}
        aria-haspopup="listbox"
        disabled={pending}
        onClick={() => setOpen((value) => !value)}
      >
        <span className="pos-storepick-name">{selected.name}</span>
        <span className={`state-badge state-badge--${badge.tone === 'done' ? 'done' : badge.tone === 'err' ? 'error' : 'wait'}`}>
          {badge.label}
        </span>
      </button>

      {/* 🔒 배지만으로는 "왜"가 안 보인다. 전환 시점에 알게 하는 것이 이 화면의 목적이다. */}
      {!badge.unlocked ? <p className="pos-storepick-hint">{badge.hint}</p> : null}

      {open ? (
        <ul className="pos-storepick-list" role="listbox" aria-label="매장 선택">
          {stores.map((store) => {
            const item = storeBadge(store);
            return (
              <li key={store.id}>
                <button
                  type="button"
                  role="option"
                  aria-selected={store.id === selectedId}
                  disabled={pending}
                  onClick={() => switchTo(store.id)}
                >
                  <span className="pos-storepick-name">{store.name}</span>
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
