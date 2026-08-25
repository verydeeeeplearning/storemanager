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
import type { ReactNode } from 'react';
import { AssistantPanel } from '@/components/assistant/AssistantPanel';
import { BrandMark } from '@/components/BrandMark';
import { Icon } from '@/components/Icon';
import { StoreSwitcher } from '@/components/StoreSwitcher';
import { DetailPane } from '@/components/ui/DetailPane';
import { primaryNav, type NavKey } from '@/lib/nav';
import { loadStoreContext } from '@/lib/store-context-server';

export async function AppShell({
  active,
  title,
  subtitle,
  identity,
  banner,
  detail,
  detailTitle,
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
  children: ReactNode;
}) {
  // 🔒 **셸이 직접 읽는다.** 호출자가 넘기게 하면 27개 화면 중 하나는 반드시 잊고,
  //    그 화면만 스위처 없이 늘 1호점을 보여 준다 — 오류 없이(`E0` · `42` §1.1 상시 셸).
  const { stores, selected } = await loadStoreContext();

  const hasDetail = Boolean(detail);

  return (
    <div className="pos-shell" data-detail={hasDetail}>
      <nav className="pos-rail" aria-label="주요 메뉴">
        <Link className="pos-brand" href="/today">
          <BrandMark />
          <span className="pos-brand-text">
            청솔로9<small>ANYONE · ANYTIME · ANYWHERE</small>
          </span>
        </Link>
        <StoreSwitcher stores={stores} selectedId={selected?.id ?? null} />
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
          {/* 🔒 **대화 입구는 셸 크롬에 있다** (PLAN_55 · SPEC v2 §4). 우하단 플로팅
              버블을 쓰지 않는 이유는 그것이 상담 위젯의 형태이기 때문이다 — 점주는
              그것을 다른 탭에 실제로 띄워 놓고 있고, 본문을 가리면서 문맥도 못 싣는다.
              여기 두면 `active` 를 그대로 문맥으로 넘길 수 있다. */}
          <AssistantPanel screenKey={active} />
        </header>
        {banner}
        {/* 🔒 본문만 독립 스크롤한다 — 1366×768 에서 페이지 전체가 스크롤되면 레일과
            헤더가 밀려 올라가 홈 도달 경로가 화면에서 사라진다. */}
        <div className="pos-content">{children}</div>
      </div>
      {/* 🔒 셸의 **세 번째 컬럼**이다. 화면마다 붙이면 정본 8화면 중 절반이 누락되고,
          그 절반은 "이 화면은 원래 상세가 없다" 로 읽힌다 — `assistantSlot` 이 문서
          4곳에만 존재하다 Phase 5.C 에서야 발견된 것과 같은 형태다. */}
      {hasDetail && <DetailPane title={detailTitle ?? '상세'}>{detail}</DetailPane>}
    </div>
  );
}
