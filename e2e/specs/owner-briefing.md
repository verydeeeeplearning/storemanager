# Spec: owner-briefing — 점주/본사 Manager Briefing 보드 (웹 UI)

> 상태: **계획서** (표면 구현됨 · E2E 배선 갭 있음 — 하단 "구현 필요 사항"). selector는 2026-07-17 라이브 dev 서버(`pnpm dev` + briefing upstream stub)에서 실렌더 HTML로 검증했다.
> 정렬: **PLAN_40C §F01-P1** (기존 run/approval/outbox read-only projection). 이 spec은 PLAN_40 WP3 대표 RED `e2e/tests/owner-briefing.spec.ts`의 계획서다.
> 계층 분담: dedupe·folding **projection 불변식의 정본은 pytest** `test/integration/test_briefing_projection_pg.py`(F01-P1 RED 짝). 웹 E2E는 "사용자가 화면에서 카드 1개/summary 1줄을 본다"는 표면 센서까지만 담당한다(SSOT §1).

## Flow
- id: `owner-briefing` / 시작 경로: `/owner` (동일 표면 `/hq`)
- 한 줄: 점주가 `/owner` 진입 → 결정 필요/진행 중 카드와 정상 운영 1줄 요약 확인 → 승인 카드에서 `/notifications/approvals`로 이동.
- 렌더 경로: `web/app/[surface]/page.tsx` → 서버측 `loadManagerBriefing()`(`web/lib/manager-server.ts`, upstream `GET /v1/manager/briefings/today`) → `web/components/ManagerBriefingSurface.tsx`. briefing이 null이면 정직한 비가용 상태만 렌더.

## 사전조건
- 인증: owner 세션 — `auth.setup.ts`(api-token recipe, `/api/test/session` 기본 role=owner) storageState 재사용.
- seed: `seedTo(branch)`로 시나리오별 briefing fixture 갈래를 선택한다(branch명은 아래 시나리오에 명시). ⚠️ 현재 seed→briefing 배선이 없다 — "구현 필요 사항" 1·2 선행 필요.
- 서버 env: `E2E_MOCK=1` + briefing upstream mock 훅(구현 필요 사항 2). `STOREOS_API_URL` 실백엔드는 웹 E2E에서 요구하지 않는다.

## 단계 (사용자 관점)

### 시나리오 1 — pending approval 1건 = briefing 카드 1개 (수용 기준 1)
- seed: `seedTo('briefing:approval-pending')` — 승인 대기 1건(decision) + 진행 중 1건(in-progress).
1.1 `/owner` 진입 → 보드 `region "오늘 확인할 운영"`이 보이고, 헤더에 신선도 라벨("최신 자료")과 기준 시각이 표시된다.
1.2 `region "내 결정이 필요한 일"` 안에 카드(`article`)가 **정확히 1개**다. 카드에는 제목(케이스 링크), 한 줄 영향, agent 작업 요약, 근거 N건이 보인다.
1.3 카드 제목 텍스트는 보드 전체에서 **1회만** 나타난다(중복 카드 없음).
1.4 카드 우측 상태에 실행 상태(예: `NOT_EXECUTED`)와 "근거: …"(status_basis)가 보이고, `link "승인 검토"`(next_user_action.label)가 있다.
1.5 "승인 검토" 링크 클릭 → `/notifications/approvals`로 이동한다(승인 실행 자체는 owner-approval-shell flow 담당 — 여기서는 이동까지만).
1.6 헤더 카운트(`결정`/`진행 중`/`매장 범위`)가 seed 건수와 일치한다(결정=1).

### 시나리오 2 — run+outbox technical event는 중복 카드를 만들지 않는다 (수용 기준 2)
- seed: `seedTo('briefing:run-outbox-same-case')` — 같은 case_id 사안 1건에 run event + outbox event가 모두 달린 fixture(근거 ≥2건).
2.1 `/owner` 진입 → 해당 사안 제목의 카드가 보드 전체(결정+진행 중)에서 **정확히 1개**다.
2.2 카드의 "근거 N건"에 두 event가 합산 반영된다(N≥2) — event가 각각 카드로 분리되지 않는다.
2.3 technical event 식별자(`run:`·`outbox:` prefix 텍스트)가 카드 제목으로 노출되지 않는다.

### 시나리오 3 — 정상 20건은 알림 20개가 아니라 summary 1줄 (수용 기준 3)
- seed: `seedTo('briefing:normal-folded')` — 정상(normal) 지표 20건 + 결정 0건 + 진행 중 0건.
3.1 `/owner` 진입 → "내 결정이 필요한 일"에 "지금 결정할 일은 없습니다.", "Agent가 진행 중인 일"에 "현재 진행 중인 예외 업무가 없습니다."가 표시된다.
3.2 footer 요약 1줄: "정상 운영은 한 줄로 접었습니다." + "매장 N곳 · 관측 지표 20개".
3.3 보드 전체 카드(`article`) 수 = **0** — 정상 20건이 카드 20개로 펼쳐지지 않는다.

### 시나리오 4 — 없는 capability는 없다고 표시 (수용 기준 4, 음성 단언)
- seed 없음(briefing upstream 미구성 상태) 또는 `seedTo('briefing:unavailable')`.
4.1 `/owner` 진입 → `role="status"` 비가용 섹션: 제목 "실시간 운영 브리핑 연결을 기다리고 있어요"와 "정적 예시 수치를 운영 사실처럼 표시하지 않습니다." 문구.
4.2 보드(`region "오늘 확인할 운영"`)와 카드(`article`)가 **렌더되지 않는다** — 정적 예시 지표(구 프로토타입 "핵심 지표" 카드 등)가 운영 사실처럼 섞여 나오면 실패.

### 시나리오 5 — `/hq` 동일 표면 smoke
- seed: `seedTo('briefing:approval-pending')` 재사용.
5.1 `/hq` 진입 → hero 제목 "본사 운영 대시보드"와 `region "오늘 확인할 운영"`이 보이고, 시나리오 1과 같은 결정 카드 1개가 렌더된다(컴포넌트 공유 — 세부 단언은 반복하지 않는다, 과적합 방지).

## 기대결과
- 승인 대기 1건 = 화면 카드 1개. 같은 사안의 run/outbox event는 카드로 분리되지 않고 근거 건수로 합산된다.
- 정상 20건은 카드 0개 + footer 1줄 요약으로 접힌다.
- briefing이 없으면(연결 미구성/실패) 비가용 상태를 정직하게 표시하고, 실제 없는 capability item·정적 예시 수치를 운영 사실처럼 렌더하지 않는다.
- 카드의 케이스 링크는 `/cases/{case_id}`, 승인 액션 링크는 `/notifications/approvals`로 향한다.

## 성공/실패 기준
- 성공: 시나리오 1~5 전부 green — 카드 1개·중복 0·summary 1줄·비가용 정직 표시·hq 렌더.
- 실패(MUST 위반):
  - 같은 사안이 카드 2개 이상으로 보이면 → 실패 유지(projection 또는 표면 버그 — 테스트로 가리지 않는다).
  - 정상 건이 개별 카드/알림으로 펼쳐지면 → 실패 유지.
  - briefing 비가용인데 fixture/정적 수치가 운영 사실처럼 표시되면 → 실패 유지(PLAN_40C "실제 없는 capability item은 fixture로 섞지 않음").

## selector 메모 (라이브 검증됨 — data-testid 없음, semantic locator로 충분)
- 보드: `getByRole('region', { name: '오늘 확인할 운영' })` (`section[aria-labelledby="briefing-title"]`).
- 섹션: `getByRole('region', { name: '내 결정이 필요한 일' })` / `getByRole('region', { name: 'Agent가 진행 중인 일' })`.
- 🔴 **행(표)**: 섹션 내 `rows(section)` (= `tbody tr`, `e2e/fixtures/table.ts`);
  제목은 행 안의 `getByRole('link')`(→ `/cases/{case_id}`).
  - 카드(`getByRole('article')` · `article.briefing-row`)는 **PLAN_55 Phase C1 에서 표로 바뀌었다**.
    `getByRole('row')` 로 바꾸면 `<thead>` 머리 행까지 세어 개수가 하나씩 는다 — `rows()` 를 쓴다.
  - 매장·기능·근거는 각각 **자기 열**이다: `getByRole('cell', { name, exact: true })`.
    `근거 3건` 처럼 문장에 이어 붙은 형태는 더 이상 없다(머리 `근거` + 칸 `3건`).
  - 결정/이동 링크는 `actionCell(row).getByRole('link')` — `.briefing-state` 는 사라졌다.
- 승인 액션: `getByRole('link', { name: '승인 검토' })` — 텍스트는 fixture의 `next_user_action.label`을 따르므로 seed fixture에 고정할 것.
- 요약: `getByText('정상 운영은 한 줄로 접었습니다.')`, `getByText(/매장 \d+곳 · 관측 지표 \d+개/)`.
- 비가용: `getByRole('status').filter({ hasText: '실시간 운영 브리핑 연결을 기다리고 있어요' })` — 연결 경고 배지(`연결 경고 N건`)도 `role="status"`라 이름/텍스트로 반드시 한정한다.
- 카운트: 🔴 `dl.briefing-counts` → **`.stats .stat`** (PLAN_55 Phase 3 에서 `StatGrid` 프리미티브로 이사).
  라벨도 바뀌었다 — `결정`/`진행 중`/`매장 범위` → **`지금 볼 일`/`자동 처리 중`/`관리 매장`**.

## mock 필요 의존성
- **manager briefing upstream** (`GET {STOREOS_API_URL}/v1/manager/briefings/today`, server-side fetch — 브라우저 route 인터셉트 불가): SSOT §5 서버측 mock 정책대로 `E2E_MOCK=1`일 때 branch cookie(`storeos_e2e_branch`) 기반 고정 briefing fixture를 반환하는 훅 필요. fixture는 `isManagerBriefing` 타입가드(`web/lib/manager-types.ts`)를 통과해야 렌더된다(feature_id `F01~F10` 정규식, data_source_mode enum 등).
- 그 외 외부 의존성 없음(read-only 표면).

## 구현 필요 사항 (라이브 탐색에서 확인한 갭 — 테스트로 가리지 않는다)
1. **E2E 세션에 accessToken 없음**: `/api/test/session`이 만드는 `storeos_e2e_session` identity는 `{actorId, tenantId, role}`뿐이라 `loadManagerBriefing()`의 `identity?.accessToken` 가드에서 항상 null → E2E에서 briefing-board 상태 도달 불가(비가용 상태만 렌더됨을 라이브로 확인). `E2E_MOCK=1`일 때 테스트 세션에 test accessToken을 포함해야 한다.
2. **briefing upstream mock 훅 없음**: `/api/test/seed`는 branch cookie만 설정하고 manager briefing 경로(`manager-server.ts`/`manager-bff.ts`)는 이를 소비하지 않는다. 위 "mock 필요 의존성"의 서버측 훅 + 시나리오별 branch fixture(`briefing:approval-pending`·`briefing:run-outbox-same-case`·`briefing:normal-folded`·`briefing:unavailable`) 신설 필요. (검증 방법: 본 계획서 작성 시 stub upstream + accessToken 포함 쿠키로 populated 렌더를 실확인했다.)
3. **기존 spec 충돌**: `/owner`·`/hq`가 `ManagerBriefingSurface`로 전환되며 구 `SurfaceClient` 마크업 기준 단언이 깨진다 — `owner-approval.spec.ts`의 `/owner` "핵심 지표"·"운영 실시간 현황" region 단언, `phase2-surfaces.spec.ts`의 `/owner`·`/hq` "읽기 전용 Run inspector" 단언. F01-P1 착지 시 함께 갱신해야 한다.
4. **SSOT 갱신**: `e2e/SSOT.md` §1 flow 표에 `owner-briefing | /owner` 행 추가(spec 착지 PR에서).
- data-testid 추가는 불필요 — 위 semantic locator로 전 시나리오 커버 가능.
