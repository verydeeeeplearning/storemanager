import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ConsentTermsForm } from './ConsentTermsForm';
import { consentCommand, E2E_CONSENT_TERMS } from '@/lib/consent-contract';

const replace = vi.fn();
vi.mock('next/navigation', () => ({ useRouter: () => ({ replace, refresh: vi.fn() }) }));
afterEach(() => { vi.unstubAllGlobals(); replace.mockReset(); });

describe('actual consent form', () => {
  it('blocks submission when no approved document is available', async () => {
    const fetcher = vi.fn(async () => new Response('{"items":[]}'));
    vi.stubGlobal('fetch', fetcher);
    render(<ConsentTermsForm />);
    await screen.findByText(/약관 문안이 아직 준비되지 않았습니다/);
    expect((screen.getByRole('button', { name: '동의하고 시작하기' }) as HTMLButtonElement).disabled).toBe(true);
    expect(fetcher.mock.calls.length).toBe(2);
  });
  it('displays the approved references and replays the same commands after an uncertain response', async () => {
    const posts: unknown[] = [];
    let fail = true;
    vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
      if (url.includes('view=terms')) return new Response(JSON.stringify({ items: E2E_CONSENT_TERMS }));
      if (url.includes('view=mine')) return new Response('{"items":[]}');
      posts.push(JSON.parse(String(init?.body)));
      if (fail) { fail = false; throw new Error('response lost'); }
      return new Response('{"status":"created"}', { status: 201 });
    });
    render(<ConsentTermsForm />);
    await screen.findAllByRole('link', { name: /승인된 문안 읽기/ });
    fireEvent.click(screen.getByRole('checkbox', { name: /전체 동의/ }));
    fireEvent.click(screen.getByRole('button', { name: '동의하고 시작하기' }));
    expect((await screen.findByRole('alert')).textContent).toMatch(/동의를 저장하지 못했습니다/);
    fireEvent.click(screen.getByRole('button', { name: '동의하고 시작하기' }));
    await waitFor(() => expect(replace).toHaveBeenCalledWith('/'));
    expect(posts).toHaveLength(5);
    expect(posts[0]).toEqual(posts[1]);
    expect(posts.every((item) => consentCommand(item) !== null)).toBe(true);
  });
});

function stubCatalog(post: () => Response = () => new Response('{"status":"created"}', { status: 201 })) {
  vi.stubGlobal('fetch', async (url: string) => {
    if (url.includes('view=terms')) return new Response(JSON.stringify({ items: E2E_CONSENT_TERMS }));
    if (url.includes('view=mine')) return new Response('{"items":[]}');
    return post();
  });
}

describe('동의 화면의 표시와 안내', () => {
  it('문안 확인 대기 상태에 내부 버전 문자열을 보이지 않는다', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{"items":[]}')));
    render(<ConsentTermsForm />);
    const badge = await screen.findByText(/약관 문안이 아직 준비되지 않았습니다/);
    expect(badge.textContent).not.toMatch(/draft-/);
    expect(badge.textContent).toMatch(/새로고침/);
  });

  it('문안 링크는 항목마다 이름이 다르고 체크박스 이름에 섞이지 않는다', async () => {
    stubCatalog();
    render(<ConsentTermsForm />);
    const links = await screen.findAllByRole('link', { name: /승인된 문안 읽기/ });
    const names = links.map((link) => link.textContent ?? '');
    expect(links).toHaveLength(4);
    expect(new Set(names).size).toBe(4);
    expect(names[0]).toMatch(/서비스 이용약관/);
    expect(names[0]).toMatch(/새 창/);
    for (const box of screen.getAllByRole('checkbox')) {
      expect(box.closest('label')?.textContent ?? '').not.toMatch(/문안 읽기/);
    }
  });

  it('남은 필수 항목 안내는 바뀔 때 읽히고, 동의 버튼의 설명으로 연결된다', async () => {
    stubCatalog();
    render(<ConsentTermsForm />);
    await screen.findAllByRole('link', { name: /승인된 문안 읽기/ });
    const hint = screen.getByText(/남은 필수 항목/);
    expect(hint.getAttribute('aria-live')).toBe('polite');
    const submit = screen.getByRole('button', { name: '동의하고 시작하기' });
    expect(hint.id).not.toBe('');
    expect(submit.getAttribute('aria-describedby')).toBe(hint.id);
    expect(submit.classList.contains('primary')).toBe(true);
    expect(screen.getByRole('button', { name: '동의하지 않고 나가기' }).classList.contains('primary')).toBe(false);
  });

  it('409 응답이면 선택을 초기화하고 문안이 바뀌었다고 알린다', async () => {
    stubCatalog(() => new Response('{"detail":"conflict"}', { status: 409 }));
    render(<ConsentTermsForm />);
    await screen.findAllByRole('link', { name: /승인된 문안 읽기/ });
    fireEvent.click(screen.getByRole('checkbox', { name: /전체 동의/ }));
    fireEvent.click(screen.getByRole('button', { name: '동의하고 시작하기' }));
    expect((await screen.findByRole('alert')).textContent).toBe(
      '동의를 저장하지 못해 선택을 초기화했습니다. 약관 문안이 바뀌었을 수 있으니 문안을 확인하고 다시 동의해 주세요.',
    );
    for (const box of screen.getAllByRole('checkbox')) expect((box as HTMLInputElement).checked).toBe(false);
  });
});
