import { summaryOutcome, summaryRejectionCopy } from '@/lib/incident-intake';

/**
 * 사고 화면이 쓰기 전에 정제 요약을 저장하고 참조를 받는 첫 호출.
 *
 * 백엔드는 참조의 형식만 검사하므로 이 호출이 실패하면 사고를 변경하는 호출을 보내지 않는다.
 * 네트워크 예외도 실패 안내로 바꾼다. 예외를 그대로 던지면 눌렀는데 화면에 아무 변화가 없다.
 */
export async function storeIncidentNote(
  storeId: string,
  body: string,
  idempotencyPrefix: string,
): Promise<{ ok: true; ref: string } | { ok: false; text: string }> {
  let outcome;
  try {
    const response = await fetch('/api/redacted-summaries', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({
        storeId,
        purpose: 'incident_summary',
        body: body.trim(),
        idempotencyKey: `${idempotencyPrefix}-${crypto.randomUUID()}`,
      }),
    });
    outcome = summaryOutcome(response.status, await response.json().catch(() => null));
  } catch {
    outcome = { kind: 'failed' as const };
  }
  if (outcome.kind === 'stored') return { ok: true, ref: outcome.ref };
  return {
    ok: false,
    text:
      outcome.kind === 'rejected'
        ? summaryRejectionCopy(outcome.reason)
        : outcome.kind === 'denied'
          ? '이 매장의 사고를 변경할 권한이 없습니다.'
          : outcome.kind === 'gated'
            ? '사고 처리 기능이 아직 열리지 않았습니다.'
            : '기록을 저장하지 못했습니다. 잠시 후 다시 시도해 주세요.',
  };
}
