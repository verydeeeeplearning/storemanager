import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { ForecastActualsForm } from './ForecastActualsForm';

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: vi.fn() }) }));
afterEach(() => vi.unstubAllGlobals());

it('전체 기간의 빈칸을 0으로 채우지 않고 응답 유실 뒤 같은 키로 재전송한다', async () => {
  const calls: { idempotencyKey: string; actuals: unknown }[] = [];
  vi.stubGlobal('fetch', vi.fn(async (_url: string, init: RequestInit) => {
    calls.push(JSON.parse(String(init.body)));
    if (calls.length === 1) throw new Error('response lost');
    return { ok: true, status: 201, json: async () => ({ item: { id: 'evaluation' } }) };
  }));
  render(<ForecastActualsForm forecastId="11111111-1111-4111-8111-111111111111" days={['2026-10-11', '2026-10-12']} />);
  fireEvent.click(screen.getByText('실제 판매량 보완'));
  const button = screen.getByRole('button', { name: '실제 판매량 기록' });
  expect(button.hasAttribute('disabled')).toBe(true);
  fireEvent.change(screen.getByLabelText('기록 근거'), { target: { value: '일별 판매 마감표' } });
  fireEvent.change(screen.getByLabelText('2026-10-11 판매 수량'), { target: { value: '0' } });
  expect(button.hasAttribute('disabled')).toBe(true);
  fireEvent.change(screen.getByLabelText('2026-10-12 판매 수량'), { target: { value: '5' } });
  fireEvent.click(button);
  await screen.findByRole('alert');
  fireEvent.click(button);
  await waitFor(() => expect(calls).toHaveLength(2));
  expect(calls[1].idempotencyKey).toBe(calls[0].idempotencyKey);
  expect(calls[1].actuals).toEqual([{ day: '2026-10-11', units: 0 }, { day: '2026-10-12', units: 5 }]);
});
