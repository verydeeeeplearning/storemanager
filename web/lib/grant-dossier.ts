/**
 * F06 **준비실**(서류 초안) 의 순수 판정 (PLAN_54 C9 Phase 5 · PLAN_04).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * 준비실은 이 제품에서 **가장 깊은 표면**이다 — 읽기 모델이 28필드, 쓰기가 6종,
 * 백엔드 상태기계가 9상태, 전용 마이그레이션(`0060`)에 테이블 여섯 개와 RLS 트리거까지
 * 있다. 그런데 **웹에는 파일 한 줄도 없었다.** 라우트도 BFF 도 실재하는데
 * (`/v1/grants/dossiers/{case_id}` · `web/app/api/grants/dossiers/[...operation]`)
 * 화면이 0장이라 그 전부가 도착한 적이 없다.
 *
 * ## 🔒 화면이 스스로 판단하지 않는 것
 *
 * **"지금 무엇을 할 수 있는가" 는 봉투가 정한다.** `available_actions` 는 백엔드가
 * 상태·신선도·마감·보존기한을 함께 보고 계산한 목록이다(`_dossier_envelope`). 화면이
 * 상태만 보고 스스로 버튼을 정하면 판단이 갈리는 순간 **100% 실패하는 버튼**이 생긴다 —
 * 이 레포가 동의 철회에서 이미 겪었다(점주에게만 보이던 실패).
 *
 * ⚠️ Phase 5 는 **읽기만** 한다. 버튼은 Phase 6 이 붙인다. 그때까지 "지금 할 수 있는 일"
 *    은 글자로만 뜬다 — 할 수 있는 일을 감추는 것보다 낫고, 못 누르는 버튼보다도 낫다.
 */

import type { CaseDetail, DetailFact } from '@/lib/case-detail';
import type { DossierActionContext } from '@/lib/dossier-actions';
import {
  dossierActionLabel,
  dossierJobStatusLabel,
  dossierOutcomeLabel,
  dossierStateLabel,
  storeFactLabel,
} from '@/lib/feature-vocab';
import { goalLabel } from '@/lib/goal-labels';

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value !== '' ? value : null;
}

function strings(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === 'string')
    : [];
}

function rows(value: unknown): Record<string, unknown>[] {
  if (!Array.isArray(value)) return [];
  const out: Record<string, unknown>[] = [];
  for (const item of value) {
    const row = record(item);
    if (row) out.push(row);
  }
  return out;
}

/** 서울 기준 시각. ⚠️ 브라우저 기본 시간대로 그리면 보는 사람마다 다른 시각이 뜬다. */
function moment(value: unknown): string | null {
  const iso = text(value);
  if (!iso) return null;
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return null;
  return new Intl.DateTimeFormat('ko-KR', {
    timeZone: 'Asia/Seoul',
    year: 'numeric',
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(at);
}

/**
 * 준비실 하나.
 *
 * 🔒 `version` 은 **싣는다** — 공고 상세와 반대다. 준비실의 쓰기는 전부
 *    `expected_version` 을 요구하므로(낙관적 잠금), 판 번호를 모르면 어떤 조치도 422 다.
 */
export function parseGrantDossier(payload: unknown): CaseDetail | null {
  const envelope = record(payload);
  const data = record(envelope?.data);
  const caseId = data ? text(data.case_id) : null;
  const state = data ? text(data.state) : null;
  if (!data || !caseId || !state) return null;

  const facts: DetailFact[] = [];
  const deadline = moment(data.deadline);
  if (deadline) {
    facts.push({
      label: data.deadline_passed === true ? '마감 (이미 지났습니다)' : '마감',
      value: deadline,
    });
  }
  facts.push({ label: '목표', value: goalLabel(text(data.goal_ref)) });

  // 🔴 **공고가 바뀌면 이 준비는 통째로 쓸 수 없다.** 백엔드는 `source_changed` 가
  //    참이면 모든 조치를 닫는다(`usable`). 그 사실을 화면이 말하지 않으면 점주는
  //    버튼이 사라진 이유를 알 방법이 없다.
  if (data.source_changed === true) {
    facts.push({
      label: '공고가 바뀌었습니다',
      value: '준비를 시작한 뒤 공고 내용이 바뀌어, 지금 준비한 것을 그대로 쓸 수 없습니다.',
    });
  }

  const retention = moment(data.retention_until);
  if (retention) {
    facts.push({
      label: data.retention_expired === true ? '보존 기한 (이미 지났습니다)' : '보존 기한',
      value: retention,
    });
  }

  const questions = rows(data.questions);
  if (questions.length > 0) {
    const pending = questions.filter((question) => question.answered !== true);
    facts.push({
      label: '채워야 할 매장 정보',
      value:
        pending.length === 0
          ? '모두 채웠습니다'
          : pending.map((question) => storeFactLabel(String(question.field))).join(' · '),
    });
  }

  const documents = rows(data.document_candidates);
  if (documents.length > 0) {
    const chosen = documents.filter((item) => text(item.selected_at) !== null).length;
    facts.push({
      label: '제출할 서류',
      value: `${documents.length}개 중 ${chosen}개를 골랐습니다`,
    });
  }

  // 🔒 **에이전트 작업은 있는 그대로 말한다.** 참조만 있고 상태가 없는 경우가 실재한다
  //    (`deep_agent_jobs` 행이 사라졌거나 아직 안 생겼을 때) — 그때 "진행 중" 이라고
  //    말하면 영원히 오지 않는 것을 기다리게 된다.
  const jobRef = text(data.deep_agent_job_ref);
  const jobStatus = text(data.deep_agent_job_status);
  if (jobRef || jobStatus) {
    facts.push({
      label: '자료 수집',
      value: jobStatus
        ? dossierJobStatusLabel(jobStatus)
        : '작업 기록을 찾지 못했습니다. 담당자에게 알려 주세요.',
    });
  }

  const artifacts = rows(data.artifacts);
  if (artifacts.length > 0) {
    facts.push({ label: '초안', value: `${artifacts.length}판까지 나왔습니다` });
  }

  const actions = strings(envelope?.available_actions);
  facts.push({
    label: '지금 할 수 있는 일',
    // 🔒 비어 있는 것도 **말한다.** 조용히 빼면 "아직 안 그렸다" 와 구별되지 않는다.
    value:
      actions.length === 0
        ? '지금은 없습니다 (마감·보존 기한·공고 변경 중 하나가 막고 있습니다)'
        : actions.map(dossierActionLabel).join(' · '),
  });

  return {
    id: caseId,
    kind: '지원사업 서류 준비',
    state: dossierStateLabel(state),
    stateCode: state,
    version: typeof data.version === 'number' ? data.version : null,
    facts,
    timeline: timeline(data),
    limits: limits(data),
    dossier: {
      caseId,
      version: typeof data.version === 'number' ? data.version : null,
      actions,
      // 🔒 **아직 안 고른 것만** 넘긴다 — 이미 고른 서류에 버튼을 다시 달면
      //    누르는 순간 상태기계가 거절한다.
      unselectedDocuments: documents
        .filter((item) => text(item.selected_at) === null)
        .map((item) => String(item.document_ref)),
    },
  };
}

/** 접수·보완·결과 — **사람이 기록한 것**만 여기 온다. */
function timeline(data: Record<string, unknown>): DetailFact[] {
  const entries: DetailFact[] = [];
  const created = moment(data.created_at);
  if (created) entries.push({ label: created, value: '준비를 시작했습니다' });

  const submission = record(data.manual_submission);
  if (submission) {
    const at = moment(submission.submitted_at);
    entries.push({
      label: at ?? '시각 미상',
      // 🔒 **"접수됐다" 가 아니라 "접수했다고 기록하셨다"** 다. 이 제품은 포털의 수신을
      //    확인하지 않는다 — 계약도 그렇게 말한다(`provider_receipt_confirmed: false`).
      value: `${text(submission.portal) ?? '포털 미상'} 에 접수했다고 기록하셨습니다`,
    });
  }

  for (const supplement of rows(data.supplements)) {
    const at = moment(supplement.recorded_at);
    const fields = strings(supplement.requested_fields).map(storeFactLabel);
    entries.push({
      label: at ?? '시각 미상',
      value: fields.length > 0 ? `보완 요청 — ${fields.join(' · ')}` : '보완 요청을 받았습니다',
    });
  }

  const result = record(data.result);
  if (result) {
    const at = moment(result.recorded_at);
    entries.push({
      label: at ?? '시각 미상',
      value: `결과 — ${dossierOutcomeLabel(String(result.outcome))}`,
    });
  }
  return entries;
}

/** 이 화면이 **하지 않는 일** — 계약에서 읽는다. */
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
  const submission = record(data.manual_submission);
  if (submission) {
    said.push(
      '접수 여부는 점주가 적어 주신 기록입니다. 포털이 실제로 받았는지는 확인하지 않습니다.',
    );
  }
  return said;
}
