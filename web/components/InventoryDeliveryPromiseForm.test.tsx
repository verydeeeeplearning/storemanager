import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { InventoryDeliveryPromiseForm } from './InventoryDeliveryPromiseForm';

afterEach(() => vi.unstubAllGlobals());

it('예정일 미확인을 명시하고 응답 유실 뒤 같은 근거와 키로 재시도한다', async () => {
  const bodies: Record<string, unknown>[] = [];
  const applied = vi.fn(async () => {});
  vi.stubGlobal('fetch', vi.fn(async (_url: string, init?: RequestInit) => {
    bodies.push(JSON.parse(String(init?.body)));
    if (bodies.length === 1) throw new Error('response lost');
    return new Response(JSON.stringify({ item: { id: 'promise' } }), { status: 201 });
  }));
  render(<InventoryDeliveryPromiseForm allocationId="44444444-4444-4444-8444-444444444444" onApplied={applied} />);
  fireEvent.click(screen.getByLabelText('현재 입고 예정일을 모릅니다'));
  fireEvent.change(screen.getByLabelText('납기를 확인한 시각'), { target: { value: '2026-10-16T10:20' } });
  fireEvent.change(screen.getByLabelText('납기 확인 근거'), { target: { value: '공급자 일정 미확인 메시지' } });
  fireEvent.click(screen.getByRole('button', { name: '납기 확인 저장' }));
  await screen.findByRole('alert');
  fireEvent.click(screen.getByRole('button', { name: '납기 확인 저장' }));
  await waitFor(() => expect(applied).toHaveBeenCalledOnce());
  expect(bodies).toHaveLength(2);
  expect(bodies[0]).toEqual(bodies[1]);
  expect(bodies[0]).toMatchObject({ expectedArrival: null, sourceRef: '공급자 일정 미확인 메시지' });
  expect(bodies[0]).not.toHaveProperty('quantity');
});
