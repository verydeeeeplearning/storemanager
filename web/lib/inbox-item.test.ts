/**
 * 알림함 항목 — **한 줄이 아홉 줄이 된다** (PLAN_56 Phase 6).
 *
 * ## 🔴 무엇이 없었나
 *
 * 알림함은 항목마다 **세 가지**만 그렸다 — 제목 · 매장 · 기능. 같은 항목을 `/today` 는
 * 근거 건수 · 갱신 시각 · 분류 · 실행 상태까지 그린다. 두 화면이 같은 사건에 대해 다른
 * 두께로 말하면, 대표는 둘을 비교하다가 *"알림함은 왜 비어 보이나"* 를 묻는다.
 *
 * 계약은 줄마다 **31필드**를 싣고 그중 26개가 화면에 한 번도 안 떴다(실측 2026-08-25).
 *
 * ## 🔒 없는 것을 0 으로 그리지 않는다
 *
 * 이 파일의 안전 규칙. `confidence` 가 없을 때 `0%` 로 그리면 *"신뢰도 0"* 이라는 **없는
 * 사실**을 말한다. 기한이 없을 때 "오늘까지" 로 그리는 것도 같다. 없으면 **줄을 만들지
 * 않는다** — 빈 줄과 0 은 다른 뜻이다.
 */

import { describe, expect, it } from 'vitest';

import {
  caseAccessibleName,
  dueSoonCount,
  inboxItemView,
  storeDisplayName,
} from '@/lib/inbox-item';
import type { ManagerBriefingItem } from '@/lib/manager-types';

const NOW = '2026-08-25T04:00:00Z'; // 서울 13:00

function item(overrides: Partial<ManagerBriefingItem> = {}): ManagerBriefingItem {
  return {
    id: 'case:1',
    case_id: '1764c023-baf6-5c8d-9b42-87a8156ca4b5',
    case_version: 4,
    feature_id: 'F05',
    primary_capability_id: 'mon02',
    confidence: 1,
    confidence_basis: 'deterministic_rule',
    store: { id: 's1', name: '칠곡점' },
    severity: 'attention',
    user_attention: 'decision',
    state: 'executing',
    title: '마진이 표준 대비 4.2%p 낮습니다',
    one_line_impact: '',
    agent_work_summary: '',
    next_user_action: null,
    freshness: { source_mode: 'LIVE', observed_at: '2026-08-25T00:10:00Z', watermark: 'w' },
    delivery_evidence_level: 'LOCAL_INTEGRATED',
    data_source_mode: 'LIVE',
    effect_capability: 'PROPOSAL_ONLY',
    execution_status: 'not_executed',
    status_basis: 'INTERNAL_STATE',
    retry_state: 'NONE',
    evidence_count: 2,
    approval_id: null,
    updated_at: '2026-08-25T00:50:00Z',
    ...overrides,
  } as ManagerBriefingItem;
}

describe('inboxItemView — 계약이 싣는 것을 화면이 버리지 않는다', () => {
  it('매장·기능·분류·실행 상태·근거·갱신을 모두 싣는다', () => {
    const view = inboxItemView(item(), NOW);
    expect(view.store).toBe('칠곡점');
    expect(view.feature).toBe('마진 분석');
    expect(view.attention).toBe('확인 필요');
    // 🔒 이 문장은 장식이 아니라 **이 제품의 안전 주장**이다.
    expect(view.execution).toBe('아직 실행 안 함');
    expect(view.evidence).toBe('2건');
  });

  it('🔴 자료 출처·상태 근거·권한 범위를 사람 말로 낸다', () => {
    // 셋 다 계약이 계속 보내던 값인데 알림함이 한 번도 안 그렸다.
    const view = inboxItemView(item(), NOW);
    expect(view.dataSource).toBe('연동된 실제 기록');
    expect(view.basis).toBe('시스템 기록');
    // 🔒 이 문장이 제품의 안전 주장이다 — 원문 `PROPOSAL_ONLY` 가 뜨면 안 된다.
    expect(view.scope).toBe('제안만 · 실행하지 않음');
  });

  it('🔒 예시 자료는 예시라고 말한다', () => {
    // 시연 중에 이 값이 뜨면 실제 매장 기록이 아니라는 뜻이다. 흐려지면 시연이 거짓이 된다.
    expect(inboxItemView(item({ data_source_mode: 'FIXTURE' }), NOW).dataSource).toBe(
      '예시 값 · 실제 아님',
    );
  });

  it('중요도를 배지로 낸다 — 다만 `보통` 은 배지가 아니다', () => {
    // 🔒 전부 배지면 순위가 사라진다.
    expect(inboxItemView(item({ severity: 'urgent' }), NOW).severity).toEqual({
      label: '급함',
      tone: 'error',
    });
    expect(inboxItemView(item({ severity: 'normal' }), NOW).severity).toBeNull();
  });

  it('에이전트 알림의 전달 단계를 사람 말로 내고, 알림이 없으면 줄을 만들지 않는다', () => {
    // P71-F014: 계약이 보내는 전달 단계를 알림함이 버리지 않는다.
    expect(inboxItemView(item(), NOW).delivery).toBeNull();
    expect(inboxItemView(item({ agent_note_delivery_stage: null }), NOW).delivery).toBeNull();
    expect(
      inboxItemView(item({ agent_note_delivery_stage: 'app_published' }), NOW).delivery,
    ).toBe('앱에 게시됨');
    // 🔒 결과 불명을 도달로 말하지 않는다.
    expect(inboxItemView(item({ agent_note_delivery_stage: 'unknown' }), NOW).delivery).toBe(
      '전달 결과를 확인하지 못함',
    );
  });

  it('🔒 재시도·취소는 **일어났을 때만** 줄이 된다', () => {
    // 모든 항목에 `재시도: 없음` 이 붙으면 진짜 재시도 한 건이 소음에 묻힌다.
    const quiet = inboxItemView(item(), NOW);
    expect(quiet.retry).toBeNull();
    expect(quiet.cancel).toBeNull();

    const noisy = inboxItemView(
      item({ retry_state: 'MANUAL_REQUIRED', cancel_outcome: 'NOT_CANCELLABLE_ALREADY_EXECUTED' }),
      NOW,
    );
    expect(noisy.retry).toBe('사람이 다시 해야 함');
    expect(noisy.cancel).toBe('이미 나가서 취소할 수 없음');
  });

  it('🔒 모르는 값은 지우지 않고 원문을 남긴다', () => {
    // 조용히 지우면 계약에 새 값이 생겼을 때 **아무 일도 없던 것처럼** 보인다.
    const view = inboxItemView(
      item({ retry_state: 'BACKOFF' as ManagerBriefingItem['retry_state'] }),
      NOW,
    );
    expect(view.retry).toBe('BACKOFF');
  });

  it('다음 확인은 **실행 쪽 예정이 있으면 그것**을 쓴다', () => {
    const both = inboxItemView(
      item({
        next_check_state: 'scheduled',
        next_check_at: '2026-08-25T06:00:00Z',
        execution_next_check_at: '2026-08-25T05:00:00Z',
      }),
      NOW,
    );
    expect(both.nextCheckAt).toBe('2026-08-25T05:00:00Z');

    const only = inboxItemView(item({ next_check_state: 'overdue', next_check_at: '2026-08-25T06:00:00Z' }), NOW);
    expect(only.nextCheckAt).toBe('2026-08-25T06:00:00Z');

    expect(inboxItemView(item(), NOW).nextCheckAt).toBeNull();
    expect(inboxItemView(item(), NOW).lastReceiptAt).toBeNull();
  });

  it.each([undefined, 'none', 'unregistered', 'mismatch', 'orphaned'] as const)(
    'does not display a timestamp without a registered ledger state (%s)',
    (state) => {
      expect(inboxItemView(item({
        next_check_state: state,
        execution_next_check_at: '2026-08-25T05:00:00Z',
        next_check_at: '2026-08-25T06:00:00Z',
      }), NOW).nextCheckAt).toBeNull();
    },
  );

  it('🔒 매장이 없으면 지어내지 않는다', () => {
    expect(inboxItemView(item({ store: null }), NOW).store).toBe('매장 미지정');
  });

  it('🔴 제목과 같은 말을 두 번 그리지 않는다', () => {
    // 실 백엔드가 `one_line_impact` 를 제목과 동일하게 내려보내는 케이스가 있었다.
    const same = inboxItemView(item({ one_line_impact: '마진이 표준 대비 4.2%p 낮습니다' }), NOW);
    expect(same.impact).toBeNull();
    const other = inboxItemView(item({ one_line_impact: '오늘 마진이 68,371원 덜 남았습니다' }), NOW);
    expect(other.impact).toBe('오늘 마진이 68,371원 덜 남았습니다');
  });

  it('🔒 빈 문자열은 줄이 아니다', () => {
    const view = inboxItemView(item(), NOW);
    expect(view.impact).toBeNull();
    expect(view.work).toBeNull();
  });

  it('🔒 개발자 문자열은 화면으로 올리지 않는다', () => {
    const view = inboxItemView(
      item({ agent_work_summary: 'durable ManagerCase v4; 실행·완료는 …' }),
      NOW,
    );
    expect(view.work).toBeNull();
  });
});

describe('신뢰도 — 없는 것을 0 으로 그리지 않는다', () => {
  it('있으면 정도와 근거를 한글로 말한다', () => {
    const view = inboxItemView(item(), NOW);
    expect(view.confidence).toContain('높음');
    expect(view.confidence).toMatch(/[가-힣]/);
    // 🔒 내부 값이 그대로 새지 않는다.
    expect(view.confidence).not.toContain('deterministic_rule');
  });

  it('🔴 없으면 줄 자체가 없다 — `0%` 는 "신뢰도 0" 이라는 없는 사실이다', () => {
    expect(inboxItemView(item({ confidence: Number.NaN }), NOW).confidence).toBeNull();
    expect(
      inboxItemView(item({ confidence: undefined as unknown as number }), NOW).confidence,
    ).toBeNull();
  });

  it('🔒 모르는 근거는 감추지 않고 원문을 남긴다', () => {
    const view = inboxItemView(item({ confidence_basis: 'brand_new_basis' }), NOW);
    expect(view.confidence).toContain('brand_new_basis');
  });
});

describe('기한 — 지난 것과 임박한 것을 가른다', () => {
  it('기한이 없으면 줄이 없다', () => {
    expect(inboxItemView(item(), NOW).due).toBeNull();
  });

  it('🔴 지난 기한은 "임박" 이 아니라 "지남" 이다', () => {
    const view = inboxItemView(item({ due_at: '2026-08-25T02:00:00Z' }), NOW);
    expect(view.due?.state).toBe('overdue');
    expect(view.due?.label).toContain('지남');
  });

  it('24시간 안이면 임박이다', () => {
    const view = inboxItemView(item({ due_at: '2026-08-25T09:00:00Z' }), NOW);
    expect(view.due?.state).toBe('soon');
  });

  it('그보다 멀면 임박이 아니다', () => {
    const view = inboxItemView(item({ due_at: '2026-08-27T09:00:00Z' }), NOW);
    expect(view.due?.state).toBe('later');
  });

  it('🔒 읽을 수 없는 기한은 없는 것으로 친다 (Invalid Date 를 화면에 올리지 않는다)', () => {
    expect(inboxItemView(item({ due_at: '언제까지' }), NOW).due).toBeNull();
  });

  it('dueSoonCount 는 지난 것과 임박한 것을 함께 센다', () => {
    const items = [
      item({ id: 'a', due_at: '2026-08-25T02:00:00Z' }), // 지남
      item({ id: 'b', due_at: '2026-08-25T09:00:00Z' }), // 임박
      item({ id: 'c', due_at: '2026-08-29T09:00:00Z' }), // 멀다
      item({ id: 'd' }), // 기한 없음
    ];
    expect(dueSoonCount(items, NOW)).toBe(2);
  });
});

describe('다음 작업 — 누를 곳이 항상 있다', () => {
  it('승인이면 검토함으로 보낸다', () => {
    const view = inboxItemView(
      item({
        next_user_action: {
          kind: 'APPROVE',
          label: '승인하기',
        } as ManagerBriefingItem['next_user_action'],
      }),
      NOW,
    );
    expect(view.action.href).toBe('/notifications/approvals');
    expect(view.action.label).toBe('승인하기');
  });

  it('🔴 나머지는 상세로 — 누를 것이 없는 항목을 만들지 않는다', () => {
    // 실 데이터의 결정 항목은 대부분 `REVIEW` 다. 승인일 때만 버튼을 그리면 확인할
    // 방법이 하나도 없다(2026-08-21 실측 — 3건 전부 버튼 없음).
    const view = inboxItemView(item(), NOW);
    expect(view.action.href).toContain('/cases/');
    expect(view.action.label).toMatch(/[가-힣]/);
  });
});

describe('🔴 접근 이름이 겹치던 자리 (실측 2026-08-30 · e2e:demo)', () => {
  /*
    리뷰 A-21 은 접근 이름에 **행의 주어**를 붙이라고 했고 그 주어를 제목으로 잡았다.
    제목은 유일하지 않다 — `캠페인 기회 검토 필요` 는 매장마다 하나씩 생기는 정상
    자료이고, 매장 둘에서 생기자 `/today`·`/notifications` 에서 이름이 겹쳤다.
  */

  it('같은 제목이라도 매장이 다르면 이름이 다르다', () => {
    const a = caseAccessibleName('캠페인 기회 검토 필요', '수성점');
    const b = caseAccessibleName('캠페인 기회 검토 필요', '칠곡점');
    expect(a).not.toBe(b);
  });

  it('🔒 보이는 글자를 지우지 않고 **붙인다** — WCAG 2.5.3(label in name)', () => {
    const name = caseAccessibleName('캠페인 기회 검토 필요', '수성점', '자세히 보기');
    expect(name).toContain('캠페인 기회 검토 필요');
    expect(name).toContain('자세히 보기');
  });

  it('🔒 행동까지 같아도 매장이 가른다 — 실패했던 조합 그대로', () => {
    const a = caseAccessibleName('캠페인 기회 검토 필요', '수성점', '자세히 보기');
    const b = caseAccessibleName('캠페인 기회 검토 필요', '칠곡점', '자세히 보기');
    expect(a).not.toBe(b);
  });

  it('🔒 양성 대조 — 매장까지 같으면 여전히 같다 (헬퍼가 난수를 섞지 않는다)', () => {
    // 같은 사건을 두 번 그리면 같은 이름이어야 한다. 여기서 달라지면 이 헬퍼는
    // 중복을 **숨기는** 물건이 되고, 센서는 영원히 초록이 된다.
    expect(caseAccessibleName('제목', '수성점', '자세히 보기')).toBe(
      caseAccessibleName('제목', '수성점', '자세히 보기'),
    );
  });

  it('빈 조각은 버린다 — 구분자만 남은 이름을 만들지 않는다', () => {
    expect(caseAccessibleName('제목', '')).toBe('제목');
    expect(caseAccessibleName('제목', '수성점')).toBe('제목 — 수성점');
  });

  it('🔒 매장 표시 이름은 한 곳이 소유한다 — 두 화면이 다른 말을 하면 안 된다', () => {
    const view = inboxItemView(item(), NOW);
    expect(view.store).toBe(storeDisplayName(item()));
    expect(storeDisplayName(item({ store: null }) as ManagerBriefingItem)).toBe('매장 미지정');
  });
});
