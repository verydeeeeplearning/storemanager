'use client';

import { NEEDED } from '@/lib/hint-glyph';
import { useRouter } from 'next/navigation';
import { DataTable, Stepper } from '@/components/ui/primitives';
import { EcountOrderExport } from '@/components/EcountOrderExport';
import { useRef, useState } from 'react';

import {
  ARRIVAL_EVENT_TYPES,
  EXPORT_FORMATS,
  ORDER_ENVELOPE,
  arrivalBody,
  arrivalIssues,
  arrivalOpen,
  attestationBody,
  attestationIssues,
  exportBody,
  lineLabel,
  orderActionsOpen,
  versionBody,
  versionIssues,
  type OrderProposalContext,
} from '@/lib/order-actions';
import { useWriteAction } from '@/lib/use-write-action';
import { useHydrated } from '@/lib/use-hydrated';
import { WRITE_SUBJECTS } from '@/lib/write-action';

/**
 * 발주안 쓰기 네 가지 (PLAN_54 C8 Phase 6 · PLAN_18 Ph2).
 *
 * 🔴 네 문(`versions`·`export`·`manual-order-attestations`·`arrival-events`)은 백엔드에도
 *    BFF 허용목록에도 본문 검증에도 **전부 있었다.** 부르는 화면만 0장이라, 점주는
 *    발주안을 볼 수만 있고 주문하거나 받았다고 적을 수 없었다.
 *
 * 🔒 **sku 와 단위를 적게 하지 않는다.** 서버는 줄마다 단위가 판의 것과 글자까지 같기를
 *    요구하고, 판에 없는 sku 는 역시 422 다. 그 422 는 화면에서 *"입력을 확인해
 *    주세요"* 한 줄이 되므로 원인이 보이지 않는다.
 */

export function OrderProposalActions({
  proposalId,
  order,
}: {
  proposalId: string;
  order: OrderProposalContext | null | undefined;
}) {
  if (!orderActionsOpen(order) || !order) {
    return (
      <section className="pending-wiring">
        <p className="pending-wiring-what">이 발주안에는 기록을 더할 수 없습니다.</p>
        {/* 🔒 왜 못 하는지 말한다 — 회색 화면만 두면 고장으로 읽힌다. */}
        <p className="pending-wiring-owner">
          근거가 남는 발주안 판이 없어서입니다(옛 방식으로 만들어진 제안). 재고 화면에서
          발주안을 새로 만들어 주세요.
        </p>
      </section>
    );
  }
  return <Actions proposalId={proposalId} order={order} />;
}

function Actions({
  proposalId,
  order,
}: {
  proposalId: string;
  order: OrderProposalContext;
}) {
  const router = useRouter();
  const hydrated = useHydrated();
  const [open, setOpen] = useState<'none' | 'quantity' | 'order' | 'arrival'>('none');
  const write = useWriteAction({ envelope: ORDER_ENVELOPE, subject: WRITE_SUBJECTS.order });

  async function send(url: string, body: unknown, done: string) {
    const { outcome } = await write.send({ url, body });
    if (outcome.kind !== 'applied') return;
    write.finish(done);
    setOpen('none');
    router.refresh();
  }

  const sending = write.sending;
  return (
    <>
      <section className="pending-wiring">
        <p className="pending-wiring-what">이 발주안으로 무엇을 하시겠어요?</p>
        {/* 🔒 주문은 점주가 직접 한다는 사실을 조치 옆에 둔다. */}
        <p className="pending-wiring-owner">
          공급사에는 아무것도 보내지 않습니다. 주문은 직접 하시고, 하신 뒤 여기에 적어 주세요.
        </p>
        {write.phase.kind === 'done' && (
          <p className="reg-hint" role="status">
            {write.notice}
          </p>
        )}
        {write.phase.kind === 'blocked' && (
          <p className="shell-warn" role="status">
            {write.notice}
          </p>
        )}
        <div className="actions">
          <button
            className="button secondary"
            type="button"
            disabled={!hydrated}
            onClick={() => setOpen(open === 'quantity' ? 'none' : 'quantity')}
          >
            수량 고치기
          </button>
          {EXPORT_FORMATS.map((format) => (
            <button
              key={format.value}
              className="button secondary"
              type="button"
              disabled={sending || !hydrated}
              onClick={() =>
                send(
                  `/api/order-proposals/${encodeURIComponent(proposalId)}/export`,
                  exportBody(order, format.value, `order-export-${crypto.randomUUID()}`),
                  '발주서를 만들었습니다. 이 내용을 공급사에 직접 전달해 주세요.',
                )
              }
            >
              발주서 만들기 — {format.label}
            </button>
          ))}
          <button
            className="button secondary"
            type="button"
            disabled={!hydrated}
            onClick={() => setOpen(open === 'order' ? 'none' : 'order')}
          >
            주문했다고 적기
          </button>
          {arrivalOpen(order) && (
            <button
              className="button secondary"
              type="button"
              disabled={!hydrated}
              onClick={() => setOpen(open === 'arrival' ? 'none' : 'arrival')}
            >
              받았다고 적기
            </button>
          )}
        </div>
        <EcountOrderExport proposalId={proposalId} order={order} send={send} sending={sending} />
        {!arrivalOpen(order) && (
          // 🔒 순서를 말한다 — 버튼이 없는 이유가 보이지 않으면 고장으로 읽힌다.
          <p className="reg-hint">주문했다고 적으신 뒤에 “받았다고 적기” 가 열립니다.</p>
        )}
      </section>

      {open === 'quantity' && (
        <QuantityForm order={order} proposalId={proposalId} send={send} sending={sending} />
      )}
      {open === 'order' && (
        <AttestationForm key={`${proposalId}:${order.proposalVersion}`} order={order} proposalId={proposalId} send={send} sending={sending} />
      )}
      {open === 'arrival' && (
        <ArrivalForm order={order} proposalId={proposalId} send={send} sending={sending} />
      )}
    </>
  );
}

type Send = (url: string, body: unknown, done: string) => Promise<void>;

/** 수량만 고쳐 새 판을 만든다. 🔒 sku·단위·원가는 판의 것이 그대로 간다. */
function QuantityForm({
  order,
  proposalId,
  send,
  sending,
}: {
  order: OrderProposalContext;
  proposalId: string;
  send: Send;
  sending: boolean;
}) {
  const [edits, setEdits] = useState<Record<string, string>>(() =>
    Object.fromEntries(order.lines.map((line) => [line.sku, String(line.quantity)])),
  );
  const issues = versionIssues(edits);

  return (
    <section className="pending-wiring">
      <p className="pending-wiring-what">수량 고치기</p>
      <p className="reg-hint">고치면 새 판이 됩니다. 이전 판은 그대로 남습니다.</p>
      {/*
        🔴 **품목마다 라벨 한 줄 + 입력칸 한 줄이었다** (PLAN_55 Phase C5). 7품목이면
           14줄이고, 제안 수량과 내가 적은 수량을 **나란히 볼 수 없었다** — 발주 수정은
           정확히 그 둘을 비교하는 일이다.
        🔒 제안 수량 열을 남긴다. 고친 뒤에도 원래 제안이 얼마였는지 보여야 되돌릴 수 있다.
      */}
      <DataTable
        caption="발주 수량 고치기"
        columns={[
          { key: 'sku', header: '품목' },
          { key: 'unit', header: '단위', width: '92px' },
          { key: 'was', header: '제안', align: 'right', numeric: true, width: '92px' },
          { key: 'qty', header: '새 수량', align: 'right', width: '176px' },
        ]}
        rows={order.lines.map((line) => ({
          id: line.sku,
          cells: {
            sku: <b>{line.sku}</b>,
            unit: line.unit,
            was: String(line.quantity),
            qty: (
              <Stepper
                id={`qty-${line.sku}`}
                label={`${line.sku} 수량`}
                hideLabel
                value={edits[line.sku] ?? ''}
                onChange={(next) => setEdits({ ...edits, [line.sku]: next })}
              />
            ),
          },
        }))}
      />
      {issues.length > 0 && <p className="reg-hint">{NEEDED} {issues[0]}</p>}
      <div className="actions">
        <button
          className="button"
          type="button"
          disabled={sending || issues.length > 0}
          onClick={() =>
            send(
              `/api/order-proposals/${encodeURIComponent(proposalId)}/versions`,
              versionBody(order, edits, `order-version-${crypto.randomUUID()}`),
              '새 판을 만들었습니다.',
            )
          }
        >
          새 판 만들기
        </button>
      </div>
    </section>
  );
}

/** 사람이 직접 주문한 사실을 적는다. 🔒 이 제품에는 공급사 접수증이 없다. */
function AttestationForm({
  order,
  proposalId,
  send,
  sending,
}: {
  order: OrderProposalContext;
  proposalId: string;
  send: Send;
  sending: boolean;
}) {
  const [reference, setReference] = useState('');
  const [orderedAt, setOrderedAt] = useState('');
  const [expectedArrival, setExpectedArrival] = useState('');
  const [quantityEdits, setQuantityEdits] = useState<Record<string, string>>(() =>
    Object.fromEntries(order.lines.map(line => [line.sku, String(line.quantity)])),
  );
  const issues = attestationIssues({ reference, orderedAt, quantityEdits });

  return (
    <section className="pending-wiring">
      <p className="pending-wiring-what">주문했다고 적기</p>
      <p className="reg-hint">
        {/* 🔴 "주문됨" 이 아니라 "주문했다고 적음" 이다. 시스템은 아무것도 보내지 않았다. */}
        여기에 적으시면 “사람이 직접 주문하고 기록함” 으로 남습니다. 시스템이 주문한 것이
        아닙니다.
      </p>
      <div className="support-form">
        <label htmlFor="order-reference">어디에 어떻게 주문하셨나요</label>
        <input
          id="order-reference"
          type="text"
          value={reference}
          onChange={(event) => setReference(event.target.value)}
          placeholder="예) 카톡 주문, 전화 주문"
        />
        <p className="reg-hint">공급사 접수증을 받아 오지 않으므로, 이 한 줄이 유일한 근거입니다.</p>

        <label htmlFor="order-at">언제 주문하셨나요</label>
        <input
          id="order-at"
          type="datetime-local"
          step="1"
          value={orderedAt}
          onChange={(event) => setOrderedAt(event.target.value)}
        />

        <label htmlFor="order-eta">언제쯤 온다고 하나요 (선택)</label>
        <input
          id="order-eta"
          type="datetime-local"
          step="1"
          value={expectedArrival}
          onChange={(event) => setExpectedArrival(event.target.value)}
        />
      </div>
      <p className="reg-hint">주문한 내용: {order.lines.map(lineLabel).join(' · ')}</p>
      <DataTable caption="실제 주문 수량" columns={[
        { key: 'sku', header: '품목' }, { key: 'proposal', header: '발주안', numeric: true },
        { key: 'actual', header: '실제 주문', width: '176px' },
      ]} rows={order.lines.map(line => ({ id: line.sku, cells: {
        sku: <b>{line.sku} · {line.unit}</b>, proposal: String(line.quantity),
        actual: <Stepper id={`actual-order-${line.sku}`} label={`${line.sku} 실제 주문 수량`} hideLabel
          value={quantityEdits[line.sku] ?? ''}
          onChange={value => setQuantityEdits(previous => ({ ...previous, [line.sku]: value }))} />,
      } }))} />
      {issues.length > 0 && <p className="reg-hint">{NEEDED} {issues[0]}</p>}
      <div className="actions">
        <button
          className="button"
          type="button"
          disabled={sending || issues.length > 0}
          onClick={() =>
            send(
              `/api/order-proposals/${encodeURIComponent(proposalId)}/manual-order-attestations`,
              attestationBody(
                order,
                { reference, orderedAt, expectedArrival, quantityEdits },
                `order-attestation-${crypto.randomUUID()}`,
              ),
              '주문하신 것을 기록했습니다.',
            )
          }
        >
          기록하기
        </button>
      </div>
    </section>
  );
}

/** 받은 수량을 적는다. 🔒 줄은 고르는 것이고 단위는 판의 것이 간다. */
function ArrivalForm({
  order,
  proposalId,
  send,
  sending,
}: {
  order: OrderProposalContext;
  proposalId: string;
  send: Send;
  sending: boolean;
}) {
  const [eventType, setEventType] = useState('received');
  const [arrivedAt, setArrivedAt] = useState('');
  const [evidenceRef, setEvidenceRef] = useState('');
  const [received, setReceived] = useState<Record<string, string>>({});
  const pending = useRef<{ content: string; key: string } | null>(null);
  const issues = arrivalIssues({
    eventType,
    arrivedAt,
    evidenceRef,
    received,
    lines: order.lines,
  });

  return (
    <section className="pending-wiring">
      <p className="pending-wiring-what">받았다고 적기</p>
      <div className="support-form">
        <label htmlFor="arrival-type">어떻게 받으셨나요</label>
        <select
          id="arrival-type"
          value={eventType}
          onChange={(event) => setEventType(event.target.value)}
        >
          {ARRIVAL_EVENT_TYPES.map((item) => (
            <option key={item.value} value={item.value}>
              {item.label} — {item.hint}
            </option>
          ))}
        </select>

        <label htmlFor="arrival-at">언제 받으셨나요</label>
        <input
          id="arrival-at"
          type="datetime-local"
          step="1"
          value={arrivedAt}
          onChange={(event) => setArrivedAt(event.target.value)}
        />

        <label htmlFor="arrival-evidence">무엇을 보고 확인하셨나요</label>
        <input
          id="arrival-evidence"
          type="text"
          value={evidenceRef}
          onChange={(event) => setEvidenceRef(event.target.value)}
          placeholder="예) 거래명세서, 사진"
        />

        {order.lines.map((line) => (
          <div key={line.sku}>
            <label htmlFor={`recv-${line.sku}`}>
              {line.sku} — 받은 수량 ({line.unit})
            </label>
            <input
              id={`recv-${line.sku}`}
              type="text"
              inputMode="decimal"
              value={received[line.sku] ?? ''}
              onChange={(event) => setReceived({ ...received, [line.sku]: event.target.value })}
            />
          </div>
        ))}
      </div>
      {issues.length > 0 && <p className="reg-hint">{NEEDED} {issues[0]}</p>}
      <div className="actions">
        <button
          className="button"
          type="button"
          disabled={sending || issues.length > 0}
          onClick={() => {
            const input = { eventType, arrivedAt, evidenceRef, received };
            const content = JSON.stringify({ proposalId, version: order.proposalVersion, ...input });
            if (pending.current?.content !== content) {
              pending.current = { content, key: `order-arrival-${crypto.randomUUID()}` };
            }
            return send(
              `/api/order-proposals/${encodeURIComponent(proposalId)}/arrival-events`,
              arrivalBody(order, input, pending.current.key),
              '받으신 것을 기록했습니다.',
            );
          }}
        >
          기록하기
        </button>
      </div>
    </section>
  );
}
