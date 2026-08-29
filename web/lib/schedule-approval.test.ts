import { describe, expect, it } from 'vitest';

import {
  approvalRequestBody,
  approvalRequestOutcome,
  executeBefore,
  parseApprovalPreparation,
  RUNTIME_LINKAGE_LABEL,
  type ApprovalPreparation,
} from './schedule-approval';

function payload(overrides: Record<string, unknown> = {}) {
  return {
    id: 'prep-1',
    draft_id: 'draft-1',
    draft_version: 2,
    aggregate_payload_hash: 'a'.repeat(64),
    runtime_linkage_status: 'awaiting_approval',
    runtime_linkage_reason: '',
    usable: true,
    approval_request_id: 'approval-1',
    ...overrides,
  };
}

function preparation(overrides: Partial<ApprovalPreparation> = {}): ApprovalPreparation {
  return {
    id: 'prep-1',
    draftId: 'draft-1',
    draftVersion: 2,
    linkageStatus: 'awaiting_approval',
    linkageReason: '',
    usable: true,
    approvalRequestId: 'approval-1',
    ...overrides,
  };
}

describe('parseApprovalPreparation', () => {
  it('상류가 말한 상태를 그대로 읽는다', () => {
    expect(parseApprovalPreparation(payload())).toEqual(preparation());
  });

  it('🔒 모르는 모양은 null 이다 — 기본값으로 접으면 "요청됐다" 를 근거 없이 말한다', () => {
    expect(parseApprovalPreparation(null)).toBeNull();
    expect(parseApprovalPreparation(payload({ runtime_linkage_status: 'weird' }))).toBeNull();
    expect(parseApprovalPreparation(payload({ usable: 'yes' }))).toBeNull();
    expect(parseApprovalPreparation(payload({ draft_version: '2' }))).toBeNull();
  });

  it('🔒 해시가 계약 모양이 아니면 거부한다 — 검토함에서 누를 수 없는 항목이 된다', () => {
    // 승인 결정 POST 가 64-hex 를 요구한다. 그런 준비를 "요청 완료" 로 그리면 점주는
    // 아무것도 할 수 없는 항목 앞에 선다(`approvals-unhashed` 갈래가 같은 병이다).
    expect(parseApprovalPreparation(payload({ aggregate_payload_hash: null }))).toBeNull();
    expect(parseApprovalPreparation(payload({ aggregate_payload_hash: 'short' }))).toBeNull();
  });
});

describe('executeBefore', () => {
  it('🔒 오프셋을 명시한다 — 없으면 상류가 422 로 거절한다', () => {
    const value = executeBefore(new Date('2026-07-13T00:00:00Z'));
    expect(value).toBe('2026-07-20T00:00:00.000Z');
    expect(/(?:Z|[+-]\d{2}:\d{2})$/.test(value)).toBe(true);
  });

  it('본문은 마감과 멱등키 둘뿐이다 — 채널은 받지 않는다', () => {
    const body = approvalRequestBody({ now: new Date('2026-07-13T00:00:00Z'), idempotencyKey: 'k' });
    expect(Object.keys(body).sort()).toEqual(['execute_before', 'idempotency_key']);
  });
});

describe('approvalRequestOutcome', () => {
  it('🔴 200 이라고 검토함에 올라간 것이 아니다 — 집행 연결이 막히면 그렇게 말한다', () => {
    const outcome = approvalRequestOutcome(
      201,
      preparation({
        linkageStatus: 'blocked',
        // 🔒 **파이썬 리터럴 그대로**다(`schedules.py`). 종전 픽스처는 `; no runtime run
        //    was created` 를 잘라 적고 있어서, 번역 표와 대조하는 순간 어긋났다 — 픽스처가
        //    실물보다 관대하면 그 테스트는 아무것도 지키지 않는다.
        linkageReason: 'kakao_alimtalk connector is not bound; no runtime run was created',
        usable: false,
      }),
    );
    expect(outcome.kind).toBe('blocked');
    expect(outcome.message).toContain('실행이 막혀 있음');
    // 🔴 종전에는 영문 진단이 **그대로** 나갔다. 지원이 원인을 가르는 데 이 한 줄이
    //    필요한 것은 맞지만, 같은 문장을 점주도 읽는다 — 한글이면 둘 다 읽는다.
    expect(outcome.message).toContain('알림톡 연결이 아직 등록되지 않아');
    expect(outcome.message).not.toMatch(/[A-Za-z]{2,}/);
    expect(outcome.message).toContain('나타나지 않을 수 있습니다');
  });

  it('🔒 성공해도 "확정했습니다" 라고 쓰지 않는다', () => {
    const outcome = approvalRequestOutcome(201, preparation());
    expect(outcome.kind).toBe('awaiting');
    expect(outcome.message).toContain('승인 검토함에 올라갔습니다');
    expect(outcome.message).toContain('거기서 승인해야 일어납니다');
    expect(outcome.message).not.toContain('확정했습니다');
  });

  it('🔴 `queued` 는 검토함에 올라간 것이 **아니다**', () => {
    // 상류 상태 문구가 직접 말한다: "frozen LangGraph run is queued;
    // **approval and outbox do not exist yet**". 검토함을 열면 아무것도 없다.
    const outcome = approvalRequestOutcome(
      201,
      preparation({
        linkageStatus: 'queued',
        linkageReason: 'frozen LangGraph run is queued; approval and outbox do not exist yet',
      }),
    );
    expect(outcome.kind).toBe('queued');
    expect(outcome.message).toContain('아직 승인 검토함에는 올라가지 않았습니다');
    expect(outcome.message).not.toContain('올라갔습니다');
    // 🔒 상류 진단은 **한글로 옮겨서** 실어 준다 — 지원이 이 한 줄로 원인을 가르는 것은
    //    그대로이고, 점주도 같은 문장을 읽을 수 있게 됐다(2026-08-27).
    expect(outcome.message).toContain('승인 항목은 아직 만들어지지 않았습니다');
    expect(outcome.message).not.toMatch(/[A-Za-z]{2,}/);
    // 🔴 **약속하지 않는다.** 자동 처리 경로가 끊긴 동안 "처리된 뒤에 나타납니다" 는
    //    지켜지지 않을 약속이다.
    expect(outcome.message).not.toContain('처리된 뒤에 나타납니다');
    expect(outcome.message).toContain('자동 처리가 아직 열리지 않은 것입니다');
  });

  it('🔴 `unavailable` 도 영구 차단이다 — "잠시 뒤" 라고 하지 않는다', () => {
    // 이 배포에 그 capability 의 런타임 아티팩트가 없다는 뜻이라 기다려도 열리지 않는다.
    const outcome = approvalRequestOutcome(
      201,
      preparation({
        linkageStatus: 'unavailable',
        linkageReason:
          'deployment has no runtime artifact for this capability; '
          + 'the request is recorded but nothing will execute it',
      }),
    );
    expect(outcome.kind).toBe('blocked');
    expect(outcome.message).toContain('실행 연결 없음');
    expect(outcome.message).toContain('실행할 배포본이 아직 없습니다');
    expect(outcome.message).not.toMatch(/[A-Za-z]{2,}/);
    expect(outcome.message).not.toContain('잠시 뒤');
  });

  it('🔒 409 는 낡음이다 — 다시 누르라고 하지 않는다', () => {
    expect(approvalRequestOutcome(409, null).kind).toBe('stale');
    expect(approvalRequestOutcome(409, null).message).toContain('새로 고친 뒤');
  });

  it('권한 없음과 장애를 가른다', () => {
    expect(approvalRequestOutcome(403, null).kind).toBe('denied');
    expect(approvalRequestOutcome(500, null).kind).toBe('failed');
    // 🔒 200 인데 못 읽었으면 성공이 아니다 — 무엇이 됐는지 말할 수 없다.
    expect(approvalRequestOutcome(201, null).kind).toBe('failed');
  });
});

describe('RUNTIME_LINKAGE_LABEL', () => {
  it('🔒 상류 어휘 10종을 전부 번역한다 — 빠지면 영문 은어가 한 줄 샌다', () => {
    // 값 대조의 정본은 `test_contract_enum_label_parity` 다(여기는 개수만 본다).
    expect(Object.keys(RUNTIME_LINKAGE_LABEL)).toHaveLength(10);
  });
});
