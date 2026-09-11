/**
 * 고객 동의 기록 화면 — **99행을 통째로 쏟지 않는다** (PLAN_59 Phase 7 · 리뷰 A-01 P0).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-26)
 *
 * | | |
 * |---|---|
 * | 동의 행 | **99행** — 필터·검색·쪽 나눔 **0** |
 * | 셸 밖 조작 요소 | **1개**(전역 질문 버튼). 철회 버튼·토글·링크 **0** |
 * | 본문의 `철회` | 부제 한 줄에만 |
 *
 * 화면과 허브 카드는 *"수집 목적별 동의와 **철회**"* 를 약속했는데, 백엔드가
 * `subject_id == actor_id` 를 요구하므로 본사는 고객 99행 중 **하나도** 철회할 수 없다.
 * 화면이 스스로 선언한 흐름을 완료할 수 없었다(BRIEF §6 P0).
 *
 * 🔒 그래서 여기서 재는 것은 *"버튼이 있는가"* 가 아니라 **네 가지**다:
 *    ① 한 번에 20행만 그린다 ② 추릴 수 있다 ③ 몇 건 중 몇 건인지 말한다
 *    ④ 못 만지는 행에 **왜인지** 적는다.
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ConsentSurface } from './ConsentSurface';

const VIEWER = 'viewer-1';

function item(index: number, overrides: Record<string, unknown> = {}) {
  return {
    id: `consent-${index}`,
    subject_id: `customer-${index}`,
    purpose: index % 2 === 0 ? 'attendance_tracking' : 'photo_evidence',
    channel: 'web',
    version: 'v1',
    status: 'granted',
    recorded_at: '2026-08-25T00:00:00Z',
    ...overrides,
  };
}

/** 리뷰가 잰 것과 같은 규모로 세운다 — 20행짜리 픽스처는 쪽 나눔을 증명하지 못한다. */
const NINETY_NINE = Array.from({ length: 99 }, (_, index) => item(index));

it('shows objected as not consented and never offers revocation', async () => {
  stubApi([item(0, { subject_id: VIEWER, status: 'objected' })]);
  render(<ConsentSurface viewerId={VIEWER} />);
  const row = await screen.findByRole('listitem');
  expect(within(row).getByText('미동의')).toBeTruthy();
  expect(within(row).queryByRole('button', { name: '철회' })).toBeNull();
  expect(row.getAttribute('data-unlocked')).toBe('false');
  fireEvent.change(screen.getByLabelText('상태'), { target: { value: 'objected' } });
  expect(screen.getAllByRole('listitem')).toHaveLength(1);
});

function stubApi(items: unknown[]) {
  vi.stubGlobal('fetch', async () =>
    new Response(JSON.stringify({ items }), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    }));
}

afterEach(() => {
  vi.unstubAllGlobals();
});

it('reads self history and preserves grant, revoke and regrant as separate events', async () => {
  vi.stubGlobal('fetch', async (url: string) => new Response(JSON.stringify({ items:
    url.includes('view=history') ? ['granted', 'revoked', 'granted'].map((eventType, index) => ({
      eventId: `event-${index}`, purpose: 'service_terms', termsVersion: 'approved-v1',
      occurredAt: `2026-09-10T00:00:0${index}Z`, actorId: VIEWER, contentDigest: 'a'.repeat(64), eventType,
    })) : [item(1, { subject_id: VIEWER })],
  })));
  render(<ConsentSurface viewerId={VIEWER} />);
  fireEvent.click(await screen.findByRole('button', { name: '내 동의 변경 이력 보기' }));
  const history = await screen.findByRole('list', { name: '보관된 동의 사건' });
  expect(within(history).getAllByRole('listitem')).toHaveLength(3);
  expect(history.textContent).toContain('철회');
  expect(history.textContent).toContain('approved-v1');
});

describe('ConsentSurface — 추림과 쪽 나눔 (리뷰 A-01)', () => {
  it('🔴 99행을 한 번에 그리지 않는다', async () => {
    stubApi(NINETY_NINE);
    render(<ConsentSurface viewerId={VIEWER} />);
    await screen.findByRole('list');

    expect(screen.getAllByRole('listitem')).toHaveLength(20);
    // 🔒 감춘 것이 아니라 **나눈 것**임을 화면이 말해야 한다.
    expect(screen.getByRole('status').textContent).toContain('99건 중 99건');
    expect(screen.getByRole('button', { name: '다음' })).toBeTruthy();
  });

  it('쪽을 넘기면 다음 20행이 나온다', async () => {
    stubApi(NINETY_NINE);
    render(<ConsentSurface viewerId={VIEWER} />);
    await screen.findByRole('list');

    const first = screen.getAllByRole('listitem')[0].textContent;
    fireEvent.click(screen.getByRole('button', { name: '다음' }));

    await waitFor(() => {
      expect(screen.getAllByRole('listitem')[0].textContent).not.toBe(first);
    });
    expect(screen.getAllByRole('listitem')).toHaveLength(20);
  });

  it('목적으로 추리면 건수와 목록이 함께 줄어든다', async () => {
    stubApi(NINETY_NINE);
    render(<ConsentSurface viewerId={VIEWER} />);
    await screen.findByRole('list');

    fireEvent.change(screen.getByLabelText('목적'), { target: { value: 'photo_evidence' } });

    await waitFor(() => {
      // 99개 중 홀수 index 49개가 `photo_evidence` 다.
      expect(screen.getByRole('status').textContent).toContain('99건 중 49건');
    });
    expect(screen.getAllByRole('listitem')).toHaveLength(20);
  });

  it('🔒 선택지를 지어내지 않는다 — 자료에 없는 목적은 고를 수 없다', async () => {
    stubApi([item(0, { purpose: 'attendance_tracking' })]);
    render(<ConsentSurface viewerId={VIEWER} />);
    await screen.findByRole('list');

    const options = within(screen.getByLabelText('목적')).getAllByRole('option');
    expect(options.map((option) => option.textContent)).toEqual(['전체 목적', '근무시간 · 출퇴근']);
  });

  it('🔴 철회할 수 없는 행에는 **왜인지** 적는다', async () => {
    stubApi([
      item(0, { subject_id: 'someone-else' }),
      item(1, { subject_id: VIEWER, status: 'revoked' }),
      item(2, { subject_id: VIEWER }),
    ]);
    render(<ConsentSurface viewerId={VIEWER} />);
    await screen.findByRole('list');

    const rows = screen.getAllByRole('listitem');
    expect(rows[0].textContent).toContain('본인이 남긴 동의만 철회할 수 있습니다');
    expect(rows[1].textContent).toContain('이미 철회된 기록입니다');
    // 🔒 양성 대조 — 본인 기록에는 실제로 버튼이 있다. 없으면 위 두 줄이
    //    *"이 화면은 아무것도 못 한다"* 를 설명하는 문구가 될 뿐이다.
    expect(within(rows[2]).getByRole('button', { name: '철회' })).toBeTruthy();
  });

  it('🔒 조건에 맞는 것이 없으면 자료가 없다고 하지 않는다', async () => {
    stubApi([item(0, { status: 'granted' })]);
    render(<ConsentSurface viewerId={VIEWER} />);
    await screen.findByRole('list');

    fireEvent.change(screen.getByLabelText('상태'), { target: { value: 'revoked' } });

    await waitFor(() => {
      expect(screen.getByText(/고른 조건에 맞는 기록이 없습니다/)).toBeTruthy();
    });
    // ⚠️ *"기록된 동의가 없습니다"* 는 **자료가 없다**는 뜻이라 여기서 나오면 거짓말이다.
    expect(screen.queryByText('기록된 동의가 없습니다.')).toBeNull();
  });
});
