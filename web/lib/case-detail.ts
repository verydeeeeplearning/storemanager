/**
 * F09 사고 · F08 문의 **상세**의 순수 판정 (PLAN_54 C7 Phase 2).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * 상세 라우트도 BFF 도 둘 다 있었다 — `GET /v1/incidents/{id}` · `/v1/customer-cases/{id}`
 * 와 `web/app/api/{incidents,customer-cases}/[id]/route.ts`. 그런데 **화면이 0장**이라
 * 그 문을 지나는 사람이 아무도 없었다. 목록은 종류 라벨 하나만 그리고 있어서 문의 다섯
 * 건이 *"문의"* 다섯 줄이었고, 눌러 들어갈 곳도 없었다.
 *
 * ## 🔒 여기서 하지 않는 것
 *
 * **행동을 만들지 않는다.** 사고 종결·문의 답변은 승인 경계를 지나는 별도 걸음이고
 * (C7 Phase 3·4), 그 배선 없이 버튼만 두면 점주가 100% 실패하는 자리를 만든다.
 * 이 화면은 *"무슨 일이고 지금 어디까지 왔는가"* 까지만 말한다.
 *
 * 🔒 **모르는 모양은 `null`** 이다. 상세에서 기본값으로 접으면 "아무 일 없음"처럼 보이는데,
 *    사고 화면에서 그것은 가장 비싼 거짓말이다.
 */

import { displayDateTime } from './display-date';
import { LIST_KIND_LABEL, LIST_STATE_LABEL } from '@/lib/feature-views';
import { parseCustomerReplyContext, type CustomerReplyContext } from '@/lib/customer-reply';
import type { DossierActionContext, DossierStartContext } from '@/lib/dossier-actions';
import type { OrderProposalContext } from '@/lib/order-actions';
import type { RequirementConfirmContext } from '@/lib/grant-requirement-confirmation';
import {
  customerSensitivityLabel,
  incidentEventLabel,
  incidentLimitationLabel,
  incidentSeverityLabel,
  runbookStatusLabel,
} from '@/lib/feature-vocab';

export type DetailFact = { readonly label: string; readonly value: string };
export type DossierDraftPreview = {
  readonly version: number;
  readonly fields: readonly { readonly label: string; readonly value: string | null; readonly source: string }[];
  readonly conflictCount: number;
  readonly citations: readonly string[];
};

export type CaseDetail = {
  readonly id: string;
  /** 제목 자리 — 종류의 우리말. 요약 DTO 에도 상세 DTO 에도 자유 문구 제목은 없다. */
  readonly kind: string;
  readonly state: string;
  /**
   * 상태의 **원문 코드**. 🔒 사람 말과 따로 싣는다 — 조치를 열지 말지는 계약 값으로
   * 판단해야 하고, 번역 문구로 판단하면 문구를 다듬는 순간 조치가 사라진다.
   */
  readonly stateCode: string;
  /**
   * 낙관적 잠금의 기대 버전. 🔒 쓰기 요청이 **전부** 이것을 싣는다
   * (`expectedVersion`) — 없으면 조치를 열지 않는다(눌러 봐야 422 다).
   */
  readonly version: number | null;
  readonly facts: readonly DetailFact[];
  /** 사고만 있다. 문의는 상호작용이 사실 목록이라 여기 싣지 않는다. */
  readonly timeline: readonly DetailFact[];
  /** 이 화면이 **하지 않는 일**. 비어 있으면 안 된다. */
  readonly limits: readonly string[];
  /**
   * 문의에만 있는 **조치 판단 재료** (PLAN_54 C7 Phase 4).
   *
   * 🔒 표시용 사실과 따로 싣는다 — 조치를 열지 말지는 계약 값으로 판단해야 하고,
   *    사람 말로 판단하면 문구를 다듬는 순간 조치가 사라진다. 사고에는 없다(`undefined`).
   */
  readonly reply?: CustomerReplyContext | null;
  /**
   * 발주안에만 있는 **조치 판단 재료** (PLAN_54 C8 Phase 6).
   *
   * 🔒 `reply` 와 같은 이유로 사람 말과 따로 싣는다 — 무엇을 열지는 계약 값(판 번호·
   *    줄의 단위)으로 판단해야 한다. 사고·문의에는 없다(`undefined`).
   */
  readonly order?: OrderProposalContext | null;
  /**
   * **레포 밖으로** 나가는 출처 링크 (PLAN_54 C9 Phase 4).
   *
   * 🔒 `back` 과 다르다 — 이것은 점주가 **직접 접수하러 가야 하는 곳**이다. 지원사업
   *    상세는 "접수는 직접 하셔야 합니다" 라고 말하는 화면이라, 갈 곳을 함께 주지
   *    않으면 그 문장은 안내가 아니라 떠넘기기가 된다. 사고·문의에는 없다.
   */
  readonly sourceLink?: { readonly label: string; readonly href: string } | null;
  /**
   * 공고 상세에만 있는 **준비 시작 재료** (PLAN_54 C9 Phase 6).
   *
   * 🔒 `reply`·`order` 와 같은 이유로 사람 말과 따로 싣는다 — 시작할지 말지는
   *    계약 값(준비 가능 여부·공고 판 번호)으로 판단해야 하고, 문구를 다듬는
   *    순간 조치가 사라지는 자리를 만들지 않는다.
   */
  readonly grantStart?: DossierStartContext | null;
  /**
   * 공고 상세에만 있는 **요건 확인 재료** (P71-F030 후보 3).
   *
   * 🔒 `grantStart` 와 같은 이유로 사람 말과 따로 싣는다. 확인 버튼을 열지는 봉투의
   *    `available_actions` 로 판단하고, 문구를 다듬는 순간 버튼이 사라지게 하지 않는다.
   */
  readonly grantConfirm?: RequirementConfirmContext | null;
  /** 준비실에만 있는 **조치 판단 재료**. 봉투의 `available_actions` 가 여기 담긴다. */
  readonly dossier?: DossierActionContext | null;
  readonly dossierDrafts?: readonly DossierDraftPreview[];
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value !== '' ? value : null;
}

/** 서울 기준 시각. ⚠️ 브라우저 기본 시간대로 그리면 보는 사람마다 다른 시각이 뜬다. */
export function moment(iso: unknown): string | null {
  return displayDateTime(text(iso));
}

function fact(label: string, value: string | null): DetailFact[] {
  return value ? [{ label, value }] : [];
}

export function parseIncidentDetail(payload: unknown): CaseDetail | null {
  const data = record(payload);
  if (!data) return null;
  const id = text(data.incidentId);
  const kind = text(data.incidentType);
  const state = text(data.state);
  if (!id || !kind || !state) return null;

  const timeline = Array.isArray(data.timeline) ? data.timeline : [];
  const limitations = Array.isArray(data.limitations)
    ? data.limitations.filter((item): item is string => typeof item === 'string')
    : [];
  return {
    id,
    kind: LIST_KIND_LABEL[kind] ?? kind,
    state: LIST_STATE_LABEL[state] ?? state,
    stateCode: state,
    version: typeof data.version === 'number' ? data.version : null,
    facts: [
      ...fact('심각도', incidentSeverityLabel(data.severity)),
      ...fact('시작', moment(data.startedAt)),
      ...fact('다음 확인', moment(data.nextCheckAt)),
      ...fact('종결', moment(data.resolvedAt)),
      ...fact('담당', text(data.ownerRef) ?? (data.ownerRef === null ? '아직 없음' : null)),
      ...fact('대응 절차', runbookStatusLabel(data.runbookStatus)),
      // 🔴 **사람이 먼저 해야 하는 사고가 있다**(안전·의료·개인정보). 그 사실이 화면에
      //    없으면 점주는 시스템이 알아서 하는 줄 안다 — 이 제품이 가장 피해야 할 오해다.
      ...fact('사람이 먼저', data.humanFirstRequired === true ? (text(data.humanFirstCta) ?? '즉시 사람이 대응해야 합니다') : null),
      ...fact('사실 기록', `${Array.isArray(data.facts) ? data.facts.length : 0}건`),
    ],
    timeline: timeline.flatMap((entry) => {
      const row = record(entry);
      // 🔒 사건 종류는 **상태가 아니다.** 같은 표로 번역하면 겹치지 않는 셋이 영문으로 샌다.
      const kindText = row && incidentEventLabel(row.eventType);
      const at = row && moment(row.occurredAt);
      return kindText && at ? [{ label: at, value: kindText }] : [];
    }),
    // 🔴 백엔드가 이미 계산해 실어 보내는 한계를 **읽는 곳이 0건**이었다.
    //    `IncidentDTO.limitations` 세 줄은 사고 화면에서 가장 중요한 문장이다.
    limits: [
      ...limitations.map(incidentLimitationLabel),
      // 🔴 **버튼을 만들지 않은 이유를 말한다.** 검토된 런북이 없으면 단계 기록은
      //    도메인이 409 로 막는다(`incident.py:449`). 이유 없이 빈 자리로 두면
      //    점주는 기능이 고장난 줄 안다.
      ...(data.runbookBlocker === 'reviewed_runbook_required'
        ? ['검토된 대응 절차가 없어 단계별 기록은 열리지 않습니다 — 종결은 할 수 있습니다.']
        : []),
      '이 화면은 외부로 연락하지 않습니다 — 119·업체 연락은 사람이 직접 해야 합니다.',
      '기록은 접수된 사실만 보여 줍니다 — 원인 판단이 아닙니다.',
    ],
  };
}

export function parseCustomerCaseDetail(payload: unknown): CaseDetail | null {
  const data = record(payload);
  if (!data) return null;
  const id = text(data.caseId);
  const kind = text(data.caseType);
  const state = text(data.state);
  if (!id || !kind || !state) return null;

  const counted = (value: unknown) => (typeof value === 'number' ? `${value}건` : null);
  return {
    id,
    kind: LIST_KIND_LABEL[kind] ?? kind,
    state: LIST_STATE_LABEL[state] ?? state,
    stateCode: state,
    version: typeof data.version === 'number' ? data.version : null,
    facts: [
      ...fact('민감도', customerSensitivityLabel(data.sensitivity)),
      ...fact('접수', moment(data.openedAt)),
      ...fact('응답 기한', moment(data.slaDueAt)),
      ...fact('마지막 변경', moment(data.updatedAt)),
      ...fact('주고받은 기록', counted(data.interactionCount)),
      ...fact('답변 초안', counted(data.draftCount)),
      // 🔒 커넥터가 없으면 **게시가 자동으로 되지 않는다.** 그 사실을 감추면 점주는
      //    답변을 써 두고 나간 줄 안다.
      ...fact(
        '게시 연결',
        data.connectorState === 'configured' ? '연결됨' : '연결 없음 — 사람이 직접 게시해야 합니다',
      ),
    ],
    timeline: [],
    reply: parseCustomerReplyContext(payload),
    limits: [
      '이 화면은 답변을 게시하거나 고객에게 보내지 않습니다.',
      '게시는 승인 뒤 사람이 직접 하거나 Outbox 가 맡습니다.',
    ],
  };
}
