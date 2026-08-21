'use client';

import { useCallback, useEffect, useState, useTransition } from 'react';

import {
  decidability,
  decisionLabels,
  parseApprovalQueue,
  type ApprovalItem,
  type ApprovalQueue as Queue,
} from '@/lib/approval-queue';
import { RISK_TIER_LABEL, label } from '@/lib/case-labels';
import { surfaces, type SurfaceKey } from '@/lib/surfaces';

/**
 * 승인 검토함 — 새 셸 (PLAN_49 M4 잔여).
 *
 * 구 셸 `/approvals`(`SurfaceClient`)가 하던 일을 그대로 한다: 제안 채택·반려와 실행
 * 승인·반려. 옮기며 두 가지를 바꿨다.
 *
 * 1. **행마다 결정한다.** 구 표면은 "현재 선택" 하나를 옆 패널에서 결정하는 형태였다.
 *    무엇을 승인하는지와 버튼 사이가 멀수록 잘못 누르기 쉽다.
 * 2. **결정할 수 없는 항목은 버튼을 잠근다.** 근거 해시가 없는 항목은 눌러도 422 다
 *    (`lib/approval-queue.ts` 주석 참조).
 *
 * 🔒 **`/api/approvals` 를 통해 부른다.** 서버에서 FastAPI 를 직접 부르면 E2E 의
 *    `storeos_e2e_branch` 갈래(`approvals-empty`·`runtime-approval`)가 죽는다.
 */

type Props = { initialMessage?: string };

function surfaceTitle(kind: string): string {
  return Object.hasOwn(surfaces, kind) ? surfaces[kind as SurfaceKey].title : kind;
}

export function ApprovalQueue({ initialMessage = '' }: Props) {
  const [queue, setQueue] = useState<Queue | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [message, setMessage] = useState(initialMessage);
  const [pending, startTransition] = useTransition();

  const load = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setFailed(false);
    try {
      const response = await fetch('/api/approvals', { cache: 'no-store', signal });
      const payload: unknown = await response.json().catch(() => null);
      const parsed = response.ok ? parseApprovalQueue(payload) : null;
      if (signal?.aborted) return;
      // 🔒 파싱 실패를 빈 목록으로 접지 않는다 — "검토할 게 없음"과 정반대의 뜻이다.
      if (!parsed) {
        setQueue(null);
        setFailed(true);
        return;
      }
      setQueue(parsed);
    } catch {
      if (!signal?.aborted) {
        setQueue(null);
        setFailed(true);
      }
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  function decide(entry: ApprovalItem, decision: 'approve' | 'reject') {
    const verdict = decidability(entry);
    if (!verdict.ok) return;
    startTransition(async () => {
      setMessage('');
      try {
        const response = await fetch('/api/approvals', {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify({
            approvalId: entry.id,
            decision,
            expectedPreviewHash: entry.previewHash,
          }),
        });
        const data = (await response.json().catch(() => ({}))) as { detail?: string };
        if (response.ok) {
          setQueue((current) =>
            current
              ? { ...current, items: current.items.filter((row) => row.id !== entry.id) }
              : current,
          );
        }
        setMessage(data.detail ?? (response.ok ? '결정이 기록되었습니다.' : '결정을 처리하지 못했습니다.'));
      } catch {
        setMessage('네트워크 연결을 확인한 뒤 다시 시도해 주세요.');
      }
    });
  }

  if (loading) {
    return (
      <p className="reg-hint" role="status">
        검토 대기 항목을 불러오는 중입니다.
      </p>
    );
  }

  if (failed || !queue) {
    return (
      <section className="deep-state">
        <p className="deep-state-title">검토함을 불러오지 못했습니다.</p>
        <p className="deep-state-hint">
          잠시 후 다시 시도해 주세요. 불러오지 못한 것을 &ldquo;검토할 항목 없음&rdquo;으로
          표시하지 않습니다.
        </p>
        <button className="button secondary" onClick={() => void load()}>
          다시 불러오기
        </button>
      </section>
    );
  }

  return (
    <div className="inbox">
      {message ? (
        <p className="shell-notice" role="status">
          {message}
        </p>
      ) : null}

      {/* 🔒 계약을 벗어나 못 그린 항목이 있으면 밝힌다 — 조용히 줄이면 "다 처리했다"로 읽힌다. */}
      {queue.dropped > 0 ? (
        <p className="shell-warn">
          형식을 확인하지 못해 표시하지 못한 항목이 {queue.dropped}건 있습니다. 처리된 것이
          아닙니다.
        </p>
      ) : null}

      <section className="inbox-section" aria-labelledby="approval-queue-heading">
        <h2 id="approval-queue-heading">
          검토 대기
          <span className="state-badge state-badge--wait">{queue.items.length}</span>
        </h2>

        {queue.items.length === 0 ? (
          <p className="reg-hint">
            검토가 필요한 제안이나 실행 승인 요청이 도착하면 여기에 표시됩니다.
          </p>
        ) : (
          <p className="reg-hint">각 항목의 근거와 적용 매장을 확인한 뒤 결정합니다.</p>
        )}
      </section>

      {/*
        🔒 목록은 `inbox-section` **바깥**이다. 안에 넣으면 `.inbox-section li`(특이도 0,1,1)가
           `.gate-row`(0,1,0)를 이겨 행이 `display:grid` 로 계산되고, 오른쪽에 서야 할 등급
           배지가 행 아래로 내려가 폭 전체를 먹는다. 실측으로 확인했다.
        🔒 행 관용구는 새 셸의 `gate-list`/`gate-row` 다. 구 셸의 `list-row` 를 쓰면
           `::before` 의 `/01` 카운터가 따라오는데, 그 카운터는 구 셸 컨테이너
           (`.content-grid > .panel:first-child`)에서만 리셋된다.
      */}
      {queue.items.length > 0 ? (
        <ul className="gate-list" aria-label="검토 대기 항목">
          {queue.items.map((entry) => {
            const labels = decisionLabels(entry.kind);
            const verdict = decidability(entry);
            return (
              // 잠긴 항목은 제목을 흐리게 — `gate-row` 가 이미 "잠김"을 그렇게 표현한다.
              <li className="gate-row" data-unlocked={verdict.ok} key={entry.id}>
                <div>
                  {/*
                    `gate-row` 의 기존 관용구는 `<b>` 지만 여기서는 제목을 `<h3>` 로 둔다 —
                    결정 목록은 스크린리더가 heading 으로 항목 사이를 건너뛸 수 있어야 한다.
                    모양은 `.gate-row h3` 규칙이 `<b>` 와 같게 맞춘다.
                  */}
                  <h3>{entry.actionPreview}</h3>
                  <span className="reg-hint">
                    {/*
                      🔒 `targetKind` 는 표면 키(`orders`·`campaigns`)라 화면에 영문으로
                      뜬다. 새 맵을 만들지 않고 **표면 레지스트리의 한글 제목**을 쓴다 —
                      맵을 하나 더 두면 표면이 늘 때 한쪽만 갱신된다.
                    */}
                    {entry.storeName} · {surfaceTitle(entry.targetKind)} ·{' '}
                    {entry.kind === 'run' ? '실행 승인' : '실행 없는 제안'}
                  </span>
                  <span className="reg-hint">{labels.note}</span>
                  {verdict.ok ? null : <p className="shell-warn">{verdict.reason}</p>}
                  <p className="actions">
                    <button
                      className="button primary"
                      disabled={pending || !verdict.ok}
                      onClick={() => decide(entry, 'approve')}
                    >
                      {labels.approve}
                    </button>
                    <button
                      className="button secondary"
                      disabled={pending || !verdict.ok}
                      onClick={() => decide(entry, 'reject')}
                    >
                      {labels.reject}
                    </button>
                  </p>
                </div>
                {/* 🔒 원시 등급(`R3`)이 아니라 **무엇이 위험한지**를 적는다. 매핑에 없으면
                    `label()` 이 원문을 돌려주므로 새 등급이 조용히 사라지지 않는다. */}
                <span className="state-badge state-badge--policy">
                  {label(RISK_TIER_LABEL, entry.riskTier)}
                </span>
              </li>
            );
          })}
        </ul>
      ) : null}
    </div>
  );
}
