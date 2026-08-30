import { describe, expect, it } from 'vitest';

import { classifyResponse, parseAnswer } from './assistant-transport';

const CALC = {
  kind: 'computation',
  summary: '매장 12곳 공헌이익률 비교',
  method: '공헌이익률 = (매출 − 직접원가) ÷ 매출',
  table: {
    columns: [
      { label: '매장', numeric: false },
      { label: '공헌이익률', numeric: true },
    ],
    rows: [
      ['칠곡점', '63.1%'],
      ['남천점', '67.3%'],
    ],
    highlightRow: 0,
  },
  links: [{ label: '마진 분석', href: '/store/margin' }],
};

const ANSWER = { kind: 'answer', text: '63.1% 입니다', evidence: CALC, approvalRequestId: null, refusalReason: null };

describe('3상태 판별', () => {
  it('플래그가 꺼진 것을 일시 장애로 접지 않는다', () => {
    // 🔒 이걸 접으면 "잠시 후 다시"가 나가는데 그 잠시 후는 오지 않는다.
    const result = classifyResponse(503, {
      code: 'manager_upstream_feature_disabled',
      featureFlag: 'ASSISTANT_CONVERSATION',
    });
    expect(result.state).toBe('gated');
    expect(result.state === 'gated' && result.notice).toContain('무엇이든 물어보기');
  });

  it('게이트가 아닌 503 은 일시 장애다', () => {
    // 🔒 503 전체를 게이트로 접으면 진짜 장애가 "준비 중"으로 위장된다.
    expect(classifyResponse(503, { code: 'manager_upstream_not_configured' }).state).toBe(
      'unavailable',
    );
  });

  it('401 은 재로그인 안내다 — 일반 문구로 뭉치지 않는다', () => {
    const result = classifyResponse(401, { code: 'manager_upstream_401' });
    expect(result.state === 'unavailable' && result.notice).toContain('로그인');
  });

  it('200 + 정상 본문은 ok 다', () => {
    const result = classifyResponse(200, ANSWER);
    expect(result.state).toBe('ok');
    expect(result.state === 'ok' && result.answer.evidence?.method).toBeTruthy();
  });

  it('200 인데 본문이 깨졌으면 ok 가 아니다', () => {
    // 200 이라는 이유로 빈 카드를 그리면 점주는 그것을 "답이 없다"로 읽는다.
    expect(classifyResponse(200, { kind: 'answer' }).state).toBe('unavailable');
  });
});

describe('본문 파싱 — 반쪽짜리 근거를 그리지 않는다', () => {
  it('모르는 kind 는 버린다', () => {
    // 화면이 네 유형을 다르게 그리는데 다섯 번째가 섞이면 어느 모양으로도 안 그려진다.
    expect(parseAnswer({ ...ANSWER, kind: 'chitchat' })).toBeNull();
  });

  it('승인 행 없는 제안은 버린다', () => {
    // 🔴 "승인 대기 1건을 만들었어요"는 그 행이 실재할 때만 참이다.
    expect(parseAnswer({ ...ANSWER, kind: 'proposal', approvalRequestId: null })).toBeNull();
  });

  it('승인 행이 있는 제안은 통과한다', () => {
    // 🔒 양성 대조 — 위 금지가 제안을 통째로 막고 있지 않다.
    expect(parseAnswer({ ...ANSWER, kind: 'proposal', approvalRequestId: 'ap-1' })).not.toBeNull();
  });

  it('계산식 없는 계산 근거는 근거가 아니다', () => {
    const answer = parseAnswer({ ...ANSWER, evidence: { ...CALC, method: null } });
    expect(answer?.evidence).toBeNull();
    expect(answer?.text).toBe('63.1% 입니다');
  });

  it('열 수가 어긋난 행이 있으면 표를 통째로 버린다', () => {
    // 🔴 그대로 그리면 렌더에 성공하고 **값이 옆 칸에 들어간다**.
    const broken = { ...CALC, table: { ...CALC.table, rows: [['칠곡점']] } };
    expect(parseAnswer({ ...ANSWER, evidence: broken })?.evidence).toBeNull();
  });

  it('표 밖을 가리키는 highlightRow 는 무시한다', () => {
    const answer = parseAnswer({
      ...ANSWER,
      evidence: { ...CALC, table: { ...CALC.table, highlightRow: 9 } },
    });
    expect(answer?.evidence?.table?.highlightRow).toBeNull();
  });

  it('외부 링크는 근거로 받지 않는다', () => {
    // 🔒 상류 문자열을 그대로 href 에 꽂으면 근거 링크가 바깥으로 나가는 통로가 된다.
    const evidence = {
      ...CALC,
      kind: 'rows',
      method: null,
      table: null,
      links: [
        { label: '외부', href: 'https://evil.example/x' },
        { label: '프로토콜 상대', href: '//evil.example' },
        { label: '마진 분석', href: '/store/margin' },
      ],
    };
    const links = parseAnswer({ ...ANSWER, evidence })?.evidence?.links ?? [];
    expect(links.map((link) => link.href)).toEqual(['/store/margin']);
  });

  it('네 유형이 전부 통과할 수 있다', () => {
    // 🔒 양성 대조 — 금지만 걸고 허용을 안 재면 전부 막아 놓고도 초록이다.
    const kinds = [
      parseAnswer(ANSWER),
      parseAnswer({ ...ANSWER, kind: 'proposal', approvalRequestId: 'ap-1' }),
      parseAnswer({ ...ANSWER, kind: 'refusal', evidence: null, refusalReason: 'out_of_scope' }),
      parseAnswer({ ...ANSWER, kind: 'unknown', evidence: null }),
    ].map((answer) => answer?.kind);
    expect(kinds).toEqual(['answer', 'proposal', 'refusal', 'unknown']);
  });
});
