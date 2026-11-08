import { describe, expect, it } from 'vitest';

import {
  blockedReason,
  canCompleteHere,
  canWaive,
  isSessionMutable,
  ITEM_STATUS_LABEL,
  itemStatusLabel,
  parseSession,
  SESSION_LIFECYCLE_LABEL,
  sessionLifecycleLabel,
  operationKindLabel,
  parseSessionList,
  remainingLabel,
  submittableKinds,
  type OperationItem,
  type OperationSession,
} from '@/lib/operation-session';

/**
 * 점검 세션 어휘·파싱 (PLAN_54 C5 Phase 3).
 *
 * 🔴 F02 백엔드는 완비돼 있고 BFF 도 7경로를 연결해 뒀는데 **쓰는 화면이 0장**이었다.
 */

function item(overrides: Partial<OperationItem> = {}): OperationItem {
  return {
    itemId: 'fridge-temperature',
    label: '냉장고 온도 확인',
    status: 'missing',
    assigneeId: 'staff-1',
    rule: { allowedKinds: ['acknowledgment'], minimumCount: 1, acknowledgmentRequired: true },
    evidenceCount: 0,
    evidence: [],
    ...overrides,
  };
}

function session(overrides: Partial<OperationSession> = {}): OperationSession {
  return {
    sessionId: 's-1',
    storeId: 'store-1',
    lifecycle: 'open',
    businessDate: '2026-07-14',
    version: 2,
    items: [item()],
    attentionRequired: false,
    ...overrides,
  };
}

describe('세션 파싱', () => {
  it('봉투에서 세션과 항목을 읽는다', () => {
    const parsed = parseSession({
      data: {
        sessionId: 's-1',
        storeId: 'store-1',
        lifecycle: 'open',
        businessDate: '2026-07-14',
        version: 2,
        attentionRequired: true,
        items: [
          {
            itemId: 'fridge-temperature',
            label: '냉장고 온도 확인',
            status: 'missing',
            assigneeId: 'staff-1',
            evidenceRule: {
              allowedKinds: ['acknowledgment'],
              minimumCount: 1,
              acknowledgmentRequired: true,
            },
            evidence: [],
          },
        ],
      },
    });

    expect(parsed?.sessionId).toBe('s-1');
    expect(parsed?.attentionRequired).toBe(true);
    expect(parsed?.items).toEqual([item()]);
  });

  it('읽을 수 없으면 null 이다 — 빈 세션을 지어내지 않는다', () => {
    expect(parseSession(null)).toBeNull();
    expect(parseSession({ data: {} })).toBeNull();
    expect(parseSession({ data: { sessionId: 's-1' } })).toBeNull();
  });

  it('🔒 버전을 못 읽으면 0 이다 — 지어낸 버전으로 쓰지 않는다', () => {
    // CAS 키다. 그럴듯한 값을 넣으면 남의 변경을 덮어쓴다. 0 이면 백엔드가 거부한다.
    const parsed = parseSession({
      data: { sessionId: 's-1', storeId: 'store-1', lifecycle: 'open' },
    });

    expect(parsed?.version).toBe(0);
  });

  it('그릴 수 없는 항목 하나가 세션 전체를 삼키지 않는다', () => {
    const parsed = parseSession({
      data: {
        sessionId: 's-1',
        storeId: 'store-1',
        lifecycle: 'open',
        items: [{ label: '이름 없는 항목' }, { itemId: 'ok', status: 'done' }],
      },
    });

    expect(parsed?.items).toHaveLength(1);
    expect(parsed?.items[0].itemId).toBe('ok');
  });
});

describe('세션 어휘', () => {
  it('계약의 다섯 항목 상태를 모두 번역한다', () => {
    expect(Object.keys(ITEM_STATUS_LABEL).sort()).toEqual(
      ['done', 'missing', 'rejected', 'uncertain', 'waived'].sort(),
    );
  });

  it('계약의 일곱 세션 단계를 모두 번역한다', () => {
    expect(Object.keys(SESSION_LIFECYCLE_LABEL).sort()).toEqual(
      ['assessing', 'cancelled', 'closed', 'collecting', 'exception', 'open', 'scheduled'].sort(),
    );
  });

  it('상태마다 다른 말을 한다', () => {
    // 문구가 겹치면 상태를 구별해 보여 준다는 주장이 거짓이 된다.
    expect(new Set(Object.values(ITEM_STATUS_LABEL)).size).toBe(5);
    expect(new Set(Object.values(SESSION_LIFECYCLE_LABEL)).size).toBe(7);
  });

  it('🔒 "미완료" 라고 뭉뚱그리지 않는다', () => {
    // 하지 않은 것과 **증빙이 오지 않은 것**은 다르다 — 했는데 사진을 안 올린 경우가
    // 실제로 가장 흔하고, 그 둘을 같게 적으면 직원은 억울하고 점주는 오해한다.
    expect(itemStatusLabel('missing')).toBe('증빙 없음');
    expect(itemStatusLabel('uncertain')).not.toBe(itemStatusLabel('missing'));
  });

  it('모르는 값을 아무 데나 접지 않는다', () => {
    expect(itemStatusLabel('something_new')).toBe('something_new');
    expect(sessionLifecycleLabel('something_new')).toBe('something_new');
  });
});

describe('무엇을 할 수 있는가', () => {
  it('끝났거나 이미 면제된 항목에는 면제 버튼을 주지 않는다', () => {
    // 🔒 백엔드가 거부할 행동에 버튼을 달면 누른 사람이 100% 실패한다.
    expect(canWaive(item({ status: 'missing' }))).toBe(true);
    expect(canWaive(item({ status: 'uncertain' }))).toBe(true);
    expect(canWaive(item({ status: 'done' }))).toBe(false);
    expect(canWaive(item({ status: 'waived' }))).toBe(false);
  });

  it('마감·취소된 세션은 기록이지 작업대가 아니다', () => {
    expect(isSessionMutable(session({ lifecycle: 'open' }))).toBe(true);
    expect(isSessionMutable(session({ lifecycle: 'exception' }))).toBe(true);
    expect(isSessionMutable(session({ lifecycle: 'closed' }))).toBe(false);
    expect(isSessionMutable(session({ lifecycle: 'cancelled' }))).toBe(false);
  });
});

describe('여기서 낼 수 있는 증빙 (PLAN_54 C5 Phase 4)', () => {
  it('사진과 확인이 필요한 항목은 서버가 보관한 사진을 연결해 제출할 수 있다', () => {
    const photo = item({
      rule: { allowedKinds: ['photo', 'acknowledgment'], minimumCount: 2, acknowledgmentRequired: true },
    });

    expect(canCompleteHere(photo)).toBe(true);
    expect(submittableKinds(photo)).toEqual(['photo', 'acknowledgment']);
  });

  it('🔴 올릴 곳이 없는 증빙 종류가 섞인 항목은 여기서 끝낼 수 없다고 말한다', () => {
    const document = item({
      rule: { allowedKinds: ['document', 'acknowledgment'], minimumCount: 2, acknowledgmentRequired: true },
    });

    expect(canCompleteHere(document)).toBe(false);
    expect(blockedReason(document)).toContain('document');
    expect(blockedReason(document)).toContain('올리는 기능이 아직 없습니다');
  });

  it('확인만으로 끝나는 항목은 끝낼 수 있다', () => {
    const ack = item({
      rule: { allowedKinds: ['acknowledgment'], minimumCount: 1, acknowledgmentRequired: true },
    });

    expect(canCompleteHere(ack)).toBe(true);
    expect(blockedReason(ack)).toBeNull();
    expect(submittableKinds(ack)).toEqual(['acknowledgment']);
  });

  it('🔒 규칙을 못 읽으면 아무것도 낼 수 없다 — 관대한 기본값이 문을 열지 않는다', () => {
    const parsed = parseSession({
      data: {
        sessionId: 's-1',
        storeId: 'store-1',
        lifecycle: 'open',
        items: [{ itemId: 'x', status: 'missing' }],
      },
    });

    expect(parsed?.items[0].rule.allowedKinds).toEqual([]);
    expect(canCompleteHere(parsed!.items[0])).toBe(false);
  });
});

describe('점검 목록 (PLAN_54 C5 Phase 5)', () => {
  function summaryPayload(counts: Record<string, number>) {
    return {
      data: {
        sessions: [
          {
            sessionId: 's-1',
            businessDate: '2026-07-14',
            operationKind: 'open',
            lifecycle: 'open',
            attentionRequired: false,
            itemCounts: counts,
          },
        ],
      },
    };
  }

  it('봉투에서 요약을 읽는다', () => {
    const parsed = parseSessionList(summaryPayload({ total: 3, done: 1 }));

    expect(parsed).toHaveLength(1);
    expect(parsed?.[0].sessionId).toBe('s-1');
    expect(parsed?.[0].itemCounts).toEqual({ total: 3, done: 1 });
  });

  it('파싱 실패와 빈 목록을 구별한다', () => {
    // 🔒 못 읽은 것을 "점검이 없다" 로 그리면 정반대 결론을 부른다.
    expect(parseSessionList(null)).toBeNull();
    expect(parseSessionList({ data: {} })).toBeNull();
    expect(parseSessionList({ data: { sessions: [] } })).toEqual([]);
  });

  it('🔒 "0개 남음" 과 "아직 시작 안 함" 을 같게 적지 않는다', () => {
    const of = (counts: Record<string, number>) =>
      remainingLabel(parseSessionList(summaryPayload(counts))![0]);

    expect(of({ total: 3 })).toBe('3개 중 3개 남음');
    expect(of({ total: 3, done: 1 })).toBe('3개 중 2개 남음');
    // 면제도 처리된 것으로 센다 — 남은 일이 아니다.
    expect(of({ total: 3, done: 1, waived: 2 })).toBe('3개 모두 처리됨');
    expect(of({ total: 0 })).toBe('항목 없음');
  });

  it('운영 종류를 한국어로 말한다', () => {
    expect(operationKindLabel('open')).toBe('개점 점검');
    expect(operationKindLabel('close')).toBe('마감 점검');
    expect(operationKindLabel('unknown_kind')).toBe('unknown_kind');
  });
});
