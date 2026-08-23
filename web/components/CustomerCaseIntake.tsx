'use client';

import { useRouter } from 'next/navigation';
import { useState } from 'react';

import {
  CUSTOMER_CASE_TYPES,
  CUSTOMER_SENSITIVITIES,
  SLA_CHOICES,
  intakeBody,
} from '@/lib/customer-intake';
import { incidentActionOutcome } from '@/lib/incident-closure';
import { WRITE_SUBJECTS, writeCopy } from '@/lib/write-action';
import { summaryOutcome, summaryRejectionCopy } from '@/lib/incident-intake';

/**
 * 문의 **손 등록** (PLAN_54 C7 Phase 5 · PLAN_42).
 *
 * 🔴 F08 목록이 늘 비어 있었다. 그 빈 화면은 *"문의가 없다"* 로 읽히지만 실제로는
 *    **"받을 문이 없다"** 였다 — 커넥터가 없고, 손으로 등록하는 화면도 없었다.
 *    백엔드 `POST /v1/customer-cases` 는 처음부터 있었고 BFF 만 비어 있었다.
 *
 * 🔒 **제출은 두 호출이고 순서가 계약이다** — 문의 내용을 정제 요약으로 저장해 참조를
 *    얻고, 그 참조로 문의를 연다. 저장이 거부되면 거기서 멈춘다.
 */

type Phase =
  | { kind: 'idle' }
  | { kind: 'sending' }
  | { kind: 'blocked'; text: string }
  | { kind: 'done' };

export function CustomerCaseIntake({ storeId }: { storeId: string }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [caseType, setCaseType] = useState('inquiry');
  const [channel, setChannel] = useState('');
  const [body, setBody] = useState('');
  const [sensitivity, setSensitivity] = useState('normal');
  const [slaHours, setSlaHours] = useState(24);
  const [phase, setPhase] = useState<Phase>({ kind: 'idle' });

  async function submit() {
    setPhase({ kind: 'sending' });
    const token = crypto.randomUUID();
    let bodyRef: string;
    try {
      const response = await fetch('/api/redacted-summaries', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          storeId,
          purpose: 'customer_case_body',
          body: body.trim(),
          idempotencyKey: `customer-intake-${token}`,
        }),
      });
      const outcome = summaryOutcome(response.status, await response.json().catch(() => null));
      if (outcome.kind !== 'stored') {
        // 🔒 **여기서 멈춘다.** 가리킬 것이 없는 참조로 문의를 열지 않는다.
        setPhase({
          kind: 'blocked',
          text:
            outcome.kind === 'rejected'
              ? summaryRejectionCopy(outcome.reason)
              : outcome.kind === 'denied'
                ? '이 매장에 문의를 등록할 권한이 없습니다.'
                : outcome.kind === 'gated'
                  ? '문의 등록 기능이 아직 열리지 않았습니다.'
                  : '내용을 저장하지 못했습니다. 잠시 후 다시 시도해 주세요.',
        });
        return; // 🔒 입력은 그대로 둔다.
      }
      bodyRef = outcome.ref;
    } catch {
      setPhase({ kind: 'blocked', text: '내용을 저장하지 못했습니다. 잠시 후 다시 시도해 주세요.' });
      return;
    }

    try {
      const response = await fetch('/api/customer-cases', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(
          intakeBody({
            storeId,
            caseType,
            channelRef: channel.trim(),
            // 🔒 상관 키다. 손 등록마다 새 값이라 서로 묶이지 않는다 —
            //    같은 값을 두 번 보내면 백엔드가 **한 건으로 묶는다**.
            sourceRef: `manual:${token}`,
            redactedBodyRef: bodyRef,
            sensitivity,
            slaHours,
            now: new Date(),
          }),
        ),
      });
      const outcome = incidentActionOutcome(
        response.status,
        await response.json().catch(() => null),
      );
      if (outcome.kind === 'applied') {
        setPhase({ kind: 'done' });
        setBody('');
        setChannel('');
        router.refresh();
        return;
      }
      setPhase({ kind: 'blocked', text: writeCopy(outcome, WRITE_SUBJECTS.customer) });
    } catch {
      setPhase({ kind: 'blocked', text: '등록하지 못했습니다. 잠시 후 다시 시도해 주세요.' });
    }
  }

  if (!open) {
    return (
      <section className="pending-wiring">
        <p className="pending-wiring-what">전화나 방문으로 받은 문의도 여기에 남겨 둘 수 있습니다.</p>
        {/* 🔒 커넥터가 없다는 사실을 숨기지 않는다 — 목록이 비어 있는 진짜 이유다. */}
        <p className="pending-wiring-owner">
          지금은 리뷰·메신저가 자동으로 들어오지 않습니다. 받으신 문의를 직접 적어 주세요.
        </p>
        <div className="actions">
          <button className="button secondary" type="button" onClick={() => setOpen(true)}>
            문의 등록
          </button>
        </div>
      </section>
    );
  }

  const sending = phase.kind === 'sending';
  return (
    <section className="pending-wiring">
      <p className="pending-wiring-what">문의 등록</p>
      {phase.kind === 'done' ? (
        <p className="reg-hint" role="status">
          등록했습니다. 목록에서 눌러 답변을 준비할 수 있습니다.
        </p>
      ) : null}
      <div className="support-form">
        <label htmlFor="intake-type">어떤 건가요</label>
        <select
          id="intake-type"
          value={caseType}
          onChange={(event) => setCaseType(event.target.value)}
        >
          {CUSTOMER_CASE_TYPES.map((type) => (
            <option key={type.value} value={type.value}>
              {type.label} — {type.hint}
            </option>
          ))}
        </select>

        <label htmlFor="intake-channel">어디로 들어왔나요</label>
        <input
          id="intake-channel"
          type="text"
          value={channel}
          onChange={(event) => setChannel(event.target.value)}
          placeholder="예) 매장 전화, 네이버 리뷰, 인스타그램 DM"
        />
        {/* 🔒 이 값이 나중에 답변 채널 후보가 된다 — 적어 둔 대로 고르게 된다. */}
        <p className="reg-hint">여기 적은 이름이 나중에 “어디에 답하나요” 의 선택지가 됩니다.</p>

        <label htmlFor="intake-body">어떤 내용인가요</label>
        <textarea
          id="intake-body"
          rows={5}
          value={body}
          onChange={(event) => setBody(event.target.value)}
          placeholder="예) 지난 토요일 예약이 확인되지 않았다고 하십니다."
        />
        <p className="reg-hint">
          고객 전화번호·주소는 적지 말아 주세요. “예약하신 분” 처럼 적어 주시면 됩니다.
        </p>

        <label htmlFor="intake-sensitivity">얼마나 조심해야 하나요</label>
        <select
          id="intake-sensitivity"
          value={sensitivity}
          onChange={(event) => setSensitivity(event.target.value)}
        >
          {CUSTOMER_SENSITIVITIES.map((item) => (
            <option key={item.value} value={item.value}>
              {item.label} — {item.hint}
            </option>
          ))}
        </select>

        <label htmlFor="intake-sla">언제까지 답해야 하나요</label>
        <select
          id="intake-sla"
          value={String(slaHours)}
          onChange={(event) => setSlaHours(Number(event.target.value))}
        >
          {SLA_CHOICES.map((choice) => (
            <option key={choice.hours} value={String(choice.hours)}>
              {choice.label}
            </option>
          ))}
        </select>

        <div className="actions">
          <button
            className="button"
            type="button"
            disabled={sending || !channel.trim() || !body.trim()}
            onClick={() => void submit()}
          >
            {sending ? '등록하는 중…' : '등록하기'}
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

        {phase.kind === 'blocked' ? (
          <p className="shell-warn" role="status">
            {phase.text}
          </p>
        ) : null}
      </div>
    </section>
  );
}
