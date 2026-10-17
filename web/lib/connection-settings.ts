/**
 * 연결 설정 호출과 결과 분류 (P71-F049 L2). 화면은 이 모듈로만 연결을 추가, 수정, 해제한다.
 *
 * 🔒 **본문에 자격 증명 칸이 없다.** 보내는 값은 매장, 연결 종류, 공급자, 외부 번호(선택),
 *    동의 확인뿐이다. 키, 토큰, 비밀번호를 받는 입력은 이 화면에 없고 BFF 와 백엔드도 거절한다.
 *
 * 🔒 **실패를 한 문장으로 접지 않는다.** 중복, 번호 충돌, 상태 변화, 권한 없음, 입력 오류, 서버
 *    오류는 점주가 해야 할 일이 서로 다르므로 다른 문장으로 말한다.
 */

import type { ConnectorKind } from '@/lib/manager-connection-mutations';

export type SettingsFailure =
  | 'already_exists'
  | 'ref_in_use'
  | 'state_conflict'
  | 'not_found'
  | 'denied'
  | 'invalid'
  | 'unavailable';

export type SettingsResult =
  | { ok: true; outcome: string }
  | { ok: false; reason: SettingsFailure };

export type AddConnectionInput = {
  storeId: string;
  connector: ConnectorKind;
  provider: string;
  externalRef: string;
  consentAcknowledged: boolean;
};

const BASE = '/api/manager/connections';

/** 백엔드 `detail` 코드와 실패 분류의 대응. BFF 가 허용한 세 코드뿐이다. */
const CONFLICT_REASON: Record<string, SettingsFailure> = {
  connection_already_exists: 'already_exists',
  external_ref_in_use: 'ref_in_use',
  connection_state_conflict: 'state_conflict',
};

export function classifyFailure(status: number, payload: unknown): SettingsFailure {
  if (status === 401 || status === 403) return 'denied';
  if (status === 404) return 'not_found';
  if (status === 400 || status === 422) return 'invalid';
  if (status === 409) {
    const detail =
      typeof payload === 'object' && payload !== null
        ? (payload as Record<string, unknown>).detail
        : undefined;
    return (typeof detail === 'string' && CONFLICT_REASON[detail]) || 'state_conflict';
  }
  return 'unavailable';
}

async function send(
  url: string,
  method: 'POST' | 'PATCH',
  body: Record<string, unknown>,
): Promise<SettingsResult> {
  try {
    const response = await fetch(url, {
      method,
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(body),
    });
    const payload: unknown = await response.json().catch(() => null);
    if (!response.ok) return { ok: false, reason: classifyFailure(response.status, payload) };
    const outcome =
      typeof payload === 'object' && payload !== null
        ? (payload as Record<string, unknown>).outcome
        : undefined;
    // 성공 응답의 모양이 틀리면 성공이라고 말하지 않는다.
    return typeof outcome === 'string'
      ? { ok: true, outcome }
      : { ok: false, reason: 'unavailable' };
  } catch {
    return { ok: false, reason: 'unavailable' };
  }
}

export function addConnection(input: AddConnectionInput): Promise<SettingsResult> {
  return send(BASE, 'POST', {
    store_id: input.storeId,
    connector: input.connector,
    provider: input.provider,
    external_ref: input.externalRef.trim() === '' ? null : input.externalRef.trim(),
    consent_acknowledged: input.consentAcknowledged,
  });
}

export function editConnection(
  connector: ConnectorKind,
  connectionId: string,
  externalRef: string,
): Promise<SettingsResult> {
  return send(`${BASE}/${connector}/${connectionId}`, 'PATCH', {
    external_ref: externalRef.trim() === '' ? null : externalRef.trim(),
  });
}

export function revokeConnection(
  connector: ConnectorKind,
  connectionId: string,
): Promise<SettingsResult> {
  return send(`${BASE}/${connector}/${connectionId}/revoke`, 'POST', { confirmed: true });
}

export const FAILURE_TEXT: Record<SettingsFailure, string> = {
  already_exists: '이 매장에는 같은 공급자의 연결이 이미 있습니다. 목록에서 확인해 주세요.',
  ref_in_use: '같은 번호를 다른 매장이 이미 쓰고 있습니다. 번호를 확인해 주세요.',
  state_conflict:
    '연결 상태가 바뀌어 처리하지 못했습니다. 목록을 새로 불러온 뒤 다시 시도해 주세요.',
  not_found: '연결을 찾을 수 없습니다. 목록을 새로 불러와 주세요.',
  denied: '이 계정은 연결을 바꿀 수 없습니다. 점주나 본사 관리자 계정으로 시도해 주세요.',
  invalid: '입력한 내용을 확인한 뒤 다시 시도해 주세요.',
  unavailable: '요청을 처리하지 못했습니다. 잠시 뒤 다시 시도해 주세요.',
};

const SUCCESS_TEXT: Record<string, string> = {
  created:
    '연결을 요청했습니다. 공급자 승인과 자격 확인을 기다리는 상태이며, 아직 자료를 받지 않습니다.',
  reconnected: '연결을 다시 요청했습니다. 자격을 다시 확인하기 전에는 자료를 받지 않습니다.',
  updated: '번호를 저장했습니다. 확인이 끝난 연결이었다면 다시 확인할 때까지 자료를 받지 않습니다.',
  unchanged: '바뀐 내용이 없습니다.',
  revoked:
    '연결을 해제했습니다. 이 연결로는 더 이상 자료를 받지 않고, 이미 받은 자료와 기록은 남습니다.',
};

export function successText(outcome: string): string {
  return SUCCESS_TEXT[outcome] ?? '처리했습니다.';
}
