'use client';

import { NEEDED } from '@/lib/hint-glyph';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useRef, useState, useTransition, type ReactNode } from 'react';
import { Stat, StatGrid } from '@/components/ui/primitives';
import type { IndustryOption } from '@/lib/onboarding-industries';
import {
  MAP_POLL_INTERVAL_MS,
  mapSearchInProgress,
  needsAttention,
  shouldPollMapSearch,
  sortByAttention,
  type OnboardingStore,
} from '@/lib/onboarding-status';
import {
  STORE_INPUT_MAX,
  canCommit,
  commitLocationReady,
  failureMessage,
  mapStage,
  matchesEnteredAddress,
  onboardingStage,
  registrationSteps,
} from '@/lib/store-detail';
import { AlertDialogSection } from '@/components/AlertDialogSection';

/**
 * 매장 등록 진행 보드 (PLAN_49 M2 · `31` §2 · `23` §2.3).
 *
 * 🔒 **유사 매장은 차단이 아니라 질문이다** [D3]. 서버가 200 + `similar[]` 로 알려주면
 *    "이미 등록한 매장인가요?"를 **한 번** 묻는다. 사용자가 "별도 매장"을 고르면 그대로
 *    간다 — 분점·양수도가 정상 경로이므로 막으면 정상 고객이 막힌다.
 *
 * 🔒 **후보가 있으면 아직 만들지 않았다** (PLAN_75). 서버는 `store: null` 과 후보만 준다.
 *    "별도 매장"이면 `confirmedDistinct` 로 다시 보내 그때 1개를 만들고, "같은 매장"이면
 *    아무것도 보내지 않는다 — 지울 경로가 없으므로 남길 것도 없어야 한다.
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
type Props = {
  stores: OnboardingStore[];
  paid: boolean;
  industries: readonly IndustryOption[];
  /** 결제 영역. 확인할 매장이 있으면 매장 목록 바로 뒤에 둔다 — 등록 2단계가 목록 가까이 있어야 한다. */
  billing?: ReactNode;
};

async function call(path: string, body?: unknown) {
  try {
    const response = await fetch(path, {
      method: 'POST',
      ...(body ? { headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) } : {}),
    });
    const payload: unknown = await response.json().catch(() => null);
    return { ok: response.ok, status: response.status, payload };
  } catch {
    // 연결 자체가 끊긴 경우다. 서버 문제와 같은 안내(입력 보존)를 쓴다.
    return { ok: false, status: 0, payload: null };
  }
}

/** 매장 행의 동작. `key` 는 같은 행의 여러 버튼 중 무엇을 눌렀는지 구별한다. */
type RowAction = (
  store: OnboardingStore,
  action: string,
  key: string,
  body: unknown,
  failure: string,
) => void;

export function StoreRegistrationBoard({ stores, paid, industries, billing }: Props) {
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
  /* 🔒 **처리 중 잠금과 결과는 매장마다 따로 둔다** (`31` §2). 하나의 `pending` 으로 모든 행을
     잠그면 한 매장의 지연이 다른 매장을 막고, 하나의 알림으로 모으면 어느 매장 이야기인지
     알 수 없다. */
  const [busy, setBusy] = useState<Readonly<Record<string, string>>>({});
  const [rowNotices, setRowNotices] = useState<Readonly<Record<string, string>>>({});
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

  function clearForm() {
    setName('');
    setAddress('');
    setBizType('');
  }

  function register(confirmedDistinct: boolean) {
    startTransition(async () => {
      setNotice('');
      const result = await call('/api/onboarding/stores', {
        name,
        address,
        // 🔒 고르지 않으면 키 자체를 보내지 않는다 - 서버는 NULL 로 두고 기존 동작이 그대로다.
        //    "별도 매장" 재요청도 같은 값을 보낸다. 서버는 이 재요청에서만 매장을 만든다.
        ...(bizType ? { bizType } : {}),
        ...(confirmedDistinct ? { confirmedDistinct: true } : {}),
      });
      if (!result.ok) {
        setNotice(failureMessage(result.status, '매장을 추가하지 못했습니다.'));
        return;
      }
      const payload = result.payload as { store?: unknown; similar?: typeof similar } | null;
      // 🔒 store 가 없으면 서버는 묻기만 했다(PLAN_75) — 입력을 남겨 두고 한 번 묻는다.
      const created = payload?.store != null;
      setSimilar(created ? [] : (payload?.similar ?? []));
      if (created) clearForm();
      router.refresh();
    });
  }

  const act: RowAction = (store, action, key, body, failure) => {
    setBusy((prev) => ({ ...prev, [store.id]: key }));
    setRowNotices((prev) => ({ ...prev, [store.id]: '' }));
    void (async () => {
      const result = await call(`/api/onboarding/stores/${store.id}/${action}`, body);
      if (!result.ok) {
        // 매장 이름을 붙인다 — 알림만 읽어도 어느 매장 이야기인지 알 수 있어야 한다.
        const text = `${store.name}: ${failureMessage(result.status, failure)}`;
        setRowNotices((prev) => ({ ...prev, [store.id]: text }));
      }
      setBusy((prev) => {
        const next = { ...prev };
        delete next[store.id];
        return next;
      });
      router.refresh();
    })();
  };

  const attention = needsAttention(stores);

  const form = (
    <section className="reg-form" aria-labelledby="reg-form-title">
      {/* 🔒 매장을 만드는 일은 '매장 추가'다. '결제 등록'·'등록 확정'과 같은 말을 쓰지 않는다. */}
      <h2 id="reg-form-title">매장 추가</h2>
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
            maxLength={STORE_INPUT_MAX.name}
            placeholder="예: 한남식당 1호점"
            autoComplete="organization"
          />
        </label>
        <label>
          <span>주소</span>
          <input
            value={address}
            onChange={(event) => setAddress(event.target.value)}
            maxLength={STORE_INPUT_MAX.address}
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
        ⚠️ '상호'와 '주소'는 모두 받침 없이 끝나므로 조사는 '를'이다. 항목을 더하면 조사를 다시 본다.
      */}
      {missingForRegister.length > 0 ? (
        <p className="reg-next" id="reg-cta-missing" data-companion-obstacle>
          <span aria-hidden="true">{NEEDED}</span> {missingForRegister.join(' · ')}를 적어 주세요.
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
        {pending ? '추가하는 중…' : '매장 추가'}
      </button>
      {/* 새 매장 폼의 결과는 폼 바로 아래에 둔다 — 누른 자리에서 읽힌다. */}
      {notice ? (
        <p className="reg-notice" role="alert">
          {notice}
        </p>
      ) : null}
    </section>
  );

  const similarQuestion =
    similar.length > 0 ? (
      // 🔒 1회 질문이다. 서버는 아직 매장을 만들지 않았다(PLAN_75). "같은 매장"이면 아무것도
      //    보내지 않고, "별도 매장"이면 confirmedDistinct 로 다시 보내 그때 1개를 만든다.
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
          {/* 같은 매장이면 만든 것이 없다. 입력을 비워 같은 매장을 또 보내지 않게 한다. */}
          <button
            type="button"
            onClick={() => {
              setSimilar([]);
              clearForm();
            }}
          >
            네, 같은 매장입니다
          </button>
          {/* 요청 중에는 잠근다 — 두 번 누르면 별도 매장이 2개 만들어진다.
              🔒 두 선택지는 같은 무게다 — 새 과금 대상을 만드는 쪽을 주요 버튼으로 권하지 않는다(R8). */}
          <button type="button" disabled={pending} onClick={() => register(true)}>
            아니요, 별도 매장입니다
          </button>
        </div>
        <p className="reg-hint">분점이나 양수도라면 “별도 매장”이 맞습니다.</p>
      </AlertDialogSection>
    ) : null;

  const list = (
    <section className="reg-stores" aria-labelledby="reg-list-title">
      <h2 id="reg-list-title">등록 중인 매장</h2>
      {stores.length === 0 ? (
        <p className="reg-hint">아직 추가한 매장이 없습니다.</p>
      ) : (
        <>
          {/* 🔴 **열두 개가 똑같이 생긴 줄로 늘어서 있었다** (2026-08-26). 그중 손이
              가야 하는 것이 몇 개인지 알려면 배지를 하나씩 읽어야 했다. 여기 숫자는
              아래 목록과 **같은 배열**에서 나온다 — 따로 세지 않는다. */}
          <div className="hub-summary">
            <StatGrid>
              <Stat label="추가한 매장" value={`${stores.length}곳`} />
              {/* 🔒 완료에 색을 쓰지 않는다 — 이 화면에서 눈이 가야 하는 것은 *남은 것*
                  이다. 열두 곳 전부 완료인 화면이 브랜드색으로 강조되면 손 갈 곳이
                  있는 것처럼 보인다. */}
              <Stat label="등록 완료" value={`${stores.length - attention.length}곳`} />
              {/* 확인할 매장은 오류가 아니라 점주가 할 일이다 — 행의 '위치 확인 필요' 배지와
                  같은 사용자 행동 색을 쓴다. */}
              <Stat
                label="확인 필요"
                value={`${attention.length}곳`}
                detail={attention.length > 0 ? '아래 목록 맨 앞에 모아 뒀습니다' : '지금 손 갈 곳이 없습니다'}
                tone={attention.length > 0 ? 'action' : 'default'}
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
                busy={busy[store.id]}
                notice={rowNotices[store.id] ?? ''}
                onAct={act}
              />
            ))}
          </ul>
        </>
      )}
    </section>
  );

  // 🔒 확인할 매장이 있으면 목록을 먼저 둔다 — 다시 들어온 점주가 할 일은 새 매장 추가보다
  //    이미 추가한 매장의 남은 단계다. 결제(2단계)는 목록 바로 뒤에 둔다. 매장이 없으면 폼이 먼저다.
  return (
    <div className="reg-board">
      {attention.length > 0 ? (
        <>
          {list}
          {billing}
          {form}
          {similarQuestion}
        </>
      ) : (
        <>
          {form}
          {similarQuestion}
          {list}
          {billing}
        </>
      )}
    </div>
  );
}

function StoreRow({
  store,
  paid,
  busy,
  notice,
  onAct,
}: {
  store: OnboardingStore;
  paid: boolean;
  /** 이 매장에서 진행 중인 동작. 없으면 `undefined`. */
  busy: string | undefined;
  notice: string;
  onAct: RowAction;
}) {
  const [query, setQuery] = useState('');
  // 지도 상태 이름은 업장 상세·머리의 매장 배지와 같은 이름표에서 가져온다(webapp-upgrade R18).
  const map = mapStage(store.mapState);
  const active = store.onboardingState === 'STORE_ACTIVE';
  const searching = mapSearchInProgress(store);
  // 🔒 등록 확정 흐름의 위치 판정은 `commitLocationReady` 하나가 한다 — 업장 상세와 같은 서버 조건이다
  //    (webapp-upgrade R16). 같은 질문을 화면마다 손으로 물으면 그중 하나가 다른 답을 낸다(2026-08-21 실측).
  const located = commitLocationReady(store);
  const committable = canCommit(store, paid);
  const { steps, current } = registrationSteps(store, paid);
  // 위치를 확정했으면 후보 버튼과 검색을 그리지 않는다 — 지도 상태표에 그 뒤로 가는 전이가 없어
  // 눌러도 서버가 거절한다(webapp-upgrade R41). 고른 위치는 사실로 한 줄 남긴다.
  const chosen = store.candidates.find((candidate) => candidate.placeRef === store.mapPlaceRef);
  // 확정 실패·검토 필요는 지도 상태보다 앞선다 — 배지가 지도 상태('위치 확정', 초록)를 따르면 막힌 매장이
  // 끝난 매장처럼 보인다(critique E04 문제 3, 2026-10-31). 머리의 매장 배지와 같은 이름·색이다.
  const blocked = store.onboardingState === 'STORE_FAILED_RETRYABLE' || store.onboardingState === 'REVIEW_REQUIRED';
  const stage = onboardingStage(store.onboardingState);
  const locked = busy !== undefined;
  const commitHint = `reg-commit-hint-${store.id}`;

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
        <span className={`state-badge state-badge--${active ? 'done' : blocked ? stage.tone : map.tone}`}>
          {active ? '등록 완료' : blocked ? stage.label : searching ? '위치 찾는 중' : map.label}
        </span>
      </div>
      {/* 등록은 세 단계다. 지금 단계를 표시해 이 매장이 어디까지 왔는지 행만 보고 알 수 있다. */}
      {/* 떠다니는 캐릭터가 단계 이름을 덮지 않게 피할 자리로 표시한다(webapp-upgrade F6). */}
      <ol className="reg-steps" aria-label={`${store.name} 등록 단계`} data-companion-obstacle>
        {steps.map((step) => (
          <li key={step.key} data-done={step.done} aria-current={step.key === current ? 'step' : undefined}>
            {/* 결제가 남았으면 같은 화면의 결제 영역으로 바로 간다. */}
            {/* 매장마다 같은 이름의 링크가 반복되므로 숨김 글자로 매장 이름을 붙인다. */}
            {step.key === 'payment' && !step.done ? (
              <a href="#billing-title">
                {step.label}
                <span className="sr-only">, {store.name}</span>
              </a>
            ) : (
              step.label
            )}
            {step.done ? <span className="sr-only">, 완료</span> : null}
          </li>
        ))}
      </ol>
      {/* 🔒 보드는 `STORE_ACTIVE` 만 구분한다 — 확정 실패·검토 필요는 여기서 이름을 얻는다.
          이름이 없으면 그 매장은 자기 **지도 상태**로 표시되어 실패가 보이지 않는다. */}
      {/* 실패 사유는 다음 행동이다 — 흐린 보조 글자가 아니라 본문색 행동 안내로 쓴다. 캐릭터가 덮지 않게 피할 자리다. */}
      {!active && store.onboardingState !== 'STORE_DRAFT' && (
        <p className="reg-next" data-companion-obstacle>
          {stage.what}
        </p>
      )}

      {/* 🔒 스켈레톤은 **진행 중일 때만**. 검색이 끝나고 후보가 0건인 것과 아직 안 끝난
          것을 같은 화면으로 보이면, 사용자는 직접 검색해야 할 때도 기다린다. */}
      {searching && (
        <div className="reg-skeleton" role="status" aria-label="지도에서 위치를 찾는 중">
          <span className="reg-skeleton-bar" />
          <span className="reg-skeleton-bar" />
          <p className="reg-hint">지도에서 위치를 찾고 있습니다. 잠시만 기다려 주세요.</p>
        </div>
      )}

      {!active && located && (
        <p className="reg-hint" data-companion-obstacle>
          지도 위치를 확정했습니다.
          {chosen
            ? chosen.address
              ? ` 고른 위치는 ${chosen.name}(${chosen.address})입니다.`
              : ` 고른 위치는 ${chosen.name}입니다. 주소 정보는 없습니다.`
            : null}
        </p>
      )}

      {/* 🔒 누르기 전에 말한다 — 업장 상세와 같은 문장이다(webapp-upgrade R14). */}
      {!active && !located && store.candidates.length > 0 && (
        <p className="reg-next" data-companion-obstacle>
          위치를 확정하면 바꿀 수 없습니다. 주소를 확인하고 골라 주세요.
        </p>
      )}
      {/* 후보 주소와 같은 크기로 견줄 수 있게 입력한 주소를 후보 바로 위에 다시 보여 준다 — 업장 상세와 같다(webapp-upgrade R12). */}
      {!active && !located && store.candidates.length > 0 && store.address ? (
        <p className="reg-hint reg-entered" data-companion-obstacle>입력한 주소: {store.address}</p>
      ) : null}
      {!active && !located && store.candidates.length > 0 && (
        <ul className="reg-candidates">
          {store.candidates.map((candidate) => {
            const key = `confirm:${candidate.placeRef}`;
            return (
              <li key={candidate.placeRef}>
                <div data-companion-obstacle>
                  <b>{candidate.name}</b>
                  <span className="reg-hint">{candidate.address ?? '주소 정보 없음'}</span>
                  {matchesEnteredAddress(store.address, candidate.address) ? (
                    <span className="addr-match">입력한 주소와 같음</span>
                  ) : null}
                </div>
                {/* 이름은 보이는 글자로 시작하고 매장과 후보 이름을 붙인다 — 버튼만 훑어도
                    어느 매장의 어느 후보인지 구별된다. */}
                <button
                  type="button"
                  disabled={locked}
                  aria-pressed={store.mapPlaceRef === candidate.placeRef}
                  onClick={() =>
                    onAct(store, 'map-confirm', key, { placeRef: candidate.placeRef }, '위치를 확정하지 못했습니다.')
                  }
                >
                  {busy === key ? '확정하는 중…' : '여기가 맞아요'}
                  <span className="sr-only">
                    , {store.name}: {candidate.name}
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      )}

      {!active && !located && (
        <div className="reg-row-search">
          <label>
            <span className="sr-only">지도에서 직접 찾기</span>
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              maxLength={STORE_INPUT_MAX.query}
              placeholder="상호나 주소로 찾기"
            />
          </label>
          <button
            type="button"
            disabled={locked || !query.trim()}
            onClick={() => onAct(store, 'map-search', 'search', { query }, '검색하지 못했습니다.')}
          >
            {busy === 'search' ? '찾는 중…' : '찾기'}
            <span className="sr-only">, {store.name}</span>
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
            disabled={locked || !committable}
            aria-describedby={!committable ? commitHint : undefined}
            onClick={() => onAct(store, 'commit', 'commit', undefined, '등록을 확정하지 못했습니다.')}
          >
            {busy === 'commit' ? '확정하는 중…' : '등록 확정'}
            <span className="sr-only">, {store.name}</span>
          </button>
          {!located && (
            <span className="reg-next" id={commitHint} data-companion-obstacle>
              <span aria-hidden="true">{NEEDED}</span> 지도에서 위치를 먼저 확정해 주세요.
            </span>
          )}
          {/* 결제 안내는 같은 화면 아래의 결제 영역으로 바로 간다. */}
          {located && !paid && (
            <span className="reg-next" id={commitHint} data-companion-obstacle>
              {/* 🔒 결제만 하면 자동으로 확정되지 않는다 — 결제 뒤 '등록 확정'을 따로 누른다. */}
              <span aria-hidden="true">{NEEDED}</span> 결제를 등록한 뒤 확정할 수 있습니다.{' '}
              <a href="#billing-title">
                결제 등록으로 이동<span className="sr-only">, {store.name}</span>
              </a>
            </span>
          )}
        </div>
      )}

      {/* 결과는 행동한 매장 행 안에 둔다. */}
      {notice ? (
        <p className="reg-notice" role="alert">
          {notice}
        </p>
      ) : null}
    </li>
  );
}
