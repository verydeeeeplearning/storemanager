/**
 * F06 공고 **상세** 의 순수 판정 (PLAN_54 C9 Phase 4).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * 상세 엔드포인트도(`GET /v1/grants/opportunities/{id}`) BFF 도
 * (`web/app/api/grants/opportunities/[opportunityId]/route.ts`, PLAN_70 Phase 2 W2 에서 삭제) 둘 다 있었다. 그런데
 * **화면이 0장**이었고, 목록은 링크조차 만들지 않았다 — 즉 그 문을 지나는 사람이 아무도
 * 없었다. 이 레포가 F08·F09 에서 이미 한 번 겪은 모양 그대로다(C7 Phase 2).
 *
 * 게다가 목록의 `id` 는 **없는 키**(`notice_id`)를 읽어 제목으로 떨어지고 있었으므로,
 * 링크를 붙였더라도 착지하지 못했을 것이다(C9 Phase 2 에서 고쳤다).
 *
 * ## 🔒 여기서 하지 않는 것
 *
 * **접수하지 않는다.** 계약이 스스로 그렇게 말한다 —
 * `submission_capability: 'USER_MANUAL_ONLY'` · `external_effect_count: 0`. 화면은 그
 * 경계를 **읽어서** 싣는다. 박아 두면 계약이 넓어졌을 때 옛 약속을 계속 말하게 된다.
 *
 * **서류 초안을 만들지 않는다.** 준비실(dossier)은 별도 걸음이고 `F06_DOSSIER_ROOM`
 * 게이트 뒤에 있다(C9 Phase 5·6). 배선 없이 버튼만 두면 100% 실패하는 자리가 된다.
 */

import { displayDate, displayDateTime } from './display-date';
import type { CaseDetail, DetailFact } from '@/lib/case-detail';
import type { DossierStartContext } from '@/lib/dossier-actions';
import {
  CONFIRM_ACTION,
  confirmationSummary,
  parseRecordedConfirmation,
  type RequirementConfirmContext,
} from '@/lib/grant-requirement-confirmation';
import {
  grantBlockReasonLabel,
  grantSourceLabel,
  grantSourceTypeLabel,
  storeFactLabel,
} from '@/lib/feature-vocab';

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value !== '' ? value : null;
}

function strings(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : [];
}

/** 공고에서 읽지 못한 조건에 붙이는 말 - '제한 없음' 과 구별한다. */
const UNREAD_REQUIREMENT = '확인하지 못함 (공고 원문에서 직접 확인)';

/** 공고에서 읽지 못했지만 점주가 원문으로 확인한 조건 - '제한 없음' 과 구별한다. */
const OWNER_CONFIRMED_REQUIREMENT = '점주가 공고 원문으로 확인함';

/** 날짜 — 서울 기준. ⚠️ 마감은 **연도까지** 적는다(내년 공고와 섞이면 구별되지 않는다). */
function day(value: unknown): string | null {
  return displayDate(text(value), { year: 'always' });
}

function moment(value: unknown): string | null {
  return displayDateTime(text(value));
}

/**
 * 접수 기간 한 줄.
 *
 * 🔒 `apply_start`·`apply_end` 는 **원문 문자열**이다(`2026-08-01` 도 `20260801` 도
 *    온다 — C9 Phase 1). 날짜로 못 읽으면 원문을 그대로 싣는다. 지우면 점주는 공고에
 *    적혀 있는 것을 화면에서 찾지 못한다.
 */
function applyWindow(data: Record<string, unknown>): string | null {
  const start = text(data.apply_start);
  const end = text(data.apply_end);
  if (!start && !end) return null;
  return `${start ?? '시작일 미상'} ~ ${end ?? '마감일 미상'}`;
}

/**
 * 이 화면이 **하지 않는 일** — 계약에서 읽는다.
 *
 * 🔴 비어 있으면 안 된다. 비면 `CaseDetailPanel` 이 제목만 있는 빈 구획을 그리고,
 *    그것은 "제한이 없다" 로 읽힌다.
 */
function limits(data: Record<string, unknown>): string[] {
  const said: string[] = [];
  said.push(
    data.submission_capability === 'USER_MANUAL_ONLY'
      ? '접수는 점주가 직접 하셔야 합니다. 이 화면은 대신 제출하지 않습니다.'
      : `접수 처리 범위를 확인하지 못했습니다 (${String(data.submission_capability ?? '값 없음')}).`,
  );
  said.push(
    data.external_effect_count === 0
      ? '이 화면에서 외부로 나가는 것은 없습니다.'
      : `외부로 나간 것이 ${String(data.external_effect_count)}건 있다고 나옵니다 — 확인이 필요합니다.`,
  );
  if (data.preparation_allowed !== true) {
    said.push('지금은 서류 초안을 만들 수 없습니다. 아래 "막힌 이유" 를 먼저 해결해 주세요.');
  }
  return said;
}

/**
 * 공고 하나.
 *
 * 🔒 `version` 은 `null` 이다 — 이 화면에는 쓰기가 없다. 0 을 넣으면 낙관적 잠금을
 *    가진 것처럼 보여 다음 사람이 그 값으로 쓰기를 만든다(그리고 422 를 받는다).
 */
export function parseGrantOpportunity(payload: unknown): CaseDetail | null {
  const data = record(record(payload)?.data);
  const id = data ? text(data.opportunity_id) : null;
  const title = data ? text(data.title) : null;
  if (!data || !id || !title) return null;

  const allowed = data.preparation_allowed === true;
  const facts: DetailFact[] = [];

  const deadline = day(data.deadline);
  if (deadline) facts.push({ label: '마감', value: deadline });
  const window = applyWindow(data);
  if (window) facts.push({ label: '접수 기간', value: window });

  // 🔒 **공고가 요구하는 조건**이지 매장 사실이 아니다 — `eligibility_facts` 는
  //    `{biz_type, region}` 이고 값이 `null` 이면 *"공고가 제한하지 않는다"* 는 뜻이다.
  //
  // 🔴 null 은 두 가지일 수 있다 - 공고가 제한하지 않는다, 또는 **우리가 읽지 못했다**(P71-F030).
  //    `unconfirmed_requirement_fields` 가 구별한다. 그 목록을 받지 못했으면 읽었는지 알 수
  //    없으므로 '제한 없음' 이라 말하지 않는다.
  const unconfirmed = Array.isArray(data.unconfirmed_requirement_fields)
    ? strings(data.unconfirmed_requirement_fields)
    : null;
  // 🔴 점주가 원문으로 확인한 조건은 `unconfirmed` 에서 빠지므로, 값이 null 이어도
  //    '제한 없음' 이 아니다. 확인은 '이 매장이 충족한다' 또는 '해당 없다' 는 점주의
  //    판단이고, 공고가 제한하지 않는다는 뜻이 아니다. 지금 공고 개정에 쓰이는 확인만 센다.
  const recorded = parseRecordedConfirmation(data.requirement_confirmation);
  const ownerConfirmed = new Set(recorded?.applies ? recorded.coveredAxes : []);
  const eligibility = record(data.eligibility_facts);
  const shown = new Set<string>();
  if (eligibility) {
    for (const [field, value] of Object.entries(eligibility)) {
      shown.add(field);
      const unread = unconfirmed === null || unconfirmed.includes(field);
      facts.push({
        label: `공고 조건 — ${storeFactLabel(field)}`,
        value:
          text(value) ??
          (ownerConfirmed.has(field)
            ? OWNER_CONFIRMED_REQUIREMENT
            : unread
              ? UNREAD_REQUIREMENT
              : '제한 없음'),
      });
    }
  }
  for (const field of unconfirmed ?? []) {
    if (shown.has(field)) continue;
    facts.push({ label: `공고 조건 — ${storeFactLabel(field)}`, value: UNREAD_REQUIREMENT });
  }
  for (const field of ownerConfirmed) {
    if (shown.has(field)) continue;
    facts.push({
      label: `공고 조건 — ${storeFactLabel(field)}`,
      value: OWNER_CONFIRMED_REQUIREMENT,
    });
  }
  // 확인 기록과 공고 개정은 판정의 근거이므로 항상 보인다. 개정 번호를 모르면 '모름' 이라 말한다.
  const revision =
    typeof data.revision === 'number' && Number.isInteger(data.revision) && data.revision >= 1
      ? data.revision
      : null;
  if (revision !== null) facts.push({ label: '공고 개정', value: `${revision}` });
  facts.push({
    label: '요건 확인',
    value: confirmationSummary({ revision: revision ?? 0 }, recorded),
  });

  if (typeof data.confidence === 'number' && Number.isFinite(data.confidence)) {
    facts.push({ label: '공고 해석 신뢰도', value: `${Math.round(data.confidence * 100)}%` });
  }
  const source = text(data.source);
  if (source) facts.push({ label: '출처', value: grantSourceLabel(source) });
  const sourceType = text(data.source_type);
  if (sourceType) facts.push({ label: '출처 종류', value: grantSourceTypeLabel(sourceType) });
  const trust = text(data.trust_level);
  if (trust) facts.push({ label: '출처 신뢰 등급', value: trust });
  const observed = moment(data.observed_at);
  if (observed) facts.push({ label: '마지막 확인', value: observed });
  const staleAfter = moment(data.stale_after);
  if (staleAfter) {
    facts.push({
      label: '이 정보가 오래된 것으로 바뀌는 시점',
      value: data.is_stale === true ? `${staleAfter} (이미 지났습니다)` : staleAfter,
    });
  }
  for (const reason of strings(data.preparation_block_reasons)) {
    facts.push({ label: '막힌 이유', value: grantBlockReasonLabel(reason) });
  }
  // 🔒 인용은 **개수만** 세지 않는다. 근거를 세어 보여 주는 것과 근거를 주는 것은 다르다.
  const citations = strings(data.citations).filter((href) => /^https?:\/\//i.test(href));

  return {
    id,
    kind: title,
    state: allowed ? '서류 초안을 만들 수 있습니다' : '아직 서류 초안을 만들 수 없습니다',
    // 🔒 조치를 열지 말지는 **계약 값**으로 판단한다 — 문구를 다듬는 순간 조치가
    //    사라지는 자리를 만들지 않는다.
    stateCode: allowed ? 'preparation_allowed' : 'preparation_blocked',
    version: null,
    facts,
    timeline: [],
    limits: limits(data),
    sourceLink: sourceLink(data) ?? (citations[0] ? { label: '근거 문서 보기', href: citations[0] } : null),
    grantStart: start(data, id),
    grantConfirm: confirm(data, id, revision, recorded, payload),
  };
}

/**
 * 요건 확인 재료.
 *
 * 🔒 버튼을 열지는 **봉투가 정한다.** 역할, 마감, 읽지 못한 요건이 남았는지는 백엔드가
 *    `available_actions` 에 실어 준다. 화면이 역할을 짐작하면 정상 사용자가 막히거나,
 *    눌러 봐야 403 인 버튼이 생긴다.
 */
function confirm(
  data: Record<string, unknown>,
  opportunityId: string,
  revision: number | null,
  current: RequirementConfirmContext['current'],
  payload: unknown,
): RequirementConfirmContext | null {
  const sourceVersion = text(data.source_version);
  if (!sourceVersion || revision === null) return null;
  const actions = strings(record(payload)?.available_actions);
  return {
    opportunityId,
    sourceVersion,
    revision,
    canConfirm: actions.includes(CONFIRM_ACTION),
    current,
  };
}

/** 🔒 스킴을 확인한다 — 이 값은 DB 에서 온다. `javascript:` 는 링크가 아니라 실행이다. */
function sourceLink(data: Record<string, unknown>): { label: string; href: string } | null {
  const href = text(data.source_url);
  if (!href || !/^https?:\/\//i.test(href)) return null;
  return { label: '공고 원문 보기', href };
}

/**
 * 준비 시작에 필요한 계약 값.
 *
 * 🔒 `source_version` 은 화면에 그리지 않는다(64자 해시). 그런데 생성 본문이 요구하므로
 *    **표시와 따로** 싣는다 — 없으면 시작 버튼이 눌린 뒤에야 422 로 죽는다.
 */
function start(data: Record<string, unknown>, opportunityId: string): DossierStartContext | null {
  const sourceVersion = text(data.source_version);
  if (!sourceVersion) return null;
  return {
    opportunityId,
    sourceVersion,
    deadline: text(data.deadline),
    preparationAllowed: data.preparation_allowed === true,
  };
}
