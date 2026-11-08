/**
 * 결원 상세에서 선택 제안과 근무표 개정 초안의 상태를 읽는다 (P71-F019).
 *
 * 🔒 개정 초안은 제안일 뿐이다. 확정 근무는 근무표 승인 절차를 거쳐야 바뀐다. 이 파서는 서버가 준
 *    선택 제안과 초안 연결만 읽고, 읽지 못했으면 '선택 없음'으로 접지 않는다.
 */

export type VacancySelectionView = {
  readonly id: string;
  readonly candidateId: string;
  readonly createdAt: string;
};

export type VacancyRevisionPointer = {
  readonly draftId: string;
  readonly cycleId: string;
  readonly version: number;
  readonly selectionProposalId: string;
};

export type VacancyRevisionRead = {
  readonly selections: readonly VacancySelectionView[];
  readonly revision: VacancyRevisionPointer | null;
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

export function parseVacancyRevision(payload: unknown, vacancyId: string): VacancyRevisionRead | null {
  const envelope = record(payload);
  const data = envelope ? record(envelope.data) : null;
  const vacancy = data ? record(data.vacancy) : null;
  if (!data || !vacancy || vacancy.id !== vacancyId || !Array.isArray(data.selection_proposals)) {
    return null;
  }
  const selections: VacancySelectionView[] = [];
  for (const raw of data.selection_proposals) {
    const row = record(raw);
    if (
      !row ||
      row.artifact_kind !== 'selection_proposal' ||
      typeof row.id !== 'string' ||
      typeof row.subject_staff_id !== 'string' ||
      typeof row.created_at !== 'string'
    ) {
      return null;
    }
    selections.push({ id: row.id, candidateId: row.subject_staff_id, createdAt: row.created_at });
  }
  let revision: VacancyRevisionPointer | null = null;
  if (data.revision_draft !== null && data.revision_draft !== undefined) {
    const pointer = record(data.revision_draft);
    if (
      !pointer ||
      typeof pointer.draft_id !== 'string' ||
      typeof pointer.cycle_id !== 'string' ||
      !Number.isInteger(pointer.version) ||
      typeof pointer.selection_proposal_id !== 'string'
    ) {
      return null;
    }
    revision = {
      draftId: pointer.draft_id,
      cycleId: pointer.cycle_id,
      version: pointer.version as number,
      selectionProposalId: pointer.selection_proposal_id,
    };
  }
  return { selections, revision };
}

/** 가장 최근 선택. 서버가 생성 순으로 주므로 마지막 것이다. */
export function latestSelection(read: VacancyRevisionRead): VacancySelectionView | null {
  return read.selections.length === 0 ? null : read.selections[read.selections.length - 1];
}
