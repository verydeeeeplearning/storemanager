/**
 * 매니저 입구 (PLAN70 Phase 8 8.7 2단계).
 *
 * 🔒 질문 패널 자리에 서는 것은 입력창이 아니라 매니저 대화(`/manager`)로 가는 링크다.
 *    화면 안에서 답하지 않으므로 서버가 답을 만들 통로(`/api/assistant/*`)를 열지 않는다.
 * 🔒 문구는 '매니저에게 물어보기' 하나다. 화면별 질문 문구를 다시 만들지 않는다.
 */
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { MANAGER_ASK_ENTRY_TEXT, ManagerAskEntry } from './ManagerAskEntry';

describe('ManagerAskEntry', () => {
  it('링크 하나이고 매니저 대화로 간다', () => {
    render(<ManagerAskEntry />);
    const link = screen.getByRole('link', { name: '매니저에게 물어보기' });
    expect(link.getAttribute('href')).toBe('/manager');
    expect(MANAGER_ASK_ENTRY_TEXT).toBe('매니저에게 물어보기');
  });

  it('입력창, 전송 버튼, 패널을 그리지 않는다', () => {
    const { container } = render(<ManagerAskEntry />);
    expect(container.querySelector('input, textarea, form, aside, [role="dialog"]')).toBeNull();
    expect(screen.queryByRole('button')).toBeNull();
  });

  it('포커스된 조작요소를 덮으면 비켜서고, 입구에 포커스가 오면 돌아온다', () => {
    render(
      <div>
        <ManagerAskEntry />
        <button type="button">아래 조작요소</button>
      </div>,
    );
    const link = screen.getByRole('link', { name: '매니저에게 물어보기' });
    const other = screen.getByRole('button', { name: '아래 조작요소' });
    // jsdom 에는 레이아웃이 없으므로 겹침과 키보드 포커스를 직접 정한다.
    link.getBoundingClientRect = () => ({ left: 0, top: 0, right: 100, bottom: 40 }) as DOMRect;
    other.getBoundingClientRect = () => ({ left: 10, top: 10, right: 60, bottom: 30 }) as DOMRect;
    other.matches = (() => true) as unknown as typeof other.matches;

    fireEvent.focusIn(other);
    expect(link.getAttribute('data-yield')).toBe('true');

    fireEvent.focusIn(link);
    expect(link.getAttribute('data-yield')).toBeNull();
  });

  it('겹치지 않는 조작요소에 포커스가 가도 비켜서지 않는다', () => {
    render(
      <div>
        <ManagerAskEntry />
        <button type="button">먼 조작요소</button>
      </div>,
    );
    const link = screen.getByRole('link', { name: '매니저에게 물어보기' });
    const other = screen.getByRole('button', { name: '먼 조작요소' });
    link.getBoundingClientRect = () => ({ left: 0, top: 0, right: 100, bottom: 40 }) as DOMRect;
    other.getBoundingClientRect = () => ({ left: 300, top: 300, right: 360, bottom: 330 }) as DOMRect;
    other.matches = (() => true) as unknown as typeof other.matches;

    fireEvent.focusIn(other);
    expect(link.getAttribute('data-yield')).toBeNull();
  });
});
