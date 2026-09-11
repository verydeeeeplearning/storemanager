/**
 * 동의 화면의 **권한 규칙** (PLAN_49 M3 · 데모 `W-CONSENT`).
 *
 * 백엔드 계약(`control_plane.py`, 2026-08-17 실측)을 그대로 옮긴 것이다:
 *
 * | 동작 | 백엔드 규칙 |
 * |---|---|
 * | 목록 | 테넌트 관리자(`owner`·`hq_admin`)는 `subjectId` 생략 시 **테넌트 전체**. 그 외는 본인으로 강제 |
 * | 철회 | `subject_id == actor_id` 인 **본인 기록만**. 점주도 남의 동의는 못 지운다 |
 *
 * 🔒 **BFF 가 권한을 지어내지 않는다.** 목록 범위를 좁히지 않고 넘기는 것은 권한 확대가
 *    아니다 — 관리자 여부는 백엔드가 **독립적으로** 판정한다. 역할 판정을 세션 쪽으로
 *    옮기면 진실이 두 군데가 되고, 한쪽만 바뀌는 날이 온다.
 *
 * 🔒 **철회 버튼을 남의 기록에 달지 않는다.** 달아 두면 누를 때마다 403 이다. 실패하는
 *    버튼은 없는 버튼보다 나쁘다 — 사용자는 자기가 뭔가 잘못했다고 생각한다.
 */

/** BFF 가 상류에 붙일 질의문자열. `null` 이면 붙이지 않는다(= 백엔드가 범위를 정한다). */
export function consentQuery(requestedSubjectId: string | null): string | null {
  const subject = requestedSubjectId?.trim();
  if (!subject) return null;
  return `subjectId=${encodeURIComponent(subject)}`;
}

/** 이 기록을 이 사용자가 철회할 수 있는가. */
export function canRevokeConsent(
  record: { subject_id?: string; status: string },
  viewerId: string | null,
): boolean {
  if (!viewerId || record.status !== 'granted') return false;
  return record.subject_id === viewerId;
}

/**
 * 남의 기록일 때 주체를 어떻게 표시하는가. 본인이면 표시하지 않는다.
 *
 * 🔴 **원시 UUID 가 화면에 그대로 떴다** (리뷰 A-11):
 *    `주체: 00000000-0000-4000-8000-0000000000a1`. 36자 식별자는 사람이 읽을 수 없고,
 *    같은 열의 다른 행(`주체: local-dev-staff`)과 어휘도 갈린다.
 * 🔒 **지우지는 않는다.** 본사가 이 목록으로 하는 일이 *어느 고객의 기록인지 대조하는
 *    것*이라, 통째로 감추면 목록이 쓸모를 잃는다. UUID 모양일 때만 **앞 8자리**로
 *    줄여 사람이 읽고 대조할 수 있게 한다 — 줄인 값도 같은 기록에 대해 늘 같다.
 * ⚠️ UUID 가 아닌 식별자(`local-dev-staff`)는 이미 사람이 읽는 이름이므로 건드리지
 *    않는다. 모양을 안 보고 자르면 뜻이 사라진다.
 */
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function subjectLabel(
  record: { subject_id?: string },
  viewerId: string | null,
): string | null {
  if (!record.subject_id || record.subject_id === viewerId) return null;
  return UUID.test(record.subject_id)
    ? `고객 ${record.subject_id.slice(0, 8)}`
    : record.subject_id;
}
