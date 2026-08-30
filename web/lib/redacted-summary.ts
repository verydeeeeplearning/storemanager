/**
 * 정제 요약 읽기 결과의 **세 상태** (PLAN_54 C1 Phase 5 · PLAN_50 Phase 3.3).
 *
 * 🔴 이 셋을 한 문구로 뭉개면 안 된다 — 이 레포가 반복해 기록한 실수다:
 *
 *   | 상태 | 뜻 | 사용자가 읽어야 할 것 |
 *   |---|---|---|
 *   | `ready` | 저장된 문장이 있다 | 그 문장 |
 *   | `absent` | 참조는 있는데 **저장된 것이 없다** | "요약 없음" — **오류가 아니다** |
 *   | `failed` | 읽지 못했다 | 다시 시도할 수 있다는 안내 |
 *
 * 🔒 `absent` 를 `failed` 로 접으면 **정상 사고가 통째로 고장으로 보인다.** 저장소가
 *    생기기 전 에이전트 경로가 만든 참조는 **전부** dangling 이라(`incidents.py:607` 이
 *    `redacted:{dedupe_key}` 를 문자열로 조합했다), 그 사고들이 몽땅 빨개진다.
 *
 * 🔒 반대로 `failed` 를 `absent` 로 접으면 상류가 죽은 것을 "아직 안 썼네" 로 읽는다.
 */

import { ROLE_LABEL, subjectParticle } from './role-label';

export type RedactedSummaryView =
  | { readonly state: 'ready'; readonly body: string; readonly authorRole: string | null }
  | { readonly state: 'absent' }
  | { readonly state: 'failed'; readonly retryable: boolean };

/** `redacted:<id>` 에서 조회에 쓸 id 만 뗀다. 접두사가 없으면 참조 자체가 아니다. */
export function summaryIdOf(ref: string): string | null {
  if (!ref.startsWith('redacted:')) return null;
  const id = ref.slice('redacted:'.length);
  return id.length > 0 ? id : null;
}

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

/**
 * 응답 → 세 상태.
 *
 * ⚠️ 백엔드는 **없는 요약에도 200 을 준다**(`resolved:false`). 404 로 두면 존재 여부가
 *    상태코드로 새어 나가기 때문이다(PLAN_50 D-4). 그래서 `status` 만 보면 안 되고
 *    **본문의 명시 신호**를 봐야 한다 — 이 레포의 *"영구 차단 ≠ 일시 장애"* 와 같은 규칙이다.
 */
export function parseRedactedSummary(status: number, payload: unknown): RedactedSummaryView {
  if (status !== 200) {
    return { state: 'failed', retryable: status === 429 || status >= 500 };
  }
  const data = record(payload);
  if (!data) return { state: 'failed', retryable: true };
  if (data.resolved !== true) return { state: 'absent' };
  // 🔒 `resolved:true` 인데 본문이 없으면 그건 "요약 없음"이 아니라 **읽지 못한 것**이다.
  //    빈 문자열을 그리면 사용자는 아무 일도 없었다고 읽는다.
  const body = typeof data.body === 'string' ? data.body.trim() : '';
  if (body.length === 0) return { state: 'failed', retryable: false };
  return {
    state: 'ready',
    body,
    authorRole: typeof data.authorRole === 'string' ? data.authorRole : null,
  };
}

/**
 * 작성자 역할 → 사람 말. 매핑에 없으면 **그 줄을 그리지 않는다**(원문 노출보다 낫다).
 *
 * 🔴 **여기에도 표가 한 벌 더 있었다** (리뷰 F-04): `store_manager: '점장이 작성'` ·
 *    `owner: '점주가 작성'`. 같은 사람이 명부에서는 `매니저`, 여기서는 `점장` 이었다.
 * 🔒 **명사만** 단일 출처에서 받고 조사는 계산한다 — 이름을 통일하면서
 *    `매장 관리자이 작성` 이 되면 통일이 틀린 한국어를 낳는다.
 */
export function authorLabel(role: string | null): string | null {
  if (!role) return null;
  const noun = ROLE_LABEL[role];
  return noun ? `${noun}${subjectParticle(noun)} 작성` : null;
}
