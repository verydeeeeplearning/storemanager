/**
 * 연결 설정 BFF 의 요청 본문과 경로 검증 (P71-F049 L2).
 *
 * 🔒 **알려진 칸만 통과시킨다.** 본문에 알 수 없는 키가 하나라도 있으면 전체를 거절한다. 그래서
 *    자격 증명, 토큰, 비밀 참조 같은 칸이 화면 버그나 조작으로 BFF 를 지나 백엔드에 닿지 않는다.
 *    백엔드도 `extra="forbid"` 로 한 번 더 거절하지만, 비밀이 될 수 있는 값은 BFF 에서 먼저 끊는다.
 *
 * 🔒 **사용자가 준 조각은 경로가 되지 못한다.** 연결 종류는 고정 목록에서, 연결 id 는 UUID 모양만
 *    통과하고 그 밖의 조각은 `null` 이다.
 */

export type JsonRecord = Record<string, unknown>;
export type ConnectorKind = 'pos' | 'review';

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const EXTERNAL_REF_MAX = 120;

/** 백엔드 `POS_PROVIDERS`, `REVIEW_PLATFORMS` 와 같은 값. 센서가 두 목록을 대조한다. */
export const PROVIDERS_BY_CONNECTOR: Readonly<Record<ConnectorKind, readonly string[]>> = {
  pos: ['tossplace', 'codef', 'pos_partner'],
  review: ['google', 'naver', 'kakao', 'baemin'],
};

function record(value: unknown): JsonRecord | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as JsonRecord)
    : null;
}

function hasExactly(value: JsonRecord, keys: readonly string[]): boolean {
  const own = Object.keys(value);
  return own.length === keys.length && keys.every((key) => own.includes(key));
}

/** 외부 번호: 글자 120자 이하, 공백과 제어 문자가 없고 주소나 비밀 참조(`://`)가 아니다. */
export function externalRefValue(value: unknown): string | null | undefined {
  if (value === null) return null;
  if (typeof value !== 'string') return undefined;
  const text = value.trim();
  if (text === '') return null;
  if (text.length > EXTERNAL_REF_MAX) return undefined;
  if (/\s/u.test(text) || /[\u0000-\u001f]/u.test(text) || text.includes('://')) return undefined;
  return text;
}

export function connectorKind(value: unknown): ConnectorKind | null {
  return value === 'pos' || value === 'review' ? value : null;
}

export function connectionPathIds(
  connector: string,
  connectionId: string,
): { connector: ConnectorKind; connectionId: string } | null {
  const kind = connectorKind(connector);
  if (!kind || !UUID.test(connectionId)) return null;
  return { connector: kind, connectionId: connectionId.toLowerCase() };
}

export function connectionAddMutation(value: unknown): JsonRecord | null {
  const body = record(value);
  if (!body) return null;
  if (!hasExactly(body, ['store_id', 'connector', 'provider', 'external_ref', 'consent_acknowledged'])) {
    return null;
  }
  const kind = connectorKind(body.connector);
  const ref = externalRefValue(body.external_ref);
  if (!kind || typeof body.store_id !== 'string' || !UUID.test(body.store_id)) return null;
  if (typeof body.provider !== 'string' || !PROVIDERS_BY_CONNECTOR[kind].includes(body.provider)) {
    return null;
  }
  if (ref === undefined || body.consent_acknowledged !== true) return null;
  return {
    store_id: body.store_id.toLowerCase(),
    connector: kind,
    provider: body.provider,
    external_ref: ref,
    consent_acknowledged: true,
  };
}

export function connectionEditMutation(value: unknown): JsonRecord | null {
  const body = record(value);
  if (!body || !hasExactly(body, ['external_ref'])) return null;
  const ref = externalRefValue(body.external_ref);
  return ref === undefined ? null : { external_ref: ref };
}

export function connectionRevokeMutation(value: unknown): JsonRecord | null {
  const body = record(value);
  if (!body || !hasExactly(body, ['confirmed']) || body.confirmed !== true) return null;
  return { confirmed: true };
}

/** 화면이 구분해야 하는 백엔드 거절 이유. 이 밖의 `detail` 은 BFF 가 버린다. */
export const CONNECTION_UPSTREAM_DETAILS: ReadonlySet<string> = new Set([
  'connection_already_exists',
  'external_ref_in_use',
  'connection_state_conflict',
]);
