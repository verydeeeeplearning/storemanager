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
    await screen.findByText(/승인된 문안 확인 대기/);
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
    await screen.findByText(/동의를 저장하지 못했습니다/);
    fireEvent.click(screen.getByRole('button', { name: '동의하고 시작하기' }));
    await waitFor(() => expect(replace).toHaveBeenCalledWith('/'));
    expect(posts).toHaveLength(5);
    expect(posts[0]).toEqual(posts[1]);
    expect(posts.every((item) => consentCommand(item) !== null)).toBe(true);
  });
});
