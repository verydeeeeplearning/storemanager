import { describe, expect, it } from 'vitest';

import {
  joinedLabel,
  memberDisplayName,
  memberRoleLabel,
  memberScopeLabel,
  needsNameExplanation,
  parseRoster,
  type Member,
} from './member-roster';
import { ROLE_LABEL } from './role-label';

/**
 * 구성원 명부 어휘·파싱 (PLAN_54 C4 Phase 6).
 *
 * 🔴 이 화면이 오래 없었던 이유는 백엔드였다 — `/v1/control/memberships` 는 호출자 자신의
 *    인가 근거만 준다. 이제 `/v1/control/members` 가 명부를 준다.
 */

function member(overrides: Partial<Member> = {}): Member {
  return {
    id: 'm-1',
    name: '김직원',
    role: 'staff',
    status: 'active',
    storeId: '11111111-1111-4111-8111-111111111111',
    storeName: '성수점',
    joinedAt: '2026-03-02T00:00:00+09:00',
    isSelf: false,
    otherActiveStoreCount: 0,
    otherActiveStoreNames: [],
    ...overrides,
  };
}

describe('구성원 명부 파싱', () => {
  it('봉투에서 항목을 읽는다', () => {
    const parsed = parseRoster({
      status: 'ok',
      items: [
        {
          id: 'm-1',
          name: '김직원',
          role: 'staff',
          status: 'active',
          store_id: 'store-1',
          store_name: '성수점',
          joined_at: '2026-03-02T00:00:00+09:00',
          is_self: false,
        },
      ],
    });

    expect(parsed).toEqual([
      {
        id: 'm-1',
        name: '김직원',
        role: 'staff',
        status: 'active',
        storeId: 'store-1',
        storeName: '성수점',
        joinedAt: '2026-03-02T00:00:00+09:00',
        isSelf: false,
        otherActiveStoreCount: 0,
        otherActiveStoreNames: [],
      },
    ]);
  });

  it('다른 매장 소속 알림을 읽고 이상한 값은 0건으로 접는다', () => {
    const [withNames, malformed] = parseRoster({
      items: [
        { id: 'a', role: 'staff', other_active_store_count: 2, other_active_store_names: ['2호점', 3, '3호점'] },
        { id: 'b', role: 'staff', other_active_store_count: -4, other_active_store_names: 'x' },
      ],
    })!;
    expect(withNames.otherActiveStoreCount).toBe(2);
    expect(withNames.otherActiveStoreNames).toEqual(['2호점', '3호점']);
    expect(malformed.otherActiveStoreCount).toBe(0);
    expect(malformed.otherActiveStoreNames).toEqual([]);
  });

  it('파싱 실패와 빈 명부를 구별한다', () => {
    // 🔒 둘을 같게 접으면 서버가 이상한 것을 돌려줘도 "아직 아무도 없습니다" 가 뜬다.
    //    명부는 **최소 1명**(자기 자신)이므로 빈 목록은 정상 상태가 아니다.
    expect(parseRoster(null)).toBeNull();
    expect(parseRoster({ status: 'ok' })).toBeNull();
    expect(parseRoster({ status: 'ok', items: [] })).toEqual([]);
  });

  it('그릴 수 없는 행 하나가 명부 전체를 삼키지 않는다', () => {
    const parsed = parseRoster({
      items: [{ role: 'staff' }, { id: 'm-2', role: 'owner' }],
    });

    expect(parsed).toHaveLength(1);
    expect(parsed?.[0].id).toBe('m-2');
  });

  it('`is_self` 는 참일 때만 참이다', () => {
    // 🔒 문자열 'false' 나 누락을 참으로 읽으면 남을 "나" 라고 한다.
    expect(parseRoster({ items: [{ id: 'a', role: 'staff', is_self: 'true' }] })?.[0].isSelf).toBe(
      false,
    );
    expect(parseRoster({ items: [{ id: 'a', role: 'staff' }] })?.[0].isSelf).toBe(false);
    expect(parseRoster({ items: [{ id: 'a', role: 'staff', is_self: true }] })?.[0].isSelf).toBe(
      true,
    );
  });
});

describe('구성원 명부 어휘', () => {
  it('셸과 **같은** 역할 라벨을 쓴다', () => {
    // 🔴 이것이 핵심이다. 명부용 라벨을 새로 만들면 같은 사람이 셸에서는 "매니저",
    //    명부에서는 다른 말로 보인다 — 그 둘이 같은 역할인지 알 수 없다.
    for (const role of Object.keys(ROLE_LABEL)) {
      expect(memberRoleLabel(role)).toBe(ROLE_LABEL[role]);
    }
  });

  it('모르는 역할을 아무 데나 접지 않는다', () => {
    expect(memberRoleLabel('something_new')).toBe('something_new');
  });

  it('이름이 없으면 지어내지 않는다', () => {
    // 🔴 점주·본사는 `staff` 행이 없다 — 가입이 만드는 것은 멤버십 한 행뿐이고,
    //    이름은 **초대 수락** 때 입력받기 때문이다.
    expect(memberDisplayName(member({ name: null, isSelf: true }))).toBe('나');
    expect(memberDisplayName(member({ name: null, isSelf: false }))).toBe('이름 미등록');
    expect(memberDisplayName(member({ name: '김직원' }))).toBe('김직원');
  });

  it('이름 없는 사람이 있을 때만 설명을 띄운다', () => {
    expect(needsNameExplanation([member(), member({ id: 'm-2' })])).toBe(false);
    expect(needsNameExplanation([member(), member({ id: 'm-2', name: null })])).toBe(true);
  });

  it('매장 범위를 있는 그대로 말한다', () => {
    expect(memberScopeLabel(member({ storeName: '성수점' }))).toBe('성수점');
    // 🔒 `store_id` 가 NULL 인 것은 결측이 아니라 **테넌트 전역 멤버십**이다.
    expect(memberScopeLabel(member({ storeId: null, storeName: null }))).toBe('전 매장');
    // 매장은 있는데 이름을 못 받은 것은 위와 **다른 사실**이다 — 같게 그리지 않는다.
    expect(memberScopeLabel(member({ storeId: 'store-9', storeName: null }))).toBe(
      '매장 이름 없음',
    );
  });

  it('합류일을 서울 기준으로 읽는다', () => {
    // ⚠️ 시계에 달린 결함을 피한다 — 화면은 항상 서울 날짜다.
    expect(joinedLabel('2026-03-02T00:00:00+09:00')).toContain('3월 2일');
    expect(joinedLabel(null)).toBe('');
    expect(joinedLabel('나중에')).toBe('');
  });
});
