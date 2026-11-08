'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

import {
  WEEKDAY_NAME,
  clockFromMinutes,
  demandBody,
  demandProblem,
  minutesFromClock,
  parseStaffingDemand,
  type DemandSlotView,
  type StaffingDemandView,
} from '@/lib/staffing-demand';

type Row = { weekday: number; start: string; end: string; required: string };
type Load = { kind: 'loading' } | { kind: 'failed' } | { kind: 'ready'; version: number };

const toRow = (slot: DemandSlotView): Row => ({
  weekday: slot.weekday,
  start: clockFromMinutes(slot.startMinute),
  end: clockFromMinutes(slot.endMinute),
  required: String(slot.required),
});

async function loadDemand(storeId: string, signal?: AbortSignal): Promise<StaffingDemandView | null> {
  try {
    const response = await fetch(`/api/schedules/staffing-demand?storeId=${encodeURIComponent(storeId)}`, {
      cache: 'no-store', signal,
    });
    return response.ok ? parseStaffingDemand(await response.json().catch(() => null)) : null;
  } catch { return null; }
}

/**
 * 점주가 요일별 시간대에 필요한 인원을 입력한다 (P71-F018).
 *
 * 🔒 부족 구간은 서버가 이 값과 초안의 배정으로 계산한다. 이 화면은 부족 구간을 보내지 않는다.
 *    읽기에 실패하면 입력 칸을 열지 않는다. 비어 있는 것처럼 보이는 입력으로 저장하면 서버 값이
 *    덮어써지기 때문이다.
 */
export function StaffingDemandEditor({ storeId }: { storeId: string }) {
  return <StaffingDemandContent key={storeId} storeId={storeId} />;
}

function StaffingDemandContent({ storeId }: { storeId: string }) {
  const [load, setLoad] = useState<Load>({ kind: 'loading' });
  const [rows, setRows] = useState<Row[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const keys = useRef(new Map<string, string>());

  const read = useCallback(
    (signal?: AbortSignal) => loadDemand(storeId, signal).then((view) => {
        if (signal?.aborted) return;
        if (view) {
          setRows(view.slots.map(toRow));
          setLoad({ kind: 'ready', version: view.version });
        } else {
          setLoad({ kind: 'failed' });
        }
    }),
    [storeId],
  );

  useEffect(() => {
    const controller = new AbortController();
    void read(controller.signal);
    return () => controller.abort();
  }, [read]);

  function parsed(): DemandSlotView[] | null {
    const slots: DemandSlotView[] = [];
    for (const row of rows) {
      const start = minutesFromClock(row.start);
      const end = minutesFromClock(row.end);
      const required = Number(row.required);
      if (start === null || end === null || !Number.isInteger(required)) return null;
      slots.push({ weekday: row.weekday, startMinute: start, endMinute: end, required });
    }
    return slots;
  }

  async function save() {
    if (load.kind !== 'ready' || busy) return;
    const slots = parsed();
    const problem = slots ? demandProblem(slots) : '시각과 인원을 모두 올바르게 입력해 주세요.';
    if (!slots || problem) {
      setMessage(problem);
      return;
    }
    const signature = JSON.stringify({ version: load.version, slots });
    let key = keys.current.get(signature);
    if (!key) {
      key = crypto.randomUUID();
      keys.current.set(signature, key);
    }
    setBusy(true);
    setMessage(null);
    try {
      const response = await fetch('/api/schedules/staffing-demand', {
        method: 'PUT',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(demandBody({ storeId, expectedVersion: load.version, slots, idempotencyKey: key })),
      });
      if (response.status === 409) {
        setMessage('다른 곳에서 먼저 바뀌었습니다. 최신 값을 다시 불러옵니다.');
        await read();
        return;
      }
      if (!response.ok) {
        setMessage('필요 인원을 저장하지 못했습니다. 같은 내용을 다시 보낼 수 있습니다.');
        return;
      }
      const view = parseStaffingDemand(await response.json().catch(() => null));
      if (!view) {
        setMessage('저장 결과를 확인하지 못했습니다. 최신 값을 다시 불러옵니다.');
        await read();
        return;
      }
      setRows(view.slots.map(toRow));
      setLoad({ kind: 'ready', version: view.version });
      setMessage('필요 인원을 저장했습니다. 이후 만드는 초안부터 이 값으로 부족 구간을 계산합니다.');
    } catch {
      setMessage('필요 인원을 저장하지 못했습니다. 같은 내용을 다시 보낼 수 있습니다.');
    } finally {
      setBusy(false);
    }
  }

  function update(index: number, patch: Partial<Row>) {
    setRows((current) => current.map((row, each) => (each === index ? { ...row, ...patch } : row)));
  }

  if (load.kind === 'loading') return <p role="status" aria-busy="true">필요 인원을 불러오는 중입니다.</p>;
  if (load.kind === 'failed') {
    return (
      <div className="shell-warn" role="status">
        필요 인원을 불러오지 못했습니다. 입력된 값이 없다고 추정하지 않습니다.
        <button className="button secondary" type="button" onClick={() => { setLoad({ kind: 'loading' }); void read(); }}>
          다시 불러오기
        </button>
      </div>
    );
  }

  return (
    <div className="support-form" data-testid="staffing-demand">
      <p className="reg-hint">
        {load.version === 0
          ? '아직 필요 인원을 입력하지 않았습니다. 입력하지 않으면 서버가 부족 구간을 계산하지 않습니다.'
          : `현재 ${load.version}판입니다. 저장하면 새 판이 생기고 이전 판은 그대로 보존됩니다.`}
      </p>
      {rows.map((row, index) => (
        <div className="actions" key={index}>
          <select
            aria-label={`${index + 1}번째 요일`}
            value={row.weekday}
            onChange={(event) => update(index, { weekday: Number(event.target.value) })}
          >
            {Object.entries(WEEKDAY_NAME).map(([value, label]) => (
              <option key={value} value={value}>{label}요일</option>
            ))}
          </select>
          <input
            aria-label={`${index + 1}번째 시작 시각`}
            type="time"
            value={row.start}
            onChange={(event) => update(index, { start: event.target.value })}
          />
          <input
            aria-label={`${index + 1}번째 종료 시각`}
            type="time"
            value={row.end}
            onChange={(event) => update(index, { end: event.target.value })}
          />
          <input
            aria-label={`${index + 1}번째 필요 인원`}
            type="number"
            min={1}
            max={100}
            value={row.required}
            onChange={(event) => update(index, { required: event.target.value })}
          />
          <button
            className="button secondary"
            type="button"
            onClick={() => setRows((current) => current.filter((_, each) => each !== index))}
          >
            삭제
          </button>
        </div>
      ))}
      <div className="actions">
        <button
          className="button secondary"
          type="button"
          onClick={() => setRows((current) => [...current, { weekday: 1, start: '10:00', end: '14:00', required: '2' }])}
        >
          시간대 추가
        </button>
        <button className="button" type="button" disabled={busy || rows.length === 0} onClick={() => void save()}>
          필요 인원 저장
        </button>
      </div>
      {message ? <p role="status">{message}</p> : null}
    </div>
  );
}
