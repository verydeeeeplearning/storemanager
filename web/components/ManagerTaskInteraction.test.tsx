import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ManagerInteractionDefault, ManagerTaskInteraction } from './ManagerTaskInteraction';

const ID = '11111111-1111-4111-8111-111111111111';
const item = { case_id: ID, store_id: ID, mode: 'autonomous', source: 'task', version: 1,
  expires_at: '2099-01-01T00:00:00Z', feedback_artifact_ref: null };
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
describe('Task interaction changes', () => {
  it('shows the inherited source without claiming an explicit child choice', async () => {
    const parent = '22222222-2222-4222-8222-222222222222';
    vi.stubGlobal('fetch', vi.fn(async () => Response.json({ interaction: { ...item, source: 'inherited',
      inherited_from_case_id: parent, inherited_from_version: 3 } })));
    render(<ManagerTaskInteraction caseId={ID} storeId={ID} />);
    await screen.findByText('상위 업무의 설정 3번째 판에서 이어받았습니다.');
    expect(screen.getByRole('link', { name: '상위 업무 보기' }).getAttribute('href')).toBe(`/cases/${parent}?from=manager`);
  });
  it('keeps personal defaults separate from current Task changes', async () => {
    const requests: string[] = [];
    let saved = false;
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      requests.push(url);
      if (init?.method === 'PATCH') saved = true;
      return Response.json({ interaction: saved ? { store_id: ID, mode: 'collaborative', version: 1,
        expires_at: item.expires_at } : null });
    }));
    render(<ManagerInteractionDefault storeId={ID} />);
    fireEvent.change(await screen.findByLabelText('진행 방식'), { target: { value: 'collaborative' } });
    fireEvent.click(screen.getByRole('button', { name: '새 업무의 기본값으로 저장' }));
    await screen.findByText('대화하며 진행으로 저장했습니다. 이후 새로 맡기는 업무에 적용합니다. 기존 업무는 유지됩니다.');
    expect(requests.every((url) => url.startsWith('/api/manager/interaction-default'))).toBe(true);
  });
  it('reads the current choice after a command receipt so a replay cannot replace a newer choice', async () => {
    let written = false;
    vi.stubGlobal('fetch', vi.fn(async (_url: string, init?: RequestInit) => {
      if (init?.method === 'PATCH') {
        written = true;
        return Response.json({ interaction: { ...item, mode: 'collaborative', version: 2 } });
      }
      return Response.json({ interaction: { ...item, version: written ? 3 : 1 } });
    }));
    render(<ManagerTaskInteraction caseId={ID} storeId={ID} />);
    fireEvent.change(await screen.findByLabelText('진행 방식'), { target: { value: 'collaborative' } });
    fireEvent.click(screen.getByRole('button', { name: '이 업무에 적용' }));
    await waitFor(() => expect((screen.getByLabelText('진행 방식') as HTMLSelectElement).value).toBe('autonomous'));
    expect(screen.getByRole('status').textContent).toContain('현재 방식은 알아서 진행');
  });
  it('reconciles an unknown save with exactly the same key, mode and version', async () => {
    const bodies: string[] = [];
    const fetcher = vi.fn(async (_url: string, init?: RequestInit) => {
      if (!init?.method) return Response.json({ interaction: bodies.length > 1 ? { ...item, mode: 'collaborative', version: 2 } : item });
      bodies.push(String(init.body));
      if (bodies.length === 1) throw new Error('response lost');
      return Response.json({ interaction: { ...item, mode: 'collaborative', version: 2 } });
    });
    vi.stubGlobal('fetch', fetcher);
    render(<ManagerTaskInteraction caseId={ID} storeId={ID} />);
    const selector = await screen.findByLabelText('진행 방식');
    fireEvent.change(selector, { target: { value: 'collaborative' } });
    fireEvent.click(screen.getByRole('button', { name: '이 업무에 적용' }));
    await screen.findByText('저장 여부를 확인하지 못했습니다. 같은 요청으로 다시 확인해 주세요.');
    expect((selector as HTMLSelectElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: '같은 요청으로 저장 확인' }));
    await screen.findByText('대화하며 진행으로 저장했습니다. 이 업무의 다음 판단부터 적용합니다. 이후 새로 만드는 하위 업무도 이 방식으로 시작합니다.');
    expect(bodies).toHaveLength(2);
    expect(bodies[1]).toBe(bodies[0]);
  });
  it('shows an existing Task without inventing a historical choice', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Response.json({ interaction: null })));
    render(<ManagerTaskInteraction caseId={ID} storeId={ID} />);
    await screen.findByText('아직 선택한 방식이 없습니다. 기존 진행은 유지됩니다.');
    await waitFor(() => expect((screen.getByLabelText('진행 방식') as HTMLSelectElement).value).toBe(''));
    expect((screen.getByRole('button', { name: '이 업무에 적용' }) as HTMLButtonElement).disabled).toBe(true);
  });
});
