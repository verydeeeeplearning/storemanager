/**
 * 점주 Agent-first 셸 (PLAN68 U02 · ADR-68-UI-01).
 *
 * 🔒 **기존 `AppShell` 을 바꾸지 않는다.** 이 셸은 서버가 매니저 대화 열림을 확인한 점주
 *    역할에게만 쓰인다. `/today` 와 기존 내비는 그대로 남는다.
 * 🔒 **레이아웃 클래스는 `AppShell` 과 같다.** 768px 이하에서 레일이 하단 탭바로 바뀌는
 *    규칙, 본문 독립 스크롤, 건너뛰기 링크를 새로 만들지 않고 그대로 받는다.
 * 🔒 **매니저 입구(`ManagerAskEntry`)를 올리지 않는다.** 이 셸의 화면이 곧 매니저 대화이므로,
 *    입구를 함께 올리면 같은 화면에 대화 버튼이 2개 생긴다.
 * 🔒 **긴급 배너가 가장 위다.** 장애 안내가 사고 알림을 가리면 안 된다.
 */

import Link from 'next/link';
import { Suspense, type ReactNode } from 'react';

import { BrandMark } from '@/components/BrandMark';
import { Icon } from '@/components/Icon';
import { NavPending } from '@/components/NavPending';
import { ScrollMemory } from '@/components/ScrollMemory';
import { StoreScopeNotice } from '@/components/StoreScopeNotice';
import { StoreSwitcher } from '@/components/StoreSwitcher';
import { UrgentInterrupt } from '@/components/UrgentInterrupt';
import {
  MANAGER_DESTINATIONS,
  managerScopeLabel,
  type ManagerDestinationKey,
} from '@/lib/agent-entry-routing';
import { triage } from '@/lib/briefing-triage';
import { loadTodayBriefing } from '@/lib/manager-server';
import type { ManagerBriefingItem } from '@/lib/manager-types';
import type { SwitchableStore } from '@/lib/store-context';
import { loadStoreContext } from '@/lib/store-context-server';

type ShellProps = {
  active: ManagerDestinationKey;
  title: string;
  subtitle?: string;
  /** 사람이 읽는 역할 이름(`loadShellIdentity().role`). */
  role: string;
  /** 상류 장애로 화면 일부를 불러오지 못했다. 꺼진 기능과 다른 안내를 쓴다. */
  degraded: boolean;
  children: ReactNode;
};

export function AgentOwnerShellView({
  active,
  title,
  subtitle,
  role,
  degraded,
  stores,
  selectedId,
  scope,
  urgent,
  children,
}: ShellProps & {
  stores: readonly SwitchableStore[];
  selectedId: string | null;
  /** 상단에 고정하는 매장 범위 문구(`managerScopeLabel`). */
  scope: string;
  urgent: ManagerBriefingItem[];
}) {
  return (
    <div className="pos-shell agent-owner-shell" data-detail={false}>
      <a className="pos-skip" href="#pos-content">본문으로 건너뛰기</a>
      <nav className="pos-rail" aria-label="매니저 메뉴">
        <Link className="pos-brand" href="/manager" aria-label="마이파이소 매니저">
          <BrandMark />
          <span className="pos-brand-text">
            마이파이소<small>MY PIE, MY BUSINESS</small>
          </span>
        </Link>
        <ul className="pos-nav">
          {MANAGER_DESTINATIONS.map((item) => (
            <li key={item.key}>
              <Link
                href={item.href}
                aria-current={item.key === active ? 'page' : undefined}
                data-active={item.key === active}
              >
                <span className="pos-nav-icon">
                  <Icon name={item.icon} size={20} />
                </span>
                <span className="pos-nav-label">{item.label}</span>
                <NavPending />
              </Link>
            </li>
          ))}
        </ul>
      </nav>

      <div className="pos-main">
        <header className="pos-head">
          <div className="pos-head-title">
            <h1>{title}</h1>
            {subtitle ? <p>{subtitle}</p> : null}
          </div>
          {/* 역할과 매장을 화면 상단에 고정한다. 하단 탭바에는 계정 줄이 들어가지 않는다.
              기존 화면으로 돌아가는 길도 여기 둔다. 세 목적지 목록에 넣으면 목적지가 4개가 된다. */}
          <p className="agent-shell-scope">
            <b>{role}</b>
            <span>{scope}</span>
            <Link href="/today">오늘 화면</Link>
          </p>
          <div className="pos-head-store">
            <StoreSwitcher stores={stores} selectedId={selectedId} />
          </div>
        </header>
        <UrgentInterrupt items={urgent} />
        <Suspense fallback={null}>
          <StoreScopeNotice stores={stores} selectedId={selectedId} />
        </Suspense>
        {degraded ? (
          <p className="agent-shell-degraded" role="status">
            매니저 정보를 지금 불러오지 못했어요. 이미 맡긴 업무는 그대로 진행되며, 잠시 후 다시
            확인해 주세요.
          </p>
        ) : null}
        <main id="pos-content" className="pos-content" tabIndex={-1}>
          <ScrollMemory />
          {children}
        </main>
      </div>
    </div>
  );
}

/** 셸이 매장 문맥과 긴급 항목을 직접 읽는다(`AppShell` 과 같은 이유). */
export async function AgentOwnerShell(props: ShellProps) {
  const [{ status, stores, selected }, briefing] = await Promise.all([
    loadStoreContext(),
    loadTodayBriefing(),
  ]);
  return (
    <AgentOwnerShellView
      {...props}
      stores={stores}
      selectedId={selected?.id ?? null}
      scope={managerScopeLabel(status !== null, stores.length, selected)}
      urgent={triage(briefing).urgent}
    />
  );
}
