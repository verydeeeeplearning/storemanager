import { boundedText, isUuid } from './bff-input';

/**
 * 매출 파일 가져오기와 원천 대사 (P71-F050·F051).
 *
 * 🔒 이 파일은 서버 전용 의존이 없다. BFF 라우트(요청 본문 검증)와 화면(응답 해석, 오류 문구)이
 *    함께 읽는다.
 * 🔒 어휘는 백엔드가 정본이다(`src/domain/value_objects/sales_import.py`,
 *    `src/domain/services/sales_source_reconciliation.py`). 라벨 키가 어긋나면 그 값이 올 때만
 *    영문 코드가 한 줄 새므로 `test/harness/test_sales_import_vocab_parity.py`가 대조한다.
 */

export const SALES_IMPORT_MAX_FILE_BYTES = 1024 * 1024;
/** base64는 3바이트를 4글자로 늘린다. 백엔드 한도와 같은 계산이다. */
export const SALES_IMPORT_MAX_BASE64_CHARS = Math.floor((SALES_IMPORT_MAX_FILE_BYTES * 4) / 3) + 8;

export const SALES_IMPORT_FIELDS = [
  'business_date',
  'menu_id',
  'units_sold',
  'amount_krw',
  'source_row_id',
] as const;
export type SalesImportField = (typeof SALES_IMPORT_FIELDS)[number];
export const SALES_IMPORT_REQUIRED_FIELDS: readonly SalesImportField[] = [
  'business_date',
  'menu_id',
  'units_sold',
];

export const SALES_IMPORT_FIELD_LABELS: Record<SalesImportField, string> = {
  business_date: '영업일',
  menu_id: '메뉴',
  units_sold: '판매 수량',
  amount_krw: '금액(원)',
  source_row_id: '행 식별 번호',
};

export const SALES_IMPORT_FORMAT_STATUS_LABELS = {
  verified: '검증된 형식',
  draft: '초안 형식(실제 내보내기 파일로 검증되지 않음)',
  custom: '열을 직접 지정',
  needs_sample: '대표 파일 필요(아직 가져올 수 없음)',
} as const;
export type SalesImportFormatStatus = keyof typeof SALES_IMPORT_FORMAT_STATUS_LABELS;

export const SALES_IMPORT_FILE_ERROR_LABELS: Record<string, string> = {
  file_too_large: '파일이 1MiB를 넘습니다. 기간을 나누어 내려받아 주세요.',
  empty_file: '파일이 비어 있습니다.',
  encoding_unsupported: '글자 인코딩을 읽을 수 없습니다. UTF-8 또는 CP949(엑셀 한글) CSV만 가져올 수 있습니다.',
  csv_invalid: 'CSV 형식이 올바르지 않습니다. 따옴표가 닫히지 않았는지 확인해 주세요.',
  header_invalid: '첫 줄(열 이름)에 같은 이름이 두 번 있습니다.',
  mapping_required: '열 이름을 알 수 없어 어떤 열이 무엇인지 직접 지정해야 합니다.',
  row_count_out_of_range: '데이터 행은 1행 이상 1000행 이하여야 합니다.',
  format_not_supported: '이 형식은 아직 가져올 수 없습니다. 대표 파일을 받은 뒤 지원합니다.',
  no_valid_rows: '가져올 수 있는 행이 하나도 없습니다.',
  date_range_reversed: '시작일이 종료일보다 늦습니다.',
  date_range_too_long: '대사 기간은 최대 62일입니다.',
};

export const SALES_IMPORT_ROW_ERROR_LABELS: Record<string, string> = {
  column_count_mismatch: '열 개수가 첫 줄과 다릅니다.',
  date_format: '영업일은 2026-09-01 형식이어야 합니다.',
  date_in_future: '오늘(한국 날짜)보다 뒤의 영업일입니다.',
  menu_id_invalid: '메뉴가 비었거나 200자를 넘습니다.',
  units_invalid: '판매 수량은 1 이상의 정수여야 합니다. 취소와 환불은 아직 가져오지 않습니다.',
  amount_invalid: '금액은 0 이상의 정수(원)여야 합니다.',
  row_id_invalid: '행 식별 번호가 비었거나 200자를 넘습니다.',
  row_id_duplicate_in_file: '같은 행 식별 번호가 파일 안에 두 번 이상 있습니다.',
};

export const SALES_IMPORT_ROW_STATE_LABELS = {
  new: '새 행',
  already_imported: '이미 가져온 행',
  invalid: '오류 행',
} as const;
export type SalesImportRowState = keyof typeof SALES_IMPORT_ROW_STATE_LABELS;

export const SALES_IMPORT_ROW_RESULT_LABELS = {
  applied: '반영함',
  skipped_existing: '이미 있어 건너뜀',
  invalid: '오류로 제외함',
} as const;
export type SalesImportRowResult = keyof typeof SALES_IMPORT_ROW_RESULT_LABELS;

export const SALES_SOURCE_KIND_LABELS = {
  pos: 'POS',
  file_import: '파일',
  manual_entry: '직접 입력',
  correction: '정정',
} as const;
export type SalesSourceKind = keyof typeof SALES_SOURCE_KIND_LABELS;

export const SALES_RECONCILIATION_STATUS_LABELS = {
  no_data: '자료 없음',
  single_source: '원천 하나',
  match: '일치',
  difference: '차이',
  missing_source: '원천 누락',
  missing_in_source: '원천 누락',
} as const;
export type SalesReconciliationStatus = keyof typeof SALES_RECONCILIATION_STATUS_LABELS;

export const SALES_AMOUNT_STATUS_LABELS = {
  match: '금액 일치',
  difference: '금액 차이',
  not_comparable: '금액 비교 불가',
} as const;

export function describeFileError(code: string): string {
  const [base, detail] = code.split(':', 2);
  if (base === 'missing_required_column') {
    const field = SALES_IMPORT_FIELDS.find((item) => item === detail);
    return `필수 열이 없습니다: ${field ? SALES_IMPORT_FIELD_LABELS[field] : detail ?? ''}`;
  }
  return SALES_IMPORT_FILE_ERROR_LABELS[base] ?? '파일을 가져올 수 없습니다. 파일을 확인해 주세요.';
}

export function describeRowError(code: string): string {
  return SALES_IMPORT_ROW_ERROR_LABELS[code] ?? '이 행을 읽을 수 없습니다.';
}

// ── 응답 형태 ────────────────────────────────────────────────────────────────

type Value = Record<string, unknown>;
const record = (v: unknown): Value | null =>
  v !== null && typeof v === 'object' && !Array.isArray(v) ? (v as Value) : null;
const str = (v: unknown): v is string => typeof v === 'string';
const int = (v: unknown): v is number => typeof v === 'number' && Number.isInteger(v);
const strings = (v: unknown): v is string[] => Array.isArray(v) && v.every(str);

export type SalesImportFormat = {
  key: string;
  label: string;
  status: SalesImportFormatStatus;
  basis: 'sale' | 'payout';
  supported: boolean;
  evidence: string;
};

export type SalesImportBatch = {
  batch_id: string;
  store_id: string;
  source_label: string;
  format_key: string;
  format_status: string;
  file_sha256: string;
  byte_size: number;
  row_total: number;
  row_applied: number;
  row_skipped_existing: number;
  row_invalid: number;
  accepted_invalid_rows: boolean;
  created_at: string;
  deduplicated: boolean;
};

export type SalesImportPreviewRow = {
  row_no: number;
  business_date: string | null;
  menu_id: string | null;
  units_sold: number | null;
  amount_krw: number | null;
  state: SalesImportRowState;
  error_codes: string[];
};

export type SalesImportPreview = {
  format: { key: string; label: string; status: SalesImportFormatStatus; basis: string } | null;
  mapping: Record<string, string>;
  headers: string[];
  suggested_mapping: Record<string, string>;
  encoding: string | null;
  file_sha256: string;
  byte_size: number;
  identity_basis: 'source_row_id' | 'content';
  file_errors: string[];
  counts: { total: number; valid: number; invalid: number; new: number; already_imported: number };
  other_source_pair_count: number;
  previous_batch: SalesImportBatch | null;
  can_confirm: boolean;
  can_confirm_valid_rows_only: boolean;
  approval_digest: string;
  rows: SalesImportPreviewRow[];
};

export type SalesImportBatchRow = {
  row_no: number;
  business_date: string | null;
  menu_id: string | null;
  units_sold: number | null;
  amount_krw: number | null;
  status: SalesImportRowResult;
  error_codes: string[];
};

export type SalesKindTotals = { kind: string; row_count: number; units: number; amount_krw: number | null };
export type SalesMenuReconciliation = {
  menu_id: string;
  status: SalesReconciliationStatus;
  by_kind: SalesKindTotals[];
  counted_kind: string | null;
  counted_units: number;
  missing_kinds: string[];
  units_spread: number;
  amount_status: keyof typeof SALES_AMOUNT_STATUS_LABELS;
};
export type SalesDayReconciliation = {
  business_date: string;
  status: SalesReconciliationStatus;
  kinds_present: string[];
  menus: SalesMenuReconciliation[];
  counts: Record<string, number>;
  blocked_row_count: number;
  counted_units_total: number;
  amount_status: keyof typeof SALES_AMOUNT_STATUS_LABELS;
};
export type SalesReconciliation = {
  days: SalesDayReconciliation[];
  semantics: Record<string, { kind: string; basis: string; rank: number | null; meaning: string }>;
};

function isBatch(v: unknown): v is SalesImportBatch {
  const r = record(v);
  return (
    r !== null &&
    isUuid(r.batch_id) &&
    str(r.source_label) &&
    str(r.created_at) &&
    int(r.row_total) &&
    int(r.row_applied) &&
    int(r.row_skipped_existing) &&
    int(r.row_invalid) &&
    typeof r.deduplicated === 'boolean'
  );
}

export function parseBatch(value: unknown): SalesImportBatch | null {
  return isBatch(value) ? value : null;
}

export function parseHistory(value: unknown): SalesImportBatch[] | null {
  const r = record(value);
  return r && Array.isArray(r.items) && r.items.every(isBatch) ? (r.items as SalesImportBatch[]) : null;
}

export function parseFormats(value: unknown): SalesImportFormat[] | null {
  const r = record(value);
  if (!r || !Array.isArray(r.formats)) return null;
  const ok = r.formats.every((item) => {
    const f = record(item);
    return f !== null && str(f.key) && str(f.label) && str(f.status) && typeof f.supported === 'boolean';
  });
  return ok ? (r.formats as SalesImportFormat[]) : null;
}

export function parsePreview(value: unknown): SalesImportPreview | null {
  const r = record(value);
  const counts = record(r?.counts);
  if (
    !r ||
    !counts ||
    !strings(r.file_errors) ||
    !strings(r.headers) ||
    !record(r.mapping) ||
    !record(r.suggested_mapping) ||
    !str(r.approval_digest) ||
    !Array.isArray(r.rows) ||
    !int(counts.total) ||
    !int(counts.valid) ||
    !int(counts.invalid) ||
    !int(counts.new) ||
    !int(counts.already_imported) ||
    typeof r.can_confirm !== 'boolean' ||
    typeof r.can_confirm_valid_rows_only !== 'boolean'
  ) {
    return null;
  }
  const rowsOk = r.rows.every((item) => {
    const row = record(item);
    return row !== null && int(row.row_no) && str(row.state) && strings(row.error_codes);
  });
  if (!rowsOk) return null;
  if (r.previous_batch !== null && !isBatch(r.previous_batch)) return null;
  return value as SalesImportPreview;
}

export function parseBatchDetail(
  value: unknown,
): { batch: SalesImportBatch; rows: SalesImportBatchRow[] } | null {
  const r = record(value);
  if (!r || !isBatch(r.batch) || !Array.isArray(r.rows)) return null;
  const ok = r.rows.every((item) => {
    const row = record(item);
    return row !== null && int(row.row_no) && str(row.status) && strings(row.error_codes);
  });
  return ok ? (value as { batch: SalesImportBatch; rows: SalesImportBatchRow[] }) : null;
}

export function parseReconciliation(value: unknown): SalesReconciliation | null {
  const r = record(value);
  if (!r || !Array.isArray(r.days) || !record(r.semantics)) return null;
  const ok = r.days.every((item) => {
    const day = record(item);
    return day !== null && str(day.business_date) && str(day.status) && Array.isArray(day.menus);
  });
  return ok ? (value as SalesReconciliation) : null;
}

// ── 요청 본문 검증(BFF) ───────────────────────────────────────────────────────

export type SalesImportCommand = {
  store_id: string;
  source_label: string;
  file_name?: string;
  content_base64: string;
  format_key?: string;
  column_mapping?: Partial<Record<SalesImportField, string>>;
};
export type SalesImportConfirmCommand = SalesImportCommand & {
  approval_digest: string;
  accept_invalid_rows: boolean;
};

const BASE64 = /^[A-Za-z0-9+/]+={0,2}$/;
const noControl = (text: string) => !/[\u0000-\u001f\u007f]/.test(text);

function commandFields(v: Value): SalesImportCommand | null {
  const storeId = v.store_id;
  const label = boundedText(v.source_label, 64);
  if (!isUuid(storeId) || label === null || !noControl(label)) return null;
  const content = v.content_base64;
  if (
    !str(content) ||
    content.length === 0 ||
    content.length > SALES_IMPORT_MAX_BASE64_CHARS ||
    !BASE64.test(content)
  ) {
    return null;
  }
  const command: SalesImportCommand = { store_id: storeId, source_label: label, content_base64: content };
  if (v.file_name !== undefined && v.file_name !== null) {
    const name = boundedText(v.file_name, 255);
    if (name === null || !noControl(name)) return null;
    command.file_name = name;
  }
  if (v.format_key !== undefined && v.format_key !== null) {
    const key = boundedText(v.format_key, 100);
    if (key === null || !/^[a-z0-9-]+$/.test(key)) return null;
    command.format_key = key;
  }
  if (v.column_mapping !== undefined && v.column_mapping !== null) {
    const mapping = record(v.column_mapping);
    if (!mapping) return null;
    const cleaned: Partial<Record<SalesImportField, string>> = {};
    for (const [field, header] of Object.entries(mapping)) {
      const known = SALES_IMPORT_FIELDS.find((item) => item === field);
      const name = boundedText(header, 200);
      if (!known || name === null || !noControl(name)) return null;
      cleaned[known] = name;
    }
    if (Object.keys(cleaned).length > 0) command.column_mapping = cleaned;
  }
  return command;
}

const PREVIEW_KEYS = ['store_id', 'source_label', 'file_name', 'content_base64', 'format_key', 'column_mapping'];

export function importCommand(value: unknown): SalesImportCommand | null {
  const v = record(value);
  if (!v || !Object.keys(v).every((key) => PREVIEW_KEYS.includes(key))) return null;
  return commandFields(v);
}

export function confirmCommand(value: unknown): SalesImportConfirmCommand | null {
  const v = record(value);
  if (
    !v ||
    !Object.keys(v).every((key) => [...PREVIEW_KEYS, 'approval_digest', 'accept_invalid_rows'].includes(key))
  ) {
    return null;
  }
  const base = commandFields(v);
  const digest = v.approval_digest;
  if (!base || !str(digest) || !/^[0-9a-f]{64}$/.test(digest)) return null;
  if (v.accept_invalid_rows !== undefined && typeof v.accept_invalid_rows !== 'boolean') return null;
  return { ...base, approval_digest: digest, accept_invalid_rows: v.accept_invalid_rows === true };
}

// ── 화면 도우미 ───────────────────────────────────────────────────────────────

/** 파일 바이트를 base64로 바꾼다. 큰 배열에서 호출 스택이 넘치지 않도록 나누어 처리한다. */
export function bytesToBase64(bytes: Uint8Array): string {
  let binary = '';
  const chunk = 0x8000;
  for (let index = 0; index < bytes.length; index += chunk) {
    binary += String.fromCharCode(...bytes.subarray(index, index + chunk));
  }
  return btoa(binary);
}

export function salesImportFailureMessage(status: number, payload: unknown): string {
  const body = record(payload);
  const detail = body?.detail;
  if (status === 403) {
    return '이 매장의 매출 파일을 가져올 권한이 없습니다. 점주, 본사 관리자, 매장 관리자만 가져올 수 있습니다.';
  }
  if (status === 409 && detail === 'preview_changed') {
    return '미리보기를 본 뒤 파일이나 열 지정이 바뀌었습니다. 미리보기를 다시 실행해 주세요.';
  }
  if (status === 409) {
    return '이용 종료가 진행 중인 매장에는 새 자료를 가져올 수 없습니다.';
  }
  if (status === 422 && detail === 'invalid_rows_present') {
    return '오류 행이 있습니다. 파일을 고치거나 오류 행을 제외하고 가져오기를 선택해 주세요.';
  }
  const rejected = record(detail);
  if (status === 422 && rejected && Array.isArray(rejected.codes)) {
    return (rejected.codes as unknown[]).filter(str).map(describeFileError).join(' ');
  }
  if (status === 422) return '입력한 내용을 확인해 주세요. 원천 이름이나 열 지정이 올바르지 않습니다.';
  if (status === 413) return '파일이 너무 큽니다. 1MiB 이하의 파일만 가져올 수 있습니다.';
  if (status === 503) return '가져오기 기능이 아직 연결되지 않았습니다. 잠시 후 다시 시도해 주세요.';
  return '요청을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.';
}

export function shiftDate(day: string, days: number): string {
  const [y, m, d] = day.split('-').map(Number);
  const shifted = new Date(Date.UTC(y, m - 1, d + days));
  return shifted.toISOString().slice(0, 10);
}

/** 원천별 수량을 화면 순서(POS, 파일, 직접 입력, 정정)로 돌려준다. 없는 원천은 null이다. */
export function unitsByKind(menu: SalesMenuReconciliation): Record<SalesSourceKind, number | null> {
  const found = new Map(menu.by_kind.map((item) => [item.kind, item.units]));
  return {
    pos: found.get('pos') ?? null,
    file_import: found.get('file_import') ?? null,
    manual_entry: found.get('manual_entry') ?? null,
    correction: found.get('correction') ?? null,
  };
}

export function kindLabel(kind: string | null): string {
  return kind !== null && kind in SALES_SOURCE_KIND_LABELS
    ? SALES_SOURCE_KIND_LABELS[kind as SalesSourceKind]
    : '없음';
}
