/**
 * 이카운트 발주 파일 열 설정의 순수 규칙 (P71-F034).
 *
 * 이카운트의 실제 엑셀 양식은 고객 계정의 상세 매뉴얼에 있어 이 화면은 열 이름을 알지 못한다.
 * 기본 이름은 추정값이고, 점주가 자기 양식에 맞게 열 이름과 포함 여부를 정한다.
 * 이 파일은 네트워크와 시계를 쓰지 않는다. 브라우저 저장소 접근은 호출자가 문자열로 넘긴다.
 */

export const ECOUNT_HEADER_MAX = 40;

export type EcountOrderField =
  | 'order_date'
  | 'supplier_code'
  | 'item_code'
  | 'quantity'
  | 'unit'
  | 'unit_price_krw'
  | 'amount_krw'
  | 'memo';

/** 백엔드 `DEFAULT_ORDER_HEADERS`와 같은 순서·같은 값이어야 한다. `test_ecount_vocab_parity.py`가 맞댄다. */
export const ECOUNT_ORDER_FIELDS: readonly {
  readonly field: EcountOrderField;
  readonly label: string;
  readonly defaultHeader: string;
}[] = [
  { field: 'order_date', label: '일자', defaultHeader: '일자' },
  { field: 'supplier_code', label: '공급사 코드', defaultHeader: '거래처코드' },
  { field: 'item_code', label: '품목 코드', defaultHeader: '품목코드' },
  { field: 'quantity', label: '수량', defaultHeader: '수량' },
  { field: 'unit', label: '단위', defaultHeader: '단위' },
  { field: 'unit_price_krw', label: '단가', defaultHeader: '단가' },
  { field: 'amount_krw', label: '금액', defaultHeader: '금액' },
  { field: 'memo', label: '적요(메모)', defaultHeader: '적요' },
];

export type EcountDraft = Record<EcountOrderField, { include: boolean; header: string }>;
export type EcountColumn = { field: EcountOrderField; header: string };

export const ECOUNT_STORAGE_KEY = 'storeos.ecount-order-columns.v1';

export function defaultEcountDraft(): EcountDraft {
  return Object.fromEntries(
    ECOUNT_ORDER_FIELDS.map((item) => [item.field, { include: true, header: item.defaultHeader }]),
  ) as EcountDraft;
}

export function ecountDraftIsDefault(draft: EcountDraft): boolean {
  return ECOUNT_ORDER_FIELDS.every(
    (item) => draft[item.field].include && draft[item.field].header === item.defaultHeader,
  );
}

/**
 * 설정에서 서버로 보낼 열 목록을 만든다. 기본값이면 `columns`가 없다(서버가 추정 기본값을 쓴다).
 * 서버와 같은 규칙(빈 이름, 같은 이름, 길이)을 먼저 확인해 422를 화면에서 막는다.
 */
export function ecountColumnsFromDraft(draft: EcountDraft): {
  columns: EcountColumn[] | undefined;
  problems: string[];
} {
  const chosen = ECOUNT_ORDER_FIELDS.filter((item) => draft[item.field].include);
  const problems: string[] = [];
  if (chosen.length === 0) problems.push('열을 하나 이상 포함해 주세요.');
  const headers = chosen.map((item) => draft[item.field].header.trim());
  if (headers.some((header) => header.length === 0 || header.length > ECOUNT_HEADER_MAX)) {
    problems.push(`열 이름은 1자 이상 ${ECOUNT_HEADER_MAX}자 이하로 입력해 주세요.`);
  }
  if (new Set(headers.map((header) => header.toLowerCase())).size !== headers.length) {
    problems.push('같은 이름의 열이 있습니다. 열 이름은 서로 달라야 합니다.');
  }
  if (problems.length > 0) return { columns: undefined, problems };
  if (ecountDraftIsDefault(draft)) return { columns: undefined, problems };
  return {
    columns: chosen.map((item) => ({ field: item.field, header: draft[item.field].header.trim() })),
    problems,
  };
}

/** 브라우저 저장소에서 읽은 문자열을 설정으로 되돌린다. 모양이 맞지 않으면 기본값이다. */
export function readEcountDraft(stored: string | null): EcountDraft {
  const fallback = defaultEcountDraft();
  if (!stored) return fallback;
  try {
    const parsed: unknown = JSON.parse(stored);
    if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) return fallback;
    const out = defaultEcountDraft();
    for (const item of ECOUNT_ORDER_FIELDS) {
      const entry = (parsed as Record<string, unknown>)[item.field];
      if (typeof entry !== 'object' || entry === null) return fallback;
      const { include, header } = entry as Record<string, unknown>;
      if (typeof include !== 'boolean' || typeof header !== 'string') return fallback;
      out[item.field] = { include, header };
    }
    return out;
  } catch {
    return fallback;
  }
}
