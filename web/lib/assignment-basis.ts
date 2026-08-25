/**
 * *"왜 이 사람인가"* 를 사람이 읽는 말로 (PLAN_57 Phase 5).
 *
 * 백엔드는 근거를 `shift:<시작ISO>/<끝ISO>` 로 적는다 — 기계가 다시 읽을 수 있어야 하고,
 * 한글 문장을 DB 에 적으면 나중에 그 문장을 바꿀 때 **과거 행이 옛 문장으로 남는다**.
 * 그래서 저장은 좌표로, 표시는 여기서 한다.
 *
 * 🔒 **서울 시간으로 그린다.** 서버는 UTC 로 적고 매장은 서울 시간으로 산다 — 그대로
 *    보여 주면 마감 근무가 오전으로 보인다([[timezone-boundary-defects]]).
 *
 * ⚠️ 이 파일은 **의존이 없다.** 여기에 서버 전용 모듈을 하나라도 끌어들이면 그것이
 *    클라이언트 번들로 따라간다([[import-pulls-the-whole-file]]).
 */

const SHIFT_PREFIX = 'shift:';

function seoulTime(iso: string): string | null {
  const parsed = Date.parse(iso);
  if (Number.isNaN(parsed)) return null;
  return new Intl.DateTimeFormat('ko-KR', {
    timeZone: 'Asia/Seoul',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(new Date(parsed));
}

/**
 * 근거 문자열 → 화면 문장. 읽을 수 없으면 **`null`** 이다.
 *
 * 🔒 모르는 모양을 원문 그대로 띄우지 않는다 — `shift:2026-08-25T06:00:00+00:00/...` 은
 *    점주에게 아무 뜻이 없고, 뜻 없는 글자는 그 열을 죽인다. 대신 아무 말도 하지 않고
 *    호출자가 대체 문구를 고르게 한다.
 */
export function assignmentBasisLabel(basis: string | null): string | null {
  if (!basis || !basis.startsWith(SHIFT_PREFIX)) return null;
  const window = basis.slice(SHIFT_PREFIX.length);
  // ⚠️ `/` 로 **한 번만** 가른다. ISO 시각에는 `/` 가 없지만, 나중에 근거 종류가 늘면
  //    뒤쪽에 구분자가 더 붙을 수 있다 — 그때 앞 두 조각만 쓰는 편이 안전하다.
  const divider = window.indexOf('/');
  if (divider < 0) return null;
  const start = seoulTime(window.slice(0, divider));
  const end = seoulTime(window.slice(divider + 1));
  if (!start || !end) return null;
  return `근무 ${start}–${end}`;
}
