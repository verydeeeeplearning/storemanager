import { describe, expect, it } from 'vitest';

import {
  MANAGER_CLOSED_MESSAGES,
  MANAGER_DESTINATIONS,
  managerScopeLabel,
  managerAvailability,
  managerShellDecision,
  showManagerEntry,
} from '@/lib/agent-entry-routing';

const disabled = {
  ok: false as const,
  status: 503,
  payload: { code: 'manager_upstream_feature_disabled' },
};

describe('managerAvailability', () => {
  it.each([
    [{ ok: true as const, page: { items: [] } }, 'available'],
    [disabled, 'disabled'],
    [{ ok: false as const, status: 503, payload: { detail: 'identity_not_configured' } }, 'not_configured'],
    [{ ok: false as const, status: 503, payload: { code: 'manager_upstream_not_configured' } }, 'not_configured'],
    [{ ok: false as const, status: 403, payload: {} }, 'forbidden'],
    [{ ok: false as const, status: 401, payload: {} }, 'session'],
    [{ ok: false as const, status: 503, payload: {} }, 'unavailable'],
    [{ ok: false as const, status: 502, payload: null }, 'unavailable'],
    [{ ok: false as const, status: 500, payload: null }, 'unavailable'],
  ])('maps %j to %s', (load, expected) => {
    expect(managerAvailability(load)).toBe(expected);
  });
});

describe('managerShellDecision', () => {
  it('sends a visitor without a verified role or session to login', () => {
    expect(managerShellDecision(null, 'available')).toEqual({ kind: 'redirect', to: '/login' });
    expect(managerShellDecision('owner', 'session')).toEqual({ kind: 'redirect', to: '/login' });
  });

  it('keeps staff on the staff surface even when the feature is on', () => {
    expect(managerShellDecision('staff', 'available')).toEqual({ kind: 'redirect', to: '/work' });
  });

  it('does not fold an unknown role into the owner shell', () => {
    expect(managerShellDecision('support', 'available')).toEqual({ kind: 'redirect', to: '/login' });
  });

  it.each(['owner', 'hq_admin', 'store_manager'])('opens the shell for %s', (role) => {
    expect(managerShellDecision(role, 'available')).toEqual({ kind: 'shell', degraded: false });
  });

  it('separates a closed capability from a backend failure', () => {
    expect(managerShellDecision('owner', 'disabled')).toEqual({ kind: 'closed', reason: 'disabled' });
    expect(managerShellDecision('owner', 'not_configured')).toEqual({
      kind: 'closed',
      reason: 'not_configured',
    });
    expect(managerShellDecision('owner', 'forbidden')).toEqual({ kind: 'closed', reason: 'forbidden' });
    // 🔒 Backend failure keeps the shell and says so; it is not shown as a closed feature.
    expect(managerShellDecision('owner', 'unavailable')).toEqual({ kind: 'shell', degraded: true });
  });
});

describe('showManagerEntry', () => {
  it('shows the entry only to owner roles when the server reports the feature open', () => {
    expect(showManagerEntry('owner', 'available')).toBe(true);
    expect(showManagerEntry('owner', 'disabled')).toBe(false);
    expect(showManagerEntry('owner', 'unavailable')).toBe(false);
    expect(showManagerEntry('staff', 'available')).toBe(false);
    expect(showManagerEntry(null, 'available')).toBe(false);
  });
});

describe('manager destinations', () => {
  it('has exactly the three design destinations in order', () => {
    expect(MANAGER_DESTINATIONS.map((d) => [d.label, d.href])).toEqual([
      ['매니저', '/manager'],
      ['맡긴 일', '/manager/work'],
      ['우리 가게', '/manager/context'],
    ]);
  });
});

describe('MANAGER_CLOSED_MESSAGES', () => {
  it('never tells the owner to retry a closed capability', () => {
    for (const message of Object.values(MANAGER_CLOSED_MESSAGES)) {
      expect(message).not.toMatch(/다시 시도/);
    }
    expect(Object.keys(MANAGER_CLOSED_MESSAGES).sort()).toEqual([
      'disabled',
      'forbidden',
      'not_configured',
    ]);
  });
});

describe('managerScopeLabel', () => {
  it('names the selected store', () => {
    expect(managerScopeLabel(true, 2, { name: '칠곡점' })).toBe('칠곡점');
  });

  it('separates a failed store lookup from an account without stores', () => {
    expect(managerScopeLabel(false, 0, null)).toBe('매장 정보를 불러오지 못했어요');
    expect(managerScopeLabel(true, 0, null)).toBe('등록된 매장이 없어요');
  });
});
