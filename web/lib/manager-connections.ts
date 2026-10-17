/**
 * 연결 현황 파서 (P71-F049 · `GET /v1/manager/connections`).
 *
 * 🔒 **서버가 증명한 것만 읽는다.** 이 응답이 가진 근거는 저장된 연결 기록과 서명 검증을 통과한
 *    수신 기록(마지막 수신 시각, 건수, 품질 기준 미달로 집계에서 제외된 건수)뿐이다. 공급자 계정이
 *    지금 연결되어 있는지(`credential_configured`)는 서버도 모르므로 `null` 만 받는다. 다른 값이
 *    오면 계약이 바뀐 것이고, 화면이 그 의미를 추측하지 않도록 응답 전체를 버린다.
 *
 * 🔒 **모양이 틀리면 전체를 버린다**(부분 렌더링 금지). 반쯤 읽은 목록은 빠진 연결이 있다는 사실을
 *    숨긴다. 호출자는 `null` 과 빈 목록을 다른 문장으로 말해야 한다.
 */

export type ConnectorKind = 'pos' | 'review';

/** 연결을 추가, 수정, 해제할 수 있는 역할. 백엔드 `CONNECTION_MANAGER_ROLES` 와 같다. */
const CONNECTION_MANAGER_ROLES: readonly string[] = ['owner', 'hq_admin'];

export function canManageConnections(role: string): boolean {
  return CONNECTION_MANAGER_ROLES.includes(role);
}

/** 화면이 보여 줄 다음 행동. 백엔드 `ConnectionNextAction` 과 같은 어휘다. */
export type ConnectionNextAction =
  | 'wait_for_provider'
  | 'none'
  | 'fix_or_use_alternative'
  | 'reconnect';

const NEXT_ACTIONS: readonly string[] = [
  'wait_for_provider',
  'none',
  'fix_or_use_alternative',
  'reconnect',
];

export type ConnectionRow = {
  connectionId: string;
  connector: ConnectorKind;
  storeId: string;
  provider: string;
  status: string;
  configuredAt: string;
  /** 외부 번호(가맹점 번호 등)를 등록했는지만 안다. 값은 서버가 내보내지 않는다. */
  externalRefSet: boolean;
  statusChangedAt: string;
  /** 해제된 연결만 값이 있다. */
  revokedAt: string | null;
  /** 오류 이유 코드. 사람이 읽는 문장이 아니다. */
  statusReason: string | null;
  nextAction: ConnectionNextAction;
  /** 수신이 없으면 `null` 이다. 시각을 지어내지 않는다. */
  lastReceivedAt: string | null;
  receivedEventCount: number;
  /** 품질 기준에 못 미쳐 집계에서 제외된 수신 건수. */
  quarantinedEventCount: number;
};

export type ConnectionsView = {
  asOf: string;
  rows: ConnectionRow[];
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value.trim().length > 0 ? value : null;
}

function count(value: unknown): number | null {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0 ? value : null;
}

function parseRow(value: unknown): ConnectionRow | null {
  const item = record(value);
  if (!item) return null;
  const connectionId = text(item.connection_id);
  const storeId = text(item.store_id);
  const provider = text(item.provider);
  const status = text(item.status);
  const configuredAt = text(item.configured_at);
  const statusChangedAt = text(item.status_changed_at);
  const nextAction = text(item.next_action);
  const received = count(item.received_event_count);
  const quarantined = count(item.quarantined_event_count);
  if (!connectionId || !storeId || !provider || !status || !configuredAt) return null;
  if (!statusChangedAt || !nextAction || !NEXT_ACTIONS.includes(nextAction)) return null;
  if (received === null || quarantined === null) return null;
  if (typeof item.external_ref_set !== 'boolean') return null;
  // 🔒 이 화면은 연결 기록과 수신 사실만 안다. 전달·효과 근거나 계정 연결 여부를 주장하는
  //    값은 아직 정의된 계약이 없으므로 받지 않는다.
  if (item.connector !== 'pos' && item.connector !== 'review') return null;
  if (item.delivery_evidence !== 'none' || item.effect_evidence !== 'none') return null;
  if (item.credential_configured !== null) return null;

  const lastReceivedAt = item.last_received_at === null ? null : text(item.last_received_at);
  if (item.last_received_at !== null && lastReceivedAt === null) return null;
  const revokedAt = item.revoked_at === null ? null : text(item.revoked_at);
  if (item.revoked_at !== null && revokedAt === null) return null;
  const statusReason = item.status_reason === null ? null : text(item.status_reason);
  if (item.status_reason !== null && statusReason === null) return null;
  // 건수와 시각은 서로 모순되면 안 된다.
  if (quarantined > received) return null;
  if ((received === 0) !== (lastReceivedAt === null)) return null;

  return {
    connectionId,
    connector: item.connector,
    storeId,
    provider,
    status,
    configuredAt,
    externalRefSet: item.external_ref_set,
    statusChangedAt,
    revokedAt,
    statusReason,
    nextAction: nextAction as ConnectionNextAction,
    lastReceivedAt,
    receivedEventCount: received,
    quarantinedEventCount: quarantined,
  };
}

export function parseConnections(payload: unknown): ConnectionsView | null {
  const root = record(payload);
  const asOf = root ? text(root.as_of) : null;
  if (!root || !asOf || !Array.isArray(root.items)) return null;
  const rows: ConnectionRow[] = [];
  for (const item of root.items) {
    const parsed = parseRow(item);
    if (parsed === null) return null;
    rows.push(parsed);
  }
  return { asOf, rows };
}

/**
 * 알려진 공급자만 한국어 이름을 쓰고, 모르는 공급자는 원문을 그대로 보여 준다.
 * 키는 백엔드 `PosProvider`(phase2_foundations.py)와 같아야 한다(test_contract_enum_label_parity).
 */
const PROVIDER_LABEL: Record<string, string> = {
  tossplace: '토스플레이스',
  codef: '코드에프(CODEF)',
  pos_partner: 'POS 제휴사',
};

/** 리뷰 플랫폼 이름. 키는 백엔드 `ReviewPlatform`(phase2_growth.py)과 같아야 한다. */
const REVIEW_PLATFORM_LABEL: Record<string, string> = {
  google: '구글',
  naver: '네이버',
  kakao: '카카오',
  baemin: '배달의민족',
};

/** 연결 종류의 이름. 키는 백엔드 `ConnectorKind`(provider_connection.py)와 같아야 한다. */
const CONNECTOR_KIND_LABEL: Record<string, string> = {
  pos: 'POS 판매 자료',
  review: '리뷰',
};

export function providerLabel(provider: string, connector: ConnectorKind = 'pos'): string {
  const table = connector === 'review' ? REVIEW_PLATFORM_LABEL : PROVIDER_LABEL;
  return table[provider] ?? provider;
}

export function connectorLabel(connector: ConnectorKind): string {
  return CONNECTOR_KIND_LABEL[connector] ?? connector;
}

/** 연결을 추가할 때 고를 수 있는 공급자. 순서는 백엔드 정본 순서를 따른다. */
export function providerOptions(connector: ConnectorKind): { value: string; label: string }[] {
  const table = connector === 'review' ? REVIEW_PLATFORM_LABEL : PROVIDER_LABEL;
  return Object.entries(table).map(([value, label]) => ({ value, label }));
}

/**
 * 연결 기록의 상태. 키는 백엔드 `ConnectionStatus`(provider_connection.py)와 같아야 한다.
 *
 * 🔒 `active`(확인됨)는 *공급자 자격 확인이 끝나 이 연결 기록으로 자료를 받는다* 는 뜻이다.
 *    공급자 계정이 지금 이 순간 정상이라는 보증이 아니므로 '연결됨' 이라고 쓰지 않는다.
 *    점주가 추가한 연결은 확인 전까지 '연결 대기' 이며 자료를 받지 않는다.
 */
const CONNECTION_STATUS_LABEL: Record<string, string> = {
  pending: '연결 대기',
  active: '사용 중',
  error: '오류',
  revoked: '해제됨',
};

export function connectionStatusLabel(status: string): string {
  return CONNECTION_STATUS_LABEL[status] ?? `사용 안 함 (${status})`;
}

/** 상태별 다음 행동 안내 문장. 키는 백엔드 `ConnectionNextAction` 과 같아야 한다. */
const CONNECTION_NEXT_ACTION_LABEL: Record<string, string> = {
  wait_for_provider:
    '공급자 승인과 자격 확인을 기다리고 있습니다. 확인이 끝나기 전에는 자료를 받지 않습니다.',
  none: '추가로 할 일이 없습니다.',
  fix_or_use_alternative: '연결 정보를 확인하거나, 다른 방법으로 자료를 올려 주세요.',
  reconnect: '다시 연결하려면 같은 공급자로 연결을 새로 요청해 주세요.',
};

export function nextActionLabel(action: ConnectionNextAction): string {
  return CONNECTION_NEXT_ACTION_LABEL[action] ?? '';
}

/**
 * 연결이 대기이거나 오류일 때 자료를 올리는 다른 방법.
 *
 * 통합 시 연결: 파일 가져오기(F050, l1import 흐름)가 정하는 화면 경로를 `FILE_IMPORT_HREF` 에
 * 넣는다. 값이 null 인 동안은 링크 없이 '준비 중' 이라고만 말한다(없는 화면으로 보내거나 할 수
 * 없는 일을 할 수 있다고 쓰지 않는다). 리뷰 연결에는 화면에서 쓸 수 있는 대체 방법이 아직 없다.
 */
export const FILE_IMPORT_HREF: string | null = null;

export function alternativePath(
  connector: ConnectorKind,
): { text: string; href: string | null } | null {
  if (connector !== 'pos') return null;
  return FILE_IMPORT_HREF === null
    ? { text: '판매 자료를 파일로 대신 올리는 기능은 준비 중입니다.', href: null }
    : { text: '판매 자료는 파일 가져오기로 대신 올릴 수 있습니다.', href: FILE_IMPORT_HREF };
}
