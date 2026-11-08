import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { SupportInquiry } from './SupportInquiry';

const A = '00000000-0000-4000-8000-000000000001';
const B = '00000000-0000-4000-8000-000000000002';
const thread = {
  id: '00000000-0000-4000-8000-000000000011', case_number: 'SUP-ABCDEF123456',
  subject: '직원 문의', actor_id: 'staff-a', from_role: 'staff',
  to_role: 'store_manager', status: 'received', version: 1,
  messages: [{ id: 'm1', actor_id: 'staff-a', actor_role: 'staff', body: '매장 A 기록' }],
};

beforeEach(() => sessionStorage.clear());
afterEach(() => vi.unstubAllGlobals());

describe('support recipient and store boundaries', () => {
  it('locks the submitted body until the original request has a confirmed receipt', async () => {
    let finish!: (value: Response) => void;
    const posts: Array<Record<string, unknown>> = [];
    vi.stubGlobal('fetch', vi.fn(async (_url: string, init?: RequestInit) => {
      if (init?.method === 'POST') {
        posts.push(JSON.parse(String(init.body)));
        if (posts.length === 1) return new Promise<Response>((resolve) => { finish = resolve; });
        return new Response(JSON.stringify({ item: thread }), { status: 201 });
      }
      return new Response(JSON.stringify({ items: [] }));
    }));
    const view = render(<SupportInquiry role="staff" actorId="staff-a" storeId={A} />);
    await screen.findByText('아직 보낸 문의가 없습니다.');
    fireEvent.change(screen.getByLabelText('제목'), { target: { value: '지원 요청' } });
    fireEvent.change(screen.getByLabelText('문의 내용'), { target: { value: '제출한 원본문' } });
    fireEvent.click(screen.getByRole('button', { name: '문의 보내기' }));
    await waitFor(() => expect((screen.getByLabelText('문의 내용') as HTMLTextAreaElement).disabled).toBe(true));
    finish(new Response('{}', { status: 201 }));
    await screen.findByText(/접수 결과를 확인하지 못했습니다/);
    expect((screen.getByLabelText('제목') as HTMLInputElement).disabled).toBe(true);
    view.unmount();
    sessionStorage.setItem(`draft:support:staff-a:staff:${A}:message`, '다른 초안');
    render(<SupportInquiry role="staff" actorId="staff-a" storeId={A} />);
    await waitFor(() => expect((screen.getByLabelText('문의 내용') as HTMLTextAreaElement).value).toBe('제출한 원본문'));
    fireEvent.click(screen.getByRole('button', { name: '원래 문의 접수 결과 확인' }));
    await screen.findByText(/문의를 접수했습니다/);
    expect(posts[1]).toEqual(posts[0]);
    expect((screen.getByLabelText('문의 내용') as HTMLTextAreaElement).disabled).toBe(false);
    expect((screen.getByLabelText('문의 내용') as HTMLTextAreaElement).value).toBe('');
    fireEvent.change(screen.getByLabelText('제목'), { target: { value: '지원 요청' } });
    fireEvent.change(screen.getByLabelText('문의 내용'), { target: { value: '제출한 원본문' } });
    fireEvent.click(screen.getByRole('button', { name: '문의 보내기' }));
    await waitFor(() => expect(posts).toHaveLength(3));
    expect(posts[2].idempotencyKey).not.toBe(posts[0].idempotencyKey);
  });
  it('does not promise an HQ reply from an unconfigured platform recipient', async () => {
    vi.stubGlobal('fetch', vi.fn(async (_url: string, init?: RequestInit) => new Response(
      JSON.stringify(init?.method === 'POST'
        ? { item: { ...thread, actor_id: 'hq-a', to_role: 'platform' } }
        : { items: [] }), { status: init?.method === 'POST' ? 201 : 200 },
    )));
    render(<SupportInquiry role="hq_admin" actorId="hq-a" storeId={A} />);
    await screen.findByText('아직 보낸 문의가 없습니다.');
    expect(screen.queryByText(/본사 관리자.*에게 전달/)).toBeNull();
    expect(screen.getByText(/플랫폼 지원 담당자가 아직 연결되지 않았습니다/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText('제목'), { target: { value: '지원 요청' } });
    fireEvent.change(screen.getByLabelText('문의 내용'), { target: { value: '접수 상태를 확인해 주세요.' } });
    fireEvent.click(screen.getByRole('button', { name: '문의 보내기' }));
    await screen.findByText(/문의는 저장됐지만/);
    expect(screen.queryByText(/답변은 이 화면에서 확인할 수 있습니다/)).toBeNull();
  });

  it('does not offer owner self-assignment to an exact store-manager recipient', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) => new Response(JSON.stringify(
      url.includes('/SUP-') ? { item: thread } : { items: [thread] },
    ))));
    render(<SupportInquiry role="owner" actorId="owner-a" storeId={A} />);
    fireEvent.click(await screen.findByRole('button', { name: /SUP-ABCDEF123456/ }));
    await screen.findByText('매장 A 기록');
    expect(screen.queryByRole('button', { name: '내게 배정' })).toBeNull();
  });

  it('reuses the intake command after an uncertain response and page remount', async () => {
    const posts: Array<Record<string, unknown>> = [];
    vi.stubGlobal('fetch', vi.fn(async (_url: string, init?: RequestInit) => {
      if (init?.method === 'POST') {
        posts.push(JSON.parse(String(init.body)));
        if (posts.length === 1) throw new Error('response lost after commit');
        return new Response(JSON.stringify({ item: thread }), { status: 201 });
      }
      return new Response(JSON.stringify({ items: [] }));
    }));
    const first = render(<SupportInquiry role="staff" actorId="staff-a" storeId={A} />);
    await screen.findByText('아직 보낸 문의가 없습니다.');
    fireEvent.change(screen.getByLabelText('제목'), { target: { value: '지원 요청' } });
    fireEvent.change(screen.getByLabelText('문의 내용'), { target: { value: '같은 접수입니다.' } });
    fireEvent.click(screen.getByRole('button', { name: '문의 보내기' }));
    await screen.findByText(/접수 결과를 확인하지 못했습니다/);
    first.unmount();
    render(<SupportInquiry role="staff" actorId="staff-a" storeId={A} />);
    await screen.findByText('아직 보낸 문의가 없습니다.');
    fireEvent.click(screen.getByRole('button', { name: '원래 문의 접수 결과 확인' }));
    await screen.findByText(/문의를 접수했습니다/);
    expect(posts).toHaveLength(2);
    expect(posts[1]).toEqual(posts[0]);
  });

  it('retains draft and command when a success status has no verifiable receipt', async () => {
    const posts: Array<Record<string, unknown>> = [];
    vi.stubGlobal('fetch', vi.fn(async (_url: string, init?: RequestInit) => {
      if (init?.method === 'POST') {
        posts.push(JSON.parse(String(init.body)));
        return new Response(JSON.stringify(posts.length === 1 ? {} : { item: thread }), { status: 201 });
      }
      return new Response(JSON.stringify({ items: [] }));
    }));
    render(<SupportInquiry role="staff" actorId="staff-a" storeId={A} />);
    await screen.findByText('아직 보낸 문의가 없습니다.');
    fireEvent.change(screen.getByLabelText('제목'), { target: { value: '지원 요청' } });
    fireEvent.change(screen.getByLabelText('문의 내용'), { target: { value: '보존할 본문' } });
    fireEvent.click(screen.getByRole('button', { name: '문의 보내기' }));
    await screen.findByText(/접수 결과를 확인하지 못했습니다/);
    expect((screen.getByLabelText('문의 내용') as HTMLTextAreaElement).value).toBe('보존할 본문');
    fireEvent.click(screen.getByRole('button', { name: '원래 문의 접수 결과 확인' }));
    await screen.findByText(/문의를 접수했습니다/);
    expect(posts[1]).toEqual(posts[0]);
  });

  it('does not expose an auto-store draft before store scope is resolved', async () => {
    vi.stubGlobal('fetch', vi.fn(() => new Promise(() => {})));
    render(<SupportInquiry role="staff" actorId="staff-a" />);
    expect(screen.queryByLabelText('제목')).toBeNull();
    expect(screen.getByRole('status')).toBeTruthy();
  });

  it('mounts the employee editor only for the resolved store and never revives an auto draft', async () => {
    sessionStorage.setItem('draft:support:staff-a:staff:auto:subject', '매장 미정 때 적은 초안');
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      if (url === '/api/stores') return Response.json({ items: [{ id: A, name: '매장 A' }] });
      if (init?.method === 'POST') return Response.json({ item: thread }, { status: 201 });
      return Response.json({ items: [] });
    }));
    const first = render(<SupportInquiry role="staff" actorId="staff-a" />);
    await screen.findByText('아직 보낸 문의가 없습니다.');
    expect((screen.getByLabelText('제목') as HTMLInputElement).value).toBe('');
    fireEvent.change(screen.getByLabelText('제목'), { target: { value: '매장 A 문의' } });
    fireEvent.change(screen.getByLabelText('문의 내용'), { target: { value: '범위가 정해진 문의' } });
    fireEvent.click(screen.getByRole('button', { name: '문의 보내기' }));
    await screen.findByText(/문의를 접수했습니다/);
    first.unmount();
    render(<SupportInquiry role="staff" actorId="staff-a" />);
    await screen.findByText('아직 보낸 문의가 없습니다.');
    expect((screen.getByLabelText('제목') as HTMLInputElement).value).toBe('');
    expect((screen.getByLabelText('문의 내용') as HTMLTextAreaElement).value).toBe('');
  });

  it('does not silently select another store when the owner has no selected store', () => {
    const fetcher = vi.fn(async () => new Response(JSON.stringify({ items: [{ id: A }] })));
    vi.stubGlobal('fetch', fetcher);
    render(<SupportInquiry role="owner" actorId="owner-a" storeId={null} />);
    expect(fetcher).not.toHaveBeenCalled();
    expect(screen.queryByLabelText('제목')).toBeNull();
  });

  it('switches the request scope and clears old detail when selected store changes', async () => {
    const fetcher = vi.fn(async (url: string) => new Response(JSON.stringify(
      url.includes('/SUP-') ? { item: thread } : { items: url.includes(A) ? [thread] : [] },
    )));
    vi.stubGlobal('fetch', fetcher);
    const view = render(<SupportInquiry role="owner" actorId="owner-a" storeId={A} />);
    fireEvent.click(await screen.findByRole('button', { name: /SUP-ABCDEF123456/ }));
    await screen.findByText('매장 A 기록');
    fireEvent.change(screen.getByLabelText('제목'), { target: { value: 'A 초안' } });
    view.rerender(<SupportInquiry role="owner" actorId="owner-a" storeId={B} />);
    await waitFor(() => expect(fetcher.mock.calls.some(([url]) => url.includes(B))).toBe(true));
    expect(screen.queryByText('매장 A 기록')).toBeNull();
    expect((screen.getByLabelText('제목') as HTMLInputElement).value).toBe('');
    view.rerender(<SupportInquiry role="owner" actorId="owner-a" storeId={A} />);
    await waitFor(() => expect((screen.getByLabelText('제목') as HTMLInputElement).value).toBe('A 초안'));
  });

  it('lets only the sender reopen a closed case, with the reason as the message', async () => {
    const closed = { ...thread, status: 'closed', version: 5 };
    const posts: Array<{ url: string; body: Record<string, unknown> }> = [];
    const fetcher = vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === 'POST') {
        posts.push({ url, body: JSON.parse(String(init.body)) });
        return new Response(JSON.stringify({ item: { ...thread, status: 'reopened', version: 6 } }));
      }
      return new Response(JSON.stringify(
        url.includes('/SUP-') ? { item: closed } : { items: [closed] },
      ));
    });
    vi.stubGlobal('fetch', fetcher);
    render(<SupportInquiry role="staff" actorId="staff-a" storeId={A} />);
    fireEvent.click(await screen.findByRole('button', { name: /SUP-ABCDEF123456/ }));
    const button = await screen.findByRole('button', { name: '다시 열기' });
    expect((button as HTMLButtonElement).disabled).toBe(true);

    fireEvent.change(screen.getByLabelText('다시 여는 이유'), {
      target: { value: '아직 해결되지 않았습니다.' },
    });
    fireEvent.click(screen.getByRole('button', { name: '다시 열기' }));

    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0].url).toBe(`/api/inquiries/SUP-ABCDEF123456/reopen?storeId=${A}`);
    expect(posts[0].body).toMatchObject({ expectedVersion: 5, message: '아직 해결되지 않았습니다.' });
    expect(typeof posts[0].body.idempotencyKey).toBe('string');
  });

  it('does not offer reopening to someone who did not send the case', async () => {
    const closed = { ...thread, status: 'closed', version: 5 };
    vi.stubGlobal('fetch', vi.fn(async (url: string) => new Response(JSON.stringify(
      url.includes('/SUP-') ? { item: closed } : { items: [closed] },
    ))));
    render(<SupportInquiry role="owner" actorId="owner-a" storeId={A} />);
    fireEvent.click(await screen.findByRole('button', { name: /SUP-ABCDEF123456/ }));
    await screen.findByText(/현재 상태: 종결/);
    expect(screen.queryByRole('button', { name: '다시 열기' })).toBeNull();
  });
});
