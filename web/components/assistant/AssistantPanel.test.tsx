/**
 * 대화 표면 (PLAN_55 Phase 5.C · SPEC_에이전트_대화표면_v2 §5).
 *
 * 🔴 **지키는 사실: 네 유형이 다르게 보인다.** 유형은 데이터 계약이 아니라 화면 계약이다 —
 *    같은 카드로 그리면 *"승인 대기를 만들었다"* 와 *"확인 못 했다"* 가 같은 무게로 읽힌다.
 *
 * 🔒 그리고 **문구가 하중을 받는다**: 제안 응답이 *"보냈습니다"* 로 읽히면 점주는 이미
 *    나간 줄 알고 승인을 안 누르고, 그러면 아무 일도 안 일어나고 아무도 모른다.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { AssistantPanel } from './AssistantPanel';

afterEach(() => {
  vi.unstubAllGlobals();
});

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

function stub(status: number, body: unknown) {
  const calls: { url: string; body: unknown }[] = [];
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    calls.push({ url, body: JSON.parse(String(init.body)) });
    return { ok: status < 400, status, json: async () => body } as Response;
  });
  return calls;
}

async function open(screenKey = 'store') {
  const result = render(<AssistantPanel screenKey={screenKey} />);
  fireEvent.click(screen.getByRole('button', { name: /어디가 제일|무엇이든/ }));
  await screen.findByRole('complementary', { name: '무엇이든 물어보기' });
  return result;
}

async function ask(question: string) {
  fireEvent.change(screen.getByPlaceholderText('무엇이 궁금하세요?'), {
    target: { value: question },
  });
  fireEvent.click(screen.getByRole('button', { name: '묻기' }));
}

describe('입구 — 셸 크롬', () => {
  it('진입 라벨이 그 화면의 대표 질문이다', () => {
    // 🔒 "AI 에게 물어보기" 같은 라벨은 무엇을 물을 수 있는지 알려 주지 않아
    //    눌러도 빈 입력창 앞에서 멈춘다.
    render(<AssistantPanel screenKey="store" />);
    expect(screen.getByRole('button', { name: /어디가 제일 마진이 나빠요/ })).toBeTruthy();
  });

  it('제안이 없는 화면도 입구는 남는다', () => {
    render(<AssistantPanel screenKey="settings" />);
    expect(screen.getByRole('button', { name: /무엇이든 물어보기/ })).toBeTruthy();
  });

  it('패널은 닫힌 채로 시작한다', () => {
    render(<AssistantPanel screenKey="store" />);
    expect(screen.queryByRole('complementary')).toBeNull();
  });
});

describe('응답 4유형 — 다르게 그린다', () => {
  it('답변은 근거를 접은 채로 낸다', async () => {
    stub(200, { kind: 'answer', text: '63.1% 입니다', evidence: CALC, approvalRequestId: null, refusalReason: null });
    await open();
    await ask('칠곡점 마진');
    await screen.findByText('63.1% 입니다');
    // 🔒 접힌 채로 시작한다 — 표가 펼쳐진 채 나오면 답이 표에 묻힌다.
    expect(screen.queryByRole('table')).toBeNull();
    expect(screen.getByRole('button', { name: /근거/ }).getAttribute('aria-expanded')).toBe('false');
  });

  it('근거를 펼치면 계산식과 표가 함께 나온다', async () => {
    stub(200, { kind: 'answer', text: '63.1% 입니다', evidence: CALC, approvalRequestId: null, refusalReason: null });
    await open();
    await ask('칠곡점 마진');
    await screen.findByText('63.1% 입니다');
    fireEvent.click(screen.getByRole('button', { name: /근거/ }));
    // 🔒 사용자 결정(2026-08-25) — 입력 + **계산식**. 숫자만 보이면 어떻게 나왔는지 모른다.
    expect(await screen.findByText('공헌이익률 = (매출 − 직접원가) ÷ 매출')).toBeTruthy();
    expect(screen.getAllByRole('row')).toHaveLength(3); // 머리 1 + 본문 2
  });

  it('제안은 "보냈습니다"가 아니라 "승인 대기를 만들었어요"다', async () => {
    stub(200, {
      kind: 'proposal',
      text: '재제출을 요청할 준비를 했어요',
      evidence: { kind: 'rows', summary: '3일째 미제출', method: null, table: null, links: [{ label: '점검', href: '/ops' }] },
      approvalRequestId: 'ap-1',
      refusalReason: null,
    });
    await open();
    await ask('재제출 요청해줘');
    expect(await screen.findByText('승인 대기 1건을 만들었어요')).toBeTruthy();
    // 🔴 검토함으로 가는 길이 함께 있어야 한다 — 없으면 만든 행이 어디 있는지 모른다.
    expect(screen.getByRole('link', { name: '검토함에서 승인' }).getAttribute('href')).toBe(
      '/notifications/approvals',
    );
  });

  it('거절과 확인불가는 서로 다른 카드다', async () => {
    stub(200, { kind: 'refusal', text: '그건 제가 답하지 않습니다.', evidence: null, approvalRequestId: null, refusalReason: 'out_of_scope' });
    const { container, unmount } = render(<AssistantPanel screenKey="store" />);
    fireEvent.click(screen.getByRole('button', { name: /어디가 제일/ }));
    await ask('급여 얼마예요');
    await screen.findByText('그건 제가 답하지 않습니다.');
    expect(container.querySelector('.asst-card')?.getAttribute('data-kind')).toBe('refusal');
    unmount();

    stub(200, { kind: 'unknown', text: '지금은 확인이 어려워요.', evidence: null, approvalRequestId: null, refusalReason: null });
    const second = render(<AssistantPanel screenKey="store" />);
    fireEvent.click(screen.getByRole('button', { name: /어디가 제일/ }));
    await ask('뭐라고요');
    await screen.findByText('지금은 확인이 어려워요.');
    expect(second.container.querySelector('.asst-card')?.getAttribute('data-kind')).toBe('unknown');
  });
});

describe('3상태 — 준비 중과 일시 장애를 구별한다', () => {
  it('플래그가 꺼진 것을 "잠시 후 다시"로 안내하지 않는다', async () => {
    // 🔴 그 잠시 후는 오지 않는다 — 점주는 되지 않는 새로고침을 반복하게 된다.
    stub(503, { code: 'manager_upstream_feature_disabled', featureFlag: 'ASSISTANT_CONVERSATION' });
    await open();
    await ask('칠곡점 마진');
    const notice = await screen.findByText(/아직 열리지 않았습니다/);
    expect(notice.textContent).not.toContain('잠시 후');
  });

  it('진짜 장애는 재시도를 안내한다', async () => {
    stub(502, { code: 'manager_upstream_unreachable' });
    await open();
    await ask('칠곡점 마진');
    expect(await screen.findByText(/잠시 후 다시/)).toBeTruthy();
  });
});

describe('질의 표면 — 채팅이 아니다', () => {
  it('제안은 답을 받은 뒤에도 남되 **한 단 낮아진다**', async () => {
    /*
      🔴 v1 은 여기서 *"물으면 사라진다"* 를 단언했다. 그 판본에서는 한 번 물으면 제안이
         영영 사라져 **두 번째 질문의 진입점이 빈 입력창뿐**이었다 — 무엇을 더 물을 수
         있는지 다시 알 방법이 없었다(PLAN_58 A1.6).

      🔒 그렇다고 같은 무게로 두면 방금 받은 답과 경쟁한다. 그래서 사라지는 대신
         `data-compact` 로 내려간다 — 이 단언이 *"남는다"* 와 *"낮아진다"* 를 **둘 다**
         잡아야 한다. 하나만 보면 다음 사람이 나머지 절반을 조용히 되돌린다.
    */
    stub(200, { kind: 'answer', text: '63.1% 입니다', evidence: CALC, approvalRequestId: null, refusalReason: null });
    const { container } = await open();
    expect(screen.getByRole('button', { name: '매장 몇 개예요?' })).toBeTruthy();
    expect(container.querySelector('.asst-chips')?.getAttribute('data-compact')).toBe('false');

    await ask('칠곡점 마진');
    await screen.findByText('63.1% 입니다');

    expect(screen.getByRole('button', { name: '매장 몇 개예요?' })).toBeTruthy();
    expect(container.querySelector('.asst-chips')?.getAttribute('data-compact')).toBe('true');
  });

  it('이전 결과는 접히고 현재 결과만 전체로 보인다', async () => {
    const body = (text: string) => ({ kind: 'answer', text, evidence: CALC, approvalRequestId: null, refusalReason: null });
    let turn = 0;
    vi.stubGlobal('fetch', async () => {
      turn += 1;
      return { ok: true, status: 200, json: async () => body(`답 ${turn}`) } as Response;
    });
    await open();
    await ask('첫 질문');
    await screen.findByText('답 1');
    await ask('둘째 질문');
    await screen.findByText('답 2');

    // 🔒 380px 에 카드가 쌓이면 위계가 뒤집혀 오래된 답이 화면을 먹는다.
    expect(screen.queryByText('답 1')).toBeNull();
    expect(screen.getByRole('button', { name: /이전 질문 1개/ })).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: /이전 질문 1개/ }));
    expect(await screen.findByText('답 1')).toBeTruthy();
  });

  it('전송 중에는 무엇을 하는 중인지 말한다', async () => {
    vi.stubGlobal('fetch', () => new Promise(() => {}));
    await open();
    await ask('칠곡점 마진');
    // 🔒 스피너는 "돌고 있다"만 말한다.
    expect(await screen.findByText(/찾아보는 중/)).toBeTruthy();
  });

  it('빈 질문은 보내지 않는다', async () => {
    const calls = stub(200, { kind: 'answer', text: 'x', evidence: CALC, approvalRequestId: null, refusalReason: null });
    await open();
    fireEvent.change(screen.getByPlaceholderText('무엇이 궁금하세요?'), { target: { value: '   ' } });
    expect(screen.getByRole('button', { name: '묻기' }).hasAttribute('disabled')).toBe(true);
    await waitFor(() => expect(calls).toHaveLength(0));
  });

  it('매장 범위를 본문에 싣지 않는다', async () => {
    // 🔒 브라우저가 조회 범위를 정할 수 있으면 그것은 인가가 아니라 제안이 된다.
    const calls = stub(200, { kind: 'answer', text: 'x', evidence: CALC, approvalRequestId: null, refusalReason: null });
    await open();
    await ask('칠곡점 마진');
    await waitFor(() => expect(calls).toHaveLength(1));
    expect(Object.keys(calls[0].body as object).sort()).toEqual(['message', 'screenContext']);
  });
});
