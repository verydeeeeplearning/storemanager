'use client';

/**
 * 대화 표면 (PLAN_55 Phase 5.C · SPEC_에이전트_대화표면_v2 §3·§4·§5).
 *
 * 🔴 **채팅이 아니다 — 그렇게 부르지도, 그렇게 그리지도 않는다.** 응답 4유형 중 셋이
 *    종결형이라(`proposal`·`refusal`·`unknown`) 실제 상호작용은 대화가 아니라 **질의**다.
 *    말풍선·무한 로그·플로팅 버블을 들여오면 세 가지가 따라온다:
 *      ① 6턴째에 못 읽는다(380px 에 카드가 쌓이면 오래된 답이 화면을 먹는다)
 *      ② 우하단 원형 버블은 상담 위젯의 형태다 — 점주는 그것을 다른 탭에 띄워 놓고 있다
 *      ③ 로그가 길어질수록 "여기서 다 하면 되지"가 되고 화면이 죽는다
 *    그래서 **결과는 항상 하나만 전체 충실도로** 보이고 나머지는 질문 한 줄로 접힌다.
 *
 * 🔒 **네 유형을 다르게 그린다.** 유형은 데이터 계약이 아니라 화면 계약이다 —
 *    같은 카드로 그리면 *"승인 대기를 만들었다"* 와 *"확인 못 했다"* 가 같은 무게로 읽힌다.
 *    특히 `proposal` 은 **경고색(빨강)이 아니라 사용자 행동색(파랑)** 이다. 승인 대기는
 *    예외가 아니라 *"당신이 눌러야 하는 것"* 이다.
 *
 * 🔒 **입구는 셸 크롬이다** — 헤더의 문맥 진입 + 레일의 전역 진입. 이 앱의 모든 목적지는
 *    레일에 있고, 에이전트만 예외일 이유가 없다.
 */

import { useCallback, useEffect, useId, useRef, useState } from 'react';

import { DataTable, type Column, type Row } from '@/components/ui/primitives';
import { entryLabelFor, suggestionsFor } from '@/lib/assistant-suggestions';
import { askAssistant, type AssistantAnswer, type AssistantResult } from '@/lib/assistant-transport';

type Turn = {
  id: number;
  question: string;
  result: AssistantResult;
};

const KIND_LABEL: Record<AssistantAnswer['kind'], string> = {
  answer: '답변',
  proposal: '승인 대기 생성',
  refusal: '답하지 않음',
  unknown: '확인 불가',
};

function EvidenceBlock({ answer }: { answer: AssistantAnswer }) {
  const [open, setOpen] = useState(false);
  const evidence = answer.evidence;
  if (!evidence) return null;

  const table = evidence.table;
  const columns: Column[] = (table?.columns ?? []).map((column, index) => ({
    key: `c${index}`,
    header: column.label,
    numeric: column.numeric,
    align: column.numeric ? 'right' : 'left',
  }));
  const rows: Row[] = (table?.rows ?? []).map((cells, index) => ({
    id: `r${index}`,
    // 🔒 "지금 보는 곳" — 12행 중 자기 매장을 눈으로 찾게 하지 않는다.
    selected: index === table?.highlightRow,
    cells: Object.fromEntries(cells.map((cell, column) => [`c${column}`, cell])),
  }));

  return (
    <div className="asst-evi">
      <button
        type="button"
        className="asst-evi-toggle"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        <span aria-hidden="true">{open ? '▾' : '▸'}</span> 근거 — {evidence.summary}
        {table ? <span className="asst-evi-cue">{open ? '접기' : '표 펼치기'}</span> : null}
      </button>

      {open ? (
        <div className="asst-evi-body">
          {/* 🔒 계산식을 **문장으로** 적는다. 숫자만 보이면 그것이 어떻게 나왔는지 모르고,
              그러면 틀렸을 때 틀린 줄도 모른다(사용자 결정 2026-08-25). */}
          {evidence.method ? <p className="asst-evi-method">{evidence.method}</p> : null}
          {table ? <DataTable columns={columns} rows={rows} caption={evidence.summary} /> : null}
          {evidence.links.length > 0 ? (
            <p className="asst-evi-links">
              {evidence.links.map((link) => (
                <a key={link.href} href={link.href}>
                  {link.label} 열기
                </a>
              ))}
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function AnswerCard({ answer }: { answer: AssistantAnswer }) {
  return (
    <div className="asst-card" data-kind={answer.kind}>
      <p className="asst-kind">{KIND_LABEL[answer.kind]}</p>
      <p className="asst-text">{answer.text}</p>

      {answer.kind === 'proposal' && answer.approvalRequestId ? (
        <div className="asst-approval">
          {/* 🔒 **"보냈습니다"가 아니다.** 그렇게 쓰면 점주는 이미 나간 줄 알고 승인을
              누르지 않고, 그러면 아무 일도 안 일어나고 아무도 모른다. */}
          <p className="asst-approval-head">승인 대기 1건을 만들었어요</p>
          <a className="asst-approval-cta" href="/notifications/approvals">
            검토함에서 승인
          </a>
        </div>
      ) : null}

      <EvidenceBlock answer={answer} />
    </div>
  );
}

function ResultCard({ turn }: { turn: Turn }) {
  const { result } = turn;
  if (result.state === 'ok') return <AnswerCard answer={result.answer} />;
  return (
    // 🔒 `gated`(영원히 잠김)와 `unavailable`(일시 장애)은 **다른 문구**다. 접으면
    //    "잠시 후 다시"가 나가는데 그 잠시 후는 오지 않는다.
    <div className="asst-card" data-kind={result.state === 'gated' ? 'refusal' : 'unknown'}>
      <p className="asst-kind">{result.state === 'gated' ? '준비 중' : '지금은 안 돼요'}</p>
      <p className="asst-text">{result.notice}</p>
    </div>
  );
}

export function AssistantPanel({ screenKey }: { screenKey: string }) {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState('');
  const [pending, setPending] = useState(false);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [historyOpen, setHistoryOpen] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const nextId = useRef(0);
  const panelId = useId();

  const suggestions = suggestionsFor(screenKey);
  const [current, ...previous] = turns;

  const ask = useCallback(async (question: string) => {
    const trimmed = question.trim();
    if (!trimmed) return;
    setPending(true);
    setDraft('');
    const result = await askAssistant(trimmed, screenKey);
    nextId.current += 1;
    setTurns((existing) => [{ id: nextId.current, question: trimmed, result }, ...existing]);
    setPending(false);
  }, [screenKey]);

  useEffect(() => {
    if (open) inputRef.current?.focus();
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open]);

  return (
    <>
      {/* 🔒 문맥 진입 — 라벨이 **그 화면의 대표 질문**이다. "AI 에게 물어보기" 같은
          라벨은 무엇을 물을 수 있는지 알려 주지 않아 눌러도 빈 입력창 앞에서 멈춘다. */}
      <button
        type="button"
        className="asst-entry"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((value) => !value)}
      >
        <span className="asst-entry-icon" aria-hidden="true">
          ?
        </span>
        <span className="asst-entry-label">{entryLabelFor(screenKey)}</span>
      </button>

      {open ? (
        <aside className="asst-panel" id={panelId} aria-label="무엇이든 물어보기">
          <header className="asst-head">
            <h2>무엇이든 물어보기</h2>
            <button type="button" className="asst-close" onClick={() => setOpen(false)}>
              닫기
            </button>
          </header>

          <form
            className="asst-form"
            onSubmit={(event) => {
              event.preventDefault();
              void ask(draft);
            }}
          >
            <input
              ref={inputRef}
              className="asst-input"
              value={draft}
              maxLength={300}
              placeholder="무엇이 궁금하세요?"
              onChange={(event) => setDraft(event.target.value)}
              disabled={pending}
            />
            {/* 🔒 전송 버튼이 **항상 보인다** — PoS 는 물리 키보드가 없을 수 있다. */}
            <button type="submit" className="asst-send" disabled={pending || !draft.trim()}>
              묻기
            </button>
          </form>

          {suggestions.length > 0 && turns.length === 0 ? (
            <ul className="asst-chips">
              {suggestions.map((suggestion) => (
                <li key={suggestion.text}>
                  <button type="button" onClick={() => void ask(suggestion.text)} disabled={pending}>
                    {suggestion.text}
                  </button>
                </li>
              ))}
            </ul>
          ) : null}

          {/* 🔒 스피너가 아니라 **무엇을 하는 중인지**를 말한다. */}
          <div className="asst-result" role="status" aria-live="polite">
            {pending ? <p className="asst-pending">자료를 찾아보는 중이에요…</p> : null}
            {!pending && current ? (
              <>
                <p className="asst-question">{current.question}</p>
                <ResultCard turn={current} />
              </>
            ) : null}
            {!pending && !current ? (
              <p className="asst-empty">
                매장 이름과 함께 물어보시면 지금 데이터로 바로 확인해 드려요.
              </p>
            ) : null}
          </div>

          {/* 🔒 이전 결과는 **질문 한 줄**로 접힌다. 전부 펼쳐 두면 위계가 뒤집혀
              오래된 답이 화면을 먹는다. */}
          {previous.length > 0 ? (
            <div className="asst-history">
              <button
                type="button"
                className="asst-history-toggle"
                aria-expanded={historyOpen}
                onClick={() => setHistoryOpen((value) => !value)}
              >
                이전 질문 {previous.length}개 {historyOpen ? '접기' : '펼치기'}
              </button>
              {historyOpen ? (
                <ul className="asst-history-list">
                  {previous.map((turn) => (
                    <li key={turn.id}>
                      <p className="asst-question">{turn.question}</p>
                      <ResultCard turn={turn} />
                    </li>
                  ))}
                </ul>
              ) : null}
            </div>
          ) : null}
        </aside>
      ) : null}
    </>
  );
}
