'use client';

/**
 * 대화 표면 (PLAN_55 Phase 5.C · SPEC_에이전트_대화표면_v2 §3·§4·§5).
 *
 * 🔴 **채팅이 아니다 — 그렇게 부르지도, 그렇게 그리지도 않는다.** 응답 4유형 중 셋이
 *    종결형이라(`proposal`·`refusal`·`unknown`) 실제 상호작용은 대화가 아니라 **질의**다.
 *    말풍선·무한 로그를 들여오면 두 가지가 따라온다:
 *      ① 6턴째에 못 읽는다(좁은 카드에 답이 쌓이면 오래된 답이 화면을 먹는다)
 *      ② 로그가 길어질수록 "여기서 다 하면 되지"가 되고 화면이 죽는다
 *    그래서 **결과는 항상 하나만 전체 충실도로** 보이고 나머지는 질문 한 줄로 접힌다.
 *
 * 🔒 **네 유형을 다르게 그린다.** 유형은 데이터 계약이 아니라 화면 계약이다 —
 *    같은 카드로 그리면 *"승인 대기를 만들었다"* 와 *"확인 못 했다"* 가 같은 무게로 읽힌다.
 *    특히 `proposal` 은 **경고색(빨강)이 아니라 사용자 행동색(파랑)** 이다. 승인 대기는
 *    예외가 아니라 *"당신이 눌러야 하는 것"* 이다.
 *
 * ## 🔴 앵커 개정 — 우측 상단 → **우하단** (사용자 결정 2026-08-26 · PLAN_58 A1)
 *
 * v1 은 입구를 `.pos-head` 에 두고 우하단을 명시적으로 거부했다. 그 근거는
 * *"우하단 원형 버블은 상담 위젯의 형태다"* 였는데, **거기서 위치와 형태가 붙어 있었다.**
 * 상담 위젯으로 보이게 만드는 것은 좌표가 아니라 **라벨 없는 원형 버블**이다 —
 * 무엇을 물을 수 있는지 안 알려 주니까. 그래서 옮긴 것은 앵커뿐이고,
 * `entryLabelFor(screenKey)` 라벨과 위 정보구조는 **그대로 들고 왔다**.
 *
 * ⚠️ 그리고 좁은 폭(≤1199)에서는 v1 도 이미 바닥 시트였다 — 데스크톱만 전체높이
 *    드로어라 **같은 기능이 폭에 따라 다른 물건**이었다. 이 개정이 그 둘을 모은다.
 *
 * 🔒 **패널은 여전히 `AppShell` 이 소유한다** — 화면마다 붙이면 34개 중 하나는 반드시
 *    잊는다(`assistant-surfaces.test.ts`). 바뀐 것은 소유가 아니라 앵커다.
 */

import { useCallback, useEffect, useId, useRef, useState } from 'react';

import { Icon } from '@/components/Icon';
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
        {/* 🔒 `▸`/`▾` 문자가 아니라 CSS 로 그린 꺾쇠다 — 글꼴마다 크기·기준선이 달라
            줄이 흔들리고, 일부 글꼴은 이모지로 렌더해 색까지 바꾼다. */}
        <span className="asst-evi-caret" aria-hidden="true" /> 근거 — {evidence.summary}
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
  const entryRef = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);
  const nextId = useRef(0);
  const panelId = useId();
  /** 포커스된 조작요소를 덮고 있어 비켜선 상태인가 (리뷰 D-02). */
  const [yielded, setYielded] = useState(false);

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
    if (open) {
      wasOpen.current = true;
      inputRef.current?.focus();
      return;
    }
    /*
      🔴 **닫으면 포커스가 `<body>` 로 사라졌다** (리뷰 D-03 · WCAG 2.2 A 2.4.3).
         `Esc` 로 닫아도 `닫기` 로 닫아도 그랬다. 이 화면에서 진입 버튼은 **마지막
         (19번째) 탭 정거장**이라, 한 번 여닫으면 방금 지나온 18개를 다시 밟아야
         원래 자리로 돌아온다.

      🔒 **열린 적이 있을 때만** 되돌린다 — 첫 마운트에 되돌리면 페이지를 열자마자
         포커스가 우하단으로 튄다.
    */
    if (wasOpen.current) entryRef.current?.focus();
  }, [open]);

  useEffect(() => {
    /*
      🔴 **떠 있는 진입 버튼이 포커스된 조작요소를 완전히 덮었다** (리뷰 D-02 ·
         WCAG 2.2 AA 2.4.11). `/settings/policy` 의 `자세히` 는 상자의 **25/25 격자점**이
         `.asst-entry` 로 되읽혔다 — 남는 단서는 요소 밖으로 삐져나온 링 조각뿐이다.

      ⚠️ *"본문 아래 여백을 버튼 높이만큼"* 으로는 부족하다. 버튼이 `position: fixed`
         라 문서 **끝**이 아니라 스크롤 중간에서도 그 자리를 덮는다.

      🔒 마우스 클릭에는 반응하지 않는다(`:focus-visible`). 누른 버튼이 사라지면
         *"방금 누른 것이 없어졌다"* 로 읽힌다 — 이 결함은 키보드 사용자의 것이다.
    */
    const onFocusIn = (event: FocusEvent) => {
      const entry = entryRef.current;
      const target = event.target;
      if (!entry || !(target instanceof HTMLElement)) return;
      if (entry === target || entry.contains(target)) {
        setYielded(false);
        return;
      }
      // `:focus-visible` 미지원 환경에서는 비켜서지 않는다(종전 동작 유지).
      let keyboard = false;
      try {
        keyboard = target.matches(':focus-visible');
      } catch {
        keyboard = false;
      }
      if (!keyboard) {
        setYielded(false);
        return;
      }
      const a = entry.getBoundingClientRect();
      const b = target.getBoundingClientRect();
      setYielded(a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom);
    };
    const onFocusOut = (event: FocusEvent) => {
      // 포커스가 문서 밖으로 나가면(`relatedTarget` 없음) 비켜설 이유가 없다.
      if (event.relatedTarget === null) setYielded(false);
    };
    window.addEventListener('focusin', onFocusIn);
    window.addEventListener('focusout', onFocusOut);
    return () => {
      window.removeEventListener('focusin', onFocusIn);
      window.removeEventListener('focusout', onFocusOut);
    };
  }, []);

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
          라벨은 무엇을 물을 수 있는지 알려 주지 않아 눌러도 빈 입력창 앞에서 멈춘다.

          🔴 우하단 앵커다(PLAN_58 A1). **라벨이 함께 따라온 것이 핵심**이다 — 우하단을
             상담 위젯으로 만드는 것은 좌표가 아니라 *무엇을 물을 수 있는지 안 알려 주는
             원형 버블*이다. 라벨이 있으면 그 성질이 생기지 않는다.

          🔒 ≤520px 에서는 라벨이 접히고 아이콘만 남는다 — 접히는 것은 라벨이지 입구가
             아니다. 입구가 사라지면 기능이 도달 불가가 된다(`assistant-panel.spec.ts`). */}
      <button
        ref={entryRef}
        type="button"
        className="asst-entry"
        // 🔒 포커스된 조작요소를 덮고 있으면 비켜선다(D-02). 값은 CSS 가 읽는다.
        data-yield={yielded ? 'true' : undefined}
        aria-expanded={open}
        aria-controls={panelId}
        // 🔒 라벨이 접히는 폭에서도 이름이 남아야 한다 — 아이콘은 장식이라 안 읽힌다.
        aria-label={`무엇이든 물어보기 — ${entryLabelFor(screenKey)}`}
        onClick={() => setOpen((value) => !value)}
      >
        <span className="asst-entry-icon">
          {/* `?` 글자가 아니라 스프라이트 심볼이다 — 셸의 나머지 아이콘과 같은 획이 된다. */}
          <Icon name="help" size={18} />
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

          {/* 🔴 **답변 뒤에도 남는다.** 종전에는 `turns.length === 0` 일 때만 떠서, 한 번
              물으면 제안이 영영 사라졌다 — 두 번째 질문의 진입점이 빈 입력창뿐이라
              *"무엇을 더 물을 수 있는지"* 를 다시 알 방법이 없었다.
              🔒 대신 **한 단 낮춘다**(`data-compact`). 같은 무게로 두면 방금 받은 답과
                 경쟁한다 — 위계는 색과 위치로 준다. */}
          {suggestions.length > 0 ? (
            <ul className="asst-chips" data-compact={turns.length > 0}>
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
