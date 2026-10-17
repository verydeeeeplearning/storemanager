/**
 * PoS 셸 — 좌측 레일 + 본문 (PLAN_49 M1.2 · `_설계브리프` §3.1).
 *
 * 🔒 **좌측 레일은 항상 고정이다.** PoS 에는 하드웨어 뒤로가기가 없어서, 홈으로 가는
 *    길이 화면에서 사라지면 사용자가 갇힌다(`_설계브리프` §3.1).
 *
 * 🔒 **1024 프리셋에서 라벨이 사라져도 접근성 이름은 남는다.** 아이콘 전용 레일에서
 *    `aria-label` 을 빼면 스크린리더에는 버튼 6개가 이름 없이 늘어선다. 라벨을 CSS 로만
 *    숨기고 텍스트는 DOM 에 남긴다.
 *
 * 🔒 **hover 전용 정보를 두지 않는다.** 터치 패널에 hover 가 없다 — `title` 은 장식이고
 *    같은 내용이 라벨/aria 에 반드시 함께 있어야 한다.
 */

import Link from 'next/link';
import { Suspense, type ReactNode } from 'react';
import { BrandMark } from '@/components/BrandMark';
import { Icon } from '@/components/Icon';
import { ManagerAskEntry } from '@/components/ManagerAskEntry';
import { ScrollMemory } from '@/components/ScrollMemory';
import { StoreScopeNotice } from '@/components/StoreScopeNotice';
import { StoreSwitcher } from '@/components/StoreSwitcher';
import { UrgentInterrupt } from '@/components/UrgentInterrupt';
import { showManagerAskEntry } from '@/lib/agent-entry-routing';
import { getVerifiedIdentity } from '@/lib/auth';
import { triage } from '@/lib/briefing-triage';
import { loadTodayBriefing } from '@/lib/manager-server';
import { DetailPane } from '@/components/ui/DetailPane';
import { primaryNav, type NavKey } from '@/lib/nav';
import { loadStoreContext } from '@/lib/store-context-server';
import { NavPending } from '@/components/NavPending';

export async function AppShell({
  active,
  title,
  subtitle,
  identity,
  banner,
  detail,
  detailTitle,
  hideManagerEntry = false,
  children,
}: {
  active: NavKey;
  title: string;
  subtitle?: string;
  identity: { initial: string; role: string };
  /** D-day·잠금 등 전역 안내. 없으면 렌더하지 않는다. */
  banner?: ReactNode;
  /**
   * 우측 상세 (PLAN_55 Phase C10 · 정본 `.dpane`).
   *
   * 🔒 **없으면 컬럼 자체가 생기지 않는다.** 빈 컬럼이 서면 본문만 좁아지고 사용자는
   *    그 자리가 무엇인지 알 수 없다. 정본 26화면 중 8화면만 상세를 갖는다.
   */
  detail?: ReactNode;
  detailTitle?: string;
  /**
   * `/manager` 가 닫혀 있다는 안내 화면처럼 입구가 자기 자신으로 돌아오는 화면에서만 켠다.
   * 🔒 역할 판정을 우회하는 값이 아니다. 켜면 입구를 **더 숨길** 뿐 보이게 하지 않는다.
   */
  hideManagerEntry?: boolean;
  children: ReactNode;
}) {
  // 🔒 **셸이 직접 읽는다.** 호출자가 넘기게 하면 27개 화면 중 하나는 반드시 잊고,
  //    그 화면만 스위처 없이 늘 1호점을 보여 준다 — 오류 없이(`E0` · `42` §1.1 상시 셸).
  const { stores, selected } = await loadStoreContext();
  // 🔒 입구를 보일지는 표시용 라벨(`identity.role`)이 아니라 검증된 원래 역할로 정한다.
  const session = await getVerifiedIdentity();
  /*
    🔴 **긴급 배너가 17화면 중 3장에만 있었다** (리뷰 A-20). 화면을 옮기면
       사라져서, 그 긴급함이 화면의 속성인지 매장의 속성인지 알 수 없었다 —
       119 면책 문구도 함께 사라졌다.
    🔒 셸이 소유하면 구조적으로 모든 화면에 남는다. 실패하면 `null` 이고 배너는
       그리지 않는다 — 없음을 '긴급 없음' 으로 말하지 않는다(그냥 안 그린다).
  */
  const urgent = triage(await loadTodayBriefing()).urgent;

  const hasDetail = Boolean(detail);

  return (
    <div className="pos-shell" data-detail={hasDetail}>
      {/* 🔴 **건너뛰기 링크가 없어 본문까지 Tab 을 9~11번 눌러야 했다** (리뷰 D-04).
          셸이 매 화면에 같은 레일(브랜드 + 메뉴 6 + 계정)을 반복하므로, 키보드 사용자는
          화면을 옮길 때마다 그 줄을 처음부터 다시 지난다.
          🔒 **첫 포커스 가능 요소여야 한다** — 뒤에 두면 건너뛸 것을 이미 다 지난 뒤다.
             평소에는 화면에서 보이지 않다가 포커스를 받으면 나타난다. */}
      <a className="pos-skip" href="#pos-content">본문으로 건너뛰기</a>
      <nav className="pos-rail" aria-label="주요 메뉴">
        <Link className="pos-brand" href="/today">
          <BrandMark />
          <span className="pos-brand-text">
            마이파이소<small>MY PIE, MY BUSINESS</small>
          </span>
        </Link>
        <ul className="pos-nav">
          {primaryNav.map((item) => (
            <li key={item.key}>
              <Link
                href={item.href}
                aria-current={item.key === active ? 'page' : undefined}
                data-active={item.key === active}
              >
                {/* 🔒 아이콘은 한 계통이다 — 정본 UI 세트(24px 단색 스트로크)만 쓴다.
                    J 마스코트 타일과 섞으면 획 굵기·색 계통이 갈려 전부 이모지였을 때보다
                    나쁘다(PLAN_55 §0.1 B). J 는 허브 카드가 제 자리다. */}
                <span className="pos-nav-icon">
                  <Icon name={item.icon} size={20} />
                </span>
                {/* 아이콘 전용 프리셋에서도 DOM 에 남는다 — 숨기는 것은 CSS 다. */}
                <span className="pos-nav-label">{item.label}</span>
                {/* 🔒 **누른 표시.** 서버 렌더 이동은 응답이 올 때까지 화면이 한 픽셀도
                    변하지 않았다(리뷰 E-02: 6초 동안 신호 0건). `useLinkStatus` 는
                    `<Link>` 의 자손에서만 값을 주므로 여기 안쪽에 둔다. */}
                <NavPending />
              </Link>
            </li>
          ))}
        </ul>
        <div className="pos-rail-foot">
          {/* 🔒 이니셜은 **아바타에만** 있다. 옆 줄에 또 쓰면 같은 글자가 두 번 뜬다 —
              실제로 그랬다(2026-08-21). 넣을 이름이 없으므로 옆 줄은 역할이 맡는다. */}
          <span className="pos-avatar" aria-hidden="true">
            {identity.initial}
          </span>
          <span className="pos-rail-who">
            <b>{identity.role}</b>
          </span>
        </div>
      </nav>

      <div className="pos-main">
        <header className="pos-head">
          <div className="pos-head-title">
            <h1>{title}</h1>
            {subtitle ? <p>{subtitle}</p> : null}
          </div>
          {/*
            🔴 **매장 스위처가 레일에서 헤더로 왔다** (PLAN_59 Phase 2). 두 결함이 같은
               자리를 가리켰다:
               ① 레일이 72px 로 접히는 프리셋(≤1199px, **PoS 4:3 1024×768 포함**)에서
                  스위처만 접힘 규칙을 못 받아 97px 로 렌더돼 **화면 왼쪽 밖으로 13px**
                  나갔다(C-02, P0). 레일 안에 있는 한 폭 제약이 계속 따라다닌다.
               ② 화면이 *"지금 어느 매장을 보고 있는지"* 를 본문에 안 적어서, `/ops` 는
                  선택 매장 이름을 한 글자도 안 쓰면서 다른 매장 케이스를 이름과 함께
                  보여 줬다(A-02·A-04, PT-08).
            🔒 헤더는 **화면의 맥락**이 사는 자리다. 여기로 오면 폭 제약이 사라지고(가로가
               남는다) 매 화면에서 범위가 보인다 — 두 결함이 같은 이동으로 풀린다.
            ⚠️ 레일은 이제 **이동 경로만** 갖는다(브랜드 + 메뉴 + 계정). 그래서 ≤768px 에서
               하단 탭바로 통째로 옮길 수 있다 — 스위처가 남아 있었으면 불가능했다.
          */}
          <div className="pos-head-store">
            <StoreSwitcher stores={stores} selectedId={selected?.id ?? null} />
          </div>
        </header>
        {/*
          🔴 **매장이 조용히 바뀌었다** (리뷰 A-19). 케이스 상세의 기능 점프가 전역 선택
             매장을 바꾸는데 아무도 알리지 않았다 — 이후 모든 탭이 새 매장 기준으로
             남는다. 셸에 두면 **어느 목적지로 점프해도** 같은 안내가 뜬다.
          🔒 `useSearchParams` 는 정적 렌더에서 Suspense 경계를 요구한다. 없으면 빌드가
             막히는데, 그 실패는 이 화면과 상관없는 다른 화면에서 난다.
        */}
        {/* 🔒 **긴급이 가장 위다.** 결제 유예 안내가 사고 알림을 가리면 안 된다. */}
        <UrgentInterrupt items={urgent} />
        <Suspense fallback={null}>
          <StoreScopeNotice stores={stores} selectedId={selected?.id ?? null} />
        </Suspense>
        {banner}
        {/* 🔒 본문만 독립 스크롤한다 — 1366×768 에서 페이지 전체가 스크롤되면 레일과
            헤더가 밀려 올라가 홈 도달 경로가 화면에서 사라진다.
            🔒 `<main>` 랜드마크다(리뷰 D-04) — 스크린리더가 "본문" 으로 건너뛸 수 있고
               위 건너뛰기 링크의 목적지가 된다. `<div>` 였을 때는 둘 다 불가능했다. */}
        <main id="pos-content" className="pos-content" tabIndex={-1}>
          {/* 🔴 목록 → 상세 → 뒤로 오면 맨 위로 돌아갔다 (리뷰 A-05). 스크롤 컨테이너가
              페이지가 아니라 이 `<main>` 이라 브라우저 기본 복원이 걸리지 않는다. */}
          <ScrollMemory />
          {children}
        </main>
      </div>
      {/* 🔒 셸의 **세 번째 컬럼**이다. 화면마다 붙이면 정본 8화면 중 절반이 누락되고,
          그 절반은 "이 화면은 원래 상세가 없다" 로 읽힌다 — `assistantSlot` 이 문서
          4곳에만 존재하다 Phase 5.C 에서야 발견된 것과 같은 형태다. */}
      {hasDetail && <DetailPane title={detailTitle ?? '상세'}>{detail}</DetailPane>}

      {/* 🔒 **매니저 입구는 셸이 소유한다** — 화면마다 붙이면 34개 중 하나는 반드시 잊는다
          (`assistant-surfaces.test.ts`). 질문 패널이 서 있던 우하단 자리에
          '매니저에게 물어보기' 링크(`/manager`)를 둔다 (PLAN70 Phase 8 8.7 2단계).

          🔒 매니저 대화를 쓸 수 있는 역할(owner, hq_admin, store_manager)에게만 보인다.
             staff 의 매장 조회는 없앴고 대체 경로를 만들지 않는다(사용자 결정 2026-10-12).
          🔒 `.pos-head` 밖에 둔다. 헤더 안에 두고 `transform` 으로만 내리면 헤더 폭을 계속
             먹어 제목이 좁아진다. */}
      {!hideManagerEntry && showManagerAskEntry(session?.role) ? <ManagerAskEntry /> : null}
    </div>
  );
}
