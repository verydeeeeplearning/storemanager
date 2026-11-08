/**
 * 체험 배너의 '매장 등록 시작' 버튼 (2026-10-29 첫 진입 화면 개선 I13·I18).
 *
 * 🔒 등록 진행과 업장 상세는 이미 등록 화면이다. 그 화면에서 같은 곳으로 가는 버튼이 주요
 *    버튼과 겨루지 않도록 숨기고, 다른 화면에서는 그대로 둔다.
 */
import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import type { OnboardingStatus } from '@/lib/onboarding-status';

import { GraceBanner } from './GraceBanner';

const TRIAL: OnboardingStatus = {
  workspaceState: 'WORKSPACE_TRIAL',
  ddayAt: '2026-11-12T00:00:00+09:00',
  daysRemaining: 14,
  billingState: 'PAYMENT_NONE',
  billableStores: 0,
  stores: [],
};

describe('체험 배너의 등록 시작 버튼', () => {
  it('기본은 등록 진행으로 가는 버튼을 둔다', () => {
    render(<GraceBanner status={TRIAL} />);
    expect(screen.getByRole('link', { name: '매장 등록 시작' }).getAttribute('href')).toBe('/onboarding');
  });

  it('등록 화면에서는 버튼을 숨기고 안내 문구는 남긴다', () => {
    render(<GraceBanner status={TRIAL} startCta={false} />);
    expect(screen.queryByRole('link', { name: '매장 등록 시작' })).toBeNull();
    expect(screen.getByRole('status', { name: '체험·결제 상태' }).textContent).toContain('체험 D-14');
  });
});
