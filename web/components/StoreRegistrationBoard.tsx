'use client';

import { NEEDED } from '@/lib/hint-glyph';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useRef, useState, useTransition } from 'react';
import { Stat, StatGrid } from '@/components/ui/primitives';
import type { IndustryOption } from '@/lib/onboarding-industries';
import {
  isMapConfirmed,
  MAP_POLL_INTERVAL_MS,
  mapSearchInProgress,
  needsAttention,
  shouldPollMapSearch,
  sortByAttention,
  type OnboardingStore,
} from '@/lib/onboarding-status';
import { onboardingStage } from '@/lib/store-detail';
import { AlertDialogSection } from '@/components/AlertDialogSection';

/**
 * 매장 등록 진행 보드 (PLAN_49 M2 · `31` §2 · `23` §2.3).
 *
 * 🔒 **유사 매장은 차단이 아니라 질문이다** [D3]. 서버가 200 + `similar[]` 로 알려주면
 *    "이미 등록한 매장인가요?"를 **한 번** 묻는다. 사용자가 "별도 매장"을 고르면 그대로
 *    간다 — 분점·양수도가 정상 경로이므로 막으면 정상 고객이 막힌다.
 *
 * 🔒 **매장은 이미 만들어져 있다.** 유사 후보가 떠도 등록은 성공한 것이고, 질문은
 *    "지울까요"이지 "만들까요"가 아니다(`StoreCreateDTO` docstring).
 *
 * 🔒 **후보 확정은 사용자만 한다** (ADR-05). 후보가 하나뿐이어도 자동 선택하지 않는다 —
 *    자동 선택은 확정이고, 확정은 사용자 액션이다.
 *
 * 🔒 **한 매장의 실패가 다른 매장을 막지 않는다** (`31` §2 살아남은 원칙).
 *
 * 🔒 **자동 지도 검색은 응답 뒤에 온다** (`31` §2.2). 도착했을 때 아직이면 스켈레톤을
 *    보이고 5초마다 다시 조회한다 — 다만 **상한이 있다**. 배경 작업은 최선 노력이라
 *    프로세스가 죽으면 결과가 영영 안 온다. 상한이 없으면 화면은 영원히 두드리고,
 *    사용자는 오지 않을 것을 기다린다.
 */

/**
 * `industries` 는 서버 카탈로그가 준 업종 선택지다(P71-F052). 비어 있으면 업종 칸을 그리지 않고
 * 등록은 그대로 된다 - 업종은 선택 입력이다.
 */
type Props = { stores: OnboardingStore[]; paid: boolean; industries: readonly IndustryOption[] };

const MAP_LABEL: Record<string, { text: string; tone: string }> = {
  MATCH_PENDING: { text: '위치 확인 전', tone: 'sys' },
  MATCH_SUGGESTED: { text: '위치 확인 필요', tone: 'user' },
  MATCH_CONFIRMED: { text: '위치 확정', tone: 'done' },
  MATCH_MANUAL_REVIEW: { text: '검토 중', tone: 'wait' },
};

async function call(path: string, body?: unknown) {
  const response = await fetch(path, {
    method: 'POST',
    ...(body ? { headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) } : {}),
  });
  const payload: unknown = await response.json().catch(() => null);
  return { ok: response.ok, status: response.status, payload };
}

export function StoreRegistrationBoard({ stores, paid, industries }: Props) {
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  const [name, setName] = useState('');
  const [address, setAddress] = useState('');
  const [bizType, setBizType] = useState('');
  const [similar, setSimilar] = useState<{ id: string; name: string; address: string | null }[]>([]);
  /* 🥇 버튼의 `disabled` 와 화면에 적는 사유가 **같은 값**에서 나온다. 둘을 따로 적으면
     한쪽만 고치는 날 *"사유는 없는데 잠긴"* 버튼이 된다([[upsert-tests-half-the-code]]). */
  const missingForRegister = [
    ...(name.trim() ? [] : ['상호']),
    ...(address.trim() ? [] : ['주소']),
  ];
  const [notice, setNotice] = useState('');
  const attempts = useRef(0);

  // 🔒 진행 중인 검색이 없으면 카운터를 되돌린다 — 그래야 다음 등록도 폴링을 받는다.
  const searching = stores.some(mapSearchInProgress);
  useEffect(() => {
    if (!searching) {
      attempts.current = 0;
      return;
    }
    if (!shouldPollMapSearch(stores, attempts.current)) return;
    const timer = setTimeout(() => {
      attempts.current += 1;
      router.refresh();
    }, MAP_POLL_INTERVAL_MS);
    return () => clearTimeout(timer);
  }, [searching, stores, router]);

  function register(confirmedDistinct: boolean) {
    startTransition(async () => {
      setNotice('');
      const result = await call('/api/onboarding/stores', {
        name,
        address,
        // 🔒 고르지 않으면 키 자체를 보내지 않는다 - 서버는 NULL 로 두고 기존 동작이 그대로다.
        //    "별도 매장" 재시도도 같은 값을 보낸다. 재시도는 새 매장을 하나 더 만드는 요청이다.
        ...(bizType ? { bizType } : {}),
        ...(confirmedDistinct ? { confirmedDistinct: true } : {}),
      });
      if (!result.ok) {
        setNotice('매장을 등록하지 못했습니다. 잠시 후 다시 시도해 주세요.');
        return;
      }
      const found = (result.payload as { similar?: typeof similar })?.similar ?? [];
      // 🔒 후보가 있어도 **이미 만들어졌다.** 질문은 "지울까요"이지 "만들까요"가 아니다.
      setSimilar(found);
      if (found.length === 0) {
        setName('');
        setAddress('');
        setBizType('');
      }
      router.refresh();
    });
  }

  function act(storeId: string, action: string, body?: unknown, failure?: string) {
    startTransition(async () => {
      setNotice('');
      const result = await call(`/api/onboarding/stores/${storeId}/${action}`, body);
      if (!result.ok) setNotice(failure ?? '요청을 처리하지 못했습니다.');
      router.refresh();
    });
  }

  return (
    <div className="reg-board">
      <section className="reg-form" aria-labelledby="reg-form-title">
        <h2 id="reg-form-title">매장 등록</h2>
        <p className="reg-hint">
          상호와 주소를 알려주시면 지도에서 위치 후보를 찾아 드립니다. 서류는 필요하지 않습니다.
        </p>
        {/* 🔴 2026-08-21 고객사 시연에 맞춰 예시를 시연 지역의 지점명과 주소로 바꿨다.
            고객사 시연 프로젝트가 종료되어(2026-09-14) 원래 예시로 되돌렸다(2026-09-15).
            다만 입력값이 아니라 예시라는 사실을 드러내는 `예:` 표기는 유지한다.
            🔒 **이미 등록된 매장 이름은 예시로 쓰지 않는다** — 같은 이름이 보이면
               "이걸 또 등록하나" 로 읽힌다. */}
        <div className="reg-fields">
          <label>
            <span>상호</span>
            <input
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="예: 한남식당 1호점"
              autoComplete="organization"
            />
          </label>
          <label>
            <span>주소</span>
            <input
              value={address}
              onChange={(event) => setAddress(event.target.value)}
              placeholder="예: 서울 용산구 한남대로 …"
              autoComplete="street-address"
            />
          </label>
          {industries.length > 0 ? (
            <label>
              <span>업종 (선택)</span>
              <select
                value={bizType}
                onChange={(event) => setBizType(event.target.value)}
                aria-describedby="reg-industry-hint"
              >
                <option value="">선택 안 함</option>
                {industries.map((industry) => (
                  <option key={industry.value} value={industry.value}>
                    {industry.label}
                  </option>
                ))}
              </select>
            </label>
          ) : null}
        </div>
        {/* 🔒 고르지 않았을 때 무슨 일이 생기는지 **사실대로** 적는다. 업종 기본 구성이 없는 매장은
            점검 기준이 비어 있고, 그 사유가 화면 어디에도 없으면 점주는 이유를 알 수 없다. */}
        {industries.length > 0 ? (
          <p className="reg-hint" id="reg-industry-hint">
            업종을 고르면 그 업종의 기본 점검 기준을 임시 기준으로 만들어 드립니다. 고르지 않아도
            등록할 수 있습니다. 이 경우 점검 기준은 직접 작성해야 합니다.
          </p>
        ) : null}
        {/*
          🔴 **왜 못 누르는지 화면에 없었다** (리뷰 B-09·A-12). 상호·주소가 비어 버튼이
             잠기는데 주변 텍스트에도 사유가 없고 `title`·`aria-describedby` 도 `null`
             이라, 사용자는 무엇을 채워야 살아나는지 **눌러 보며** 추측해야 했다 —
             그런데 비활성이라 눌러도 아무 반응이 없다(WCAG 2.2 AA 3.3.2).
          🔒 남은 조건을 적고 `aria-describedby` 로 **버튼에 잇는다.**
        */}
        {missingForRegister.length > 0 ? (
          <p className="reg-hint" id="reg-cta-missing">
            {NEEDED} {missingForRegister.join(' · ')}을(를) 적어 주세요.
          </p>
        ) : null}
        <button
          type="button"
          className="reg-cta"
          disabled={pending || missingForRegister.length > 0}
          aria-describedby={missingForRegister.length > 0 ? 'reg-cta-missing' : undefined}
          data-busy={pending ? 'true' : undefined}
          onClick={() => register(false)}
        >
          매장 등록
        </button>
      </section>

      {similar.length > 0 && (
        // 🔒 1회 질문이다. "예"를 고르면 방금 만든 것을 정리하고, "아니오"면 그대로 간다.
        <AlertDialogSection className="reg-similar" labelledBy="reg-similar-title">
          <h2 id="reg-similar-title">이미 등록한 매장인가요?</h2>
          <ul>
            {similar.map((item) => (
              <li key={item.id}>
                <b>{item.name}</b>
                <span>{item.address ?? '주소 미입력'}</span>
              </li>
            ))}
          </ul>
          <div className="reg-similar-actions">
            <button type="button" onClick={() => setSimilar([])}>
              네 — 같은 매장이에요
            </button>
            <button type="button" className="reg-cta" onClick={() => register(true)}>
              아니요 — 별도 매장입니다
            </button>
          </div>
          <p className="reg-hint">분점이나 양수도라면 “별도 매장”이 맞습니다.</p>
        </AlertDialogSection>
      )}

      {notice && (
        <div className="reg-notice" role="status">
          {notice}
        </div>
      )}

      <section className="reg-stores" aria-labelledby="reg-list-title">
        <h2 id="reg-list-title">등록 중인 매장</h2>
        {stores.length === 0 ? (
          <p className="reg-hint">아직 등록한 매장이 없습니다.</p>
        ) : (
          <>
            {/* 🔴 **열두 개가 똑같이 생긴 줄로 늘어서 있었다** (2026-08-26). 그중 손이
                가야 하는 것이 몇 개인지 알려면 배지를 하나씩 읽어야 했다. 여기 숫자는
                아래 목록과 **같은 배열**에서 나온다 — 따로 세지 않는다. */}
            <div className="hub-summary">
              <StatGrid>
                <Stat label="등록한 매장" value={`${stores.length}곳`} />
                {/* 🔒 완료에 색을 쓰지 않는다 — 이 화면에서 눈이 가야 하는 것은 *남은 것*
                    이다. 열두 곳 전부 완료인 화면이 브랜드색으로 강조되면 손 갈 곳이
                    있는 것처럼 보인다. */}
                <Stat
                  label="등록 완료"
                  value={`${stores.length - needsAttention(stores).length}곳`}
                />
                <Stat
                  label="확인 필요"
                  value={`${needsAttention(stores).length}곳`}
                  detail={
                    needsAttention(stores).length > 0
                      ? '아래 목록 맨 앞에 모아 뒀습니다'
                      : '지금 손 갈 곳이 없습니다'
                  }
                  tone={needsAttention(stores).length > 0 ? 'urgent' : 'default'}
                />
              </StatGrid>
            </div>
            {/*
              🔒 **확인이 필요한 매장을 앞에 세운다.** 완료된 열 곳 사이에 끼어 있으면
                 점주는 스크롤로 그것을 찾아내야 한다 — 이 제품이 `오늘` 에서 이미
                 세운 원칙(확인할 것을 먼저)과 같다.
              ⚠️ 정렬만 바꾼다. 목록에서 **빼지 않는다** — 완료된 매장을 감추면
                 "내 매장이 사라졌다" 가 된다.
            */}
            <ul className="reg-list">
              {sortByAttention(stores).map((store) => (
                <StoreRow
                  key={store.id}
                  store={store}
                  paid={paid}
                  pending={pending}
                  onAct={act}
                />
              ))}
            </ul>
          </>
        )}
      </section>
    </div>
  );
}

function StoreRow({
  store,
  paid,
  pending,
  onAct,
}: {
  store: OnboardingStore;
  paid: boolean;
  pending: boolean;
  onAct: (storeId: string, action: string, body?: unknown, failure?: string) => void;
}) {
  const [query, setQuery] = useState('');
  const map = MAP_LABEL[store.mapState] ?? { text: store.mapState, tone: 'sys' };
  const active = store.onboardingState === 'STORE_ACTIVE';
  const searching = mapSearchInProgress(store);
  // 🔒 확정 판정은 `isMapConfirmed` 하나가 한다 — 여기서 다시 묻지 않는다.
  //    같은 질문을 화면마다 손으로 물으면 그중 하나가 다른 답을 낸다(2026-08-21 실측).
  const confirmed = isMapConfirmed(store);

  return (
    <li className="reg-row">
      <div className="reg-row-head">
        <div>
          {/* 🔒 카드에서 상세로 갈 수 있어야 한다 — 잠금 사유·판단 근거는 상세가 말한다.
              전에는 카드가 **클릭해도 갈 곳이 없었다**(`C7a` 설계 지적). */}
          <Link href={`/onboarding/stores/${store.id}`}>
            <b>{store.name}</b>
          </Link>
          <span className="reg-hint">{store.address ?? '주소 미입력'}</span>
        </div>
        <span className={`state-badge state-badge--${active ? 'done' : map.tone}`}>
          {active ? '등록 완료' : searching ? '위치 찾는 중' : map.text}
        </span>
      </div>
      {/* 🔒 보드는 `STORE_ACTIVE` 만 구분한다 — 확정 실패·검토 필요는 여기서 이름을 얻는다.
          이름이 없으면 그 매장은 자기 **지도 상태**로 표시되어 실패가 보이지 않는다. */}
      {!active && store.onboardingState !== 'STORE_DRAFT' && (
        <p className="reg-hint">{onboardingStage(store.onboardingState).what}</p>
      )}

      {/* 🔒 스켈레톤은 **진행 중일 때만**. 검색이 끝나고 후보가 0건인 것과 아직 안 끝난
          것을 같은 화면으로 보이면, 사용자는 직접 검색해야 할 때도 기다린다. */}
      {searching && (
        <div className="reg-skeleton" role="status" aria-label="지도에서 위치를 찾는 중">
          <span className="reg-skeleton-bar" />
          <span className="reg-skeleton-bar" />
          <p className="reg-hint">지도에서 위치를 찾고 있어요 — 잠시만 기다려 주세요.</p>
        </div>
      )}

      {!active && store.candidates.length > 0 && (
        <ul className="reg-candidates">
          {store.candidates.map((candidate) => (
            <li key={candidate.placeRef}>
              <div>
                <b>{candidate.name}</b>
                <span className="reg-hint">{candidate.address ?? '주소 정보 없음'}</span>
              </div>
              <button
                type="button"
                disabled={pending}
                aria-pressed={store.mapPlaceRef === candidate.placeRef}
                onClick={() =>
                  onAct(
                    store.id,
                    'map-confirm',
                    { placeRef: candidate.placeRef },
                    '위치를 확정하지 못했습니다.',
                  )
                }
              >
                여기가 맞아요
              </button>
            </li>
          ))}
        </ul>
      )}

      {!active && (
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
            onClick={() => onAct(store.id, 'map-search', { query }, '검색하지 못했습니다.')}
          >
            찾기
          </button>
        </div>
      )}

      {!active && (
        <div className="reg-row-commit">
          {/* 🔒 잠긴 이유와 **해제 조건**을 함께 보여준다 (`42` §3). 버튼만 흐리면
              점주는 "왜 안 되는지"를 알 방법이 없다. */}
          <button
            type="button"
            className="reg-cta"
            disabled={pending || !confirmed || !paid}
            onClick={() => onAct(store.id, 'commit', undefined, '등록을 확정하지 못했습니다.')}
          >
            등록 확정
          </button>
          {!confirmed && <span className="reg-hint">{NEEDED} 지도에서 위치를 먼저 확정해 주세요.</span>}
          {confirmed && !paid && <span className="reg-hint">{NEEDED} 결제를 등록하면 확정됩니다.</span>}
        </div>
      )}
    </li>
  );
}
