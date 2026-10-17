import type { ReactNode } from 'react';
import { render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { getVerifiedIdentity } from '@/lib/auth';
import type { CaseDetail } from '@/lib/case-detail';
import IncidentDetailPage from './page';

/**
 * 사고 상세 쪽의 조치는 **서버가 확인한 역할**로 열린다 (P71-F017).
 *
 * 🔒 역할을 화면 안에서 짐작하지 않는다. 신원을 읽지 못하면 `null` 이고, 그러면 두 조치
 *    컴포넌트 모두 쓰기 버튼을 열지 않는다. 컴포넌트 안은 각자의 시험이 본다.
 */
vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: vi.fn() }));

const DETAIL = { id: 'inc-9', version: 4, stateCode: 'acknowledged' } as unknown as CaseDetail;

vi.mock('@/components/CaseDetailShell', () => ({
  CaseDetailShell: (props: {
    footer: (context: { storeId: string; detail: CaseDetail }) => ReactNode;
  }) => <div>{props.footer({ storeId: 'store-9', detail: DETAIL })}</div>,
}));
vi.mock('@/components/IncidentCloseForm', () => ({
  IncidentCloseForm: (props: Record<string, unknown>) => (
    <output aria-label="종결 폼">{JSON.stringify(props)}</output>
  ),
}));
vi.mock('@/components/IncidentFactTakeover', () => ({
  IncidentFactTakeover: (props: Record<string, unknown>) => (
    <output aria-label="사실·인수">{JSON.stringify(props)}</output>
  ),
}));

const identity = vi.mocked(getVerifiedIdentity);

beforeEach(() => {
  identity.mockResolvedValue({ actorId: 'actor-1', tenantId: 'tenant-1', role: 'store_manager' });
});
afterEach(() => vi.clearAllMocks());

function props(label: string) {
  return JSON.parse(screen.getByLabelText(label).textContent ?? '{}') as Record<string, unknown>;
}

describe('사고 상세 페이지 — 조치에 서버가 확인한 역할을 넘긴다', () => {
  it('두 조치 모두 같은 사고·매장·버전·상태·역할을 받는다', async () => {
    render(await IncidentDetailPage({ params: Promise.resolve({ incidentId: 'inc-9' }) }));
    for (const label of ['종결 폼', '사실·인수']) {
      expect(props(label)).toEqual({
        incidentId: 'inc-9',
        storeId: 'store-9',
        version: 4,
        stateCode: 'acknowledged',
        role: 'store_manager',
      });
    }
  });

  it('🔒 신원을 읽지 못하면 역할은 null 이다 — 지어내지 않는다', async () => {
    identity.mockResolvedValue(null);
    render(await IncidentDetailPage({ params: Promise.resolve({ incidentId: 'inc-9' }) }));
    expect(props('종결 폼').role).toBeNull();
    expect(props('사실·인수').role).toBeNull();
  });
});
