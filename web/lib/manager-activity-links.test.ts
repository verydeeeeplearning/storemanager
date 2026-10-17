import { describe, expect, it } from 'vitest';

import { pageRoutes, resolvesToPage } from '@/test/app-routes';

import { ACTIVITY_LABELS, parseActivityPage } from './manager-activity';

/**
 * 활동 화면이 만드는 **모든 링크**가 실제 화면으로 이어지는가 (P71-F007).
 *
 * 🔴 승인 대기 항목의 링크가 `/inbox` 였다. 웹에 그 라우트는 없고 최상위 동적 라우트
 *    `[surface]` 도 레지스트리 키가 아닌 값은 `notFound()` 로 보내므로, 눌러도 404 가 나왔다.
 *    기존 시험은 업무 링크만 단언해서 이를 잡지 못했다.
 *
 * 🔒 링크 종류는 손으로 나열하지 않고 활동 어휘(`ACTIVITY_LABELS`)의 종류·상태 전체를 돌며 만듭니다.
 *    라우트 목록은 `app/**\/page.tsx` 를 파일 시스템에서 읽습니다(`test/app-routes.ts`).
 */
const STORE = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const CASE = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const AS_OF = '2026-10-09T00:00:10Z';
const OCCURRED = '2026-10-09T00:00:00Z';

type Draft = Record<string, unknown>;

let serial = 0;
/** 항목마다 다른 UUID 를 만듭니다. 항목 식별자는 중복될 수 없습니다. */
function nextId(): string {
  serial += 1;
  return `cccccccc-cccc-4ccc-8ccc-${String(serial).padStart(12, '0')}`;
}

function entries(): Draft[] {
  const out: Draft[] = [];
  for (const [kind, statuses] of Object.entries(ACTIVITY_LABELS)) {
    for (const [status, label] of Object.entries(statuses)) {
      for (const withCase of [true, false]) {
        const base: Draft = {
          kind, status, label, store_id: STORE, occurred_at: OCCURRED,
          scheduled_for: kind === 'followup_scheduled' ? '2026-10-10T00:00:00Z' : null,
          case_id: withCase ? CASE : null, approval_id: null,
        };
        if (kind === 'approval_pending') {
          for (const approvalId of [`proposal:${nextId()}`, `approval:${nextId()}`]) {
            out.push({ ...base, entry_id: `approval_pending:${approvalId}`, approval_id: approvalId });
          }
        } else if (kind === 'audit') {
          for (const prefix of ['audit_case', 'audit_log']) out.push({ ...base, entry_id: `${prefix}:${nextId()}` });
        } else if (withCase || !['case_active', 'followup_scheduled', 'owner_question'].includes(kind)) {
          out.push({ ...base, entry_id: `${kind}:${nextId()}` });
        }
      }
    }
  }
  return out;
}

function hrefs(): { kind: string; href: string }[] {
  const items = entries();
  const parsed = parseActivityPage({ items, next_cursor: null, as_of: AS_OF }, STORE);
  expect(parsed, '시험이 만든 활동 항목을 파서가 받아들이지 않는다').not.toBeNull();
  return (parsed?.rows ?? []).flatMap((row) => (row.href ? [{ kind: row.kind, href: row.href }] : []));
}

describe('활동 화면 링크 (P71-F007)', () => {
  it('전제: 라우트와 활동 종류를 실제로 열거한다 (공허한 통과 방지)', () => {
    expect(pageRoutes().length).toBeGreaterThan(20);
    expect(Object.keys(ACTIVITY_LABELS)).toEqual(expect.arrayContaining(['approval_pending', 'case_active', 'followup_scheduled']));
    const links = hrefs();
    expect(links.some((link) => link.kind === 'approval_pending')).toBe(true);
    expect(links.some((link) => link.kind === 'followup_scheduled')).toBe(true);
  });

  it('양성 대조: 없는 경로와 레지스트리 밖의 한 단계 경로는 화면이 아니다', () => {
    expect(resolvesToPage('/inbox')).toBe(false);
    expect(resolvesToPage('/no-such-screen/deeper')).toBe(false);
    expect(resolvesToPage('/notifications/approvals')).toBe(true);
    expect(resolvesToPage(`/cases/${CASE}`)).toBe(true);
    expect(resolvesToPage('/hq')).toBe(true);
  });

  it('활동 화면이 만드는 모든 링크가 실제 page 라우트에 대응한다', () => {
    const broken = hrefs().filter((link) => !resolvesToPage(link.href)).map((link) => `${link.kind} -> ${link.href}`);
    expect([...new Set(broken)], '존재하지 않는 화면을 가리키는 활동 링크').toEqual([]);
  });

  it('승인 대기 항목은 승인 검토함으로 이어진다', () => {
    const approval = hrefs().filter((link) => link.kind === 'approval_pending');
    expect(approval.length).toBeGreaterThan(0);
    for (const link of approval) expect(link.href).toBe('/notifications/approvals');
  });
});
