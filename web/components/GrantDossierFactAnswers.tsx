'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { actionPath, DOSSIER_ENVELOPE, DOSSIER_FACT_INPUT_LABEL, factAnswerIssues, factAnswersBody,
  type DossierActionContext, type DossierFactField } from '@/lib/dossier-actions';
import { useWriteAction, type WriteRequest } from '@/lib/use-write-action';
import { WRITE_SUBJECTS } from '@/lib/write-action';

export function GrantDossierFactAnswers({ context }: { context: DossierActionContext }) {
  const router = useRouter();
  const [values, setValues] = useState<Partial<Record<DossierFactField, string>>>({});
  const [pending, setPending] = useState<WriteRequest | null>(null);
  const write = useWriteAction({ envelope: DOSSIER_ENVELOPE, subject: WRITE_SUBJECTS.dossier });
  const fields = context.missingFactFields ?? [];
  const issues = factAnswerIssues(context, values);
  if (fields.length === 0) return null;

  async function save() {
    const request = pending ?? { url: actionPath(context, 'answer_safe_facts')!,
      body: factAnswersBody(context, values, `fact-answers-${crypto.randomUUID()}`), action: 'answer_safe_facts' };
    setPending(request);
    const result = await write.send(request);
    if (result.outcome.kind === 'applied') {
      setPending(null);
      write.finish('답변을 저장했습니다. 준비 상태를 확인해 주세요.');
      router.refresh();
    } else if (result.outcome.kind !== 'failed') {
      setPending(null);
    }
  }

  return <form className="support-form" onSubmit={(event) => {
    event.preventDefault();
    if (!write.sending && (pending || issues.length === 0)) void save();
  }}>
    <h3>준비에 필요한 매장 정보</h3>
    <p className="reg-hint">이 준비실에 사용할 정보만 입력합니다. 등록된 매장 정보는 바꾸지 않습니다.</p>
    <fieldset disabled={write.sending || pending !== null} className="dossier-fact-fields">
      <legend className="sr-only">필요한 정보 {fields.length}개</legend>
      {fields.map((field) => <div key={field}>
        <label htmlFor={`dossier-fact-${field}`}>{DOSSIER_FACT_INPUT_LABEL[field]}</label>
        <input id={`dossier-fact-${field}`} type="text"
          disabled={write.sending || pending !== null}
          inputMode={field === 'annual_revenue_krw' || field === 'employee_count' ? 'numeric' : 'text'}
          value={values[field] ?? ''} maxLength={field === 'annual_revenue_krw' || field === 'employee_count' ? 19 : 512}
          onChange={(event) => setValues((old) => ({ ...old, [field]: event.target.value }))} />
      </div>)}
    </fieldset>
    {write.notice && <p role="status" className="shell-warn">{pending
      ? '저장 결과를 확인하지 못했습니다. 아래 버튼으로 다시 확인해 주세요.' : write.notice}</p>}
    {pending && !write.sending && <p className="reg-hint">입력한 내용은 유지했습니다. 같은 입력으로 저장 결과를 다시 확인합니다.</p>}
    {!pending && issues.length > 0 && <p className="reg-hint">{issues[0].message}</p>}
    <button type="submit" className="button" aria-busy={write.sending}
      disabled={write.sending || (!pending && issues.length > 0)}>
      {pending && !write.sending ? '저장 결과 다시 확인하기' : '필요한 정보 저장하기'}
    </button>
  </form>;
}
