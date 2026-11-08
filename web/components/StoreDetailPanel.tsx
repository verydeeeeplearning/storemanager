'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useState, type FormEvent } from 'react';

import type { OnboardingStore } from '@/lib/onboarding-status';
import {
  STORE_INPUT_MAX,
  canCommit,
  candidateOrigin,
  commitBlockers,
  commitLocationReady,
  failureMessage,
  mapStage,
  matchesEnteredAddress,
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
 *
 * 순서는 지금 할 일이 먼저다(webapp-upgrade F7). 위치를 아직 정하지 않았으면 지도 위치 →
 * 남은 조건 → 등록 확정이고, 위치를 정했으면 남은 조건 → 등록 확정 → 지도 위치다. 확정 버튼은
 * 자기를 막는 조건 바로 아래에 두고, 위치 조건의 링크가 같은 화면의 지도 구역으로 간다.
 */

const LOCATION_LINK = '위치 고르기';
const PAYMENT_LINK = '결제 등록하기';

export function StoreDetailPanel({ store, paid }: { store: OnboardingStore; paid: boolean }) {
  const router = useRouter();
  const [busy, setBusy] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  // 🔒 상태 영역은 처음부터 있다 — 나중에 생긴 영역은 읽기 프로그램이 알리지 못한다.
  const [mapStatus, setMapStatus] = useState('');
  const [commitStatus, setCommitStatus] = useState('');
  // 실패는 진행·성공 안내와 같은 평문이면 도움말로 읽혀 놓친다 — 실패일 때만 오류색 면을 입힌다.
  const [mapFailed, setMapFailed] = useState(false);
  const [commitFailed, setCommitFailed] = useState(false);
  // 🔒 확정 성공은 조건 구역 밖에 남긴다 — 성공하면 조건 구역이 사라져 그 안의 상태 영역도 함께 사라진다.
  const [result, setResult] = useState('');

  const stage = onboardingStage(store.onboardingState);
  const map = mapStage(store.mapState);
  const conditions = commitBlockers(store, paid);
  const ready = canCommit(store, paid);
  /*
    🔒 위치를 아직 고칠 수 있는가 — 확정 구역과 **같은 조건**(`commitLocationReady`)을 쓴다.
       위치를 확정한 뒤에는 지도 상태표에 나가는 전이가 없어 다시 고르기·검색을 서버가 거절한다.
       그래서 그 조작을 그리지 않는다(webapp-upgrade R41, 2026-10-31 사용자 결정).
  */
  const located = commitLocationReady(store);
  const canRechooseMap = store.onboardingState !== 'STORE_ACTIVE' && !located;
  // 위치를 정한 뒤에는 고른 후보만 사실로 남긴다 — 고를 수 없는 후보를 늘어놓지 않는다.
  const shownCandidates = located
    ? store.candidates.filter((candidate) => candidate.placeRef === store.mapPlaceRef)
    : store.candidates;
  const retry = store.onboardingState === 'STORE_FAILED_RETRYABLE';

  function act(
    action: string,
    key: string,
    body: unknown,
    progress: string,
    failure: string,
    report: (text: string, failed: boolean) => void,
    onSuccess?: () => void,
  ) {
    setBusy(key);
    report(progress, false);
    void (async () => {
      let status = 0;
      try {
        const response = await fetch(`/api/onboarding/stores/${store.id}/${action}`, {
          method: 'POST',
          ...(body
            ? { headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }
            : {}),
        });
        status = response.ok ? 200 : response.status;
      } catch {
        // 연결이 끊겼다 — 서버 문제와 같은 안내를 쓴다.
      }
      report(status === 200 ? '' : failureMessage(status, failure), status !== 200);
      if (status === 200) onSuccess?.();
      setBusy(null);
      router.refresh();
    })();
  }

  function reportMap(text: string, failed: boolean) {
    setMapStatus(text);
    setMapFailed(failed);
  }

  function reportCommit(text: string, failed: boolean) {
    setCommitStatus(text);
    setCommitFailed(failed);
  }

  function search(event: FormEvent) {
    event.preventDefault();
    if (!query.trim() || busy) return;
    act('map-search', 'search', { query }, '지도에서 찾는 중입니다.', '검색하지 못했습니다.', reportMap);
  }

  const blockers =
    conditions.length > 0 ? (
      <section className="store-detail-blockers" aria-labelledby="store-detail-blockers-title">
        <h3 id="store-detail-blockers-title">등록 확정 조건</h3>
        <ul id="store-detail-conditions" aria-labelledby="store-detail-blockers-title">
          {conditions.map((condition) => (
            // 상태 글자('필요/완료')는 캐릭터가 피한다 — 막힌 이유를 가리면 안 된다(R16).
            <li key={condition.key} data-done={condition.done} data-companion-obstacle>
              <span className="store-detail-condition">{condition.text}</span>
              <b className="store-detail-condition-state">{condition.done ? '완료' : '필요'}</b>
              {condition.done ? null : (
                <a href={condition.href}>{condition.key === 'location' ? LOCATION_LINK : PAYMENT_LINK}</a>
              )}
            </li>
          ))}
        </ul>
        {/* 🔒 잠긴 이유는 바로 위 목록이다 — 버튼의 설명으로 잇는다(`42` §3). */}
        <div className="store-detail-commit">
          <button
            type="button"
            className="reg-cta"
            disabled={busy !== null || !ready}
            aria-describedby={ready ? 'store-detail-conditions store-detail-commit-effect' : 'store-detail-conditions'}
            onClick={() =>
              act(
                'commit',
                'commit',
                undefined,
                '등록을 확정하는 중입니다.',
                '등록을 확정하지 못했습니다.',
                reportCommit,
                () => setResult('이 매장 등록을 마쳤습니다.'),
              )
            }
          >
            {busy === 'commit' ? '확정하는 중…' : retry ? '등록 다시 확정' : '등록 확정'}
          </button>
          {/* 🔒 되돌릴 수 없는 확정이다 — 누르기 전에 결과를 말한다. 위치가 잠기는 시점은 등록 확정이 아니라
              위치 확정이므로(백엔드 지도 상태표) 여기서 위치를 말하지 않는다. */}
          {ready ? (
            <p className="reg-next" id="store-detail-commit-effect">
              등록을 확정하면 이 매장의 마진·재고·지원사업 기능이 열립니다.
            </p>
          ) : null}
          <p
            className="store-detail-status"
            id="store-detail-commit-status"
            role="status"
            data-tone={commitFailed && commitStatus ? 'error' : undefined}
          >
            {commitStatus}
          </p>
        </div>
      </section>
    ) : null;

  const mapSection =
    canRechooseMap || located || store.candidates.length > 0 ? (
      <section className="store-detail-map" aria-labelledby="store-detail-map-title">
        <h3 id="store-detail-map-title" tabIndex={-1}>
          지도 위치
        </h3>
        <p className="reg-hint">{map.what}</p>
        {/* 🔒 누르기 전에 말한다 — 지도 상태표에 위치 확정 뒤로 가는 전이가 없어, 고른 뒤에는 이 화면에서
            바꿀 수 없다(critique E05 문제 1, 2026-10-31). */}
        {canRechooseMap && store.candidates.length > 0 ? (
          <p className="reg-next" data-companion-obstacle>
            위치를 확정하면 바꿀 수 없습니다. 주소를 확인하고 골라 주세요.
          </p>
        ) : null}
        {/* 후보와 견줄 수 있게 점주가 입력한 주소를 바로 위에 다시 보여 준다(F12). */}
        {shownCandidates.length > 0 && store.address ? (
          <p className="reg-hint reg-entered">입력한 주소: {store.address}</p>
        ) : null}
        {shownCandidates.length > 0 && (
          <ul className="reg-candidates">
            {shownCandidates.map((candidate) => {
              const key = `confirm:${candidate.placeRef}`;
              return (
                <li key={candidate.placeRef}>
                  <div data-companion-obstacle>
                    <b>{candidate.name}</b>
                    <span className="reg-hint">{candidate.address ?? '주소 정보 없음'}</span>
                    {matchesEnteredAddress(store.address, candidate.address) ? (
                      <span className="addr-match">입력한 주소와 같음</span>
                    ) : null}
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
                       여기서도 주지 않는다 — 눌러도 안 되는 버튼은 결정이 아니다.
                  */}
                  {store.mapPlaceRef === candidate.placeRef ? (
                    <span className="state-badge state-badge--done">여기로 확정했습니다</span>
                  ) : canRechooseMap ? (
                    <button
                      type="button"
                      // 🔒 모든 후보를 같은 무게로 그린다 — 첫 후보만 주요 버튼이면 근거 없이 추천처럼 읽힌다(F12).
                      disabled={busy !== null}
                      onClick={() =>
                        act(
                          'map-confirm',
                          key,
                          { placeRef: candidate.placeRef },
                          '위치를 확정하는 중입니다.',
                          '위치를 확정하지 못했습니다.',
                          reportMap,
                          // 결과는 누른 자리에서도 알린다 — 휴대폰에서는 조건 카드가 같은 화면에 없다.
                          () => reportMap('위치를 확정했습니다.', false),
                        )
                      }
                    >
                      {busy === key ? '확정하는 중…' : '여기가 맞아요'}
                      <span className="sr-only">, {candidate.name}</span>
                    </button>
                  ) : null}
                </li>
              );
            })}
          </ul>
        )}
        {/* 🔒 결과는 누른 버튼 바로 아래에 나온다 — 검색 폼 뒤에 두면 휴대폰에서 첫 화면 밖으로 밀려
            눌렀는지 알 수 없었다(critique E05 문제 2). 상태 영역은 처음부터 있다. */}
        <p
          className="store-detail-status"
          id="store-detail-map-status"
          role="status"
          data-tone={mapFailed && mapStatus ? 'error' : undefined}
        >
          {mapStatus}
        </p>
        {/* 직접 찾기는 후보와 같은 구역에 둔다 — 후보가 틀렸을 때 바로 이어서 찾는다.
            후보가 0개여도 보여 준다. Enter 로 검색되도록 폼으로 감싼다. */}
        {canRechooseMap ? (
          <form className="store-detail-search" onSubmit={search}>
            <label htmlFor="store-detail-query">지도에서 직접 찾기</label>
            <div className="reg-row-search">
              <input
                id="store-detail-query"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                maxLength={STORE_INPUT_MAX.query}
                placeholder="상호나 주소"
              />
              <button type="submit" disabled={busy !== null || !query.trim()}>
                {busy === 'search' ? '찾는 중…' : '찾기'}
              </button>
            </div>
          </form>
        ) : null}
        {/* 위치를 정했으면 다음 할 일을 같은 자리에서 잇는다(webapp-upgrade F4). */}
        {located && store.onboardingState !== 'STORE_ACTIVE' ? (
          <p className="reg-next">
            {paid ? (
              <>
                이제 등록을 확정할 수 있습니다.{' '}
                <a href="#store-detail-blockers-title">등록 확정으로 이동</a>
              </>
            ) : (
              <>
                다음은 결제 등록입니다. <Link href="/settings/billing">{PAYMENT_LINK}</Link>
              </>
            )}
          </p>
        ) : null}
      </section>
    ) : null;

  return (
    <div className="store-detail">
      <section className="store-detail-head">
        <h2>{store.name}</h2>
        <p className="reg-hint">{store.address ?? '주소 미입력'}</p>
        <p className="store-detail-stages">
          <span className={`state-badge state-badge--${stage.tone}`}>{stage.label}</span>
          <span className={`state-badge state-badge--${map.tone}`}>{map.label}</span>
        </p>
        {/* 진행 중인 매장의 설명은 아래 남은 조건과 같은 말이라 머리 카드에서 뺀다.
            확정 실패·검토 필요·완료는 남은 조건으로 말할 수 없으므로 남긴다. */}
        {store.onboardingState !== 'STORE_DRAFT' ? <p className="reg-hint">{stage.what}</p> : null}
      </section>

      <p className="store-detail-status store-detail-result" id="store-detail-result" role="status">
        {result}
      </p>

      {canRechooseMap ? mapSection : blockers}
      {canRechooseMap ? blockers : mapSection}

      {/* 🔒 설계의 "진행 이력" 을 지어내지 않는다. 없는 이유를 밝히는 편이 낫다 —
          빈 목록으로 두면 "아무 일도 없었다" 로 읽힌다. */}
      <p className="reg-hint">
        단계별 시각 기록은 아직 제공하지 않습니다. 지금 보이는 것은 이 매장의 현재 상태입니다.
      </p>
    </div>
  );
}
