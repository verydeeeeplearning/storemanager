'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

import {
  OBJECTION_OUTCOME_LABEL,
  parseObjections,
  type ObjectionResponse,
  type ScheduleObjectionView,
} from '@/lib/schedule-objections';

type Load = { kind: 'loading' } | { kind: 'failed' } | { kind: 'ready'; items: readonly ScheduleObjectionView[] };
type Props = { cycleId: string; staffName: (staffId: string) => string };

async function loadObjections(cycleId: string, signal?: AbortSignal): Promise<readonly ScheduleObjectionView[] | null> {
  try {
    const response = await fetch(`/api/schedules/cycles/${cycleId}/objections`, {
      cache: 'no-store', signal,
    });
    return response.ok ? parseObjections(await response.json().catch(() => null)) : null;
  } catch { return null; }
}

/**
 * 점주가 주기의 직원 이견을 읽고 한 번 답한다 (P71-F022).
 *
 * 🔒 답변은 근무표를 바꾸지 않는다. '변경 초안을 만들 예정'을 골라도 실제 변경은 변경 초안과 승인
 *    절차를 따른다. 이전 공개본에 대한 이견은 현재 공개본과 구분해서 표시한다. 읽기에 실패하면
 *    이견 0건으로 그리지 않는다.
 */
export function ScheduleObjectionsPanel(props: Props) {
  return <ScheduleObjectionsContent key={props.cycleId} {...props} />;
}

function ScheduleObjectionsContent({ cycleId, staffName }: Props) {
  const [load, setLoad] = useState<Load>({ kind: 'loading' });
  const [outcome, setOutcome] = useState<ObjectionResponse['outcome']>('noted_no_change');
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const keys = useRef(new Map<string, string>());

  const read = useCallback(
    (signal?: AbortSignal) => loadObjections(cycleId, signal).then((items) => {
        if (signal?.aborted) return;
        setLoad(items ? { kind: 'ready', items } : { kind: 'failed' });
    }),
    [cycleId],
  );

  useEffect(() => {
    const controller = new AbortController();
    void read(controller.signal);
    return () => controller.abort();
  }, [read]);

  async function answer(item: ScheduleObjectionView) {
    const note = (notes[item.objectionId] ?? '').trim();
    if (!note || busy) return;
    const signature = `${item.objectionId}:${outcome}:${note}`;
    let key = keys.current.get(signature);
    if (!key) {
      key = crypto.randomUUID();
      keys.current.set(signature, key);
    }
    setBusy(item.objectionId); setFailure(null);
    try {
      const response = await fetch(`/api/schedules/objections/${item.objectionId}/response`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ outcome, note, idempotency_key: key }),
      });
      if (response.status === 409) {
        setFailure('이미 답한 이견입니다. 목록을 다시 불러옵니다.');
      } else if (!response.ok) {
        setFailure('답변을 저장하지 못했습니다. 같은 내용을 다시 보낼 수 있습니다.');
        return;
      }
      await read();
    } catch {
      setFailure('답변을 저장하지 못했습니다. 같은 내용을 다시 보낼 수 있습니다.');
    } finally {
      setBusy(null);
    }
  }

  if (load.kind === 'loading') return <p role="status" aria-busy="true">직원 이견을 불러오는 중입니다.</p>;
  if (load.kind === 'failed') {
    return <p className="shell-warn" role="status">직원 이견을 불러오지 못했습니다. 이견 0건으로 추정하지 않습니다.</p>;
  }
  if (load.items.length === 0) return <p className="reg-hint">남겨진 직원 이견이 없습니다.</p>;
  return (
    <section aria-label="직원 이견" data-testid="objections-panel">
      <h3>직원 이견 {load.items.filter((item) => item.state === 'open').length}건 답변 대기</h3>
      <p className="reg-hint">답변은 근무표를 바꾸지 않습니다. 실제 변경은 변경 초안과 승인을 거칩니다.</p>
      <ul className="gate-list">
        {load.items.map((item) => (
          <li className="gate-row" key={item.objectionId}>
            <div className="support-thread">
              <b>{staffName(item.staffId)}</b>
              <span>
                {item.reason}
                {item.current ? '' : ' · 이전 공개본에 대한 이견'}
              </span>
              {item.response ? (
                <span>
                  답변: {OBJECTION_OUTCOME_LABEL[item.response.outcome]} · {item.response.note}
                </span>
              ) : (
                <>
                  <label htmlFor={`objection-note-${item.objectionId}`}>답변 내용</label>
                  <input
                    id={`objection-note-${item.objectionId}`}
                    value={notes[item.objectionId] ?? ''}
                    maxLength={1000}
                    onChange={(event) => setNotes((previous) => ({ ...previous, [item.objectionId]: event.target.value }))}
                  />
                  <label htmlFor={`objection-outcome-${item.objectionId}`}>처리</label>
                  <select
                    id={`objection-outcome-${item.objectionId}`}
                    value={outcome}
                    onChange={(event) => setOutcome(event.target.value as ObjectionResponse['outcome'])}
                  >
                    {(Object.keys(OBJECTION_OUTCOME_LABEL) as ObjectionResponse['outcome'][]).map((value) => (
                      <option key={value} value={value}>{OBJECTION_OUTCOME_LABEL[value]}</option>
                    ))}
                  </select>
                  <button
                    className="button secondary"
                    type="button"
                    disabled={busy !== null || !(notes[item.objectionId] ?? '').trim()}
                    onClick={() => void answer(item)}
                  >
                    {busy === item.objectionId ? '저장 중…' : '답변 기록'}
                  </button>
                </>
              )}
            </div>
          </li>
        ))}
      </ul>
      {failure ? <p className="shell-warn" role="alert">{failure}</p> : null}
    </section>
  );
}
