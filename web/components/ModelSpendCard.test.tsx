import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { ModelSpendCard } from './ModelSpendCard';

/**
 * '이번 달 모델 비용' 카드 (PLAN_70 Phase 2 선행 P1).
 *
 * 구 `[surface]` 의 `agent-ops` 화면(`SurfaceClient`)에만 있던 칸을 새 셸 `/settings/policy` 로
 * 옮겼다. `test/unit/test_monthly_budget_accounting.py::test_the_number_reaches_a_screen` 이
 * 이 카드가 소스에 있는지 보고, 여기서는 **그려진 결과**를 본다 — 둘을 합치면
 * *"필드는 맞는데 화면이 안 쓴다"* 가 빠져나간다.
 */

const LABEL = '이번 달 모델 비용';

function valueOf(): string {
  const tile = screen.getByText(LABEL).closest('.stat');
  return tile?.querySelector('.stat-v')?.textContent ?? '';
}

describe('이번 달 모델 비용 카드', () => {
  it('사용액을 원 단위로 보인다', () => {
    render(<ModelSpendCard usageKrw={1240} />);

    expect(valueOf()).toBe('1,240원');
  });

  it('0원은 0원으로 보인다 — 집계 없음과 구별된다', () => {
    render(<ModelSpendCard usageKrw={0} />);

    expect(valueOf()).toBe('0원');
  });

  it('집계가 없으면 집계 없음이라고 말한다', () => {
    // 🔴 이것이 원래 결함의 모양이다. 없는 값을 `0원` 으로 그리면 *"아직 안 썼다"* 로 읽힌다.
    render(<ModelSpendCard usageKrw={null} />);

    expect(valueOf()).toBe('집계 없음');
    expect(screen.queryByText('0원')).toBeNull();
  });

  it('값을 읽지 못한 경우도 같은 라벨로 말한다', () => {
    render(<ModelSpendCard usageKrw={undefined} />);

    expect(valueOf()).toBe('집계 없음');
  });
});
