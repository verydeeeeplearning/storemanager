'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';

import {
  operationKindLabel,
  parseSessionList,
  remainingLabel,
  sessionLifecycleLabel,
  type SessionSummary,
} from '@/lib/operation-session';

/**
 * 오늘의 점검 목록 — **세션 상세로 들어가는 유일한 문** (PLAN_54 C5 Phase 5).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * C5 Phase 3 이 세션 화면(`/ops/sessions/[sessionId]`)을 만들었는데 **거기로 링크하는 곳이
 * 0건**이었다. 주소를 직접 치지 않으면 도달할 수 없다.
 *
 * 그리고 `/ops/checklist-status` 는 다른 서비스(`daily-status`)를 읽는 읽기 전용 보드라,
 * 허브에서 *"심화 화면 열기"* 를 눌러 들어와도 **거기서 끝**이었다. 업무는
 * *본다 → 파고든다 → 조치한다* 인데 제품이 두 번째에서 끊겼다 — 이 레포가 케이스 상세에서
 * 이미 한 번 겪은 모양이다(`test_case_exit_paths`).
 *
 * 🔒 **판정하지 않고 서버가 준 것을 그대로 그린다.** `attentionRequired` 를 화면이 다시
 *    계산하면 목록과 상세가 한 사실에 다른 말을 한다(C5 Phase 2 가 그 일치를 고정한다).
 */

type Load =
  | { kind: 'loading' }
  | { kind: 'failed' }
  | { kind: 'forbidden' }
  | { kind: 'ok'; sessions: SessionSummary[] };

export type InspectionDetailBase='/ops/sessions'|'/work/inspections';
export function InspectionSessionList({ storeId,detailBase='/ops/sessions' }: { storeId: string;detailBase?:InspectionDetailBase }) {
  const [load, setLoad] = useState<Load>({ kind: 'loading' });

  useEffect(() => {
    const controller = new AbortController();
    fetch(`/api/operations/sessions?storeId=${encodeURIComponent(storeId)}`, {
      cache: 'no-store',
      signal: controller.signal,
    })
      .then(async (response) => {
        if (controller.signal.aborted) return;
        // 🔒 권한 없음은 장애가 아니다 — 다시 눌러도 달라지지 않는다.
        if (response.status === 403) return setLoad({ kind: 'forbidden' });
        if (!response.ok) return setLoad({ kind: 'failed' });
        const sessions = parseSessionList(await response.json().catch(() => null),detailBase==='/work/inspections'?storeId:undefined);
        if (controller.signal.aborted) return;
        setLoad(sessions === null ? { kind: 'failed' } : { kind: 'ok', sessions });
      })
      .catch(() => {
        if (!controller.signal.aborted) setLoad({ kind: 'failed' });
      });
    return () => controller.abort();
  }, [storeId,detailBase]);

  return (
    <section className="staff-card" aria-labelledby="inspection-list-heading">
      <h2 className="section-title" id="inspection-list-heading">
        {detailBase==='/work/inspections'?'내 점검':'점검 세션'}
      </h2>

      {load.kind === 'loading' ? (
        <p className="surface-state--busy" role="status" aria-busy="true">
          점검 목록을 불러오는 중입니다.
        </p>
      ) : load.kind === 'forbidden' ? (
        <p className="shell-warn">이 매장의 점검을 볼 권한이 없습니다.</p>
      ) : load.kind === 'failed' ? (
        /* 🔒 못 불러온 것을 "점검이 없다" 로 그리지 않는다 — 정반대 결론을 부른다. */
        <p className="shell-warn">
          점검 목록을 불러오지 못했습니다. 점검이 없는 것이 아니라 확인하지 못한 것입니다.
        </p>
      ) : load.sessions.length === 0 ? (
        <p className="reg-hint">
          아직 만들어진 점검이 없습니다. 점검 관리자가 기준과 담당자를 확인해 점검을 만들면 여기에 표시됩니다.
        </p>
      ) : (
        <ul className="gate-list">
          {load.sessions.map((summary) => (
            <li className="gate-row" key={summary.sessionId} data-unlocked={!summary.attentionRequired}>
              <div className="support-thread">
                {/* 🔴 이 링크가 C5 Phase 5 다 — 그전까지 세션 화면은 주소를 직접 쳐야 했다. */}
                <Link href={`${detailBase}/${encodeURIComponent(summary.sessionId)}${detailBase==='/work/inspections'?`?storeId=${encodeURIComponent(storeId)}`:''}`}>
                  {summary.businessDate} {operationKindLabel(summary.operationKind)}
                </Link>
                <span>
                  {sessionLifecycleLabel(summary.lifecycle)} · {remainingLabel(summary)}
                </span>
              </div>
              {summary.attentionRequired ? (
                <span className="state-badge state-badge--error">확인 필요</span>
              ) : null}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
