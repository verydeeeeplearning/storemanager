'use client';

import { useEffect, useState } from 'react';

import { displayDateTime } from '@/lib/display-date';
import { parseMyManualChecks, recheckRequested, type MyManualCheck } from '@/lib/manual-check-mine';
import { CHECK_JUDGMENT_LABEL, judgmentLabel } from '@/lib/ops-deep';

/**
 * 직원이 올린 점검 사진의 판정과 재확인 사유 (P71-F016).
 *
 * 재확인은 제출한 다음 날에 붙는 일이 많아 오늘 날짜가 아니라 **본인 제출 기준 최근 14일**
 * 을 보여 준다. 사유는 점주가 직원에게 보이도록 입력한 문장이며 그대로 표시한다.
 *
 * 🔒 세 가지 상태를 구별한다. 불러오는 중, 불러오지 못함(장애), 제출 없음(정상).
 *    장애를 "제출 없음"으로 그리면 직원이 재확인 요청을 못 본 채 지나간다.
 */
type Load = { kind: 'loading' } | { kind: 'failed' } | { kind: 'ok'; items: MyManualCheck[] };

function statusText(status: string): string {
  // 판정 전 제출은 `received` 다. 점주가 아직 보지 않았다는 뜻이므로 판정 어휘에 섞지 않는다.
  if (status === 'received') return '점주 확인 대기';
  return status in CHECK_JUDGMENT_LABEL ? judgmentLabel(status) : '확인 필요';
}

export function StaffManualCheckResults({ storeId }: { storeId: string }) {
  const [load, setLoad] = useState<Load>({ kind: 'loading' });

  useEffect(() => {
    const controller = new AbortController();
    fetch(`/api/manual-checks/mine?storeId=${encodeURIComponent(storeId)}`, {
      cache: 'no-store',
      signal: controller.signal,
    })
      .then((response) => (response.ok ? response.json() : Promise.reject(new Error('mine'))))
      .then((payload: unknown) => {
        if (controller.signal.aborted) return;
        const items = parseMyManualChecks(payload);
        setLoad(items ? { kind: 'ok', items } : { kind: 'failed' });
      })
      .catch(() => {
        if (!controller.signal.aborted) setLoad({ kind: 'failed' });
      });
    return () => controller.abort();
  }, [storeId]);

  return (
    <section className="staff-card" aria-labelledby="mc-results">
      <h2 className="staff-card-title" id="mc-results">내가 올린 점검 사진</h2>
      {load.kind === 'loading' ? (
        <p className="surface-state--busy" role="status" aria-busy="true">
          올린 사진의 판정을 불러오는 중입니다.
        </p>
      ) : load.kind === 'failed' ? (
        <p className="shell-warn">
          올린 사진의 판정을 불러오지 못했습니다. 없는 것이 아니라 확인하지 못한 것입니다.
        </p>
      ) : load.items.length === 0 ? (
        <p className="reg-hint">최근 14일 안에 올린 점검 사진이 없습니다.</p>
      ) : (
        <ul className="gate-list">
          {load.items.map((item) => (
            <li
              className="gate-row"
              data-unlocked={item.status === 'PASS' ? true : undefined}
              key={item.id}
            >
              <div>
                <b>{item.manualId ?? '항목 미상'}</b>
                {item.capturedAt ? (
                  <span className="reg-hint">{displayDateTime(item.capturedAt)} 제출</span>
                ) : null}
                {item.note ? <span className="reg-hint">점주 사유: {item.note}</span> : null}
                {recheckRequested(item.status) ? (
                  <span className="reg-hint">같은 점검 항목으로 사진을 다시 올려 주세요.</span>
                ) : null}
              </div>
              <span className="state-badge state-badge--wait">{statusText(item.status)}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
