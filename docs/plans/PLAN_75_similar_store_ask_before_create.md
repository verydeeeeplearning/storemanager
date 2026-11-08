# Implementation Plan: 유사 매장은 먼저 묻고 만들기

**Status**: Complete
**Started**: 2026-10-31
**Last Updated**: 2026-10-31

**CRITICAL INSTRUCTIONS**: 각 Phase를 마칠 때마다 다음을 수행합니다.
1. 완료한 작업의 체크박스를 표시합니다.
2. 품질 게이트 명령을 실행합니다.
3. 품질 게이트 항목이 모두 통과했는지 확인합니다.
4. "Last Updated" 날짜를 갱신합니다.
5. Notes 절에 배운 점을 기록합니다.

품질 게이트를 건너뛰거나 실패한 상태로 다음 Phase로 가지 않습니다.

## Overview

### Feature Description

매장을 추가할 때 같은 계정 안에 주소가 같은 매장이 있으면 '이미 등록한 매장인가요?'를 1회 묻습니다([D3]). 지금 백엔드는 첫 요청에서 매장을 먼저 만들고 후보를 함께 돌려줍니다(`src/infrastructure/api/onboarding.py`의 `create_store`). 그런데 만든 초안을 지우는 경로가 없어서 다음 결함이 생겼습니다.

- 점주가 '네, 같은 매장입니다'라고 답해도 방금 만든 초안이 남습니다. 과금 단위가 매장이므로 이 초안은 청구 대상이 될 수 있습니다(PLAN_53 §13 3번, `e2e/live/tests/01-registration-guards.spec.ts`).
- 등록 진행 화면(`StoreRegistrationBoard`)의 '아니요, 별도 매장입니다'는 `confirmedDistinct: true`로 한 번 더 요청하므로 초안이 2개가 됩니다(PLAN_74 Notes의 기존 결함).

사용자는 2026-10-31에 "먼저 묻고 만들기"를 골랐습니다. 따라서 비슷한 매장이 있고 `confirmedDistinct`가 없으면 서버는 매장을 만들지 않고 후보만 돌려줍니다. '별도 매장'으로 답하면 그때 1개를 만듭니다. 이 흐름은 `31` §2 순서도('예 — 같은 매장'이면 입력으로 돌아감)와 시퀀스(`confirmed_distinct=true`로 다시 요청한 뒤 초안 생성)와 같습니다.

### Success Criteria

- [x] 비슷한 매장이 있고 `confirmedDistinct`가 없으면 응답은 `200 { store: null, similar: [...] }`이고 매장이 생기지 않습니다.
- [x] `confirmedDistinct: true`로 다시 요청하면 매장이 정확히 1개 생기고 `similar`는 비어 있습니다.
- [x] 비슷한 매장이 없으면 지금처럼 바로 만들고 지도 검색을 예약합니다.
- [x] 두 화면(첫 안내, 등록 진행)에서 '같은 매장'은 아무것도 만들지 않고, '별도 매장'은 1개만 만듭니다.
- [x] 409를 쓰지 않는다는 결정([D3], `23` §2.3.1)과 UNIQUE를 만들지 않는다는 결정은 그대로입니다.
- [x] 매장을 만들 때마다 같은 트랜잭션에서 감사 기록 1행이 남습니다. 등록자, 상호·주소·업종, 유사 후보 제시 여부, '별도 매장' 응답, 그때 조회한 후보를 담습니다(`32` §7).

## Architecture Decisions (Clean Architecture)

### Layer Mapping for This Feature

| Layer | Components | Responsibility |
|-------|-----------|---------------|
| Domain | 변경 없음 | 매장 상태 전이표(`DRAFT → ACTIVE`)는 그대로 |
| Application | 변경 없음 | 매장 생성은 기존대로 API 계층의 온보딩 서비스가 수행 |
| Infrastructure | `PostgresOnboardingService.create_store`, `StoreCreateDTO`, `create_store_route` | 유사 매장이 있으면 만들지 않고 후보만 응답, 만들지 않았으면 지도 검색을 예약하지 않음 |
| Presentation | `StoreRegistrationBoard`, `FirstRunGuide`, BFF(변경 없음, 통과) | 응답의 `store` 유무로 '만들었는지'를 판단하고, '별도 매장'만 다시 요청 |

### Key Decisions

| Decision | Rationale | Trade-offs |
|----------|-----------|------------|
| 만들지 않고 묻기(`store: null`) | 지울 경로 없이 중복 초안이 생기지 않습니다. 사용자의 2026-10-31 선택입니다 | 분점·양수도 등록에 요청이 1번 더 듭니다 |
| 200 유지, 409 금지 | [D3] 결정과 `ix_stores_similar` NON-UNIQUE 스키마를 그대로 따릅니다 | 클라이언트가 `store` 유무를 확인해야 합니다 |
| 삭제 API를 만들지 않음 | 삭제 정책(완전 삭제와 보관), 딸린 기록, 감사 기록을 새로 정해야 하므로 범위를 넘습니다 | 이미 남아 있는 옛 중복 초안은 이번 변경으로 지워지지 않습니다 |
| BFF는 그대로 통과 | BFF는 응답 본문을 바꾸지 않으므로 계약 변경이 그대로 전달됩니다 | 없음 |

## Dependencies

### Required Before Starting
- [x] 사용자 방식 선택(2026-10-31, 먼저 묻고 만들기)
- [x] 통합 시험용 로컬 Postgres(`STOREOS_TEST_ADMIN_DSN`)

### External Dependencies
- 없음(새 패키지 없음)

## Test Strategy

| Test Type | Coverage Target | Purpose |
|-----------|-----------------|---------|
| 통합(실제 Postgres) | 생성 분기 3가지 | 유사 있음·없음·별도 확인 응답과 실제 행 수 |
| 컴포넌트 단위 | 두 화면의 답 2가지 | 다시 요청하는 횟수와 화면 안내 |
| E2E(대역 모드) | 기존 첫 안내·등록 진행 spec | 문구와 흐름 회귀 확인 |

## Implementation Phases

### Phase 1: 백엔드 계약
**Goal**: 유사 매장이 있으면 만들지 않고 후보만 응답합니다.
**Status**: Complete

#### RED: Write Failing Tests First
- [x] Test 1.1: 같은 주소의 두 번째 요청은 `store`가 null이고 그 주소의 매장은 1개뿐입니다.
  - File(s): `test/integration/test_onboarding_api_pg.py`
- [x] Test 1.2: 이어서 `confirmedDistinct: true`로 요청하면 매장이 1개 생기고 `similar`가 비어 있습니다(그 주소의 매장 2개).

#### GREEN: Implement to Make Tests Pass
- [x] Task 1.3: `StoreCreateDTO.store`를 선택 값으로 바꾸고, `create_store`가 유사 매장이 있고 `confirmed_distinct`가 아니면 INSERT 없이 후보만 돌려줍니다.
- [x] Task 1.4: `create_store_route`는 매장을 만들었을 때만 지도 검색을 예약합니다.
- [x] Task 1.5: `web/lib/api/generated.ts`를 다시 생성합니다(`uv run python scripts/tools/generate_openapi_types.py`).

#### REFACTOR
- [x] Task 1.6: 모듈 docstring과 `StoreCreateDTO` 설명을 새 계약으로 고칩니다.

#### Quality Gate
- [x] 통합 시험 통과(실제 Postgres)
- [x] `ruff check`, `ruff format --check`, `mypy`(설정이 있는 범위)
- [x] `test/harness/test_no_blocking_uniqueness.py`, `test/harness/test_clean_arch_boundaries.py` 통과
- [x] `pnpm api:check` 통과

### Phase 2: 두 화면의 흐름
**Goal**: 두 화면이 응답의 `store` 유무로 판단하고, '별도 매장'만 다시 요청합니다.
**Status**: Complete

#### RED: Write Failing Tests First
- [x] Test 2.1: 첫 안내에서 후보만 오면 위치 단계로 넘어가지 않고 질문을 보입니다. '별도 매장'은 `confirmedDistinct: true`로 1번 다시 요청하고, '같은 매장'은 요청하지 않으며 새 매장을 만들지 않았다고 말합니다.
  - File(s): `web/components/FirstRunGuide.test.tsx`
- [x] Test 2.2: 등록 진행에서 '별도 매장'은 1번만 다시 요청하고, '같은 매장'은 요청하지 않고 입력을 비웁니다.
  - File(s): `web/components/StoreRegistrationBoard.industry.test.tsx`

#### GREEN
- [x] Task 2.3: `FirstRunGuide`의 매장 추가 결과 처리와 두 답의 동작을 고칩니다.
- [x] Task 2.4: `StoreRegistrationBoard`의 '같은 매장' 처리와 주석을 고칩니다.
- [x] Task 2.5: 등록 진행의 '아니요, 별도 매장입니다'도 요청 중에는 잠급니다. 두 번 누르면 별도 매장이 2개 만들어지기 때문입니다(첫 안내는 Task 2.3에서 이미 잠금).
- [x] Task 2.6: 대역 모드 E2E에 두 화면의 두 답을 확인하는 시험 4개를 추가합니다(`e2e/tests/first-run-guide.spec.ts`, `e2e/tests/onboarding-grace.spec.ts`). 그전에는 비슷한 매장 질문을 확인하는 대역 E2E가 없었습니다.

#### Quality Gate
- [x] 관련 컴포넌트·문구 센서 시험 통과(`grace-copy`, `font-subset`, `style-classes`)
- [x] `pnpm typecheck`, `pnpm lint`
- [x] 대역 모드 E2E(`first-run-guide`, `onboarding-grace`, `store-detail`) 통과

### Phase 3: 문서와 센서
**Goal**: 명세, 계획, 결함 등재를 새 계약에 맞춥니다.
**Status**: Complete

- [x] Task 3.1: `docs/application/20_아키텍처/23_API_계약_및_BFF_설계.md` §2.3.1의 응답 예시와 설명을 고칩니다.
- [x] Task 3.2: `e2e/live/tests/01-registration-guards.spec.ts`가 '같은 매장' 뒤 그 주소의 매장이 1개뿐임을 단언하도록 고칩니다(실제 백엔드가 없어 이번에는 실행하지 않음).
- [x] Task 3.3: PLAN_53 §13 3번과 PLAN_74 Notes의 기존 결함 항목에 해결 기록을 남깁니다.
- [x] Task 3.4: PLAN_00 §1.1 표에 이 계획을 등록합니다.

#### Quality Gate
- [x] `test/harness/test_plans_are_registered.py` 통과
- [x] 브라우저에서 두 화면의 질문 흐름 확인(대역 모드, 요청 가로채기)

### Phase 4: 매장 등록 감사 기록
**Goal**: `32` §7의 '매장 등록' 감사 항목(등록자, 상호·주소·업종, 유사 후보 제시 여부와 사용자 응답)을 기존 `audit_log`에 남깁니다.
**Status**: Complete

사용자는 2026-10-31에 "매장을 만들 때만 기록"을 골랐습니다. 매장을 만들지 않은 질문 응답은 기록하지 않습니다. 또한 '같은 매장' 답은 서버로 보내지 않으므로 기록할 수 없으며, 이 답으로는 매장이 생기지 않아 과금 분쟁의 근거가 될 행도 없습니다.

| 항목 | 값 |
|------|-----|
| 표 | `audit_log`(새 저장소와 마이그레이션 없음, `32` §7 "기존 Audit Event 계약을 재사용") |
| `action` | `onboarding.store.registered` |
| `target` | `store:<매장 id>` |
| `actor_id` | 등록자 id가 UUID이면 그 값, 아니면 NULL(`control_plane`의 회원 감사 기록과 같은 방식) |
| `diff_ref` | JSON 문자열: `actor_id`, `actor_role`, `name`, `address`, `biz_type`, `similar_presented`, `confirmed_distinct`, `similar_candidates` |

`similar_candidates`는 매장을 만들기 직전에 같은 조건으로 다시 조회한 후보입니다. 질문 응답과 확인 요청 사이에 다른 매장이 추가되거나 지워지지 않았다면 사용자가 본 후보와 같습니다.

#### RED: Write Failing Tests First
- [x] Test 4.1: 후보 없이 만든 매장은 감사 기록 1행이 있고 `similar_presented`와 `confirmed_distinct`가 거짓이며 후보가 비어 있습니다.
  - File(s): `test/integration/test_onboarding_api_pg.py`
- [x] Test 4.2: 질문 응답(매장을 만들지 않음)은 감사 기록을 남기지 않고, '별도 매장' 재요청으로 만든 매장은 후보와 응답을 담은 감사 기록 1행을 남깁니다.

#### GREEN
- [x] Task 4.3: `create_store`가 매장 INSERT, 등록 이력과 같은 트랜잭션에서 감사 기록을 씁니다.

#### Quality Gate
- [x] 통합 시험 통과(실제 Postgres)
- [x] `ruff check`, `ruff format --check`, `mypy`
- [x] `test/harness/test_clean_arch_boundaries.py` 통과
- [x] `23` §2.3.1과 `32` §7의 설명이 구현과 맞습니다

## Risk Assessment

| Risk | Probability | Impact | Mitigation |
|------|-------------|--------|------------|
| 다른 클라이언트가 `store`를 항상 있다고 가정 | Low | Med | 웹의 호출 지점(두 화면)만 있음을 검색으로 확인하고 생성 타입을 다시 만듭니다 |
| 통합 시험용 DB가 공유 DB를 덮어씀 | Med | High | 전용 컨테이너와 포트를 따로 띄우고 DSN을 지정합니다 |
| 이미 남은 옛 중복 초안 | Med | Low | 이번 범위 밖입니다. 삭제 기능이 필요하면 별도 계획으로 다룹니다 |

## Rollback Strategy

### If Phase 1 Fails
- `src/infrastructure/api/onboarding.py`, `test/integration/test_onboarding_api_pg.py`, `web/lib/api/generated.ts`를 되돌립니다.

### If Phase 2 Fails
- `web/components/FirstRunGuide.tsx`, `web/components/StoreRegistrationBoard.tsx`와 두 시험 파일을 되돌립니다.

### If Phase 3 Fails
- 문서 변경만 되돌립니다.

### If Phase 4 Fails
- `src/infrastructure/api/onboarding.py`의 감사 기록 함수와 호출, 시험 2개를 되돌립니다. 표와 데이터 구조는 바꾸지 않으므로 되돌릴 마이그레이션이 없습니다.

## Progress Tracking
- Phase 1: 100%
- Phase 2: 100%
- Phase 3: 100%
- Phase 4: 100%

Overall: 100%

## Notes & Learnings
- 2026-10-31 `23` §2.3.1은 첫 응답에 `store`가 있다고 적었고, `31`의 순서도와 시퀀스는 확인 뒤에 만든다고 그렸습니다. 두 명세가 어긋났고 백엔드는 앞의 것을, 등록 진행 화면은 뒤의 것을 따랐습니다. 사용자 선택에 따라 `31`의 흐름으로 맞추고 `23`을 고칩니다.
- 명세 `23` §2.3.1의 "`confirmed_distinct=true`와 제시했던 후보는 감사 기록에 남긴다(`32` §7)"는 처음에는 구현되어 있지 않았습니다. 사용자 요청으로 같은 날 Phase 4에서 구현했습니다.
- 2026-10-31 검증 결과입니다. 실제 Postgres 통합 시험(전용 컨테이너, 온보딩 API·스키마·UNIQUE 금지·계층 경계 44개), `ruff check`·`ruff format --check`·`mypy`(onboarding.py), 웹 단위 시험, `tsc`(웹·e2e), `eslint`, `uv run python scripts/tools/generate_openapi_types.py --check`, `test_plans_are_registered.py`가 통과했습니다. 대역 모드 E2E는 `first-run-guide`·`onboarding-grace`·`store-detail`·`consent-terms` 40개가 통과했습니다.
- 새 E2E 시험 4개가 실제로 결함을 잡는지 확인했습니다. 첫 안내의 '별도 매장'을 질문만 닫던 예전 동작으로, 등록 진행의 '같은 매장'을 입력을 비우지 않는 동작으로 잠시 되돌리자 해당 시험 2개가 실패했고, 코드는 바로 원래대로 복구했습니다.
- `pnpm api:check`는 맨 `python`으로 실행되어 '계약이 어긋났다'고 보고했습니다. 같은 검사를 `uv run python`으로 실행하면 통과합니다. 타입은 `uv run python`으로 생성했으므로 인터프리터 차이이며 계약 차이가 아닙니다.
- 대역 E2E의 첫 실행에서 `store-detail` 6개가 실패했습니다. 07:59부터 실행 중이던 개발 서버의 렌더 작업자가 반복해서 죽은 상태('Jest worker encountered 2 child process exceptions')였고, 서버를 다시 시작하자 통과했습니다. 새 서버의 첫 실행에서는 `consent-terms`의 '동의를 마치면 다시 묻지 않는다'가 5초 제한을 넘었습니다. 첫 화면 컴파일에 약 4초가 걸렸기 때문이며, 컴파일이 끝난 뒤 다시 실행하자 통과했습니다. 두 경우 모두 이 계획이 바꾼 코드와 관계없습니다.
- 라이브 E2E(`e2e/live/tests/01-registration-guards.spec.ts`)는 실제 백엔드와 DB 확인 도구가 필요해 실행하지 않았습니다. 타입 검사와 시험 목록 확인만 통과했습니다. 따라서 실제 백엔드까지 이어진 두 화면의 등록 흐름은 확인하지 않았습니다.
- 이미 DB에 남아 있는 예전 중복 초안은 이번 변경으로 지워지지 않습니다. 삭제가 필요하면 삭제 정책과 감사 기록을 포함한 별도 계획이 필요합니다.
- 2026-10-31 Phase 4 검증 결과입니다. 감사 시험 2개는 구현 전에 실패했고(감사 기록 0행) 구현 뒤 통과했습니다. `audit_log`는 `app` 롤로 쓰며, 다른 API 코드(회원, 연결 설정)와 같은 방식입니다. `actor_id` 열은 UUID이므로 UUID가 아닌 신원은 열을 비우고 `diff_ref`의 `actor_id`로 남깁니다.
