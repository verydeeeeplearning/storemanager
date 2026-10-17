'use client';

import { useRouter } from 'next/navigation';
import { useRef, useState } from 'react';

import { grantRequirementOutcomeLabel } from '@/lib/feature-vocab';
import {
  REQUIREMENT_CONFIRM_ENVELOPE,
  REQUIREMENT_OUTCOMES,
  REQUIREMENT_OUTCOME_HINT,
  confirmBody,
  confirmIssues,
  confirmPath,
  type RequirementConfirmContext,
  type RequirementOutcome,
} from '@/lib/grant-requirement-confirmation';
import { useWriteAction } from '@/lib/use-write-action';
import { WRITE_SUBJECTS } from '@/lib/write-action';

/**
 * 공고 **요건 확인** 을 기록하는 자리 (PLAN_71 P71-F030 후보 3).
 *
 * 공고에서 자격 요건을 읽지 못한 공고는 '확인 필요' 이고 서류 준비가 막힌다. 점주가 공고 원문을
 * 직접 읽고 이 매장의 결과를 고르면, 그 결과가 판정에 들어가고 지금 공고 개정에서만 쓰인다.
 *
 * 🔒 **버튼을 열지는 백엔드가 정한다.** `canConfirm` 은 봉투의 `available_actions` 에서 온다.
 *    역할, 마감, 읽지 못한 요건이 남았는지를 화면이 짐작하면 눌러 봐야 거부인 버튼이 생긴다.
 * 🔒 **결과를 미리 고르지 않는다.** 기본 선택이 있으면 읽지 않고 누른 기록도 '확인' 이 된다.
 * 🔒 **같은 선택을 다시 보낼 때는 같은 멱등 키를 쓴다.** 응답을 못 받은 재시도가 기록을 두 번
 *    만들지 않게 한다. 선택이 바뀌면 키도 바뀐다.
 * ⚠️ 이 화면은 접수도 서류 생성도 하지 않는다. 기록이 판정을 통과시키면 같은 페이지의 '서류 준비
 *    시작' 이 열린다.
 */
export function GrantRequirementConfirm({
  storeId,
  context,
}: {
  storeId: string;
  context: RequirementConfirmContext | null | undefined;
}) {
  const router = useRouter();
  const write = useWriteAction({
    envelope: REQUIREMENT_CONFIRM_ENVELOPE,
    subject: WRITE_SUBJECTS.requirementConfirm,
  });
  const [choice, setChoice] = useState<RequirementOutcome | null>(null);
  const keyRef = useRef<{ outcome: RequirementOutcome; key: string } | null>(null);

  // 🔒 기록할 수 없는 공고에는 버튼을 만들지 않는다 - 눌러 봐야 거부다.
  if (!context || confirmIssues(context).length > 0) return null;

  async function submit() {
    if (!context || choice === null) return;
    if (keyRef.current?.outcome !== choice) {
      keyRef.current = { outcome: choice, key: `grant-confirm-${crypto.randomUUID()}` };
    }
    const result = await write.send({
      url: confirmPath(context.opportunityId),
      action: 'confirm',
      body: confirmBody(context, {
        storeId,
        outcome: choice,
        idempotencyKey: keyRef.current.key,
      }),
    });
    if (result.outcome.kind !== 'applied') return;
    keyRef.current = null;
    setChoice(null);
    write.finish('요건 확인을 기록했습니다.');
    router.refresh();
  }

  const stale = context.current?.applies === false;
  const again = context.current?.applies === true;
  return (
    <section className="pending-wiring" aria-labelledby="grant-confirm-title">
      <p className="pending-wiring-what" id="grant-confirm-title">
        공고 요건 확인
      </p>
      <p className="reg-hint">
        {stale
          ? '공고가 개정되어 이전 확인은 쓰이지 않습니다. 개정된 공고 원문을 읽고 다시 기록해 주세요.'
          : again
            ? '이미 기록한 확인이 있습니다. 다시 기록하면 가장 나중 기록이 현재 확인이 됩니다.'
            : '공고에서 자격 요건을 읽지 못했습니다. 공고 원문을 직접 읽고 이 매장의 결과를 기록해 주세요.'}{' '}
        기록은 지울 수 없고, 정정하려면 새로 기록합니다. 공고가 개정되면 다시 확인해야 합니다.
      </p>
      <fieldset disabled={write.sending} style={{ minWidth: 0, display: 'grid', gap: '8px' }}>
        <legend>원문을 읽고 확인한 결과를 선택해 주세요.</legend>
        {REQUIREMENT_OUTCOMES.map((outcome) => (
          <label key={outcome}>
            <input
              type="radio"
              name="grant-requirement-outcome"
              checked={choice === outcome}
              onChange={() => setChoice(outcome)}
            />{' '}
            {grantRequirementOutcomeLabel(outcome)} - {REQUIREMENT_OUTCOME_HINT[outcome]}
          </label>
        ))}
      </fieldset>
      <p className="reg-hint">
        이 기록은 서류 준비를 열기 위한 확인이며, 지원 자격이 확정됐다는 뜻이 아닙니다. 접수와 결과는
        해당 기관이 정합니다.
      </p>
      {write.notice && (
        <p className="shell-warn" role="status">
          {write.notice}
        </p>
      )}
      <div className="actions">
        <button
          className="button"
          type="button"
          disabled={write.sending || choice === null}
          onClick={() => void submit()}
        >
          {write.sending ? '기록하는 중…' : '요건 확인 기록'}
        </button>
      </div>
    </section>
  );
}
