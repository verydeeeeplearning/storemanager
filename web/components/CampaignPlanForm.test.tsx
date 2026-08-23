/**
 * 발송안 **생산자** (PLAN_54 C7 Phase 7 · x4 하네스).
 *
 * 🔴 지키는 사실 둘: **사슬 세 칸이 순서대로 나간다**(세그먼트 → 캠페인 초안 →
 *    발송안), 그리고 **추천이 아니면 문을 열지 않는다.** 백엔드가
 *    `only a recommend_campaign opportunity can create a plan` 로 막으므로,
 *    버튼을 두면 눌러 봐야 422 이고 그 422 는 "입력을 확인하세요" 로만 보인다.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { CampaignPlanForm } from './CampaignPlanForm';

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: () => {} }) }));

afterEach(() => {
  vi.unstubAllGlobals();
});

const STORE = '22222222-2222-4222-8222-222222222222';
const MENUS = [
  { id: 'coffee', name: '아메리카노' },
  { id: 'latte', name: '카페라떼' },
];

type Call = { url: string; body: unknown };

function stubFetch(overrides: Record<string, { status: number; body?: unknown }> = {}) {
  const calls: Call[] = [];
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    calls.push({ url, body: JSON.parse(String(init.body)) });
    const key = Object.keys(overrides).find((item) => url.includes(item));
    // 🔴 **발송안만 봉투가 다르다.** `/plans` 는 `CampaignPlanDTO` 를 통째로 돌려준다
    //    (`item` 이 없다). 예전 대역이 전부 `{item}` 을 주는 바람에, 제품 쪽에 있던
    //    `|| response.status === 201` 우회가 왜 필요한지 이 파일에서는 보이지 않았다.
    const fallback = url.includes('/plans')
      ? { status: 201, body: { planId: `plan-${calls.length}`, state: 'draft' } }
      : { status: 201, body: { item: { id: `id-${calls.length}` } } };
    const response = key ? overrides[key] : fallback;
    return {
      ok: response.status < 400,
      status: response.status,
      json: async () => response.body ?? {},
    } as Response;
  });
  return calls;
}

function fill() {
  fireEvent.click(screen.getByRole('button', { name: '발송안 만들기' }));
  fireEvent.change(screen.getByLabelText('혜택 시작'), {
    target: { value: '2026-08-24T08:00' },
  });
  fireEvent.change(screen.getByLabelText('혜택 종료'), {
    target: { value: '2026-08-25T08:00' },
  });
  fireEvent.change(screen.getByLabelText('보내는 시각'), {
    target: { value: '2026-08-24T14:00' },
  });
  fireEvent.change(screen.getByLabelText('예상 비용 (원)'), { target: { value: '10000' } });
  fireEvent.change(screen.getByLabelText('문자 내용'), {
    target: { value: '오늘 10% 혜택을 확인하세요.' },
  });
  const menus = screen.getByLabelText('어떤 메뉴에') as HTMLSelectElement;
  const option = [...menus.options].find((item) => item.value === 'coffee');
  if (option) option.selected = true;
  fireEvent.change(menus);
}

describe('CampaignPlanForm — 문이 열리는 조건', () => {
  it('🔴 추천이 아니면 폼 자체가 없다', () => {
    render(
      <CampaignPlanForm storeId={STORE} opportunityId="opp-1" recommended={false} menus={MENUS} />,
    );
    expect(screen.queryByRole('button', { name: '발송안 만들기' })).toBeNull();
    expect(screen.getByText(/지금은 발송안을 만들 수 없습니다/)).toBeTruthy();
  });

  it('🔒 기회 id 를 못 읽었어도 열지 않는다', () => {
    render(<CampaignPlanForm storeId={STORE} opportunityId={null} recommended menus={MENUS} />);
    expect(screen.queryByRole('button', { name: '발송안 만들기' })).toBeNull();
  });

  it('🔴 아무에게도 보내지 않는다는 사실을 먼저 말한다', () => {
    render(<CampaignPlanForm storeId={STORE} opportunityId="opp-1" recommended menus={MENUS} />);
    expect(screen.getByText(/아무에게도 보내지 않습니다/)).toBeTruthy();
  });

  it('🔒 메뉴를 못 읽으면 그 이유를 말한다 — 빈 드롭다운은 고장으로 읽힌다', () => {
    render(<CampaignPlanForm storeId={STORE} opportunityId="opp-1" recommended menus={[]} />);
    fireEvent.click(screen.getByRole('button', { name: '발송안 만들기' }));
    expect(screen.getByText(/마진 화면에서 메뉴와 원가를 먼저/)).toBeTruthy();
  });
});

describe('CampaignPlanForm — 보내기 전에 막는다', () => {
  it('🔴 서버가 여섯 조건을 422 하나로 답하기 전에 무엇이 틀렸는지 보여 준다', () => {
    render(<CampaignPlanForm storeId={STORE} opportunityId="opp-1" recommended menus={MENUS} />);
    fireEvent.click(screen.getByRole('button', { name: '발송안 만들기' }));
    fireEvent.change(screen.getByLabelText('문자 내용'), {
      target: { value: '오늘 10% 할인, 회원은 20% 더!' },
    });
    expect(screen.getByText(/혜택과 다른 숫자가 있습니다/)).toBeTruthy();
    // 🔒 문제가 남아 있으면 보낼 수 없다.
    expect(
      screen.getAllByRole('button', { name: /발송안 만들기/ }).at(-1)?.hasAttribute('disabled'),
    ).toBe(true);
  });

  it('🔴 밤 시각을 고르면 미리 막는다', () => {
    render(<CampaignPlanForm storeId={STORE} opportunityId="opp-1" recommended menus={MENUS} />);
    fill();
    fireEvent.change(screen.getByLabelText('보내는 시각'), {
      target: { value: '2026-08-24T22:00' },
    });
    expect(screen.getByText(/밤에는 보낼 수 없습니다/)).toBeTruthy();
  });
});

describe('CampaignPlanForm — 사슬 세 칸', () => {
  it('🔴 세그먼트 → 캠페인 초안 → 발송안 순서로 나간다', async () => {
    const calls = stubFetch();
    render(<CampaignPlanForm storeId={STORE} opportunityId="opp-1" recommended menus={MENUS} />);
    fill();
    fireEvent.click(screen.getAllByRole('button', { name: /발송안 만들기/ }).at(-1)!);

    await waitFor(() => expect(calls).toHaveLength(3));
    expect(calls[0].url).toBe('/api/growth/customer-segments');
    expect(calls[1].url).toBe('/api/growth/campaigns');
    expect(calls[2].url).toBe('/api/growth/campaign-opportunities/opp-1/plans');

    // 🔒 캠페인 초안이 세그먼트를 가리키고, 발송안이 그 초안을 가리킨다.
    expect((calls[1].body as Record<string, unknown>).segmentId).toBe('id-1');
    expect((calls[2].body as Record<string, unknown>).campaign_id).toBe('id-2');
    // 🔒 초안의 templateId 와 발송안의 template_version 이 같아야 한다(다르면 422).
    expect((calls[2].body as Record<string, unknown>).template_version).toBe(
      (calls[1].body as Record<string, unknown>).templateId,
    );
  });

  it('🔴 앞 칸이 실패하면 멈춘다 — 가리킬 것 없는 참조로 다음 칸을 만들지 않는다', async () => {
    const calls = stubFetch({ 'customer-segments': { status: 403 } });
    render(<CampaignPlanForm storeId={STORE} opportunityId="opp-1" recommended menus={MENUS} />);
    fill();
    fireEvent.click(screen.getAllByRole('button', { name: /발송안 만들기/ }).at(-1)!);

    await waitFor(() => expect(screen.getByRole('status')).toBeTruthy());
    expect(calls).toHaveLength(1);
    expect(calls.some((call) => call.url.includes('/plans'))).toBe(false);
  });

  it('🔴 만들었다고 해서 보냈다고 말하지 않는다', async () => {
    stubFetch();
    render(<CampaignPlanForm storeId={STORE} opportunityId="opp-1" recommended menus={MENUS} />);
    fill();
    fireEvent.click(screen.getAllByRole('button', { name: /발송안 만들기/ }).at(-1)!);

    await waitFor(() => expect(screen.getByRole('status').textContent).toContain('발송안을 만들었습니다'));
    expect(screen.getByRole('status').textContent).toContain('아직 아무에게도 나가지 않았습니다');
  });
});
