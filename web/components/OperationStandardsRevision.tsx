'use client';

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import { isDistributionId as isUuid } from '@/lib/operation-distributions';
import { displayDateTime } from '@/lib/display-date';
import { parseStandardHead, parseStandardSource, requestStandard,
  type AuthoringFailure, type RevisionStart, type StandardHead, type StandardSource } from '@/lib/operation-standards';
import { OperationInstructionPreview } from './OperationInstructionPreview';
import styles from './OperationStandardsAuthor.module.css';

type Props = {
  stores: readonly { id: string; name: string }[]; storesAvailable: boolean; disabled: boolean;
  onStart: (start: RevisionStart) => void;
};
const API = '/api/operation-standards';
const instantLabel = (value: string) => displayDateTime(value, { year: 'always' }) ?? '시각 확인 필요';
const readFailure = (error: AuthoringFailure): AuthoringFailure => error.status === 502
  ? { ...error, message: '기준 내용을 정확히 확인하지 못했습니다. 대상과 원본 정보를 확인하고 다시 불러와 주세요.' } : error;
function unsupportedLabel(field: string) {
  const labels: Record<string, string> = { recurrence: '반복 일정', recurrenceExpr: '반복 일정식',
    triggerKind: '시작 방식', anchor: '일정 기준', leadDays: '사전 알림', gates: '시작 조건',
    items: '항목 내용 또는 순서', manualBody: '수기 입력 범위를 벗어난 설정' };
  if (field.startsWith('items.') && field.endsWith('.provisional')) return '항목의 임시 기준 표시';
  if (field.startsWith('items.') && field.endsWith('.defaultSource')) return '항목의 기준 출처';
  return labels[field] ?? '수기 작성으로 표현하지 못하는 기준 설정';
}

export function OperationStandardsRevision({ stores, storesAvailable, disabled, onStart }: Props) {
  const [storeId, setStoreId] = useState<string | null>(null);
  const [kind, setKind] = useState('open');
  const [head, setHead] = useState<StandardHead | null>(null);
  const [source, setSource] = useState<StandardSource | null>(null);
  const [templateId, setTemplateId] = useState('');
  const [version, setVersion] = useState('1');
  const [error, setError] = useState<AuthoringFailure | null>(null);
  const [loading, setLoading] = useState(false);
  const pending = useRef<AbortController | null>(null);

  useEffect(() => () => pending.current?.abort(), []);

  function clearSelection() {
    pending.current?.abort(); setLoading(false); setHead(null); setSource(null); setError(null);
    setTemplateId(''); setVersion('1');
  }
  function scopeLabel(id: string | null) {
    return id === null ? '본사 공통 기준' : `${stores.find((store) => store.id === id)?.name ?? `매장 (${id.slice(0, 8)})`} 자체 기준`;
  }
  async function loadHead() {
    if (disabled) return;
    pending.current?.abort(); const controller = new AbortController(); pending.current = controller;
    setLoading(true); setError(null); setHead(null); setSource(null);
    const query = new URLSearchParams({ operationKind: kind });
    if (storeId) query.set('storeId', storeId);
    const result = await requestStandard(`${API}/head?${query}`, (value) => {
      const parsed = parseStandardHead(value);
      return parsed?.storeId === storeId && parsed.operationKind === kind ? parsed : null;
    }, { signal: controller.signal });
    if (controller.signal.aborted) return;
    if (result.ok) {
      const initial = result.data.head ?? result.data.effective;
      setHead(result.data); setSource(initial); setTemplateId(initial?.templateId ?? ''); setVersion('1');
    } else setError(readFailure(result.error));
    setLoading(false);
  }
  async function loadSource() {
    if (!head || disabled || !isUuid(templateId) || !/^[1-9]\d*$/.test(version) || !Number.isSafeInteger(Number(version))) return;
    pending.current?.abort(); const controller = new AbortController(); pending.current = controller;
    setLoading(true); setError(null); setSource(null);
    const result = await requestStandard(`${API}/sources/${encodeURIComponent(templateId)}/${version}`, (value) => {
      const parsed = parseStandardSource(value);
      return parsed?.templateId === templateId && parsed.templateVersion === Number(version)
        && parsed.declaration.operationKind === head.operationKind ? parsed : null;
    }, { signal: controller.signal });
    if (controller.signal.aborted) return;
    if (result.ok) setSource(result.data); else setError(readFailure(result.error));
    setLoading(false);
  }
  function start() {
    if (!head || disabled || loading || !source?.manualBody || source.unsupportedFields.length > 0) return;
    onStart({ storeId: head.storeId, expectedBaseVersion: head.head?.templateVersion ?? 0,
      body: source.manualBody, source });
  }

  return <details className="staff-card">
    <summary>기존 기준 개정·매장 예외·과거 내용 복원</summary>
    <p>다음 초안의 대상과 원본을 선택합니다. 아래의 새 초안 작성 버튼을 눌러야 작성 중인 내용이 바뀝니다.</p>
    <div className={styles.fields}>
      <label className={styles.field}>새 초안 대상<select value={storeId ?? ''} disabled={disabled} onChange={(event) => { clearSelection(); setStoreId(event.target.value || null); }}>
        <option value="">본사 공통 기준</option>
        {storesAvailable && stores.map((store) => <option key={store.id} value={store.id}>{store.name} 자체 기준</option>)}
      </select></label>
      <label className={styles.field}>불러올 점검 종류<select value={kind} disabled={disabled} onChange={(event) => { clearSelection(); setKind(event.target.value); }}>
        <option value="open">개점 점검</option><option value="close">마감 점검</option>
      </select></label>
    </div>
    {!storesAvailable && <p>매장 목록을 확인하지 못했습니다. 매장 자체 기준은 목록이 복구된 뒤 선택할 수 있습니다.</p>}
    <button type="button" className="button secondary" disabled={disabled || loading} onClick={() => void loadHead()}>선택한 대상의 기준 불러오기</button>
    {loading && <p role="status" aria-busy="true">기준을 불러오고 있습니다.</p>}
    {error && <div role="alert"><p>{error.message}</p>{error.status === 401 && <Link href="/login">다시 로그인</Link>}</div>}
    {head && <div>
      <p>조회 시각: {instantLabel(head.observedAt)}</p>
      <p>{head.effective ? `현재 적용 기준: ${scopeLabel(head.effective.storeId)} · 버전 ${head.effective.templateVersion}` : '현재 적용 기준: 없음'}</p>
      <p>{head.head ? `최고 발행 기준: 버전 ${head.head.templateVersion}${Date.parse(head.head.effectiveFrom) > Date.parse(head.observedAt) ? ' · 발효 예정' : ''} · ${instantLabel(head.head.effectiveFrom)} 발효` : '선택한 대상에 발행한 기준이 없습니다.'}</p>
      {head.overridden && <p>현재 본사 기준보다 매장 자체 기준이 우선합니다.</p>}
      <p>새 초안 발행 예정 버전: {(head.head?.templateVersion ?? 0) + 1} · 대상: {scopeLabel(head.storeId)}</p>
      <div className={styles.actions}>
        {head.effective && <button type="button" className="button secondary" disabled={disabled || loading} onClick={() => { setSource(head.effective); setError(null); }}>현재 적용 내용 선택</button>}
        {head.head && <button type="button" className="button secondary" disabled={disabled || loading} onClick={() => { setSource(head.head); setError(null); }}>최고 발행 내용 선택</button>}
        {!head.head && !head.effective && <button type="button" className="button secondary" disabled={disabled || loading} onClick={() => onStart({ storeId: head.storeId, expectedBaseVersion: 0,
          body: { operationKind: head.operationKind, timezone: 'Asia/Seoul', calendarRule: null, items: [] }, source: null })}>선택한 대상의 빈 첫 초안 작성</button>}
      </div>
      <fieldset className={styles.item} disabled={disabled || loading}>
        <legend>과거 내용 또는 다른 기준을 원본으로 선택</legend>
        <div className={styles.fields}>
          <label className={styles.field}>복원할 원본 기준 ID<input value={templateId} onChange={(event) => { setTemplateId(event.target.value.trim().toLowerCase()); setSource(null); setError(null); }} maxLength={36} /></label>
          <label className={styles.field}>복원할 원본 버전<input type="number" min={1} step={1} value={version} onChange={(event) => { setVersion(event.target.value); setSource(null); setError(null); }} /></label>
        </div>
        <button type="button" className="button secondary" disabled={!isUuid(templateId) || !/^[1-9]\d*$/.test(version)} onClick={() => void loadSource()}>과거 원본 불러오기</button>
      </fieldset>
      {source && <div>
        <p>선택한 원본: {scopeLabel(source.storeId)} · 버전 {source.templateVersion}</p>
        <OperationInstructionPreview declaration={source.declaration} title="선택한 원본 내용 (읽기 전용)" />
        {!source.manualBody && <div role="note">
          <p>이 원본의 설정을 빠짐없이 옮길 수 없어 수기 초안으로 개정하거나 복원할 수 없습니다. 원본 내용만 확인할 수 있습니다.</p>
          <p>지원하지 않는 설정: {[...new Set(source.unsupportedFields.map(unsupportedLabel))].join(', ') || '수기 작성 범위를 벗어난 설정'}</p>
        </div>}
        <p>과거 내용도 새 버전으로 발행합니다. 원본은 그대로 보존되며, 새 버전은 별도로 검토해야 합니다.</p>
        {head.storeId && <p>본사 내용을 복사해도 매장 자체 기준으로 발행합니다. 향후 본사 개정을 자동 상속하는 기능은 아닙니다.</p>}
        <button type="button" className="button" disabled={disabled || loading || !source.manualBody || source.unsupportedFields.length > 0} onClick={start}>이 내용으로 새 버전 초안 작성</button>
      </div>}
    </div>}
  </details>;
}
