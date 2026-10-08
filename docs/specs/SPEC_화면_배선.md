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

### 0.1 네 번째는 짓기 **전에** 잡았다 (2026-08-17)

`F3` 직원 근무표를 붙이려고 §3 의 행(`GET /v1/schedules`, *"staff 포함"*)을 열었는데,
**그 행이 틀렸다.** 스케줄 읽기 5종이 전부 `PostgresDashboardService._access` 를 지나고
그 안의 `_DASHBOARD_ROLES` 는 `{owner, hq_admin, store_manager, auditor}` — **`staff` 가 없다.**
표를 믿고 배선했다면 직원 근무표는 **100% 403**, `F1` 과 **똑같은 모양의 오류**였다.

세 가지가 이 문서의 규칙을 그대로 뒷받침한다:
- §5 절차 **2번**(핸들러의 인가 코드를 직접 읽는다)이 잡았다. 엔드포인트 존재만 봤다면 못 잡는다.
- 이미 `test/integration/test_schedule_api_pg.py:604` 가 그 403 을 **고정하고 있었다** —
  백엔드는 처음부터 옳았고, 틀린 것은 **이 문서였다.**
- 그래서 §3 의 착수 표시(🟢)는 *"엔드포인트가 있다"* 가 아니라 **"그 역할이 부를 수 있다"** 여야 한다.
  아래 §7 이 그 조건을 화면마다 적는다.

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
| B1a | 약관·개인정보 수집 동의 | `/consent-terms` | ✅ | `POST /v1/control/consents` | — | 루트가 게이트한다. 문구는 **초안**(`draft-` 버전) — §7.7 |
| B2 | 기능 소개·테크트리 | `/onboarding/intro` | ✅ | — | — | `41` §6 안내 문안 3종 부착 |
| B3 | Lite 홈 (체험 중) | `/today` (TRIAL) | ✅ | `/v1/onboarding/status` | — | `GraceBanner` |
| B4 | D-day 도달 | `/onboarding/dday` | ✅ | `/v1/onboarding/status` | — | |

### C그룹 — 온보딩 (9)

| ID | 화면 | 웹 라우트 | 상태 | 백엔드 | 플래그 | 비고 |
|---|---|---|---|---|---|---|
| C3 | 워크스페이스 설정 | `/onboarding/intro` 내부 | 🟡 | `POST /v1/onboarding/workspaces/provisional` | — | **흡수됨** — 프로비저닝은 OAuth 콜백이 이미 하고, 선택지는 백엔드가 없다. §7.8 |
| C6 | Store List 제안·확인 | `/onboarding` 내부 | 🟡 🟢 | `POST /v1/onboarding/stores/{id}/map-confirm` | — | `StoreRegistrationBoard` |
| C6a | 지도 매칭 수동 검토 | — | ❌ **삭제** | — | — | **2026-08-18 결정** — 온보딩의 `StoreRegistrationBoard`(map-confirm·map-search)가 같은 일을 한다. 운영자가 매칭을 손으로 고칠 필요가 파일럿에서 드러나면 그때 되살린다 |
| C6b | 지도 오버레이 직접 검색 | `/onboarding` 내부 | 🟡 🟢 | `POST /v1/onboarding/stores/{id}/map-search` | — | rev3 `정보수정 요청` 단일 경로 |
| C7 | 등록 진행 보드 | `/onboarding` | ✅ | `GET /v1/onboarding/stores` | — | |
| C7a | 업장 Item 상세 | `/onboarding/stores/[storeId]` | ✅ | `GET /v1/onboarding/status` (항목별) | — | **이력은 없다** — `StoreDTO` 에 시각 필드가 0개. §7.9 |
| C7b | 관리주체 변경 (rev3 개정) | `(신설)` | ⏸️ **보류** 🟣 | — | — | **D-F(2026-08-17) 보류 확정** — 대기가 아니라 *지금은 안 짓는다* 는 결정이다. 되살릴 조건 = **[R6]** 무통지 이관 방지 통지·이의제기 정책이 설계될 때 |
| C8 | 등록 완료 | `/onboarding` 내부 | 🟡 | `POST /v1/onboarding/stores/{id}/commit` | — | |
| C8a | 체험 데이터 복원 제안 | `(신설)` | ⏸️ **보류** | **없음** | — | **2026-08-18 결정** — 백엔드가 0건인 이유가 곧 답이다: *데이터가 쌓이는 체험을 운영할 것인가* 가 먼저다. 아무것도 막고 있지 않으므로 체험 정책 확정까지 짓지 않는다 |

### D그룹 — 명의자 동의 웹 (0)

**전부 소멸 [D10].** `31` §2.3.

### E그룹 — 점주(ADMIN) (22) — **20/22 완료**

| ID | 화면 | 웹 라우트 | 상태 | 백엔드 | 플래그 |
|---|---|---|---|---|---|
| E0 | 매장 스위처 | 앱 셸 상시 | ✅ | `GET /v1/onboarding/status`† | — |
| E1 | 오늘 — F01 브리핑 | `/today` | ✅ | `/v1/manager/briefings/today` | `MANAGER_BRIEFING_READ` |
| E1a | 알림함 (4분류) | `/notifications` | ✅ | 브리핑과 **같은 원천** | `MANAGER_BRIEFING_READ` |
| E2 | 결정 카드 상세 (8요소) | `/cases/[caseId]` | ✅ | `/v1/manager/cases/{id}` | `MANAGER_CASES_READ` |
| E3 | 운영 — F02·F03·F04 | `/ops` | ✅ | `/v1/operations/daily-status` | `F02_OPERATION_SESSIONS` |
| E3a | 근무표 확정 (F03) | `/ops/schedule` | ✅ | `/v1/schedules` | `F03_SCHEDULE_CYCLES` |
| E3b | 근태 정정·이의 승인 (F04) | `/ops/attendance` | ✅ | `/v1/attendance/exceptions` | `F04_ATTENDANCE_CORRECTIONS` |
| E3c | 현재 기준으로 점검 생성·담당 배정·판정 현황 (F02) | `/ops/checklist-status` | 🟡 생성 연결·회귀 검증, 실제 두 매장 인수 진행 | `/v1/operations/declarations/effective`·`assignable-members`·`POST /v1/operations/sessions`·세션 상세 | `F02_OPERATION_SESSIONS`·관리 역할 |
| E3d | 본사 점검 기준 초안·검토·발행 (PLAN_66 HQ-01) | `/ops/standards` | 🟡 첫 수기 v1·keep 연결, 브라우저 인수 진행 | `/v1/operations/standards/drafts` 및 review/publish/publication | `F02_OPERATION_SESSIONS`·owner/HQ |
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
| E5e | 알림 설정 | `/settings/notifications` | ✅ | `GET`·`PUT /v1/me/notification-preferences` | — |
| E5f | 계정 | `/settings/account` | ✅ | `GET /v1/control/memberships`‡ | — |

> † **`E0` 는 설계가 적은 `GET /v1/me/stores` 를 쓰지 않는다 — 그 경로는 없다.** 실재하는
> `GET /v1/stores` 는 목록만 주고 상태를 주지 않아 *"왜 이 매장은 잠겨 있는지"* 를 말할 수
> 없다. 온보딩 상태가 `onboardingState`·`mapState` 를 함께 주므로 그것을 쓴다(§7.5).
>
> ‡ **`E5f` 는 계정·소속 확인까지다** — 역할 전환·회원 탈퇴는 **만들지 않았다**(§7.10).
>
> 🔴 **`E5f` 의 "역할 전환"은 지금 백엔드로 만들 수 없다.** `list_memberships` 는
> `_active_memberships` 를 그대로 돌려주는데 그 질의가 `AND role=%s` 로 **호출자의 현재
> 역할**을 건다. 즉 *다른* 역할의 멤버십은 **구조적으로 나오지 않는다** — 전환 후보를
> 세는 것 자체가 불가능하고, 만들면 "전환할 곳이 없습니다"만 영원히 뜬다(§0 의 E5c 와
> 같은 모양: 화면은 능력을 보이고 백엔드는 주지 않는다). 지금 만들 수 있는 것은
> **계정·소속 확인**까지다.

> 🔒 **`/store/incidents`(사고 — 점주)는 스토리보드에 독립 ID 가 없다.** F09 는 직원
> 접수(`F4`)와 점주 결정 카드(`E2`)로만 그려져 있었는데, 실제로는 점주 전용 사고 표면이
> 필요해 구현했다. 다음 스토리보드 개정에서 ID 를 받아야 한다.

### F그룹 — 직원(OPERATOR) (9) — **5/9** *(2026-08-17 `F3a`·`F3b`·`F3c` 추가)*

| ID | 화면 | 웹 라우트 | 상태 | 백엔드 | 역할 게이트 |
|---|---|---|---|---|---|
| F0 | 직원 초대 수락·합류 | `/invite/[token]` | ✅ | `POST`·`GET /v1/invitations` · `GET /v1/invitations/preview` · `POST /v1/invitations/accept` | 발급=owner·hq_admin·store_manager / 수락=**user-scope** |
| F1 | 직원 홈·출퇴근 | `/work` | ✅ | `POST /v1/attendance/clock-in`·`clock-out` · `GET /v1/attendance/today` | 🔒 `_CLOCK_ROLES={staff}` |
| F1a | 동기화 상태·실패 항목 | — | ❌ **삭제** | — | **2026-08-18 결정** — 보여줄 대상이 웹에 없다. 오프라인 큐는 동결된 `mobile/` 에만 있고 웹 전환(`PLAN_49`)이 그것을 포기했다. 없는 것의 상태를 그리는 화면은 만들지 않는다 |
| F2 | 내 점검 목록·고정 기준·수행 (F02) | `/work`·`/work/inspections/[sessionId]` | 🟡 직원 연결·회귀 검증, 실제 두 매장 인수 진행 | `GET /v1/operations/sessions`·세션 상세·증빙 제출 | 검증된 staff·현재 매장·본인 배정 |
| F3 | 근무표·공석 (F03) | `/work/schedule` | ✅ | **`GET /v1/schedules/me`**(신설) | 🔒 staff **전용** — 기존 5종은 여전히 staff 제외 |
| F3a | 더보기 | `/work/more` | ✅ | — | nav 전용 |
| F3b | 근태 이력·정정 신청 | `/work/attendance` | ✅ | `GET /v1/attendance` · `POST /v1/attendance/corrections` | `_READ_ROLES`·`_LABOR_READ_ROLES` — 둘 다 staff 포함 |
| F3c | 내 계정·소속 | `/work/account` | ✅ | `GET /v1/control/memberships` · `GET /v1/stores` | 역할 게이트 없음(활성 멤버십만) |
| F4 | 사고 접수 (F09) | `/work/incident` | ✅ | `POST /v1/redacted-summaries` **→** `POST /v1/incidents` | `_REPORT_ROLES` — staff ✔ · `F09_INCIDENTS` |

✅ **`F3` 완료 (2026-08-17 저녁).** 아래 진단은 **정확했고**, 그 결론대로 풀었다 —
권한을 넓히지 않고 **좁은 창**(`GET /v1/schedules/me`)을 새로 냈다. 직원이 보는 것은
본인 확정 시프트와 **자기 관련 공석**뿐이고, 초안은 `cycle_state='in_progress'` 로만
알린다(D-E). 공석 관련성 규칙은 `vacancy_self_status` 와 **같다** — 목록이 단건보다
넓으면 목록 자체가 게이트 우회이기 때문이다.

⚠️ **지원·철회 버튼은 달지 않았다.** 엔드포인트는 있으나 응답 가능 여부·질문 갈래가
별도 계약이라, 반쪽으로 열면 누를 때마다 실패하는 버튼이 된다 —
`staff-nav.staffPending` 에 사유로 남겼고 센서가 "링크이자 준비중" 모순을 막는다.

> **2026-10-08 PLAN_70 개정.** 지원·철회는 이후 `/work/vacancies/[vacancyId]` 화면과 BFF 의 `/api/vacancies/{id}/(me|responses|withdrawals|objections)` 로 열렸다. `staffPending` 과 더보기 화면의 '준비 중' 절은 삭제했다.

<details><summary>당시 진단 (기록)</summary>

🔴 **`F3` 은 착수할 수 없다 (2026-08-17 정정).** 스케줄 **읽기** 5종
(`GET /v1/schedules` · `/schedules/cycles/{id}` · `/schedules/drafts/{id}` · `/v1/vacancies` ·
`/v1/vacancies/{id}`)이 전부 `_access` → `_DASHBOARD_ROLES` 를 지나는데 거기 **`staff` 가 없다**.
직원이 부를 수 있는 것은 아래 **다섯 뿐이고 전부 id 를 이미 알아야 한다**:

`PUT /v1/schedules/cycles/{cycle_id}/availability/me` ·
`GET /v1/vacancies/{id}/me` · `POST /v1/vacancies/{id}/{responses,withdrawals,objections}/me`

→ **직원에게 `cycle_id`·`vacancy_id` 를 주는 목록 엔드포인트가 0건**이라, 이 다섯을 부를
방법이 없다. 필요한 것은 *권한 완화가 아니라* **직원 범위의 읽기 엔드포인트 신설**이다
(예: `GET /v1/schedules/me?date_from&date_to` — 확정 시프트와 자기 관련 공석만).
권한을 넓히면 직원이 **매장 전원의 초안·후보 순위·공정성 심사**까지 보게 된다.

> **2026-10-07 PLAN_70 개정.** 위 읽기 5종 중 `GET /v1/schedules/drafts/{id}` 는 화면과 BFF 호출처가 없고 시험 2곳만 부르던 route 라서 PLAN_70 Phase 2에서 지웠다. 초안 버전과 `input_stale` 값은 `GET /v1/schedules/cycles/{id}` 의 `versions` 가 계속 돌려준다. 원문 문장은 당시 진단 기록으로 남긴다.

</details>

✅ **`F0` 완료 (2026-08-17).** 초대 토큰 발급·미리보기·수락 + 화면까지 배선됐다.
`staff_invitations` 테이블(마이그레이션 `0080`)과 `src/infrastructure/api/invitations.py`,
웹 `/invite/[token]`·`/settings/members`(발급 측)가 그것이다. **[R3] 은 더 이상 막지
않는다** — *"일단 수락만 넣자"* (D-D). 거부는 만들지 않았고 **무시하면 만료되는 것이 곧
거부**다.

🔴 **이것이 매장 범위 멤버십을 만드는 유일한 production 경로다.** `_PROVISIONED_ROLE`
은 `owner` 하드코딩이라 가입 경로는 `role='staff'` 행을 만들지 않는다. 그래서 이 화면이
열리기 전까지 `F1`·`F2`·`F3a`·`F3b`·`F3c` 는 **도달할 실사용자가 없었다.**

🔒 **로그인 갈래가 이 기능의 핵심이다.** OAuth 콜백은 신규 로그인마다
`workspaces/provisional` 을 부르는데, 초대받은 사람에게 그것을 하면 자기 소유 TRIAL
테넌트가 생기고 수락이 `409 already_in_another_tenant` 로 막힌다 — `users.tenant_id` 는
NOT NULL 단일 값이라 **되돌릴 수 없다**. 그래서 `/invite/[token]` 이 로그인 **전에**
`storeos_invite` 쿠키를 심고 콜백이 프로비저닝을 건너뛴다(`lib/invite-flow.planCallback`).

🔒 **수락은 웹·백엔드 양쪽에서 user-scope 를 쓰는 유일한 자리다.** 수락자는 정의상 아직
테넌트가 없다. 그 완화의 대가는 **토큰이 곧 인가 근거**라는 것이고, 방어는 셋이다 —
256비트 난수 · 만료(기본 7일) · 단회성. 호출처는 AST 센서 둘이 붙잡는다
(`test/unit/api/test_user_scope_call_sites.py` · `web/lib/auth-scope.test.ts`).

### G그룹 — 공통·시스템 (3)

| ID | 화면 | 웹 라우트 | 상태 | 백엔드 | 비고 |
|---|---|---|---|---|---|
| G1 | 권한 회수·기능 잠금 | 전역 배너 + `/store` 게이트 허브 | ✅ | `GET /v1/me/entitlements` | ⚠️ 아래 정정 — `GRANT_REVOKED` 는 **[D10] 잔재**다 |
| G2 | 오류·예외 (403·오프라인·서버) | `app/error.tsx`·`global-error.tsx`·`not-found.tsx` | ✅ | — | 전역 오류 바운더리. **403 `FEATURE_LOCKED` 는 설계상 반드시 발생한다** |
| G3 | 고객지원·문의 | `/support` · `/work/support` | ✅ | `POST`·`GET /v1/inquiries` | `CONFLICT_HOLD`·매칭 실패 사용자의 **유일한 출구**. ⚠️ 아래 정정 |

> ⚠️ **2026-08-17 저녁 정정 — `G1` 의 "`GRANT_REVOKED` 표면 없음" 은 잔재였다.**
> 그 문자열은 **이 문서에만** 있고 `src/`·`web/` 어디에도 없다. 백엔드 어휘는 넷뿐이다 —
> `UNLOCKED` · `LOCKED_PAYMENT` · `LOCKED_PENDING` · `LOCKED_POLICY`
> (`onboarding.py:237-242`). 넷 다 `unlockHint` 가 해제 조건 문구로 다루고, **모르는
> 상태는 잠긴 쪽으로 떨어뜨린다**(fail-closed).
>
> 🔒 `GRANT_REVOKED` 가 뜻하던 것은 **명의자가 권한을 철회한 경우**이고, 명의 관계·명의자
> 동의는 **[D10] 으로 전체가 소멸**했다. `error-surface.ts` 가 이미 같은 이유로 그 문구를
> 뺐다고 기록해 두었다 — 이 표만 갱신되지 않았다.
> **없는 상태를 위한 화면을 만들면 영원히 안 뜬다.** 그래서 🟡 → ✅ 다.
>
> ⚠️ 나중에 "권한 회수" 가 다른 뜻으로 필요해지면(예: 점주가 매니저 권한을 거두는 것)
> 그것은 `LOCKED_POLICY` 로 이미 표현된다 — 새 상태가 아니라 **그 상태를 만드는 쓰기**가
> 없을 뿐이다.

> ⚠️ **2026-08-17 정정 — `G3` 백엔드를 "없음" 으로 적은 것은 틀렸다.**
> `POST`·`GET /v1/inquiries` 가 `internal_operations.py:2102,2115` 에 실재하고
> `main.py:657-662` 가 무조건 mount 한다. 테이블 `inquiry_threads` 는
> `0015_phase2_platform.sql:291`(커밋 `b08fc71`, **2026-07-13**), 역할 라우팅
> (`staff→store_manager`·`owner→hq_admin`)은 `PLAN_37 §2` 와 정확히 일치하며 실 PG 통합테스트
> (`test_internal_operations_api_pg.py:217-248`)가 RLS 격리까지 GREEN 이다. BFF
> (`web/app/api/inquiries/route.ts`)도 있다.
> 이 SPEC 은 그 백엔드가 **한 달 넘게 존재한 뒤**(`365e5ea`, 08-17) 쓰였고, §0 이 스스로
> *"근거는 문서가 아니라 코드(`app.openapi()`)"* 라고 선언했음에도 이 엔드포인트를 놓쳤다.
> `PLAN_00:84` 는 이미 "문의하기 ✅" 로 정확했다.
> **남은 작업은 백엔드 신설이 아니라 신규 웹 셸에 화면 배선뿐이다** — 그래서 🟠 이 아니라 🟢.
>
> 🔒 **이름 함정**: `web/app/store/inquiries`(**F08** 고객 문의)는 `upstream:
> '/v1/customer-cases'` 로 **완전히 다른 기능**이다(고객 CRM). "문의" 라는 한글 동명이인이라
> grep 만으로 판단하면 오진한다.

---

## 4. 요약 — 무엇이 남았나

| 그룹 | 인벤토리 | ✅ 구현 | 🟡 압축 | ⏸️ 보류 | ❌ 삭제 |
|---|---|---|---|---|---|
| B 진입·가입 | 6 | 6 | 0 | 0 | 0 |
| C 온보딩 | 9 | 2 | 4 | **2** | **1** |
| E 점주 | 21 | **21** | 0 | 0 | 0 |
| F 직원 | 9 | **8** | 0 | 0 | **1** |
| G 공통 | 3 | **3** | 0 | 0 | 0 |
| **합계** | **48** | **40** | **4** | **2** | **2** |

🔒 **`⬜ 미구현` 열이 사라진 것은 숫자가 줄어서가 아니라 그 칸이 세 가지를 함께 세고
있었기 때문이다** — *아직 안 만든 것* · *안 만들기로 한 것* · *지워진 것*. 2026-08-18 결정
이후 그 셋이 다 갈렸고, **아직 안 만든 것은 0장**이다. 🟡 4장은 미완이 아니라 설계상
다른 화면 안에 압축된 것이다(C3·C6·C6b·C8 → `/onboarding`).

*(2026-08-17 저녁 — `F0` 초대 수락·합류 · `G3` 고객지원 · `F4` 사고 접수 완료 반영.)*

*(2026-08-17 `B0`·`F3a`·`F3b`·`F3c`·`E0`·`G2`·`B1a`·`C7a`·`E5f` 완료 반영. `C3` 은
✅ 가 아니라 **🟡 흡수**다 — §7.8.)*

🔒 **한때 여기 *"남은 9장 중 8장은 백엔드·정책이 먼저 와야 한다"* 고 적혀 있었다.**
그 8장을 막던 것은 화면이 아니라 **매장 범위 멤버십**(감사 §1)이었고, 그것이 열린 뒤
차례로 닫혔다. 9번째(`G3`)는 **백엔드가 이미 있는데 없다고 적혀 있었을 뿐**이다.

> ⚠️ **2026-08-17 진단 정정** — 이 절은 한때 "🟢 0장" 이라 적었다. 그 숫자는 `G3` 를
> 오분류해서 나온 것이다. 남은 9장을 막는 것도 아래 5가지가 아니라 **그보다 한 겹 아래에
> 있는 것**(매장 범위 멤버십)이었다. 전수 근거는
> `docs/audits/AUDIT_remaining_plan_20260817.md`.

**미구현 4장 — 2026-08-18 로 전부 결정됐다(대기 0장)**

| 화면 | 결정 | 왜 |
|---|---|---|
| `C6a` 지도 매칭 수동 검토 | ❌ **삭제** | 온보딩 보드가 같은 일을 한다. 되살릴 조건 = 파일럿에서 운영자 수동 교정 필요가 드러날 때 |
| `F1a` 동기화 상태 | ❌ **삭제** | 오프라인 큐가 웹에 없다(`PLAN_49` 로 포기). 없는 것의 상태를 그리지 않는다 |
| `C8a` 체험 데이터 복원 | ⏸️ **보류** | 백엔드 0건의 이유가 곧 질문이다 — *데이터가 쌓이는 체험을 할 것인가*. 아무것도 막지 않는다 |
| `C7b` 관리주체 변경 | ⏸️ **보류 확정** | D-F(2026-08-17). 대기가 아니라 **"지금은 안 짓는다" 는 결정**이다 |

🔒 **삭제 둘은 "못 만든 것" 이 아니라 "만들지 않기로 한 것" 이다.** 미구현 목록에 남겨 두면
다음 사람이 그것을 잔여 작업으로 세고, 그 숫자가 진척을 흐린다.

✅ **2026-08-17 저녁에 닫힌 것 5장**:
- `G3` — 백엔드가 이미 있었다(2026-07-13부터). 남은 건 화면뿐이었다.
- `F0` — 백엔드 신설 + 화면 + **로그인 갈래**. **F그룹 전체의 선결**이었다.
- `F4` — 막고 있던 것은 화면이 아니라 **저장소**였다(`PLAN_50` Phase 1·2 가 만들었다).
- `F3` — 권한을 넓히는 대신 **직원 범위 읽기 엔드포인트**(`GET /v1/schedules/me`)를 냈다.
- `E5e` — 메커니즘(`InAppNotifyDriver.opt_out`)은 있는데 **공급자가 없었다**. 5겹을 함께 열었다.

**남은 4장은 전부 사람 결정 대기다** — 코드로 열 수 있는 화면은 남지 않았다:
`C8a` ← `71` P3 보존·이전 정책 · `C6a` ← `[R9]` · `F1a` ← 존폐 · `C7b` ← 보류 확정.

¶ `G3` 은 2026-08-17 에 🟠→🟢. **백엔드가 없다고 적은 것이 틀렸다** — 2026-07-13 부터 있었다
(§G그룹 표 아래 정정). 남은 것은 화면 배선뿐이라 **가장 빠른 승리**다.
※ `C7b` = **보류 확정**(2026-08-17 태환, `AUDIT_remaining_plan_20260817` §0.5 D-F).
지우지도 짓지도 않는다. **더 이상 `[R6]` 대기가 아니다** — `[R6]` 는 2026-08-16 에 소멸
확정됐고(`01:29`·`71:90`·`PLAN_48 §3.4`), 이 문서 **§7 데모 대조표도 이미 "[R6] 소멸" 이라
적고 있었다**(같은 문서가 두 곳에서 다르게 말하던 것을 정리함). 남은 것은 **"`[R6]` 와 무관한
정당한 소유권 이전(사업 양수도)이 별도로 필요한가"** 이고, 그 시나리오를 적은 문서가 레포에
없으므로 **필요해지는 시점에 새로 설계한다.** 그때까지 화면 수는 48 로 둔다.

> ✅ **2026-08-17 해소 — "✅ 인데 직원이 쓸 수 없다" 가 닫혔다.**
> 그날 오전까지 `F1`·`F2`·`F3a`·`F3b`·`F3c` 는 화면·BFF·엔드포인트·역할게이트가 전부 옳게
> 짜여 있으면서도 **그 역할을 가진 실사용자를 만드는 production 코드가 0건**이었다
> (`tenant_memberships` 를 16곳에서 읽고 0곳에서 썼다). 두 번에 걸쳐 닫았다:
>
> | 무엇 | 누가 열렸나 |
> |---|---|
> | 오전 — `owner` 를 `TENANT_WIDE_ROLES_DEFAULT` 로 (`19dd58d`) | 점주의 매장 범위 화면 |
> | 저녁 — `F0` 초대 백엔드 + 화면 | **직원 5장** (`role='staff'` 행의 유일한 writer) |
>
> 정본 RED 는 둘 다 **소비자 쪽**이다 —
> `test_workspace_provisioning_pg.py::TestTheOwnerReachesStoreScopedSurfaces`(점주는
> `/v1/finance/margins` 200) 와
> `test_staff_invitations_pg.py::TestTheInvitedStaffCanActuallyWork`(직원은
> `/v1/attendance/clock-in` 201). 행이 생겼다는 단언은 이음매를 증명하지 못한다.
> 근거·파급은 `docs/audits/AUDIT_remaining_plan_20260817.md` §1.

‡ `F3` 은 2026-08-17 에 🟢→🟠 로 내렸다. 엔드포인트는 있으나 **직원이 부를 수 없다**(§0.1).
§ `F4` 도 같은 날 🟢→🟠. 엔드포인트도 역할도 열려 있으나 **사고 내용을 실을 곳이 없다**
(§7.4). 저장소는 `PLAN_50` Phase 1 로 생겼고 화면은 그 계획 Phase 3 이 소유한다.

> ⚠️ **🟢 은 "엔드포인트가 존재한다"가 아니다.** 그렇게 셌다가 `F3` 을 한 번 틀렸다.
> 🟢 의 뜻은 **"그 화면을 쓰는 역할이 그 엔드포인트를 실제로 부를 수 있고, 필요한 id 를
> 얻을 경로가 있다"** 이다. 두 조건 중 하나라도 없으면 🟠 다.

**다음에 열어야 할 것** (화면이 아니라 그 앞의 것)

| # | 무엇 | 열리는 화면 |
|---|---|---|
| ~~0~~ | ✅ **매장 범위 멤버십 writer** — 점주(오전) + 직원 초대(저녁) | ✅ F그룹 전체 + 점주 매장 화면 |
| ~~1~~ | ✅ `G3` 화면 배선 — 백엔드는 이미 GREEN 이었다 | ✅ `G3` |
| ~~4~~ | ✅ 초대 백엔드 + 화면 + 로그인 갈래 | ✅ `F0` |
| **2** | `PLAN_50` Phase 2·3·4 — 정제 요약 읽기 + 접수 화면 | `F4` (+ `F08` 계통 결함) |
| **3** | 직원 범위 스케줄 읽기 엔드포인트 신설 (권한 완화 **아님**) | `F3` |
| **5** | 알림 채널·수신 설정 저장소 (**5겹**: 스키마·포트·저장소·발신배선·화면) | `E5e` (+ `F3` 확정 알림) |
| **6** | `[R9]`·`F1a` 존폐 판단 (사람) — `C7b` 는 **보류 확정**이라 여기서 내려갔다 | `C6a` · `F1a` |

⚠️ **`#4` 를 "3종 세트" 로 적었던 것은 부분적으로 틀렸다.** `register_staff` HTTP 배선은
결국 **하지 않았다** — 그 use case 는 `StateRepository`+`TenantScope` 로 도는데, 수락은
`users`·`staff`·`tenant_memberships`·`app_metadata` **넷을 한 트랜잭션**으로 써야 해서
서비스 롤 커넥션 위에서 도메인 엔티티(`StaffRegistration`)를 직접 쓰는 편이 맞았다.
같은 테이블에 보증이 다른 writer 를 둘 만들지 않기 위해서다.
대신 `register_staff` 의 행 dict 에서 **`hire_date` 가 빠져 있던 것을 고쳤다**(아래).

**`F3` 이 무엇을 보여주는가 — 결정됨** (2026-08-17, §0.5 D-E):
직원에게 **초안은 보여주지 않는다.** 대신 **"근무표 구성 중입니다"** 를 표시하고, 매니저가
**확정하는 순간 직원에게 알림**을 보낸다. 제시된 두 안(확정만 / 초안까지)보다 나은 제3안이다 —
초안에 섞인 **타인 `staff_id`·후보 순위·공정성 심사**를 감추면서 *"다음 주 근무 언제 나와요?"*
를 푼다.
⚠️ **알림에 선결이 있다**: 수신 설정을 저장할 곳이 없고(`notification_*` 테이블 0건),
`InAppNotifyDriver.opt_out` 은 메커니즘만 있고 `composition.py` 가 **채워 주지 않아 항상 빈
집합**이다. 근무표 확정 알림을 붙이면 #5 의 일부가 함께 필요해진다.

**#0 을 맨 앞에 둔 이유**: 나머지를 다 해도 실사용자가 도달하지 못한다. 이것은 2026-08-17
오전에 고친 결함의 **나머지 절반**이다 — 그때 연 것은 *테넌트* 범위였고 제품 화면 대부분이
요구하는 것은 *매장* 범위다.

**#4 가 3종 세트인 이유**: `_self_access`(`schedules.py:860-866`)가 `tenant_memberships`
**와** `staff`(`employment_status='employed'`)를 **둘 다** 요구하는데,
`register_staff`(`use_cases/register_staff.py:24`, 2026-10-07 PLAN_70에서 제거)는 HTTP 호출자가 **0건**이고
`AuthDirectoryPort.assign_tenant`(`ports/onboarding.py:123`)에는 **`store_id` 파라미터가
없다.** 셋 중 하나만 하면 조용히 반쪽만 돈다.

**완료된 착수 순서** *(기록)*

| # | 화면 | 결과 |
|---|---|---|
| ✅ | `F3b`·`F3a`·`F3c` 직원 근태 이력·더보기·내 계정 | `/work` 한 장뿐인 셸에 항해를 줬다 |
| ✅ | `E0` 매장 스위처 | 점주 화면 **5곳**이 `stores[0]` 를 하드코딩 — 다점포 점주가 2호점을 못 봤다 |
| ✅ | `G2` 오류 바운더리 | **403 에 "잠시 후 다시 시도"** 를 붙이고 있었다. 여섯 화면 공유 |
| ✅ | `B1a` 동의 | 법적 필수. 설계 순서(계정 생성 전)는 **불가** — 멤버십 요구 때문 |
| ✅ | `C7a` 업장 상세 | 보드가 `STORE_FAILED_RETRYABLE` 을 **지도 상태로 위장**하고 있었다 |
| ✅ | `E5f` 계정 | 설계 액션 3종이 전부 백엔드 부재/[D10] — **없다고 말하는** 화면으로 |
| 🟡 | `C3` 워크스페이스 설정 | **흡수됨** — 짓지 않는 것이 옳다는 결론(§7.8) |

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
| **`store_id`** (snake) | `/v1/operations/daily-status` · `/v1/finance/margins` · `/v1/grants/matches` · `/v1/inventory/status` · `/v1/growth/campaign-opportunities` · `/v1/attendance/exceptions` · **`/v1/schedules`** · **`/v1/vacancies`** |
| **`storeId`** (camel) | `/v1/attendance/today` · **`/v1/attendance`** · `/v1/customer-cases` · `/v1/incidents` · `/v1/me/entitlements` |
| **파라미터 없음** | `/v1/stores` · `/v1/control/memberships` (둘 다 호출자 멤버십으로 스스로 범위를 정한다) |

같은 `attendance` 접두사 아래에서 갈린다: **`/v1/attendance/exceptions` 는 snake,
`/v1/attendance` 와 `/v1/attendance/today` 는 camel** 이다. 접두사로 추측하지 않는다.

**날짜 파라미터도 엔드포인트마다 다르다** — 이름이 아니라 **모양**이 다르다.

| 모양 | 엔드포인트 | 비고 |
|---|---|---|
| `date` (하루) | `/v1/operations/daily-status` | |
| `date_from`·`date_to` | `/v1/schedules` · `/v1/vacancies` · `/v1/attendance/exceptions` | 스케줄은 **최대 31일**(`_MAX_RANGE_DAYS`), 근태 예외는 366일 |
| **`month`** (`YYYY-MM`) | **`/v1/attendance`** | 🔒 **필수다.** 빠지면 422 |

**본문(POST/PUT)의 표기도 라우터마다 다르다.**

| 표기 | 라우터 | 예 |
|---|---|---|
| camel | `operations`(근태·운영) · `incidents` · `customer_cases` | `storeId` `originalAttendanceId` `idempotencyKey` |
| snake | `schedules`(근무표·공석) · `grants` · `growth` | `store_id` `expected_version` `idempotency_key` |

헬퍼: `storeDateQuery`(snake+date) · `storeMonthQuery`(**snake**+month) · `clockTodayQuery`(camel) ·
`attendanceExceptionQuery` · `storeRangeQuery`(snake+range)

⚠️ **`storeMonthQuery` 를 `/v1/attendance` 에 쓰지 않는다.** 그 헬퍼는 `store_id`(snake)를
내보내는데 이 엔드포인트는 `storeId`(camel)를 요구한다 — 이름이 맞아 보여서 가장 잘못
집어 들 helper 다. `/v1/attendance` 전용은 `attendanceMonthQuery` 다.

🔒 틀리면 **422** 인데 화면에는 *"불러오지 못했습니다"* 로만 보인다 — 원인이 가려진다.
`test/harness/test_feature_screen_param_parity.py` 가 레지스트리와 OpenAPI 를 대조한다.

### 5.2 라우트 이름 — 구 표면 키와 겹치면 안 된다

구 셸 `app/[surface]` 의 표면 키(`staff` `approvals` `owner` `store-onboarding` …)와
**같은 이름의 정적 라우트를 만들면 구 표면이 도달 불가**가 된다. 삭제가 아니라 **가림**이라
build·tsc·유닛이 전부 통과한다. `web/lib/surfaces.test.ts` 섀도잉 센서가 막는다.

→ 그래서 직원 홈은 `/staff` 가 아니라 **`/work`**, 승인함은 `/approvals` 가 아니라
**`/notifications/approvals`** 다.

> **2026-10-07 PLAN_70 개정.** 위 예시 키 중 `staff`·`approvals`·`store-onboarding` 은 PLAN_70 Phase 2 GS에서 구 `[surface]` 표면과 함께 삭제했다. 지금 `app/[surface]` 에 남은 키는 8개(`labor`·`monitoring`·`forecast`·`franchise`·`social`·`location`·`owner`·`hq`)이고, 같은 이름의 정적 라우트가 이 키를 가리면 안 된다는 규칙과 `web/lib/surfaces.test.ts` 섀도잉 센서는 그 8개에 대해 유지한다. 삭제한 키는 같은 파일의 `REMOVED_SURFACE_KEYS` 가 새 셸에서 다시 링크되지 않도록 지킨다.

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
- 🔴 **재사용 클래스의 레이아웃 모델을 확인하고 확장한다** (2026-08-17, `F3b`).
  `.gate-row` 는 **flex** 인데 거기에 `grid-template-columns`/`grid-column` 을 얹었다.
  둘 다 **조용히 무시**되어 행이 438px 로 부풀고 정정 폼이 x=89..454 로 **화면 밖에
  잘렸다**(375px 뷰포트). `overflow` 가 clip 이라 스크롤바도 안 생긴다 — 오른쪽이 그냥 없다.
  build·tsc·유닛 471·E2E 52 가 **전부 통과**했다. Playwright 는 잘린 요소도 조작할 수 있어
  `fill()`·`click()` 이 성립하기 때문이다.
- 🔒 **grid/flex 아이템의 기본 `min-width: auto` 를 잊지 않는다.** 넓은 자식(시각 입력 3열,
  버튼 3개 줄)이 트랙을 부풀려 **부모 카드째** 뷰포트를 넘어간다. 직원 표면은 375px 폰이
  기준 폭이라 여기서 바로 드러난다.
- ✅ **그래서 좁은 폭 검사를 눈이 아니라 수치로 한다**: 375px 로 줄이고
  `documentElement.scrollWidth - clientWidth` 와 **모든 자손의 `getBoundingClientRect().right`**
  를 뷰포트와 대조한다. `F3b` 의 결함은 이 대조로만 보였다.

### 5.6 오류 어휘 — 재시도가 통하는 실패와 통하지 않는 실패

BFF(`manager-bff.ts`)는 upstream 상태를 그대로 흘리지 않고 **재시도 가능 여부**와
**다음 안전 행동**으로 번역한다. `retryable` 는 `[429, 503]` 만 `true` 다.

⚠️ **문구는 `UPSTREAM_SAFE_ACTION` 표에 없으면 기본값 *"잠시 후 다시 조회해 주세요"* 로
떨어진다.** 즉 `retryable:false` 인데 본문은 재시도를 권하는 상태가 만들어진다 —
그 파일의 주석이 스스로 경고하는 모양이다(*"두 신호가 서로 반대를 가리키고, 사용자는
기계 판독용 플래그가 아니라 문구를 믿는다"*). **영구 실패를 새로 쓰기 시작할 때 표에 등재한다.**

| 상태 | 뜻 | 등재됨? | 화면이 말해야 하는 것 |
|---|---|---|---|
| 401 | 세션 만료 | ✅ | 재로그인 |
| 403 | 역할·매장 밖 | ✅ | 허용 범위 확인. **재시도 금지** |
| 404·410 | 사라진 자원 | ✅ | 목록에서 다시 선택 |
| **409** | **상태가 이미 바뀌었다**(버전 충돌 · 이미 접수된 요청) | 🔴 **미등재** | *"이미 접수/변경되었습니다 — 최신 상태를 확인해 주세요."* 재시도 금지 |
| **422** | 요청 자체가 틀렸다 | 🔴 **미등재** | 재시도로 낫지 않는다. 입력을 고치게 한다 |
| 503 + `featureFlag` | 기능 게이트 = **영구 차단** | ✅ (`featureGateError`) | 해제 조건. 재시도 금지 |
| 502·504 | 도달 실패·시간 초과 | — | 재시도 |

🔒 **409 를 "실패"로 그리지 않는다.** 근태 정정에서 409 는 *"같은 근태 행에 이미 열린
정정이 있다"* 는 **사실**이다(`OperationsConflict` → `record_conflict`). 사용자가 할 일은
재시도가 아니라 **이미 낸 요청을 기다리는 것**이다.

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

## 7. 화면별 상세 명세 — 착수 가능한 화면

§3 은 *"무엇에 붙이나"* 까지다. 실제로 붙이려면 **파라미터·본문·역할·오류·문구**가 더
필요하고, 그게 없어서 §0 의 오류가 났다. 여기는 화면을 짓기 **직전에** 읽는 명세다.

형식: **계약**(호출 표) · **화면** · **상태·문구** · **수락 기준**(E2E 가 고정하는 것) ·
**순수 판정**(유닛으로 고정할 함수).

> ⚠️ 이 절의 계약 표는 **2026-08-17 `app.openapi()` + 핸들러 원문**에서 뽑았다. 백엔드가
> 바뀌면 §3·§5.1 과 함께 같은 PR 에서 고친다(§8).

### 7.1 `F3b` 근태 이력·정정 신청 (직원) — ✅ *(2026-08-17 · `/work/attendance`)*

**계약**

| 목적 | 호출 | 파라미터/본문 | 역할 | 플래그 |
|---|---|---|---|---|
| 이력 | `GET /v1/attendance` | `storeId`(camel·UUID) · `month`(`YYYY-MM`, **필수**) · `staffId`(**보내지 않는다**) | `_READ_ROLES` — staff ✔ | 없음 |
| 정정 신청 | `POST /v1/attendance/corrections` | `storeId` `staffId` `originalAttendanceId` `proposedChange` `reason` `evidenceRefs` `idempotencyKey` (전부 camel) | `_LABOR_READ_ROLES` — staff ✔ | **`F04_ATTENDANCE_CORRECTIONS`** |
| 단건 조회 | `GET /v1/attendance/corrections/{id}` | 경로 | `_LABOR_READ_ROLES`, staff 는 **본인 것만** | `F04_…` |

🔒 **직원은 자기 것만 본다 — 백엔드가 강제한다.** `list_attendance` 는 `role=='staff'` 면
`staff_id` 를 **본인으로 덮어쓰고**, 남의 id 를 명시하면 403 이다. 그러니 화면은 `staffId` 를
**아예 보내지 않는다**. 보내도 무시되지만, 보내는 코드가 있으면 점주 화면에 재사용될 때
그 길로 샌다.

🔒 **`proposedChange` 는 최소 한 필드**가 있어야 한다(`actualIn` `actualOut` `breakMinutes`
`status` `absenceReason` 중). 빈 객체는 422. 시각은 **오프셋을 포함**해야 하고
`actualOut > actualIn` 이어야 한다.

🔒 **`originalAttendanceId` 는 실재하고 그 직원 것이어야 한다.** 아니면 422 다. 즉
**신청 버튼은 근태 행에서만 시작할 수 있다** — 빈 폼에서 날짜를 입력받는 형태는 성립하지 않는다.

🔴 **"내 정정 요청 목록" 엔드포인트는 없다** — 단건(`{id}`)뿐이다. 결과:
- 화면이 *정정함*을 약속하면 안 된다.
- 이미 열린 정정이 있는 행의 버튼을 **미리 잠글 수 없다.** 백엔드가 같은 근태 행에 열린
  (`pending`·`disputed`) 정정이 있으면 **409 `record_conflict`** 를 준다 → §5.6 대로
  **1급 결과**로 다룬다(실패가 아니라 "이미 접수됨").

**화면**
- 월 선택(기본 = 이번 달 KST) · 근태 행 목록(날짜·상태·근무/계획 시간·지각/조퇴 분) ·
  행마다 [정정 요청]
- 정정 폼: 출근·퇴근 시각 / 휴게(분) / 상태 / 사유(필수, 1–1000자)

**상태·문구**

| 상태 | 규칙 |
|---|---|
| 로딩 | "불러오는 중" |
| `unavailable` | 재시도 권유. **목록을 비우지 않는다** |
| `gated`(`F04` off) | 🔒 **이력은 계속 보인다** — 플래그는 정정에만 걸린다. 신청 버튼만 잠그고 해제 조건을 말한다 |
| 빈 달 | "이 달에는 기록이 없습니다" — 실패와 **다른 문구** |
| 409 | "이미 접수된 정정 요청이 있습니다." 재시도 권하지 않음 |

**수락 기준(E2E)** — 이력이 렌더된다 · 신청 폼이 제출되고 성공 문구가 뜬다 ·
**409 갈래가 "이미 접수" 로 보인다**(일반 오류 문구가 아니다) · 사유가 비면 제출 버튼이 잠긴다.

**순수 판정** `lib/attendance-history.ts` — `parseAttendanceList`(모르면 `null`) ·
`correctionDraftIssues`(제출 가능 여부) · `koreaMonth` · `koreaTimestamp` ·
`correctionRequestBody` · `correctionOutcome`. 유닛 23건.

**구현하며 추가된 것**
- **야간 근무는 명시 체크박스**다(`퇴근은 다음 날`). 퇴근 < 출근일 때 **자동으로 다음 날로
  넘기지 않는다** — 09:00→08:00 오타를 20:00 으로 읽고 넘기면 23시간 근무가 만들어지고,
  그건 급여로 이어진다. 야간이 흔한 업종(편의점·주점)이라 막기만 해서도 안 된다.
- BFF `UPSTREAM_SAFE_ACTION` 에 **409·422 를 등재**했다(§5.6). 없으면 기본 문구가
  *"잠시 후 다시 조회"* 라 `retryable:false` 와 정반대 신호가 나간다.
- `attendanceMonthQuery` 신설 — `storeMonthQuery`(snake)와 **이름이 닮아 가장 잘못 집어 들
  헬퍼**다. 이쪽은 camel `storeId` 다.

### 7.2 `F3a` 더보기 (직원 항해) — ✅ *(2026-08-17 · `/work/more`)*

**계약** 없음. 순수 nav.

**화면** `/work` 아래 직원 화면 링크 + 현재 위치 표시. `StaffShell` 하단 탭.

🔒 **점주 표면으로 가는 링크를 두지 않는다** (`_설계브리프` §6-1). 셸을 나눈 이유가
그것이다 — 링크가 애초에 생기지 않게 한다.

**수락 기준** 각 링크가 실재 라우트로 가고 404 가 아니다. ⚠️ 링크 검증은 **키 존재 검사가
아니라 목적지 검사**여야 한다(과거 F02 가 매출 대시보드를 가리킨 적이 있다).

**구현** `lib/staff-nav.ts`(목적지 단일 출처) + `StaffShell` 하단 탭 3개. 센서
`lib/staff-nav.test.ts` 가 ①라우트 실재 ②**그 화면인지**(제목 문자열) ③점주 표면·구
`[surface]` 키로 나가지 않는지를 본다. 근무표는 링크가 아니라 **`staffPending` 사유**로 그린다.

> **2026-10-08 PLAN_70 개정.** 근무표는 2026-08-17 에 링크로 승격되었고, 위 `staffPending` 은 삭제했다. 공석 지원·철회는 `/work/vacancies/[vacancyId]` 화면이 맡는다.

### 7.3 `F3c` 내 계정·소속 (직원) — ✅ *(2026-08-17 · `/work/account`)*

**계약**

| 목적 | 호출 | 파라미터 | 역할 |
|---|---|---|---|
| 내 소속 | `GET /v1/control/memberships` | 없음 | 역할 게이트 없음. **활성 멤버십 필수** |
| 매장 이름 | `GET /v1/stores` | 없음 | 같음 |

🔒 **`memberships` 는 `role = 호출자의 현재 역할` 로 걸러 돌려준다.** 그래서 이 화면은
*"내 (현재 역할) 소속"* 이지 *"내 모든 소속"* 이 아니다. 직원에게는 그것이 정확히 맞다.
같은 이유로 **역할 전환은 만들 수 없다**(§3 E그룹 `E5f` 주석).

⚠️ **활성 멤버십이 없으면 403** 이다(`_active_memberships` 가 `PermissionDenied`). 빈 목록이
아니다 — "아직 매장에 배정되지 않았습니다" 로 그리고, 장애와 구분한다.

**화면** 이름·역할 · 소속 매장 목록 · 로그아웃.

**수락 기준** 소속 1건 이상이면 매장명이 보인다 · 403 갈래가 "배정되지 않음" 으로 보인다.

**구현하며 드러난 것**
- 🔴 **로그아웃이 앱 전체에 없었다.** `/auth/` 에는 `callback`·`confirm` 뿐이었다.
  `/auth/signout` 을 **POST 전용**으로 신설했다 — GET 링크면 남의 사이트 `<img>` 하나로
  로그아웃당한다. Supabase `signOut()` + **E2E 세션 쿠키 삭제**를 함께 한다. 후자를 빼면
  `E2E_MOCK` 환경에서 세션이 살아남아 **로그아웃이 아무 일도 하지 않는다**(실측: 삭제 후
  `/api/stores` 가 401 로 바뀐다).
- 🔒 **이름을 그리지 않는다.** 지금 신원에 이름 클레임이 없다(`VerifiedIdentity` =
  `actorId`·`tenantId`·`role`). 셸의 `name` 은 id 첫 글자라 "이름: 5" 가 된다 —
  `shell-identity` 가 세운 *"이름을 지어내지 않는다"* 를 그대로 따른다.
- 소속 행에 **역할을 반복하지 않는다.** 목록이 현재 역할만 담아 값이 매 행 같고, 백엔드
  원문(`staff`)이라 카드의 한국어 표기(`직원`)와 어긋나 보인다.

### 7.4 `F4` 사고 접수 (직원) — 🟠 **`PLAN_50` Phase 3 이 소유한다**

**계약** `POST /v1/incidents` · 플래그 **`F09_INCIDENTS`** · 역할 `_REPORT_ROLES` — **staff 포함** ✔

본문: `storeId*` `incidentType*` `sourceRef*` `redactedSummaryRef*` `startedAt*` `nextCheckAt*`
`currentDanger` `majorOperationalImpact` `facts`

🔴 **여기서 판단을 두 번 뒤집었다. 그 기록을 남긴다.**

1. 첫 판: *"`sourceRef`·`redactedSummaryRef` 를 직원이 입력할 수 없다 → 선결 필요"*.
   **"참조"라는 이름만 보고 해석(resolve)이 필요하다고 가정**했다.
2. 둘째 판: 코드를 읽으니 둘 다 **패턴만 검사**하는 문자열이었다(FK·존재 검사 없음).
   그래서 *"막히지 않았다. 구조화 접수로 하면 된다"* 로 뒤집었다.
3. **셋째 판(정본)**: 그것도 틀렸다. `redacted:` 접두사는 *"텍스트를 쓰지 마라"* 가 아니라
   **"정제한 요약을 어딘가 두고 그 주소를 달라"** 는 뜻인데, **그 저장소가 레포에 0건**
   이었다. 에이전트 경로마저 `f"redacted:{dedupe_key}"` 로 dangling ref 를 만든다
   (`incidents.py:607`). 즉 지금 F09 는 **사고가 무엇인지 아무도 모른다** — 직원 접수뿐
   아니라 에이전트가 만든 사고도 그렇다. 점주가 보는 것은 유형 6종 이름과 심각도뿐이다.

→ **미구현 의존을 완료된 설계 결정으로 읽은 것**이 2번의 오류다. 관찰(참조만 받는다)은
맞았고 해석이 틀렸다. **"설계가 그렇게 돼 있다"고 말하기 전에, 그 설계를 이행하는 코드가
실재하는지 센다.**

**따라서**: 저장소는 [`PLAN_50`](../plans/PLAN_50_redacted_summary_store.md) 이 소유하고
(Phase 1 완료 — `POST /v1/redacted-summaries`), `F4` 화면은 그 계획의 **Phase 3** 이다.
같은 결함이 `F08` 고객 문의 인입에도 있다(`redactedBodyRef`·`rawQuarantineRef`) — 국소
수정이 아니라 공용 저장소로 세운 이유다.

**수락 기준** 접수 성공 시 사고 id 를 보여 준다 · **PII 거부 갈래에서 입력이 지워지지
않는다** · `F09` off 갈래는 **영구 차단** 문구.

### 7.5 `E0` 매장 스위처 (점주) — ✅ *(2026-08-17 · 앱 셸 상시)*

**설계 정본** 스토리보드 `E0` *"매장 스위처 · 컨텍스트 전환"* (`42` §1.1·§3).
목적 그대로 인용: *"다점포 운영자의 1순위 조작. 업장별 CLAIM 상태를 배지로 함께 보여
**왜 이 매장은 기능이 잠겨 있는지**를 전환 시점에 바로 알게 한다."*

**계약**

| 목적 | 호출 | 비고 |
|---|---|---|
| 매장 목록 | `GET /v1/stores` | 파라미터 없음. `{items:[{id,name,biz_type,region}], default_store_id}` |
| 게이트 상태 | `GET /v1/me/entitlements?storeId=` | camel. 전환 **시점에** 재평가 |

- `hq_admin` 은 테넌트 전 매장, 그 외는 **활성 멤버십 매장만**(`_active_memberships`).
- `default_store_id` 는 **접근 가능할 때만** 채워진다(아니면 `null`).

**설계에서 그대로 가져오는 것**
- 🔒 **잠긴 매장을 숨기지 않는다** — 설계의 *"미등록·진행 중 업장도 목록에 남긴다 —
  숨기면 사용자가 진행 상황을 잃는다"*. 테크트리 원칙과 같다.
- 🔒 **전환하면 운영·매장 화면의 데이터가 함께 바뀐다**는 것을 화면이 말한다.
- 상태 배지를 매장 이름 옆에 단다.

🔴 **설계에서 빼는 것 (D10 소멸 · 2026-08-16)**

| 스토리보드 원문 | 왜 빼나 |
|---|---|
| `○ 성수카페 [CONSENT_PENDING] 명의자 동의 대기 중 (김명의)` | **명의자 동의 플로우 전체가 소멸**(`31` §2.3). 그리면 폐기한 흐름이 되살아난다 |
| `○ 이태원지점 [등록 충돌] → C7b` | **[R6] 소멸** — `canonical_key UNIQUE` 를 만들지 않기로 해(D3) 경합할 희소 자원이 없다. 등록 충돌이라는 사건이 발생하지 않는다 |
| `+ 업장 추가 등록 → C4` | `C4`(타 명의 동의 요청) 소멸. 추가 등록은 `/onboarding` 으로 보낸다 |

⚠️ **`GET /v1/me/stores (Claim 상태 포함)`** 은 설계가 적은 API 지만 **그 경로는 없다**.
실재하는 것은 `GET /v1/stores` 이고 Claim 상태를 주지 않는다. 배지는
`/v1/me/entitlements` 의 게이트 상태로 대신한다 — **설계서의 API 이름을 그대로 믿지 않는다**(§5 절차 1).

**화면** 좌측 레일 상단(`AppShell`)의 매장 선택. 설계의 PC 레이아웃
(`pcShell` → `<div class="storepick">{매장} ▾ {배지}</div>`)과 같은 자리다.

🔒 **선택은 쿠키로 남긴다.** 설계가 *"로컬: 마지막 선택 매장 persist"* 를 명시한다.
화면 상태로만 들면 새로고침·딥링크에서 사라지고, 점주 화면 전부가 `storeId` 로 조회하므로
그때마다 기본 매장으로 되돌아간다.

**상태·문구** 매장 0건 = "등록된 매장이 없습니다"(온보딩으로) · 1건 = 스위처를 **감추지
않고** 이름만 보여준다(설계의 "숨기지 않는다") · 403 = 배정 문제.

### 7.6 `G2` 오류·예외 바운더리 — ✅ *(2026-08-17 · 전역)*

🔴 **짓고 보니 새 화면이 아니라 기존 결함이었다.** `decideOpsLoad` 가 401·403·404·409·422·
5xx 를 전부 `unavailable` 하나로 접었고 `DeepSurfaceState` 가 그 하나에 *"잠시 후 다시
시도해 주세요"* 를 붙이고 있었다 — **기능 5+ 여섯 화면 전부에서.** 판정은 이제
`lib/error-surface.ts` 한 곳이 한다(7종 → 색조 3종).

⚠️ `DeepSurfaceState` 는 **어떤 테스트에서도 렌더된 적이 없었다.** vitest 가 node 환경이라
렌더 테스트가 없고 E2E 는 그 상태에 도달할 방법이 없었다. `error:*` 갈래를 새로 만들어
실제로 렌더한다 — 픽스처는 완성된 판정이 아니라 **HTTP 결과**를 돌려주므로 분류는 실제
코드가 한다.

**계약** 없음(전역). 판정 입력은 BFF 응답의 `code`·`retryable`·`featureFlag`(§5.6).

🔒 **`403 FEATURE_LOCKED` 는 설계상 반드시 발생한다** — 게이트가 잠긴 기능을 사용자가
누를 수 있기 때문이다. 이것은 버그 화면이 아니라 **정상 경로**다.

**화면** 3갈래: 영구 차단(해제 조건) · 일시 장애(재시도) · 권한 없음(범위 확인).
🔒 **셋을 같은 화면으로 그리지 않는다.**

### 7.7 `B1a` 약관·개인정보 동의 — ✅ *(2026-08-17 · `/consent-terms`)*

**계약** `POST /v1/control/consents` · 본문 `subjectId* purpose* channel* version* status*` · 플래그 없음

🔒 **`subjectId` 는 본인이다.** 철회(`revoke`)가 `subject_id == actor_id` 를 요구하므로
(§0), 등록도 본인 기준으로 맞춰야 나중에 철회가 성립한다.

**화면** OAuth 직후 1회. 필수/선택 분리, 필수 미동의 시 진행 차단.

⚠️ 문구·범위는 **개발 결정사항이 아니다**(`PLAN_25` W0.4). 확정 문안을 받아 붙인다.

### 7.8 `C3` 워크스페이스 설정 — 🟡 **흡수됨, 짓지 않는다** *(2026-08-17 판정)*

**계약** `POST /v1/onboarding/workspaces/provisional` (본문 없음 · 플래그 없음).

🔴 **엔드포인트가 있다고 화면이 성립하는 것은 아니다.** 짓기 전에 셋을 확인했고, 셋 다
이 화면을 지울 근거였다:

| 설계가 요구한 것 | 실제 |
|---|---|
| *"체험 워크스페이스 이어서 사용(권장)"* | **이미 자동이다.** OAuth 콜백이 `workspaces/provisional` 을 부른다(`lib/onboarding-bootstrap.ts`). 사용자가 고를 것이 없다 |
| *"새 워크스페이스 만들기"* | **백엔드가 없다.** `provision()` 은 사용자당 **멱등**이라 언제 불러도 기존 테넌트를 돌려준다. 두 번째 워크스페이스를 만드는 경로가 존재하지 않는다 |
| *"다음 — 사업체 인증하기 → `C2`"* | [D10] 으로 **소멸** |
| `POST /v1/onboarding/groups` | 경로가 **없다**(OpenAPI 169 대조) |

남는 것은 *"워크스페이스가 만들어졌고 데이터는 보관된다"* 는 **고지**뿐인데, 그것은
`/onboarding/intro` 가 이미 한다 — 법적 disclaimer 까지 포함해서(`31` §1.1 [C3-a]).

🔒 **선택지가 하나뿐인 선택 화면을 만들지 않는다.** 만들면 사용자는 무언가 고른 줄 알고,
우리는 고르게 한 적 없는 것을 고른 것으로 기록한다. 그래서 `C3` 은 ⬜ 가 아니라 **🟡
(다른 화면 안에 압축)** 이다 — 미룬 것이 아니라 **끝난 것**이다.

### 7.9 `C7a` 업장 Item 상세 — ✅ *(2026-08-17 · `/onboarding/stores/[storeId]`)*

**계약** `GET /v1/onboarding/stores` 의 항목을 상세로 편다(전용 단건 없음).
지금 보드 카드는 **클릭해도 갈 곳이 없다**.

### 7.10 `E5f` 계정 — ✅ *(2026-08-17 · `/settings/account`)*

§7.3 과 같은 계약. **전환 UI 를 만들지 않는다** — §3 E그룹 주석.

### 7.11 착수 불가 화면이 필요로 하는 것 (요약)

| 화면 | 없는 것 |
|---|---|
| `F3` 직원 근무표 | **직원 범위 읽기 엔드포인트** (`GET /v1/schedules/me` 류). 권한 완화가 아니다 |
| `F0` 초대 수락 | 초대 토큰 발급·수락 엔드포인트 + [R3] 거부 시 상태 전이 정책 |
| `E5e` 알림 설정 | 알림 채널·수신 설정 저장소 |
| `G3` 고객지원 | 문의 접수 엔드포인트 |
| `C8a` 체험 데이터 복원 | `71` P3 보존·이전 정책 |

---

## 8. 이 문서를 갱신하는 규칙

- 화면을 구현하면 §3 표의 **상태만** 바꾼다. 인벤토리 행을 지우지 않는다.
- 새 화면이 필요하면 **스토리보드에 ID 를 먼저 받는다**(`/store/incidents` 가 그걸
  안 해서 지금 ID 가 없다).
- 백엔드 엔드포인트가 바뀌면 §3 의 해당 행 · §5.1 표 · **§7 의 계약 표**를 같은 PR 에서 고친다.
- ⚠️ **스토리보드를 근거로 인용할 때는 D10 소멸 16장을 먼저 확인한다**(§2).
- 🔒 **착수 표시(🟢/🟠)를 바꿀 때는 §4 의 정의를 다시 읽는다** — "엔드포인트가 있다"가
  아니라 **"그 역할이 부를 수 있고 필요한 id 를 얻을 경로가 있다"** 이다. `F3` 을 그렇게 한 번 틀렸다.
- 화면을 착수하기 **전에** §7 의 해당 절을 연다. §7 에 절이 없으면 **먼저 쓴다** —
  쓰는 과정에서 `F3`·`E5f` 두 건이 잡혔다.
