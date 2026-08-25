/**
 * 공용 프리미티브 (PLAN_55 Phase 3).
 *
 * 🔴 **왜 만들었나.** 설계 정본(`prototypes/데모웹앱/웹버전`)은 26화면을 조합 가능한
 * 프리미티브 15종으로 짠다. 우리는 그 층이 없어서 화면마다 전용 클래스를 새로 만들었고
 * (`briefing-row`·`briefing-meta`·…), 그 결과 47화면이 서로 닮지 않고 각각 얇았다.
 * 사용자가 *"MyPAISO 에 비해 UI/UX 가 허접하다"* 고 말한 지점이 정확히 여기다.
 *
 * 🔒 **스타일은 이 파일이 소유하지 않는다.** 상태·정렬·강조는 전부 `data-*` 로 내보내고
 * 색·간격은 `globals.css` 의 스케일 토큰이 정한다. 그래야 다음 재설계가 컴포넌트 47개
 * 순회가 되지 않는다.
 *
 * 🔒 **의존 0.** 여기에 서버 전용 import 가 하나라도 들어오면 이 파일을 쓰는 모든 화면의
 * 클라이언트 번들이 그것을 끌고 간다(`import-pulls-the-whole-file`).
 */
import type { ReactNode } from 'react';

/** 자료 미도착을 문자열 "null" 로 흘리지 않는다 — 점주는 그것을 값으로 읽는다. */
const DASH = '—';

function orDash(value: ReactNode): ReactNode {
  if (value === null || value === undefined || value === '') return DASH;
  if (typeof value === 'number' && !Number.isFinite(value)) return DASH;
  return value;
}

/* ─────────────────────────────────────────────────────────────────────────────
   Block — 구획
   ───────────────────────────────────────────────────────────────────────────── */

export type BlockTone = 'default' | 'alert' | 'flat';

export function Block({
  title,
  extra,
  span = 1,
  tone = 'default',
  children,
}: {
  title?: string;
  /** 제목 우측 슬롯 — 배지·보조 행동. */
  extra?: ReactNode;
  span?: number;
  tone?: BlockTone;
  children: ReactNode;
}) {
  // 🔒 제목도 extra 도 없으면 헤더를 아예 만들지 않는다. 빈 헤더는 보이지 않는 여백을
  //    만들고, 그것이 쌓인 것이 운영 허브의 대량 여백이었다.
  const hasHeader = Boolean(title || extra);
  return (
    // 🔒 span 은 **인라인 스타일이 아니라 `data-span`** 이다. 인라인은 미디어쿼리가 못
    //    이겨서, 1컬럼 프리셋(1024)에서 `span 2` 가 접히지 않고 가로로 넘친다.
    //    이 파일의 자기 규약("스타일을 소유하지 않는다")과도 그쪽이 맞다.
    <section className="blk" data-tone={tone} data-span={Math.max(1, span)}>
      {hasHeader && (
        <div className="blk-h">
          {title && <h2>{title}</h2>}
          <span className="blk-sp" />
          {extra}
        </div>
      )}
      {children}
    </section>
  );
}

/* ─────────────────────────────────────────────────────────────────────────────
   Stat — 지표 타일
   ───────────────────────────────────────────────────────────────────────────── */

export type StatTone = 'default' | 'urgent' | 'up' | 'down';

export function Stat({
  label,
  value,
  detail,
  tone = 'default',
}: {
  label: string;
  value: ReactNode;
  /** 보조 설명 — "기한 오늘 18:00" 처럼 **왜 이 숫자가 중요한지**. */
  detail?: ReactNode;
  tone?: StatTone;
}) {
  return (
    <div className="stat" data-tone={tone}>
      <div className="stat-k">{label}</div>
      <div className="stat-v">{orDash(value)}</div>
      {/* 🔒 보조설명이 없으면 빈 줄을 남기지 않는다 — 타일 높이가 들쭉날쭉해진다. */}
      {detail ? <div className="stat-d">{detail}</div> : null}
    </div>
  );
}

export function StatGrid({ children }: { children: ReactNode }) {
  const count = Array.isArray(children) ? children.length : 1;
  return (
    <div className="stats" data-count={count}>
      {children}
    </div>
  );
}

/* ─────────────────────────────────────────────────────────────────────────────
   KeyValue — 레이블·값 행
   ───────────────────────────────────────────────────────────────────────────── */

export function KeyValue({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="kv">
      <span className="kv-k">{label}</span>
      <b className="kv-v">{orDash(value)}</b>
    </div>
  );
}

/* ─────────────────────────────────────────────────────────────────────────────
   DataTable — 표
   ───────────────────────────────────────────────────────────────────────────── */

export type Column = {
  key: string;
  header: string;
  align?: 'left' | 'center' | 'right';
  /** 자릿수 정렬(tabular-nums). 금액·수량은 반드시 켠다 — 안 켜면 비교가 안 된다. */
  numeric?: boolean;
  width?: string;
  /**
   * 오른쪽에 **고정**되는 열 (PLAN_56 Phase 8).
   *
   * 🔴 표가 컨테이너보다 넓으면 `.tbl-wrap` 이 가로로 스크롤한다 — 설계대로다. 그런데
   *    그때 제일 먼저 밀려나는 것이 **마지막 열**이고, 이 레포에서는 하필 거기에
   *    누르는 것이 있었다(실측 2026-08-25):
   *
   *    | 화면 | 밀려난 것 | 얼마나 |
   *    |---|---|---|
   *    | `/store/margin` | `펼치기` — 메뉴별 원가 구성(파이)을 여는 **유일한** 입구 | 320px |
   *    | `/notifications/approvals` | `제안 채택`·`제안 반려` — 결정 화면의 결정 버튼 | 116px |
   *
   * 🔒 숫자 열은 밀려도 된다(오른쪽으로 밀어 보면 된다). **행동이 밀리면 안 된다** —
   *    화면은 멀쩡한데 그 화면의 요점에 손이 닿지 않게 된다.
   * ⚠️ 고정된 칸은 아래를 **덮으므로** 배경이 불투명해야 한다. 행 상태(선택·잠김)마다
   *    배경이 다르니 `globals.css` 에서 상태별로 함께 지정한다 — 하나만 지정하면
   *    선택된 행에서 그 칸만 색이 어긋난다.
   */
  sticky?: 'right';
};

export type Row = {
  id: string;
  cells: Record<string, ReactNode>;
  /** 선택·강조 상태. */
  selected?: boolean;
  /**
   * 막힌 행 (PLAN_55 Phase C5·C6).
   *
   * 🔒 배지만 고치고 행이 그대로 남으면 **목록을 훑는 눈이 먼저 속는다.** 카드 관용구
   *    (`gate-row`)가 `data-unlocked` 로 지키던 성질이라 표로 옮기면서 함께 옮긴다.
   */
  locked?: boolean;
};

/** 유연 열의 바닥 — `.tbl [data-flex='true'] { min-width: 240px }` 와 **같은 값**이어야 한다. */
const FLEX_COLUMN_MIN_PX = 240;

/**
 * 표가 **줄어들 수 있는 한계**.
 *
 * 🔴 열에 `width` 를 줘도 표는 그만큼 유지되지 않는다 (실측 2026-08-25 · `/store/margin`).
 *    HTML 표에서 `width` 는 **힌트**여서, `width: 100%` 인 표가 컨테이너에 안 들어가면
 *    브라우저는 선언된 폭을 무시하고 내용 최소까지 줄인다. Phase 3 이 열 둘을 더하자
 *    `판매량` 열이 84px 선언인 채로 **59px** 로 렌더되고 `108개` 가 두 줄로 접혔다.
 *
 * ⚠️ 그 접힘은 **모든 센서를 통과한다** — 요소도 있고 글자도 있고 클릭도 된다
 *    (`[[clipped-layout-passes-every-sensor]]`). 잡은 것은 셀 기하를 재는 검사 하나뿐이다.
 *
 * ⇒ 표에 **바닥을 준다.** 그러면 컨테이너를 넘고 `.tbl-wrap` 의 가로 스크롤이 제 일을
 *    한다 — 짓눌리는 대신 스크롤된다. 들어가는 표는 바닥이 폭보다 작으므로 그대로다.
 *
 * 🔒 `px` 가 아닌 폭이 하나라도 있으면 **바닥을 포기한다.** 절반만 더한 숫자는 아무것도
 *    보장하지 못하면서 보장하는 것처럼 보인다.
 */
function minTableWidth(columns: readonly Column[]): string | undefined {
  let total = 0;
  for (const column of columns) {
    if (!column.width) {
      total += FLEX_COLUMN_MIN_PX;
      continue;
    }
    const px = /^(\d+(?:\.\d+)?)px$/.exec(column.width);
    if (!px) return undefined;
    total += Number(px[1]);
  }
  return total > 0 ? `${total}px` : undefined;
}

export function DataTable({
  columns,
  rows,
  caption,
  empty = '표시할 항목이 없어요',
}: {
  columns: readonly Column[];
  rows: readonly Row[];
  /** 표의 접근 가능한 이름. 화면에는 숨는다. */
  caption: string;
  empty?: ReactNode;
}) {
  // 🔒 머리만 있는 표를 남기지 않는다. 빈 표는 "자료 없음" 이 아니라 "고장" 으로 읽힌다.
  if (rows.length === 0) {
    return (
      <p className="tbl-empty" role="status">
        {empty}
      </p>
    );
  }

  return (
    /*
      🔴 **`.tbl-wrap` 이 그리드 자식이면 표가 통째로 사라진다** (실측 2026-08-25 ·
         `/store/margin`). `overflow-x: auto` 는 **양축**을 스크롤 컨테이너로 만들고
         (한 축만 non-visible 이면 다른 축이 `auto` 로 계산된다), 스크롤 컨테이너의
         자동 최소 크기는 0 이라 `.pos-content` 가 그 칸에 **`0px` 트랙**을 준다.
         행 7개가 멀쩡히 있는데 화면에는 **머리만** 남았다.

      ⚠️ `min-height: max-content` 로는 못 고친다 — 항목만 커지고 **트랙은 0 그대로**라
         다음 구획 위로 314px 겹친다(`.briefing-board` 에서 겪은 것과 같은 함정).

      ⇒ **평범한 블록으로 한 겹 감싼다.** 자동 최소 크기 0 규칙은 flex·grid *항목*에만
         걸리므로, 그리드가 보는 것이 블록이면 트랙이 내용만큼 자란다. 가로 스크롤은
         안쪽 `.tbl-wrap` 이 그대로 갖는다(둘 다 필요하다).
    */
    <div className="tbl-block">
      <div className="tbl-wrap">
        <table className="tbl" style={{ minWidth: minTableWidth(columns) }}>
        <caption className="tbl-caption">{caption}</caption>
        <thead>
          <tr>
            {columns.map((column) => (
              <th
                key={column.key}
                scope="col"
                data-align={column.align ?? 'left'}
                /*
                  🔴 **폭을 안 준 열이 1글자 폭으로 짓눌렸다** (실측 2026-08-25 — 승인
                     검토함에서 `우유 발주 단가 조정 제안` 이 **세로로 한 글자씩** 800px
                     넘게 흘렀다). 고정 폭 6개의 합(748px)이 표 컨테이너(759px)를 거의
                     다 먹어서, 남은 열이 최소 내용 폭까지 눌린 것이다 — 한글은 아무
                     데서나 줄바꿈되므로 그 최소가 **한 글자**다.

                  🔒 `toBeVisible()` 도 대비 검사도 이것을 통과한다. 요소도 있고 글자도
                     있고 클릭도 된다 — 사람만 못 읽는다(`clipped-layout-passes-every-sensor`).

                  ⇒ 유연 열에 **바닥**을 준다. 그러면 표가 컨테이너를 넘고,
                     `.tbl-wrap` 의 `overflow-x: auto` 가 비로소 제 일을 한다.
                */
                data-flex={column.width ? undefined : 'true'}
                data-sticky={column.sticky}
                style={column.width ? { width: column.width } : undefined}
              >
                {column.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr
              key={row.id}
              data-selected={row.selected ? 'true' : undefined}
              data-unlocked={row.locked === undefined ? undefined : String(!row.locked)}
            >
              {columns.map((column) => (
                <td
                  key={column.key}
                  data-align={column.align ?? 'left'}
                  data-numeric={column.numeric ? 'true' : undefined}
                  data-flex={column.width ? undefined : 'true'}
                  data-sticky={column.sticky}
                >
                  {orDash(row.cells[column.key])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
        </table>
      </div>
    </div>
  );
}

/* ─────────────────────────────────────────────────────────────────────────────
   ProgressBar — 진행률
   ───────────────────────────────────────────────────────────────────────────── */

export function ProgressBar({ percent, label }: { percent: number; label: string }) {
  // 🔒 범위를 벗어난 값을 잘라낸다. 110% 짜리 막대는 컨테이너를 넘쳐 레이아웃을 부수고,
  //    NaN 은 `width: NaN%` 로 나가 아무 말 없이 사라진다.
  const safe = Number.isFinite(percent) ? Math.min(100, Math.max(0, Math.round(percent))) : 0;
  return (
    <div
      className="bar"
      role="progressbar"
      aria-label={label}
      aria-valuenow={safe}
      aria-valuemin={0}
      aria-valuemax={100}
    >
      <i style={{ width: `${safe}%` }} />
    </div>
  );
}

/* ─────────────────────────────────────────────────────────────────────────────
   Timeline — 실행 상태
   ───────────────────────────────────────────────────────────────────────────── */

export type TimelineItem = {
  title: string;
  detail?: ReactNode;
  done?: boolean;
};

export function Timeline({ items, label }: { items: readonly TimelineItem[]; label: string }) {
  return (
    <ol className="tl" aria-label={label}>
      {items.map((item) => (
        <li key={item.title} className="tl-i" data-done={item.done ? 'true' : 'false'}>
          <b className="tl-t">{item.title}</b>
          {item.detail ? <span className="tl-d">{item.detail}</span> : null}
        </li>
      ))}
    </ol>
  );
}

/* ─────────────────────────────────────────────────────────────────────────────
   BulkBar — 일괄 처리
   ───────────────────────────────────────────────────────────────────────────── */

export function BulkBar({
  selectedCount,
  actions,
}: {
  selectedCount: number;
  actions: ReactNode;
}) {
  // 🔒 0건이면 바 자체를 내지 않는다 — 누를 수 없는 버튼을 보여주면 그게 고장으로 읽힌다.
  if (selectedCount <= 0) return null;
  return (
    <div className="bulkbar">
      <span className="bulkbar-n">{selectedCount}건 선택됨</span>
      <span className="blk-sp" />
      {actions}
    </div>
  );
}

/* ─────────────────────────────────────────────────────────────────────────────
   Stepper — 수량
   ───────────────────────────────────────────────────────────────────────────── */

/**
 * 수량 스텝퍼 (PLAN_55 Phase C5).
 *
 * 🔴 **PoS 화면에서 수량은 타이핑이 아니라 두드림이다.** 정본 웹 16화면 중 7화면이
 *    스텝퍼를 쓴다(발주·재고·근무 인원). 우리는 전부 자유 텍스트라 ① 한 손으로 못 고치고
 *    ② 오타가 제출 후 검증 오류로만 돌아왔다.
 *
 * 🔒 **자유 입력을 없애지 않는다.** 12 → 300 을 두드릴 수는 없다. 스텝퍼는 입력을
 *    **감싸는** 것이지 대체하는 것이 아니다.
 *
 * 🔒 **값은 문자열로 오간다.** 소비자의 검증(`versionIssues`)이 원문 문자열을 보고
 *    판정하므로, 여기서 숫자로 바꿔 돌려주면 *"수량을 정수로 적어 주세요"* 를 낼 기회가
 *    사라진다 — 화면이 조용히 고쳐 버리면 사용자가 적은 것과 나가는 것이 달라진다.
 */
export function Stepper({
  label,
  value,
  onChange,
  min = 0,
  /** 화면에 라벨을 그릴지. 표 안에서는 열 머리가 이미 라벨이라 숨긴다. */
  hideLabel = false,
  id,
}: {
  label: string;
  value: string;
  onChange: (next: string) => void;
  min?: number;
  hideLabel?: boolean;
  id?: string;
}) {
  const fieldId = id ?? `step-${label}`;
  // ⚠️ 숫자가 아니면 두드림을 **잠근다.** 0 으로 가정해 1 을 만들면 사용자가 적은 것을
  //    화면이 조용히 버린다 — 그건 도움이 아니라 자료 손실이다.
  const parsed = /^-?\d+$/.test(value.trim()) ? Number(value.trim()) : null;
  const canDown = parsed !== null && parsed > min;
  const canUp = parsed !== null;

  return (
    <div className="step">
      <label className={hideLabel ? 'sr-only' : 'step-k'} htmlFor={fieldId}>
        {label}
      </label>
      <div className="step-row">
        <button
          className="step-b"
          type="button"
          aria-label="하나 줄임"
          disabled={!canDown}
          onClick={() => parsed !== null && onChange(String(parsed - 1))}
        >
          −
        </button>
        <input
          id={fieldId}
          className="step-i"
          type="text"
          inputMode="numeric"
          value={value}
          onChange={(event) => onChange(event.target.value)}
        />
        <button
          className="step-b"
          type="button"
          aria-label="하나 늘림"
          disabled={!canUp}
          onClick={() => parsed !== null && onChange(String(parsed + 1))}
        >
          +
        </button>
      </div>
    </div>
  );
}

/* ─────────────────────────────────────────────────────────────────────────────
   AlertBanner — 긴급
   ───────────────────────────────────────────────────────────────────────────── */

export function AlertBanner({
  title,
  detail,
  action,
}: {
  title: string;
  detail?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="alertbar" role="alert">
      <div className="alertbar-body">
        <b className="alertbar-t">{title}</b>
        {detail ? <div className="alertbar-d">{detail}</div> : null}
      </div>
      {action}
    </div>
  );
}
