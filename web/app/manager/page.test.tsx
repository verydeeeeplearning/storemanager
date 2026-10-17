import type { ReactNode } from 'react';
import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { getVerifiedIdentity } from '@/lib/auth';

import ManagerPage from './page';

vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: vi.fn() }));
vi.mock('@/lib/manager-server', () => ({
  loadManagerConversations: async () => ({ ok: true, page: { items: [] } }),
  loadManagerWork: async () => ({ ok: true, page: { items: [] } }),
}));
vi.mock('@/lib/store-context-server', () => ({
  loadStoreContext: async () => ({ selected: { id: 'store-one', name: '첫 매장' }, stores: [] }),
}));
vi.mock('./shell-gate', () => ({
  managerShellGate: async () => ({ kind: 'shell', role: '본사 관리자', degraded: false }),
}));
vi.mock('@/components/AgentOwnerShell', () => ({ AgentOwnerShell: ({ children }: { children: ReactNode }) => children }));
vi.mock('@/components/ManagerConversationSurface', () => ({ ManagerConversationSurface: () => <div>대화</div> }));
vi.mock('@/components/ManagerMemoryPanel', () => ({ ManagerMemoryPanel: () => <section aria-label="매장 기억">기억 보기</section> }));

describe('manager page memory visibility', () => {
  it.each(['owner', 'hq_admin', 'store_manager'])('uses the verified %s role when the shell label is localized', async (role) => {
    vi.mocked(getVerifiedIdentity).mockResolvedValue({ actorId: 'actor', tenantId: 'tenant', role });
    render(await ManagerPage());
    expect(screen.queryByRole('region', { name: '매장 기억' }) !== null).toBe(role !== 'store_manager');
  });
});
