'use client';

import Link from 'next/link';
import { useRef } from 'react';
import { Icon } from './Icon';
import { NavPending } from './NavPending';
import { ManagerPanelLink } from './ManagerConversationPanel';
import { managerNav, primaryNav, type NavKey } from '@/lib/nav';

export type WorkspaceNavKey = NavKey | typeof managerNav[number]['key'];

export function WorkspaceNavigation({ active, managerEnabled }: { active: WorkspaceNavKey; managerEnabled: boolean }) {
  const popup = useRef<HTMLDivElement>(null);
  const more = useRef<HTMLButtonElement>(null);
  const items = [
    ...(managerEnabled ? managerNav : []),
    ...primaryNav.map((item) => ({ ...item, label: item.key === 'store' ? '우리 가게' : item.label })),
  ];
  const mobile = new Set(managerEnabled ? ['manager', 'work', 'today', 'store'] : ['today', 'ops', 'store', 'notifications']);
  const destination = (item: typeof items[number]) => {
    const Destination = item.key === 'manager' ? ManagerPanelLink : Link;
    return <Destination href={item.href} aria-current={item.key === active ? 'page' : undefined}
      data-active={item.key === active} onNavigate={() => popup.current?.hidePopover() }>
      <span className="pos-nav-icon"><Icon name={item.icon} size={20} /></span>
      <span className="pos-nav-label">{item.label}</span><NavPending />
    </Destination>;
  };
  return <nav className="workspace-navigation" aria-label="주요 메뉴">
    <ul className="pos-nav">
      {items.map((item) => <li key={item.key} data-mobile-primary={mobile.has(item.key)}>{destination(item)}</li>)}
      <li className="workspace-more">
        <button ref={more} type="button" popoverTarget="workspace-menu" aria-label="전체 메뉴"
          data-active={!mobile.has(active)}>
          <Icon name="more" size={20} /><span>더보기</span>
        </button>
      </li>
    </ul>
    <div ref={popup} id="workspace-menu" popover="auto" className="workspace-menu"
      onKeyDown={(event) => { if (event.key === 'Escape') more.current?.focus(); }}>
      <p>전체 메뉴</p>
      <ul className="pos-nav">{items.filter((item) => !mobile.has(item.key)).map((item) => <li key={item.key}>{destination(item)}</li>)}</ul>
    </div>
  </nav>;
}
