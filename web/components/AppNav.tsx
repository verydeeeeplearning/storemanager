'use client';

import Link from 'next/link';
import { useRef } from 'react';
import { navigation, type SurfaceKey } from '@/lib/surfaces';

export function AppNav({ active }: { active: SurfaceKey }) {
  const menuRef = useRef<HTMLDialogElement>(null);
  const closeMenu = () => menuRef.current?.close();

  return (
    <>
      <aside className="sidebar">
        <Link className="brand" href="/owner"><span className="brand-mark">店</span><span>내 가게 매니저</span></Link>
        <p className="nav-label">Workspace</p>
        <nav className="nav" aria-label="주요 메뉴">
          {navigation.map((item) => <Link key={item.href} href={item.href} aria-current={item.href === `/${active}` ? 'page' : undefined} data-active={item.href === `/${active}`}>{item.label}</Link>)}
        </nav>
        <div className="sidebar-foot"><strong>성수 F&amp;B · 운영 중</strong><br />마지막 동기화 1분 전<br />데이터 격리 정상</div>
      </aside>

      <header className="mobile-appbar">
        <Link className="brand" href="/owner"><span className="brand-mark">店</span><span>내 가게 매니저</span></Link>
        <button className="menu-control" aria-haspopup="dialog" aria-controls="mobile-menu" aria-label="전체 메뉴 열기" onClick={() => menuRef.current?.showModal()}>메뉴</button>
      </header>
      <dialog className="mobile-menu" id="mobile-menu" ref={menuRef} aria-label="전체 메뉴">
        <div className="mobile-menu-head">
          <span className="brand"><span className="brand-mark">店</span><span>내 가게 매니저</span></span>
          <button className="menu-control inverse" aria-label="전체 메뉴 닫기" onClick={closeMenu}>닫기</button>
        </div>
        <p className="nav-label">Workspace</p>
        <nav className="mobile-nav" aria-label="모바일 주요 메뉴">
          {navigation.map((item, index) => <Link key={item.href} href={item.href} aria-current={item.href === `/${active}` ? 'page' : undefined} data-active={item.href === `/${active}`} onClick={closeMenu}><small>/{String(index + 1).padStart(2, '0')}</small>{item.label}</Link>)}
        </nav>
        <div className="mobile-menu-foot">성수 F&amp;B · 마지막 동기화 1분 전</div>
      </dialog>
    </>
  );
}
