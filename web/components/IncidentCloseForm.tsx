'use client';

import { useRouter } from 'next/navigation';
import { useState } from 'react';

import {
  RESOLUTION_CODES,
  acknowledgeBody,
  closureBody,
  incidentActionCopy,
  incidentActionOutcome,
  incidentStage,
  reopenBody,
} from '@/lib/incident-closure';
import { summaryOutcome, summaryRejectionCopy } from '@/lib/incident-intake';

/**
 * F09 사고를 **점주가 닫는** 화면 (PLAN_54 C7 Phase 3 · PLAN_43).
 *
 * 🔴 쓰기 경로는 백엔드·BFF·본문 검증까지 전부 있었는데 **부르는 화면이 0장**이었다.
 *    사고는 접수만 되고 영원히 열려 있었다.
 *
 * 🔒 **제출은 두 호출이고 순서가 계약이다** — 기록을 먼저 저장(정제 요약)해 참조를 얻고,
 *    그 참조로 종결한다. 접수(`StaffIncidentIntake`)와 같은 규칙이다: 백엔드는 참조의
 *    **형식만** 보므로 화면이 순서를 지키지 않으면 가리킬 것이 없는 참조가 남는다.
 *
 * 🔒 **거부(422)에서 입력을 지우지 않는다.** 사고 대응 중에 쓰던 글이 사라지면 이 화면은
 *    대응을 돕는 물건이 아니라 방해하는 물건이 된다.
 */

type Phase =
  | { kind: 'idle' }
  | { kind: 'sending' }
  | { kind: 'blocked'; text: string }
  | { kind: 'done'; text: string };

async function storeNote(
  storeId: string,
  body: string,
): Promise<{ ok: true; ref: string } | { ok: false; text: string }> {
  const response = await fetch('/api/redacted-summaries', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({
      storeId,
      purpose: 'incident_summary',
      body: body.trim(),
      idempotencyKey: `incident-close-${crypto.randomUUID()}`,
    }),
  });
  const outcome = summaryOutcome(response.status, await response.json().catch(() => null));
  if (outcome.kind === 'stored') return { ok: true, ref: outcome.ref };
  return {
    ok: false,
    text:
      outcome.kind === 'rejected'
        ? summaryRejectionCopy(outcome.reason)
        : outcome.kind === 'denied'
          ? '이 매장의 사고를 변경할 권한이 없습니다.'
          : outcome.kind === 'gated'
            ? '사고 처리 기능이 아직 열리지 않았습니다.'
            : '기록을 저장하지 못했습니다. 잠시 후 다시 시도해 주세요.',
  };
}

export function IncidentCloseForm({
  incidentId,
  storeId,
  version,
  stateCode,
}: {
  incidentId: string;
  storeId: string;
  version: number | null;
  stateCode: string;
}) {
  const router = useRouter();
  const [resolutionCode, setResolutionCode] = useState('');
  const [done, setDone] = useState('');
  const [residual, setResidual] = useState('');
  const [phase, setPhase] = useState<Phase>({ kind: 'idle' });

  const stage = incidentStage(stateCode);
  const scope = `?storeId=${encodeURIComponent(storeId)}`;

  /**
   * ⚠️ **경로를 조립하지 않고 부르는 자리에서 통째로 넘긴다.** 조각을 인자로 받으면
   *    `/api/incidents/…/acknowledge` 라는 문자열이 소스 어디에도 없게 되고, 그러면
   *    사람이 grep 할 때도 센서가 셀 때도 이 화면은 **호출자가 아닌 것으로 보인다**.
   *    같은 이유가 `manager-feature-route.ts` 에도 적혀 있다.
   */
  async function send(url: string, body: unknown, doneText: string) {
    setPhase({ kind: 'sending' });
    try {
      const response = await fetch(url, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(body),
      });
      const outcome = incidentActionOutcome(
        response.status,
        await response.json().catch(() => null),
      );
      if (outcome.kind === 'applied') {
        setPhase({ kind: 'done', text: doneText });
        // 🔒 서버 컴포넌트를 다시 그린다 — 안 그리면 화면의 상태·버전이 낡은 채로 남고,
        //    다음 조치가 **버전 충돌**로 실패한다(원인이 화면에 보이지 않는다).
        router.refresh();
        return;
      }
      setPhase({ kind: 'blocked', text: incidentActionCopy(outcome) });
    } catch {
      setPhase({ kind: 'blocked', text: '처리하지 못했습니다. 잠시 후 다시 시도해 주세요.' });
    }
  }

  async function submitClosure() {
    if (version === null) return;
    setPhase({ kind: 'sending' });
    // ── 1·2단계: 두 기록을 각각 저장한다 ────────────────────────────────────
    // 🔒 "무엇을 했는가"(근거)와 "무엇이 남았는가"(잔여 위험)는 **다른 질문**이다.
    //    하나로 합치면 백엔드의 두 필드 중 하나가 거짓이 된다.
    const evidence = await storeNote(storeId, done);
    if (!evidence.ok) {
      setPhase({ kind: 'blocked', text: evidence.text });
      return; // 🔒 입력은 그대로 둔다.
    }
    const risk = await storeNote(storeId, residual);
    if (!risk.ok) {
      setPhase({ kind: 'blocked', text: risk.text });
      return;
    }
    await send(
      `/api/incidents/${encodeURIComponent(incidentId)}/manual-attestations${scope}`,
      closureBody({
        version,
        resolutionCode,
        now: new Date(),
        evidenceRef: evidence.ref,
        residualRiskRef: risk.ref,
      }),
      '사고를 종결했습니다.',
    );
  }

  async function submitReopen() {
    if (version === null) return;
    setPhase({ kind: 'sending' });
    const note = await storeNote(storeId, residual);
    if (!note.ok) {
      setPhase({ kind: 'blocked', text: note.text });
      return;
    }
    await send(
      `/api/incidents/${encodeURIComponent(incidentId)}/reopen${scope}`,
      reopenBody({ version, now: new Date(), evidenceRef: note.ref }),
      '사고를 다시 열었습니다.',
    );
  }

  // 🔒 버전이 없으면 **아무 조치도 열지 않는다.** 쓰기 요청이 전부 `expectedVersion` 을
  //    싣는데 없이 보내면 눌러 봐야 422 다 — 버튼이 있는 편이 더 나쁘다.
  if (version === null) {
    return (
      <section className="pending-wiring">
        <p className="pending-wiring-what">지금 상태를 읽지 못해 조치를 열지 않았습니다.</p>
        <p className="pending-wiring-owner">화면을 새로 고쳐 주세요.</p>
      </section>
    );
  }

  if (stage.kind === 'none') {
    return (
      <section className="pending-wiring">
        <p className="pending-wiring-what">{stage.reason}</p>
      </section>
    );
  }

  const sending = phase.kind === 'sending';
  const notice = phase.kind === 'blocked' ? phase.text : phase.kind === 'done' ? phase.text : '';

  return (
    <section className="pending-wiring">
      {stage.kind === 'acknowledge' && (
        <>
          <p className="pending-wiring-what">아직 아무도 이 사고를 맡지 않았습니다.</p>
          <p className="pending-wiring-owner">
            확인하면 담당이 정해지고, 4시간 뒤 다시 확인하도록 표시됩니다. 종결은 확인한 뒤에
            할 수 있습니다.
          </p>
          <div className="actions">
            <button
              className="button"
              type="button"
              disabled={sending}
              onClick={() =>
                void send(
                  `/api/incidents/${encodeURIComponent(incidentId)}/acknowledge${scope}`,
                  acknowledgeBody({ version, now: new Date() }),
                  '확인했습니다. 이제 종결할 수 있습니다.',
                )
              }
            >
              {sending ? '보내는 중…' : '확인하고 맡기'}
            </button>
          </div>
        </>
      )}

      {stage.kind === 'close' && (
        <>
          <p className="pending-wiring-what">사고 종결</p>
          {/* 🔒 종결은 **사람의 진술**이다. 시스템이 "해결됐다"고 판단하지 않는다. */}
          <p className="pending-wiring-owner">
            아래 내용은 점주가 직접 확인한 사실로 기록됩니다. 시스템이 판단하지 않습니다.
          </p>
          <div className="support-form">
            <label htmlFor="resolution-code">어떻게 마무리됐나요</label>
            <select
              id="resolution-code"
              value={resolutionCode}
              onChange={(event) => setResolutionCode(event.target.value)}
            >
              <option value="">고르기</option>
              {RESOLUTION_CODES.map((code) => (
                <option key={code.value} value={code.value}>
                  {code.label} — {code.hint}
                </option>
              ))}
            </select>

            <label htmlFor="closure-done">무엇을 하셨나요</label>
            <textarea
              id="closure-done"
              rows={4}
              value={done}
              onChange={(event) => setDone(event.target.value)}
              placeholder="예) 배수구를 막고 업체를 불러 밸브를 교체했습니다."
            />

            <label htmlFor="closure-residual">남아 있는 위험이 있나요</label>
            <textarea
              id="closure-residual"
              rows={3}
              value={residual}
              onChange={(event) => setResidual(event.target.value)}
              placeholder="예) 임시 조치라 다음 주 재점검이 필요합니다. 없으면 없음 이라고 적어 주세요."
            />
            <p className="reg-hint">
              전화번호·주민등록번호 같은 개인정보는 적지 말아 주세요. 사람은 “홀 담당자”처럼
              역할로 적어 주시면 됩니다.
            </p>

            <div className="actions">
              <button
                className="button"
                type="button"
                disabled={sending || !resolutionCode || !done.trim() || !residual.trim()}
                onClick={() => void submitClosure()}
              >
                {sending ? '보내는 중…' : '종결하기'}
              </button>
            </div>
          </div>
        </>
      )}

      {stage.kind === 'reopen' && (
        <>
          <p className="pending-wiring-what">종결된 사고입니다.</p>
          <p className="pending-wiring-owner">같은 문제가 다시 생겼다면 다시 열 수 있습니다.</p>
          <div className="support-form">
            <label htmlFor="reopen-reason">왜 다시 여나요</label>
            <textarea
              id="reopen-reason"
              rows={3}
              value={residual}
              onChange={(event) => setResidual(event.target.value)}
              placeholder="예) 같은 자리에서 다시 물이 샙니다."
            />
            <div className="actions">
              <button
                className="button secondary"
                type="button"
                disabled={sending || !residual.trim()}
                onClick={() => void submitReopen()}
              >
                {sending ? '보내는 중…' : '다시 열기'}
              </button>
            </div>
          </div>
        </>
      )}

      {notice ? (
        <p className={phase.kind === 'blocked' ? 'shell-warn' : 'reg-hint'} role="status">
          {notice}
        </p>
      ) : null}
    </section>
  );
}
