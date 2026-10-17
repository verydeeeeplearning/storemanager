/**
 * 직원 본인의 점검 사진 목록 파서 (P71-F016).
 *
 * `GET /v1/operations/manual-checks/mine` 응답을 화면 모양으로 옮긴다.
 *
 * 🔒 판정 코드(`PASS`·`INVALID`·`FAIL`·`received`)는 **번역하지 않고 그대로** 둔다.
 *    번역은 화면이 `judgmentLabel` 로 한 번만 한다(`ops-deep.ts`의 같은 규칙).
 * 🔒 알려진 필드만 옮긴다. 저장소 경로나 URL이 응답에 섞여 와도 화면 모델에는 들어오지 않는다.
 * 🔒 `null`(형식 오류)과 `[]`(제출 없음)를 구별한다. 둘을 같은 빈 화면으로 접으면 직원은
 *    장애를 "아직 아무것도 없음"으로 읽는다.
 */
export type MyManualCheck = {
  id: string;
  manualId: string | null;
  capturedAt: string | null;
  status: string;
  note: string | null;
  judgedAt: string | null;
};

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value !== '' ? value : null;
}

export function parseMyManualChecks(value: unknown): MyManualCheck[] | null {
  if (!record(value) || !Array.isArray(value.items)) return null;
  const items: MyManualCheck[] = [];
  for (const row of value.items) {
    if (!record(row)) return null;
    const id = text(row.id);
    const status = text(row.status);
    if (!id || !status) return null;
    items.push({
      id,
      manualId: text(row.manual_id),
      capturedAt: text(row.captured_at),
      status,
      note: text(row.note),
      judgedAt: text(row.judged_at),
    });
  }
  return items;
}

/** 직원에게 다시 올리라고 요청하는 판정인가. `INVALID`(재확인)만 해당한다. */
export function recheckRequested(status: string): boolean {
  return status === 'INVALID';
}
