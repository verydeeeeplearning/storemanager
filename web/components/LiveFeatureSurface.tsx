'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';

import { LaborCorrectionSection } from '@/components/LaborCorrectionSection';
import { seoulToday } from '@/lib/business-date';
import {
  parseDossier,
  parseLiveFeature,
  type DossierView,
  type LiveFeatureView,
  type LiveFetchableSurface,
} from '@/lib/live-feature-types';
import { SurfaceHero } from '@/components/SurfaceHero';
import type { SurfaceDefinition } from '@/lib/surfaces';

type StoreOption = { id: string; name: string };
type Props = {
  definition: SurfaceDefinition;
  surface: LiveFetchableSurface;
  /** `AppShell` 이 제목을 그리는 화면 — 본문 `<h1>` 을 빼 중복을 없앤다. */
  shellOwnsHeading?: boolean;
};
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

function weekRange(anchor: string): { from: string; to: string } {
  const date = new Date(`${anchor}T00:00:00Z`);
  const day = date.getUTCDay() || 7;
  date.setUTCDate(date.getUTCDate() - day + 1);
  const from = date.toISOString().slice(0, 10);
  date.setUTCDate(date.getUTCDate() + 6);
  return { from, to: date.toISOString().slice(0, 10) };
}

function endpoint(surface: LiveFetchableSurface, storeId: string, date: string): string {
  const store = encodeURIComponent(storeId);
  if (surface === 'schedule') {
    const range = weekRange(date);
    return `/api/schedules?storeId=${store}&dateFrom=${range.from}&dateTo=${range.to}`;
  }
  if (surface === 'labor') return `/api/labor/close?storeId=${store}&month=${date.slice(0, 7)}`;
  if (surface === 'margin') return `/api/finance/margins?storeId=${store}&date=${date}`;
  if (surface === 'grants') return `/api/grants/matches?storeId=${store}`;
  if (surface === 'orders') return `/api/inventory/status?storeId=${store}`;
  if (surface === 'reviews') return `/api/customer-cases?storeId=${store}`;
  if (surface === 'monitoring') return `/api/ops/monitor?storeId=${store}`;
  if (surface === 'forecast') return `/api/ops/demand-forecasts?storeId=${store}`;
  if (surface === 'franchise') return `/api/ops/franchise-roadmaps?storeId=${store}`;
  if (surface === 'social') return `/api/growth/social-posts?storeId=${store}`;
  if (surface === 'location') return `/api/growth/location-briefs?storeId=${store}`;
  // 🔒 **catch-all 이었다.** 매핑에 없는 화면이 조용히 *캠페인* 데이터를 받았다 —
  //    빠뜨린 화면이 빈 화면이 아니라 **남의 데이터를 그린다**(`[[hard-fail-default-needs-a-supplier]]`).
  //    이제 `campaigns` 만 여기로 오고, 새 화면을 더하면서 매핑을 잊으면 타입이 막는다.
  return `/api/growth/campaign-opportunities?storeId=${store}&date=${date}`;
}

function contextLabel(surface: LiveFetchableSurface): string {
  if (surface === 'schedule') return '기준 주';
  if (surface === 'labor') return '급여 월';
  if (['margin', 'campaigns'].includes(surface)) return '영업일';
  return '현재 projection';
}

export function LiveFeatureSurface({ definition, surface, shellOwnsHeading }: Props) {
  const [stores, setStores] = useState<StoreOption[]>([]);
  const [storeId, setStoreId] = useState('');
  const [date, setDate] = useState(seoulToday);
  const [view, setView] = useState<LiveFeatureView | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [dossierId, setDossierId] = useState('');
  const [dossier, setDossier] = useState<DossierView | null>(null);
  const [dossierLoading, setDossierLoading] = useState(false);

  const dateControl = useMemo(() => ['schedule', 'labor', 'margin', 'campaigns'].includes(surface), [surface]);

  const load = useCallback(async (selectedStore: string, selectedDate: string, signal?: AbortSignal) => {
    if (!selectedStore) return;
    setLoading(true); setError('');
    try {
      const response = await fetch(endpoint(surface, selectedStore, selectedDate), { cache: 'no-store', signal });
      const payload: unknown = await response.json().catch(() => null);
      const parsed = response.ok ? parseLiveFeature(surface, payload) : null;
      if (!parsed) throw new Error('invalid live projection');
      if (!signal?.aborted) setView(parsed);
    } catch {
      if (!signal?.aborted) {
        setView(null);
        setError('운영 projection을 불러오지 못했습니다. 연결이 복구될 때까지 숫자나 완료 상태를 추정하지 않습니다.');
      }
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [surface]);

  useEffect(() => {
    const controller = new AbortController();
    fetch('/api/stores', { cache: 'no-store', signal: controller.signal })
      .then((response) => response.ok ? response.json() : Promise.reject(new Error('stores')))
      .then((payload: unknown) => {
        if (controller.signal.aborted || typeof payload !== 'object' || payload === null) return;
        const raw = payload as { items?: unknown; default_store_id?: unknown };
        const next = Array.isArray(raw.items)
          ? raw.items.filter((item): item is StoreOption => typeof item === 'object' && item !== null
            && typeof (item as StoreOption).id === 'string' && UUID.test((item as StoreOption).id)
            && typeof (item as StoreOption).name === 'string' && (item as StoreOption).name.length <= 200)
          : [];
        const preferred = typeof raw.default_store_id === 'string' && next.some((item) => item.id === raw.default_store_id)
          ? raw.default_store_id : (next[0]?.id ?? '');
        setStores(next); setStoreId(preferred);
        if (!preferred) { setLoading(false); setError('조회 가능한 매장이 없습니다.'); }
      })
      .catch(() => {
        if (!controller.signal.aborted) { setLoading(false); setError('매장 권한을 확인하지 못했습니다.'); }
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!storeId) return;
    const controller = new AbortController();
    void load(storeId, date, controller.signal);
    return () => controller.abort();
  }, [date, load, storeId]);

  async function loadDossier() {
    if (!UUID.test(dossierId)) {
      setDossier(null); setError('준비실 UUID를 확인해 주세요.'); return;
    }
    setDossierLoading(true); setError('');
    try {
      const response = await fetch(`/api/grants/dossiers/${encodeURIComponent(dossierId)}`, { cache: 'no-store' });
      const payload: unknown = await response.json().catch(() => null);
      const parsed = response.ok ? parseDossier(payload) : null;
      if (!parsed) throw new Error('invalid dossier');
      setDossier(parsed);
    } catch {
      setDossier(null); setError('지원사업 준비실을 불러오지 못했습니다. 제출 완료로 추정하지 않습니다.');
    } finally { setDossierLoading(false); }
  }

  return (
    <>
      <SurfaceHero definition={definition} live shellOwnsHeading={shellOwnsHeading} />
      {view ? <section className="metrics" aria-label="실시간 지표">
        {view.metrics.map((metric) => <article className="metric" data-tone={metric.tone} key={metric.label}>
          <div className="metric-label">{metric.label}</div><div className="metric-value">{metric.value}</div>
        </article>)}
      </section> : null}
      <section className="content-grid">
        <div className="panel">
          <div className="panel-title-row">
            <h2 className="panel-title">지금 상태</h2>
            {view ? <span className="read-only-badge">{view.stale ? 'stale · 재확인 필요' : 'live · no-store'}</span> : null}
          </div>
          {loading ? <p className="surface-state--busy" role="status" aria-busy="true">운영 데이터를 불러오는 중입니다.</p> : null}
          {!loading && !error && view?.cards.length === 0 ? <p className="live-state">현재 범위에 기록이 없습니다. 0이 아닌 “빈 결과”로 표시합니다.</p> : null}
          {view?.cards.map((card) => <article className="list-row" key={card.id}>
            <div><h3>{card.title}</h3><p>{card.body}</p>{card.meta ? <small>{card.meta}</small> : null}</div>
            <span className="status">{card.status}</span>
          </article>)}
          {surface === 'labor' && storeId ? (
            <LaborCorrectionSection storeId={storeId} month={date.slice(0, 7)} />
          ) : null}
          {surface === 'grants' && dossier ? <section className="dossier-room" aria-label="지원사업 준비실">
            <div className="panel-title-row"><h2 className="panel-title">준비실 {dossier.caseId}</h2><span className="status">{dossier.state} · v{dossier.version}</span></div>
            {dossier.questions.map((question) => <article className="list-row" key={question.field}>
              <div><h3>{question.field}</h3><p>{question.reasonRef}</p></div><span className="status">{question.answered ? '응답 기록됨' : '사실 입력 필요'}</span>
            </article>)}
            {dossier.artifacts.map((artifact) => <article className="list-row" key={artifact.version}>
              <div><h3>근거 artifact v{artifact.version}</h3><p>{artifact.contentRef}</p></div><span className="status">citation {artifact.citations} · conflict {artifact.conflicts}</span>
            </article>)}
            <p className="live-state">{dossier.manualSubmission ? '사용자 수동 제출 attestation이 있습니다. provider receipt로 간주하지 않습니다.' : '외부 포털 제출은 사용자가 직접 하며, 이 준비실은 제출하지 않습니다.'}</p>
          </section> : null}
        </div>
        <aside className="panel action-panel">
          <h2>조회 범위</h2>
          <label className="field" htmlFor="live-store">매장
            <select id="live-store" value={storeId} disabled={loading || stores.length === 0} onChange={(event) => setStoreId(event.target.value)}>
              {stores.length === 0 ? <option value="">선택 가능한 매장 없음</option> : null}
              {stores.map((store) => <option key={store.id} value={store.id}>{store.name}</option>)}
            </select>
          </label>
          {dateControl ? <label className="field" htmlFor="live-date">{contextLabel(surface)}
            <input id="live-date" type={surface === 'labor' ? 'month' : 'date'} value={surface === 'labor' ? date.slice(0, 7) : date} onChange={(event) => setDate(surface === 'labor' ? `${event.target.value}-01` : event.target.value)} />
          </label> : null}
          <button className="button secondary" disabled={!storeId || loading} onClick={() => void load(storeId, date)}>안전하게 새로고침</button>
          {surface === 'grants' ? <>
            <label className="field" htmlFor="dossier-id">준비실 UUID
              <input id="dossier-id" value={dossierId} onChange={(event) => setDossierId(event.target.value)} placeholder="매니저 케이스의 준비실 UUID" />
            </label>
            <button className="button secondary" disabled={dossierLoading} onClick={() => void loadDossier()}>{dossierLoading ? '준비실 확인 중' : '준비실 근거 보기'}</button>
          </> : null}
          {view ? <dl className="live-evidence">
            <div><dt>source</dt><dd>{view.sourceMode}</dd></div>
            <div><dt>delivery</dt><dd>{view.deliveryEvidence}</dd></div>
            <div><dt>effect</dt><dd>{view.effectCapability}</dd></div>
            {view.executionStatus ? <div><dt>execution</dt><dd>{view.executionStatus}</dd></div> : null}
            {view.statusBasis ? <div><dt>basis</dt><dd>{view.statusBasis}</dd></div> : null}
          </dl> : null}
          {view?.warnings.map((warning) => <div className="guardrail" key={warning}>{warning}</div>)}
          {definition.guardrail ? <div className="guardrail">{definition.guardrail}</div> : null}
          {error ? <div className="toast" role="alert">{error}</div> : null}
        </aside>
      </section>
    </>
  );
}
