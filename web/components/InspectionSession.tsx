'use client';

import { useCallback, useEffect, useState } from 'react';

import {
  canWaive,
  isSessionMutable,
  itemStatusLabel,
  parseSession,
  sessionLifecycleLabel,
  type OperationSession,
} from '@/lib/operation-session';

/**
 * 점검 세션 — **면제·재배정** (PLAN_54 C5 Phase 3 · F02).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * F02 백엔드는 완비돼 있고 BFF 도 7경로를 연결해 뒀는데 **그것을 쓰는 화면이 0장**이었다.
 * `/ops/checklist-status` 는 다른 서비스를 읽는 읽기 전용 보드이고, 화면에
 * *"예외 판정과 면제는 점주가 승인해야 반영됩니다"* 라고 적어 두고도 면제할 자리가 없었다.
 *
 * ## 🔒 사유는 **문장이 아니라 참조**다
 *
 * 백엔드 `reasonRef` 는 `^[A-Za-z][\w.-]*:[\w.:/-]+$` 다 — 사람이 쓴 문장은 이 패턴을
 * 통과하지 못한다(공백·한글). 자유 입력 칸을 주면 **누른 사람이 100% 422 를 본다.**
 * 그래서 정해진 사유를 고르게 하고, 화면은 그 참조를 보낸다.
 *
 * ⚠️ 자유 서술 사유는 지금 담을 곳이 없다 — 그 공백은 아래 `FREE_TEXT_REASON_NOTE` 가
 *    화면에서 직접 말한다. 없는 칸을 만들어 놓고 조용히 버리지 않는다.
 *
 * 🔒 **재배정 대상은 이 점검에 이미 배정된 사람들**이다.
 *
 *    처음엔 명부(`/api/members`)에서 고르게 하려다 **직접 만든 버그를 발견했다**: 명부의
 *    `id` 는 멤버십 행 id 이고 `assigneeId` 는 인증 주체 id 라 **서로 다른 값**이다.
 *    그대로 뒀으면 이름 대조는 영원히 빗나가고, 재배정은 존재하지 않는 담당자를 심었을
 *    것이다 — 둘 다 오류 없이 조용히.
 *
 *    그리고 명부에 actor id 를 실으면 **C4 Phase 6 이 고정한 privacy 단언**
 *    (*"응답에 인증 actor_id 를 싣지 않는다"*)을 내가 깨는 셈이 된다.
 *
 * ⚠️ 그래서 **이 점검 밖의 사람에게는 아직 넘길 수 없다.** 그 공백은 화면이 직접 말하고
 *    `test/harness/test_reassign_target_source.py` 가 단언으로 등재한다.
 */

const WAIVE_REASONS: ReadonlyArray<{ ref: string; label: string }> = [
  { ref: 'waive:equipment-unavailable', label: '설비 고장으로 점검할 수 없었음' },
  { ref: 'waive:not-applicable', label: '오늘은 해당 없음(미운영·휴무)' },
  { ref: 'waive:verified-otherwise', label: '다른 방법으로 확인함' },
];

const REASSIGN_REASONS: ReadonlyArray<{ ref: string; label: string }> = [
  { ref: 'reassign:assignee-absent', label: '담당자가 결근' },
  { ref: 'reassign:workload-rebalance', label: '업무 재분배' },
];

const FREE_TEXT_REASON_NOTE =
  '사유는 정해진 항목 중에서만 고를 수 있습니다. 더 자세한 사정은 문의하기로 알려 주세요.';

/** 지금 열어 둔 항목의 담당자 — 자기 자신에게 넘기는 선택지를 지운다. */
function currentAssignee(session: OperationSession, itemId: string | null): string | null {
  return session.items.find((entry) => entry.itemId === itemId)?.assigneeId ?? null;
}

type Load =
  | { kind: 'loading' }
  | { kind: 'failed' }
  | { kind: 'forbidden' }
  | { kind: 'ok'; session: OperationSession };

export function InspectionSession({ sessionId, storeId }: { sessionId: string; storeId: string }) {
  const [load, setLoad] = useState<Load>({ kind: 'loading' });
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [openItem, setOpenItem] = useState<string | null>(null);

  const scope = `?storeId=${encodeURIComponent(storeId)}`;

  const refresh = useCallback(
    async (signal?: AbortSignal) => {
      try {
        const response = await fetch(
          `/api/operations/sessions/${encodeURIComponent(sessionId)}${scope}`,
          { cache: 'no-store', signal },
        );
        if (signal?.aborted) return;
        // 🔒 권한 없음은 장애가 아니다 — 다시 눌러도 달라지지 않는다.
        if (response.status === 403) return setLoad({ kind: 'forbidden' });
        if (!response.ok) return setLoad({ kind: 'failed' });
        const session = parseSession(await response.json().catch(() => null));
        if (signal?.aborted) return;
        setLoad(session ? { kind: 'ok', session } : { kind: 'failed' });
      } catch {
        if (!signal?.aborted) setLoad({ kind: 'failed' });
      }
    },
    [scope, sessionId],
  );

  useEffect(() => {
    const controller = new AbortController();
    void refresh(controller.signal);
    return () => controller.abort();
  }, [refresh]);

  async function send(path: string, body: Record<string, unknown>, failure: string) {
    if (pending) return;
    setPending(true);
    setError(null);
    try {
      const response = await fetch(`/api/operations/sessions/${sessionId}/${path}${scope}`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(body),
      });
      if (response.ok) {
        setOpenItem(null);
        await refresh();
        return;
      }
      // 🔒 409 는 **누가 먼저 바꿨다** 는 뜻이다. 일반 실패로 접으면 사용자는 자기 입력이
      //    잘못된 줄 알고 같은 것을 다시 넣는다.
      setError(
        response.status === 409
          ? '이 점검이 그 사이 바뀌었습니다. 새로 불러온 뒤 다시 시도해 주세요.'
          : failure,
      );
      await refresh();
    } catch {
      setError(failure);
    } finally {
      setPending(false);
    }
  }

  if (load.kind === 'loading') {
    return (
      <p className="reg-hint" role="status">
        점검을 불러오는 중입니다.
      </p>
    );
  }
  if (load.kind === 'forbidden') {
    return <p className="shell-warn">이 매장의 점검을 볼 권한이 없습니다.</p>;
  }
  if (load.kind === 'failed') {
    return (
      <p className="shell-warn">
        점검을 불러오지 못했습니다. 점검이 없는 것이 아니라 확인하지 못한 것입니다.
      </p>
    );
  }

  const { session } = load;
  const mutable = isSessionMutable(session);
  // 🔒 넘길 수 있는 대상 = **이 점검의 다른 담당자**. 화면 밖에서 id 를 만들지 않는다.
  const others = [
    ...new Set(
      session.items
        .map((entry) => entry.assigneeId)
        .filter((id): id is string => id !== null && id !== currentAssignee(session, openItem)),
    ),
  ];

  return (
    <section className="staff-card" aria-labelledby="inspection-session-heading">
      <h2 className="staff-card-title" id="inspection-session-heading">
        점검 항목
      </h2>
      <p className="reg-hint" role="status">
        {session.businessDate} · {sessionLifecycleLabel(session.lifecycle)} · 항목{' '}
        {session.items.length}개
      </p>

      {!mutable ? (
        /* 🔒 마감된 점검은 기록이다. 조작 버튼을 남기면 고칠 수 있다고 믿게 된다. */
        <p className="reg-hint">마감된 점검입니다. 기록은 그대로 남고 더 고칠 수 없습니다.</p>
      ) : null}

      <ul className="gate-list">
        {session.items.map((item) => (
          <li className="gate-row" key={item.itemId}>
            <div className="support-thread">
              <b>{item.label}</b>
              <span>
                {itemStatusLabel(item.status)}
                {item.assigneeId ? ' · 담당 배정됨' : ' · 담당 없음'}
              </span>
            </div>
            {mutable && canWaive(item) ? (
              <button
                className="button secondary"
                type="button"
                disabled={pending}
                onClick={() => setOpenItem(openItem === item.itemId ? null : item.itemId)}
              >
                면제 · 재배정
              </button>
            ) : null}
          </li>
        ))}
      </ul>

      {openItem ? (
        <div className="support-form">
          <p className="reg-hint">{FREE_TEXT_REASON_NOTE}</p>

          <p className="reg-hint">면제 사유를 고르면 그 항목을 이번 점검에서 제외합니다.</p>
          <div className="actions">
            {WAIVE_REASONS.map((reason) => (
              <button
                key={reason.ref}
                className="button secondary"
                type="button"
                disabled={pending}
                onClick={() =>
                  void send(
                    `items/${encodeURIComponent(openItem)}/waive`,
                    { expectedVersion: session.version, reasonRef: reason.ref },
                    '면제하지 못했습니다. 잠시 후 다시 시도해 주세요.',
                  )
                }
              >
                {reason.label}
              </button>
            ))}
          </div>

          {others.length > 0 ? (
            <>
              <label htmlFor="reassign-to">다른 담당자에게 넘기기</label>
              <select
                id="reassign-to"
                disabled={pending}
                defaultValue=""
                onChange={(event) => {
                  const assigneeId = event.target.value;
                  if (!assigneeId) return;
                  void send(
                    'reassign',
                    {
                      expectedVersion: session.version,
                      itemId: openItem,
                      assigneeId,
                      reasonRef: REASSIGN_REASONS[0].ref,
                    },
                    '재배정하지 못했습니다. 잠시 후 다시 시도해 주세요.',
                  );
                }}
              >
                <option value="">받을 사람을 고르세요</option>
                {others.map((assigneeId, index) => (
                  <option key={assigneeId} value={assigneeId}>
                    {`이 점검의 담당자 ${index + 1}`}
                  </option>
                ))}
              </select>
            </>
          ) : (
            /* 🔒 넘길 사람이 없으면 칸을 **그리지 않는다.** 고를 수 없는 선택기 앞에서
                사용자가 멈춘다. 그리고 왜 없는지를 말한다. */
            <p className="reg-hint">
              이 점검에 배정된 사람이 한 명뿐이라 넘길 대상이 없습니다. 다른 직원에게 넘기는
              기능은 아직 없습니다.
            </p>
          )}
        </div>
      ) : null}

      {error ? <p className="shell-warn">{error}</p> : null}
    </section>
  );
}
