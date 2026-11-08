'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { displayDateTime } from '@/lib/display-date';
import { VacancyRevisionPanel } from '@/components/VacancyRevisionPanel';
import { coordinationStateLabel, parseVacancyCoordination, type VacancyCoordinationRead } from '@/lib/vacancy-coordination';
type Load = { kind: 'loading' | 'failed' | 'denied' } | { kind: 'ok'; value: VacancyCoordinationRead };
async function read(vacancyId: string, storeId: string, signal?: AbortSignal): Promise<Load | null> {
  try {
    const response = await fetch(`/api/vacancies/${vacancyId}/coordination`, { cache: 'no-store', signal });
    if (signal?.aborted) return null;
    if ([401, 403, 404, 410].includes(response.status)) return { kind: 'denied' };
    if (!response.ok) return { kind: 'failed' };
    const value = parseVacancyCoordination(await response.json().catch(() => null), vacancyId, storeId);
    return signal?.aborted ? null : value ? { kind: 'ok', value } : { kind: 'failed' };
  } catch { return signal?.aborted ? null : { kind: 'failed' }; }
}
export function VacancyCoordination({ vacancyId, storeId }: { vacancyId: string; storeId: string }) {
  const [load, setLoad] = useState<Load>({ kind: 'loading' });
  const generation = useRef(0);
  const reload = useCallback(async () => {
    const current = ++generation.current;
    const result = await read(vacancyId, storeId);
    if (result && current === generation.current) setLoad(result);
  }, [vacancyId, storeId]);
  useEffect(() => {
    const controller = new AbortController(), current = ++generation.current;
    void read(vacancyId, storeId, controller.signal).then((result) => {
      if (result && current === generation.current) setLoad(result);
    });
    return () => { controller.abort(); generation.current += 1; };
  }, [vacancyId, storeId]);
  const value = load.kind === 'ok' && load.value.vacancyId === vacancyId && load.value.storeId === storeId ? load.value : null;
  return <section className="case-card" aria-label="직원 가능 시간 응답">
    <h2>직원 가능 시간 응답</h2>
    {load.kind === 'denied' ? <p role="alert">이 계정과 매장으로 직원 응답을 볼 수 없습니다.</p>
      : load.kind === 'failed' ? <p role="alert">응답을 불러오지 못했습니다. <button className="button secondary" onClick={reload}>응답 다시 확인</button></p>
        : !value ? <p role="status">응답을 확인하고 있습니다.</p> : <>
          <p>{displayDateTime(value.startAt)} – {displayDateTime(value.endAt)}</p>
          <p className="reg-hint">응답 기록은 확정된 근무표가 아닙니다. 시간을 조정한 뒤 새 초안을 승인해 주세요. 직원의 개인 사유는 공유하지 않습니다.</p>
          {value.responses.length === 0 ? <p>기록된 직원 응답이 없습니다.</p> : <ul>{value.responses.map((item) => <li key={item.staffId}>
            <strong>{item.name}</strong><p>{coordinationStateLabel[item.state]}</p>
            {item.windows.map((window, index) => <p key={index}>가능 시간: {displayDateTime(window.startAt)} – {displayDateTime(window.endAt)}</p>)}
          </li>)}</ul>}
          <button className="button secondary" onClick={reload}>응답 다시 확인</button>
          <VacancyRevisionPanel
            vacancyId={vacancyId}
            candidates={value.responses
              .filter((item) => item.state === 'available')
              .map((item) => ({ staffId: item.staffId, name: item.name }))}
          />
        </>}
  </section>;
}
