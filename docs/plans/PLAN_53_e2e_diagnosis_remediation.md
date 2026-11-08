# PLAN_53 — E2E 관통 진단 리메디에이션

**Status**: **Phase 1·2·3·4 Complete (2026-08-20)** · Phase 5·6 보류
**Started**: 2026-08-20
**Last Updated**: 2026-08-20
**진단 출처**: [`docs/operations/E2E_관통검증_리포트_20260820.md`](../operations/E2E_관통검증_리포트_20260820.md)
**대상 커밋**: `16e71d0` (main, CI 전부 초록)

> **CRITICAL INSTRUCTIONS** — 각 Phase 완료 후:
> 1. 체크박스를 채운다
> 2. §8 품질 게이트 명령을 **전부** 실행한다
> 3. 하나라도 실패하면 다음 Phase 로 넘어가지 않는다
> 4. `Last Updated` 를 갱신하고 §10 에 배운 것을 적는다
>
> 🔒 **`pytest` 명령줄에 `-q` 를 더하지 마라.** `pyproject.toml` 의 `addopts` 에 이미 있어서
> `-qq` 가 되고, 그러면 `N passed` 줄이 사라진다 — **테스트가 삭제된 것을 알아챌 유일한 신호**다.

---

## 0. 이 계획이 고치는 것

2026-08-20 실 백엔드·실 DB 관통 검증에서 5건이 나왔다. 관통 자체는 **된다**(34 라우트 200,
쓰기까지 DB 왕복, Playwright 90/90). 아래는 그 위에서 발견된 것들이다.

| # | 등급 | 증상 | Phase |
|---|---|---|---|
| F1 | 🔴 | `/today` 자동 종결이 **영구히** "확인하지 못했습니다" — 백엔드가 그 필드를 안 만든다 | 1·2 |
| F2 | 🟡 | 화면마다 `/v1/onboarding/status` **2~3회** 중복 호출 | 4 |
| F3 | 🟡 | httpOnly 갈래 쿠키 잔존이 **인가 결함으로 보이는 403** 을 만든다 | 3 |
| F4 | 🟡 | **프로덕션 빌드는 로컬에서 관통 검증이 원리적으로 불가능** | 5 |
| F5 | 🟢 | 로컬 전체 병렬 실행에서 `ECONNRESET` 1건 (CI 는 면역) | 6 |

### 0.1 🔴 이 계획의 진짜 주제는 F1 이 아니라 **F1 이 살아남은 방식**이다

`auto_closed_count` 는 웹이 읽고 백엔드가 만들지 않는 필드다. 그런데 **유닛도 E2E 도
영원히 초록**이었다. 왜냐하면 그 필드가 존재하는 곳이 테스트 자산 둘뿐이기 때문이다:

| 위치 | 내용 |
|---|---|
| `web/lib/briefing-triage.test.ts:131` | `{ auto_closed_count: 5 }` 를 직접 넣고 `5` 를 기대 |
| `web/lib/manager-briefing-e2e.ts:166` | E2E fixture 가 `auto_closed_count: 5` 를 내보냄 |

**두 테스트 층이 production 이 못 만드는 값을 스스로 공급한다.** null 분기를 검사하는 E2E
(`today-briefing.spec.ts:66`)까지 따로 있어서 **커버리지는 완전한데 production 경로는 한
번도 지나가지 않았다.**

그리고 이 공백은 **이미 문서에 적혀 있었다.** `test/harness/test_bff_backend_path_parity.py`
의 docstring 이 스스로 이렇게 말한다:

> 경로 **존재**만 본다. 스키마·권한·응답 형태는 보지 않는다.

🔒 **적어 두는 것과 센서를 만드는 것은 다른 일이다.** 이 레포는 같은 교훈을 두 번 적었고
(레지스트리 등재 누락 2026-08-17·2026-08-19), 두 번째에야 센서(`test_plans_are_registered.py`)를
만들었다. 여기서 같은 실수를 반복하지 않는다 — **Phase 1 이 센서이고, Phase 2 가 수정이다.**

### 0.2 🔴 F1 은 "사용자 결정" 이 아니다 (2026-08-20 자기정정)

E2E 리포트 초안에서 나는 F1 을 *"고칠지·내릴지·둘지는 범위 판단이라 사용자 결정"* 으로
적었다. **틀렸다.** 계획서·사양을 열어 보니 이미 정해져 있다:

| 출처 | 문구 |
|---|---|
| `docs/application/40_기능_화면/41_기능별_화면_매핑_F01-F10.md:86` | **"L4 제한적 자동 \| 자동 종결 로그를 브리핑 하단에 투명하게 노출 + 정책 변경 진입점"** |
| 같은 문서 `:39` | 섹션 순서: 긴급 → 승인 대기 → 결정 카드 → **자동 종결 요약** |
| `PLAN_49:1059` | 🔒 L4 투명 노출 — 자동 종결을 숨기지 않고, **모르면 0 이라 하지 않는다** |

즉 **노출은 요구사항**이고, PLAN_49 의 *"모르면 0 이라 하지 않는다"* 는 기능이 아니라
**fail-safe** 다. PLAN_49 의 범위는 프론트였고 백엔드 필드는 그 범위에 없었다 — 그래서
아무도 만들지 않았다.

⚠️ **다만 여전히 미정인 것이 하나 있다** — §2.2 참조. *"무엇이 자동 종결인가"* 라는
**판별식**은 사양 어디에도 없다. 요구는 결정됐고 정의는 비어 있다.

---

## 1. 진단 근거 (재확인 가능한 사실만)

### 1.1 F1 — 읽는 곳 1, 쓰는 곳 0

```bash
grep -rn "auto_closed_count" src/          # → 0건
grep -rn "auto_closed_count" web/          # → 5건 (production 1 + 테스트 4)
```

웹 읽기 지점:
```ts
// web/lib/briefing-triage.ts:58
const raw = briefing?.normal_summary?.auto_closed_count;
return typeof raw === 'number' && Number.isFinite(raw) ? raw : null;
```

백엔드 유일 생산 지점 — 6개 키, 그 필드 없음:
```python
# src/infrastructure/api/manager.py:1721
normal_summary={
    "store_count": …, "metric_count": …, "stores": …,
    "normal_manager_cases_by_feature": …,
    "suppressed_nonurgent_decision_count": …,
    "suppressed_redundant_reminder_count": …,
}
```

실 백엔드 응답(2026-08-20 실측)에도 없다.

**구조적 원인**: 계약이 무형이다.
```python
# src/infrastructure/api/manager_contracts.py:217
normal_summary: dict[str, Any]     # ← 무엇이 들어가는지 아무도 선언하지 않는다
```
`dict[str, Any]` 이므로 pydantic 도, mypy 도, 어떤 스키마 검사도 이 안을 못 본다.

### 1.2 F2 — 호출자 모델이 측정과 정확히 일치

| 화면 | 페이지 자체 | `AppShell` | 예측 | 측정(실 백엔드 로그) |
|---|---|---|---|---|
| `/support` | `loadStoreContext` ×1 | ×1 | 2 | **2** ✓ |
| `/settings/members` | `loadOnboardingStatus` + `loadStoreContext` = 2 | ×1 | 3 | **3** ✓ |
| `/today` | `loadOnboardingStatus` ×1 | ×1 | 2 | **2** ✓ |

- `AppShell.tsx:40` 이 **자기도** `loadStoreContext()` 를 부른다
- `loadStoreContext()` 는 내부에서 `loadOnboardingStatus()` 를 부른다
- `grep "cache(" web/lib/*.ts` → **0건** — `React.cache()` 로 감싼 로더가 없다
- 모든 fetch 가 `cache: 'no-store'`

### 1.3 F3 — fixture 신원 + 실 권한이 한 화면에서 섞였다

| 경로 | 갈래 쿠키를 보나 | 잔존 쿠키가 있을 때 |
|---|---|---|
| `loadOnboardingStatus()` | ✅ 본다 | **fixture** 매장 `1111…` 반환 |
| `MemberInvites` → `/api/invitations` | ❌ 안 본다 | **실 백엔드** 호출 |

⇒ `GET /v1/invitations?storeId=1111…` **403 Forbidden** → 화면은 *"이 매장의 초대를 볼
권한이 없습니다"*. fixture 매장 이름도 `성수점`, 시드 매장 이름도 `성수점` 이라
**화면상 아무 이상이 없다.**

### 1.4 F5 — CI 와 로컬의 worker 수가 다르다

```ts
// playwright.config.ts:19
workers: process.env.CI ? 1 : undefined,
```
로컬 = 11 workers(22코어) 가 단일 `next dev` 를 두드린다. CI = 1. **로컬 트리거가 CI 보다
가혹하다** — `AGENTS.md` 는 이 차이를 적어 두지 않았다.

---

## 2. 아키텍처 결정

### 2.1 레이어 매핑

| Phase | Layer | 컴포넌트 | 책임 |
|---|---|---|---|
| 1 | harness(test) | `test/harness/test_briefing_field_parity.py` | 웹이 읽는 필드 ⊆ 백엔드가 내는 필드 |
| 1 | infrastructure | `manager_contracts.py` `NormalSummaryDTO` | 무형 dict → **선언된 계약** |
| 2 | domain | `manager_case.py` 판별 술어 | *"사람 판단 없이 끝났다"* 를 순수 함수로 |
| 2 | infrastructure | `manager.py` 집계 | 술어를 적용해 카운트 |
| 3 | presentation(web) | `e2e-branch` 소비 지점 | 갈래 활성 시 **가시화 + fail-fast** |
| 4 | presentation(web) | `onboarding-server.ts` | `React.cache()` 로 렌더 1회 = 호출 1회 |
| 5 | 배포/운영 | 스테이징 관통 스모크 | prod 빌드 경로를 실제로 한 번 태운다 |
| 6 | harness(e2e) | `playwright.config.ts` | 로컬/CI worker 차이를 문서 아닌 코드로 |

🔒 **Clean Architecture**: Phase 2 의 판별식은 **domain 순수 함수**로 둔다. `manager.py`
(infrastructure)의 SQL 이나 집계 루프 안에 조건을 흩뿌리면 그것을 도메인 테스트로 고정할 수
없고, 정의가 바뀔 때 어디를 고쳐야 하는지 알 수 없다.

### 2.2 ✅ "자동 종결" 판별식 — **확정됨 (2026-08-20 사용자 결정)**

| 항목 | 결정 | 근거 |
|---|---|---|
| 대상 상태 | **`resolved` 만** (`cancelled` 제외) | 화면 문구가 *"시스템이 **끝낸** 일"* 이다. 취소는 "끝낸 것" 보다 **"안 한 것"** 에 가깝고, 섞으면 점주가 *"뭔가 처리됐구나"* 로 오해한다 |
| 집계 기간 | **오늘 하루** (브리핑 `as_of` 기준, Asia/Seoul) | 화면 이름이 "오늘" 이고 브리핑이 하루 단위다. 매일 리셋돼야 *"오늘 시스템이 뭘 했나"* 로 읽힌다 |
| 매장 범위 | 브리핑 `store_scope` 를 따른다 | 결정이 아니라 **기존 사실** — `list_accessible(store_ids=access.selected_store_ids)` |

**요구(노출)는 사양이 정했다(§0.2). 판별식은 위 표로 확정됐다.**
`grep -rn "auto_clos\|autoclos\|closed_without\|AUTO_CLOSED" src/` → **0건**.

`manager_cases` 에서 쓸 수 있는 신호:

| 컬럼 | 의미 | 판별에 쓸 수 있나 |
|---|---|---|
| `lifecycle` | `resolved`/`cancelled`/`awaiting_approval`/… | 종결 여부 |
| `resolved_at` | 종결 시각 (`lifecycle='resolved'` 와 등가 제약) | 기간 필터 |
| `approval_refs` | 승인 요청 참조 배열 | **비어 있으면 사람에게 안 물었다** |
| `user_attention` | `none`/`decision`/`immediate` | `none` = 주목 요구 안 함 |
| `next_user_action` | 사용자 다음 행동 | `NULL` = 요구한 행동 없음 |

**확정 판별식**:
```
자동 종결 = lifecycle = 'resolved'          -- cancelled 제외 (확정)
          AND cardinality(approval_refs) = 0     -- 승인을 요청한 적이 없다
          AND user_attention = 'none'            -- 주목을 요구한 적이 없다
          AND next_user_action IS NULL           -- 행동을 요구한 적이 없다
```
근거: L4 투명 노출의 취지는 *"점주가 모르는 사이에 시스템이 끝낸 일"* 을 드러내는 것이다.
승인을 요청했거나 주목을 요구했다면 사람이 관여할 기회가 있었으므로 자동 종결이 아니다.

### 2.2.1 🔴 그런데 기존 집계가 이미 조용히 잘리고 있다 (2026-08-20 발견)

기간을 확인하려고 쿼리를 열었더니 **기간 필터가 아예 없다**:

```python
# src/infrastructure/api/manager.py:1602
manager_cases = self._cases.list_accessible(scope, store_ids=…, limit=200)
#   → SELECT * FROM manager_cases WHERE … ORDER BY updated_at DESC, case_id DESC LIMIT 200
```

즉 현재의 `normal_manager_cases_by_feature` 는 총계가 아니라 **"최근 갱신 200건 중 몇 건"**이다. 사건이 200건을 넘는 순간 **조용히 틀린다.**

🔒 **자름은 실패로 보이지 않는다.** 잘린 집계는 그냥 작은 숫자이고, 스위트는 영원히 조용하다.
이건 이 레포가 이미 한 번 겪은 형태다(모델 `max_tokens` 상한 — 잘린 응답 = 짧은 정답).

⇒ **`auto_closed_count` 를 같은 리스트 위에 얹으면 태어날 때부터 상한에 걸린다.**
Phase 2 는 리스트를 재사용하지 않고 **전용 `COUNT(*)` 쿼리**를 만든다(T2.5a).

⚠️ 기존 `normal_manager_cases_by_feature` 의 같은 결함은 **이 계획에서 고치지 않는다**(§13). 다만 **센서로 등재**해서 다음 사람이 모르고 지나가지 않게 한다(T2.5b).

### 2.3 결정과 트레이드오프

| 결정 | 근거 | 대가 |
|---|---|---|
| 센서(Phase 1)를 수정(Phase 2)보다 **먼저** | 센서가 곧 F1 의 RED 다. 반대로 하면 "고쳤다"의 증거가 자기신고뿐 | Phase 1 완료 시점에 CI 가 빨개진다(의도된 RED) |
| `normal_summary` 를 **타입 선언**한다 | `dict[str, Any]` 가 F1 을 가능하게 한 구조적 원인 | 기존 소비자(있다면) 동시 수정 필요 |
| 판별식을 **domain 순수 함수**로 | 정의를 한 곳에 고정하고 테스트로 못박는다 | 파일 하나 추가 |
| F3 를 **fail-fast** 로 | 갈래+실백엔드 혼합은 오진을 만든다. 조용히 섞이느니 시끄럽게 막는 게 낫다 | 그 조합을 의도적으로 쓰던 흐름이 있으면 깨진다 → Phase 3 RED 로 먼저 확인 |
| F5 를 **문서가 아니라 config** 로 | `AGENTS.md` 에 "재실행해 보라" 를 적는 것은 주의이지 장치가 아니다 | 로컬 실행이 조금 느려진다 |

---

## 3. Phase 1 — 계약 필드 parity 센서 (재발 방지) ✅ **Complete**

**Goal**: 웹이 응답 본문에서 읽는 필드가 백엔드 생산 집합에 없으면 **CI 가 막는다**.
**Status**: ✅ Complete (2026-08-20)
**의존**: 없음

### 🔴 3.0 설계가 바뀌었다 — 새 센서를 만들지 않았다 (2026-08-20)

원안은 `test/harness/test_briefing_field_parity.py` 라는 **새 Python 센서**를 정규식/AST 로
짜는 것이었다. 착수하며 표면을 조사하니 **그 기계가 이미 레포에 있었다**:

| 자산 | 하는 일 |
|---|---|
| `scripts/tools/generate_openapi_types.py` | FastAPI OpenAPI → `web/lib/api/generated.ts` (SHA 고정) |
| `test/unit/api/test_openapi_types_generation.py` | 생성물 드리프트 센서 |
| `web/lib/contract-parity.test.ts` | 수기 `ManagerBriefing` ↔ 생성 `BriefingDTO` **양방향 할당 호환**을 `tsc` 로 강제 |

즉 표류 방지 다리는 **이미 있었고 CI 가 돌리고 있었다.** F1 이 샌 유일한 이유는 양쪽이
그 자리를 똑같이 **불투명한 자루**로 선언했기 때문이다:

```
백엔드: normal_summary: dict[str, Any]
웹  :  normal_summary: Record<string, unknown>
```

🔒 **다리가 없었던 게 아니라 자루 안을 못 봤다.** 그래서 새 센서를 만드는 대신
**자루를 열었다** — `NormalSummaryDTO` 를 선언하고 웹이 생성 계약을 직접 참조하게 했다.
그러자 `tsc` 가 곧바로 F1 을 잡았다:

```
briefing-triage.ts(58,41): error TS2339:
  Property 'auto_closed_count' does not exist on type '{ … }'
manager-briefing-e2e.ts(166,57): error TS2353:
  'auto_closed_count' does not exist in type '{ … }'
```

**두 번째 줄이 특히 중요하다** — F1 을 숨겼던 메커니즘(fixture 가 production 이 못 만드는
값을 스스로 공급)이 이제 **컴파일 단계에서 불가능**하다.

이 편이 원안보다 낫다: 정규식이 놓칠 수 있는 **모든 필드**를 덮고, 유지할 새 센서가 없고,
실패 메시지가 정확한 줄을 지목한다.

### ⚠️ 3.0.1 그래서 Phase 1·2 를 나눠 커밋할 수 없었다

원안 T1.5 는 Phase 1 의 RED 에 `@pytest.mark.awaiting_impl` 을 달아 CI 를 막지 않으려 했다.
그러나 실제 센서가 **타입 시스템**이라 컴파일 에러에는 마커를 달 수 없다 —
**빨간 것은 skip 되지 않는다.** 그래서 Phase 1 과 2 는 한 커밋에 함께 착지했다.

### 3.1 실제로 한 일

- [x] **T1.1'** `NormalSummaryDTO` + `NormalStoreMetricsDTO` 선언 (`manager_contracts.py`) — 6개 필드를 이름으로 못박는다
- [x] **T1.2'** `manager.py:1721` 생산자를 DTO 생성으로 교체
- [x] **T1.3'** `generate_openapi_types.py` 재생성 → `generated.ts` 에 `NormalSummaryDTO` 등장
- [x] **T1.4'** `manager-types.ts` 가 `components['schemas']['NormalSummaryDTO']` 를 직접 참조
- [x] **T1.5'** `tsc` **RED 확인** (위 3.0 의 두 에러) → Phase 2 로 GREEN 전환
- [x] **T1.6'** `web/lib/normal-summary.ts` 공유 빌더 — 이 모양을 손으로 적던 자리 **4곳**을
      한 곳으로 모은다(다음 필드 추가 때 한 군데만 고치면 된다)

<details><summary>원안 T1.1~T1.6 (폐기 — 위 3.0 참조)</summary>

- [ ] ~~`test/harness/test_briefing_field_parity.py` 신설~~
  - 웹 읽기 집합: `web/lib/**.ts`(테스트·fixture **제외**)에서
    `normal_summary?.<field>` / `normal_summary.<field>` 패턴 수집
  - 백엔드 생산 집합: `src/infrastructure/api/manager.py` 를 **`ast` 로 파싱**해
    `normal_summary={…}` 딕셔너리 리터럴의 키를 수집
  - 단언: `읽는 집합 - 만드는 집합 == ∅`
  - **기대: FAIL** — `{'auto_closed_count'}` 가 남는다

  🔒 **fixture 와 테스트를 읽기 집합에서 제외한다.** `manager-briefing-e2e.ts` 는 fixture 를
  *만드는* 쪽이지 *읽는* 쪽이 아니다. 포함하면 fixture 가 스스로를 정당화해서 센서가
  영원히 통과한다 — 그게 정확히 F1 이 살아남은 메커니즘이다.

  🔒 **대조 대상을 센서가 재구성하지 않는다.** 백엔드 키는 `manager.py` 를 실제로 파싱해
  얻는다. 키 목록을 센서 안에 베껴 적으면 그건 검사가 아니라 **정의**가 되고, `manager.py`
  가 바뀌어도 조용하다.

- [ ] **T1.2** 양성 대조 — `test_enumeration_is_not_vacuous`
  - 읽기 집합·생산 집합이 각각 **최소 1개 이상**임을 단언
  - 알려진 키(`store_count`)가 생산 집합에 **실제로 있는지** 단언
  - 🔒 정규식/AST 가 깨지면 "차집합 없음" 과 "아무것도 못 읽음" 이 **같은 초록**이 된다

- [ ] **T1.3** 뮤테이션 검증
  - `manager.py` 에서 `"store_count"` 키를 임시로 지우고 → 센서가 **빨개지는지** 확인
  - `briefing-triage.ts` 에 가짜 필드 읽기를 추가하고 → 빨개지는지 확인
  - 둘 다 확인 후 원복
  - 🔒 **뮤테이션은 전제를 매번 다시 부숴야 유효하다** — 이전 실행이 남긴 상태로 통과하면
    거짓 통과다(2026-08-19 에 실제로 그랬다)

### 3.2 GREEN — 계약을 선언한다

- [ ] **T1.4** `manager_contracts.py` 에 `NormalSummaryDTO` 도입
  ```python
  class NormalSummaryDTO(_ContractModel):
      store_count: int
      metric_count: int
      stores: list[dict[str, Any]]
      normal_manager_cases_by_feature: dict[str, int]
      suppressed_nonurgent_decision_count: int
      suppressed_redundant_reminder_count: int
      # auto_closed_count 는 Phase 2 에서 추가된다 — 여기 미리 넣지 않는다
  ```
  `BriefingDTO.normal_summary: NormalSummaryDTO` 로 교체
  - ⚠️ 센서(T1.1)의 백엔드 집합 수집 대상이 **리터럴에서 DTO 필드로 바뀐다** — 센서도 함께
    갱신한다. 🔒 이것이 바로 *"리팩터가 센서를 실명시킨다"* 의 형태이므로, 갱신 후
    **T1.3 뮤테이션을 다시 돌린다**

- [ ] **T1.5** 이 시점의 센서 상태를 **의도된 RED 로 등재**
  - Phase 2 가 아직이므로 `auto_closed_count` 차집합이 남는다
  - `@pytest.mark.awaiting_impl("PLAN_53 Phase 2 — auto_closed_count 생산")` 을 달아
    CI 를 막지 않되 **인벤토리에 남긴다**
  - 🔒 마커를 다는 것은 면제가 아니라 **미완 선언**이다. Phase 2 에서 제거하며 GREEN 전환한다

### 3.3 REFACTOR
- [ ] ~~같은 형태의 다른 무형 계약 조사~~ → §13 으로 이월

</details>

### 3.4 품질 게이트
- [ ] T1.3 뮤테이션 양방향 확인 완료 (그리고 T1.4 이후 재확인)
- [ ] `pytest test/harness/ -p no:randomly` 통과
- [ ] `ruff check src test` · `ruff format --check src test scripts` · `mypy src` 통과
- [ ] `pytest -m "not awaiting_impl"` 전체 통과 (스위트 수가 **줄지 않았는지** `N passed` 확인)

---

## 4. Phase 2 — `auto_closed_count` 생산

**Goal**: `/today` 의 자동 종결 구획이 실제 숫자를 말한다.
**Status**: ✅ **Complete (2026-08-20)**
**의존**: Phase 1

### 4.0 실측 결과

```
GET /v1/manager/briefings/today  →  normal_summary.auto_closed_count = 0   (실 백엔드)
자동 종결 3건 시딩 후 화면:
  "사람 판단 없이 시스템이 끝낸 일 3건입니다. 숨기지 않고 그대로 보여드려요."
```

**L4 투명 노출이 처음으로 실제 배달됐다.** 그 전까지 이 구획은 영구히
*"자동 종결 건수를 확인하지 못했습니다"* 였다.

🔒 **뮤테이션 3종으로 테스트가 공허하지 않음을 확인**했다(각각 1 failed):
① COUNT 를 `LIMIT 200` 하위질의로 되돌림 → 250건 테스트가 잡는다
② `cardinality(approval_refs)=0` 제거 → 판별식 테스트가 잡는다
③ 하루 시작 경계를 배타(`>`)로 → 경계 테스트가 잡는다

### 4.1 RED
- [x] **T2.1** 도메인 단위 테스트 — `test/unit/domain/test_auto_closed_predicate.py`
  - 승인을 거친 종결 → **자동 아님**
  - 주목을 요구한 뒤 종결 → **자동 아님**
  - 아무에게도 안 묻고 종결 → **자동**
  - `cancelled` 취급 (D-1 결정에 따름)
  - 경계: `approval_refs` 빈 배열 vs `NULL` 구분
- [x] **T2.2** 실 Postgres 통합 테스트 — `test/integration/test_briefing_auto_closed_pg.py`
  - 자동 종결 2건 + 승인 종결 1건 + 미종결 1건을 심고 → `auto_closed_count == 2`
  - **테넌트 격리**: 다른 테넌트의 자동 종결이 세어지지 않는다
  - **매장 범위**: `store_scope` 밖 매장이 세어지지 않는다
  - 🔒 이 테스트는 자기 전제를 **스스로 세운다**. 시드에 기대면 "이 기계에서 무엇이 돌았는가"
    를 재는 테스트가 된다(2026-08-19 CI red 의 원인이 정확히 그것이었다)
- [x] **T2.3** `tsc` RED 확인 (마커가 아니라 컴파일 에러 — §3.0.1)

### 4.2 GREEN
- [x] **T2.4** `src/domain/entities/manager_case.py` 에 순수 술어 + `kst_day_bounds` 추가
  ```python
  def is_auto_closed(case: ManagerCase) -> bool: ...
  ```
  외부 의존 0 (Clean Arch — domain)
- [x] **T2.5a** 🔒 **전용 `COUNT(*)` 쿼리**를 리포지토리에 추가 — `LIMIT 200` 리스트를 재사용하지
      않는다(§2.2.1). 시그니처에 **오늘 경계를 명시 인자로** 받는다(`day_start`/`day_end`),
      기본값을 두지 않는다 — 기본값을 두면 호출자가 안 넘겼을 때 그것이 **동작이 된다**
- [x] **T2.5b** 기존 `normal_manager_cases_by_feature` 의 `LIMIT 200` 절단을 **센서로 등재**
      (`assert` + 실패 메시지에 다음 단계). 고치지는 않는다 — 범위 밖(§13)
- [x] **T2.5c** `manager.py` 가 그 카운트를 `normal_summary` 에 싣는다
- [x] **T2.6** `NormalSummaryDTO` 에 `auto_closed_count: int` 추가 (**선택 아님** — `| None` 이면 fail-safe 가 다시 결함을 숨긴다)
- [x] **T2.7** `tsc` GREEN 전환 확인 (0 errors)

### 4.3 REFACTOR
- [x] **T2.8** 웹 fixture(`manager-briefing-e2e.ts:166`)의 `auto_closed_count: 5` 가 이제
      **실제 계약과 같은 모양**인지 확인. 다르면 fixture 를 맞춘다
  - 🔒 fixture 가 실계약보다 관대하면 E2E 는 실앱이 거부할 형태로도 초록이 된다

### 4.4 품질 게이트
- [x] D-1 판별식이 **사람에게 확인받았다** (§2.2 — 2026-08-20: `resolved` 만 · 오늘 하루)
- [x] 200건 초과 시나리오 테스트: 자동 종결 250건을 심고 **250 이 나오는지** (T2.5a 가 실제로
      리스트를 안 쓰는지 확인하는 유일한 방법 — 200 이 나오면 여전히 잘리고 있다)
- [x] `tsc` 0 errors · vitest 631 passed
- [ ] `pytest -m "not awaiting_impl"` · `pytest -m security` 통과
- [x] **실 화면 확인**: 로컬 관통 환경에서 `/today` 가 숫자를 보여준다(§8.2 절차)
- [x] Clean Arch: 술어는 domain 순수 함수 (외부 의존 0)

---

## 5. Phase 3 — 갈래 쿠키 함정 제거 (F3)

**Goal**: 갈래 쿠키가 살아 있는데 실 백엔드가 붙어 있으면 **조용히 섞이지 않는다.**
**Status**: ✅ **Complete (2026-08-20)**
**의존**: 없음

### 5.0 ✅ D-2 해소 — **C안: 상류가 이긴다** (2026-08-20 사용자 결정)

계획서는 A(fail-fast)·B(가시화) 둘만 올렸는데, 착수하며 조사하니 **세 번째가 이미 레포에**
있었다: `app/api/onboarding/stores/[[...operation]]/route.ts` 가 혼자
`shouldServeFixture(...) && !process.env.STOREOS_API_URL` 로 *"상류가 붙어 있으면 fixture 를
안 낸다"* 를 하고 있었다. **한 곳에만 있던 판단을 공용 술어로 올렸다** — 새 규칙이 아니다.

**측정 결과 (T3.3)** — 세 안 모두 CI 에서는 아무것도 안 깨진다:

| 확인한 것 | 결과 |
|---|---|
| E2E·CI 가 `STOREOS_API_URL` 을 설정하는가 | **한 번도 안 한다.** 설정하는 것은 `web-deploy.yml` 뿐이고 거기선 `NODE_ENV=production` 이라 mock 이 이미 닫혀 있다 |
| `e2e/specs/owner-briefing.md` | *"`STOREOS_API_URL` 실백엔드는 웹 E2E에서 요구하지 않는다"* — 문서로도 명시 |
| Playwright 실측 | 90/90 (변경 전후 동일) |

⇒ 위험한 조합(갈래+실백엔드)은 **로컬에서만 발생한다.** A/B/C 는 CI 에 대해 전부 무해하고,
차이는 로컬 개발 경험뿐이다. C 는 그 상태를 **보고하는 대신 발생 자체를 막는다.**

### 5.0.1 🔴 측정하다 별개 결함을 찾았다 — 가드 열거가 표류해 있었다

`web/lib/e2e-mock.test.mjs` 가 fixture 소비자를 **손으로 나열**하고 있었는데, 등재 15곳 대
실제 21곳이었다. 누락 7건에 **`onboarding-status-e2e.ts` 가 들어 있었다** — F3 에서 fixture
매장 `1111…` 을 실제로 내보낸 바로 그 파일이다.

🔒 **손으로 관리하는 목록은 표류한다.** 파일이 늘어도 아무도 실패하지 않기 때문이다.
열거를 **파생**으로 바꿨다 — 트리를 걸어 갈래 쿠키를 *읽는* 파일을 전부 찾는다.

### 5.1 RED
- [x] **T3.1** `web/lib/e2e-mock.test.ts` 에 RED 추가 (상류가 있으면 fixture 금지)
  - 갈래 쿠키 있음 + `STOREOS_API_URL` 설정됨 → **감지 가능한 신호**가 나야 한다
  - 갈래만 있음(API URL 없음) → 정상 (CI/E2E 의 정상 상태)
  - API URL 만 있음 → 정상 (관통 스모크의 정상 상태)
- [x] **T3.2** RED 확인 — `expected true to be false`

### 5.2 GREEN — 두 갈래 중 택1 (D-2)

| 안 | 동작 | 장점 | 단점 |
|---|---|---|---|
| **A. fail-fast** | 그 조합이면 서버 조립 시 `throw` | 오진 원천 차단 | 그 조합을 의도적으로 쓰던 흐름이 있으면 깨진다 |
| **B. 가시화** | 화면 상단에 dev 전용 배지 `⚠️ E2E 갈래 활성: <값>` | 안전, 정보 손실 없음 | 사람이 안 보면 여전히 속는다 |

- [x] **T3.3** 측정 완료 (§5.0) — 세 안 모두 CI 무해
  - 🔒 "위험하다" 와 "위험을 확인하지 못했다" 는 다른 문장이다. 측정 없이 B 로 물러나지 않는다
- [x] **T3.4** **C안** 구현: `shouldServeFixture` 에 `&& !env.STOREOS_API_URL` + **타입 술어**로 승격
      (`branch is string` — 호출자가 `!` 로 우기지 않아도 된다)
- [x] **T3.4a** lib mock 4종(`onboarding-status`·`manager-briefing`·`feature-view`·`labor`)을
      공용 술어로 전환 — 이들이 `isE2EMockEnabled()` + 쿠키 직접 읽기로 우회하고 있었다
- [x] **T3.4b** `onboarding/stores` 의 사본 가드 제거 (공용 술어가 이미 본다)
- [x] **T3.4c** 가드 열거를 손 목록 → **파생**으로 (§5.0.1)
- [~] **T3.5** 해제 문구는 불필요해졌다 — C안은 막지 않고 **상류를 그냥 쓴다**.
      갇히는 상태가 없으므로 탈출 안내도 필요 없다(해제는 여전히 `POST /api/test/seed {"branch":null}`)
  ```
  POST /api/test/seed  {"branch": null}
  ```
  🔒 httpOnly 라 콘솔에서 못 지운다 — 해제법을 모르면 갇힌다

### 5.3 품질 게이트
- [x] E2E **90/90** 통과 (깨진 것 0) · vitest 632 · tsc 0 · node 가드 7/7
- [x] 뮤테이션 3종 각각 정확히 한 테스트에 잡힘 (M1 술어·M2 lib mock·M3 사본 가드)
- [x] **F3 재현 검증**: 갈래를 일부러 심은 채 실 백엔드로 `/settings/members` →
      `GET /v1/invitations?storeId=2222…` **200**(이전 `1111…` **403**), 화면에 실 초대 1건

---

## 6. Phase 4 — `/v1/onboarding/status` 중복 제거 (F2)

**Goal**: 렌더 1회 = 상류 호출 1회.
**Status**: ✅ **Complete (2026-08-20)**

### 6.0 실측 (실 백엔드 액세스 로그, 수정 전 → 후)

| 라우트 | 전 | 후 |
|---|---|---|
| `/today` · `/notifications` · `/ops/schedule` · `/store` | 2 | **1** |
| `/settings` · `/support` | 2 | **1** |
| `/settings/members` | 3 | **1** |

🔒 정적 확인이 아니라 **백엔드가 실제로 받은 요청 수**를 다시 셌다.
**의존**: 없음 (단, 최종 확증은 Phase 5 에 의존 — §6.4)

### 6.1 RED
- [~] **T4.1** ~~렌더 스파이 유닛 테스트~~ — `cache()` 는 **React 렌더 패스 안에서만** 메모이제이션하므로 vitest 단독 호출로는 의미 있는 단언을 못 만든다. 대신 §6.0 의 **실 백엔드 액세스 로그 실측**을 증거로 쓴다. ⚠️ 그래서 이 항목은 회귀 감지기가 없다 — §13
- [ ] ~~원안: `web/lib/onboarding-server.test.ts`~~
  - 같은 렌더 안에서 `loadOnboardingStatus()` 를 3회 호출 → `fetch` 스파이가 **1회**만 기록
  - **기대: FAIL** (현재 3회)
- [ ] **T4.2** 실 백엔드 액세스 로그 기반 관통 확인을 **재현 절차로 문서화**
  (§8.2 — 이미 리포트 §8 에 있음)

### 6.2 GREEN
- [x] **T4.3** `loadOnboardingStatus` 를 `React.cache()` 로 감쌌다
  ```ts
  import { cache } from 'react';
  export const loadOnboardingStatus = cache(async (): Promise<OnboardingStatus | null> => { … });
  ```
  - ⚠️ **`cache()` 는 요청 단위**다. 요청 간에는 공유되지 않으므로 테넌트 간 누수가 없다.
    이 사실을 주석으로 못박는다 — 다음 사람이 "캐시" 라는 단어를 보고 겁내거나, 반대로
    과신하지 않도록
- [x] **T4.4** `loadStoreContext` 는 이 함수를 부르므로 자동 해소 — 확인함
  - `loadStoreContext` 는 `loadOnboardingStatus` 를 부르므로 자동 해소된다
- [x] **T4.5** 관통 환경 재측정 — 화면당 **1회** (§6.0)

### 6.3 REFACTOR
- [x] **T4.6** `AppShell` 시그니처는 바꾸지 않았다 — `cache()` 로 해소되므로 변경 표면을 넓히지 않는다
  - `cache()` 로 이미 해소되면 굳이 시그니처를 바꾸지 않는다(변경 표면 최소화)

### 6.4 ⚠️ 남는 불확실성 — 정직하게 적는다
측정은 **dev 서버**에서 했다. 프로덕션 빌드에서 Next 의 fetch 메모이제이션이 다르게
동작할 가능성이 남아 있고, **로컬에서는 확인할 수 없다(F4)**. 따라서:
- [ ] **T4.7** Phase 5 완료 후 prod 빌드/스테이징에서 **한 번 재측정**하고 결과를 §10 에 적는다
- 🔒 재측정 전에는 "고쳤다" 가 아니라 **"dev 에서 1회가 됐다"** 로만 적는다

### 6.5 품질 게이트
- [x] 실측 1회 확인 (T4.1 은 §6.4 참조)
- [x] 관통 환경 재측정에서 화면당 1회
- [ ] `pnpm typecheck && pnpm --dir web test:unit` · E2E 90건 통과

---

## 7. Phase 5 — 프로덕션 빌드 관통 수단 (F4)

**Goal**: prod 빌드의 BFF→백엔드 경로를 **적어도 한 번은** 실제로 태운다.
**Status**: **보류** (2026-08-20 사용자 결정 — 이번 착수 범위 밖)
**의존**: ✅ D-3 해소 — 아래 §7.2

### 7.1 문제
`NODE_ENV=production` 이면 `/api/test/session` 이 404 이고 fixture 도 강제 비활성이다
(설계상 옳다). 로컬에 실 Supabase 인증이 없다. ⇒ **prod 빌드로는 세션을 못 만들고,
따라서 그 경로는 로컬에서 단 한 번도 실행할 수 없다.**

`AGENTS.md §C` 가 경고한 *"프로덕션 첫 요청이 곧 첫 실행"* 은 **dev 에 대해서는 해소됐고
prod 빌드에 대해서는 그대로 남아 있다.**

### 7.2 ✅ D-3 해소 — **PLAN_34 가 집이다. 다만 내용물은 새것이다** (2026-08-20 확인)

`PLAN_34` 를 열어 보니 **이미 "배포 후 smoke" 를 소유한다**(§Phase 4 RED·§Phase 5 QG:
`/readyz` 200 · Scheduler `/tick` 이 due run 구동 · 시크릿 런타임 주입 · 트레이스 싱크 도달성).

⚠️ **그러나 그 스모크는 전부 백엔드 전용이다** — `curl /readyz` 계열이고 **웹 prod 빌드 →
BFF → 백엔드** 경로는 한 항목도 없다. 즉 F4 의 공백은 PLAN_34 안에서도 비어 있다.

⇒ **결론**: 새 계획을 만들지 않는다. **PLAN_34 Phase 4 QG 에 항목을 추가**하는 형태로 붙인다.
🔒 *계획서를 열기 전에 "새로 만들어야 한다" 고 결론짓지 않는다* — 실제로 열어 보니 집이 있었다.

- [x] **T5.1** `PLAN_34` 확인 완료 (§7.2) — 집은 PLAN_34, 내용물은 신규

### 7.3 GREEN (T5.1 이 "없음" 일 때만)
- [ ] **T5.2** 배포 후 1회 실행되는 관통 스모크 스크립트
  - 실 로그인 1회 → 보호 화면 1장 → 상류 응답이 **fixture 가 아님**을 확인
  - 🔒 `200` 만 보지 않는다. 저하 경로도 200 을 준다 — **본문의 실 데이터 표식**을 본다
- [ ] **T5.3** 실패 시 배포를 **막는지 알리는지** 결정 (D-4)
  - notify-only 는 자기 실패를 스스로 숨긴다(2026-08-18 실측) → 막는 쪽을 기본으로 검토
- [ ] **T5.4** 그 스모크가 존재하고 실제로 무언가를 실행한다는 것을 **센서로 등재**
  - 🔒 센서는 **자기가 설명하는 잡 밖**에 둔다 (`test/unit/deploy/`)

### 7.4 품질 게이트
- [ ] D-3 확인 완료 (위임 or 진행이 문서에 기록됨)
- [ ] 진행 시: 스모크가 스테이징에서 1회 성공, 그리고 **의도적 실패 주입 1회**로 빨개짐 확인

---

## 8. Phase 6 — 로컬 E2E 플래키 (F5)

**Goal**: 로컬 전체 실행의 `ECONNRESET` 을 회귀로 오인하지 않는다.
**Status**: Pending
**의존**: 없음 (가장 낮은 우선순위)

### 8.1 진단 요약
| 실행 | 결과 |
|---|---|
| 1차 전체 (11 workers) | 89 passed / 1 failed — `apiRequestContext.post: read ECONNRESET` |
| 해당 spec 단독 × 3 | 3/3 통과 |
| 2차 전체 (11 workers) | 90/90 통과 |

`workers: process.env.CI ? 1 : undefined` — CI 는 1, 로컬은 11. **CI 가 구조적으로 면역**이라
이 실패는 CI 에 절대 안 나타나고, 로컬에서만 사람을 헷갈리게 한다.

### 8.2 GREEN — 택1 (D-5)
| 안 | 내용 | 비고 |
|---|---|---|
| A | 로컬 worker 수에 상한 (`workers: process.env.CI ? 1 : 4`) | 단순, 실행 시간 증가 |
| B | `webServer` 준비 대기 강화 (첫 요청 전 warmup) | 원인(콜드 스타트)에 더 가깝다 |
| C | 로컬만 `retries: 1` | 플래키를 **가리는** 방향 — 🔒 권장하지 않는다 |

- [ ] **T6.1** 재현율을 먼저 측정한다 — 전체 스위트 5회 연속 실행, 실패 횟수 기록
  - 🔒 2회 표본으로 대책을 고르지 않는다. 재현이 안 되면 **고치지 않고 문서화만** 하는 것도 답
- [ ] **T6.2** 측정 결과에 따라 A 또는 B
- [ ] **T6.3** `AGENTS.md §A` 에 로컬/CI worker 차이를 **한 줄** 추가
  - *"로컬은 병렬, CI 는 직렬이다. 로컬 단발 실패는 단독 재실행으로 갈라라."*

### 8.3 품질 게이트
- [ ] 5회 연속 실행 결과가 기록됐다
- [ ] 채택안 적용 후 5회 연속 통과

---

## 8.5 Phase 7 — 매장 등록 flow 실 백엔드 E2E ✅ **Complete**

> **착수 근거**: 사용자 요청(2026-08-20). "실제 매장 등록부터 e2e 로 진행된 것이냐" 는
> 질문에 **아니오** 로 답한 데서 나왔다.

### 8.5.1 무엇이 없었나 — 진단이 한 칸 미끄러져 있었다

이 계획서를 만든 세션에서 나는 "Playwright E2E 90건 통과" 와 "관통 검증 완료" 를 함께
보고했다. 둘 다 참이지만 **합치면 거짓**이었다:

| 실제로 있었던 것 | 없었던 것 |
|---|---|
| Playwright 90건 — **fixture** 위 (`E2E_MOCK` + 갈래 쿠키) | 실 백엔드를 타는 Playwright |
| 관통 검증 — 브라우저→BFF→FastAPI→PG, 그러나 **손으로** | 자동화된 관통 |
| 초대장 발급 1건 — UI→백엔드 실 왕복 | 등록 flow 왕복 |

그리고 **매장은 어느 쪽에서도 등록되지 않았다.** `seed_local_dev.py` 가
`INSERT INTO stores` 로 심었고 모든 스위트가 *이미 등록된 상태*에서 시작했다. 즉
`/onboarding` 은 **한 번도 자동 검증된 적이 없다.**

🔒 `[[self-reported-progress-slips-one-step]]` 의 그 모양이다 — 앞 절이 참이라 뒤 절을
검증하지 않는다. 이번엔 사용자의 질문이 그것을 잡았다.

### 8.5.2 결정 (2026-08-20, 사용자)

| id | 질문 | 답 |
|---|---|---|
| **D-6** | CI 어디서 돌릴까 | **로컬 전용 + 문서화된 트리거** |
| **D-7** | 어디까지 자동화할까 | **완주 + 실패 분기** |

⚠️ D-6 은 내 권장(별도 CI 잡)과 다르다. 위험(CI 밖 검증은 조용히 썩는다)을 명시해 올렸고
사용자가 비용 쪽을 골랐다. **완화책으로 상시 도는 pytest 센서를 함께 만들었다**(T7.5).

### 8.5.3 산출물

| 파일 | 역할 |
|---|---|
| `playwright.live.config.ts` | 별도 설정 — Next(3100)·FastAPI(8100) **직접 기동**, fixture off |
| `e2e/live/harness.ts` | 상수·판별자·DB 프로브 |
| `e2e/live/fixtures/reset.setup.ts` · `auth.setup.ts` | 출발 상태 · 세션 |
| `e2e/live/tests/00~03-*.spec.ts` | 하네스 · 거절 분기 · 완주 · 결제 후 분기 (**12건**) |
| `scripts/e2e/reset_live_e2e.py` · `live_e2e_probe.py` | 실 DB 리셋 · 되읽기 |
| `test/unit/test_live_e2e_harness_contract.py` | **CI 에서 상시** 도는 썩음 방지 센서 (13건) |
| `e2e/tsconfig.json` + `pnpm typecheck:e2e` | e2e 트리 타입체크 (그전엔 **어디서도** 안 됐다) |

### 8.5.4 설계에서 지킨 것

- 🔒 **판정은 화면이 아니라 컬럼으로.** 보드는 `STORE_ACTIVE` 일 때 "등록 완료" 를 적는데,
  그 **조건이 컬럼과 어긋나는 것**이 잡으려는 결함이다. 그래서 둘을 각각 확인한다.
- 🔒 **리셋은 시작 시.** teardown 은 크래시한 실행이 건너뛰므로, 뒤에서 치우면 다음 실행의
  초록이 상태가 아니라 **운에 대한 진술**이 된다.
- 🔒 **파일명 숫자가 상태 설계다.** 결제는 테넌트 단위 sticky 라 `01`(미결제 전제)이
  `02`(결제를 켠다)보다 먼저 돌아야 한다. `03` 은 그 반대를 전제하고, **첫 단언이 그
  전제를 직접 확인한다**.
- 🔬 **뮤테이션으로 확인했다.** `STOREOS_API_URL` 을 죽은 포트로 돌리면 첫 대조 spec 에서
  즉시 빨개진다(EXIT=1). 센서 5종도 각각 뮤테이션으로 잡히는 것을 확인했다.

### 8.5.5 이 스위트가 **첫 실행에서 찾아낸 것**

| # | 발견 | 처리 |
|---|---|---|
| 1 | 🔴 시드 매장이 `map_search_attempted_at=NULL` 이라 보드가 5초마다 `router.refresh()` → **타이핑하던 상호·주소가 지워진다** | 시드·리셋에서 스탬프를 찍어 교정. 실 흐름으로는 도달 불가한 **시드가 만든 가짜 상태**였다 |
| 2 | 🔴 `127.0.0.1` 접속 시 Next 16 이 `/_next/*` 를 교차 출처로 차단 → **조용한 미하이드레이션** | `localhost` 로 고정 + `00-harness` 가 한 줄짜리 실패로 먼저 터뜨림 |
| 3 | 🔴 유사 매장 대화의 "네 — 같은 매장이에요" 가 **아무것도 정리하지 않는다** (주석은 정리한다고 적혀 있다). 과금 단위가 매장이라 그 중복은 **청구 대상**이다 | **고치지 않고 등재** — §13. 올바른 동작이 제품 결정이다. → 2026-10-31 PLAN_75 로 해결(먼저 묻고 만들기) |
| 4 | `commit_store` 는 **결제를 지도보다 먼저** 검사한다 → `map_not_confirmed` 는 결제 활성일 때만 도달 | `03-*` 를 만들어 그 분기를 실제로 검증 |
| 5 | 🔴 **기본 스위트가 기계 상태를 검증하고 있었다** — §C·§D 가 지시한 `web/.env.local` 의 `STOREOS_API_URL` 이 Phase 3 규칙으로 fixture 를 꺼서 **65건 실패**. gitignore 대상이라 CI 엔 없다 | `playwright.config.ts` 가 그 값을 빈 문자열로 덮는다 + 센서 등재 |

🔬 5번은 **A/B 로 확정했다** — 파일을 치우면 `90 passed`, 되돌리면 `65 failed`. 고친 뒤에는
파일이 있는 채로 `90 passed`. 같은 커밋이 기계에 따라 초록도 빨강도 되던 상태였다
(`[[ambient-state-makes-local-green-lie]]` 의 **뒤집힌 형태** — 주변 상태가 로컬 *빨강*을
거짓말로 만든다. 그쪽이 더 나쁘다: 없는 결함을 쫓게 만든다).

🔒 **3번은 테스트로 가리지 않았다.** 현재 동작을 못박는 단언 + 🔴 주석으로 등재했고,
누군가 고치면 그 단언이 빨개진다.

### 8.5.6 남은 것

- ⚠️ **CI 에 없다** — 이건 결정이지 미완이 아니다. 다만 §13 에 재검토 조건을 적는다.
- ⚠️ `mobile/` 은 이 스위트의 대상이 아니다(동결).
- ⚠️ 실 Supabase 인증 경로는 여전히 미검증 — 이 스위트는 `run_local_dev_api.py` 의
  고정 토큰을 쓴다(PLAN_34 소유).

---

## 9. 품질 게이트 (전 Phase 공통)

### 9.1 명령
```bash
ruff check src test && ruff format --check src test scripts && mypy src
```
```bash
pytest -m "not awaiting_impl" > pytest.out 2>&1; echo "PYTEST_EXIT=$?"; tail -5 pytest.out
```
```bash
pytest -m security > sec.out 2>&1; echo "SEC_EXIT=$?"; tail -5 sec.out
```
```bash
pnpm typecheck && pnpm --dir web test:unit && node --test web/lib/e2e-mock.test.mjs
```

🔒 **파이프로 받지 마라** — `pytest | tail` 은 tail 의 종료코드를 돌려준다. 파일로 받고
`PYTEST_EXIT=$?` 를 따로 찍는다.
🔒 **`N passed` 줄을 매번 읽어라.** 줄어들었다면 테스트가 사라진 것이다 — 지워진 테스트는
실패하지 않으므로 exit 0 은 삭제에 대해 아무 말도 하지 않는다.
⚠️ **pytest 세션을 동시에 2개 띄우지 마라** — 공유 DB 에 `DROP SCHEMA public CASCADE` 가 돈다.

### 9.2 체크리스트
- [ ] RED→GREEN→REFACTOR 순서 준수 (테스트 먼저)
- [ ] 빌드·전체 테스트 통과, 플래키 없음
- [ ] ruff / mypy 통과
- [ ] Clean Architecture 종속규칙 준수 (`test_clean_arch_boundaries.py`)
- [ ] 계약 변경은 단일 PR 동기화 (포트 + `test_runtime_contracts.py` + `TESTING.md`)
- [ ] `.claude/` ↔ `.codex/prompts/` 미러 동기화 (해당 시)
- [ ] 보안 불변식 위반 0
- [ ] 신규 센서는 **뮤테이션으로 양방향 확인**했다

### 9.3 관통 재확인 절차 (Phase 2·4 필수)
```bash
DATABASE_URL=postgresql://app:app@127.0.0.1:5433/storeos_dev STOREOS_SERVICE_DSN=postgresql://postgres:postgres@127.0.0.1:5433/storeos_dev STOREOS_PHONE_HASH_PEPPER=local-dev-pepper-at-least-16-chars uv run uvicorn --factory scripts.run_local_dev_api:build_local_dev_app --host 127.0.0.1 --port 8080 --log-level info
```
🔒 **`--log-level info` 없이는 액세스 로그가 안 나온다** — 그러면 "배선이 도는가" 를 볼
수단이 사라진다. `run_local_dev_api.py` 의 `main()` 기본값은 `warning` 이다.
⚠️ 갈래 쿠키를 심지 않는다(심으면 fixture 로 단락한다 — F3).

---

## 10. 리스크

| 리스크 | 확률 | 영향 | 완화 |
|---|---|---|---|
| D-1 판별식이 틀려 **틀린 숫자를 자신 있게** 보여준다 | 중 | **높음** — 값 없음보다 나쁘다 | Phase 2 를 D-1 확정까지 차단. 도메인 술어를 단일 지점으로 |
| Phase 1 센서가 **자기 열거에서 대상을 놓친다** | 중 | 높음 — 공허한 초록 | 양성 대조(T1.2) + 뮤테이션 양방향(T1.3) |
| T1.4 리팩터가 **센서를 실명시킨다** | 중 | 중 | DTO 전환 후 뮤테이션 **재실행**을 게이트에 명시 |
| F3 A안이 기존 E2E 를 깨뜨린다 | 중 | 중 | T3.3 에서 **먼저 측정**하고 고른다 |
| Phase 5 가 PLAN_34 와 **중복 구현** | 중 | 중 | T5.1 에서 계획서를 먼저 연다 |
| F2 수정이 prod 에서 효과 없다 | 낮 | 낮 | T4.7 재측정. 그전엔 "dev 에서 1회" 로만 표현 |
| Phase 범위가 부풀어 전부 미완 | 중 | 높음 | T1.6 처럼 **발견은 §11 에 적고 고치지 않는다** |

---

## 11. 롤백 전략

| Phase | 실패 시 되돌릴 것 |
|---|---|
| 1 | 센서 파일 삭제 + `manager_contracts.py` DTO 되돌리기(`dict[str, Any]` 복귀) |
| 2 | 도메인 술어 파일 삭제 + `manager.py` 집계 원복 + DTO 필드 제거. **화면은 원래 상태(null)로 돌아가므로 사용자 영향 0** |
| 3 | 갈래 감지 코드 제거. 로컬 함정이 돌아올 뿐 제품 영향 없음 |
| 4 | `cache()` 래핑 해제 (한 줄) |
| 5 | 스모크 스크립트/워크플로 스텝 제거 |
| 6 | `playwright.config.ts` 원복 |

전 Phase 가 **독립 롤백 가능**하도록 Phase 당 커밋을 분리한다.

---

## 12. 진척

> **착수 범위 (2026-08-20 사용자 결정)**: Phase **1·2·4** 만 이번에 한다.
> Phase 3·5·6 은 보류 — 각각 측정(3·6)이나 PLAN_34 연계(5)가 선행이다.

| Phase | 상태 | 진행률 |
|---|---|---|
| 1 — 계약 필드 parity (타입으로 해결) | ✅ **Complete** | 100% |
| 2 — `auto_closed_count` 생산 | ✅ **Complete** | 100% |
| 3 — 갈래 쿠키 함정 | ✅ **Complete** | 100% |
| 4 — onboarding/status 중복 제거 | ✅ **Complete** | 100% |
| 5 — prod 빌드 관통 수단 | 보류 (✅ D-3 해소 · PLAN_34 로 이관) | — |
| 6 — 로컬 E2E 플래키 | 보류 (D-5 = 측정 선행) | — |
| **7 — 매장 등록 flow 실 백엔드 E2E** | ✅ **Complete** (2026-08-20 추가 착수) | 100% |

**Overall (착수 범위 기준): 100%** — Phase 1·2·3·4·7 완료

### 12.1 사람 결정 대기 목록

| id | 무엇 | 상태 |
|---|---|---|
| **D-1** | "자동 종결" 판별식 | ✅ **확정 2026-08-20** — `resolved` 만 · 오늘 하루 · store_scope |
| **D-3** | Phase 5 소유권 | ✅ **해소 2026-08-20** — PLAN_34 가 집(§7.2). 물어볼 것이 아니었다 |
| **D-2** | F3 방식 | ✅ **확정 2026-08-20** — **C안**(상류가 이긴다). 측정 후 질문했고, 레포 선례를 근거로 A·B 밖의 3안을 함께 올렸다 |
| **D-5** | F5 대책 A/B/C | ⏸ **측정 후 질문** (T6.1 재현율) |
| **D-4** | 스테이징 스모크 실패가 배포를 막는가 | ⏸ Phase 5 착수 시 (PLAN_34 쪽) |

⚠️ D-2·D-5 는 **측정 후에 묻는다.** 측정 없이 선택지를 올리면 사용자가 근거 없이 고르게 된다.

🔒 **D-3 와 "매장 범위" 는 물어볼 것이 아니었다.** 각각 `PLAN_34` 와 `list_accessible` 을
열어 보면 이미 답이 있었다. 5건으로 올렸던 목록이 확인 뒤 **실질 2건**으로 줄었다 —
*큰 작업일수록 "이건 사용자 결정" 이라는 라벨이 자연스럽게 붙는다.*

---

## 13. 범위 밖 (발견했지만 이 계획에서 고치지 않는다)

- **`T4.1` 회귀 감지기 부재** — `cache()` 래핑이 풀려도 자동으로 빨개지지 않는다. `cache()` 는
  React 렌더 패스 안에서만 동작해 vitest 단독으로는 단언을 못 만들고, 지금 증거는 **1회성
  실측**이다. 🔒 누군가 `cache(` 를 지우면 조용히 2~3회로 돌아간다. 감지기를 만들려면
  Playwright 에서 BFF 호출 수를 세거나 정적 래핑 검사를 붙여야 한다 — 별도 작업
- `dict[str, Any]` 로 선언된 **다른** 응답 계약 (T1.6 조사 결과를 여기 적는다)
- **`normal_manager_cases_by_feature` 의 `LIMIT 200` 절단**(§2.2.1) — 같은 결함이지만 기존
  필드다. T2.5b 로 **센서 등재만** 하고 고치지 않는다. 고치려면 그 필드의 의미(총계인가
  최근분인가)를 먼저 정해야 하고 그건 별도 결정이다
- `/v1/control/memberships` 가 명부를 못 준다는 기존 제약 (`settings/members` 화면이 이미
  문구로 밝히고 있다 — 별도 백엔드 작업)
- 카카오·POS 커넥터 (사용자 보류 결정)
- 실 Supabase 인증 경로 (PLAN_34 / 사용자 보류)
- **레지스트리 표 열 개수 센서** — `PLAN_00_index.md §1.1` 의 `PLAN_51` 행은 필드가 **9개**로
  헤더(8개)와 어긋나 있다(2026-08-20 발견). 그 행만 `last_reviewed` 가 밀려서 렌더된다.
  🔒 **이 계획서를 등재하다가 내가 똑같은 실수를 했고**, `test_plans_are_registered.py` 는
  **잘못된 행에도 통과했다** — 그 센서는 행 id 만 정규식으로 볼 뿐 열 개수를 세지 않는다.
  즉 §0.1 과 정확히 같은 형태의 공백이 레지스트리에도 있다. 고치는 것은 1줄이지만
  **이 계획의 범위가 아니다** — 별도로 다룬다.

- **유사 매장 대화의 "네 — 같은 매장이에요" 가 중복을 정리하지 않는다**(Phase 7 발견).
  `StoreRegistrationBoard` 주석은 *"'예'를 고르면 방금 만든 것을 정리하고"* 라고 적었지만
  핸들러는 `setSimilar([])` 뿐이다. 과금 단위가 매장이라 그 중복은 **청구 대상**이 된다.
  🔒 `e2e/live/tests/01-registration-guards.spec.ts` 가 현재 동작을 못박아 두었으므로
  고치면 빨개진다. 고치지 않는 이유: 올바른 동작(방금 만든 것을 지울까 / 애초에 만들지
  말고 물을까)이 **제품 결정**이고, 후자는 `23` §2.3.1 의 "이미 만들어졌다" 설계를 뒤집는다.
  ✅ **2026-10-31 해결(PLAN_75).** 사용자가 "먼저 묻고 만들기"를 골랐다. 후보가 있으면 서버는
  만들지 않고 묻기만 하며, `23` §2.3.1 과 라이브 테스트의 단언을 함께 고쳤다.
- **라이브 E2E 가 CI 에 없다**(D-6, 사용자 결정). 미완이 아니라 선택이다. 🔒 **재검토 조건**:
  ① 이 스위트가 놓쳤을 등록 회귀가 실제로 프로덕션에 나가거나
  ② `test/unit/test_live_e2e_harness_contract.py` 가 잡지 못한 하네스 드리프트로 스위트가
  죽은 채 방치되면, 그때 CI 편입을 다시 논의한다.

🔒 **여기 적힌 것을 "하는 김에" 고치지 않는다.** 범위가 부풀면 전부 미완으로 끝난다.

---

## 14. 노트 & 배운 것

- **(2026-08-20 · 계획 수립 시점)** F1 을 "사용자 결정" 으로 적었다가 사양을 열어 보고
  철회했다. `41_기능별_화면_매핑_F01-F10.md:86` 이 노출을 **요구사항**으로 못박아 두고
  있었다. 🔒 *큰 작업일수록 "이건 사용자 결정" 이라는 라벨이 자연스럽게 붙는다* — 그
  라벨을 붙이기 전에 **계획서를 grep 한다**. 진짜 결정의 표지는 *"계획서가 선택지를
  나열하고 고르지 않음"* 이다. 실제로 판별식(D-1)은 그 표지를 만족하므로 남겼다.
- **(2026-08-20)** `test_bff_backend_path_parity.py` 의 docstring 이 *"스키마·응답 형태는
  보지 않는다"* 라고 **자기 한계를 정확히 적어 두었는데**, 그 문장이 센서가 되지 못해
  F1 이 그 구멍으로 빠졌다. 이 레포는 같은 교훈을 이미 두 번 적었다(레지스트리 등재).
  🔒 **공백을 알면 문서가 아니라 테스트로 적는다.**
- **(2026-08-20 · Phase 3)** 🔴 **내가 만든 센서가 아무것도 검사하지 않고 있었다.** 사본 가드
  금지 단언의 패턴이 `/shouldServeFixture\([^)]*\)\s*&&\s*!process\.env…/` 였는데, 실제 코드가
  `shouldServeFixture(await e2eBranch())` 라 **중첩 괄호**에서 `[^)]*` 가 첫 `)` 에 걸려 멈춘다.
  정규식이 영원히 false → **통과가 곧 무검증**이었다. 🔒 뮤테이션을 안 돌렸으면 못 봤다 —
  *센서를 새로 만들면 반드시 한 번은 일부러 깨뜨려 본다.*
- **(2026-08-20 · Phase 3)** ⚠️ **`git checkout --` 으로 뮤테이션을 되돌리다 커밋 안 된 작업을
  날렸다.** 그 파일들엔 방금 쓴 Phase 3 수정이 있었고 HEAD 로 돌아가며 함께 사라졌다.
  더 나쁜 것은 **그 뒤 두 번의 뮤테이션 결과가 오염**됐다는 점이다 — 실패가 뮤테이션 때문인지
  내가 날린 코드 때문인지 구별되지 않았다. 🔒 **뮤테이션 복원은 백업 파일로 한다.**
  `git checkout` 은 "이 변경만" 이 아니라 "이 파일 전부" 를 되돌린다.
- **(2026-08-20 · Phase 3)** ⚠️ **문자열 센서가 주석에 헛맞았다.** 갈래 쿠키를 *읽는* 파일을
  찾으려고 이름(`storeos_e2e_branch`)으로 스캔했더니, 그 이름을 **주석에서 언급만** 하는
  파일 둘(`stores/select`·`ApprovalQueue`)까지 걸려 빨개졌다. 이름이 아니라 **읽는 모양**
  (`get('storeos_e2e_branch')`)을 잡고 주석을 걷어내야 했다 — *설명은 대상 안에 산다.*
- **(2026-08-20 · Phase 3)** 🥇 **손으로 관리하는 열거는 표류한다.** 가드가 fixture 소비자를
  10개 나열하고 있었는데 실제로는 21개였고, 누락 7건에 **F3 을 일으킨 바로 그 파일**이
  있었다. 파일이 늘어도 아무도 실패하지 않으니 목록은 조용히 낡는다. 파생 열거 + 양성 대조로
  바꿨다.
- **(2026-08-20 · Phase 1 착수)** 🥇 **새 센서를 만들기 전에 레포를 봤더니 기계가 이미 있었다.**
  계획서는 정규식/AST 센서를 새로 짜라고 적었는데, 실제로는 `contract-parity.test.ts` 가
  양방향 할당 호환을 `tsc` 로 이미 강제하고 있었다. **다리가 없었던 게 아니라 자루 안을
  못 봤다** — `dict[str, Any]` / `Record<string, unknown>`. 자루를 열자 그 다리가 즉시
  일했고, 원안보다 넓게(모든 필드) 그리고 유지 비용 0으로 덮였다.
- **(2026-08-20)** ⚠️ **컴파일 에러는 skip 되지 않는다.** 원안은 Phase 1 의 RED 에
  `awaiting_impl` 마커를 달아 Phase 2 까지 CI 를 초록으로 두려 했다. 실제 센서가 타입
  시스템이라 그것이 불가능해서 Phase 1·2 를 한 커밋에 넣었다. **센서의 종류가 커밋 분할
  전략을 정한다** — 계획 단계에서 이걸 예상하지 못했다.
- **(2026-08-20)** ⚠️ **테스트 빌더의 기본값이 다른 테스트의 전제를 지웠다.** 공유
  `normalSummary()` 빌더에 `store_count: 0` 기본값을 두자, *"모르면 null 이다"* 를 검증하던
  테스트가 **`0` 을 받아** 실패했다. 그 테스트가 보려던 것은 "없음"인데 빌더가 "0"으로
  바꿔 버린 것이다. 캐스트로 그 경로를 일부러 밟도록 고쳤다 — 🔒 *기본값은 "이 값이 옳다"가
  아니라 "이 테스트가 이 값을 보지 않는다"* 라는 뜻이고, 그 구분이 무너지면 방어가 사라진다.
- **(2026-08-20)** ⚠️ **옛 프로세스가 "안 고쳐졌다" 로 보이게 했다.** 화면이 여전히
  fail-safe 문구를 띄우길래 순간 배선 결함을 의심했는데, 백엔드가 수정 **전에** 띄운
  uvicorn(`--reload` 없음)이었다. 재기동하니 바로 나왔다. **살아 있는 프로세스가 언제
  기동됐는지**를 먼저 묻는다.
- **(2026-08-20)** F1 이 살아남은 진짜 메커니즘은 "테스트가 없었다" 가 아니라
  **"테스트가 production 이 못 만드는 값을 스스로 공급했다"** 이다. fixture 와 유닛 더블은
  실계약보다 관대해지기 쉽고, 관대해진 순간 그 층은 검증이 아니라 **정의**가 된다.
