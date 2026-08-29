/**
 * 집행 연결 사유를 **점주가 읽을 수 있는 문장으로** 바꾼다 (2026-08-27).
 *
 * ## 🔴 왜 이 파일이 생겼나
 *
 * `schedules.py` 는 `runtime_linkage_reason` 에 **영문 진단 문구**를 담는다. 그것 자체는
 * 옳다 — 로그·DB 열에 남아 장애를 쫓을 때 쓰는 값이다. 문제는 웹이 그 값을 **그대로**
 * 사용자 문장 안에 끼워 넣고 있었다는 것이다:
 *
 * > 확정 요청을 접수했습니다 — 대기열에 올렸음
 * > **(frozen LangGraph run is queued; approval and outbox do not exist yet)**.
 *
 * 🔒 그래서 진단은 파이썬에 그대로 두고, **번역은 경계에서** 한다. 파이썬을 한글로 바꾸면
 *    운영 쪽이 읽던 값이 함께 바뀐다 — 사용자 문장과 진단 문구는 수명도 독자도 다르다.
 *
 * ## 🔒 모르는 사유는 버린다
 *
 * 파이썬에 사유가 하나 늘고 여기 번역이 없으면 **문구를 생략한다.** 흘려보내면 그날
 * 점주가 영문을 보고, 지어내면 틀린 설명을 보게 된다. 둘 다 나쁘므로 아무 말도 하지
 * 않는다 — 감싸는 한글 문장이 이미 무엇을 하면 되는지 말하고 있다.
 *
 * ⚠️ 그 생략이 **조용한 누락이 되지 않도록** `schedule-linkage-reason.test.ts` 가
 *    파이썬 원본을 읽어 전수 대조한다([[register-gaps-as-sensors]]).
 */

/** 🔒 파이썬의 f-string 과 **같은 모양**이어야 한다 — 센서가 이 상수로 대조한다. */
export const RUN_TERMINATION_TEMPLATE = 'schedule approval runtime terminated as {run_status}';

/** 실행이 실패로 끝난 이유. 정본은 `schedules.py` 의 `elif run_status in {...}` 집합이다. */
const TERMINATION: Record<string, string> = {
  failed: '실행이 중단됐습니다 — 처리 실패',
  timed_out: '실행이 중단됐습니다 — 시간 초과',
  budget_exhausted: '실행이 중단됐습니다 — 이번 주기 예산 소진',
  policy_denied: '실행이 중단됐습니다 — 자동 처리 권한이 허용하지 않음',
  model_blocked: '실행이 중단됐습니다 — 안전 점검에 걸림',
  policy_drift: '실행이 중단됐습니다 — 정책이 그 사이에 바뀜',
};

/**
 * 영문 사유 → 한글 문장.
 *
 * ⚠️ **키를 손으로 줄여 적지 마라.** 파이썬 리터럴과 **글자까지 같아야** 센서가 대조한다.
 */
const EXACT: Record<string, string> = {
  'kakao_alimtalk connector is not bound; no runtime run was created':
    '알림톡 연결이 아직 등록되지 않아 실행이 만들어지지 않았습니다',
  // 🔒 계산된 키다 — 파이썬 쪽이 두 줄로 이어 붙인 문자열이라 여기서도 이어 붙인다.
  //    한 줄로 적으면 100자를 넘겨 포매터가 접고, 접히면 파이썬 원문과 대조가 어려워진다.
  ['deployment has no runtime artifact for this capability; '
  + 'the request is recorded but nothing will execute it']:
    '이 기능을 실행할 배포본이 아직 없습니다 — 요청은 기록됐지만 실행할 것이 없습니다',
  'schedule inputs or draft version changed; old approval is not executable':
    '근무표 입력이나 초안이 바뀌어 앞서 받은 승인은 더 이상 쓸 수 없습니다',
  'durable LangGraph run is waiting on the exact immutable A1 approval':
    '실행이 바로 이 요청에 대한 승인을 기다리며 멈춰 있습니다',
  'approval and aggregate outbox were created atomically; resume is pending':
    '승인과 발송 대기열이 함께 만들어졌고 실행이 다시 이어지기를 기다립니다',
  'approved aggregate saga is executing its immutable child steps':
    '승인된 절차가 하위 단계를 하나씩 실행하는 중입니다',
  'approved aggregate saga completed with durable step receipts':
    '승인된 절차가 단계마다 기록을 남기고 끝났습니다',
  'schedule approval runtime was cancelled or rejected': '실행이 취소되거나 반려됐습니다',
  'frozen LangGraph run is queued; approval and outbox do not exist yet':
    '실행 대기열에는 올랐지만 승인 항목은 아직 만들어지지 않았습니다',
};

/**
 * 사용자에게 보여줄 한글 문장. 모르는 사유면 `null` — 부르는 쪽이 문구를 **생략**한다.
 */
export function linkageReasonInKorean(raw: string): string | null {
  const reason = raw.trim();
  if (!reason) return null;
  if (reason in EXACT) return EXACT[reason];

  const [head, tail] = RUN_TERMINATION_TEMPLATE.split('{run_status}');
  if (reason.startsWith(head) && reason.endsWith(tail)) {
    const status = reason.slice(head.length, reason.length - tail.length);
    return TERMINATION[status] ?? null;
  }
  return null;
}

/** 센서 전용 — 표에 죽은 항목이 남지 않았는지 대조한다. */
export const LINKAGE_REASON_FOR_TEST = { exact: EXACT, termination: TERMINATION } as const;
