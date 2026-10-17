/**
 * 준비실 안에서 하는 변경 (PLAN_54 C9 Phase 6 · x1 하네스).
 *
 * 🔒 stub 은 **실제 봉투**(`{data}`)를 준다. 이유는 [[GrantDossierStart.test.tsx]] 와 같다 —
 *    이 표면의 8개 엔드포인트는 전부 `GrantDossierFeatureEnvelopeDTO` 를 돌려준다.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { GrantDossierActions } from './GrantDossierActions';
import type { DossierActionContext } from '@/lib/dossier-actions';

const refresh = vi.fn();

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh }) }));

afterEach(() => {
  vi.unstubAllGlobals();
  refresh.mockClear();
});

const CASE = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';

const CONTEXT: DossierActionContext = {
  caseId: CASE,
  version: 3,
  actions: ['review_for_manual_submission', 'cancel', 'answer_safe_facts'],
  unselectedDocuments: [],
};

type Call = { url: string; body: Record<string, unknown> };

function stubFetch(status = 200, body?: unknown) {
  const calls: Call[] = [];
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    calls.push({ url, body: JSON.parse(String(init.body)) as Record<string, unknown> });
    return {
      ok: status < 400,
      status,
      json: async () => body ?? { data: { case_id: CASE, version: 4 }, available_actions: [] },
    } as Response;
  });
  return calls;
}

describe('봉투가 정한 것만 그린다', () => {
  it('변경 조치가 없어도 이전·다음 준비 기록으로 이동할 수 있다', () => {
    render(<GrantDossierActions context={{ ...CONTEXT, actions: [],
      parentPreparationCaseId: 'previous-case', nextPreparationCaseIds: ['next-case'] }} />);
    expect(screen.getByRole('link', { name: '이전 준비 기록 보기' }).getAttribute('href'))
      .toBe('/store/grants/dossiers/previous-case');
    expect(screen.getByRole('link', { name: '새 준비실로 이동' }).getAttribute('href'))
      .toBe('/store/grants/dossiers/next-case');
  });
  it('🔒 판 번호가 없으면 아무 조치도 열지 않는다 — 눌러 봐야 전부 거절이다', () => {
    const { container } = render(
      <GrantDossierActions context={{ ...CONTEXT, version: null, actions: ['cancel'] }} />,
    );
    expect(container.textContent).toBe('');
  });

  it('🔒 우리가 부를 수 없는 조치는 그리지 않는다', () => {
    render(<GrantDossierActions context={CONTEXT} />);
    expect(screen.queryByRole('button', { name: /안전사실|safe/i })).toBeNull();
    expect(screen.getByRole('button', { name: '초안 검토를 마쳤습니다' })).toBeTruthy();
  });
});

describe('성공은 성공이라고 읽는다', () => {
  it('🔴 `{data}` 봉투를 성공으로 읽고 다시 읽는다 — `{item}` 을 찾으면 100% 실패로 보인다', async () => {
    const calls = stubFetch();
    render(<GrantDossierActions context={CONTEXT} />);
    fireEvent.click(screen.getByRole('button', { name: '초안 검토를 마쳤습니다' }));

    await waitFor(() => expect(refresh).toHaveBeenCalled());
    expect(calls).toHaveLength(1);
    expect(calls[0].url).toBe(
      `/api/grants/dossiers/${CASE}/review`,
    );
    expect(calls[0].body.expected_version).toBe(3);
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('🔒 판이 어긋났으면 "잠시 후" 가 아니라 새로 고치라고 한다', async () => {
    stubFetch(409);
    render(<GrantDossierActions context={CONTEXT} />);
    fireEvent.click(screen.getByRole('button', { name: '준비 중단하기' }));

    await waitFor(() => expect(screen.getByRole('status')).toBeTruthy());
    expect(screen.getByRole('status').textContent).toMatch(/새로 고쳐/);
    expect(refresh).not.toHaveBeenCalled();
  });
});
