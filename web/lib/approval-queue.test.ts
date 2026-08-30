import { describe, expect, it } from 'vitest';

import {
  decidability,
  decisionLabels,
  parseApprovalQueue,
  type ApprovalItem,
} from './approval-queue';

/**
 * 승인 검토함의 판정 규칙 (PLAN_49 M4 잔여 — 새 셸 승인 표면).
 *
 * 🔒 **여기서 고정하는 핵심은 "누르면 반드시 실패하는 버튼"이 없다는 것이다.**
 *    `pending_writes.preview_hash` 는 `NULL` 허용인데(`0015_phase2_platform.sql:321`)
 *    목록 질의가 NULL 을 걸러내지 않는다 — 런타임 승인 쪽만 `preview_ref IS NOT NULL`
 *    같은 조건을 건다. 그래서 해시 없는 제안이 검토함에 뜨고, 결정 POST 는
 *    `^[0-9a-f]{64}$` 를 요구하므로 **100% 422** 가 된다. 그 422 의 문구는
 *    "요청 형식이 올바르지 않습니다" 라 서버 데이터 문제를 사용자 입력 탓으로 돌린다.
 */

function proposal(overrides: Partial<Record<string, unknown>> = {}): Record<string, unknown> {
  return {
    id: 'proposal:aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
    kind: 'proposal',
    store_name: '성수점',
    target_kind: '근무표',
    action_preview: '다음 주 근무표 확정',
    action_risk_tier: 'R2',
    preview_hash: 'a'.repeat(64),
    ...overrides,
  };
}

function runApproval(overrides: Partial<Record<string, unknown>> = {}): Record<string, unknown> {
  return {
    id: 'approval:bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb',
    kind: 'run',
    store_name: '성수점',
    target_kind: '카카오 캠페인 발송',
    action_preview: '카카오 캠페인 발송',
    action_risk_tier: 'R3',
    preview_hash: 'b'.repeat(64),
    ...overrides,
  };
}

describe('parseApprovalQueue', () => {
  it('정상 응답의 두 종류를 모두 읽는다', () => {
    const parsed = parseApprovalQueue({ status: 'ok', items: [proposal(), runApproval()] });
    expect(parsed).not.toBeNull();
    expect(parsed!.dropped).toBe(0);
    expect(parsed!.items.map((item) => item.kind)).toEqual(['proposal', 'run']);
    expect(parsed!.items[0]!.storeName).toBe('성수점');
    expect(parsed!.items[1]!.riskTier).toBe('R3');
  });

  it('🔒 빈 목록과 깨진 응답이 다르다', () => {
    // 검토할 게 없는 것은 정상 상태다 — 오류로 접으면 점주가 "고장났나" 를 확인하러 간다.
    expect(parseApprovalQueue({ status: 'ok', items: [] })).toEqual({ items: [], dropped: 0 });
    // 봉투 자체가 아니면 아무것도 그리지 않는다. 빈 배열로 뭉개면 "검토할 게 없음"으로 보인다.
    expect(parseApprovalQueue(null)).toBeNull();
    expect(parseApprovalQueue({ status: 'ok' })).toBeNull();
    expect(parseApprovalQueue({ status: 'ok', items: '없음' })).toBeNull();
  });

  it('🔒 해시 없는 항목을 버리지 않고 previewHash=null 로 남긴다', () => {
    // 버리면 점주는 그 제안이 존재하는 줄도 모른다. 보이되 결정만 막는 것이 맞다.
    const parsed = parseApprovalQueue({ items: [proposal({ preview_hash: null })] });
    expect(parsed!.items).toHaveLength(1);
    expect(parsed!.items[0]!.previewHash).toBeNull();
    expect(parsed!.dropped).toBe(0);
  });

  it('🔒 64-hex 가 아닌 해시는 해시 없음과 같이 취급한다', () => {
    // 백엔드 정규식이 `^[0-9a-f]{64}$` 다. 대문자·길이 미달은 전부 422 가 된다.
    for (const bad of ['', 'A'.repeat(64), 'a'.repeat(63), 'a'.repeat(65), 'zz', 12345]) {
      const parsed = parseApprovalQueue({ items: [proposal({ preview_hash: bad })] });
      expect(parsed!.items[0]!.previewHash, `${String(bad)} 는 결정 불가여야 한다`).toBeNull();
    }
  });

  it('🔒 id 접두사와 kind 가 어긋나면 버리고 그 수를 보고한다', () => {
    // 결정 POST 는 **id 접두사**로 경로를 정한다. kind 만 믿고 라벨을 붙이면
    // "실행 없음"이라 적힌 버튼이 실제로는 실행 승인을 보낼 수 있다.
    const parsed = parseApprovalQueue({
      items: [proposal(), proposal({ kind: 'run' }), runApproval({ kind: 'proposal' })],
    });
    expect(parsed!.items).toHaveLength(1);
    expect(parsed!.dropped).toBe(2);
  });

  it('🔒 id 형식이 계약을 벗어나면 버린다', () => {
    const parsed = parseApprovalQueue({
      items: [proposal({ id: 'proposal:not-a-uuid' }), proposal({ id: 'other:aaaa' }), proposal()],
    });
    expect(parsed!.items).toHaveLength(1);
    expect(parsed!.dropped).toBe(2);
  });

  it('빠진 표시 문자열은 지어내지 않고 중립 자리표시자를 쓴다', () => {
    // `action_preview` 는 `diff->>'action'` 이라 NULL 이 될 수 있다.
    const parsed = parseApprovalQueue({
      items: [proposal({ store_name: null, action_preview: null, action_risk_tier: null })],
    });
    const item = parsed!.items[0]!;
    expect(item.storeName).toBe('매장 미지정');
    expect(item.actionPreview).toBe('내용 미기재');
    expect(item.riskTier).toBe('등급 미기재');
  });
});

describe('decidability', () => {
  const base: ApprovalItem = {
    id: 'proposal:aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
    kind: 'proposal',
    storeName: '성수점',
    targetKind: '근무표',
    actionPreview: '다음 주 근무표 확정',
    riskTier: 'R2',
    previewHash: 'a'.repeat(64),
    source: 'product_proposal',
    requiredRole: 'proposal_reviewer',
    createdAt: '2026-08-25T05:00:00Z',
    previewRef: null,
  };

  it('해시가 있으면 결정할 수 있다', () => {
    expect(decidability(base)).toEqual({ ok: true });
  });

  it('🔒 해시가 없으면 막고 이유를 준다 — 눌러서 422 를 받게 두지 않는다', () => {
    const verdict = decidability({ ...base, previewHash: null });
    expect(verdict.ok).toBe(false);
    expect(verdict.ok === false && verdict.reason).toMatch(/근거/);
    // 🔒 사용자 입력 탓으로 읽히는 문구를 쓰지 않는다. 사용자가 입력한 것이 없다.
    expect(verdict.ok === false && verdict.reason).not.toMatch(/형식|올바르지|확인해/);
  });
});

describe('decisionLabels', () => {
  it('🔒 제안은 실행하지 않는다는 것이 라벨과 안내 양쪽에 있다', () => {
    const labels = decisionLabels('proposal');
    expect(labels.approve).toContain('실행 없음');
    expect(labels.reject).toContain('실행 없음');
    expect(labels.note).toContain('실행은 하지 않습니다');
  });

  it('🔒 실행 승인은 재개를 뜻하되 전송 완료를 뜻하지 않는다', () => {
    const labels = decisionLabels('run');
    expect(labels.approve).toContain('실행 승인');
    expect(labels.note).toContain('외부 작업이 전송되지 않습니다');
    // 🔒 "전송했습니다" 로 읽힐 여지를 남기지 않는다.
    expect(labels.note).not.toMatch(/전송됩니다|발송했/);
  });

  it('두 종류의 라벨이 서로 구별된다', () => {
    expect(decisionLabels('proposal').approve).not.toBe(decisionLabels('run').approve);
    expect(decisionLabels('proposal').reject).not.toBe(decisionLabels('run').reject);
  });
});

describe('결정 근거 필드 — 계약이 보내는 것을 버리지 않는다 (PLAN_56 Phase 5)', () => {
  it('🔴 접수 시각·요구 역할·출처·근거 참조를 보존한다', () => {
    /*
      🔴 넷 다 백엔드가 **계속 보내던 것**인데 타입이 빼고 있었다. 타입을 좁히는 것은
         파싱이 아니라 **버리는 것**이고, 그래서 결정 화면에 *"언제부터 기다렸나"* ·
         *"내가 결정할 일이 맞나"* 에 답하는 것이 하나도 없었다.
    */
    const parsed = parseApprovalQueue({
      status: 'ok',
      items: [
        runApproval({
          source: 'runtime_approval',
          required_role: 'owner',
          created_at: '2026-08-25T05:13:13.741609Z',
          preview_ref: 'preview:runtime-campaign',
        }),
      ],
    });

    const entry = parsed?.items[0] as ApprovalItem;
    expect(entry.source).toBe('runtime_approval');
    expect(entry.requiredRole).toBe('owner');
    expect(entry.createdAt).toBe('2026-08-25T05:13:13.741609Z');
    expect(entry.previewRef).toBe('preview:runtime-campaign');
  });

  it('🔒 없는 값은 지어내지 않는다 — 빈칸은 라벨 함수가 말한다', () => {
    // 여기서 "미기재" 를 채우면 같은 사실에 표현이 둘 생긴다(`decisionRoleLabel` 이 임자).
    const parsed = parseApprovalQueue({ status: 'ok', items: [proposal()] });
    const entry = parsed?.items[0] as ApprovalItem;
    expect(entry.source).toBe('');
    expect(entry.requiredRole).toBe('');
    expect(entry.createdAt).toBeNull();
    expect(entry.previewRef).toBeNull();
  });

  it('⚠️ 빈 문자열 `preview_ref` 는 없는 것으로 친다', () => {
    // 백엔드 질의가 `preview_ref <> ''` 를 요구하지만, 제안 쪽 경로에는 그 조건이 없다.
    const parsed = parseApprovalQueue({
      status: 'ok',
      items: [proposal({ preview_ref: '', created_at: '' })],
    });
    const entry = parsed?.items[0] as ApprovalItem;
    expect(entry.previewRef).toBeNull();
    expect(entry.createdAt).toBeNull();
  });
});
