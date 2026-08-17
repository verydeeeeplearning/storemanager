# SPEC — 화면 배선 명세 (데모 → 실구현)

**Status**: Active · **작성** 2026-08-17 · **소유** PLAN_49

> **이 문서가 답하는 질문은 하나다: "이 화면을 붙이려면 무엇에 배선해야 하는가?"**
>
> Gabriel 이 기획한 스토리보드(65화면)와 우리가 만든 백엔드(188 endpoint) 사이에는
> 대응표가 없었다. 그래서 화면을 하나 붙일 때마다 엔드포인트·파라미터명·역할 게이트를
> **매번 다시 캐냈고, 매번 틀렸다.**

## 0. 왜 이 문서가 생겼나 — 실제로 낸 오류 3건

| 화면 | 무엇을 틀렸나 | 증상 |
|---|---|---|
| 설정 > 동의 (E5c) | 백엔드 `revoke_consent` 는 `subject_id == actor_id` 를 요구하는데 **모든 동의에 철회 버튼**을 달았다 | 누를 때마다 403. **100% 실패하는 버튼** |
| 기능 5+ 상세 (E4a~E4e) | 백엔드가 `store_id` 와 `storeId` 를 **섞어 쓴다**. 화면마다 손으로 적었다 | 한 곳은 반드시 422 → 화면엔 "불러오지 못함"으로만 보인다 |
| 직원 출퇴근 (F1) | `/v1/attendance/sessions` 로 배선하려 했다. 그건 **점주 경로**(`_WRITE_ROLES`)이고 직원용은 `clock-in`(`_CLOCK_ROLES={staff}`)이다 | 배선했다면 100% 403 |

셋 다 **렌더 성공·타입 통과·유닛 통과**다. 화면과 백엔드 사이에는 타입도 스키마도 없어서
어긋남이 런타임 클릭에서만 드러난다. 그리고 실패한 버튼을 본 사용자는 시스템이 아니라
**자기를 의심한다.**

→ 그래서 이 문서는 **화면별로 배선 대상을 미리 확정**한다. 근거는 문서가 아니라 **코드**다
(`app.openapi()` · `required_plan40_flag` · 핸들러의 `_require_role`).

---

## 1. 정본 위계

```
prototypes/스토리보드/README.md   ← 화면 인벤토리 (ID·이름·역할·폼팩터)
  > docs/application/30_온보딩_인증/31   ← [D10] 이후 현행 온보딩 (스토리보드보다 최신)
  > docs/application/40_기능_화면/41·42  ← 기능↔화면 매핑 · IA 트리
  > 이 문서                              ← 화면 ↔ 백엔드 배선
  > docs/plans/PLAN_49                   ← 실행 순서·진척
```

⚠️ **스토리보드(2026-08-14)는 D10 결정(08-16)보다 오래됐다.** 그대로 구현하면 폐기한
인증 흐름이 되살아난다. 충돌하면 `31` 이 이긴다.

---

## 2. 화면 수 도출 — 65 → 48

이 숫자는 두 번 틀리게 보고됐다("23장"=점주 웹만 셈, "67장"=근거 없음). 도출을 남긴다.

| 단계 | 수 | 근거 |
|---|---|---|
| 스토리보드 v2.1 전체 | **65** | `prototypes/스토리보드/README.md` §화면 인벤토리 |
| − `A0` 전체 플로우맵 | 64 | 스토리보드 전용, 제품 화면 아님 |
| − D10 소멸 16장 | **48** | 아래 표 |

### D10(2026-08-16)이 지운 16장

| 화면 | 근거 (`31` §2) |
|---|---|
| `C1`·`C1a` PASS 본인인증·실패 | *"사람 식별 = **OAuth 로그인만**"* |
| `C2`·`C2a` 사업체 인증·불일치 | *"사업체 인증 = **없음.** 매장 정보는 자기신고"* |
| `C5`·`C5a` 등록증 OCR·반려 | 위와 동일(경로 B 소멸) |
| `C4` 타 명의 업장 동의 요청 | *"권한은 **내부 위임**으로만 넘긴다"* |
| `D1`~`D5a` 명의자 동의 웹 **9장 전부** | `31` §2.3 *"명의자 동의 플로우 **전체가 사라졌다**"* |

🔒 **이 16장을 다시 그리지 않는다.** 스토리보드에는 아직 남아 있으므로, 화면을 고를 때
스토리보드만 보면 되살아난다.

### D10 이후 추가된 화면 (스토리보드에 없음)

| 화면 | 라우트 | 근거 |
|---|---|---|
| 결제 등록 | `/settings/billing` · `/onboarding` 패널 | D10 이 인증 대신 **결제**를 Phase 2 게이트로 세웠다 |
| 승인 검토함 | `/notifications/approvals` | 구 셸 `/approvals` 의 새 셸 이관 (PLAN_49 M4) |

---

## 3. 화면 인벤토리 48장 — 배선 전수표

**상태 범례**: ✅ 구현 · 🟡 부분(다른 화면 안에 압축) · ⬜ 미구현
**착수 범례**: 🟢 착수가능(백엔드 있음) · 🟠 백엔드 대기 · 🟣 정책 대기

### B그룹 — 진입·가입 (6)

| ID | 화면 | 웹 라우트 | 상태 | 백엔드 | 플래그 | 비고 |
|---|---|---|---|---|---|---|
| B0 | 앱 진입·상태 분기 | `/` | ✅ | `/v1/onboarding/status` | — | `lib/entry-routing.ts` · 아래 §6 |
| B1 | OAuth 로그인 | `/login` | ✅ | Supabase Auth | — | |
| B1a | 약관·개인정보 수집 동의 | `(신설)` | ⬜ 🟢 | `POST /v1/control/consents` | — | **법적 필수.** OAuth 직후 동의 없이 계정이 생긴다 |
| B2 | 기능 소개·테크트리 | `/onboarding/intro` | ✅ | — | — | `41` §6 안내 문안 3종 부착 |
| B3 | Lite 홈 (체험 중) | `/today` (TRIAL) | ✅ | `/v1/onboarding/status` | — | `GraceBanner` |
| B4 | D-day 도달 | `/onboarding/dday` | ✅ | `/v1/onboarding/status` | — | |

### C그룹 — 온보딩 (9)

| ID | 화면 | 웹 라우트 | 상태 | 백엔드 | 플래그 | 비고 |
|---|---|---|---|---|---|---|
| C3 | 워크스페이스 설정 | `(신설)` | ⬜ 🟢 | `POST /v1/onboarding/workspaces/provisional` | — | BFF 라우트 이미 존재 |
| C6 | Store List 제안·확인 | `/onboarding` 내부 | 🟡 🟢 | `POST /v1/onboarding/stores/{id}/map-confirm` | — | `StoreRegistrationBoard` |
| C6a | 지도 매칭 수동 검토 | `(신설)` | ⬜ 🟣 | — | — | `31` §6 `[rev3 미표기 · 구현 판단 필요]` · 삭제 확정은 **[R9]** |
| C6b | 지도 오버레이 직접 검색 | `/onboarding` 내부 | 🟡 🟢 | `POST /v1/onboarding/stores/{id}/map-search` | — | rev3 `정보수정 요청` 단일 경로 |
| C7 | 등록 진행 보드 | `/onboarding` | ✅ | `GET /v1/onboarding/stores` | — | |
| C7a | 업장 Item 상세·이력 | `(신설)` | ⬜ 🟢 | `GET /v1/onboarding/stores` (항목별) | — | 보드 카드가 **클릭해도 갈 곳이 없다** |
| C7b | 관리주체 변경 (rev3 개정) | `(신설)` | ⬜ 🟣 | — | — | **[R6]** 무통지 이관 방지 통지·이의제기가 미설계 |
| C8 | 등록 완료 | `/onboarding` 내부 | 🟡 | `POST /v1/onboarding/stores/{id}/commit` | — | |
| C8a | 체험 데이터 복원 제안 | `(신설)` | ⬜ 🟠 | **없음** | — | `71` P3 확정 전 자동 삭제·이전 금지 |

### D그룹 — 명의자 동의 웹 (0)

**전부 소멸 [D10].** `31` §2.3.

### E그룹 — 점주(ADMIN) (21) — **19/21 완료**

| ID | 화면 | 웹 라우트 | 상태 | 백엔드 | 플래그 |
|---|---|---|---|---|---|
| E0 | 매장 스위처 | `(신설)` | ⬜ 🟢 | `GET /v1/stores` | — |
| E1 | 오늘 — F01 브리핑 | `/today` | ✅ | `/v1/manager/briefings/today` | `MANAGER_BRIEFING_READ` |
| E1a | 알림함 (4분류) | `/notifications` | ✅ | 브리핑과 **같은 원천** | `MANAGER_BRIEFING_READ` |
| E2 | 결정 카드 상세 (8요소) | `/cases/[caseId]` | ✅ | `/v1/manager/cases/{id}` | `MANAGER_CASES_READ` |
| E3 | 운영 — F02·F03·F04 | `/ops` | ✅ | `/v1/operations/daily-status` | `F02_OPERATION_SESSIONS` |
| E3a | 근무표 확정 (F03) | `/ops/schedule` | ✅ | `/v1/schedules` | `F03_SCHEDULE_CYCLES` |
| E3b | 근태 정정·이의 승인 (F04) | `/ops/attendance` | ✅ | `/v1/attendance/exceptions` | `F04_ATTENDANCE_CORRECTIONS` |
| E3c | 체크리스트 판정 현황 (F02) | `/ops/checklist-status` | ✅ | `/v1/operations/sessions/{id}` | `F02_OPERATION_SESSIONS` |
| E4 | 매장 — 기능 5+ 게이트 | `/store` | ✅ | `/v1/me/entitlements` | — |
| E4a | 마진 (F05) | `/store/margin` | ✅ | `/v1/finance/margins` | `F05_MARGIN_GUARD` |
| E4b | 재고·발주 (F07) | `/store/inventory` | ✅ | `/v1/inventory/status` | `F07_ORDER_PROPOSALS` |
| E4c | 지원사업 (F06) | `/store/grants` | ✅ | `/v1/grants/matches` | `F06_DOSSIER_ROOM` |
| E4d | 고객 문의 (F08) | `/store/inquiries` | ✅ | `/v1/customer-cases` | `F08_CUSTOMER_CASES` |
| E4e | 캠페인 (F10) | `/store/campaigns` | ✅ | `/v1/growth/campaign-opportunities` | `F10_CAMPAIGN_OPPORTUNITIES` |
| E5 | 설정 | `/settings` | ✅ | — | — |
| E5a | 업장 관리 | `/settings/stores` | ✅ | `GET /v1/stores` | — |
| E5b | 구성원·초대 | `/settings/members` | ✅ | `GET /v1/control/memberships` | — |
| E5c | 동의·Grant 관리 | `/settings/consents` | ✅ | `/v1/control/consents` | — |
| E5d | 정책·위임 | `/settings/policy` | ✅ | `/v1/manager/policies` | `DELEGATION_POLICY_EDIT` |
| E5e | 알림 설정 | `(신설)` | ⬜ 🟠 | **없음** | — |
| E5f | 계정·역할 전환 | `(신설)` | ⬜ 🟢 | `GET /v1/control/memberships` | — |

> 🔒 **`/store/incidents`(사고 — 점주)는 스토리보드에 독립 ID 가 없다.** F09 는 직원
> 접수(`F4`)와 점주 결정 카드(`E2`)로만 그려져 있었는데, 실제로는 점주 전용 사고 표면이
> 필요해 구현했다. 다음 스토리보드 개정에서 ID 를 받아야 한다.

### F그룹 — 직원(OPERATOR) (9) — **2/9. 여기가 병목**

| ID | 화면 | 웹 라우트 | 상태 | 백엔드 | 역할 게이트 |
|---|---|---|---|---|---|
| F0 | 직원 초대 수락·합류 | `(신설)` | ⬜ 🟠🟣 | **없음** | — |
| F1 | 직원 홈·출퇴근 | `/work` | ✅ | `POST /v1/attendance/clock-in`·`clock-out` · `GET /v1/attendance/today` | 🔒 `_CLOCK_ROLES={staff}` |
| F1a | 동기화 상태·실패 항목 | — | ⬜ | — | ⚠️ **존폐 재검토** — 웹 전환으로 오프라인 큐를 포기했다 |
| F2 | 체크리스트 (F02) | `/work` 내부 | ✅ | `GET /v1/operations/daily-status` | `_READ_ROLES` |
| F3 | 근무표·공석 (F03) | `(신설)` | ⬜ 🟢 | `GET /v1/schedules` · `PUT /v1/schedules/cycles/{id}/availability/me` | staff 포함 |
| F3a | 더보기 | `(신설)` | ⬜ 🟢 | — | nav 전용 |
| F3b | 근태 이력·정정 신청 | `(신설)` | ⬜ 🟢 | `GET /v1/attendance` · `POST /v1/attendance/corrections` | staff 신청 가능 |
| F3c | 내 계정·소속 | `(신설)` | ⬜ 🟢 | `GET /v1/control/memberships` | — |
| F4 | 사고 접수 (F09) | `(신설)` | ⬜ 🟢 | `POST /v1/incidents` | `F09_INCIDENTS` |

🔒 **`F0` 는 백엔드가 없다.** 초대 토큰 발급·수락 엔드포인트가 0건이고(`/v1/onboarding/staff-phone`
은 전화 등록이지 초대가 아니다), 게다가 **[R3]** 거부 시 상태 전이가 미설계다
(`41` §7: *"거부 액션은 비활성 처리를 권장"*). 백엔드와 정책 **둘 다** 대기다.

### G그룹 — 공통·시스템 (3)

| ID | 화면 | 웹 라우트 | 상태 | 백엔드 | 비고 |
|---|---|---|---|---|---|
| G1 | 권한 회수·기능 잠금 | 전역 배너 | 🟡 🟢 | `GET /v1/me/entitlements` | `GraceBanner` 는 유예만 다룬다. `GRANT_REVOKED` 표면 없음 |
| G2 | 오류·예외 (403·오프라인·서버) | `(신설)` | ⬜ 🟢 | — | 전역 오류 바운더리. **403 `FEATURE_LOCKED` 는 설계상 반드시 발생한다** |
| G3 | 고객지원·문의 | `(신설)` | ⬜ 🟠 | **없음** | `CONFLICT_HOLD`·매칭 실패 사용자의 **유일한 출구** |

---

## 4. 요약 — 무엇이 남았나

| 그룹 | 현행 | ✅ | 🟡 | ⬜ |
|---|---|---|---|---|
| B 진입·가입 | 6 | 5 | 0 | 1 |
| C 온보딩 | 9 | 1 | 3 | 5 |
| E 점주 | 21 | 18 | 0 | 3 |
| F 직원 | 9 | 2 | 0 | 7 |
| G 공통 | 3 | 0 | 1 | 2 |
| **합계** | **48** | **26** | **4** | **18** |

*(2026-08-17 `B0` 완료 반영. ⚠️ 첫 판에 E그룹을 19✅/2⬜ 로 잘못 셌다 — `E0`·`E5e`·`E5f`
셋이 미구현이므로 18✅/3⬜ 다. 합계를 인용할 때는 그룹별 합을 다시 검산한다.)*

**착수 가능성별 미구현 18장**

| 구분 | 수 | 화면 |
|---|---|---|
| 🟢 **지금 착수 가능** (백엔드 있음) | 11 | `B1a` `C3` `C7a` `E0` `E5f` `F3` `F3a` `F3b` `F3c` `F4` `G2` |
| 🟠 **백엔드 대기** | 3 | `C8a` `E5e` `G3` |
| 🟣 **정책 대기** | 3 | `C6a`[R9] `C7b`[R6] `F1a`(존폐 재검토) |
| 🟠🟣 **둘 다 대기** | 1 | `F0` 직원 초대 수락 |

> 🔒 **11 vs 7 이 이 문서의 요점이다.** "18장 남았다"만으로는 무엇을 오늘 할 수 있는지
> 알 수 없고, 백엔드 없는 화면을 먼저 잡으면 막힌다.

---

## 5. 배선 규약 — 화면 하나를 붙이는 표준 절차

한 화면을 붙일 때 **이 순서를 지킨다.** 순서를 건너뛰어 위 §0 의 오류 3건이 났다.

1. **엔드포인트를 정본에서 확인한다** — `app.openapi()`. ⚠️ 출력을 `tail`/`head` 로
   **자르지 않는다** — 잘라 보고 `clock-in` 이 없다고 판단한 적이 있다.
2. **핸들러의 인가 코드를 직접 읽는다** — `_require_role(...)` · `if row["x"] != identity.y`.
   그 줄이 곧 UI 조건이다. **설계서에는 없다.**
3. **파라미터 이름을 확인한다** — 아래 §5.1.
4. **플래그를 확인한다** — `required_plan40_flag(method, path)`. 꺼져 있으면 503이고
   그것은 **일시 장애가 아니라 영구 차단**이다(`retryable:false`).
5. **BFF 라우트를 만든다** — `proxyManagerGet` / `proxyFeaturePost`. 새 뮤테이션은
   `FeatureMutationKind` 에 등록하고 **허용 필드만** 재구성해 전달한다.
6. **순수 판정 로직을 분리해 유닛으로 고정하고**, 화면은 E2E 로 고정한다
   (vitest 가 `environment: 'node'` 라 컴포넌트 렌더 테스트가 없다).

### 5.1 파라미터 이름 — 백엔드가 섞어 쓴다

정본은 `web/lib/feature-screens.ts` 의 `storeParam` 필드다(레지스트리에서 확인).

| 형태 | 엔드포인트 |
|---|---|
| **`store_id`** (snake) | `/v1/operations/daily-status` · `/v1/finance/margins` · `/v1/grants/matches` · `/v1/inventory/status` · `/v1/growth/campaign-opportunities` · `/v1/attendance/exceptions` |
| **`storeId`** (camel) | `/v1/attendance/today` · `/v1/customer-cases` · `/v1/incidents` |

헬퍼: `storeDateQuery`(snake+date) · `clockTodayQuery`(camel) · `attendanceExceptionQuery`

🔒 틀리면 **422** 인데 화면에는 *"불러오지 못했습니다"* 로만 보인다 — 원인이 가려진다.
`test/harness/test_feature_screen_param_parity.py` 가 레지스트리와 OpenAPI 를 대조한다.

### 5.2 라우트 이름 — 구 표면 키와 겹치면 안 된다

구 셸 `app/[surface]` 의 표면 키(`staff` `approvals` `owner` `store-onboarding` …)와
**같은 이름의 정적 라우트를 만들면 구 표면이 도달 불가**가 된다. 삭제가 아니라 **가림**이라
build·tsc·유닛이 전부 통과한다. `web/lib/surfaces.test.ts` 섀도잉 센서가 막는다.

→ 그래서 직원 홈은 `/staff` 가 아니라 **`/work`**, 승인함은 `/approvals` 가 아니라
**`/notifications/approvals`** 다.

### 5.3 3상태 로드 — "없음"과 "못 읽음"을 같게 그리지 않는다

| 상태 | 뜻 | 문구 규칙 |
|---|---|---|
| `ok` | 자료가 있다 | 정상 렌더 |
| `gated` | 플래그·게이트로 **영구 차단** | 재시도를 권하지 않는다. **해제 조건**을 말한다 |
| `unavailable` | 일시 장애 | 재시도를 권한다. 숫자를 채우지 않는다 |

그리고 화면 안에서 한 겹 더: **`empty`(자료 없음) ≠ `insufficient`(입력 필요) ≠ 실패.**
셋을 같은 회색 화면으로 그리면 사용자가 채워야 할 것을 기다린다.

🔒 **가장 비싼 사례**: 직원 출퇴근에서 *"불러오지 못함"* 을 *"미출근"* 으로 그리면 이미
출근한 직원이 출근을 한 번 더 찍는다. 근태는 정정 요청·승인으로만 되돌린다.

### 5.4 E2E fixture 는 갈래 쿠키를 함께 본다

`E2E_MOCK=1` 만으로 fixture 를 내보내면 **실 백엔드를 붙여도 하드코딩 데이터가 이긴다.**
라우트 핸들러는 `shouldServeFixture(await e2eBranch())` 를 쓴다 —
`web/lib/e2e-mock.test.mjs` 가 강제한다(⚠️ `node --test` 전용 `.mjs` 라 vitest 가 안 집는다).

### 5.5 스타일

- 클래스는 `globals.css` 에 **실재**해야 한다 — `lib/style-classes.test.ts`.
- `var(--x)` 도 마찬가지다. 미정의 변수는 오류가 아니라 **빈 값**이다.
- ⚠️ 구 셸 클래스를 새 셸에 그대로 쓰지 않는다. `.guardrail`·`.toast` 는 어두운
  `.action-panel` 전용 색이라 흰 배경에서 **읽히지 않는다**(센서는 통과한다).

---

## 6. `B0` 진입 분기 ✅ *(2026-08-17 구현)*

**무엇이 있었나**: `/work` 로 가는 링크가 앱 코드에 **0건**이었고(`.next/` 산출물에만
있었다) `app/page.tsx` 는 역할과 무관하게 `/today`(점주 셸)로 보냈다. 즉 **직원이
로그인하면 점주 홈에 떨어지고, URL 을 아는 사람만 자기 화면에 갈 수 있었다** — 만들어
놓고 닿지 못하는 상태였다. 그 상태로도 build·tsc·유닛·E2E 가 전부 통과한다(E2E 는 화면에
**직접 진입**하므로 루트를 아예 지나지 않는다).

**분기표** (`lib/entry-routing.ts` · 유닛 8건)

| 조건 | 목적지 |
|---|---|
| 세션 없음 / 역할 모름 | `/login` |
| `role === 'staff'` | `/work` |
| 점주 계열 + 상태 **모름** | `/today` |
| 점주 계열 + `PAYMENT_REQUIRED` | `/onboarding/dday` |
| 점주 계열 + `WORKSPACE_TRIAL` & 매장 0 | `/onboarding/intro` |
| 그 외 점주 계열 | `/today` |

🔒 **직원 분기가 온보딩 분기보다 먼저다.** 온보딩(매장 등록·결제)은 점주의 여정이라,
직원을 그 흐름에 태우면 자기 권한으로 할 수 없는 일을 요구받는다.

🔒 **`status === null` 을 "신규"로 읽지 않는다.** `loadOnboardingStatus()` 는 신규와
"못 읽음"을 **둘 다 `null`** 로 준다. null 을 신규로 읽으면 API 가 한 번 삐끗할 때
기존 점주가 기능 소개 화면으로 떨어진다. 역할 홈은 안전하다 — 그 화면들이 스스로 3상태로
로드하고 실제 게이트는 서버가 재평가한다(`21` §3.1 이중 방어).

🔒 **모르는 역할은 `/login`** 이다. 점주로 접으면 권한 없는 사용자에게 점주 셸이 열린다.

⚠️ **센서를 다시 세웠다.** 기존 검사는 `app/page.tsx` 의 `redirect('...')` **리터럴**을
정규식으로 읽었는데, 분기를 모듈로 떼자 아무것도 못 찾아 실패했다. 실패한 건 다행이다 —
조용히 통과했다면 루트 목적지가 무검증으로 남았다. 지금은 **분기 함수를 직접 호출해**
목적지가 실재하는 화면인지, 역할·상태에 따라 실제로 갈리는지를 본다.

---

## 7. 이 문서를 갱신하는 규칙

- 화면을 구현하면 §3 표의 **상태만** 바꾼다. 인벤토리 행을 지우지 않는다.
- 새 화면이 필요하면 **스토리보드에 ID 를 먼저 받는다**(`/store/incidents` 가 그걸
  안 해서 지금 ID 가 없다).
- 백엔드 엔드포인트가 바뀌면 §3 의 해당 행과 §5.1 표를 같은 PR 에서 고친다.
- ⚠️ **스토리보드를 근거로 인용할 때는 D10 소멸 16장을 먼저 확인한다**(§2).
