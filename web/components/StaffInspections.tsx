'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';

import { InspectionSession } from '@/components/InspectionSession';
import { InspectionSessionList } from '@/components/InspectionSessionList';
import { parseDistributionStores } from '@/lib/operation-distributions';
import { canReadStaffInspections } from '@/lib/staff-inspections';
import type { StoreOption } from '@/lib/staff-store';

type Load =
  | { kind: 'loading' }
  | { kind: 'failed' }
  | { kind: 'forbidden' }
  | { kind: 'ok'; items: StoreOption[]; preferred: string | null };

/** Staff scope comes from current authorized stores; the owner's E0 cookie is not read. */
export function StaffInspections({
  role,
  initialStoreId,
  sessionId,
}: {
  role: string | null;
  initialStoreId?: string;
  sessionId?: string;
}) {
  const [load, setLoad] = useState<Load>({ kind: 'loading' });
  const [chosen, setChosen] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const allowed = canReadStaffInspections(role);

  useEffect(() => {
    if (!allowed) return;
    const controller = new AbortController();
    void fetch('/api/stores', { cache: 'no-store', signal: controller.signal })
      .then(async (response) => {
        if (controller.signal.aborted) return;
        if (response.status === 401 || response.status === 403) {
          setLoad({ kind: 'forbidden' });
          return;
        }
        if (!response.ok) {
          setLoad({ kind: 'failed' });
          return;
        }
        const parsed = parseDistributionStores(await response.json().catch(() => null));
        if (controller.signal.aborted) return;
        setLoad(parsed ? { kind: 'ok', ...parsed } : { kind: 'failed' });
      })
      .catch(() => {
        if (!controller.signal.aborted) setLoad({ kind: 'failed' });
      });
    return () => controller.abort();
  }, [allowed, attempt]);

  if (!allowed) {
    return <p className="shell-warn">직원 계정에서 내 점검을 확인할 수 있습니다.</p>;
  }
  if (load.kind === 'loading') {
    return (
      <p role="status" aria-busy="true" className="reg-hint surface-state--busy">내 점검의 매장 범위를 확인하는 중입니다.</p>
    );
  }
  if (load.kind === 'failed') {
    return (
      <section className="staff-card">
        <p role="alert">매장 범위를 확인하지 못했습니다. 매장이 없는 것으로 처리하지 않습니다.</p>
        <button
          className="button secondary"
          onClick={() => {
            setLoad({ kind: 'loading' });
            setAttempt(value => value + 1);
          }}
        >
          매장 범위 다시 확인
        </button>
      </section>
    );
  }
  if (load.kind === 'forbidden') {
    return (
      <p role="alert" className="shell-warn">현재 계정의 매장 조회 권한을 확인해 주세요.</p>
    );
  }
  if (load.items.length === 0) {
    return (
      <section className="staff-card">
        <h2 className="staff-card-title">내 점검</h2>
        <p>배정된 매장이 없습니다.</p>
        <p className="reg-hint">매장 관리자에게 현재 매장 배정을 확인해 주세요.</p>
      </section>
    );
  }

  const desired = chosen ?? initialStoreId ?? load.preferred;
  const store = load.items.find(item => item.id === desired);
  if (!store) {
    return (
      <section className="staff-card">
        <p role="alert">이 매장의 점검을 볼 권한이 없습니다.</p>
        <Link href="/work">내 점검 목록으로 돌아가기</Link>
      </section>
    );
  }

  return (
    <div>
      <p className="reg-hint">점검 매장: {store.name}</p>
      {!sessionId && load.items.length > 1 ? (
        <label className="reg-hint">
          점검 매장 선택
          <select
            value={store.id}
            onChange={event => {
              if (load.items.some(item => item.id === event.target.value)) {
                setChosen(event.target.value);
              }
            }}
          >
            {load.items.map(item => (
              <option key={item.id} value={item.id}>{item.name}</option>
            ))}
          </select>
        </label>
      ) : null}
      {sessionId ? (
        <InspectionSession
          key={`${store.id}:${sessionId}`}
          storeId={store.id}
          sessionId={sessionId}
          canManage={false}
          canSubmitEvidence={role === 'staff'}
        />
      ) : (
        <InspectionSessionList
          key={store.id}
          storeId={store.id}
          detailBase="/work/inspections"
        />
      )}
    </div>
  );
}
