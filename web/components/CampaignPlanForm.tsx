'use client';

import { useRouter } from 'next/navigation';
import { useState } from 'react';

import {
  BENEFIT_TYPES,
  CAMPAIGN_ACK_ENVELOPE,
  CAMPAIGN_DRAFT_ENVELOPE,
  CAMPAIGN_PLAN_ENVELOPE,
  REFERENCE_ONLY_TEXT,
  campaignDraftPayload,
  factToken,
  mixedUnitSummary,
  planFailureReason,
  planIssues,
  planPayload,
  referenceOnlyOf,
  segmentPayload,
  unitAcknowledgementPayload,
  type MixedUnits,
  type PlanDraft,
} from '@/lib/campaign-plan';
import { useWriteAction } from '@/lib/use-write-action';
import { WRITE_SUBJECTS } from '@/lib/write-action';

/**
 * F10 **발송안** 만들기 (PLAN_54 C7 Phase 7 · PLAN_14).
 *
 * 🔴 기회 조회는 *"지금 캠페인을 보내도 좋습니다"* 까지 말해 놓고 거기서 끝났다.
 *    발송안을 만드는 문도 BFF 도 있었는데 **부르는 화면이 0장**이었고, 그 앞의 두 문
 *    (세그먼트 · 캠페인 초안)은 **BFF 조차 없었다.**
 *
 * 🔒 **아무것도 발송하지 않는다.** 만들어지는 것은 `status: 'preview'` 인 발송안이고,
 *    실제 발송은 캠페인별 사전 승인 뒤 outbox 로만 가능하다(PLAN_14). 친구톡 템플릿
 *    심사는 사람이 하는 외부 절차라 화면이 "심사 통과" 를 주장하지 않는다.
 *
 * 🔒 **서버가 정본이지만 미리 막아 준다.** 백엔드는 여섯 조건을 한꺼번에 보고 전부
 *    422 하나로 답하며, BFF 는 그것을 *"입력을 확인해 주세요"* 로 접는다 — 문자를 다
 *    쓴 뒤 그 한 줄을 받으면 무엇이 틀렸는지 알 방법이 없다.
 */

export type MenuChoice = { readonly id: string; readonly name: string };

const EMPTY: Omit<PlanDraft, 'campaignId'> = {
  templateVersion: '',
  messageBody: '',
  benefitType: 'percent_discount',
  benefitValue: 10,
  menuIds: [],
  inventoryCap: 20,
  validFrom: '',
  validUntil: '',
  budgetCapKrw: 50_000,
  marginFloorRate: 0.2,
  scheduledAt: '',
  expectedCostKrw: 0,
};

export function CampaignPlanForm({
  storeId,
  opportunityId,
  recommended,
  menus,
  mixedUnits,
}: {
  storeId: string;
  opportunityId: string | null;
  /** 백엔드는 `recommend_campaign` 기회에서만 발송안을 받는다. */
  recommended: boolean;
  menus: readonly MenuChoice[];
  /** 재고 단위가 섞여 점주 확인이 필요한 기회의 확인 대상 (P71-F040b). */
  mixedUnits?: MixedUnits;
}) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [campaignId, setCampaignId] = useState('');
  const [draft, setDraft] = useState(EMPTY);
  // 백엔드가 '단위 확인 필요' 이유 코드를 준 뒤에만 확인 버튼을 보여 준다.
  const [needsAck, setNeedsAck] = useState(false);
  const write = useWriteAction({
    // 🔒 기본은 사슬의 앞 두 칸(`{item}`)이다. 마지막 칸만 봉투가 달라 그 요청에서
    //    덮어쓴다 — 한 화면에 두 계열이 있다는 사실을 코드가 그대로 말하게 둔다.
    envelope: CAMPAIGN_DRAFT_ENVELOPE,
    subject: WRITE_SUBJECTS.campaign,
  });

  // 🔒 **추천이 아니면 문을 열지 않는다.** 백엔드가
  //    `only a recommend_campaign opportunity can create a plan` 로 막으므로,
  //    버튼을 두면 눌러 봐야 422 다 — 그리고 그 422 는 "입력을 확인하세요" 로 보인다.
  if (!recommended || !opportunityId) {
    return (
      <section className="pending-wiring">
        <p className="pending-wiring-what">지금은 발송안을 만들 수 없습니다.</p>
        <p className="pending-wiring-owner">
          위의 판정이 <b>보내도 좋다</b>로 바뀌면 여기에서 발송안을 만들 수 있습니다.
        </p>
      </section>
    );
  }

  // ⚠️ `datetime-local` 값은 시간대가 없다. 화면에는 그대로 두고 **판정·전송 때만**
  //    서울 오프셋을 붙인다 — ISO 를 state 에 담으면 입력칸이 값을 못 그린다.
  const full: PlanDraft = {
    ...draft,
    campaignId,
    validFrom: localToIso(draft.validFrom),
    validUntil: localToIso(draft.validUntil),
    scheduledAt: localToIso(draft.scheduledAt),
  };
  const issues = planIssues(full);
  const sending = write.sending;
  const token = factToken(draft.benefitType, draft.benefitValue);

  async function submit() {
    const key = crypto.randomUUID();
    let campaign = campaignId;

    // ── 1단계: 세그먼트 ──────────────────────────────────────────────────
    // 🔒 사슬이 셋이다(세그먼트 → 캠페인 초안 → 발송안). 앞 칸이 실패하면 **멈춘다** —
    //    가리킬 것이 없는 참조로 다음 칸을 만들지 않는다.
    if (!campaign) {
      const segment = await write.send({
        url: '/api/growth/customer-segments',
        action: 'segment',
        body: segmentPayload({ storeId, name: '단골 손님', minVisits: 3, frequencyCap: 1 }),
      });
      const segmentId = idOf(segment.payload);
      if (segment.outcome.kind !== 'applied' || !segmentId) {
        write.block('고객 그룹을 만들지 못했습니다.');
        return;
      }

      // ── 2단계: 캠페인 초안 ────────────────────────────────────────────
      const drafted = await write.send({
        url: '/api/growth/campaigns',
        action: 'campaign',
        body: campaignDraftPayload({
          storeId,
          segmentId,
          name: '단골 캠페인',
          // 🔒 발송안의 `template_version` 은 초안의 `templateId` 와 **같아야** 한다
          //    (백엔드가 다르면 422). 그래서 한 값에서 갈라 쓴다.
          templateId: draft.templateVersion || 'kakao-template-v1',
          message: draft.messageBody,
          frequencyCap: 1,
          idempotencyKey: `campaign-draft-${key}`,
        }),
      });
      const draftedId = idOf(drafted.payload);
      if (drafted.outcome.kind !== 'applied' || !draftedId) {
        write.block('캠페인 초안을 만들지 못했습니다.');
        return;
      }
      campaign = draftedId;
      setCampaignId(draftedId);
    }

    // ── 3단계: 발송안 ────────────────────────────────────────────────────
    await createPlan(campaign);
  }

  /**
   * 3단계. 확인 뒤 다시 만들 때도 같은 초안을 가리키도록 따로 둔다.
   *
   * 🔴 재고 단위가 섞였고 점주 확인이 없으면 백엔드가 422 와 이유 코드를 준다. 이 코드를
   *    읽지 못하면 점주는 고칠 수 없는 입력을 계속 고친다. 모르는 오류는 훅이 이미 정한
   *    문장을 그대로 둔다.
   */
  async function createPlan(campaign: string) {
    const { outcome, payload } = await write.send({
      url: `/api/growth/campaign-opportunities/${encodeURIComponent(opportunityId!)}/plans`,
      action: 'plan',
      envelope: CAMPAIGN_PLAN_ENVELOPE,
      body: planPayload(
        {
          ...full,
          campaignId: campaign,
          templateVersion: draft.templateVersion || 'kakao-template-v1',
        },
        `campaign-plan-${crypto.randomUUID()}`,
      ),
    });
    if (outcome.kind === 'applied') {
      setNeedsAck(false);
      // 🔒 참고용 비교로 열린 발송안이면 그 사실을 성공 문장에 남긴다.
      write.finish(
        referenceOnlyOf(payload)
          ? `발송안을 만들었습니다. ${REFERENCE_ONLY_TEXT} 아직 아무에게도 나가지 않았습니다.`
          : '발송안을 만들었습니다. 아직 아무에게도 나가지 않았습니다.',
      );
      router.refresh();
      return;
    }
    const reason = planFailureReason(payload);
    if (reason === 'acknowledgement_required') {
      if (mixedUnits) {
        setNeedsAck(true);
        write.block('재고 단위가 섞여 있어 발송안을 만들기 전에 확인이 필요합니다.');
      } else {
        // 확인할 구성을 모르는 옛 기회다. 기회를 다시 조회해야 구성이 실린다.
        write.block('재고 단위를 확인할 수 없습니다. 화면을 새로 고쳐 기회를 다시 확인해 주세요.');
      }
    } else if (reason === 'composition_changed') {
      setNeedsAck(false);
      write.block('재고 단위 구성이 바뀌었습니다. 화면을 새로 고쳐 기회를 다시 확인해 주세요.');
    }
  }

  /** 점주가 단위가 섞인 재고를 확인하고, 같은 초안으로 발송안을 다시 만든다. */
  async function confirmUnits() {
    if (!mixedUnits || !campaignId) return;
    const { outcome, payload } = await write.send({
      url: `/api/growth/campaign-opportunities/${encodeURIComponent(opportunityId!)}/inventory-unit-acknowledgements`,
      action: 'unit-acknowledgement',
      envelope: CAMPAIGN_ACK_ENVELOPE,
      body: unitAcknowledgementPayload(mixedUnits.fingerprint),
    });
    if (planFailureReason(payload) === 'composition_changed') {
      setNeedsAck(false);
      write.block('재고 단위 구성이 바뀌었습니다. 화면을 새로 고쳐 기회를 다시 확인해 주세요.');
      return;
    }
    // 🔒 권한은 기다려서 풀리지 않는다. 누가 확인할 수 있는지를 말한다.
    if (outcome.kind === 'denied') {
      write.block('단위가 섞인 재고는 점주 또는 본사 관리자만 확인할 수 있습니다.');
      return;
    }
    if (outcome.kind !== 'applied') return;
    await createPlan(campaignId);
  }

  if (!open) {
    return (
      <section className="pending-wiring">
        <p className="pending-wiring-what">발송안을 만들 수 있습니다.</p>
        <p className="pending-wiring-owner">
          만들어지는 것은 <b>미리보기</b>입니다 — 이 화면은 아무에게도 보내지 않습니다.
        </p>
        <div className="actions">
          <button className="button secondary" type="button" onClick={() => setOpen(true)}>
            발송안 만들기
          </button>
        </div>
      </section>
    );
  }

  return (
    <section className="pending-wiring">
      <p className="pending-wiring-what">발송안 (미리보기)</p>
      <div className="support-form">
        <label htmlFor="plan-benefit-type">어떤 혜택인가요</label>
        <select
          id="plan-benefit-type"
          value={draft.benefitType}
          onChange={(event) => setDraft({ ...draft, benefitType: event.target.value })}
        >
          {BENEFIT_TYPES.map((type) => (
            <option key={type.value} value={type.value}>
              {type.label}
            </option>
          ))}
        </select>

        <label htmlFor="plan-benefit-value">얼마나</label>
        <input
          id="plan-benefit-value"
          type="number"
          min={1}
          value={draft.benefitValue}
          onChange={(event) => setDraft({ ...draft, benefitValue: Number(event.target.value) })}
        />
        {/* 🔒 문자에 그대로 들어가야 하는 표기를 **먼저** 알려 준다. */}
        <p className="reg-hint">문자에 “{token}” 라고 그대로 적어야 합니다.</p>

        <label htmlFor="plan-menus">어떤 메뉴에</label>
        <select
          id="plan-menus"
          multiple
          value={[...draft.menuIds]}
          onChange={(event) =>
            setDraft({
              ...draft,
              menuIds: [...event.target.selectedOptions].map((option) => option.value),
            })
          }
        >
          {menus.map((menu) => (
            <option key={menu.id} value={menu.id}>
              {menu.name}
            </option>
          ))}
        </select>
        {menus.length === 0 ? (
          <p className="shell-warn">
            메뉴 목록을 읽지 못했습니다. 마진 화면에서 메뉴와 원가를 먼저 입력해 주세요.
          </p>
        ) : null}

        <label htmlFor="plan-valid-from">혜택 시작</label>
        <input
          id="plan-valid-from"
          type="datetime-local"
          value={draft.validFrom}
          onChange={(event) => setDraft({ ...draft, validFrom: event.target.value })}
        />

        <label htmlFor="plan-valid-until">혜택 종료</label>
        <input
          id="plan-valid-until"
          type="datetime-local"
          value={draft.validUntil}
          onChange={(event) => setDraft({ ...draft, validUntil: event.target.value })}
        />

        <label htmlFor="plan-scheduled-at">보내는 시각</label>
        <input
          id="plan-scheduled-at"
          type="datetime-local"
          value={draft.scheduledAt}
          onChange={(event) => setDraft({ ...draft, scheduledAt: event.target.value })}
        />

        <label htmlFor="plan-budget">예산 상한 (원)</label>
        <input
          id="plan-budget"
          type="number"
          min={0}
          value={draft.budgetCapKrw}
          onChange={(event) => setDraft({ ...draft, budgetCapKrw: Number(event.target.value) })}
        />

        <label htmlFor="plan-cost">예상 비용 (원)</label>
        <input
          id="plan-cost"
          type="number"
          min={0}
          value={draft.expectedCostKrw}
          onChange={(event) => setDraft({ ...draft, expectedCostKrw: Number(event.target.value) })}
        />

        <label htmlFor="plan-message">문자 내용</label>
        <textarea
          id="plan-message"
          rows={4}
          value={draft.messageBody}
          onChange={(event) => setDraft({ ...draft, messageBody: event.target.value })}
          placeholder={`예) 오늘 ${token} 혜택을 확인하세요.`}
        />

        {/* 🔴 **보내기 전에** 무엇이 막는지 전부 보여 준다. 서버는 여섯 조건을 한꺼번에
            보고 422 하나로 답하고, 그 422 는 화면에서 "입력을 확인하세요" 로만 보인다. */}
        {issues.length > 0 ? (
          <ul className="support-issues">
            {issues.map((issue) => (
              <li key={issue}>{issue}</li>
            ))}
          </ul>
        ) : null}

        {/* 🔴 백엔드가 확인이 필요하다고 답한 뒤에만 보인다. 점주가 무엇을 확인하는지
            단위별 수량과 함께 말한다. 확인은 이 단위 구성에 대해서만 유효하다. */}
        {needsAck && mixedUnits ? (
          <div className="shell-warn" role="group" aria-labelledby="plan-unit-ack-title">
            <p id="plan-unit-ack-title">
              <b>재고 단위가 섞여 있습니다</b>
            </p>
            <p>{mixedUnitSummary(mixedUnits.totalsByUnit)}</p>
            <p>
              단위가 섞여 재고 비교가 정확하지 않을 수 있습니다. 혜택 수량 상한은 단위를 무시한
              재고 합계와 비교하며 참고용입니다. 점주 또는 본사 관리자가 이를 확인하면 발송안을
              만들 수 있습니다.
            </p>
            <div className="actions">
              <button
                className="button"
                type="button"
                disabled={sending}
                onClick={() => void confirmUnits()}
              >
                확인하고 발송안 만들기
              </button>
            </div>
          </div>
        ) : null}

        <div className="actions">
          <button
            className="button"
            type="button"
            disabled={sending || issues.length > 0}
            onClick={() => void submit()}
          >
            {sending ? '만드는 중…' : '발송안 만들기'}
          </button>
          <button
            className="button secondary"
            type="button"
            disabled={sending}
            onClick={() => setOpen(false)}
          >
            닫기
          </button>
        </div>

        {write.notice ? (
          <p
            className={write.phase.kind === 'blocked' ? 'shell-warn' : 'reg-hint'}
            role="status"
          >
            {write.notice}
          </p>
        ) : null}
      </div>
    </section>
  );
}

/** `datetime-local` 은 시간대가 없다 — 서울 기준으로 읽어 오프셋을 붙인다. */
function localToIso(value: string): string {
  return value ? `${value}:00+09:00` : '';
}

function idOf(payload: unknown): string | null {
  if (typeof payload !== 'object' || payload === null) return null;
  const item = (payload as Record<string, unknown>).item;
  const source = typeof item === 'object' && item !== null ? (item as Record<string, unknown>) : (payload as Record<string, unknown>);
  const id = source.id;
  return typeof id === 'string' && id ? id : null;
}
