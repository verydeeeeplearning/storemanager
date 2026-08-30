'use client';

import { useCallback, useState } from 'react';

import {
  writeCopy,
  writeOutcome,
  type WriteEnvelope,
  type WriteOutcome,
  type WriteSubject,
} from '@/lib/write-action';

/**
 * 쓰기 화면 열 장이 **똑같이 짜던 그 열다섯 줄** (PLAN_54 x1).
 *
 * ## 무엇을 모았나
 *
 * 각 화면은 `Phase` 유니온을 따로 선언하고, `fetch` 를 손으로 조립하고, 응답을
 * `writeOutcome` 에 넘기고, 실패면 `writeCopy` 로 문장을 만들고, `catch` 에 자기만의
 * 문장을 하나 더 적었다. 열 번 적힌 그 뼈대에서 **다른 것은 성공했을 때 무엇을 하느냐뿐**
 * 이었다 — `router.refresh()` 냐, `router.push()` 냐, 입력을 비우느냐.
 *
 * 🔒 그래서 **성공은 훅이 처리하지 않는다.** `send` 는 결과와 본문을 돌려주고, 화면이
 *    성공을 처리한다. 성공까지 훅이 삼키면 "여기서 어디로 가는가" 가 화면에서 사라지고,
 *    그것은 이 레포가 준비실에서 겪은 *"만들어지는데 들어갈 수 없는 방"* 을 다시 부른다.
 *
 * 🔒 훅이 삼키는 것은 **틀리기 쉬운 쪽**이다 — 봉투 고르기, 영구 차단/일시 장애 구분,
 *    네트워크 예외. 셋 다 화면마다 다시 정할 이유가 없고, 실제로 셋 다 화면마다 다르게
 *    틀려 있었다.
 *
 * ⚠️ `catch` 문장도 `writeCopy(failed)` 로 통일된다. 예전에는 화면마다 손으로 적어
 *    ("고객 그룹을 만들지 못했습니다") 주어가 흔들렸다.
 */

export type WritePhase =
  | { readonly kind: 'idle' }
  /** `action` 은 어느 버튼이 눌렸는지 — 여러 버튼이 한 훅을 쓰는 화면이 있다. */
  | { readonly kind: 'sending'; readonly action: string }
  | { readonly kind: 'blocked'; readonly text: string }
  | { readonly kind: 'done'; readonly text: string };

export type WriteResult = {
  readonly outcome: WriteOutcome;
  /** 파싱된 응답 본문. 🔒 성공했을 때 화면이 `case_id` 같은 것을 꺼내 쓴다. */
  readonly payload: unknown;
};

export type WriteRequest = {
  readonly url: string;
  readonly body: unknown;
  /** 이 요청만 봉투가 다를 때. 없으면 훅의 기본 봉투를 쓴다. */
  readonly envelope?: WriteEnvelope;
  readonly action?: string;
  readonly method?: 'POST' | 'PUT' | 'PATCH';
};

export function useWriteAction(defaults: {
  readonly envelope: WriteEnvelope;
  readonly subject: WriteSubject;
}) {
  const [phase, setPhase] = useState<WritePhase>({ kind: 'idle' });

  const send = useCallback(
    async (request: WriteRequest): Promise<WriteResult> => {
      setPhase({ kind: 'sending', action: request.action ?? '' });
      const envelope = request.envelope ?? defaults.envelope;
      try {
        const response = await fetch(request.url, {
          method: request.method ?? 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify(request.body),
        });
        const payload: unknown = await response.json().catch(() => null);
        const outcome = writeOutcome(response.status, payload, envelope);
        if (outcome.kind !== 'applied') {
          setPhase({ kind: 'blocked', text: writeCopy(outcome, defaults.subject) });
        }
        return { outcome, payload };
      } catch {
        // 🔒 네트워크 예외는 **일시 장애**다 — 유일하게 "잠시 후" 가 옳은 경우다.
        const outcome: WriteOutcome = { kind: 'failed' };
        setPhase({ kind: 'blocked', text: writeCopy(outcome, defaults.subject) });
        return { outcome, payload: null };
      }
    },
    [defaults.envelope, defaults.subject],
  );

  /** 성공을 화면의 말로 표시한다. 🔒 문장은 화면이 정한다 — 무엇을 했는지 아는 쪽이다. */
  const finish = useCallback((text: string) => setPhase({ kind: 'done', text }), []);
  /** 보내기 **전에** 막을 때(입력 검증·앞 단계 실패). */
  const block = useCallback((text: string) => setPhase({ kind: 'blocked', text }), []);
  const reset = useCallback(() => setPhase({ kind: 'idle' }), []);

  return {
    phase,
    sending: phase.kind === 'sending',
    /** 화면에 띄울 한 문장(없으면 빈 문자열). `blocked` 와 `done` 을 한 자리로 모은다. */
    notice: phase.kind === 'blocked' || phase.kind === 'done' ? phase.text : '',
    send,
    finish,
    block,
    reset,
  };
}
