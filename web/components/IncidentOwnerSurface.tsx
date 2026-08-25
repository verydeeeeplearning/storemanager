'use client';

import { useCallback, useEffect, useState } from 'react';

import { parseIncidentList, type IncidentSummary } from '@/lib/incident-types';
import type { SurfaceDefinition } from '@/lib/surfaces';

type StoreOption = { id: string; name: string };
type Props = { definition: SurfaceDefinition };

function displayTime(value: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return '시각 확인 필요';
  return new Intl.DateTimeFormat('ko-KR', {
    timeZone: 'Asia/Seoul',
    month: 'long',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(parsed);
}

export function IncidentOwnerSurface({ definition }: Props) {
  const [stores, setStores] = useState<StoreOption[]>([]);
  const [storeId, setStoreId] = useState('');
  const [items, setItems] = useState<IncidentSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState('');

  const loadIncidents = useCallback(async (selectedStore: string, signal?: AbortSignal) => {
    if (!selectedStore) return;
    setLoading(true);
    setMessage('');
    try {
      const response = await fetch(
        `/api/incidents?storeId=${encodeURIComponent(selectedStore)}`,
        { cache: 'no-store', signal },
      );
      const payload: unknown = await response.json().catch(() => null);
      const parsed = response.ok ? parseIncidentList(payload) : null;
      if (!parsed) throw new Error('invalid incident response');
      if (!signal?.aborted) setItems(parsed);
    } catch (error) {
      if (signal?.aborted) return;
      setItems([]);
      setMessage('사건 현황을 불러오지 못했습니다. 안전 판단이나 해결 상태를 추정하지 않습니다.');
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    fetch('/api/stores', { cache: 'no-store', signal: controller.signal })
      .then((response) => response.ok ? response.json() : Promise.reject(new Error('stores')))
      .then((payload: { items?: StoreOption[]; default_store_id?: string | null }) => {
        if (controller.signal.aborted) return;
        const nextStores = payload.items ?? [];
        const preferred = nextStores.some((item) => item.id === payload.default_store_id)
          ? (payload.default_store_id ?? '')
          : (nextStores[0]?.id ?? '');
        setStores(nextStores);
        setStoreId(preferred);
        if (!preferred) {
          setLoading(false);
          setMessage('조회 가능한 매장이 없습니다.');
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setLoading(false);
          setMessage('매장 권한을 확인하지 못했습니다.');
        }
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!storeId) return;
    const controller = new AbortController();
    void loadIncidents(storeId, controller.signal);
    return () => controller.abort();
  }, [loadIncidents, storeId]);

  return (
    <>
      <section className="hero">
        <p className="eyebrow">{definition.eyebrow}</p>
        <h1>{definition.title}</h1>
        <p className="hero-summary">{definition.summary}</p>
      </section>
      <section className="content-grid">
        <div className="panel">
          <div className="panel-title-row">
            <h2 className="panel-title">열린 사건과 후속 확인</h2>
            <span className="read-only-badge">기록만 합니다 · 밖으로 나가는 조치 없음</span>
          </div>
          {loading ? <p role="status">사건 현황을 불러오는 중입니다.</p> : null}
          {!loading && items.length === 0 && !message ? (
            <p className="briefing-empty">보고된 사건이 없습니다.</p>
          ) : null}
          {items.map((item) => (
            <article className="list-row" key={item.incidentId}>
              <div>
                <p className="briefing-meta">
                  {item.severity} · {item.incidentType} · 신뢰도 {Math.round(item.confidence * 100)}%
                </p>
                <h3>{item.state}</h3>
                <p>다음 확인 {displayTime(item.nextCheckAt)}</p>
                {item.humanFirstRequired ? (
                  <strong>사람·긴급기관 대응이 Agent 절차보다 우선입니다.</strong>
                ) : null}
              </div>
              <div className="briefing-state">
                <span>{item.runbookStatus === 'reviewed_frozen' ? '검토된 runbook' : 'runbook 검토 대기'}</span>
                <small>시작 {displayTime(item.startedAt)}</small>
              </div>
            </article>
          ))}
        </div>
        <aside className="panel action-panel">
          <h2>범위</h2>
          <label className="field" htmlFor="incident-store">
            대상 매장
            <select id="incident-store" value={storeId} onChange={(event) => setStoreId(event.target.value)}>
              {stores.map((store) => <option key={store.id} value={store.id}>{store.name}</option>)}
            </select>
          </label>
          <button
            className="button secondary"
            disabled={!storeId || loading}
            onClick={() => { void loadIncidents(storeId); }}
          >
            안전하게 새로고침
          </button>
          <div className="guardrail">
            외부 연락·물리 조치·의료·법률·기관 판단은 실행하지 않습니다. 긴급 상황은 112·119와 현장 책임자에게 먼저 연락하세요.
          </div>
          {message ? <div className="toast" role="status">{message}</div> : null}
        </aside>
      </section>
    </>
  );
}
