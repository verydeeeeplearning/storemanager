'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

import { latestSelection, parseVacancyRevision, type VacancyRevisionRead } from '@/lib/vacancy-revision';

type Candidate = { staffId: string; name: string };
type Load = { kind: 'loading' } | { kind: 'failed' } | { kind: 'ok'; read: VacancyRevisionRead };
type Props = { vacancyId: string; candidates: readonly Candidate[] };

async function loadVacancy(vacancyId: string, signal?: AbortSignal): Promise<VacancyRevisionRead | null> {
  try {
    const response = await fetch(`/api/vacancies/${vacancyId}`, { cache: 'no-store', signal });
    return response.ok ? parseVacancyRevision(await response.json().catch(() => null), vacancyId) : null;
  } catch { return null; }
}

/**
 * 결원에 가능하다고 답한 직원을 고르고 근무표 개정 초안을 만든다 (P71-F019).
 *
 * 🔒 개정 초안은 제안일 뿐이다. 확정 근무는 근무표 승인 절차를 거쳐야 바뀐다. 보내는 값은 직원
 *    id 하나, 또는 선택 제안 id 하나뿐이고 배정과 시간은 서버가 확정 근무표에서 가져온다.
 */
export function VacancyRevisionPanel(props: Props) {
  return <VacancyRevisionContent key={props.vacancyId} {...props} />;
}

function VacancyRevisionContent({ vacancyId, candidates }: Props) {
  const [load, setLoad] = useState<Load>({ kind: 'loading' });
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const keys = useRef(new Map<string, string>());

  const read = useCallback(
    (signal?: AbortSignal) => loadVacancy(vacancyId, signal).then((parsed) => {
        if (signal?.aborted) return;
        setLoad(parsed ? { kind: 'ok', read: parsed } : { kind: 'failed' });
    }),
    [vacancyId],
  );

  useEffect(() => {
    const controller = new AbortController();
    void read(controller.signal);
    return () => controller.abort();
  }, [read]);

  async function send(path: string, body: Record<string, unknown>, failure: string) {
    if (busy) return;
    setBusy(true);
    setMessage(null);
    try {
      const response = await fetch(`/api/vacancies/${vacancyId}/${path}`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(body),
      });
      if (response.status === 409) {
        setMessage('상태가 바뀌었습니다. 최신 상태를 다시 불러옵니다.');
      } else if (!response.ok) {
        setMessage(failure);
        return;
      }
      await read();
    } catch {
      setMessage(failure);
    } finally {
      setBusy(false);
    }
  }

  function keyFor(signature: string): string {
    let key = keys.current.get(signature);
    if (!key) {
      key = crypto.randomUUID();
      keys.current.set(signature, key);
    }
    return key;
  }

  const nameOf = (staffId: string) =>
    candidates.find((item) => item.staffId === staffId)?.name ?? staffId;

  if (load.kind === 'loading') return <p role="status" aria-busy="true">선택 상태를 확인하고 있습니다.</p>;
  if (load.kind === 'failed') {
    return (
      <p role="alert">
        선택 상태를 불러오지 못했습니다. 선택한 직원이 없다고 추정하지 않습니다.{' '}
        <button className="button secondary" type="button" onClick={() => { setLoad({ kind: 'loading' }); void read(); }}>
          다시 불러오기
        </button>
      </p>
    );
  }

  const selection = latestSelection(load.read);
  const revision = load.read.revision;

  return (
    <section aria-label="대체 근무자 선택" data-testid="vacancy-revision">
      <h3>대체 근무자 선택</h3>
      {revision ? (
        <p role="status">
          개정 초안 {revision.version}판을 만들었습니다. 확정 근무표는 아직 바뀌지 않았습니다. 근무표 작성
          화면에서 초안을 확인하고 승인을 요청해 주세요.
        </p>
      ) : selection ? (
        <>
          <p>선택한 직원: <strong>{nameOf(selection.candidateId)}</strong></p>
          <p className="reg-hint">
            개정 초안은 결원이 난 배정만 선택한 직원으로 바꿉니다. 만들어도 확정 근무는 바뀌지 않고,
            별도 승인이 필요합니다.
          </p>
          <button
            className="button"
            type="button"
            disabled={busy}
            onClick={() =>
              void send(
                'revision-drafts',
                { selection_proposal_id: selection.id },
                '개정 초안을 만들지 못했습니다. 직원의 응답이 바뀌었거나 근무표에 새 초안이 있을 수 있습니다.',
              )
            }
          >
            근무표 개정 초안 만들기
          </button>
        </>
      ) : candidates.length === 0 ? (
        <p className="reg-hint">가능하다고 답한 직원이 아직 없습니다.</p>
      ) : (
        <ul>
          {candidates.map((candidate) => (
            <li key={candidate.staffId}>
              {candidate.name}{' '}
              <button
                className="button secondary"
                type="button"
                disabled={busy}
                aria-label={`${candidate.name} 선택`}
                onClick={() =>
                  void send(
                    'selection-proposals',
                    { candidate_id: candidate.staffId, idempotency_key: keyFor(`select:${candidate.staffId}`) },
                    '선택을 저장하지 못했습니다. 다른 직원이 이미 자리를 맡았거나 제한 조건에 맞지 않을 수 있습니다.',
                  )
                }
              >
                선택
              </button>
            </li>
          ))}
        </ul>
      )}
      {message ? <p role="status">{message}</p> : null}
    </section>
  );
}
