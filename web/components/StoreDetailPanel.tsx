'use client';

import { useRouter } from 'next/navigation';
import { useState, useTransition } from 'react';

import type { OnboardingStore } from '@/lib/onboarding-status';
import {
  canCommit,
  candidateOrigin,
  commitBlockers,
  mapStage,
  onboardingStage,
} from '@/lib/store-detail';

/**
 * `C7a` 업장 상세 본문 (스토리보드 `C7a` · `SPEC_화면_배선` §7.9).
 *
 * 🔒 **두 상태를 각각 보여 준다.** 등록 상태와 지도 상태는 다른 축이고, 하나로 합치면
 *    "위치는 확정됐는데 확정에 실패한" 매장을 표현할 방법이 사라진다 — 보드가 정확히
 *    그 상태였다.
 *
 * 🔒 **없는 것을 그리지 않는다.** 설계의 "진행 이력(시각 순)" 은 백엔드가 시각을 하나도
 *    주지 않아 만들 수 없다. 지어내는 대신 없다고 말한다.
 */

export function StoreDetailPanel({ store, paid }: { store: OnboardingStore; paid: boolean }) {
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  const [query, setQuery] = useState('');
  const [notice, setNotice] = useState('');

  const stage = onboardingStage(store.onboardingState);
  const map = mapStage(store.mapState);
  const blockers = commitBlockers(store, paid);
  const ready = canCommit(store, paid);

  function act(action: string, body?: unknown, failure?: string) {
    startTransition(async () => {
      setNotice('');
      const response = await fetch(`/api/onboarding/stores/${store.id}/${action}`, {
        method: 'POST',
        ...(body
          ? { headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }
          : {}),
      });
      if (!response.ok) setNotice(failure ?? '요청을 처리하지 못했습니다.');
      router.refresh();
    });
  }

  return (
    <div className="store-detail">
      <section className="store-detail-head">
        <h2>{store.name}</h2>
        <p className="reg-hint">{store.address ?? '주소 미입력'}</p>
        <p className="store-detail-stages">
          <span className={`state-badge state-badge--${stage.tone}`}>{stage.label}</span>
          <span className={`state-badge state-badge--${map.tone}`}>{map.label}</span>
        </p>
        <p className="reg-hint">{stage.what}</p>
        <p className="reg-hint">{map.what}</p>
      </section>

      {blockers.length > 0 && (
        <section className="store-detail-blockers" aria-labelledby="store-detail-blockers-title">
          <h3 id="store-detail-blockers-title">등록 확정까지 남은 것</h3>
          <ul>
            {blockers.map((blocker) => (
              <li key={blocker}>{blocker}</li>
            ))}
          </ul>
        </section>
      )}

      {store.candidates.length > 0 && (
        <section aria-labelledby="store-detail-candidates-title">
          <h3 id="store-detail-candidates-title">지도 후보</h3>
          <ul className="reg-candidates">
            {store.candidates.map((candidate) => (
              <li key={candidate.placeRef}>
                <div>
                  <b>{candidate.name}</b>
                  <span className="reg-hint">{candidate.address ?? '주소 정보 없음'}</span>
                  {/* 🔒 **왜 이 후보가 떴는지** 말한다. 어느 화면도 보여 주지 않고 있었다 —
                      확정은 사용자 액션이므로 판단 근거 없이 고르라고 하면 안 된다. */}
                  <span className="reg-hint">근거: {candidateOrigin(candidate.origin)}</span>
                </div>
                <button
                  type="button"
                  disabled={pending}
                  aria-pressed={store.mapPlaceRef === candidate.placeRef}
                  onClick={() =>
                    act('map-confirm', { placeRef: candidate.placeRef }, '위치를 확정하지 못했습니다.')
                  }
                >
                  여기가 맞아요
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {store.onboardingState !== 'STORE_ACTIVE' && (
        <section className="store-detail-actions" aria-labelledby="store-detail-actions-title">
          <h3 id="store-detail-actions-title">이 매장에서 할 수 있는 것</h3>
          <div className="reg-row-search">
            <label>
              <span className="sr-only">지도에서 직접 찾기</span>
              <input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="지도에서 직접 찾기 (상호·주소)"
              />
            </label>
            <button
              type="button"
              disabled={pending || !query.trim()}
              onClick={() => act('map-search', { query }, '검색하지 못했습니다.')}
            >
              찾기
            </button>
          </div>
          <button
            type="button"
            className="reg-cta"
            disabled={pending || !ready}
            onClick={() => act('commit', undefined, '등록을 확정하지 못했습니다.')}
          >
            {store.onboardingState === 'STORE_FAILED_RETRYABLE' ? '등록 다시 확정' : '등록 확정'}
          </button>
        </section>
      )}

      {notice && (
        <div className="reg-notice" role="status">
          {notice}
        </div>
      )}

      {/* 🔒 설계의 "진행 이력" 을 지어내지 않는다. 없는 이유를 밝히는 편이 낫다 —
          빈 목록으로 두면 "아무 일도 없었다" 로 읽힌다. */}
      <p className="reg-hint">
        단계별 시각 기록은 아직 제공하지 않습니다. 지금 보이는 것은 이 매장의 현재 상태입니다.
      </p>
    </div>
  );
}
