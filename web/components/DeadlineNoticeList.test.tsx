/**
 * 매니저 없이 보낸 마감 알림 카드 (PLAN_70 6.9).
 *
 * 🔒 카드가 갈 수 있는 곳은 알림 매장의 공고 상세 하나다. Case 상세 링크와 실행 버튼이
 *    생기면 Case 없는 알림이 쓰기 경로를 연다.
 */
import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { DeadlineNoticeList, deadlineNoticeHref } from './DeadlineNoticeList';
import type { ManagerDeadlineNotice } from '@/lib/manager-types';
import { isManagerBriefing } from '@/lib/manager-types';
import { briefingFixture } from '@/test/briefing-fixture';

const GRANT = '62000000-0000-0000-0000-000000000001';
const STORE = 'aaaaaaaa-2222-2222-2222-222222222222';

function notice(overrides: Partial<ManagerDeadlineNotice> = {}): ManagerDeadlineNotice {
  return {
    id: 'deadline-notice:n1',
    store: { id: STORE, name: '부산점' },
    title: '지원사업 신청 마감 7일 전',
    one_line_impact: '마감일은 2026-07-21입니다. 신청 자격은 공고 원문에서 직접 확인해 주세요.',
    deadline: '2026-07-21',
    days_left: 7,
    read_target: { kind: 'grant_opportunity', opportunity_id: GRANT, store_id: STORE },
    delivered_at: '2026-07-14T01:00:00Z',
    delivery_stage: 'app_published',
    ...overrides,
  };
}

describe('DeadlineNoticeList', () => {
  it('공고 상세로만 가고, 알림의 매장을 함께 넘긴다', () => {
    render(<DeadlineNoticeList notices={[notice()]} />);

    const section = screen.getByRole('region', { name: /지원사업 마감/ });
    const link = within(section).getByRole('link', { name: '지원사업 신청 마감 7일 전 · 부산점' });
    expect(link.getAttribute('href')).toBe(`/store/grants/${GRANT}?storeId=${STORE}`);
    expect(within(section).queryByRole('button')).toBeNull();
    expect(within(section).queryAllByRole('link')).toHaveLength(1);
    expect(link.getAttribute('href')).not.toContain('/cases/');
  });

  it('알림이 없으면 칸을 만들지 않는다', () => {
    const { container } = render(<DeadlineNoticeList notices={[]} />);
    expect(container.innerHTML).toBe('');
  });

  it('주소의 경로·매장 값은 인코딩한다', () => {
    expect(
      deadlineNoticeHref(
        notice({ read_target: { kind: 'grant_opportunity', opportunity_id: 'a/b', store_id: 'c&d' } }),
      ),
    ).toBe('/store/grants/a%2Fb?storeId=c%26d');
  });
});

describe('브리핑 가드의 마감 알림 검사', () => {
  it('Case ID를 가진 마감 알림은 계약 위반으로 거절한다', () => {
    const invented = { ...notice(), case_id: 'case-1' };
    expect(isManagerBriefing({ ...briefingFixture(), deadline_notices: [notice()] })).toBe(true);
    expect(isManagerBriefing({ ...briefingFixture(), deadline_notices: [invented] })).toBe(false);
    const { deadline_notices: _omitted, ...withoutField } = briefingFixture();
    expect(isManagerBriefing(withoutField)).toBe(false);
  });
});
