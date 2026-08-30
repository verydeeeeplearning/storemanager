'use client';

import { useState } from 'react';
import Link from 'next/link';

import {
  approvalRequestBody,
  approvalRequestOutcome,
  parseApprovalPreparation,
  type ApprovalRequestOutcome,
} from '@/lib/schedule-approval';

/**
 * 근무표 **확정 승인 요청** 버튼 (PLAN_54 C6 Phase 5 · `F03`).
 *
 * 🔴 `POST /v1/schedules/drafts/{id}/approval-request` 는 초안을 승인 검토함으로 올리는
 *    **유일한** 문인데 웹 소비자가 0건이었다. 확정 보드는 *"확정 가능"* 이라고 그려 놓고
 *    그 다음 걸음이 없었다 — 점주가 할 수 있는 것이 아무것도 없는 초록 배지였다.
 *
 * 🔒 **이 버튼은 확정이 아니다.** 요청은 승인 대기열에 올리는 것이고, 확정·공유는 사람이
 *    검토함에서 결정한 뒤 Outbox 가 집행한다. 문구가 확정이라고 말하면 그 순간부터 점주는
 *    직원에게 근무표가 나갔다고 믿는다.
 *
 * 🔒 **확정 불가인 초안에는 이 버튼이 없다.** 상류가 `approval_ready=false` 면 거절하는데,
 *    그 거절은 화면에 "보내지 못했습니다" 로만 보인다 — 이미 화면이 이유를 알고 있으므로
 *    버튼을 주지 않는 것이 맞다(그 이유는 바로 위 차단 목록이 말한다).
 */
export function ScheduleApprovalRequest({ draftId }: { draftId: string }) {
  const [busy, setBusy] = useState(false);
  const [outcome, setOutcome] = useState<ApprovalRequestOutcome | null>(null);

  async function request() {
    setBusy(true);
    try {
      const response = await fetch(`/api/schedules/drafts/${draftId}/approval-request`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(
          approvalRequestBody({
            now: new Date(),
            // 🔒 초안 하나당 한 번이다. 두 번 눌러도 같은 준비가 되도록 초안 id 로 묶는다.
            idempotencyKey: `f03:approval-request:${draftId}`,
          }),
        ),
      });
      const preparation = parseApprovalPreparation(
        await response.json().catch(() => null),
      );
      setOutcome(approvalRequestOutcome(response.status, preparation));
    } catch {
      setOutcome(approvalRequestOutcome(0, null));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="sched-approval-request">
      <button className="button" disabled={busy} onClick={request} type="button">
        확정 승인 요청 보내기
      </button>
      {outcome ? (
        <p className={outcome.kind === 'awaiting' ? 'shell-notice' : 'shell-warn'} role="status">
          {outcome.message}
          {/* 🔒 **검토함에 실제로 있을 때만** 그리로 보낸다. `queued` 는 run 큐에만
              올랐다는 뜻이라(승인 행 없음) 지금 열면 아무것도 없다. */}
          {outcome.kind === 'awaiting' ? (
            <>
              {' '}
              <Link href="/notifications/approvals">승인 검토함 열기</Link>
            </>
          ) : null}
        </p>
      ) : (
        <p className="reg-hint">
          보내면 승인 검토함으로 올라갑니다. 확정과 직원 공유는 검토함에서 승인해야
          일어납니다.
        </p>
      )}
    </div>
  );
}
