/**
 * 대화 표면 전송 계층 (PLAN_55 Phase 5.C · SPEC_에이전트_대화표면_v2 §5·§11).
 *
 * 🔒 **결과는 3상태다.** `ok` · `gated`(플래그 꺼짐, 영원히) · `unavailable`(일시 장애).
 *    앞의 둘을 접으면 *"잠시 후 다시 시도해 주세요"* 가 나가는데 **그 잠시 후는 오지
 *    않는다** — 점주는 되지 않는 새로고침을 반복하게 된다.
 *
 * 🔒 **응답 4유형을 여기서 좁히지 않는다.** `kind` 가 모르는 값이면 통째로 버린다 —
 *    화면이 네 유형을 다르게 그리는데 다섯 번째가 섞이면 어느 모양으로도 안 그려진다.
 */

import { gateFlagOf, gatedFeatureNotice } from '@/lib/feature-flags';

export const ANSWER_KINDS = ['answer', 'proposal', 'refusal', 'unknown'] as const;
export type AnswerKind = (typeof ANSWER_KINDS)[number];

export type EvidenceColumn = { label: string; numeric: boolean };
export type EvidenceTable = {
  columns: EvidenceColumn[];
  rows: string[][];
  highlightRow: number | null;
};
export type EvidenceLink = { label: string; href: string };
export type Evidence = {
  kind: 'rows' | 'computation';
  summary: string;
  method: string | null;
  table: EvidenceTable | null;
  links: EvidenceLink[];
};

export type AssistantAnswer = {
  kind: AnswerKind;
  text: string;
  evidence: Evidence | null;
  approvalRequestId: string | null;
  refusalReason: string | null;
};

export type AssistantResult =
  | { state: 'ok'; answer: AssistantAnswer }
  | { state: 'gated'; notice: string }
  | { state: 'unavailable'; notice: string };

const GENERIC_FAILURE = '지금은 답을 가져오지 못했어요. 잠시 후 다시 시도해 주세요.';

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

function parseColumns(value: unknown): EvidenceColumn[] | null {
  if (!Array.isArray(value) || value.length === 0) return null;
  const columns: EvidenceColumn[] = [];
  for (const raw of value) {
    if (!isRecord(raw) || typeof raw.label !== 'string') return null;
    columns.push({ label: raw.label, numeric: raw.numeric === true });
  }
  return columns;
}

function parseTable(value: unknown): EvidenceTable | null {
  if (!isRecord(value)) return null;
  const columns = parseColumns(value.columns);
  if (!columns || !Array.isArray(value.rows)) return null;
  const rows: string[][] = [];
  for (const raw of value.rows) {
    // 🔒 폭이 어긋난 행은 **버린다.** 그대로 그리면 렌더에는 성공하고 값이 옆 칸에
    //    들어간다 — 틀린 숫자가 맞는 모양으로 보이는 것이 가장 나쁘다.
    if (!Array.isArray(raw) || raw.length !== columns.length) return null;
    if (!raw.every((cell) => typeof cell === 'string')) return null;
    rows.push(raw as string[]);
  }
  const highlight = value.highlightRow;
  const highlightRow =
    typeof highlight === 'number' && highlight >= 0 && highlight < rows.length ? highlight : null;
  return { columns, rows, highlightRow };
}

function parseLinks(value: unknown): EvidenceLink[] {
  if (!Array.isArray(value)) return [];
  const links: EvidenceLink[] = [];
  for (const raw of value) {
    if (!isRecord(raw)) continue;
    // 🔒 **내부 경로만 받는다.** 상류가 준 문자열을 그대로 `href` 에 꽂으면 근거 링크가
    //    외부 사이트로 나가는 통로가 된다.
    if (typeof raw.label !== 'string' || typeof raw.href !== 'string') continue;
    if (!raw.href.startsWith('/') || raw.href.startsWith('//')) continue;
    links.push({ label: raw.label, href: raw.href });
  }
  return links;
}

function parseEvidence(value: unknown): Evidence | null {
  if (!isRecord(value)) return null;
  if (value.kind !== 'rows' && value.kind !== 'computation') return null;
  if (typeof value.summary !== 'string') return null;
  const table = parseTable(value.table);
  const method = typeof value.method === 'string' ? value.method : null;
  // 🔒 계산 근거인데 계산식이나 표가 없으면 **근거가 아니다**(SPEC v2 §6). 반쪽을
  //    그리면 접힌 화살표만 남고 점주는 그것을 고장으로 읽는다.
  if (value.kind === 'computation' && (!method || !table)) return null;
  return { kind: value.kind, summary: value.summary, method, table, links: parseLinks(value.links) };
}

export function parseAnswer(payload: unknown): AssistantAnswer | null {
  if (!isRecord(payload)) return null;
  const kind = payload.kind;
  if (typeof kind !== 'string' || !ANSWER_KINDS.includes(kind as AnswerKind)) return null;
  if (typeof payload.text !== 'string' || payload.text.trim() === '') return null;
  const approvalRequestId =
    typeof payload.approvalRequestId === 'string' ? payload.approvalRequestId : null;
  // 🔒 제안인데 승인 행이 없으면 버린다 — *"승인 대기 1건을 만들었어요"* 는 그 행이
  //    실재할 때만 참이고, 없으면 아무 일도 안 일어나고 아무도 모른다.
  if (kind === 'proposal' && !approvalRequestId) return null;
  return {
    kind: kind as AnswerKind,
    text: payload.text,
    evidence: parseEvidence(payload.evidence),
    approvalRequestId,
    refusalReason: typeof payload.refusalReason === 'string' ? payload.refusalReason : null,
  };
}

/** 응답 하나를 3상태로 분류한다. 🔒 status 만 보지 않는다 — 본문의 명시 신호를 읽는다. */
export function classifyResponse(status: number, payload: unknown): AssistantResult {
  const flag = gateFlagOf(payload);
  if (flag !== undefined) return { state: 'gated', notice: gatedFeatureNotice(flag) };
  if (status >= 200 && status < 300) {
    const answer = parseAnswer(payload);
    if (answer) return { state: 'ok', answer };
    return { state: 'unavailable', notice: GENERIC_FAILURE };
  }
  if (status === 401 || status === 403) {
    return { state: 'unavailable', notice: '다시 로그인한 뒤 물어봐 주세요.' };
  }
  return { state: 'unavailable', notice: GENERIC_FAILURE };
}

export async function askAssistant(
  message: string,
  screenContext?: string,
  signal?: AbortSignal,
): Promise<AssistantResult> {
  let response: Response;
  try {
    response = await fetch('/api/assistant/conversation', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(screenContext ? { message, screenContext } : { message }),
      signal,
    });
  } catch {
    return { state: 'unavailable', notice: GENERIC_FAILURE };
  }
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }
  return classifyResponse(response.status, payload);
}
