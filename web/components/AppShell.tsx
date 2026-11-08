import Link from 'next/link';
import { Suspense, type ReactNode } from 'react';
import { ManagerPanelScope, type ManagerPanelRequest } from './ManagerConversationPanel';
import { ManagerSessionRefresh } from './ManagerSessionRefresh';
import { WorkspaceNavigation, type WorkspaceNavKey } from './WorkspaceNavigation';
import { ScrollMemory } from './ScrollMemory';
import { StoreScopeNotice } from './StoreScopeNotice';
import { StoreSwitcher } from './StoreSwitcher';
import { UrgentInterrupt } from './UrgentInterrupt';
import { DetailPane } from './ui/DetailPane';
import { showManagerNavigation, managerScopeLabel } from '@/lib/agent-entry-routing';
import { getVerifiedIdentity } from '@/lib/auth';
import { triage } from '@/lib/briefing-triage';
import { loadTodayBriefing } from '@/lib/manager-server';
import type { ManagerBriefingItem } from '@/lib/manager-types';
import type { SwitchableStore } from '@/lib/store-context';
import { loadStoreContext } from '@/lib/store-context-server';

type ShellProps = {
  active: WorkspaceNavKey; title: string; subtitle?: string;
  identity: { initial: string; role: string };
  banner?: ReactNode; detail?: ReactNode; detailTitle?: string;
  disableManagerPanel?: boolean; degraded?: boolean;
  /**
   * 휴대폰 폭(≤768px)에서 하단 탭 바를 그리지 않는 집중 표시. 넓은 화면의 왼쪽 메뉴는 그대로다.
   * 🔒 화면 안에 나가는 길(건너뛰기·뒤로 가기 링크)이 있는 첫 진입 화면에서만 켠다 —
   *    그 길이 없는 화면에서 켜면 사용자가 갇힌다(`_설계브리프` §3.1).
   */
  focus?: boolean;
  managerRequest?: ManagerPanelRequest;
  children: ReactNode;
};

/** All owner destinations share navigation, store scope and the layout-owned conversation. */
export function AppShellView({ active, title, subtitle, identity, banner, detail, detailTitle,
  disableManagerPanel = false, degraded = false, focus = false, managerRequest, children, stores, selectedId,
  scope, urgent, sessionKey, managerEnabled }: ShellProps & {
    stores: readonly SwitchableStore[]; selectedId: string | null; scope: string;
    urgent: ManagerBriefingItem[]; sessionKey: string; managerEnabled: boolean;
  }) {
  const enabled = managerEnabled && !disableManagerPanel;
  return <ManagerPanelScope scopeKey={sessionKey} store={stores.find((item) => item.id === selectedId) ?? null}
    stores={stores} enabled={enabled} request={managerRequest}>
    <div className="pos-shell workspace-shell" data-workspace-shell data-detail={Boolean(detail)} data-surface={active}
      data-focus={focus ? 'true' : undefined}>
      <a className="pos-skip" href="#pos-content">본문으로 건너뛰기</a>
      <ManagerSessionRefresh />
      <div className="pos-rail">
        <Link className="pos-brand" href="/today" aria-label="마이파이소"><span className="pos-brand-text">마이파이소</span></Link>
        <WorkspaceNavigation active={active} managerEnabled={managerEnabled} />
      </div>
      <div className="pos-main">
        <header className="pos-head">
          <div className="pos-head-title"><h1>{title}</h1>{subtitle ? <p>{subtitle}</p> : null}</div>
          <p className="workspace-scope"><b>{identity.role}</b><span>{scope}</span></p>
          <div className="pos-head-store"><StoreSwitcher stores={stores} selectedId={selectedId} /></div>
        </header>
        <UrgentInterrupt items={urgent} />
        <Suspense fallback={null}><StoreScopeNotice stores={stores} selectedId={selectedId} /></Suspense>
        {degraded ? <p className="workspace-degraded" role="status">
          매니저 정보를 지금 불러오지 못했어요. 이미 맡긴 업무는 그대로 진행되며, 잠시 후 다시 확인해 주세요.
        </p> : null}
        {banner}
        <main key={sessionKey} id="pos-content" className="pos-content" tabIndex={-1}><ScrollMemory />{children}</main>
      </div>
      {detail ? <DetailPane key={sessionKey} title={detailTitle ?? '상세'}>{detail}</DetailPane> : null}
    </div>
  </ManagerPanelScope>;
}

export async function AppShell(props: ShellProps) {
  const [{ status, stores, selected }, session, briefing] = await Promise.all([
    loadStoreContext(), getVerifiedIdentity(), loadTodayBriefing(),
  ]);
  return <AppShellView {...props} stores={stores} selectedId={selected?.id ?? null}
    scope={managerScopeLabel(status !== null, stores.length, selected)}
    urgent={triage(briefing).urgent}
    managerEnabled={showManagerNavigation(session?.role)}
    sessionKey={`${session?.tenantId}:${session?.actorId}:${session?.role}:${selected?.id ?? 'none'}`} />;
}
