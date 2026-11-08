'use client';

import { useCallback, useEffect, useId, useState } from 'react';
import Link from 'next/link';
import { INTERACTION_LABEL, interactionMode, readInteraction, readInteractionDefault,
  type InteractionMode, type InteractionDefault, type TaskInteraction } from '@/lib/manager-interaction';

type Command = { store_id: string; mode: InteractionMode; expected_version: number; idempotency_key: string };
async function read(path: string, signal?: AbortSignal) {
  try {
    const response = await fetch(path, { cache: 'no-store', signal });
    return { ok: response.ok, status: response.status, payload: await response.json() as unknown };
  } catch { return { ok: false, status: 0, payload: null }; }
}
export function ManagerTaskInteraction({ caseId, storeId }: { caseId: string; storeId: string }) {
  return <CurrentTaskInteraction key={`${caseId}:${storeId}`} caseId={caseId} storeId={storeId} />;
}
export function ManagerInteractionDefault({ storeId }: { storeId: string }) {
  return <CurrentTaskInteraction key={`default:${storeId}`} storeId={storeId} />;
}
function CurrentTaskInteraction({ caseId, storeId }: { caseId?: string; storeId: string }) {
  const labelId = useId();
  const [current, setCurrent] = useState<InteractionDefault | TaskInteraction | null>();
  const [selected, setSelected] = useState<InteractionMode | ''>('');
  const [pending, setPending] = useState<Command | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const path = caseId ? `/api/manager/cases/${encodeURIComponent(caseId)}/interaction` : '/api/manager/interaction-default';
  const parse = useCallback((payload: unknown) => caseId ? readInteraction(payload, caseId, storeId)
    : readInteractionDefault(payload, storeId), [caseId, storeId]);
  const apply = useCallback((result: Awaited<ReturnType<typeof read>>) => {
      if (!result.ok) {
        setCurrent(undefined);
        setNotice(result.status === 403 ? '이 업무의 진행 방식을 변경할 권한이 없습니다.' : '진행 방식을 불러오지 못했습니다. 다시 확인해 주세요.');
        return;
      }
      const item = parse(result.payload);
      setCurrent(item);
      setSelected(item?.mode ?? '');
      setNotice(item === undefined ? '진행 방식 응답을 확인하지 못했습니다.' : '');
      return item;
  }, [parse]);
  const load = useCallback(async () => { apply(await read(`${path}?store_id=${encodeURIComponent(storeId)}`)); }, [apply, path, storeId]);
  useEffect(() => {
    const controller = new AbortController();
    void read(`${path}?store_id=${encodeURIComponent(storeId)}`, controller.signal)
      .then((result) => { if (!controller.signal.aborted) apply(result); });
    return () => controller.abort();
  }, [apply, path, storeId]);
  async function save() {
    if (!selected || busy || current === undefined) return;
    const command = pending ?? { store_id: storeId, mode: selected, expected_version: current?.version ?? 0,
      idempotency_key: `interaction-${crypto.randomUUID()}` };
    setPending(command);
    setBusy(true);
    try {
      const response = await fetch(path, { method: 'PATCH', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(command) });
      const payload: unknown = await response.json();
      const saved = response.ok ? parse(payload) : undefined;
      if (saved) {
        setPending(null);
        const head = apply(await read(`${path}?store_id=${encodeURIComponent(storeId)}`));
        if (!head || head.version < saved.version || head.version === saved.version && head.mode !== saved.mode) {
          setCurrent(undefined); setNotice('변경 요청은 저장했지만 현재 방식을 확인하지 못했습니다. 다시 확인해 주세요.');
        } else {
          if (!caseId) window.dispatchEvent(new CustomEvent('manager-interaction-default-changed', { detail: storeId }));
          setNotice(head.version > saved.version ? `요청을 기록한 뒤 다른 화면에서 방식이 바뀌었습니다. 현재 방식은 ${INTERACTION_LABEL[head.mode]}입니다.`
            : `${INTERACTION_LABEL[head.mode]}으로 저장했습니다. ${caseId ? '이 업무의 다음 판단부터 적용합니다. 이후 새로 만드는 하위 업무도 이 방식으로 시작합니다.' : '이후 새로 맡기는 업무에 적용합니다. 기존 업무는 유지됩니다.'}`);
        }
      } else if (response.status === 409) {
        setPending(null); await load(); setNotice('다른 화면에서 진행 방식이 바뀌었습니다. 현재 선택을 확인해 주세요.');
      } else if ([400, 401, 403, 404, 422].includes(response.status)) {
        setPending(null);
        if (response.status === 401 || response.status === 403) setCurrent(undefined);
        setNotice('진행 방식을 저장하지 못했습니다. 권한과 현재 업무를 확인해 주세요.');
      } else {
        setNotice('저장 여부를 확인하지 못했습니다. 같은 요청으로 다시 확인해 주세요.');
      }
    } catch {
      setNotice('저장 여부를 확인하지 못했습니다. 같은 요청으로 다시 확인해 주세요.');
    } finally { setBusy(false); }
  }
  return <section className="mgr-task-interaction" aria-labelledby={labelId}>
    <h2 id={labelId}>{caseId ? '이 업무의 진행 방식' : '새 업무의 기본 진행 방식'}</h2>
    {current === null && <p>{caseId ? '아직 선택한 방식이 없습니다. 기존 진행은 유지됩니다.' : '아직 저장된 기본 진행 방식이 없습니다. 업무를 맡길 때 방식을 선택할 수 있습니다.'}</p>}
    {caseId && current && 'source' in current && current.source === 'inherited' && <p>
      상위 업무의 설정 {current.inherited_from_version}번째 판에서 이어받았습니다.{' '}
      <Link href={`/cases/${encodeURIComponent(current.inherited_from_case_id!)}?from=manager`}>상위 업무 보기</Link>
    </p>}
    {caseId && current !== undefined && <p className="reg-hint">이후 새로 만드는 하위 업무에 현재 방식을 이어 줍니다. 이미 있는 하위 업무의 선택은 유지합니다.</p>}
    {current !== undefined && <>
      <label htmlFor={`${labelId}-mode`}>진행 방식</label>
      <select id={`${labelId}-mode`} value={selected} disabled={busy || pending !== null}
        onChange={(event) => { if (interactionMode(event.target.value)) setSelected(event.target.value); }}>
        <option value="" disabled>진행 방식 선택</option>
        <option value="autonomous">알아서 진행</option>
        <option value="collaborative">대화하며 진행</option>
      </select>
      <p>알아서 진행하면 결과를 확인하며 이어갑니다. 대화하며 진행하면 주요 산출물에 의견을 더할 수 있습니다.</p>
      <button type="button" className="button" disabled={busy || !selected || (!pending && current?.mode === selected)}
        onClick={() => void save()}>{busy ? '저장 확인 중' : pending ? '같은 요청으로 저장 확인' : caseId ? '이 업무에 적용' : '새 업무의 기본값으로 저장'}</button>
    </>}
    <p role="status" aria-live="polite" aria-busy={busy || current === undefined && !notice}>{notice || (current === undefined ? '진행 방식을 불러오는 중입니다.' : '')}</p>
    {current === undefined && notice && <button type="button" className="button secondary" onClick={() => void load()}>다시 확인</button>}
  </section>;
}
