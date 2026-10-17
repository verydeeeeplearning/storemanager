'use client';

import { useRouter } from 'next/navigation';
import { useId, useRef, useState } from 'react';
import { useWriteAction } from '@/lib/use-write-action';
import { WRITE_SUBJECTS } from '@/lib/write-action';

export function ForecastActualsForm({ forecastId, days }: {
  forecastId: string; days: readonly string[];
}) {
  const router = useRouter();
  const prefix = useId();
  const [source, setSource] = useState('');
  const [values, setValues] = useState<Readonly<Record<string, string>>>({});
  const lastRequest = useRef<{ content: string; key: string } | null>(null);
  const write = useWriteAction({ envelope: 'item', subject: WRITE_SUBJECTS.forecast });
  const complete = days.length > 0 && source.trim().length > 0 && days.every(day => {
    const value = values[day] ?? '';
    return /^\d+$/.test(value) && Number.isSafeInteger(Number(value)) && Number(value) <= 1_000_000_000;
  });

  async function submit() {
    if (!complete) return;
    const body = { sourceRef: source.trim(), actuals: days.map(day => ({ day, units: Number(values[day]) })) };
    const content = JSON.stringify(body);
    if (lastRequest.current?.content !== content) {
      lastRequest.current = { content, key: `forecast-actuals:${crypto.randomUUID()}` };
    }
    const { outcome } = await write.send({
      url: `/api/ops/demand-forecasts/${forecastId}/actuals`,
      body: { ...body, idempotencyKey: lastRequest.current.key },
    });
    if (outcome.kind !== 'applied') return;
    write.finish('실제 판매량을 기록했습니다. 이전 평가도 이력에 남습니다.');
    router.refresh();
  }

  return (
    <details>
      <summary>실제 판매량 보완</summary>
      <p className="reg-hint">대상 기간이 끝난 뒤 마감된 일별 수량을 적습니다. 빈칸은 0건으로 세지 않습니다. 직접 입력한 기록으로 보존합니다.</p>
      <div className="support-form">
        <label htmlFor={`${prefix}-source`}>기록 근거</label>
        <input id={`${prefix}-source`} value={source} maxLength={500} onChange={event => setSource(event.target.value)} />
        {days.map(day => <div key={day}>
          <label htmlFor={`${prefix}-${day}`}>{day} 판매 수량</label>
          <input id={`${prefix}-${day}`} type="number" min={0} max={1_000_000_000} step={1}
            value={values[day] ?? ''} onChange={event => setValues(current => ({ ...current, [day]: event.target.value }))} />
        </div>)}
        <button type="button" className="button" disabled={!complete || write.sending} onClick={() => void submit()}>
          {write.sending ? '기록 중' : '실제 판매량 기록'}
        </button>
        {write.notice && <p role={write.phase.kind === 'blocked' ? 'alert' : 'status'}>{write.notice}</p>}
      </div>
    </details>
  );
}
