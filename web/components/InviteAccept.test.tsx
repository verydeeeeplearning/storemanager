import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { InviteAccept } from './InviteAccept';

const TOKEN = 'a'.repeat(32);
const TODAY = '2026-09-09';

const { refreshSession, createClient, isSupabaseConfigured } = vi.hoisted(() => {
  const refreshSession = vi.fn();
  const createClient = vi.fn(() => ({ auth: { refreshSession } }));
  const isSupabaseConfigured = vi.fn(() => true);
  return { refreshSession, createClient, isSupabaseConfigured };
});

vi.mock('@/lib/supabase/client', () => ({ createClient, isSupabaseConfigured }));

function fillForm() {
  fireEvent.change(screen.getByLabelText('이름'), { target: { value: '박직원' } });
  fireEvent.change(screen.getByLabelText('생년월일'), { target: { value: '1995-01-01' } });
  fireEvent.change(screen.getByLabelText('입사일'), { target: { value: '2026-01-01' } });
  fireEvent.click(screen.getByRole('checkbox'));
}

beforeEach(() => {
  refreshSession.mockReset();
  createClient.mockClear();
  isSupabaseConfigured.mockReturnValue(true);
  Object.defineProperty(window, 'location', {
    configurable: true,
    value: { ...window.location, assign: vi.fn() },
  });
});

afterEach(() => vi.unstubAllGlobals());

describe('InviteAccept — claim refresh lifecycle', () => {
  it('성공 응답 뒤 토큰을 갱신하고 이동한다', async () => {
    refreshSession.mockResolvedValue({ error: null });
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        new Response(JSON.stringify({ tenantId: 't', requiresTokenRefresh: true }), { status: 200 }),
      ),
    );
    render(<InviteAccept token={TOKEN} storeName="성수 1호점" role="staff" today={TODAY} />);
    fillForm();

    fireEvent.click(screen.getByRole('button', { name: '합류하기' }));

    await waitFor(() => expect(refreshSession).toHaveBeenCalledTimes(1));
    expect(window.location.assign).toHaveBeenCalledWith('/');
  });

  it('토큰 갱신 실패 시 앱으로 보내지 않는다', async () => {
    refreshSession.mockResolvedValue({ error: new Error('expired') });
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(JSON.stringify({ tenantId: 't' }), { status: 200 })),
    );
    render(<InviteAccept token={TOKEN} storeName="성수 1호점" role="staff" today={TODAY} />);
    fillForm();

    fireEvent.click(screen.getByRole('button', { name: '합류하기' }));

    await waitFor(() =>
      expect(window.location.assign).toHaveBeenCalledWith('/login?reason=token_refresh_failed'),
    );
    expect(window.location.assign).not.toHaveBeenCalledWith('/');
  });

  it('mock 세션은 refresh 대상이 없어도 성공 후 이동한다', async () => {
    isSupabaseConfigured.mockReturnValue(false);
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        new Response(JSON.stringify({ tenantId: 't', requiresTokenRefresh: true }), { status: 200 }),
      ),
    );
    render(<InviteAccept token={TOKEN} storeName="성수 1호점" role="staff" today={TODAY} />);
    fillForm();

    fireEvent.click(screen.getByRole('button', { name: '합류하기' }));

    await waitFor(() => expect(window.location.assign).toHaveBeenCalledWith('/'));
    expect(refreshSession).not.toHaveBeenCalled();
  });
});
