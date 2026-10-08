import { spawnSync } from 'node:child_process';

/**
 * 실 백엔드 라이브 스위트의 공용 상수·판별자 (PLAN_53 Phase 7).
 *
 * 이 스위트는 `e2e/tests/` 와 **다른 것을 검증한다.** 그쪽은 fixture 위에서 화면의 분기와
 * 문구를 본다. 여기는 브라우저 → BFF → FastAPI → **실 Postgres** 가 실제로 관통하는지를
 * 본다. 그래서 fixture 가 하나라도 끼면 이 스위트는 **자기가 검증하려던 것을 잃는다.**
 *
 * 🔒 **가장 위험한 실패는 빨간 게 아니라 초록이다.** `STOREOS_API_URL` 없이 뜬 Next 서버를
 *    재사용하면 fixture 가 응답하고, 화면은 정상으로 보이고, 이 스위트는 **통과한다** —
 *    그리고 그 초록은 배선이 아니라 fixture 에 대한 진술이 된다. 그래서 아래 `NEVER_REAL`
 *    양성 대조와 `playwright.live.config.ts` 의 `reuseExistingServer: false` 가 함께 있다.
 */

/** 이 스위트가 만드는 매장 이름의 접두사. 리셋 스크립트가 이 값으로 지운다. */
export const LIVE_STORE_PREFIX = 'E2E-LIVE-';

/**
 * 🔒 **fixture 에만 있고 시드에는 없는 이름.** 등록 보드에 이게 보이면 fixture 가 켜진
 *    것이고, 이 스위트의 모든 단언은 무의미하다. 그래서 매 실행 시작에 한 번 확인한다.
 *    (`web/lib/onboarding-status-e2e.ts` 의 두 번째 매장. 시드에는 `성수점` 뿐이다.)
 */
export const NEVER_REAL = '연남점';


/**
 * 포트를 3000/8080 에서 **일부러 떨어뜨린다.**
 *
 * 개발자가 손으로 띄워 둔 `pnpm dev`(fixture 켜짐)를 Playwright 가 재사용하면 이 스위트는
 * 조용히 fixture 를 검증한다. 포트를 분리하면 그 사고가 구조적으로 불가능해진다.
 *
 * ⚠️ **그렇다고 `pnpm dev` 와 동시에 돌릴 수 있는 것은 아니다**(실측 2026-08-20).
 *    Next 16 은 **같은 디렉터리에 dev 서버 두 개를 거부한다** — 포트가 달라도
 *    `Another next dev server is already running` 으로 죽는다. 라이브 스위트를 돌리기
 *    전에 기존 dev 서버를 멈춰야 한다. (포트 분리의 이득은 *동시 실행* 이 아니라
 *    **잘못된 재사용의 구조적 차단** 이다.)
 */
export const LIVE_WEB_PORT = Number(process.env.STOREOS_LIVE_WEB_PORT ?? 3100);
export const LIVE_API_PORT = Number(process.env.STOREOS_LIVE_API_PORT ?? 8100);

/**
 * 로컬 worker 포트. `/tick` 은 api 앱에 없고 worker 앱이 소유한다(PLAN_62 D62-04).
 *
 * 🔴 `/tick` 을 `LIVE_API_PORT` 로 쏘면 404 다. api 포트가 아니라 **이 포트**여야 한다(PLAN_70 D-56).
 *    `test/unit/deploy/test_tick_moved_to_worker.py` 가 `${..API_PORT}/tick` 형태를 막는다.
 */
export const LIVE_WORKER_PORT = Number(process.env.STOREOS_LIVE_WORKER_PORT ?? 8101);

/**
 * `scripts/dev/run_local_dev_worker.py` 의 `LOCAL_DEV_TICK_TOKEN` 과 같아야 한다.
 *
 * 🔒 갈리면 `/tick` 이 401 이다. 라이브 스펙의 `runTick` 은 tick 의 성패는 묻지 않지만(DB 가
 *    판정 기준이다) **호출이 tick 에 닿았는지** 는 확인하므로, 401·404·503 은 그 자리에서
 *    원인을 말하며 빨개진다. `test/unit/test_live_e2e_harness_contract.py` 가 두 값의 일치를
 *    고정한다.
 */
export const LIVE_TICK_TOKEN = 'e2e-mock-tick-token';

/** API, reset and DB probes must share the same isolated database. */
export const LIVE_ADMIN_DSN = process.env.STOREOS_LIVE_ADMIN_DSN
  ?? 'postgresql://postgres:postgres@127.0.0.1:5433/storeos_live';

/**
 * 🔴 **`127.0.0.1` 이 아니라 `localhost` 여야 한다** (실측 2026-08-20).
 *
 * Next 16 dev 는 `/_next/*` 개발 리소스에 대해 교차 출처 요청을 **기본 차단**한다.
 * `127.0.0.1` 로 접속하면 Next 가 그것을 다른 출처로 보고 클라이언트 번들을 막는데,
 * 그 결과는 404 도 오류 페이지도 아니다 — **서버 HTML 은 정상으로 그려지고 하이드레이션만
 * 조용히 일어나지 않는다.**
 *
 * 그 상태의 증상이 지독하게 오해를 부른다: `fill()` 은 성공하고 값도 DOM 에 남는데
 * `onChange` 가 React 에 닿지 않아 버튼이 영원히 `disabled` 다. 즉 **"입력이 안 먹는다"**
 * 처럼 보이지만 실제 원인은 입력이 아니라 **번들 차단**이다.
 * (`⚠ Blocked cross-origin request to Next.js dev resource` — 서버 로그에만 찍힌다.)
 *
 * `next.config` 의 `allowedDevOrigins` 로도 풀 수 있지만, 그건 **프로덕션 설정 파일에
 * 테스트 사정을 적는 것**이다. 접속 호스트를 맞추는 쪽이 옳다.
 */
export const LIVE_BASE_URL = `http://localhost:${LIVE_WEB_PORT}`;

/**
 * 실행마다 다른 꼬리표.
 *
 * 🔒 **이 값이 화면에 다시 나타나는 것이 곧 실 백엔드가 돌았다는 증거다.** 모의 지도
 *    어댑터는 후보 이름을 `"<입력한 주소> 후보 N"` 으로 만들므로(`onboarding_mock.py`),
 *    내가 방금 타이핑한 고유 주소가 후보에 박혀 돌아온다. fixture 는 고정 문자열이라
 *    이 값을 절대 만들어 낼 수 없다.
 *
 * ⚠️ 모듈 스코프에서 한 번만 만든다. 스위트는 `workers: 1` 이라 한 프로세스가 전부
 *    돌고, 그래서 모든 spec 이 같은 꼬리표를 본다.
 */
export const RUN_TAG = `${Date.now().toString(36)}${Math.floor(Math.random() * 1e4)}`;

/** 이 실행이 쓸 매장 이름 — 접두사 + 꼬리표 + 구분자. */
export function liveStoreName(slot: string): string {
  return `${LIVE_STORE_PREFIX}${slot}-${RUN_TAG}`;
}

/** 이 실행이 쓸 주소. 지도 후보 이름에 그대로 되돌아온다. */
export function liveStoreAddress(slot: string): string {
  return `서울 성동구 라이브로 ${slot} ${RUN_TAG}`;
}

export type LiveStoreRow = {
  id: string;
  name: string;
  address: string | null;
  map_state: string;
  onboarding_state: string;
};

/**
 * 마진 완주가 실 DB 에 남긴 것 (PLAN_54 C2 Phase 7).
 *
 * 🔒 **매장별이다.** 테넌트 합계로 재면 다른 매장이 남긴 한 건이 단언을 통과시킨다.
 */
export type LiveMarginCounts = {
  menu_costs: number;
  sales: number;
  snapshots: number;
  exceptions: number;
  cases: number;
};

/**
 * 초대받은 사람이 **실제로 존재하게 되었는가** (PLAN_54 C4 Phase 2).
 *
 * 🔒 세 표를 각각 센다. `_accept` 는 users → staff → membership 순으로 만들고, 그중
 *    하나만 생기는 부분 실패가 가능하다 — 합계 하나로는 그것을 구별하지 못한다.
 */
export type LiveInvitee = {
  users: number;
  staff: number;
  memberships: number;
  invitations: { pending: number; accepted: number };
};

/**
 * F02 점검·업무 지시 흔적 — **매장별**이다 (PLAN_54 C5 Phase 7).
 *
 * 🔒 테넌트 합계로 세면 다점포 단언이 통과해 버린다: 다른 매장이 남긴 한 건이
 *    "이 매장에서 했다" 를 증명한 것처럼 보인다. `margin` 이 같은 이유로 매장별이다.
 *
 * ⚠️ 안쪽 키는 **상태 이름**(`todo`·`done`·`open` …)이고, 없는 상태는 키가 아예 없다.
 *    `?? 0` 으로 읽어라 — `undefined` 와 0 을 구별하려는 자리가 아니다.
 */
export type LiveOperations = {
  sessions: Record<string, Record<string, number>>;
  items: Record<string, Record<string, number>>;
  tasks: Record<string, Record<string, number>>;
};

/**
 * F03 근무표 사슬 + F04 근태가 **어디까지 갔는가** — 매장별 (PLAN_54 C6 Phase 7,
 * `shifts`·`attendance_records` 는 M5 Exit ② 실측을 위해 2026-08-24 추가).
 *
 * 🔴 `approvals`→`shifts` 가 이 스위트의 핵심이다. 앞의 다섯은 화면에서 한 일이 실
 *    Postgres 에 닿았다는 증거이고, 뒤 둘은 **그 다음 걸음들이 일어났는가** 다:
 *
 *        준비 + run 큐  →  approval_requests 행(검토함)  →  승인  →  shifts 행
 *
 *    첫 화살표(run 큐→검토함)의 배선은 2026-08-24 에 되살아났다
 *    (`test/harness/test_prepared_decision_consumer.py`) — 그런데 그것을 굴리려면
 *    `/tick` 이 실제로 호출돼야 한다. `08` 의 어느 테스트가 그것까지 확인했는지는
 *    그 파일을 봐라 — 이 주석에 결과를 다시 적지 않는다(낡으면 거짓말이 된다).
 */
export type LiveSchedules = {
  cycles: number;
  drafts: number;
  availability: number;
  preparations: number;
  runs: number;
  approvals: number;
  shifts: number;
  attendance_records: number;
};

/** F07 재고·발주 흔적 — 매장별 (PLAN_54 C8 Phase 7 · M2 Exit ③). */
export type LiveInventory = {
  inventory_items: number;
  order_recommendations: number;
};

/**
 * F10 캠페인 사슬 흔적 — 매장별 (PLAN_54 C7 live E2E).
 *
 * 🔒 `plans` 가 1 이상이면 `segments`·`campaigns` 도 이미 1 이상이다 — FK 가 존재하는
 *    캠페인 없이는 발송안을 못 만든다. 그래도 셋을 각각 준다: 어느 칸에서 사슬이
 *    끊겼는지(예: 세그먼트만 생기고 캠페인은 안 생김)를 구별할 수 있어야 한다.
 */
export type LiveCampaigns = {
  segments: number;
  campaigns: number;
  plans: number;
};

/**
 * F06 지원사업 준비실 흔적 — 매장별, **상태별** (PLAN_54 C9 live E2E).
 *
 * 🔒 상태를 키로 준다(`{"matched_candidate": 1}` vs `{"cancelled": 1}`) — 하나로
 *    뭉치면 "준비실이 생겼다" 와 "중단까지 됐다" 를 구별할 수 없다.
 */
export type LiveGrants = Record<string, number>;

export type LiveProbe = {
  stores: LiveStoreRow[];
  seed_store: LiveStoreRow | null;
  margin: Record<string, LiveMarginCounts>;
  margin_case_ids: Record<string, string[]>;
  billing: string | null;
  billable_stores: number | null;
  invitee: LiveInvitee;
  operations: LiveOperations;
  schedules: Record<string, LiveSchedules>;
  inventory: Record<string, LiveInventory>;
  campaigns: Record<string, LiveCampaigns>;
  grants: Record<string, LiveGrants>;
};

/**
 * 초대받는 사람이 쓰는 더미 토큰.
 *
 * 🔒 `scripts/run_local_dev_api.DEV_INVITEE_TOKEN` · `/api/test/session` 의
 *    `INVITEE_ACCESS_TOKEN` 과 **같은 값**이어야 한다. 셋의 일치는
 *    `test/unit/test_live_e2e_harness_contract.py` 가 상시 고정한다 — 갈리면 수락만
 *    401 이 되고 화면에는 "초대를 수락할 수 없습니다" 로만 보인다.
 */
export const INVITEE_ACCESS_TOKEN = 'e2e-mock-invitee-token';

/**
 * HQ02 manager browser verification token. Same value as run_local_dev_api.DEV_MANAGER_TOKEN
 * and /api/test/session MANAGER_ACCESS_TOKEN.
 */
export const MANAGER_ACCESS_TOKEN = 'e2e-mock-manager-token';

/** HQ04: fixed store B staff token, matching the dev resolver and issuer allowlist. */
export const STAFF_B_ACCESS_TOKEN = 'e2e-mock-staff-b-token';

export function probeInvitee(): LiveInvitee {
  return probeDatabase().invitee;
}

/** 이 매장의 마진 흔적. 아직 아무것도 없으면 전부 0 — `undefined` 가 아니다. */
export function probeMargin(storeId: string): LiveMarginCounts {
  return (
    probeDatabase().margin[storeId] ?? {
      menu_costs: 0,
      sales: 0,
      snapshots: 0,
      exceptions: 0,
      cases: 0,
    }
  );
}

/** 이 매장의 근무표 흔적. 아직 아무것도 없으면 전부 0 — `undefined` 가 아니다. */
export function probeSchedules(storeId: string): LiveSchedules {
  return (
    probeDatabase().schedules[storeId] ?? {
      cycles: 0,
      drafts: 0,
      availability: 0,
      preparations: 0,
      runs: 0,
      approvals: 0,
      shifts: 0,
      attendance_records: 0,
    }
  );
}

/** 이 매장의 재고·발주 흔적. 아직 아무것도 없으면 전부 0 — `undefined` 가 아니다. */
export function probeInventory(storeId: string): LiveInventory {
  return (
    probeDatabase().inventory[storeId] ?? {
      inventory_items: 0,
      order_recommendations: 0,
    }
  );
}

/** 이 매장의 캠페인 사슬 흔적. 아직 아무것도 없으면 전부 0 — `undefined` 가 아니다. */
export function probeCampaigns(storeId: string): LiveCampaigns {
  return (
    probeDatabase().campaigns[storeId] ?? {
      segments: 0,
      campaigns: 0,
      plans: 0,
    }
  );
}

/** 이 매장의 F06 준비실 흔적, 상태별. 아직 아무것도 없으면 빈 객체 — `undefined` 가 아니다. */
export function probeGrants(storeId: string): LiveGrants {
  return probeDatabase().grants[storeId] ?? {};
}

/**
 * 이 매장을 캠페인 기회(F10 `recommend_campaign`)와 매칭되게 만든다
 * (PLAN_54 C7 live E2E).
 *
 * 🔒 `test_campaign_opportunity_api_pg.py` 의 `client` 픽스처가 심는 것과 **같은 값
 *    조합**이다 — 그 조합이 `recommend_campaign` 을 돌려주는 것도, `CampaignPlanForm`
 *    의 기본값(`inventoryCap=20`·`marginFloorRate=0.2`)이 그 조합의 `facts` 를 통과하는
 *    것도 이미 그 pytest 로 증명돼 있으므로 여기서 새로 추측하지 않는다. 유일한 차이는
 *    날짜다 — 그 테스트는 고정된 과거 날짜(`_DAY`)에 앵커링돼 있지만, 이 화면이 여는
 *    조회는 `businessDate = seoulToday()` 를 쓰므로 시드도 **서울 "오늘"** 로 심는다.
 */
export function seedCampaignOpportunity(storeId: string): void {
  const result = spawnSync(
    'uv',
    ['run', 'python', 'scripts/seed/live_e2e_seed_campaign_opportunity.py', storeId],
    { encoding: 'utf8', shell: process.platform === 'win32' },
  );
  if (result.error || result.status !== 0) {
    throw new Error(
      `캠페인 기회 시드 실패 (status=${result.status}): ${result.stderr ?? result.error?.message ?? ''}`,
    );
  }
}

/**
 * 이 매장을 지원사업 공고 하나와 매칭되게 만든다 (PLAN_54 C9 live E2E).
 *
 * 🔴 `grants_catalog` 는 사람이 만드는 화면이 없다 — 운영에서는 Cloud Run Job 이
 *    채우는 전역 카탈로그다. 로컬 `storeos_live` 는 그 Job 이 안 돌아 항상 비어
 *    있으므로, `07`/`09` 처럼 제품 API 로 선행 상태를 심을 수 없다. 매장의
 *    `biz_type`/`region` 등을 채우고 맞는 카탈로그 행을 직접 심는다
 *    (`scripts/seed/live_e2e_seed_grant.py` — `test_grant_dossier_completion.py` 의
 *    `grant_client` 픽스처와 같은, 이미 매칭이 증명된 값 조합).
 */
export function seedGrantMatch(storeId: string): void {
  const result = spawnSync(
    'uv',
    ['run', 'python', 'scripts/seed/live_e2e_seed_grant.py', storeId],
    { encoding: 'utf8', shell: process.platform === 'win32' },
  );
  if (result.error || result.status !== 0) {
    throw new Error(
      `지원사업 매칭 시드 실패 (status=${result.status}): ${result.stderr ?? result.error?.message ?? ''}`,
    );
  }
}

/**
 * 실 Postgres 를 직접 되읽는다.
 *
 * 🔒 **화면 문구와 컬럼은 다른 것이다.** 보드는 `STORE_ACTIVE` 일 때 "등록 완료" 를
 *    적지만, 그 조건이 컬럼과 어긋나는 것이 바로 우리가 잡으려는 결함이다. 그래서
 *    완주 판정은 화면이 아니라 여기서 나온 값으로 한다.
 */
export function probeDatabase(): LiveProbe {
  const result = spawnSync(
    process.platform === 'win32' ? 'uv.exe' : 'uv',
    ['run', 'python', 'scripts/e2e/live_e2e_probe.py', LIVE_STORE_PREFIX, LIVE_ADMIN_DSN],
    { encoding: 'utf8', shell: false, windowsHide: true },
  );
  if (result.error || result.status !== 0) {
    throw new Error(
      `DB 프로브 실패 (status=${result.status}): ${result.stderr ?? result.error?.message ?? ''}`,
    );
  }
  // 스크립트는 JSON 한 줄만 찍는다. 앞뒤에 다른 출력이 섞이면 여기서 터지는 편이,
  // 조용히 빈 객체로 떨어져 단언이 공허해지는 것보다 낫다.
  return JSON.parse(result.stdout.trim()) as LiveProbe;
}

/**
 * 시드가 만든 매장(`seed_local_dev.py` 의 `DEV_STORE_ID`).
 *
 * 🔴 **이름을 상수로 박지 않는다**(2026-08-22 실측). 데모 시드
 *    (`seed_franchise_demo.py`)가 같은 `storeos_dev` 에서 같은 id 를 다른 상호로
 *    덮어쓰자, `00-harness` 의 양성 대조가 *"fixture 가 켜졌다"* 가 아니라
 *    **"시드 이름이 바뀌었다"** 라는 이유로 빨개졌다 — 증상이 원인을 가리키지 않았다.
 *    대조 대상은 밖에서, 즉 **DB 에서** 읽는다.
 *
 * 🔴 **dev 행위자의 멤버십이 이 매장에 매여 있다** — 시드는 `store_id` 가 채워진 매장 범위
 *    행을 만든다. production 의 점주는 `store_id IS NULL` 행 하나만 갖지만, 로컬은 그렇지
 *    않아서 **멤버십 모양을 보는 경로**(관찰 기록 트리거)는 이 매장에서만 통과한다.
 *    이 스위트가 등록한 매장으로 시도하면 `42501` 이 난다(2026-08-22 실측).
 */
export function seedStore(): LiveStoreRow {
  const row = probeDatabase().seed_store;
  if (!row) throw new Error('시드 매장을 찾지 못했다 — `scripts/seed/seed_local_dev.py` 를 먼저 돌려라');
  return row;
}

/** 이 실행이 만든 매장 한 건을 이름으로 되읽는다. 없으면 `undefined`. */
export function probeStore(name: string): LiveStoreRow | undefined {
  return probeDatabase().stores.find((store) => store.name === name);
}

/**
 * 이 매장의 점검·업무 흔적. 아무것도 없으면 **빈 객체**다 — `undefined` 가 아니다.
 *
 * 🔒 판정은 화면이 아니라 여기서 나온 값으로 한다. 세션 화면이 "완료" 를 그려도
 *    `operation_session_items.status` 가 그대로면 그것이 잡으려는 결함이다.
 */
export function probeOperations(storeId: string): {
  sessions: Record<string, number>;
  items: Record<string, number>;
  tasks: Record<string, number>;
} {
  const operations = probeDatabase().operations;
  return {
    sessions: operations.sessions[storeId] ?? {},
    items: operations.items[storeId] ?? {},
    tasks: operations.tasks[storeId] ?? {},
  };
}
