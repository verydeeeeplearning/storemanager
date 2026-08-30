# Spec: labor-correction — F04 근태 예외 검토 · A2 정정 결정 (웹 UI)

> 상태: **계획서** (표면·E2E fixture 훅 동시 착지). PLAN_40C §4.11 "web Playwright correction review flow" 대표 항목.
> 계층 분담: correction append-only 체인·maker-checker·RLS·payroll close 불변식의 **정본은 pytest**
> (`test/integration/test_employee_operations_api_pg.py`·`test/e2e/test_plan40_local_feature_loops.py::test_f04`).
> 웹 E2E는 "점주가 화면에서 사실 서술·A2 결정 기록·fail-closed 게이트를 본다"는 표면 센서까지만 담당한다(SSOT §1).

## Flow
- id: `labor-correction` / 시작 경로: `/labor`
- 한 줄: 점주가 `/labor` 진입 → 근태 예외 inbox(정상 접힘) 확인 → 정정 요청 검토(원본 불변·직원 제안) → A2 결정 기록 → 미서명 상태의 급여 마감이 fail-closed로 표시됨을 확인.
- 렌더 경로: `web/app/[surface]/page.tsx` → `LiveFeatureSurface`(labor: `/api/labor/close`) + `LaborCorrectionSection`(`/api/attendance/exceptions` → `/api/attendance/corrections/{id}` → POST `{id}/decision`).

## 사전조건
- 인증: owner 세션 — `auth.setup.ts` storageState 재사용.
- seed: `seedTo('labor:correction-review')` — 서버측 fixture 훅(`web/lib/labor-e2e.ts`, SSOT §5)이
  지각 12분 예외 1건(+pending 정정)·기록 누락 1건·정상 20건 접힘·미서명 close를 반환한다.
  fixture는 서빙 전 실제 표면 파서를 통과시켜 shape drift를 차단한다.
- 훅은 인증(managerProxyContext)·본문 검증(featureMutation) 이후에만 단락 — E2E도 실가드 경로를 지난다.

## 단계 (사용자 관점)

### 시나리오 1 — 예외 inbox: 사실 서술 + 정상 접힘 (PLAN_40C §4.4)
1.1 `/labor` 진입 → `region "근태 예외 검토"`에 배지 "원본 기록 불변 · 정정은 체인 기록"이 보인다.
1.2 지각 후보 카드: "예정보다 12분 늦게 기록됐어요 · 확인이 필요해요" — 사실과 확인 요청 분리.
1.3 기록 누락 카드: 중립 문구 "출퇴근 기록이 없어요 · 사실 확인이 필요해요" (징계성 표현 없음).
1.4 "정상 기록 20건은 접었습니다" 1줄 — 정상 건이 개별 카드로 펼쳐지지 않는다.
1.5 음성 단언: "지각 확정"·"무단결근" 텍스트 0 (§4.1.1 ABSENT 의미 Gate).

### 시나리오 2 — 정정 검토 → A2 결정 기록 (§4.6, R4/A2)
2.1 지각 카드의 `button "정정 검토 (pending)"` 클릭 → `region "정정 요청 상세"`.
2.2 원본 기록 행: "원본 기록 (수정되지 않습니다)" + 상태 "원본 불변". 직원 제안 행: 제안 변경 + 사유.
2.3 상태 줄에 "A2 사람 검토"가 보인다.
2.4 사유 없이 "정정 승인 기록" 클릭 → "A2 결정에는 사유 기록이 필요합니다." (사유 필수).
2.5 사유 입력 후 "정정 승인 기록" 클릭 → "승인 결정이 기록됐습니다 · 정정 체인 이벤트 2건 · v2"
    — 원본 수정이 아니라 체인 이벤트 추가로 기록됨을 사용자가 본다.

### 시나리오 3 — 급여 마감 fail-closed 게이트 (§4.8 LAB-01 특별 gate)
3.1 메인 projection 상태 metric = `blocked_pending_independent_review`.
3.2 draft 카드 본문 = "독립 전문가 검수 전 금액 비공개" — 서명 전 금액 미노출.
3.3 guardrail에 `independent_lab01_ed25519_review_missing_or_invalid` blocker와
    "지급·신고·법률 확정은 수행하지 않습니다"가 보인다.
3.4 음성 단언(금지 표현, §4.1): "급여 확정"·"지급 완료"·"직원 과실 확정" 텍스트 0.

## 기대결과
- 예외만 보이고 정상은 1줄로 접힌다. 사실 서술과 확인 요청이 분리된다.
- A2 결정은 사유와 함께 체인 이벤트로 기록되며 원본 기록 불변이 화면에 명시된다.
- 독립 전문가 서명 전 급여 draft는 금액 비공개 + blocker 표시(fail-closed)이며 지급·확정 표현이 없다.

## 성공/실패 기준
- 실패(MUST 위반): 정상 건이 개별 카드로 펼쳐짐 / 징계성 단정 표현 노출 / 서명 전 금액 노출 /
  금지 표현 렌더 — 전부 앱 버그로 취급하고 테스트로 가리지 않는다.

## selector 메모
- 섹션: `getByRole('region', { name: '근태 예외 검토' })` / `getByRole('region', { name: '정정 요청 상세' })`.
- 🔴 **행(표)**: 섹션 내 `rows(section)` (= `tbody tr`, `e2e/fixtures/table.ts`).
  카드는 **PLAN_55 Phase C3 에서 표로 바뀌었다** — 열은 `근무일`·`직원`·`예외`·`급여 영향`·`정정`.
  급여 영향은 배지(`있음 · 사람 검토(A2)` / `없음`)이고, 예전의 한 문장
  (`급여 반영 가능성 · 사람 검토(A2) 대상`)은 **열 머리와 배지로 나뉘었다**.
- 액션: `getByRole('button', { name: /정정 검토/ })`,
  `getByRole('button', { name: '정정 승인 기록' })`; 사유: `getByLabel(/결정 사유/)`.
- 에러/결과: `role="alert"`(toast) / `role="status"`(결정 기록 문구).

## mock 필요 의존성
- F04 upstream 3종(exceptions·correction·decision·labor/close) — `web/lib/labor-e2e.ts`
  `labor:correction-review` 갈래(서버측, prod 비활성). 그 외 외부 의존성 없음.
