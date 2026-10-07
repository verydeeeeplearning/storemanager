import { describe, expect, it } from 'vitest';

import { ROLE_LABEL } from './role-label';
import {
  MESSAGE_MAX,
  SUBJECT_MAX,
  inquiryDestination,
  inquiryDraftIssues,
  inquiryOutcome,
  inquiryOutcomeCopy,
  parseInquiryDetail,
  parseInquiryList,
  roleLabel,
  supportCaseId,
} from './support-inquiry';

describe('G3 문의 — 어디로 가는지', () => {
  it('역할별 목적지가 백엔드 `inquiry_target_for` 와 같다', () => {
    // 🔒 목적지 **이름**도 `ROLE_LABEL` 이 정한다 (리뷰 F-04). 종전에는 이 파일이
    //    자기 표를 들고 `본사 · 고객지원` 이라 불러, 같은 사람이 화면마다 달랐다.
    expect(inquiryDestination('staff')).toBe(ROLE_LABEL.store_manager);
    expect(inquiryDestination('store_manager')).toBe(ROLE_LABEL.hq_admin);
    expect(inquiryDestination('owner')).toBe(ROLE_LABEL.hq_admin);
  });

  it('🔒 모르는 역할의 목적지를 지어내지 않는다', () => {
    // 지어내면 "본사로 갑니다" 라고 말해 놓고 서버는 다른 곳에 보내는 상태가 된다.
    expect(inquiryDestination('auditor')).toBeNull();
    expect(inquiryDestination('')).toBeNull();
  });

  it('모르는 역할 라벨은 원문 그대로 — 빈 문자열로 접지 않는다', () => {
    // ⚠️ 종전 탐침은 `auditor` 였는데 그 값은 이제 **아는 역할**이다 — 아는 값으로
    //    fallback 을 재면 검사가 조용히 무력해진다([[mutation-instrument-lies]]).
    expect(roleLabel('nonexistent_role')).toBe('nonexistent_role');
    expect(roleLabel('staff')).toBe(ROLE_LABEL.staff);
  });

  it('사건번호와 legacy UUID 링크만 통과시킨다', () => {
    expect(supportCaseId('SUP-ABCDEF123456')).toBe('SUP-ABCDEF123456');
    expect(supportCaseId('sup-abcdef123456')).toBe('SUP-ABCDEF123456');
    expect(supportCaseId('not-a-case')).toBeNull();
  });
});

describe('G3 문의 — 제출 가능 판정', () => {
  it('제목·내용이 모두 있으면 통과', () => {
    expect(inquiryDraftIssues({ subject: '근태 정정', message: '어제 퇴근이 안 찍혔어요' })).toEqual([]);
  });

  it('🔒 공백만 넣은 것은 빈 것이다 — 백엔드가 `strip()` 후 422 를 준다', () => {
    const issues = inquiryDraftIssues({ subject: '   ', message: '\n\t ' });
    expect(issues).toHaveLength(2);
    expect(issues[0]).toContain('제목');
    expect(issues[1]).toContain('문의 내용');
  });

  it('길이 상한을 넘기면 서버 왕복 전에 막는다', () => {
    expect(inquiryDraftIssues({ subject: 'a'.repeat(SUBJECT_MAX + 1), message: 'x' })[0]).toContain(
      String(SUBJECT_MAX),
    );
    expect(inquiryDraftIssues({ subject: 'x', message: 'a'.repeat(MESSAGE_MAX + 1) })[0]).toContain(
      String(MESSAGE_MAX),
    );
  });

  it('상한 정확히는 통과한다 — 경계에서 한 글자를 잃지 않는다', () => {
    expect(
      inquiryDraftIssues({ subject: 'a'.repeat(SUBJECT_MAX), message: 'b'.repeat(MESSAGE_MAX) }),
    ).toEqual([]);
  });
});

describe('G3 문의 — 목록 파싱', () => {
  const payload = {
    status: 'ok',
    items: [
      {
        id: 'i-1',
        subject: '근태 정정 절차',
        actor_id: 'me',
        from_role: 'staff',
        to_role: 'store_manager',
        created_at: '2026-08-17T00:00:00Z',
      },
      { id: 'i-2', subject: '직원이 올린 문의', actor_id: 'other', from_role: 'staff', to_role: 'store_manager' },
    ],
  };

  it('내가 보낸 것과 받은 것을 구분한다', () => {
    const threads = parseInquiryList(payload, 'me');
    expect(threads).not.toBeNull();
    expect(threads!.map((t) => t.mine)).toEqual([true, false]);
  });

  it('🔒 `actorId` 를 모르면 "내 것" 이라고 말하지 않는다', () => {
    expect(parseInquiryList(payload, null)!.every((t) => !t.mine)).toBe(true);
  });

  it('🔒 모르는 모양은 `null` — 빈 배열이 아니다', () => {
    // 빈 배열로 접으면 파싱 실패가 "문의가 없습니다" 로 보이고, 사용자는 자기가 보낸
    // 문의가 사라졌다고 생각한다.
    expect(parseInquiryList(null, 'me')).toBeNull();
    expect(parseInquiryList({ status: 'ok' }, 'me')).toBeNull();
    expect(parseInquiryList('nope', 'me')).toBeNull();
  });

  it('빈 목록은 성공이다', () => {
    expect(parseInquiryList({ status: 'ok', items: [] }, 'me')).toEqual([]);
  });

  it('id·subject 없는 행은 버린다 — 빈 카드를 그리지 않는다', () => {
    expect(parseInquiryList({ items: [{ id: 'x' }, { subject: 'y' }, {}] }, 'me')).toEqual([]);
  });

  it('상세는 사건 메타와 메시지 이력을 함께 파싱한다', () => {
    const detail = parseInquiryDetail({
      item: {
        id: 'i-1',
        case_number: 'SUP-ABCDEF123456',
        subject: '근태 정정 절차',
        actor_id: 'me',
        from_role: 'staff',
        to_role: 'store_manager',
        status: 'answered',
        version: 3,
        messages: [{ id: 'm-1', actor_id: 'me', body: '확인해 주세요.' }],
      },
    }, 'me');
    expect(detail?.thread.caseNumber).toBe('SUP-ABCDEF123456');
    expect(detail?.thread.status).toBe('answered');
    expect(detail?.messages[0].body).toBe('확인해 주세요.');
  });

  it('상세 모양이 깨지면 빈 이력으로 접지 않는다', () => {
    expect(parseInquiryDetail({ item: { id: 'i-1', subject: 'x', messages: [{}] } }, 'me')).toBeNull();
  });
});

describe('G3 문의 — 제출 결과', () => {
  it.each([null, {}, { item: {} }, { item: { id: 'not-a-case', case_number: 'SUP-ABCDEF123456', to_role: 'hq_admin' } }, { item: { id: '00000000-0000-4000-8000-000000000011', to_role: 'hq_admin' } }, { item: { id: '00000000-0000-4000-8000-000000000011', case_number: 'SUP-ABCDEF123456' } }])('does not confirm success without a complete durable receipt: %j', (payload) => {
    expect(inquiryOutcome(201, payload).kind).toBe('unconfirmed');
  });

  it('201 은 접수다', () => {
    expect(inquiryOutcome(201, { status: 'created', item: { id: '00000000-0000-4000-8000-000000000011', case_number: 'SUP-ABCDEF123456', to_role: 'hq_admin' } })).toEqual({
      kind: 'sent',
      id: '00000000-0000-4000-8000-000000000011',
      caseNumber: 'SUP-ABCDEF123456',
      toRole: 'hq_admin',
    });
  });

  it('🔒 403 은 재시도로 낫지 않는다 — 이 화면은 막힌 사용자의 출구다', () => {
    const outcome = inquiryOutcome(403, { detail: 'forbidden' });
    expect(outcome.kind).toBe('denied');
    expect(inquiryOutcomeCopy(outcome).retryable).toBe(false);
  });

  it('422 는 서버가 준 사유를 그대로 보여 준다', () => {
    const outcome = inquiryOutcome(422, { detail: '매장을 선택해 주세요.' });
    expect(outcome).toEqual({ kind: 'invalid', detail: '매장을 선택해 주세요.' });
    expect(inquiryOutcomeCopy(outcome).text).toBe('매장을 선택해 주세요.');
  });

  it('🔒 기능 게이트(503+featureFlag)는 영구 차단이지 장애가 아니다', () => {
    const gated = inquiryOutcome(503, { featureFlag: 'F0X', detail: 'feature_disabled' });
    expect(gated.kind).toBe('gated');
    expect(inquiryOutcomeCopy(gated).retryable).toBe(false);
    // 플래그 신호가 없는 503 은 그냥 장애다 — 상태 코드만으로 접지 않는다.
    const plain = inquiryOutcome(503, { detail: 'upstream down' });
    expect(plain.kind).toBe('failed');
    expect(inquiryOutcomeCopy(plain).retryable).toBe(true);
  });

  it('401 은 재로그인이다', () => {
    expect(inquiryOutcome(401, {}).kind).toBe('signed_out');
    expect(inquiryOutcomeCopy({ kind: 'signed_out' }).retryable).toBe(false);
  });

  it('🔒 재시도를 권하는 문구는 `retryable` 이 참일 때뿐이다', () => {
    // 두 신호가 반대를 가리키면 사용자는 문구를 믿는다.
    for (const kind of ['sent', 'denied', 'signed_out'] as const) {
      const copy = inquiryOutcomeCopy(
        kind === 'sent' ? { kind, id: '00000000-0000-4000-8000-000000000011', caseNumber: 'SUP-ABCDEF123456', toRole: 'hq_admin' } : { kind },
      );
      expect(copy.retryable).toBe(false);
      expect(copy.text).not.toContain('잠시 후');
    }
    expect(inquiryOutcomeCopy({ kind: 'failed' }).text).toContain('잠시 후');
  });
  it('promises a visible intake record rather than a future answer', () => {
    const copy = inquiryOutcomeCopy({ kind: 'sent', id: '00000000-0000-4000-8000-000000000011', caseNumber: 'SUP-ABCDEF123456', toRole: 'hq_admin' });
    expect(copy.text).toContain('접수 기록과 처리 상태');
    expect(copy.text).not.toContain('답변');
  });
});
