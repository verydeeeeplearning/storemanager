/**
 * 공고 요건 확인 화면 (PLAN_71 P71-F030 후보 3).
 *
 * 🔒 stub 은 **실제 백엔드가 주는 모양**을 준다. 이 쓰기의 응답은 `GrantOpportunityFeatureEnvelopeDTO`
 *    라서 결과가 `{data}` 에 있다. `{item}` 으로 적으면 테스트는 초록이 되고 제품은 성공을 실패로
 *    읽는다(준비실에서 이미 겪은 모양).
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { GrantRequirementConfirm } from './GrantRequirementConfirm';
import type { RequirementConfirmContext } from '@/lib/grant-requirement-confirmation';

const refresh = vi.fn();

vi.mock('next/navigation', () => ({ useRouter: () => ({ push: vi.fn(), refresh }) }));

afterEach(() => {
  vi.unstubAllGlobals();
  refresh.mockClear();
});

const STORE = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';

const CONTEXT: RequirementConfirmContext = {
  opportunityId: '2f7f0b3c-0f2f-4a3a-8c6f-1a2b3c4d5e6f',
  sourceVersion: 'a'.repeat(64),
  revision: 1,
  canConfirm: true,
  current: null,
};

type Call = { url: string; body: Record<string, unknown> };

function stubFetch(status = 201, body: unknown = { data: { opportunity_id: CONTEXT.opportunityId } }) {
  const calls: Call[] = [];
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    calls.push({ url, body: JSON.parse(String(init.body)) as Record<string, unknown> });
    return { ok: status < 400, status, json: async () => body } as Response;
  });
  return calls;
}

function recordButton() {
  return screen.getByRole('button', { name: '요건 확인 기록' }) as HTMLButtonElement;
}

function choose(label: RegExp) {
  fireEvent.click(screen.getByRole('radio', { name: label }));
}

describe('열리는 조건', () => {
  it('🔒 봉투가 열어 주지 않았으면 버튼을 만들지 않는다 - 눌러 봐야 거부다', () => {
    const { container } = render(
      <GrantRequirementConfirm storeId={STORE} context={{ ...CONTEXT, canConfirm: false }} />,
    );
    expect(container.textContent).toBe('');
    render(<GrantRequirementConfirm storeId={STORE} context={null} />);
  });

  it('🔒 결과를 미리 고르지 않는다 - 읽지 않고 누른 기록이 확인이 되지 않게 한다', () => {
    render(<GrantRequirementConfirm storeId={STORE} context={CONTEXT} />);
    for (const radio of screen.getAllByRole('radio') as HTMLInputElement[]) {
      expect(radio.checked).toBe(false);
    }
    expect(recordButton().disabled).toBe(true);
  });

  it('세 결과를 사람 말로 보여 주고, 자격 확정이 아니라고 말한다', () => {
    render(<GrantRequirementConfirm storeId={STORE} context={CONTEXT} />);
    expect(screen.getAllByRole('radio')).toHaveLength(3);
    expect(screen.getByRole('radio', { name: /충족 - / })).toBeTruthy();
    expect(screen.getByRole('radio', { name: /충족하지 못함/ })).toBeTruthy();
    expect(screen.getByRole('radio', { name: /해당 없음/ })).toBeTruthy();
    expect(screen.getByText(/지원 자격이 확정됐다는 뜻이 아닙니다/)).toBeTruthy();
  });

  it('공고가 개정되어 이전 확인이 쓰이지 않으면 그 사실을 말한다', () => {
    render(
      <GrantRequirementConfirm
        storeId={STORE}
        context={{
          ...CONTEXT,
          revision: 2,
          current: { outcome: 'met', applies: false, revision: 1, confirmedAt: null, coveredAxes: [] },
        }}
      />,
    );
    expect(screen.getByText(/공고가 개정되어 이전 확인은 쓰이지 않습니다/)).toBeTruthy();
  });
});

describe('기록한다', () => {
  it('🔴 `{data}` 봉투를 성공으로 읽고 화면을 다시 읽는다', async () => {
    const calls = stubFetch();
    render(<GrantRequirementConfirm storeId={STORE} context={CONTEXT} />);
    choose(/해당 없음/);
    fireEvent.click(recordButton());

    await waitFor(() => expect(refresh).toHaveBeenCalled());
    expect(calls).toHaveLength(1);
    expect(calls[0].url).toBe(`/api/grants/${CONTEXT.opportunityId}/requirement-confirmations`);
    expect(calls[0].body).toMatchObject({
      store_id: STORE,
      expected_source_version: CONTEXT.sourceVersion,
      outcome: 'not_applicable',
    });
    expect(String(calls[0].body.idempotency_key)).toMatch(/^grant-confirm-/);
    // 서버가 판단하는 값(역할, 개정 번호)은 본문에 없다.
    expect(Object.keys(calls[0].body).sort()).toEqual(
      ['expected_source_version', 'idempotency_key', 'outcome', 'store_id'],
    );
    expect(screen.getByRole('status').textContent).toBe('요건 확인을 기록했습니다.');
  });

  it('🔒 `{item}` 봉투는 성공이 아니다 - 모양이 틀린 응답을 기록됐다고 말하지 않는다', async () => {
    stubFetch(201, { item: { id: 'x' } });
    render(<GrantRequirementConfirm storeId={STORE} context={CONTEXT} />);
    choose(/충족 - /);
    fireEvent.click(recordButton());

    await waitFor(() => expect(screen.getByRole('status')).toBeTruthy());
    expect(refresh).not.toHaveBeenCalled();
  });

  it('🔒 같은 선택을 다시 보낼 때는 같은 멱등 키를, 선택이 바뀌면 다른 키를 쓴다', async () => {
    const calls = stubFetch(500, {});
    render(<GrantRequirementConfirm storeId={STORE} context={CONTEXT} />);
    choose(/충족 - /);
    fireEvent.click(recordButton());
    await waitFor(() => expect(calls).toHaveLength(1));
    await waitFor(() => expect(recordButton().disabled).toBe(false));
    fireEvent.click(recordButton());
    await waitFor(() => expect(calls).toHaveLength(2));
    expect(calls[1].body.idempotency_key).toBe(calls[0].body.idempotency_key);

    choose(/충족하지 못함/);
    await waitFor(() => expect(recordButton().disabled).toBe(false));
    fireEvent.click(recordButton());
    await waitFor(() => expect(calls).toHaveLength(3));
    expect(calls[2].body.idempotency_key).not.toBe(calls[0].body.idempotency_key);
  });
});

describe('실패는 실패라고 말한다', () => {
  it('🔴 409 는 공고가 그 사이 개정됐다는 뜻이다 - 새로 고쳐 원문을 다시 읽으라고 한다', async () => {
    stubFetch(409, { detail: 'grant_dossier_conflict' });
    render(<GrantRequirementConfirm storeId={STORE} context={CONTEXT} />);
    choose(/충족 - /);
    fireEvent.click(recordButton());

    await waitFor(() => expect(screen.getByRole('status')).toBeTruthy());
    const said = screen.getByRole('status').textContent ?? '';
    expect(said).toMatch(/공고가 바뀌었습니다/);
    expect(said).toMatch(/새로 고쳐/);
    expect(said).not.toMatch(/잠시 후/);
    expect(refresh).not.toHaveBeenCalled();
  });

  it('🔒 권한이 없으면 "잠시 후" 를 붙이지 않는다 - 기다려서 풀리지 않는다', async () => {
    stubFetch(403, { detail: 'forbidden' });
    render(<GrantRequirementConfirm storeId={STORE} context={CONTEXT} />);
    choose(/충족 - /);
    fireEvent.click(recordButton());

    await waitFor(() => expect(screen.getByRole('status')).toBeTruthy());
    expect(screen.getByRole('status').textContent).toMatch(/권한이 없습니다/);
    expect(screen.getByRole('status').textContent).not.toMatch(/잠시 후/);
  });

  it('기능이 안 열렸으면 기다려도 열리지 않는다고 말한다', async () => {
    stubFetch(503, { featureFlag: 'F06_DOSSIER_ROOM' });
    render(<GrantRequirementConfirm storeId={STORE} context={CONTEXT} />);
    choose(/충족 - /);
    fireEvent.click(recordButton());

    await waitFor(() => expect(screen.getByRole('status')).toBeTruthy());
    expect(screen.getByRole('status').textContent).toMatch(/아직 열리지 않았습니다/);
  });
});
