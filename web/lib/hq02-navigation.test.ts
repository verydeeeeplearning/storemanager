import { existsSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import { distributionLocation } from './operation-distributions';
import { staffMoreLinks } from './staff-nav';

const source = (path: string) => readFileSync(fileURLToPath(new URL(`../${path}`, import.meta.url)), 'utf8');
describe('HQ-02 entry and direct URL contract', () => {
  it('puts the staff entry in its own shell and connects HQ publication to the exact distribution', () => {
    expect(staffMoreLinks.find((entry) => entry.href === '/work/standards')?.label).toBe('본사 기준 수신함');
    expect(source('app/work/standards/page.tsx')).toContain('<StaffShell');
    expect(source('components/OperationStandardsAuthor.tsx')).toContain('/ops/distributions?distribution=${publication.distributionId}');
  });
  it('keeps both notifications entries outside briefing availability and targets existing new routes', () => {
    const notifications = source('app/notifications/page.tsx');
    expect(notifications).toContain('href="/ops/distributions"');
    expect(notifications).toContain("'/work/standards' : '/notifications/standards'");
    expect(notifications.indexOf('href="/ops/distributions"')).toBeLessThan(notifications.indexOf('{!briefing'));
    for (const route of ['ops/distributions', 'notifications/standards', 'work/standards']) {
      expect(existsSync(fileURLToPath(new URL(`../app/${route}/page.tsx`, import.meta.url)))).toBe(true);
    }
  });
  it('normalizes valid direct UUIDs, rejects arrays/unknown selectors and preserves omitted store', () => {
    const id = 'AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA';
    expect(distributionLocation({ distribution: id })).toEqual({ distributionId: id.toLowerCase(), storeId: undefined });
    expect(distributionLocation({ distribution: [id, id] })).toBeNull();
    expect(distributionLocation({ storeId: '' })).toBeNull();
    expect(distributionLocation({ actorId: id })).toBeNull();
  });
  it('changes the component identity when the same actor switches tenant or role', () => {
    for (const route of ['ops/distributions', 'notifications/standards', 'work/standards']) {
      expect(source(`app/${route}/page.tsx`)).toContain('key={`${identity.tenantId}:${identity.actorId}:${identity.role}`}');
    }
  });
});
