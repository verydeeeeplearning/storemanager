'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useRef, useState, useTransition, type FormEvent } from 'react';

import { AlertDialogSection } from '@/components/AlertDialogSection';
import type { Entitlement } from '@/lib/entitlements';
import {
  commitReadiness,
  featureRows,
  guideStart,
  locationView,
  managerPose,
  missingAnswer,
  stepProgress,
  type GuideStep,
  type LocationView,
} from '@/lib/first-run-guide';
import type { IndustryOption } from '@/lib/onboarding-industries';
import { STORE_INPUT_MAX, commitLocationReady, failureMessage, matchesEnteredAddress } from '@/lib/store-detail';
import {
  MAP_POLL_INTERVAL_MS,
  MAP_POLL_MAX_ATTEMPTS,
  type OnboardingStatus,
  type OnboardingStore,
} from '@/lib/onboarding-status';

/**
 * 첫 진입 단계형 안내 (PLAN_74 · `31` §1.1 [C3] · §1.2 [C4]).
 *
 * 매니저가 질문을 1개씩 보여 주고, 점주의 답은 사용자 말풍선으로 남는다. 매장을 만들기 전의
 * 질문(이름·주소)만 이 컴포넌트 안에서 진행하고, 그 뒤 단계는 서버 상태에서 계산한다
 * (`guideStart`). 그래서 중간에 나갔다 다시 들어와도 같은 자리에서 이어 간다.
 *
 * 🔒 **모델을 부르지 않는다.** 이 화면의 매니저는 정지 그림과 정해진 문장이다. 등록 전
 *    사용자가 실제 모델 대화를 시작하지 않도록 페이지는 오른쪽 대화 패널도 끈다.
 *
 * 🔒 **비슷한 매장이 있으면 먼저 묻고 만든다** [D3] (PLAN_75). 백엔드 `create_store` 는 그때
 *    매장을 만들지 않고 후보만 준다. '별도 매장'만 `confirmedDistinct` 로 1번 다시 보내고,
 *    '같은 매장'은 아무것도 보내지 않는다.
 *
 * 🔒 **기능을 여기서 열고 닫지 않는다.** 기능 상태는 서버가 준 값만 보여 주고, 확정 버튼은
 *    기존 보드와 같은 조건일 때만 그린다. 실제 확정은 서버가 다시 판정한다.
 */

type Props = {
  status: OnboardingStatus | null;
  industries: readonly IndustryOption[];
  /** 안내 중인 매장의 기능 상태(`/v1/me/entitlements`). 못 읽었으면 `null`. */
  entitlements: Entitlement[] | null;
};

type Similar = { id: string; name: string; address: string | null };

type DraftStep = 'welcome' | 'store-name' | 'store-address';

/** `path` 로 보내고, 성공하면 `after(payload)` 를 부른 뒤 서버 상태를 다시 읽는다. */
type Run = (path: string, body: unknown, failure: string, after?: (payload: unknown) => void) => void;

const TITLE: Record<GuideStep, string> = {
  unavailable: '등록 상태를 확인하지 못했습니다',
  welcome: '가게 운영, 여기서부터 함께 시작합니다',
  // 🔒 단계 제목은 입력칸 이름과 다르게 둔다. 같으면 섹션과 입력칸이 같은 이름을 갖게 되어
  //    화면 낭독기에서 둘을 구분할 수 없다.
  'store-name': '가게를 알려 주세요',
  'store-address': '가게 위치를 알려 주세요',
  location: '지도 위치 확인',
  // 마지막 단계의 일은 '기능 구경'이 아니라 등록 확정에 남은 조건을 채우는 것이다.
  unlock: '등록 확정까지 남은 일',
  done: '등록을 마쳤습니다',
};

async function post(path: string, body?: unknown) {
  try {
    const response = await fetch(path, {
      method: 'POST',
      ...(body ? { headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) } : {}),
    });
    const payload: unknown = await response.json().catch(() => null);
    return { ok: response.ok, status: response.status, payload };
  } catch {
    // 연결이 끊겼다 — 서버 문제와 같은 안내를 쓴다(`failureMessage` 의 기본 문장).
    return { ok: false, status: 0, payload: null };
  }
}

export function FirstRunGuide({ status, industries, entitlements }: Props) {
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  const [draftStep, setDraftStep] = useState<DraftStep>('welcome');
  const [name, setName] = useState('');
  const [address, setAddress] = useState('');
  const [bizType, setBizType] = useState('');
  const [invalid, setInvalid] = useState<string | null>(null);
  const [notice, setNotice] = useState('');
  const [registered, setRegistered] = useState(false);
  const [similar, setSimilar] = useState<Similar[]>([]);
  const [sameStore, setSameStore] = useState(false);
  const [skippedLocation, setSkippedLocation] = useState(false);
  const [pollAttempts, setPollAttempts] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  const noticeRef = useRef<HTMLParagraphElement>(null);
  // 🔒 첫 렌더에는 포커스를 옮기지 않는다 — 건너뛰기 링크와 메뉴를 쓰려는 사람을 붙잡는다.
  const moved = useRef(false);

  const start = guideStart(status);
  const store = start.store;
  const step: GuideStep =
    start.step === 'welcome'
      ? draftStep
      : start.step === 'location' && skippedLocation
        ? 'unlock'
        : start.step;
  const progress = stepProgress(step);
  const pose = managerPose({ step, busy: pending, failed: Boolean(notice) });
  const view: LocationView | null =
    store && step === 'location'
      ? locationView(store, { pollExhausted: pollAttempts >= MAP_POLL_MAX_ATTEMPTS })
      : null;

  useEffect(() => {
    if (!moved.current) return;
    (input.current ?? title.current)?.focus();
  }, [step]);

  // 🔒 실패는 알림 하나로만 말하고, 포커스를 그 알림으로 옮긴다. 단계 영역 전체를 낭독 영역으로
  //    두면 질문이 바뀔 때마다 말풍선 전체를 다시 읽고, 알림이 두 번 읽힌다.
  useEffect(() => {
    if (notice) noticeRef.current?.focus();
  }, [notice]);

  // 🔒 자동 지도 검색은 응답 뒤에 온다(`31` §2.2). 기존 보드와 같은 간격·상한으로만 다시 읽는다.
  //    상한에 닿으면 `slow` 가 되어 직접 찾기로 안내한다 — 오지 않을 결과를 기다리게 두지 않는다.
  useEffect(() => {
    if (view !== 'searching') return;
    const timer = setTimeout(() => {
      setPollAttempts((count) => count + 1);
      router.refresh();
    }, MAP_POLL_INTERVAL_MS);
    return () => clearTimeout(timer);
  }, [view, pollAttempts, router]);

  function go(next: DraftStep) {
    moved.current = true;
    setInvalid(null);
    setNotice('');
    setDraftStep(next);
  }

  const run: Run = (path, body, failure, after) => {
    moved.current = true;
    startTransition(async () => {
      setNotice('');
      const result = await post(path, body);
      // 🔒 실패 문장은 등록 진행·업장 상세와 같은 함수가 상태 코드로 고른다 — 같은 요청이
      //    화면에 따라 다른 안내를 받지 않는다.
      if (!result.ok) {
        setNotice(failureMessage(result.status, failure));
        return;
      }
      after?.(result.payload);
      router.refresh();
    });
  };

  function fail(message: string) {
    setInvalid(message);
    input.current?.focus();
  }

  function submitName(event: FormEvent) {
    event.preventDefault();
    const missing = missingAnswer('name', name);
    // 🔒 막힌 칸으로 포커스를 옮긴다 — 칸의 설명(aria-describedby)으로 오류 문장이 읽힌다(critique E03 문제 2).
    if (missing) return fail(missing);
    setName(name.trim());
    go('store-address');
  }

  function addStore(confirmedDistinct: boolean) {
    run(
      '/api/onboarding/stores',
      {
        name: name.trim(),
        address: address.trim(),
        // 🔒 고르지 않으면 키 자체를 보내지 않는다 — 기존 보드와 같은 계약이다.
        ...(bizType ? { bizType } : {}),
        ...(confirmedDistinct ? { confirmedDistinct: true } : {}),
      },
      '매장을 추가하지 못했습니다.',
      (payload) => {
        // 🔒 store 가 없으면 서버는 비슷한 매장이 있어 묻기만 했다(PLAN_75). 아직 만든 매장이
        //    없으므로 위치 단계로 넘어가지 않고 한 번 묻는다.
        const result = payload as { store?: unknown; similar?: Similar[] } | null;
        const created = result?.store != null;
        setRegistered(created);
        setSimilar(created ? [] : (result?.similar ?? []));
      },
    );
  }

  function submitAddress(event: FormEvent) {
    event.preventDefault();
    const missing = missingAnswer('address', address);
    if (missing) return fail(missing);
    setInvalid(null);
    addStore(false);
  }

  return (
    <section className="frg" aria-labelledby="frg-title">
      <header className="frg-head">
        <div className="frg-head-text">
          {progress ? <p className="frg-progress">{`${progress.total}단계 중 ${progress.index}단계`}</p> : null}
          <h2 id="frg-title" ref={title} tabIndex={-1}>
            {TITLE[step]}
          </h2>
        </div>
        {/* 마지막 단계에서는 '오늘 화면으로'가 같은 곳으로 가므로 같은 길을 두 번 두지 않는다. */}
        {step !== 'unlock' ? (
          <Link className="frg-skip" href="/today">
            나중에 할게요
          </Link>
        ) : null}
      </header>

      {store ? (
        // 🔒 등록한 매장은 서버 값으로 보여 준다 — 이 기기에 남은 입력이 아니다.
        <ol className="frg-log" aria-label="지금까지의 답">
          <li className="frg-bubble" data-role="user" data-testid="frg-answer-store">
            <span>{store.name}</span>
            <span className="frg-meta">{store.address ?? '주소 미입력'}</span>
          </li>
        </ol>
      ) : start.step === 'welcome' && draftStep === 'store-address' ? (
        <ol className="frg-log" aria-label="지금까지의 답">
          <li className="frg-bubble" data-role="user" data-testid="frg-answer-name">
            <span>{name}</span>
            {!registered ? (
              <button type="button" className="frg-edit" aria-label="가게 이름 수정" onClick={() => go('store-name')}>
                수정
              </button>
            ) : null}
          </li>
        </ol>
      ) : null}

      <div className="frg-say">
        {/* 매니저 그림은 말하는 주체라 질문 말풍선 옆에 둔다. ManagerAvatar 와 같은 로컬 정지
            그림이며, 3D 렌더러는 첫 화면에 올리지 않는다. */}
        {/* eslint-disable-next-line @next/next/no-img-element -- 로컬 작성 에셋, 원격 이미지 서비스 없음 */}
        <img className="frg-avatar" src={`/manager-avatar/${pose}-v7.png`} alt="" width={56} height={56} />
        <div className="frg-turn">
          {sameStore ? (
            <div className="frg-bubble" data-role="manager">
              <p>새 매장은 만들지 않았습니다. 등록 진행 화면에서 기존 매장의 등록을 이어서 진행해 주세요.</p>
              <div className="frg-actions">
                <Link className="intro-cta intro-cta--primary" href="/onboarding">
                  등록 진행으로 가기
                </Link>
              </div>
            </div>
          ) : step === 'unavailable' ? (
            <div className="frg-bubble" data-role="manager">
              <p>잠시 후 다시 시도해 주세요. 이미 추가한 매장은 그대로 보관되어 있습니다.</p>
              <div className="frg-actions">
                <button type="button" className="intro-cta intro-cta--primary" onClick={() => router.refresh()}>
                  다시 불러오기
                </button>
              </div>
            </div>
          ) : step === 'welcome' ? (
            <div className="frg-bubble" data-role="manager">
              <p>안녕하세요. 이 가게를 함께 운영할 매니저입니다. 가게 등록부터 함께 진행하겠습니다.</p>
              <p>질문은 한 번에 하나씩 드립니다. 가게 이름과 주소만 있으면 되고, 서류는 필요하지 않습니다.</p>
              <p>매장 등록은 결제를 등록한 뒤 확정할 수 있습니다.</p>
              <div className="frg-actions">
                <button type="button" className="intro-cta intro-cta--primary" onClick={() => go('store-name')}>
                  시작하기
                </button>
              </div>
            </div>
          ) : step === 'store-name' ? (
            <form className="frg-bubble" data-role="manager" onSubmit={submitName} noValidate>
              <label className="frg-question" htmlFor="frg-name">
                가게 이름
              </label>
              <p className="frg-help">간판에 적힌 상호 그대로 적으면 됩니다.</p>
              <input
                id="frg-name"
                ref={input}
                value={name}
                onChange={(event) => setName(event.target.value)}
                maxLength={STORE_INPUT_MAX.name}
                placeholder="예: 한남식당 1호점"
                autoComplete="organization"
                aria-invalid={invalid ? true : undefined}
                aria-describedby={invalid ? 'frg-invalid' : undefined}
              />
              {/* 🔒 알림 역할 — Enter 로 제출하면 포커스가 이미 입력칸이라 이동만으로는 읽히지 않는다(R15). */}
              {invalid ? <p className="frg-invalid" id="frg-invalid" role="alert">{invalid}</p> : null}
              <div className="frg-actions">
                <button type="submit" className="intro-cta intro-cta--primary">
                  다음
                </button>
              </div>
            </form>
          ) : step === 'store-address' && !registered ? (
            <form className="frg-bubble" data-role="manager" onSubmit={submitAddress} noValidate>
              <label className="frg-question" htmlFor="frg-address">
                주소
              </label>
              <p className="frg-help">지도에서 위치 후보를 찾는 데 사용합니다.</p>
              <input
                id="frg-address"
                ref={input}
                value={address}
                onChange={(event) => setAddress(event.target.value)}
                maxLength={STORE_INPUT_MAX.address}
                placeholder="예: 서울 용산구 한남대로 …"
                autoComplete="street-address"
                aria-invalid={invalid ? true : undefined}
                aria-describedby={invalid ? 'frg-invalid' : undefined}
              />
              {invalid ? <p className="frg-invalid" id="frg-invalid" role="alert">{invalid}</p> : null}
              {industries.length > 0 ? (
                <div className="frg-field">
                  {/* 🔒 설명은 label 밖에 둔다. 안에 두면 설명 전체가 선택칸의 이름이 된다. */}
                  <label>
                    <span>업종 (선택)</span>
                    <select
                      value={bizType}
                      onChange={(event) => setBizType(event.target.value)}
                      aria-describedby="frg-industry-hint"
                    >
                      <option value="">선택 안 함</option>
                      {industries.map((industry) => (
                        <option key={industry.value} value={industry.value}>
                          {industry.label}
                        </option>
                      ))}
                    </select>
                  </label>
                  <p className="frg-help" id="frg-industry-hint">
                    업종을 고르면 그 업종의 기본 점검 기준을 임시 기준으로 만들어 드립니다. 고르지 않아도
                    등록할 수 있으며, 이 경우 점검 기준은 직접 작성해야 합니다.
                  </p>
                </div>
              ) : null}
              {/* [C3-a] 매장을 추가하기 직전에 고지의 핵심 사실을 다시 말한다(webapp-upgrade F2).
                  아래 '먼저 알려드릴 것' 카드와 같은 사실만 쓴다 — 새 사실을 넣지 않는다. */}
              <p className="frg-legal" id="frg-legal-notice">
                이 워크스페이스는 체험용 임시 공간이며, 매장에 대한 법적 명의나 관리 권한을 부여하지 않습니다.
              </p>
              <div className="frg-actions">
                <button
                  type="submit"
                  className="intro-cta intro-cta--primary"
                  disabled={pending}
                  aria-describedby="frg-legal-notice"
                >
                  {pending ? '추가하는 중…' : '매장 추가하기'}
                </button>
              </div>
            </form>
          ) : step === 'store-address' ? (
            <div className="frg-bubble" data-role="manager">
              <p>{name} 매장을 추가했습니다. 지도에서 위치를 찾고 있습니다.</p>
            </div>
          ) : step === 'location' && store && view ? (
            <LocationTurn
              store={store}
              view={view}
              pending={pending}
              run={run}
              onSearched={() => setPollAttempts(0)}
              onSkip={() => {
                moved.current = true;
                setSkippedLocation(true);
              }}
            />
          ) : step === 'unlock' && store && status ? (
            <UnlockTurn
              store={store}
              billingState={status.billingState}
              entitlements={entitlements}
              pending={pending}
              run={run}
              onLocate={() => {
                moved.current = true;
                setSkippedLocation(false);
              }}
            />
          ) : step === 'done' ? (
            <div className="frg-bubble" data-role="manager">
              <p>모든 매장의 등록을 마쳤습니다. 이제 오늘 화면에서 가게 상황을 확인할 수 있습니다.</p>
              <div className="frg-actions">
                <Link className="intro-cta intro-cta--primary" href="/today">
                  오늘 화면으로
                </Link>
              </div>
            </div>
          ) : null}

          {notice ? (
            <p className="frg-notice" role="alert" ref={noticeRef} tabIndex={-1}>
              {notice}
            </p>
          ) : null}
        </div>
      </div>

      {similar.length > 0 && !sameStore ? (
        <AlertDialogSection className="reg-similar" labelledBy="frg-similar-title">
          <h2 id="frg-similar-title">이미 등록한 매장인가요?</h2>
          <ul>
            {similar.map((item) => (
              <li key={item.id}>
                <b>{item.name}</b>
                <span>{item.address ?? '주소 미입력'}</span>
              </li>
            ))}
          </ul>
          <div className="reg-similar-actions">
            <button type="button" onClick={() => setSameStore(true)}>
              네, 같은 매장입니다
            </button>
            {/* 별도 매장이면 그때 1개를 만든다. 서버는 이 재요청에서만 매장을 만든다.
                🔒 두 선택지는 같은 무게다 — 새 매장(과금 대상)을 만드는 쪽을 주요 버튼으로 권하지 않는다(R7). */}
            <button type="button" disabled={pending} onClick={() => addStore(true)}>
              아니요, 별도 매장입니다
            </button>
          </div>
          <p className="reg-hint">분점이나 양수도라면 ‘별도 매장’이 맞습니다.</p>
        </AlertDialogSection>
      ) : null}
    </section>
  );
}

const LOCATION_MESSAGE: Record<Exclude<LocationView, 'searching' | 'confirmed'>, (name: string) => string> = {
  candidates: (name) => `지도에서 찾은 후보입니다. ${name}의 위치를 골라 주세요.`,
  slow: () => '지도 검색이 늦어지고 있습니다. 상호나 주소로 직접 찾아 주세요.',
  review: () => '위치를 검토하고 있습니다. 상호나 주소로 직접 찾아서 고를 수도 있습니다.',
  'not-found': (name) => `지도에서 ${name}의 위치를 찾지 못했습니다. 상호나 주소로 직접 찾아 주세요.`,
};

function LocationTurn({
  store,
  view,
  pending,
  run,
  onSearched,
  onSkip,
}: {
  store: OnboardingStore;
  view: LocationView;
  pending: boolean;
  run: Run;
  onSearched: () => void;
  onSkip: () => void;
}) {
  const [query, setQuery] = useState('');

  function search(event: FormEvent) {
    event.preventDefault();
    if (!query.trim()) return;
    run(
      `/api/onboarding/stores/${store.id}/map-search`,
      { query: query.trim() },
      '검색하지 못했습니다.',
      onSearched,
    );
  }

  return (
    <div className="frg-bubble" data-role="manager">
      {view === 'searching' ? (
        <>
          <p role="status">지도에서 {store.name}의 위치를 찾고 있습니다. 잠시만 기다려 주세요.</p>
          <span className="reg-skeleton-bar" aria-hidden="true" />
        </>
      ) : view === 'confirmed' ? null : (
        <p>{LOCATION_MESSAGE[view](store.name)}</p>
      )}

      {/* 🔒 누르기 전에 말한다 — 업장 상세와 같은 문장이다(webapp-upgrade R13). */}
      {view === 'candidates' ? (
        <p className="frg-legal">위치를 확정하면 바꿀 수 없습니다. 주소를 확인하고 골라 주세요.</p>
      ) : null}
      {view === 'candidates' ? (
        <ul className="frg-candidates">
          {store.candidates.map((candidate) => (
            <li key={candidate.placeRef}>
              <div>
                <b>{candidate.name}</b>
                <span className="frg-meta" id={`frg-candidate-${candidate.placeRef}`}>
                  {candidate.address ?? '주소 정보 없음'}
                  {/* 버튼의 설명에 같이 읽히도록 주소 줄 안에 둔다(F12). */}
                  {matchesEnteredAddress(store.address, candidate.address) ? (
                    <span className="addr-match"> · 입력한 주소와 같음</span>
                  ) : null}
                </span>
              </div>
              {/* 🔒 후보가 하나여도 자동으로 고르지 않는다 — 확정은 점주의 행동이다(ADR-05).
                  이름은 보이는 글자로 시작하고 후보 이름을 붙여, 버튼만 훑어도 서로 구별된다. */}
              <button
                type="button"
                className="intro-cta"
                disabled={pending}
                aria-describedby={`frg-candidate-${candidate.placeRef}`}
                onClick={() =>
                  run(
                    `/api/onboarding/stores/${store.id}/map-confirm`,
                    { placeRef: candidate.placeRef },
                    '위치를 확정하지 못했습니다.',
                  )
                }
              >
                여기가 맞아요<span className="sr-only">, {candidate.name}</span>
              </button>
            </li>
          ))}
        </ul>
      ) : null}

      {view !== 'searching' && view !== 'confirmed' ? (
        <form className="frg-search" onSubmit={search}>
          <label htmlFor="frg-map-query">지도에서 직접 찾기</label>
          <div className="frg-search-row">
            <input
              id="frg-map-query"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              maxLength={STORE_INPUT_MAX.query}
              placeholder="상호나 주소"
            />
            <button type="submit" className="intro-cta" disabled={pending || !query.trim()}>
              찾기
            </button>
          </div>
        </form>
      ) : null}

      <div className="frg-actions">
        <button type="button" className="frg-text-button" onClick={onSkip} aria-describedby="frg-skip-hint">
          나중에 확인할게요
        </button>
        <p className="frg-help" id="frg-skip-hint">위치 확인은 등록을 확정하기 전에 마쳐야 합니다.</p>
      </div>
    </div>
  );
}

function UnlockTurn({
  store,
  billingState,
  entitlements,
  pending,
  run,
  onLocate,
}: {
  store: OnboardingStore;
  billingState: string;
  entitlements: Entitlement[] | null;
  pending: boolean;
  run: Run;
  onLocate: () => void;
}) {
  const readiness = commitReadiness(store, billingState);
  const located = commitLocationReady(store);
  const paid = billingState === 'PAYMENT_ACTIVE';
  const rows = featureRows(entitlements);

  return (
    <>
      <div className="frg-bubble" data-role="manager">
        <p>
          {readiness.ready
            ? '위치와 결제가 모두 준비됐습니다. 등록을 확정하면 이 매장의 기능이 열립니다.'
            : !located
              ? '지도 위치를 확정해야 등록을 마칠 수 있습니다. 위치는 등록 진행 화면에서도 확인할 수 있습니다.'
              : '위치를 확정했습니다. 등록을 확정하려면 결제를 먼저 등록해야 합니다. 결제를 등록한 뒤 이 화면이나 등록 진행 화면에서 확정할 수 있습니다.'}
        </p>
        <ul className="frg-checks" aria-label="등록 확정 조건">
          <li data-testid="frg-need-location" data-done={located}>
            <span>위치 확정</span>
            <b>{located ? '완료' : '필요'}</b>
          </li>
          <li data-testid="frg-need-payment" data-done={paid}>
            <span>결제 등록</span>
            <b>{paid ? '완료' : '필요'}</b>
          </li>
        </ul>
        <div className="frg-actions">
          {readiness.ready ? (
            <button
              type="button"
              className="intro-cta intro-cta--primary"
              disabled={pending}
              onClick={() =>
                run(
                  `/api/onboarding/stores/${store.id}/commit`,
                  undefined,
                  '등록을 확정하지 못했습니다.',
                )
              }
            >
              등록 확정
            </button>
          ) : null}
          {!located ? (
            <button type="button" className="intro-cta intro-cta--primary" onClick={onLocate}>
              위치 확인으로 돌아가기
            </button>
          ) : null}
          {!paid ? (
            <Link className={`intro-cta${located ? ' intro-cta--primary' : ''}`} href="/settings/billing">
              결제 등록하기
            </Link>
          ) : null}
        </div>
      </div>

      <section className="frg-features" data-testid="frg-features" aria-labelledby="frg-features-title">
        <h3 id="frg-features-title">이 매장에서 열리는 기능</h3>
        {rows ? (
          <ul>
            {rows.map((row) => (
              <li key={row.feature} data-open={row.open}>
                <b>{row.label}</b>
                {row.summary ? <span className="frg-meta">{row.summary}</span> : null}
                <span className="frg-state">{row.open ? '지금 열림' : row.hint}</span>
              </li>
            ))}
          </ul>
        ) : (
          // 🔒 못 읽었으면 열린 것처럼 그리지 않는다. 기본 목록을 지어내지도 않는다.
          <p className="frg-help">기능 상태를 지금 확인하지 못했습니다. 등록 진행 화면에서 다시 확인할 수 있습니다.</p>
        )}
      </section>

      {/* 등록 확정 전에는 지금 할 일 하나만 주요 버튼이다. 다른 길은 글자 링크로 둔다. */}
      <nav className="frg-more" aria-label="다른 시작 방법">
        <Link className="frg-text-link" href="/settings/members">
          직원 초대하기
        </Link>
        <Link className="frg-text-link" href="/today">
          오늘 화면으로
        </Link>
      </nav>
    </>
  );
}
