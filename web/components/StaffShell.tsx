import Link from 'next/link';
import type { ReactNode } from 'react';

import { BrandMark } from '@/components/BrandMark';
import { staffNav, type StaffNavKey } from '@/lib/staff-nav';

/**
 * 직원(OPERATOR) 전용 셸 — **모바일 우선** (PLAN_49 직원 웹 표면).
 *
 * 점주 셸(`AppShell`)의 PoS 좌측 레일을 쓰지 않는다. 이유는 두 가지다.
 *
 * 1. **쓰는 자리가 다르다.** 직원은 매장에서 폰 브라우저로, 대개 한 손으로, 출근 직후에
 *    쓴다. 데스크톱 레일과 다탭 IA 는 그 자리에 맞지 않는다.
 * 2. 🔒 **경계를 구조로 만든다.** `_설계브리프` §6-1 이 점주 표면과 직원 표면 사이에 직접
 *    이동 링크를 두지 못하게 한다. 같은 셸에서 역할로만 가르면 그 경계는 조건문 하나에
 *    달리고, 조건문은 언젠가 뒤집힌다. 셸을 나누면 링크가 애초에 생기지 않는다.
 *
 * ⚠️ **웹 설계 정본이 없다.** `_설계브리프` §4.1 이 직원을 웹에서 제외해 데모 26화면이
 *    전부 점주다. 앱 화면(`A-SHOME` 등)은 앱 폼팩터로만 그려져 있다. 그래서 여기 레이아웃은
 *    앱을 1:1 이식한 것이 아니라 **웹 폼팩터로 다시 세운 것**이고, 그 판단은 PLAN_49 에
 *    기록돼 있다 — 코드에 가정으로 묻지 않는다.
 */
export function StaffShell({
  title,
  subtitle,
  identity,
  active,
  children,
}: {
  title: string;
  subtitle?: string;
  identity: { initial: string; role: string };
  /** 현재 탭. 없으면 항해를 그리지 않는다 — 화면 하나짜리 셸에서 탭은 소음이다. */
  active?: StaffNavKey;
  children: ReactNode;
}) {
  return (
    <div className="staff-shell">
      <header className="staff-head">
        <div className="staff-head-brand">
          <BrandMark />
          {/* 🔒 이니셜을 이름처럼 쓰지 않는다 — `AppShell` 과 같은 이유다. 여기엔
              아바타가 없어 중복은 아니었지만, 이름 자리에 글자 하나만 뜨는 건 마찬가지다. */}
          <span className="staff-head-who">{identity.role}</span>
        </div>
        <div className="staff-head-title">
          <h1>{title}</h1>
          {subtitle ? <p>{subtitle}</p> : null}
        </div>
      </header>
      <main className="staff-main">{children}</main>
      {active ? (
        // 🔒 목적지는 `lib/staff-nav` 하나에서만 온다. 여기에 직접 적으면 점주 라우트가
        //    섞여 들어와도 센서가 못 본다(`_설계브리프` §6-1 은 두 표면의 직접 이동을 금한다).
        <nav className="staff-tabs" aria-label="직원 메뉴">
          {staffNav.map((item) => (
            <Link
              key={item.key}
              href={item.href}
              className="staff-tab"
              aria-current={item.key === active ? 'page' : undefined}
            >
              {item.label}
            </Link>
          ))}
        </nav>
      ) : null}
    </div>
  );
}
