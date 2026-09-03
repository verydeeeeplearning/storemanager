# Implementation Plan: 점검 현황의 **쓰는 쪽** — 사진 제출 경로 + 자동배정 신호

**Status**: In Progress — **Phase 1~4 Complete (2026-08-25)** · 사용자 결정 D1·D2 확정 · 잔여 = Phase 5(자동배정 신호) · Phase 6(시드 이관) · 묶음 종료 clean full `pytest`
**Started**: 2026-08-25
**Last Updated**: 2026-08-25
**선행**: `PLAN_56`(화면 정보밀도 — Phase 1~8 Complete) · `PLAN_02`(업로드 드라이버) · `PLAN_03`(사진 수신 use case)
**대상 브랜치**: `demo/cheongsolro9`

**CRITICAL INSTRUCTIONS**: 각 Phase 종료 시 ① 체크박스 갱신 ② 품질게이트 명령 실행
③ 전 항목 통과 확인 ④ Last Updated 갱신 ⑤ Notes 에 배운 것 기록 ⑥ 그 다음에만 진행.
게이트를 건너뛰거나 실패한 채로 진행하지 않는다.

---

## 0. 왜 하는가 — 시연 화면이 **없는 기능 둘을 말하고 있다**

`PLAN_56` Phase 8 후속으로 `/ops/checklist-status` 의 빈 카드를 채우다가, 그 화면이
**제품에 없는 것 둘을 주장하고 있다**는 것이 드러났다(실측 2026-08-25).

| 화면이 말하는 것 | 실제 |
|---|---|
| `자동 처리된 것` — *"자동으로 처리된 것도 그대로 보여줍니다"* | `tasks.filter(t => t.overdue)` — **그냥 기한 지난 업무**다. 봉투에 자동처리 신호가 **아예 없다**(`tasks` 키 = `id·title·status·assignee_id·due_at·evidence_ref`) |
| `체크 판정` + *"사진 판독이 모호한 항목은 재확인으로 올립니다"* | `manual_checks` 를 **쓰는 production 코드가 0건**. 지금 화면의 5행은 **시드가 넣은 것**이다 |

🔴 **첫째가 특히 위험하다.** 이 제품의 서사는 *"제안만 하고 실행하지 않는다"* 인데,
화면이 근거 없이 **"에이전트가 자동으로 처리했다"** 고 말한다. 시연에서 그 문장을
설명하려는 순간 뒷받침할 것이 없다.

⚠️ 이 둘은 새 진단이 아니다. `docs/biz/청솔로9_미팅_20260822/14_업무묶음_구현진단.md`
가 이미 🔴/높음 으로 적어 뒀다 — *"읽는 쪽만 있고 **쓰는 쪽이 통째로 없다**"*.
이 계획은 그 진단의 **집행**이다.

### 🥇 좋은 소식 — 대부분이 이미 만들어져 있고 **호출자만 0건**이다

| 조각 | 상태 | 호출자 |
|---|---|---|
| `src/infrastructure/drivers/web_upload.py` | 완성 (매직링크 검증 · sha256 키 · 매직바이트 whitelist · 마크업 거부 · 크기 상한) | **0건** |
| `src/application/use_cases/receive_manual_photo.py` | 완성 (append-only insert · RLS scope) | **0건** |
| `manual_checks` 표 + 읽는 쪽(`operations.py` 집계) | 동작 | 정상 |
| `build_storage_adapter()` | 동작 (지식 업로드가 쓰고 있다) | 2곳 |
| `exe01` context sensor | `manual_checks` 를 사실로 읽는다 | 정상 |

⇒ **B 는 새로 짓는 것이 아니라 배선이다.** 이 레포가 반복해 온 모양이다
([[readers-without-a-writer]] 세 번째 얼굴 — *"쓰는 함수는 있는데 부르는 곳이 0건"*).

### 사용자 결정 (2026-08-25)

| # | 질문 | 결정 |
|---|---|---|
| D1 | `자동 처리된 것` 구획 | **백엔드에 자동배정 신호를 만든다** (라벨만 바꾸지 않는다) |
| D2 | 체크 제출 경로 | **직원 사진 제출 경로를 만든다** (시드로 두지 않는다) |

---

## 1. Overview

### Feature Description

**Track A — 자동배정 신호.** 기한을 넘긴 업무를 *정책이 허용할 때만* 자동 재배정하고,
그 사실을 봉투에 실어 화면이 **진짜를 말하게** 한다. 자동배정은 집행이므로 위임 정책
(`tenant_policies`)이 소유하고, 허용되지 않으면 **제안으로 남는다**.

**Track B — 직원 사진 제출.** 직원이 `/work` 에서 점검 사진을 올리면
`web_upload` → `receive_manual_photo` → `manual_checks(status='received')` 로 착지하고,
점주가 `/ops/checklist-status` 에서 **판정**(통과·재확인·미이행)한다.

### Success Criteria

- [ ] `자동 처리된 것` 이 그리는 행이 **실제로 자동배정된 것**이다 (기한 초과 ≠ 자동배정)
- [ ] 자동배정이 **위임 정책에 걸린다** — 정책이 없으면 0건이고 화면이 그 이유를 말한다
- [ ] 직원이 사진을 올리면 실 DB `manual_checks` 에 행이 생긴다 (E2E 로 관통 확인)
- [ ] 점주가 판정하면 `status` 가 바뀌고 점검 현황이 그것을 그린다
- [ ] 화면 문구가 **있는 기능만** 말한다 (자동 판독이 없으면 그렇게 말하지 않는다)
- [ ] 시연 시드가 *제품 경로*로 데이터를 만든다 (raw INSERT 를 걷어낸다)

### 범위 밖 (명시)

- 🔒 **사진 자동 판독(vision).** `exe01` 이 사진을 읽어 판정을 **제안**하는 것은 별개
  workstream 이다. 그전까지 화면은 *"판독"* 을 말하지 않는다 — 없는 기능을 말하지 않는
  것이 이 계획의 요점이므로, 여기서 그 문구를 되살리면 자기모순이다.
- 🔒 직원 푸시 알림 (PLAN_49 §0.2 로 포기된 범위).

---

## 2. Architecture Decisions (Clean Architecture)

### Layer Mapping

| Layer | Components | Responsibility |
|---|---|---|
| Domain | `manual_check_judgment.py`(값객체·전이) · `task_auto_assignment.py`(도메인 서비스) | 판정 어휘와 전이 · 자동배정 **자격 판정**(누가·왜) |
| Application | `judge_manual_check` · `auto_assign_overdue_tasks` use case | 포트만 의존. 정책 조회 → 자격 판정 → 상태 쓰기 |
| Infrastructure | `api/operations.py` 라우트 3종 · `web_upload` 배선 · composition | 업로드·인증·RLS·봉투 |
| Presentation | `/work` 제출 UI · `ChecklistJudgmentBoard` 판정 버튼 | 입출력 번역만 |

### Key Decisions

| 결정 | 근거 | 대가 |
|---|---|---|
| 제출은 `received` 로 착지, 판정은 **사람이** | 제품 서사가 propose-only 다. 자동 판정을 먼저 만들면 그 서사와 또 어긋난다 | 점주 손이 한 번 더 간다 — 대신 화면 문구가 참이 된다 |
| 자동배정은 **위임 정책 게이트** 뒤 | 집행이다. 게이트 없이 만들면 `자동 처리` 라는 말이 다시 근거를 잃는다 | 정책 미설정 테넌트는 0건 — 화면이 이유를 말해야 한다 |
| `manual_checks` 는 **append-only 유지** | 감사 대상 증빙이다. 판정은 별도 열/행으로 남긴다 | 상태 전이를 표현할 자리를 따로 만들어야 한다 |
| 시드를 **제품 경로로** 바꾼다 | raw INSERT 는 reader 가 요구하는 모양을 보장하지 않는다(이 레포의 반복 결함) | 시드가 API 에 의존 — 이미 다른 시드가 그렇다 |

⚠️ **append-only 와 판정은 정면으로 부딪힌다.** `receive_manual_photo` 의 docstring 이
*"insert만 한다(append-only, 진단 §D-3)"* 라고 못박고 있다. Phase 2 의 첫 일은
**판정을 어디에 적을지**를 정하는 것이다 — `status` 를 UPDATE 하면 그 계약을 깨뜨린다.
후보: ① 판정 전용 표(`manual_check_judgments`) ② `manual_checks` 에 판정 행 append +
최신본 조회. 계약을 깨는 쪽은 **선택지가 아니다**.

---

## 3. Dependencies

### Required Before Starting
- [ ] `build_storage_adapter()` 가 로컬에서 실제로 동작하는지 확인 (지식 업로드 경로로 검증)
- [ ] 매직링크 토큰 검증기(`TokenVerifier`)의 실 구현 위치 확인 — `web_upload` 가 seam 으로만 받는다
- [ ] 위임 정책(`tenant_policies`)에 자동배정 항목이 표현 가능한지 확인

### External Dependencies
- 없음 (신규 패키지 없음)

---

## 4. Test Strategy

**TDD 원칙**: 테스트를 **먼저** 쓴다. 이 계획은 특히 그렇다 — 여기서 고치는 결함들이
전부 *"테스트가 실물과 다른 값을 만들어 초록이었다"* 였다.

| Test Type | Coverage Target | Purpose |
|---|---|---|
| Unit (domain) | ≥90% | 판정 전이 · 자동배정 자격 |
| Unit (web) | 소비자 전수 | **백엔드 봉투에서 출발**하는 렌더 테스트(픽스처 손작성 금지) |
| Integration (PG) | 핵심 경로 | RLS · append-only · 멱등 |
| E2E (`e2e/live`) | 관통 1개 | 직원 제출 → 점주 판정 → 화면 |
| Demo E2E | 화면 진술 | 화면이 **있는 기능만** 말하는지 |

🔒 **모든 새 센서는 뮤테이션으로 확인한다.** 이 세션에서만 거짓 초록을 3번 봤다.

---

## 5. Implementation Phases

### Phase 1: 거짓말부터 멈춘다 (**즉시 · 시연 안전판**)
**Goal**: Track A·B 가 끝나기 전까지 화면이 없는 기능을 말하지 않는다
**Status**: ✅ **Complete (2026-08-25)**

#### RED
- [x] 1.1 데모 E2E: 이름표(제목·캡션·열)가 **자동배정 신호 없이는** `자동` 을 쓰지 않는다
- [x] 1.2 웹 유닛: 같은 단언 + *"사진 판독"* 부재

#### GREEN
- [x] 1.3 `ChecklistJudgmentBoard` — `자동 처리된 것` → **`기한이 지난 업무`**
      (제목·빈 상태·캡션·열 이름·내부 변수명까지. 변수명 `autoAssigned` 가 문구를 끌고 다녔다)
- [x] 1.4 *"사진 판독이 모호한 항목은…"* → **판정 어휘 설명**
      (*"판정은 통과·재확인·미이행 세 갈래입니다. 모호한 것은 통과로 접지 않고 재확인으로 남습니다."*)
- [x] 1.4b 하단 문구를 **참인 부정문**으로:
      *"기한이 지난 업무는 자동으로 처리하지 않고 여기에 그대로 올립니다 — 무엇을 할지는 점주가 정합니다."*

#### REFACTOR
- [x] 1.5 `14_업무묶음_구현진단.md` 4행 정정 — 2행 ✅ 해소, 1행 *"화면은 찼지만 경로는 없다"* 로,
      1행(UUID·영문 상태) ✅ 해소(PLAN_56 Phase 8)

#### Quality Gate
- [x] `pnpm typecheck` 통과 · 웹 유닛 **1851 passed** · `e2e:demo` **132 passed** · `e2e:test` **134 passed**
- [x] 캡처 재생성 15 passed + **그림을 눈으로 열어 확인**
- [x] 뮤테이션 **2건 CAUGHT** — 제목을 되돌리자 웹 유닛이, 캡션을 되돌리자 데모 E2E 가 발화

#### 배운 것
- 🔴 **프로즈를 정규식으로 지키려다 내 문장에 걸렸다.** 처음 센서는 본문 전체에서
  `/자동\s*(으로\s*)?처리/` 를 금지했는데, 새로 넣은 **부정문**(*"자동으로 처리하지 않고"*)이
  그대로 걸렸다 — 문자열 검사는 긍정과 부정을 가르지 못한다. 그 부정문은 **참이고 유용**하므로
  지울 이유가 없다. ⇒ **자료에 이름을 붙이는 자리**(제목·캡션·열 이름)만 검사한다.
  거짓 주장은 정확히 거기에 살았다([[grep-shaped-conclusions]]).
- 🔴 **양성 대조가 없었으면 데모 센서는 조용히 통과했다.** `page.locator('main')` 으로 잡았는데
  **이 셸에는 `<main>` 이 없다**(`AppShell` 은 `.pos-content`). 이름표를 **0개** 골랐고,
  `toBeGreaterThan(4)` 한 줄이 그것을 *"검사할 이름표를 못 골랐다"* 로 터뜨렸다.
- ⚠️ **이름을 바꾸면 이름으로 붙잡는 스위트가 낡는다.** 웹 유닛은 고쳤는데 데모 spec 의
  `getByRole('table', { name: '자동으로 처리된 항목' })` 를 놓쳐 **무관해 보이는 테스트 하나가
  같이 빨개졌다**([[redesign-goes-stale-in-three-suites]]).

---

### Phase 2: 판정을 **어디에 적을지** 정하고 도메인을 만든다 ✅
**Goal**: append-only 를 깨지 않는 판정 계약
**Status**: ✅ **Complete (2026-08-25)**

#### RED
- [x] 2.1 도메인 유닛 — 판정 전이(`received → PASS|INVALID|FAIL`), 되돌림 금지, 미지 값 거부
- [x] 2.2 통합(PG) — 판정을 적어도 **원본 증빙이 남는다**(append-only 유지 확인)

#### GREEN
- [x] 2.3 값객체·전이표 + 저장 모양 — **②(별도 표)** 를 골랐다.
  `src/domain/value_objects/manual_check.py` + 마이그레이션 `0092_manual_check_judgments.sql`.
  🔒 증빙을 UPDATE 하면 *"원래 무엇이 제출됐나"* 가 사라진다. 판정은 나중에·다른 사람이·
  여러 번 붙으므로 **로그로 쌓는다**.
  🥇 전이표를 손으로 나열하지 않는다 — `received` 행은 `frozenset(ManualCheckJudgment)` 로
  파생한다([[sync-list-cannot-count-itself]]).
- [x] 2.4 use case(`judge_manual_check_evidence`) + 봉투 합류. `ports` 표면 변경 없음 —
  기존 `StateRepository`/`TenantScope` 로 충분했다(§5 의 단일 PR 동기화 대상 아님).

#### Quality Gate
- [x] 도메인 유닛 **19 passed** · 통합 `test_manual_check_judgment_pg.py` **9 passed** ·
  `ruff` · `mypy src` (452 files) 통과
- [x] Clean Arch 경계 센서 통과 (`test/harness` 전체)
- [ ] ⚠️ **전체 `pytest` 는 묶음 종료 시 한 번** — 계약 변경이므로 필요하나, Phase 마다
  16~20분을 반복하지 않는다([[focused-tests-not-full-suite]]). Phase 6 게이트에서 잰다.

#### 배운 것
- 🔴 **`GRANT` 은 그때 있던 표에만 걸린다.** `0002_rls.sql` 의 일괄 GRANT 가 새 표를 덮지
  않아 `permission denied` 가 났다. 그것을 고치는 김에 **append-only 를 권한으로 강제**했다
  (`GRANT SELECT, INSERT` — UPDATE·DELETE 를 주지 않는다). 주석은 지키지 못하는 것을
  권한은 지킨다.
- 🔴 **타입이 제품을 막고 있었다.** `manual_checks.submitted_by` 만 `uuid` 였다 —
  `staff_tasks.assignee_id`·`tenant_memberships.user_id`·`attendance_records.staff_id` 는
  전부 `text` 다. *"쓰는 쪽이 없다"* 위에 **"쓰려고 해도 안 들어간다"** 가 한 겹 더 있었고,
  배선을 붙이는 순간에야 드러났다.
- 🔴 **격리 목록에 42개 표가 빠져 있었다.** `test/conftest.py` 의 `_DB_TABLES` 를
  `pg_tables` 와 **양방향** 대조하는 센서를 신설했다 — 한 방향만 보면 *"목록에 있는데
  표가 없다"* 와 *"표가 있는데 목록에 없다"* 중 하나가 조용하다.

---

### Phase 3: 직원 사진 제출 배선 (Track B ①) ✅
**Goal**: 고아 조각 둘을 라우트에 꽂는다
**Status**: ✅ **Complete (2026-08-25)**

#### RED
- [x] 3.1 통합 — `POST` 로 사진을 올리면 `manual_checks` 에 **행이 생긴다**(데이터로 확인)
- [x] 3.2 보안 — 타 테넌트 store_id · 위장 확장자 · 크기 초과가 각각 **다른 이유로** 거부
- [x] 3.3 🥇 **호출자 센서** — `test/harness/test_manual_check_write_path_is_wired.py`
  (AST 로 import·호출을 센다 + **양성 대조** — 존재하지 않는 이름에 빈 목록이 나오는지와
  실재하는 이름에 나오는지를 함께 본다)
- [x] 3.3b 🔴 **KST 자정 경계 3건** — 계획에 없던 항목이다.
  `test_clock_injection_hygiene` 가 주입 시계 우회를 잡았는데, 그 상태에서는 경계 테스트를
  **쓸 수조차 없었다**(시각을 세울 수 없다). 고친 뒤 UTC 15:00 앞뒤 1초 + 일치구간
  양성대조를 세웠다([[timezone-boundary-defects]])
      (지금은 0이고, 그것이 이 Phase 의 RED 다 · [[register-gaps-as-sensors]])

#### GREEN
- [x] 3.4 라우트 `POST /v1/operations/manual-checks` + BFF `/api/manual-checks` +
  composition 배선(`storage` 를 `PostgresOperationsService` 로 주입)
- [x] 3.5 직원 `/work` 제출 UI — `ManualCheckSubmit` 을 `StaffToday` 가 그린다
  (⚠️ `.actions` 를 쓰지 않는다 — 920px 이하에서 그것은 `position: fixed` 바닥 바이고,
  이 화면에는 출퇴근 버튼이 이미 그 자리를 쓴다)

#### Quality Gate
- [x] 통합 `test_manual_check_submission_pg.py` **16 passed** · 호출자 센서 **3 passed** ·
  웹 유닛 **6 passed** · `pnpm typecheck` 통과
- [x] 뮤테이션 2건 CAUGHT — 청크 인코딩 제거 → `RangeError`(웹 유닛 1건만 발화) ·
  시계 우회 복원 → 경계 테스트 + 위생 센서 동시 발화
- [ ] ⚠️ 전체 `pytest` · `pytest -m security` 는 Phase 6 게이트에서 한 번

---

### Phase 4: 점주 판정 (Track B ②) ✅
**Goal**: 점검 현황에서 판정하면 화면이 바뀐다
**Status**: ✅ **Complete (2026-08-25)**

#### RED
- [x] 4.1 통합 — 판정 API 가 역할을 강제한다(직원은 자기 제출을 판정할 수 없다)
      ⚠️ 대조 호출을 단언의 일부로 (`own.status !== foreign.status` — [[4xx-without-reaching-authz]])
- [x] 4.2 웹 유닛 — **봉투에서 출발**해 판정 버튼이 상태를 바꾼다
  (`parseChecklistBoard` 로 만든 board 로 그린다 — 손으로 적은 픽스처가 아니라)
- [x] 4.2b 도메인 센서 — 전이 그래프를 **실제로 걸어** *"한 증빙에 같은 판정이 두 번 붙지
  못한다"* 를 고정한다. 웹 멱등키가 이 사실 위에 서 있다.

#### GREEN
- [x] 4.3 판정 라우트 `POST /v1/operations/manual-checks/{check_id}/judge` + BFF +
  `ChecklistJudgmentBoard` 의 `판정하기` 열(`judgeable` 이 참일 때만 선다)

#### Quality Gate
- [x] 통합 **9 passed** · 웹 유닛 **1874 passed / 5 skipped**(+18) · `pnpm typecheck` 통과
- [x] 뮤테이션 2건 CAUGHT — 난수 멱등키 복원(웹 유닛 1건) · `judgeable` 기본값 뒤집기(2건)
- [ ] ⚠️ 전체 `pytest` · 데모 E2E 는 Phase 6 게이트에서 한 번

#### 배운 것
- 🔴 **주석이 코드보다 앞서 갔다.** *"두 번 눌러도 로그가 두 줄이 되지 않는다"* 고 적어
  놓고 키는 `crypto.randomUUID()` 였다 — 난수 키는 재시도와 두 번째 행동을 구별하지 못하므로
  **멱등키가 아니다.** 게다가 그 거짓은 **오류를 내지 않는다**(전이표가 대신 막아 주는 동안
  조용하다). 고친 뒤, 새 키가 안전한 **전제**를 센서로 등재했다 — 전제가 깨지면 그 테스트가
  `ManualCheckJudge.tsx` 를 **이름으로 지목하며** 빨개진다.
- 🔴 **계획서를 등록하지 않았다.** `test_plans_are_registered` 가 잡았다 —
  `PLAN_00 §1.1` 에 행이 없으면 `AGENTS.md` 의 결정론적 4단계가 이 계획을 **찾지 못한다**.
  파일이 있는 것과 라우팅에 존재하는 것은 다른 사실이다.
- 🥇 **웹 파일을 만졌으면 `test/harness/` 를 통째로 돌린다.** 위 둘은 전부 거기서 나왔다 —
  기능별 좁은 실행이었으면 둘 다 조용했다([[refactor-blinds-the-sensor]]).

---

### Phase 5: 자동배정 신호 (Track A)
**Goal**: 정책이 허용할 때만 자동배정하고, 그 사실을 봉투에 싣는다
**Status**: Pending

> 🔴 **선행 확인에서 나온 제약 (2026-08-25).** `allowed_a0_actions` 는
> `test_the_a0_allowlist_is_carried_but_does_not_loosen_the_gate` 가 **명시적으로 잠가**
> 두었고, 그 목록을 여는 결정은 **PLAN_54 C3 Phase 3/4 가 소유**한다. 그러니 이 Phase 는
> 승인 대기열을 **우회하는 경로를 만들면 안 된다** — 자동배정은 *제안*이고, 그 제안이
> 승인함을 거쳐 배정으로 바뀌는 것이 이 제품의 서사다. 신호는 *"자동으로 제안됐다"* 를
> 기록하는 것이지 *"자동으로 실행됐다"* 가 아니다.

#### RED
- [x] 5.1 도메인 — `services/task_auto_assignment.py` 의 자격 판정 (13 tests).
  🔒 거절을 **셋으로 가른다**: `policy_absent` · `policy_forbids` · `no_candidate`.
  점주가 해야 할 행동이 셋 다 다르므로, 하나로 뭉치면 화면은 세 상태에 같은 말을 한다.
- [x] 5.2 통합 — `test_staff_task_auto_assign_pg.py` (18 tests). 거절은 **데이터로**
  확인한다 — 응답이 *"안 했다"* 라고 말하는 것과 행이 없는 것은 다른 사실이다.
- [x] 5.3 봉투 — `tasks[].assignment_origin`·`assignment_basis` +
  `normal_summary.auto_assigned_tasks`

#### GREEN
- [x] 5.4 마이그레이션 `0093` + `auto_assign_staff_task` + `POST /v1/staff-tasks/auto-assign`
  + BFF `/api/staff-tasks/auto-assign`
- [x] 5.5 화면 — **새 구획**(`자동으로 배정된 업무`)을 세우고, 업무 지시 폼에
  *"시스템이 고르게 하기"* 를 더했다.
  🔴 Phase 1 의 제목을 **되돌리지 않았다**. 그때 지운 것은 *기한 지난 업무를 자동이라고
  부르던 것*이고, 지금 만든 것은 **다른 자료**다 — 되돌리면 같은 거짓말이 이름만 바꿔
  돌아온다. 대신 Phase 1 의 단언을 **양방향**으로 만들었다.

#### Quality Gate
- [x] 도메인 13 · 통합 18 · 웹 유닛 **1898 passed**(+42) · `pnpm typecheck` · `ruff`/`mypy`
- [x] 데모 E2E **133 passed** (자동배정 구획을 여는 spec 1건 신설)
- [x] 뮤테이션 4건 CAUGHT — 정책 게이트 제거(도메인+통합 3건 발화) · 거절을 성공으로 읽기 ·
  화면 거절 어휘 변경(경계 센서) · 자동배정 표를 항상 세우기
- [ ] ⚠️ 전체 `pytest` · `pytest -m security` 는 Phase 6 게이트에서 한 번

#### 배운 것
- 🔴 **`CHECK` 은 NULL 을 통과시킨다.** `assignment_origin='auto' AND btrim(basis) <> ''` 는
  `basis` 가 NULL 일 때 **NULL** 이 되고, SQL 의 CHECK 는 NULL 을 위반으로 세지 않는다 —
  즉 막으려던 바로 그 행(근거 없는 `auto`)만 정확히 새 나갔다. 통합 테스트가
  `DID NOT RAISE` 로 잡았다. `IS NOT NULL` 을 명시한다.
- 🔴 **위임 정책은 손으로 INSERT 할 수 없다.** `DelegationPolicyVersion` 이
  `canonical_json`·`canonical_hash` 를 나머지 필드에서 파생해 대조한다. 손으로 넣은 행은
  **읽는 순간** `InvalidValue` 로 죽고, 그것이 라우트에서 `422 invalid_or_incomplete_input`
  로만 보여 *"내 요청이 틀렸나"* 로 읽혔다. 픽스처는 **실제 생산자**를 부른다.
- 🥇 **정책은 기능별(F01~F10)이다.** F07 에 허용한 것이 F02 로 새면 점주는 자기가 허용한
  적 없는 곳에서 시스템이 움직이는 것을 본다 — 그 격리를 테스트로 못박았다.
- 🔒 **`allowed_a0_actions` 를 읽되 도구 게이트웨이는 건드리지 않았다.**
  `test_the_a0_allowlist_is_carried_but_does_not_loosen_the_gate` 가 지키는 것은
  *"정책 한 줄이 R3 알림을 동기 실행으로 바꾸지 못한다"* 이고, 업무 지시에는 원래 승인
  게이트가 없다. 우리가 연 것은 **담당자 선택**이지 새 실행 권한이 아니다.

---

### Phase 6: 시연 시드를 제품 경로로
**Goal**: 시드가 raw INSERT 를 그만둔다
**Status**: Pending

#### RED
- [x] 6.1 시드 센서 — `test_demo_seed_uses_the_product_path.py` (AST).
  🥇 **docstring 을 걷어낸다** — 안 그러면 새로 쓴 함수의 *"예전에는 INSERT … 였다"* 라는
  **설명**이 위반으로 잡힌다(실제로 첫 실행에서 그렇게 걸렸다).
  🔒 *"raw INSERT 를 안 한다"* 와 *"제품 경로로 만든다"* 를 **따로** 단언한다 — 앞만 두면
  데이터를 아예 안 만드는 상태에서도 초록이다.

#### GREEN
- [x] 6.2 `seed_manual_checks` 재작성 — `submit_manual_check` + `judge_manual_check`.
  업로드 드라이버의 매직바이트 검사를 통과하는 **진짜 PNG** 를 만들고, 시각은 서비스에
  **주입**한다(다섯 건이 같은 분에 몰리면 시간 흐름이 사라진다).
- [x] 6.2b `seed_auto_assigned_task` 신설 — 위임 정책 1장 + 자동배정 1건.
  🔒 정책 없이는 `policy_absent` 로 거절되고 그것이 **기본값**이다. 시연은
  *"점주가 위임했기 때문에 시스템이 골랐다"* 를 보여 준다.
- [x] 6.2c 로컬 파일 스토리지 — 없으면 사진 제출이 **모든 환경에서 503** 이었다
  (조립 지점이 `storage=` 를 넘기지 않고 있었다).
- [x] 6.3 `verify()` — `오늘 점검 사진` 5행 유지 + `오늘 자동배정` 1행 신설,
  `위임 정책 version` 8 → 9

#### Quality Gate
- [x] 시드 **3회 연속** 실행 exit 0 (2·3회차가 진짜 첫 실행이다)
- [x] 봉투를 curl 로 되읽어 확인 — `auto_assigned_tasks=1` · `assignment_origin=auto` ·
  판정 5건이 `PASS/INVALID/FAIL` 로 그려진다 (행 개수는 합격 판정이 아니다)
- [x] 데모 E2E **133 passed** · 시드 행이 스위트 뒤에도 살아 있음을 DB 로 재확인
- [x] 뮤테이션 1건 CAUGHT — 리셋 보존 목록에서 자동배정 제목 제거
- [x] 묶음 종료 — 아래 §7 에 따로 적는다(전체 `pytest` 가 **결함 4건**을 냈다)

#### 배운 것
- 🔴 **리셋이 시드가 만든 것을 지웠다.** `reset_relay_tasks(keep_titles=SEED_TASK_TITLES)` 는
  목록에 없는 업무를 *"스위트가 만든 것"* 으로 보고 지운다. 새 제목이 함수 안 리터럴이라
  목록에 못 들어갔고, 데모 스위트를 돌릴 때마다 조용히 사라졌다 — 증상은
  **구획이 통째로 없어지는 것**이고 빈 구획은 정상처럼 보인다
  ([[sync-list-cannot-count-itself]]). 제목을 모듈 상수로 올리고 목록을 파생으로 바꾼 뒤,
  *"소스에 한 번만 적혀 있다"* 까지 센서로 고정했다.
- 🔴 **시드가 역할을 지어내고 있었다.** 다섯 명을 전부 `"staff"` 로 적었는데
  `suseong-01` 은 매니저다. 인가는 `role` 까지 대조하므로 두 건이
  `active tenant membership is required` 로 죽었고, 그 문구는 원인을 전혀 가리키지 않았다
  (*"멤버십이 없다"* 로 읽힌다). 이제 조회해서 쓴다.
- 🔴 **조립 지점이 `storage=` 를 넘기지 않았다.** 라우트·BFF·화면이 전부 있는 채로 사진
  제출은 어느 환경에서도 503 이었다 — 프로덕션 첫 요청이 곧 첫 실행이 되는 모양이다
  ([[wiring-exists-vs-wiring-runs]]). `test_operations_storage_is_wired.py` 가 그것을 잡는다.

---

## 6. Risk Assessment

| Risk | P | I | Mitigation |
|---|---|---|---|
| append-only 계약을 깨는 판정 구현 | Med | **High** | Phase 2 를 계약 결정으로 시작 · 통합 테스트가 원본 보존을 단언 |
| `TokenVerifier` 실 구현이 없다 | Med | High | Phase 3 선행 확인 항목 · 없으면 점주 세션으로 좁혀 시작 |
| 자동배정이 정책 없이 도는 것 | Low | **High** | Phase 5 RED 를 *"정책 없으면 0건"* 으로 먼저 |
| 시연 일정과 충돌 | High | Med | **Phase 1 이 단독으로 시연 안전판**이다 — 나머지가 늦어도 화면은 참을 말한다 |
| 새 센서가 또 거짓 초록 | Med | Med | 전 센서 뮤테이션 · 웹 테스트는 봉투에서 출발 |

---

## 7. Rollback Strategy

- **Phase 1**: 화면 문구만 — 되돌리면 끝(단, 되돌리면 거짓말도 돌아온다).
- **Phase 2**: 계약 추가라 소비자가 없으면 무해. 마이그레이션은 별도 되돌림 스크립트.
- **Phase 3·4**: 라우트를 내리면 화면 버튼도 함께 숨긴다(둘을 같은 커밋에서).
- **Phase 5**: 자동배정을 끄면 Phase 1 의 제목으로 되돌아간다 — 그 경로를 남겨 둔다.
- **Phase 6**: 시드는 이전 버전으로 복원 가능(제품 경로 실패 시 raw INSERT 로 임시 복귀).

---

## 8. Progress Tracking

- Phase 1 (거짓말 멈추기): **100%** ✅
- Phase 2 (판정 계약): **100%** ✅
- Phase 3 (제출 배선): **100%** ✅
- Phase 4 (점주 판정): **100%** ✅
- Phase 5 (자동배정 신호): **100%** ✅
- Phase 6 (시드 이관): **100%** ✅

**Overall: 100%** (6 Phase 전부 완료 · 묶음 종료 §7)

**권장 순서**: 1 → 2 → 3 → 4 → 5 → 6.
🔒 **Phase 1 을 먼저 하는 이유**: 나머지가 하루도 진행되지 않아도 시연 화면은
**참을 말하게** 된다. 순서를 바꾸면 그 안전판이 마지막에 온다.

---

## 9. Notes & Learnings

- 🔴 **이 계획은 `PLAN_56` 을 채우다 나왔다.** 빈 표를 채우자 그 뒤에 숨어 있던 것이
  드러났다 — 화면이 없는 기능 둘을 말하고 있었다([[empty-table-hides-a-false-green]]).
- 🥇 **호출자 0건이 반복된다.** `web_upload`(완성·0건) · `receive_manual_photo`(완성·0건).
  이 레포에서 같은 모양을 여러 번 봤다. Phase 3.3 이 그것을 **센서로** 등재한다 —
  다음에는 사람이 grep 하지 않아도 빨개진다.

---

## 7. 묶음 종료 (2026-08-25 밤 ~ 08-26)

> 🔒 **이 절이 이 계획서에서 가장 값진 부분이다.** Phase 별 국소 실행은 전부 초록이었고,
> **묶음 종료의 전체 실행과 "캡처를 눈으로 열기" 가 결함 8건을 냈다.**

### 7.1 전체 `pytest` — 4 failed / 5,164 passed

넷 다 **다른 디렉터리의 센서**라 Phase 국소 실행이 한 번도 건드리지 않았다
([[focused-tests-not-full-suite]] 가 경고한 바로 그 자리다).

| 센서 | 무엇을 잡았나 | 처치 |
|---|---|---|
| `test_plan40_route_gate_coverage` | 🔴 새 `manual-checks` 라우트 2개가 **기능 플래그 밖**이었다 | 접두사를 `/v1/operations/` 전체로 |
| `test_openapi_types_generation` | 새 라우트 3개가 `generated.ts` 에 없다 | `pnpm api:generate` |
| `test_env_key_parity` | `STOREOS_LOCAL_UPLOAD_DIR` 이 `.env.example` 에 없다 | 추가(설명은 **윗줄**에 — [[dotenv-two-sources]]) |
| `test_demo_capture_freshness` | 캡처가 셸보다 오래됐다 | 재생성 |

🔴 **첫 줄이 세 번째다.** 이 파일(`feature_flags.py`)에는 같은 함정의 주석이 **이미 둘**
있었다 — `automations` 가 `automation-inbox` 를 놓쳤고(2026-08-18), `margins` 가
`margin-trend` 를 놓쳤다(PLAN_54 C2). 둘 다 *"열거가 새 경로를 놓친다"* 인데 셋째가 또
났다. 열거는 잊었을 때 **노출**되지만 접두사는 잊었을 때 **안 열린다** — 기본값이 어느
쪽으로 실패하느냐가 다르다([[sync-list-cannot-count-itself]]).

🔒 `/v1/staff-tasks/auto-assign` 은 이 센서가 잡지 않았다 — `/v1/staff-tasks` 가 **기반
표면으로 선언돼** 있어서다. 배포 플래그가 안 막는 자리이므로, 그것이 안전한 유일한 이유
(**위임 정책의 기본 거절**)를 같은 단언에 묶어 뒀다:
`test_plan40_does_not_gate_this_route_and_that_is_only_safe_because_of_the_above`
(뮤테이션 CAUGHT). 둘은 서로 다른 파일에 살아서, 묶지 않으면 한쪽이 조용히 바뀐다.

### 7.2 캡처를 **눈으로 열어** 찾은 것 — 4건

파일 사실(mtime·해시)도 DOM 사실도 전부 초록인 채로 나온 것들이다
([[rendered-output-needs-human-eyes]]).

1. 🔴 **자동배정의 제목·기한·근거가 서로 반대말을 했다.**
   *"마감 전 냉장고 온도 확인"* 을 17:00 에 걸었는데, 그 시각을 덮는 사람 중 가장 늦게
   남는 이가 **18:00 퇴근**이라 근거가 `근무 09:00–18:00` 으로 찍혔다. 규칙은 옳게
   돌았고 **시연 데이터가 틀렸다.** ⇒ `저녁 교대 전 냉장고 온도 확인` · 18:00
   (`AUTO_ASSIGN_DUE_TIMES` 에 실제로 있는 값이다).
2. 🔴 **같은 업무가 두 표에 동시에** 떴다(17:00 기한 + 저녁 캡처). 두 표의 설명이
   서로 반대로 읽힌다 — *"자동으로 처리하지 않습니다"* 와 *"시스템이 골랐습니다"*.
3. 🔴 **낮 시연 내내 `기한이 지난 업무` 가 비어 있었다.** 시드의 미완 업무 기한이
   18:00·22:00 뿐이라 기한 초과가 없는 시간대가 **11~18시 전체**, 즉 회의 시간대였다.
   ⇒ `마감 사진 재제출` 을 09:00 으로. 브리핑 케이스(*"마감 사진이 사흘째…"*)의
   **연속**이라 이야기도 맞는다.
   ⚠️ *"어제 것을 남긴다"* 로는 못 채운다 — 봉투가 업무를 **영업일로 자른다**
   (`operations.py:1763`).
4. 🔴 **근태 시드가 날마다 쌓였다.** `sessionId` 가 `demo-att:<직원>:<날짜>` 라 같은 날
   두 번은 409 로 곱게 멈추지만 **다음 날**은 새 키가 되고 어제 것이 남는다(9행→15행 실측).
   그러면 근태 화면이 시연 내용이 아니라 **시드를 며칠 돌렸는지**를 보여 준다.
   ⚠️ 증상이 원인을 안 닮는다 — 같은 날 두 번은 멀쩡해서 *"멱등하다"* 로 읽힌다.

🔴 **그 4번을 고치다 한 번 더 미끄러졌다.** `work_sessions` 만 지웠더니 재생성이 **전부
409** 였다 — 한 번의 제출이 표 **둘**에 쓰는데(`work_sessions`+`attendance_records`)
지우는 쪽은 하나만 봤다. 결과가 최악의 조합이다: **행은 지워졌는데 다시 만들 수 없다.**
화면에는 *"근태 기록 없음"* 으로만 보이고 그 문장은 오류처럼 생기지 않는다.
⇒ **지우는 쪽도 쓰는 쪽과 같은 개수의 표를 봐야 한다.**
확인은 연속 3회 실행으로 했다 — 7 / 7 / 5 행 고정, exit 0.

### 7.3 등재한 센서

- `test_plan40_does_not_gate_this_route_and_that_is_only_safe_because_of_the_above`
  — 플래그 부재와 정책 기본 거절을 **한 단언에**(뮤테이션 CAUGHT)
- `09-ops-hub-and-schedule.spec.ts` 의 기한 초과 표 단언을 **양방향**으로
  — 시각에 따라 참인 것이 다르므로, 없어야 할 시간대에 *있는 것*도 결함이다
  (뮤테이션 CAUGHT — 임계 시각을 0 으로 낮추자 발화)
- `screens.spec.ts` 캡처 시간대 가드 — 🔴 **밤에 찍으면 문서가 빠뜨림으로 거짓말한다.**
  09~23시(서울) 밖에서는 캡처를 **막는다**. 경고로 두면 로그에 묻히고, 묻힌 채로 찍힌
  그림이 회의 자료가 된다.

### 7.4 🔴 미해결로 남긴 것 — `10_운영_허브.png` 이 아래가 잘린다

캡처 하네스는 *"잘리지 않게 찍는다"* 고 적어 두고 **이 한 장에서 그 약속을 못 지킨다.**
고치지 못했으므로 **숫자를 남긴다** — 다시 파는 사람이 처음부터 재현하지 않도록.

| 무엇이 | 무엇이라 말하나 |
|---|---|
| `.pos-content` | `top=64 bot=843 scrollHeight=779 clientHeight=779` = *"900px 에 121px 남기고 다 들어간다"* |
| 같은 순간의 그림 | 상단바와 내용 사이에 **긴급 배너**(약 130px)가 있고 근태 카드가 y=900 에서 **한가운데 잘려** 있다 |
| 찍기 직전 DOM | 배너가 **없다**(`top=64`). 그림에는 **있다** |

⚠️ 그래서 하네스의 `leftover` 단언이 **0 을 보고 통과한다** — 단언이 무른 게 아니라
**측정 대상이 그 시점에 거짓을 말한다.** 그리고 잘린 그림은 오류처럼 보이지 않는다
(카드가 하나 덜 보일 뿐이고, 자료를 만든 사람만 그것을 모른다).

🔒 **되돌린 시도 셋** — 전부 *다른* 화면에서 수렴 가드가 발화했다:

| 시도 | 결과 |
|---|---|
| `chrome` 대신 `.pos-content` 의 실제 `top` 을 더하기 | `08_본사_알림함` 25px 비수렴 |
| 자손들의 최하단 `bottom` 으로 재기 | 값 변화 없음(그 시점엔 배너가 없다) |
| 위 + `+24` 여백 | `05_마진_원가_채운_폼` 24px 비수렴 |

원인은 이 셸의 `.pos-content` 높이가 **뷰포트에 매여** 있다는 것이다 — 재는 식에 무엇을
더하든 뷰포트를 키우면 그 값도 같이 커져 루프가 수렴하지 않는다. 🥇 **다음 사람에게:
측정식을 고치는 길은 세 번 다 막혔다. 배너를 언제 누가 붙이는지부터 보라**(`AppShell`).

🥇 그래도 **남긴 것**: `networkidle` 대기와 재측정 루프는 그 자체로 옳아서 남겼고,
주석에 *"이것으로 위 건은 못 고쳤다"* 를 명시했다 — 효과 없는 보정을 효과 있는 것처럼
남기면 다음 사람이 *"이미 막혀 있다"* 로 읽는다.

### 7.5 남은 것 (사람이 해야 한다)

🔴 **캡처를 낮에 다시 찍어야 한다.** 지금 문서에 있는 그림은 **00시대에 찍혀**
`확인이 필요한 것`·`기한이 지난 업무` 두 구획이 비어 있다 — 참이지만 제품을 실제보다
못하게 보여준다. 위 가드가 이제 그 시각의 재생성을 막으므로, 09~23시(서울)에:

```bash
uv run python scripts/e2e/reset_demo_runs.py && uv run python scripts/seed/seed_cheongsolro9_demo.py && pnpm run e2e:demo:capture
```

그리고 **찍은 그림을 다시 눈으로 연다.**
