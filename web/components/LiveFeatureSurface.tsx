'use client';

import { useCallback, useEffect, useState } from 'react';

import { LaborCorrectionSection } from '@/components/LaborCorrectionSection';
import { seoulToday } from '@/lib/business-date';
import {
  parseLiveFeature,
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

function endpoint(surface: LiveFetchableSurface, storeId: string, date: string): string {
  const store = encodeURIComponent(storeId);
  if (surface === 'labor') return `/api/labor/close?storeId=${store}&month=${date.slice(0, 7)}`;
  if (surface === 'monitoring') return `/api/ops/monitor?storeId=${store}`;
  if (surface === 'forecast') return `/api/ops/demand-forecasts?storeId=${store}`;
  if (surface === 'franchise') return `/api/ops/franchise-roadmaps?storeId=${store}`;
  if (surface === 'social') return `/api/growth/social-posts?storeId=${store}`;
  if (surface === 'location') return `/api/growth/location-briefs?storeId=${store}`;
  // 🔒 **catch-all 이 아니다.** 예전에는 이 자리가 *캠페인* BFF 를 돌려주는 마지막 `return` 이어서
  //    매핑에 없는 화면이 조용히 **남의 데이터**를 받았다(`[[hard-fail-default-needs-a-supplier]]`).
  //    PLAN_70 GS-3 에서 `schedule`·`margin`·`grants`·`orders`·`reviews`·`campaigns` 를 걷어내며
  //    그 폴백도 없앴다. `never` 가 `LiveFetchableSurface` 의 전수를 타입으로 강제한다 — 키를
  //    더하면서 매핑을 잊으면 컴파일이 막고, 런타임에 닿으면 던진다.
  const unmapped: never = surface;
  throw new Error(`endpoint 매핑이 없다: ${String(unmapped)}`);
}

export function LiveFeatureSurface({ definition, surface, shellOwnsHeading }: Props) {
  const [stores, setStores] = useState<StoreOption[]>([]);
  const [storeId, setStoreId] = useState('');
  const [date, setDate] = useState(seoulToday);
  const [view, setView] = useState<LiveFeatureView | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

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
        </div>
        <aside className="panel action-panel">
          <h2>조회 범위</h2>
          <label className="field" htmlFor="live-store">매장
            <select id="live-store" value={storeId} disabled={loading || stores.length === 0} onChange={(event) => setStoreId(event.target.value)}>
              {stores.length === 0 ? <option value="">선택 가능한 매장 없음</option> : null}
              {stores.map((store) => <option key={store.id} value={store.id}>{store.name}</option>)}
            </select>
          </label>
          {surface === 'labor' ? <label className="field" htmlFor="live-date">급여 월
            <input id="live-date" type="month" value={date.slice(0, 7)} onChange={(event) => setDate(`${event.target.value}-01`)} />
          </label> : null}
          <button className="button secondary" disabled={!storeId || loading} onClick={() => void load(storeId, date)}>안전하게 새로고침</button>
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
