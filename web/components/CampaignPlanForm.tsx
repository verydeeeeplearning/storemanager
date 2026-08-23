'use client';

import { useRouter } from 'next/navigation';
import { useState } from 'react';

import {
  BENEFIT_TYPES,
  campaignDraftPayload,
  factToken,
  planIssues,
  planPayload,
  segmentPayload,
  type PlanDraft,
} from '@/lib/campaign-plan';
import { incidentActionOutcome } from '@/lib/incident-closure';
import { WRITE_SUBJECTS, writeCopy } from '@/lib/write-action';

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

type Phase =
  | { kind: 'idle' }
  | { kind: 'sending' }
  | { kind: 'blocked'; text: string }
  | { kind: 'done'; text: string };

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

async function post(url: string, body: unknown): Promise<Response> {
  return fetch(url, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(body),
  });
}

export function CampaignPlanForm({
  storeId,
  opportunityId,
  recommended,
  menus,
}: {
  storeId: string;
  opportunityId: string | null;
  /** 백엔드는 `recommend_campaign` 기회에서만 발송안을 받는다. */
  recommended: boolean;
  menus: readonly MenuChoice[];
}) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [campaignId, setCampaignId] = useState('');
  const [draft, setDraft] = useState(EMPTY);
  const [phase, setPhase] = useState<Phase>({ kind: 'idle' });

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
  const sending = phase.kind === 'sending';
  const token = factToken(draft.benefitType, draft.benefitValue);

  async function submit() {
    setPhase({ kind: 'sending' });
    const key = crypto.randomUUID();
    let campaign = campaignId;

    // ── 1단계: 세그먼트 ──────────────────────────────────────────────────
    // 🔒 사슬이 셋이다(세그먼트 → 캠페인 초안 → 발송안). 앞 칸이 실패하면 **멈춘다** —
    //    가리킬 것이 없는 참조로 다음 칸을 만들지 않는다.
    if (!campaign) {
      let segmentId: string;
      try {
        const response = await post(
          '/api/growth/customer-segments',
          segmentPayload({ storeId, name: '단골 손님', minVisits: 3, frequencyCap: 1 }),
        );
        const payload: unknown = await response.json().catch(() => null);
        const id = idOf(payload);
        if (!response.ok || !id) {
          setPhase({ kind: 'blocked', text: '고객 그룹을 만들지 못했습니다.' });
          return;
        }
        segmentId = id;
      } catch {
        setPhase({ kind: 'blocked', text: '고객 그룹을 만들지 못했습니다.' });
        return;
      }

      // ── 2단계: 캠페인 초안 ────────────────────────────────────────────
      try {
        const response = await post(
          '/api/growth/campaigns',
          campaignDraftPayload({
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
        );
        const payload: unknown = await response.json().catch(() => null);
        const id = idOf(payload);
        if (!response.ok || !id) {
          setPhase({ kind: 'blocked', text: '캠페인 초안을 만들지 못했습니다.' });
          return;
        }
        campaign = id;
        setCampaignId(id);
      } catch {
        setPhase({ kind: 'blocked', text: '캠페인 초안을 만들지 못했습니다.' });
        return;
      }
    }

    // ── 3단계: 발송안 ────────────────────────────────────────────────────
    try {
      const response = await post(
        `/api/growth/campaign-opportunities/${encodeURIComponent(opportunityId!)}/plans`,
        planPayload(
          {
            ...full,
            campaignId: campaign,
            templateVersion: draft.templateVersion || 'kakao-template-v1',
          },
          `campaign-plan-${key}`,
        ),
      );
      const outcome = incidentActionOutcome(
        response.status,
        await response.json().catch(() => null),
      );
      if (outcome.kind === 'applied' || response.status === 201) {
        setPhase({ kind: 'done', text: '발송안을 만들었습니다. 아직 아무에게도 나가지 않았습니다.' });
        router.refresh();
        return;
      }
      setPhase({ kind: 'blocked', text: writeCopy(outcome, WRITE_SUBJECTS.campaign) });
    } catch {
      setPhase({ kind: 'blocked', text: '발송안을 만들지 못했습니다. 잠시 후 다시 시도해 주세요.' });
    }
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

        {phase.kind === 'blocked' || phase.kind === 'done' ? (
          <p className={phase.kind === 'blocked' ? 'shell-warn' : 'reg-hint'} role="status">
            {phase.text}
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
