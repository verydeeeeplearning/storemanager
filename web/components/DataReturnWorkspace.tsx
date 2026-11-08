'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { displayDateTime } from '@/lib/display-date';
import { requestStandard } from '@/lib/operation-standards';
import { RETURN_KIND_LABELS, parseReturnArtifact, parseReturnRequest, parseReturnRequests,
  type ReturnArtifact, type ReturnKind, type ReturnRequest } from '@/lib/data-return';
import styles from './DataReturnWorkspace.module.css';

const API = '/api/data-return/requests';
const stateLabel: Record<string, string> = { requested: '범위 승인 대기', approved: '이용 종료 적용 대기',
  effective: '이용 종료 적용됨', exported: '반환 확인 기록됨', purging: '파기 진행 중',
  completed: '이용 종료 완료', cancelled: '요청 취소', failed: '처리 확인 필요' };
async function read<T>(path: string, parse: (value: unknown) => T | null, body?: unknown, signal?: AbortSignal) {
  const result = await requestStandard(path, parse, { ...(body === undefined ? {} : { method: 'POST', body }), signal });
  if (!result.ok) throw new Error(result.error.status === 409
    ? '자료나 진행 상태가 바뀌었습니다. 요청을 새로고침해 확인해 주세요. 자료가 달라졌다면 반환 범위를 다시 검토해 주세요.' : result.error.message);
  return result.data;
}

export function DataReturnWorkspace({ canManage, stores }: { canManage: boolean; stores: readonly { id: string; name: string }[] }) {
  const [storeId, setStoreId] = useState(stores[0]?.id ?? '');
  const [requests, setRequests] = useState<ReturnRequest[] | null>(null);
  const [selectedId, setSelectedId] = useState('');
  const [effectiveAt, setEffectiveAt] = useState('');
  const [cutoffAt, setCutoffAt] = useState('');
  const [authority, setAuthority] = useState('');
  const [kinds, setKinds] = useState<ReturnKind[]>(['store_profile', 'sales', 'operations']);
  const [scopeConfirmed, setScopeConfirmed] = useState(false);
  const [shutdownConfirmed, setShutdownConfirmed] = useState(false);
  const [downloadStarted, setDownloadStarted] = useState(false);
  const [receiptConfirmed, setReceiptConfirmed] = useState(false);
  const [prepared, setPrepared] = useState<ReturnArtifact | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const preparationKey = useRef<string | null>(null);
  const selected = requests?.find((item) => item.requestId === selectedId) ?? requests?.[0] ?? null;
  const artifact = prepared ?? selected?.latestArtifact ?? null;
  const replacementId = selected?.replacedByRequestId;
  const reload = useCallback(async () => {
    const values = await read(`${API}?storeId=${encodeURIComponent(storeId)}`, parseReturnRequests);
    setRequests(values);
  }, [storeId]);
  useEffect(() => {
    if (!canManage || !storeId) return;
    const controller = new AbortController();
    void read(`${API}?storeId=${encodeURIComponent(storeId)}`, parseReturnRequests, undefined, controller.signal)
      .then((values) => { if (!controller.signal.aborted) setRequests(values); })
      .catch((error) => { if (!controller.signal.aborted) setError(error.message); });
    return () => controller.abort();
  }, [canManage, storeId]);
  function resetArtifact() { setPrepared(null); setDownloadStarted(false); setReceiptConfirmed(false); preparationKey.current = null; setShutdownConfirmed(false); }
  async function act(action: () => Promise<void>) {
    setBusy(true); setError(''); setNotice('');
    try { await action(); } catch (error) { setError(error instanceof Error ? error.message : '요청 결과를 확인해 주세요.'); }
    finally { setBusy(false); }
  }
  async function create() {
    const result = await read(API, parseReturnRequest, { storeId, effectiveAt: `${effectiveAt}:00+09:00`,
      returnCutoffAt: `${cutoffAt}:00+09:00`, returnKinds: kinds, authorityRef: authority });
    setSelectedId(result.requestId); resetArtifact(); await reload();
    setNotice('이용 종료·반환 요청을 기록했습니다. 범위 승인과 이용 종료 적용은 다음 단계에서 진행합니다.');
  }
  async function transition(action: 'approve' | 'activate') {
    if (!selected) return;
    await read(`${API}/${selected.requestId}/${action}`, parseReturnRequest, {});
    await reload(); setShutdownConfirmed(false);
  }
  async function prepare() {
    if (!selected) return;
    if (artifact || preparationKey.current === null) preparationKey.current = crypto.randomUUID();
    const result = await read(`${API}/${selected.requestId}/artifacts`, parseReturnArtifact,
      { idempotencyKey: preparationKey.current });
    setPrepared(result); setDownloadStarted(false); setReceiptConfirmed(false);
    await reload(); setNotice('반환 파일의 건수와 검증값을 준비했습니다.');
  }
  async function replaceScope() {
    if (!selected) return;
    const result = await read(`${API}/${selected.requestId}/replacement`, parseReturnRequest, {});
    setSelectedId(result.requestId); resetArtifact(); await reload();
    setNotice('새 반환 범위를 확인한 뒤 승인해 주세요. 기존 이용 종료 상태는 유지됩니다.');
  }
  async function download() {
    if (!selected || !artifact) return;
    const response = await fetch(`${API}/${selected.requestId}/artifacts/${artifact.artifactId}`, { cache: 'no-store' });
    if (!response.ok) throw new Error('자료가 바뀌었거나 접근할 수 없습니다. 요청과 권한을 확인해 주세요. 자료가 달라졌다면 반환 범위를 다시 검토해 주세요.');
    const bytes = await response.arrayBuffer();
    const digest = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)), (byte) => byte.toString(16).padStart(2, '0')).join('');
    if (digest !== artifact.contentSha256 || bytes.byteLength !== artifact.byteCount) throw new Error('파일 검증값이 일치하지 않아 내려받기를 중단했습니다.');
    const url = URL.createObjectURL(new Blob([bytes], { type: 'application/json' }));
    const link = document.createElement('a'); link.href = url; link.download = `store-return-${artifact.artifactId}.json`;
    document.body.append(link); link.click(); link.remove(); window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    setDownloadStarted(true); setNotice('검증한 파일의 다운로드를 시작했습니다. 파일을 확인한 뒤 반환 확인을 기록해 주세요.');
  }
  async function acknowledge() {
    if (!selected || !artifact || !downloadStarted || !receiptConfirmed) return;
    await read(`${API}/${selected.requestId}/exported`, parseReturnRequest, { artifactRef: artifact.artifactRef });
    await reload(); setNotice('검증한 반환 파일의 확인 기록을 남겼습니다.');
  }
  if (!canManage) return <p>점주·본사 관리자만 이용 종료와 자료 반환을 관리할 수 있습니다.</p>;
  return <div className={styles.layout}>
    <p>이용을 종료할 매장과 반환 범위를 검토합니다. 이용 종료를 적용하면 해당 매장의 신규 자료와 업무 시작이 차단됩니다.</p>
    <p>반환 파일은 선택한 기준시점까지의 원본 행을 대상으로 준비 당시 값을 담습니다. 선택한 업로드 문서 원본도 포함할 수 있습니다. 과거 상태 복원, 점검 첨부 파일과 외부 검색 자료는 별도 대상입니다.</p>
    {error && <p role="alert">{error}</p>}{notice && <p role="status">{notice}</p>}
    <label className={styles.field}>대상 매장<select value={storeId} disabled={busy} onChange={(e) => { setStoreId(e.target.value); setRequests(null); setSelectedId(''); resetArtifact(); setScopeConfirmed(false); }}><option value="">매장 선택</option>{stores.map((store) => <option key={store.id} value={store.id}>{store.name}</option>)}</select></label>
    <section className="staff-card"><h2>1. 이용 종료·반환 요청</h2>
      <div className={styles.fields}>
        <label className={styles.field}>이용 종료 효력 시각(한국 표준시)<input type="datetime-local" value={effectiveAt} disabled={busy} onChange={(e) => { setEffectiveAt(e.target.value); setScopeConfirmed(false); }} /></label>
        <label className={styles.field}>반환 자료 기준시점(한국 표준시)<input type="datetime-local" value={cutoffAt} disabled={busy} onChange={(e) => { setCutoffAt(e.target.value); setScopeConfirmed(false); }} /></label>
      </div>
      <label className={styles.field}>이용 종료·반환 근거(계약·요청번호)<input value={authority} maxLength={500} disabled={busy} onChange={(e) => { setAuthority(e.target.value); setScopeConfirmed(false); }} /></label>
      <fieldset className={styles.scope}><legend>반환 범위</legend>{Object.entries(RETURN_KIND_LABELS).map(([key, label]) => <label key={key} className={styles.check}><input type="checkbox" checked={kinds.includes(key as ReturnKind)} disabled={busy} onChange={(e) => { setKinds(e.target.checked ? [...kinds, key as ReturnKind] : kinds.filter((kind) => kind !== key)); setScopeConfirmed(false); }} />{label}</label>)}</fieldset>
      <label className={styles.check}><input type="checkbox" checked={scopeConfirmed} disabled={busy} onChange={(e) => setScopeConfirmed(e.target.checked)} />선택한 매장과 기준시각, 반환 범위를 확인했습니다.</label>
      <button className="button primary" disabled={busy || !storeId || !effectiveAt || !cutoffAt || !authority.trim() || !kinds.length || !scopeConfirmed} onClick={() => void act(create)}>이용 종료·반환 요청 기록</button>
    </section>
    <section className="staff-card"><h2>2. 요청 검토와 이용 종료 적용</h2>
      <button className="button secondary" disabled={busy || !storeId} onClick={() => void act(reload)}>요청 목록 새로고침</button>
      {requests?.length === 0 && <p>기록된 이용 종료 요청이 없습니다.</p>}
      {requests && requests.length > 0 && <label className={styles.field}>확인할 요청<select value={selected?.requestId ?? ''} disabled={busy} onChange={(e) => { setSelectedId(e.target.value); resetArtifact(); }}>{requests.map((item) => <option key={item.requestId} value={item.requestId}>{displayDateTime(item.effectiveAt, { year: 'always' })} · {stateLabel[item.status]}</option>)}</select></label>}
      {selected && <>
        <p>{stateLabel[selected.status]}</p>
        {replacementId && <>
          <p>이 요청의 반환 범위는 새 요청으로 대체됐습니다. 기존 이용 종료는 유지됩니다.</p>
          <button className="button secondary" disabled={busy} onClick={() => { setSelectedId(replacementId); resetArtifact(); }}>새 반환 요청 보기</button>
        </>}
        <p>자료 기준시점: {displayDateTime(selected.returnCutoffAt, { year: 'always' })}</p>
        <ul>{selected.items.filter((item) => item.included).map((item) => <li key={item.resourceKind}>{RETURN_KIND_LABELS[item.resourceKind as ReturnKind] ?? item.resourceKind}: {item.rowCount}건</li>)}</ul>
        {selected.status === 'requested' && <button className="button primary" disabled={busy} onClick={() => void act(() => transition('approve'))}>요청 범위 승인</button>}
        {selected.status === 'approved' && <>
          <label className={styles.check}><input type="checkbox" checked={shutdownConfirmed} disabled={busy} onChange={(e) => setShutdownConfirmed(e.target.checked)} />효력시각에 이 매장의 신규 업무와 자료 등록을 차단하는 데 동의합니다.</label>
          <button className="button primary" disabled={busy || !shutdownConfirmed} onClick={() => void act(() => transition('activate'))}>이용 종료 적용</button>
        </>}
      </>}
    </section>
    {selected && !replacementId && ['effective', 'exported'].includes(selected.status) && <section className="staff-card"><h2>3. 반환 파일 준비·확인</h2>
      <p>한 번에 자료 종류별 최대 10,000건, 파일 최대 16MB를 준비합니다. 승인한 자료가 달라지면 반환 범위를 다시 검토하고 승인해 주세요. 기존 이용 종료는 유지됩니다.</p>
      <button className="button secondary" disabled={busy} onClick={() => void act(replaceScope)}>반환 범위 다시 검토</button>
      <button className="button secondary" disabled={busy} onClick={() => void act(prepare)}>{artifact ? '반환 파일 다시 준비' : '반환 파일 준비'}</button>
      {artifact && <>
        <p>반환 파일 {artifact.version}차 · {artifact.byteCount.toLocaleString('ko-KR')}바이트</p>
        <ul>{Object.entries(artifact.rowCounts).map(([kind, count]) => <li key={kind}>{RETURN_KIND_LABELS[kind as ReturnKind] ?? kind}: {count}건</li>)}</ul>
        <details><summary>파일 검증값</summary><p className={styles.digest}>{artifact.contentSha256}</p></details>
        <button className="button primary" disabled={busy} onClick={() => void act(download)}>반환 파일 내려받기</button>
        <label className={styles.check}><input type="checkbox" checked={receiptConfirmed} disabled={busy || !downloadStarted} onChange={(e) => setReceiptConfirmed(e.target.checked)} />반환 파일을 내려받아 확인했습니다.</label>
        <button className="button secondary" disabled={busy || !downloadStarted || !receiptConfirmed} onClick={() => void act(acknowledge)}>반환 확인 기록</button>
      </>}
    </section>}
  </div>;
}
