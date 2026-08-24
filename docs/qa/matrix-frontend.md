# 프론트 매트릭스 — Store OS

Phase 1 · 2026-08-24 · 단위 = 화면 · 근거 = `docs/qa/screen-coverage.json`, `surface-coverage.json`

칸 값: `기존` / `약함` / `없음` / `막힘` / `제외(사유)`

## 0. 어떻게 잰 것인가

- 화면 목록 = `web/app/**/page.tsx` **47개** (기계 열거).
- 덮는 spec = 각 spec 의 `page.goto()` 대상을 화면 경로에 정규화 매칭.
- **`기존` 은 CI 에서 도는 spec 이 열었을 때만** 준다. `e2e/live` 는 CI 에서 돌지 않고
  (`AGENTS.md` 결정 2026-08-20) `e2e/demo` 는 데모 시드용이라, 그것만 덮은 화면은
  **`약함(CI 밖)`** 으로 적었다. 이 구분을 지우면 CI 커버리지가 과대계상된다.

⚠️ **`기존` 은 "그 축을 검증한다"가 아니라 "그 화면을 연다"까지만 보증한다.**
축별 실제 단언 여부는 Phase 2 시나리오 작성 시 spec 을 열어 확인한다.

## 1. 전체 판정

| | 값 |
|---|---|
| 화면 | 47 |
| F 기존 (CI) | **16** |
| F 약함(CI 밖) | 7 |
| F 없음 | **24** |
| X (접근성) | **전 화면 없음** |
| V (시각 회귀) | **전 화면 없음** |
| R (반응형) | **전 화면 약함** |

### 1.1 X·V 가 전 화면 `없음` 인 근거 (양성 대조 포함)

```
AxeBuilder | axe-core | @axe-core   in e2e + package.json  ->  0
toHaveScreenshot | toMatchSnapshot  in e2e                 ->  0
양성 대조: expect( in e2e/tests                            -> 282
```

열거 도구는 살아 있는데 0 이므로 **부재가 사실**이다(`grep-shaped-conclusions` 회피).
`@axe-core/playwright` 는 의존성에도 없다 — Phase 3 에서 추가해야 한다.

### 1.2 R 이 전 화면 `약함` 인 근거

스위트에 나타나는 뷰포트는 **375·390 둘뿐**이다. 규칙이 요구하는 **768·1440 이 없다.**

```
setViewportSize({ width: 375, height: 812 })
setViewportSize({ width: 390, height: 844 })
```

`readable-surfaces.spec.ts` 가 표면 20장의 **대비비**를 재고 있는 것은 강점이지만,
그것은 X축(WCAG 위반)이 아니라 가독성 센서다. 서로를 대신하지 못한다.

### 1.3 🔴 이 스위트는 제품보다 **프로토타입**을 더 많이 연다

`web/app/[surface]` 레지스트리(`web/lib/surfaces.ts`)에 정적 프로토타입 화면 **24종**이 있다.
스위트는 그중 **13종을 연다** — 그런데 그 13종이 여는 것은 제품 화면이 아니다.

| 스위트가 여는 것 | 실제 제품 화면 | 상태 |
|---|---|---|
| `/margin` (프로토타입) | `/store/margin` | 제품 쪽은 `error-boundary` 만 연다 |
| `/grants` (프로토타입) | `/store/grants` | 제품 쪽 **미개봉** |
| `/incidents`… | `/store/incidents` | 프로토타입도 제품도 **미개봉** |
| `/labor` `/schedule` `/orders` `/inquiries` | `/ops/*` · `/store/*` | 제품 쪽 대부분 미개봉 |

⇒ **`capability-flows.spec.ts` 의 "근무표·마진·지원사업·노무 critical flow" 는
프로토타입 4장을 여는 테스트다.** 이름이 약속하는 제품 flow 를 검증하지 않는다.
Phase 2 에서 이 spec 은 **약화시키지 않고**(규칙 §7) 제품 경로용 시나리오를 새로 얹는다.

## 2. 화면별 매트릭스

| 그룹 | 화면 | F | A | E | X | R | V | 덮는 spec |
|---|---|---|---|---|---|---|---|---|
| 공통 | `/` | 기존 | 약함 | 약함 | 없음 | 약함 | 없음 | consent-terms, staff-work |
| 공통 | `/[surface]` | 없음 | 없음 | 없음 | 없음 | 약함 | 없음 | — |
| 공통 | `/cases/[caseId]` | 약함(CI 밖) | 약함 | 약함 | 없음 | 약함 | 없음 | live:04-margin-completion |
| 공통 | `/consent-terms` | 기존 | 약함 | 없음 | 없음 | 약함 | 없음 | consent-terms |
| 공통 | `/invite/[token]` | 없음 | 없음 | 없음 | 없음 | 약함 | 없음 | — |
| 공통 | `/login` | 없음 | 없음 | 없음 | 없음 | 약함 | 없음 | — |
| 공통 | `/support` | 없음 | 없음 | 없음 | 없음 | 약함 | 없음 | — |
| 공통 | `/today` | 기존 | 약함 | 약함 | 없음 | 약함 | 없음 | onboarding-grace, owner-store-switcher, today-briefing |
| 매장 | `/store` | 없음 | 없음 | 없음 | 없음 | 약함 | 없음 | — |
| 매장 | `/store/campaigns` | 없음 | 없음 | 없음 | 없음 | 약함 | 없음 | — |
| 매장 | `/store/grants` | 없음 | 없음 | 없음 | 없음 | 약함 | 없음 | — |
| 매장 | `/store/grants/[opportunityId]` | 없음 | 없음 | 없음 | 없음 | 약함 | 없음 | — |
| 매장 | `/store/grants/dossiers/[caseId]` | 없음 | 없음 | 없음 | 없음 | 약함 | 없음 | — |
| 매장 | `/store/incidents` | 없음 | 없음 | 없음 | 없음 | 약함 | 없음 | — |
| 매장 | `/store/incidents/[incidentId]` | 없음 | 없음 | 없음 | 없음 | 약함 | 없음 | — |
| 매장 | `/store/inquiries` | 없음 | 없음 | 없음 | 없음 | 약함 | 없음 | — |
| 매장 | `/store/inquiries/[caseId]` | 없음 | 없음 | 없음 | 없음 | 약함 | 없음 | — |
| 매장 | `/store/inventory` | 없음 | 없음 | 없음 | 없음 | 약함 | 없음 | — |
| 매장 | `/store/margin` | 기존 | 약함 | 약함 | 없음 | 약함 | 없음 | error-boundary, live:04-margin-completion |
| 매장 | `/store/orders/[proposalId]` | 없음 | 없음 | 없음 | 없음 | 약함 | 없음 | — |
| 설정 | `/settings` | 기존 | 약함 | 약함 | 없음 | 약함 | 없음 | owner-account |
| 설정 | `/settings/account` | 기존 | 약함 | 약함 | 없음 | 약함 | 없음 | owner-account |
| 설정 | `/settings/billing` | 없음 | 없음 | 없음 | 없음 | 약함 | 없음 | — |
| 설정 | `/settings/consents` | 없음 | 없음 | 없음 | 없음 | 약함 | 없음 | — |
| 설정 | `/settings/members` | 약함(CI 밖) | 약함 | 약함 | 없음 | 약함 | 없음 | live:05-invitation-completion |
| 설정 | `/settings/notifications` | 없음 | 없음 | 없음 | 없음 | 약함 | 없음 | — |
| 설정 | `/settings/policy` | 없음 | 없음 | 없음 | 없음 | 약함 | 없음 | — |
| 설정 | `/settings/stores` | 약함(CI 밖) | 약함 | 약함 | 없음 | 약함 | 없음 | live:06-registration-history |
| 알림 | `/notifications` | 기존 | 약함 | 약함 | 없음 | 약함 | 없음 | owner-approval-shell |
| 알림 | `/notifications/approvals` | 기존 | 약함 | 약함 | 없음 | 약함 | 없음 | owner-approval-shell |
| 온보딩 | `/onboarding` | 기존 | 약함 | 약함 | 없음 | 약함 | 없음 | live:00-harness, live:01-registration-guards, live:02-registration-completion, live:03-paid-tenant-guards, onboarding-grace, store-detail |
| 온보딩 | `/onboarding/dday` | 없음 | 없음 | 없음 | 없음 | 약함 | 없음 | — |
| 온보딩 | `/onboarding/intro` | 기존 | 약함 | 없음 | 없음 | 약함 | 없음 | onboarding-grace |
| 온보딩 | `/onboarding/stores/[storeId]` | 기존 | 약함 | 약함 | 없음 | 약함 | 없음 | store-detail |
| 운영 | `/ops` | 기존 | 약함 | 약함 | 없음 | 약함 | 없음 | owner-store-switcher |
| 운영 | `/ops/attendance` | 없음 | 없음 | 없음 | 없음 | 약함 | 없음 | — |
| 운영 | `/ops/checklist-status` | 약함(CI 밖) | 약함 | 약함 | 없음 | 약함 | 없음 | live:07-operations-and-tasks |
| 운영 | `/ops/schedule` | 약함(CI 밖) | 약함 | 약함 | 없음 | 약함 | 없음 | live:08-schedule-and-payroll |
| 운영 | `/ops/sessions/[sessionId]` | 없음 | 없음 | 없음 | 없음 | 약함 | 없음 | — |
| 운영 | `/ops/tasks` | 약함(CI 밖) | 약함 | 약함 | 없음 | 약함 | 없음 | live:07-operations-and-tasks |
| 직원 | `/work` | 기존 | 약함 | 약함 | 없음 | 약함 | 없음 | live:06-registration-history, staff-attendance, staff-work |
| 직원 | `/work/account` | 기존 | 약함 | 약함 | 없음 | 약함 | 없음 | staff-attendance |
| 직원 | `/work/attendance` | 기존 | 약함 | 약함 | 없음 | 약함 | 없음 | staff-attendance |
| 직원 | `/work/incident` | 없음 | 없음 | 없음 | 없음 | 약함 | 없음 | — |
| 직원 | `/work/more` | 기존 | 약함 | 약함 | 없음 | 약함 | 없음 | staff-attendance |
| 직원 | `/work/schedule` | 약함(CI 밖) | 약함 | 약함 | 없음 | 약함 | 없음 | live:08-schedule-and-payroll |
| 직원 | `/work/support` | 없음 | 없음 | 없음 | 없음 | 약함 | 없음 | — |

## 3. 우선순위 (Phase 2 입력)

### P0 — 매출·가입 직결 + 안전 경계

| 화면 | 사유 | 현재 |
|---|---|---|
| `/login` | 모든 여정의 입구. **어떤 스위트도 열지 않는다** | 없음 |
| `/onboarding`, `/onboarding/stores/[storeId]` | 가입=매출. live 에만 있고 CI 밖 | 약함(CI 밖) |
| `/settings/billing` | 결제 화면. **미개봉** | 없음 |
| `/invite/[token]` | 초대 수락 = 계정 생성 경로. **미개봉** | 없음 |
| `/notifications/approvals` | 승인 게이트의 사용자 표면 (안전 경계) | 기존 |
| `/work`, `/work/attendance` | 직원 출퇴근 = 급여 근거 | 기존 |

### P1 — 미개봉 제품 화면 24장 중 데이터 변경을 다루는 것

`/store/grants/*` · `/store/incidents/*` · `/store/inquiries/*` · `/store/orders/[proposalId]` ·
`/ops/attendance` · `/ops/sessions/[sessionId]` · `/settings/policy` · `/settings/consents`

### P2

`/store` `/store/campaigns` `/store/inventory` `/support` `/work/support` `/work/incident` ·
프로토타입 미개봉 11종 (`campaigns` `forecast` `franchise` `incidents` `location` `monitoring`
`policies` `reports` `reviews` `social` `tax`)

## 4. 막힘

없음. 프론트는 전부 Playwright 로 도달 가능하다.
