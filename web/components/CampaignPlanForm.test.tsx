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

/**
 * 단위가 섞인 재고의 점주 확인 (P71-F040b).
 *
 * 🔴 확인이 없으면 백엔드가 422 와 이유 코드를 준다. 화면은 그 코드를 보고 확인 버튼을
 *    보여 주어야 한다 — 코드를 못 읽으면 점주는 *"입력을 확인해 주세요"* 한 줄만 보고
 *    고칠 수 없는 입력을 계속 고친다.
 */
const MIXED = { fingerprint: 'c'.repeat(64), totalsByUnit: { kg: 100, ea: 500 } };
const ACK_REQUIRED = {
  status: 422,
  body: { code: 'manager_upstream_422', detail: 'inventory_unit_acknowledgement_required' },
};

type Reply = { status: number; body?: unknown };

/** 주소별로 응답을 순서대로 돌려준다. 마지막 응답은 반복한다. */
function stubSequence(replies: Record<string, Reply[]>) {
  const calls: Call[] = [];
  const used: Record<string, number> = {};
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    calls.push({ url, body: JSON.parse(String(init.body)) });
    const key = Object.keys(replies).find((item) => url.includes(item));
    const list = key ? replies[key] : [{ status: 201, body: { item: { id: `id-${calls.length}` } } }];
    const index = Math.min(key ? (used[key] = (used[key] ?? -1) + 1) : 0, list.length - 1);
    const response = list[index];
    return {
      ok: response.status < 400,
      status: response.status,
      json: async () => response.body ?? {},
    } as Response;
  });
  return calls;
}

function submitPlan() {
  fireEvent.click(screen.getAllByRole('button', { name: /발송안 만들기/ }).at(-1)!);
}

function renderMixed() {
  return render(
    <CampaignPlanForm
      storeId={STORE}
      opportunityId="opp-1"
      recommended
      menus={MENUS}
      mixedUnits={MIXED}
    />,
  );
}

describe('CampaignPlanForm — 단위가 섞인 재고', () => {
  it('🔴 확인이 필요하다는 코드를 받으면 일반 오류 대신 확인 버튼을 보여 준다', async () => {
    stubSequence({ '/plans': [ACK_REQUIRED] });
    renderMixed();
    fill();
    submitPlan();

    const confirm = await screen.findByRole('button', { name: '확인하고 발송안 만들기' });
    expect(confirm).toBeTruthy();
    // 점주가 무엇을 확인하는지 단위별 수량과 함께 말한다.
    expect(screen.getByText(/단위가 섞여 재고 비교가 정확하지 않을 수 있습니다/)).toBeTruthy();
    expect(screen.getByText(/ea 500 · kg 100/)).toBeTruthy();
    expect(screen.queryByText('입력한 내용을 다시 확인해 주세요.')).toBeNull();
  });

  it('🔴 확인하면 구성 지문을 보내고 같은 초안으로 발송안을 다시 만든다', async () => {
    const calls = stubSequence({
      '/plans': [
        ACK_REQUIRED,
        { status: 201, body: { id: 'plan-1', inventory_reference_only: true } },
      ],
      'inventory-unit-acknowledgements': [{ status: 201, body: { id: 'ack-1' } }],
    });
    renderMixed();
    fill();
    submitPlan();
    fireEvent.click(await screen.findByRole('button', { name: '확인하고 발송안 만들기' }));

    await waitFor(() => expect(calls).toHaveLength(5));
    expect(calls.map((call) => call.url)).toEqual([
      '/api/growth/customer-segments',
      '/api/growth/campaigns',
      '/api/growth/campaign-opportunities/opp-1/plans',
      '/api/growth/campaign-opportunities/opp-1/inventory-unit-acknowledgements',
      '/api/growth/campaign-opportunities/opp-1/plans',
    ]);
    expect(calls[3].body).toEqual({
      unit_fingerprint: MIXED.fingerprint,
      statement: 'mixed_unit_inventory_reference_only',
    });
    // 🔒 세그먼트와 초안을 다시 만들지 않고 처음 만든 초안을 가리킨다.
    expect((calls[4].body as Record<string, unknown>).campaign_id).toBe('id-2');
    await waitFor(() =>
      expect(screen.getByRole('status').textContent).toContain('재고 비교는 참고용'),
    );
    expect(screen.getByRole('status').textContent).toContain('아직 아무에게도 나가지 않았습니다');
  });

  it('🔴 확인 권한이 없으면 점주 또는 본사 관리자만 할 수 있다고 말하고 다시 만들지 않는다', async () => {
    const calls = stubSequence({
      '/plans': [ACK_REQUIRED],
      'inventory-unit-acknowledgements': [{ status: 403 }],
    });
    renderMixed();
    fill();
    submitPlan();
    fireEvent.click(await screen.findByRole('button', { name: '확인하고 발송안 만들기' }));

    await waitFor(() => expect(screen.getByRole('status').textContent).toContain('점주'));
    expect(screen.getByRole('status').textContent).toContain('본사 관리자');
    expect(calls.filter((call) => call.url.endsWith('/plans'))).toHaveLength(1);
  });

  it('🔒 구성이 바뀌었다는 코드는 확인 버튼이 아니라 다시 조회하라는 안내로 이어진다', async () => {
    stubSequence({
      '/plans': [
        {
          status: 409,
          body: { code: 'manager_upstream_409', detail: 'inventory_unit_composition_changed' },
        },
      ],
    });
    renderMixed();
    fill();
    submitPlan();

    await waitFor(() =>
      expect(screen.getByRole('status').textContent).toContain('재고 단위 구성이 바뀌었습니다'),
    );
    expect(screen.queryByRole('button', { name: '확인하고 발송안 만들기' })).toBeNull();
  });

  it('🔒 이유 코드가 없는 422 는 확인 버튼을 만들지 않고 기존 안내를 유지한다', async () => {
    stubSequence({ '/plans': [{ status: 422, body: { code: 'manager_upstream_422' } }] });
    renderMixed();
    fill();
    submitPlan();

    await waitFor(() =>
      expect(screen.getByRole('status').textContent).toBe('입력한 내용을 다시 확인해 주세요.'),
    );
    expect(screen.queryByRole('button', { name: '확인하고 발송안 만들기' })).toBeNull();
  });

  it('🔒 확인할 구성을 모르면(옛 기회) 확인 버튼 대신 기회를 다시 조회하라고 말한다', async () => {
    stubSequence({ '/plans': [ACK_REQUIRED] });
    render(<CampaignPlanForm storeId={STORE} opportunityId="opp-1" recommended menus={MENUS} />);
    fill();
    submitPlan();

    await waitFor(() =>
      expect(screen.getByRole('status').textContent).toContain('화면을 새로 고쳐'),
    );
    expect(screen.queryByRole('button', { name: '확인하고 발송안 만들기' })).toBeNull();
  });

  it('🔒 참고용이 아닌 계획 성공 문장에는 참고용 표시를 붙이지 않는다', async () => {
    stubSequence({
      '/plans': [{ status: 201, body: { id: 'plan-1', inventory_reference_only: false } }],
    });
    render(<CampaignPlanForm storeId={STORE} opportunityId="opp-1" recommended menus={MENUS} />);
    fill();
    submitPlan();

    await waitFor(() =>
      expect(screen.getByRole('status').textContent).toContain('발송안을 만들었습니다'),
    );
    expect(screen.getByRole('status').textContent).not.toContain('참고용');
  });
});
