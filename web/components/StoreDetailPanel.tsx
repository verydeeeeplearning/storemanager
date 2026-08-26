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
  /*
    🔒 위치를 아직 고칠 수 있는가 — 아래 `이 매장에서 할 수 있는 것` 구획과 **같은 조건**을
       쓴다. 두 곳이 갈리면 검색은 닫혀 있는데 확정 버튼만 남는 상태가 생긴다.
  */
  const canRechooseMap = store.onboardingState !== 'STORE_ACTIVE';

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
                {/*
                  🔴 **끝난 일을 다시 하라고 권했다** (리뷰 A-17). 화면이 세 번
                     *"확정됐다"* 고 말하면서 이 버튼은 활성으로 남아 있었다.
                  🔒 확정된 후보는 **결과**다 — 버튼이 아니라 사실을 적는다.
                  ⚠️ 다른 후보는 아직 **고칠 수 있을 때만** 버튼을 준다. 등록이 끝난
                     매장(`STORE_ACTIVE`)에서는 위치 재선택 경로가 닫혀 있으므로
                     (아래 `이 매장에서 할 수 있는 것` 구획도 같은 조건으로 사라진다)
                     여기서도 주지 않는다 — 눌러도 안 되는 버튼은 결정이 아니다.
                */}
                {store.mapPlaceRef === candidate.placeRef ? (
                  <span className="state-badge state-badge--done">여기로 확정했습니다</span>
                ) : canRechooseMap ? (
                  <button
                    type="button"
                    disabled={pending}
                    onClick={() =>
                      act('map-confirm', { placeRef: candidate.placeRef }, '위치를 확정하지 못했습니다.')
                    }
                  >
                    {store.mapPlaceRef ? '위치 다시 고르기' : '여기가 맞아요'}
                  </button>
                ) : null}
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
