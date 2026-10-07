import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { AUTO_ORDER_BOUNDARY, InventoryBoundaryNote } from './InventoryBoundaryNote';

/**
 * 재고 화면의 경계 문구 (PLAN_70 Phase 2 선행 P4).
 *
 * 🔴 이 문구('자동발주는 제공하지 않습니다')는 구 `[surface]` 의 `orders` 키(`surfaces.ts`
 *    `guardrail`)가 정본이었고, 그것을 단언하는 시험은 e2e 한 곳(`phase2-surfaces.spec.ts`)뿐이었다.
 *    구 표면을 걷어내면 문구와 단언이 함께 사라진다. 발주가 자동으로 공급사에 나간다고 오해하면
 *    점주는 확인하지 않고 넘어가므로, 새 재고 화면(`/store/inventory`)이 문구를 소유하고 여기서
 *    고정한다. 화면 연결은 `web/app/store/inventory/page.test.tsx` 가 본다.
 */

describe('재고 경계 문구', () => {
  it('자동발주를 제공하지 않는다고 말한다', () => {
    render(<InventoryBoundaryNote />);

    expect(screen.getByRole('note').textContent).toContain('자동발주는 제공하지 않습니다');
  });

  it('내보내기와 수동 주문 기록이 공급사 접수 증거가 아니라고 말한다', () => {
    // 구 문구의 둘째 문장(내보내기와 수동 주문 attestation 은 supplier provider receipt 가 아니다)을
    // 점주가 읽는 말로 옮겼다. 이 제품에는 공급사 접수증이 없다 — `provider_receipt = false`.
    render(<InventoryBoundaryNote />);

    expect(screen.getByRole('note').textContent).toContain('공급사가 접수했다는 증거가 아닙니다');
  });

  it('정본 상수가 화면에 그대로 그려진다', () => {
    render(<InventoryBoundaryNote />);

    expect(screen.getByRole('note').textContent).toContain(AUTO_ORDER_BOUNDARY);
  });
});
