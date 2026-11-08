/**
 * 점주가 읽는 현재 공개 근무표의 직원 확인 현황 (P71-F022).
 *
 * 🔒 확인 영수증은 '직원이 공개된 내용을 확인했다'는 기록이다. 승인이나 발송 완료 표시로 읽지
 *    않는다. 이전 공개본의 영수증은 서버가 세지 않으므로 이 화면은 센 값을 그대로 보여 준다.
 */

export type AcknowledgementRecipient = {
  readonly staffId: string;
  readonly acknowledged: boolean;
  readonly acknowledgedAt: string | null;
};

export type AcknowledgementStatus = {
  readonly confirmationId: string;
  readonly draftVersion: number;
  readonly acknowledgedCount: number;
  readonly pendingCount: number;
  readonly recipients: readonly AcknowledgementRecipient[];
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

/** 모르는 모양은 `null`. 아직 공개된 근무표가 없으면 서버가 `null` 본문을 주므로 호출부가 구분한다. */
export function parseAcknowledgementStatus(payload: unknown): AcknowledgementStatus | null {
  const body = record(payload);
  if (!body) return null;
  const confirmationId = body.confirmation_id;
  const draftVersion = body.draft_version;
  const acknowledged = body.acknowledged_count;
  const pending = body.pending_count;
  if (
    typeof confirmationId !== 'string' ||
    !Number.isInteger(draftVersion) ||
    !Number.isInteger(acknowledged) ||
    !Number.isInteger(pending) ||
    !Array.isArray(body.recipients)
  ) {
    return null;
  }
  const recipients: AcknowledgementRecipient[] = [];
  for (const raw of body.recipients) {
    const row = record(raw);
    if (!row || typeof row.staff_id !== 'string' || typeof row.acknowledged !== 'boolean') {
      return null;
    }
    recipients.push({
      staffId: row.staff_id,
      acknowledged: row.acknowledged,
      acknowledgedAt: typeof row.acknowledged_at === 'string' ? row.acknowledged_at : null,
    });
  }
  // 센 값이 목록과 맞지 않으면 화면에 그리지 않는다. 숫자만 믿고 누락을 숨기지 않기 위해서다.
  const counted = recipients.filter((row) => row.acknowledged).length;
  if (counted !== acknowledged || recipients.length - counted !== pending) return null;
  return {
    confirmationId,
    draftVersion: draftVersion as number,
    acknowledgedCount: acknowledged as number,
    pendingCount: pending as number,
    recipients,
  };
}
