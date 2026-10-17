# mset 보고서: 아침 점검 점주 설정 (사용자 결정 D2-10)

상태: 완료 (미완료 항목은 7절)
작업 트리: `C:/Users/aquap/.codex/worktrees/p71-mset`, DB: `storeos_p71_mset`, migration 배정: 0252~0253
로그 위치: `C:/Users/aquap/AppData/Local/Temp/claude/C--Users-aquap-Desktop---------/2260707d-6b80-414f-9dee-74b5e8e68e76/scratchpad/mset/`

## 1. 목표

사용자 결정 D2-10에 따라 아침 점검의 켜기 여부(법적·동의 근거 확인 포함), 점검 시각, 매장 월 비용 한도를 운영자가 아니라 점주가 설정 화면에서 정하게 합니다. 시스템 기본값은 꺼짐입니다.

- 백엔드: 매장별 설정에 점검 시각과 월 비용 한도를 추가하고, 켤 때 한도와 시각이 없으면 서버가 거절합니다. 켜기에는 근거·동의 확인이 필요하고 확인한 사람과 시각을 감사 기록으로 남깁니다.
- 운영 env의 매장 월 비용 한도는 폐지하고, 매장 설정이 없으면 켤 수 없습니다. 시스템 안전 상한은 별도 상수로 둡니다.
- 웹: 설정 영역에 '아침 점검' 화면을 추가합니다.

## 2. 현재 상태 확인

작업 트리는 W 후보 m21 복사본이며 p7h의 아침 점검 구현(0218~0220)이 이미 들어 있었습니다. 변경 전 상태는 다음과 같았습니다.

- 설정 행은 tick이 활성 매장마다 '켜짐'으로 만들었습니다(`adopt_stores`). 점주 동의 근거가 없었습니다.
- 점검 시각은 상수 09:30, 매장 월 비용 한도는 필수 환경 변수 `MANAGER_MORNING_CHECK_MONTHLY_BUDGET_KRW`였습니다. 설정 API는 켜기/끄기 CAS 하나뿐이었고 화면은 없었습니다.
- 전역 플래그 `MANAGER_MORNING_CHECK_ENABLED`가 꺼져 있으면 서비스 자체가 만들어지지 않아 API가 503이었습니다.
- 기준선(변경 전): 아침 점검 PG 시험 + 단위 시험 69개 `69 passed in 224.09s`, exit 0 (`base1.log`).

## 3. 설계 결정

### 3.1 데이터와 규칙
| 항목 | 결정 | 이유 |
|---|---|---|
| 설정 행의 생성 | 점주 또는 본사 관리자의 첫 저장이 만듭니다. tick은 행을 만들지 않습니다(`adopt_stores` 삭제). 행이 없으면 '꺼짐, version 0, 설정 안 함' 보기입니다. | 기본값 꺼짐과 '운영자가 값을 정하지 않음'을 구조로 보장합니다. |
| 점검 시각 | 05:00~11:30, 30분 단위(14개), `HH:MM` 문자열. 서버가 `limits`로 범위를 내려 주고 화면은 그 값으로 목록을 만듭니다. | 아침 점검이므로 범위를 좁힙니다. tick이 시각 이후 처음 도는 때 열리므로 분 단위 정밀도는 의미가 없습니다. |
| 월 비용 한도 | 0 초과 정수(원), 시스템 안전 상한 300,000원(`MORNING_BUDGET_SYSTEM_CEILING_KRW`). 상한은 사용자 값보다 우선하며 넘는 값은 저장되지 않습니다. | 0이 몇 개 더 붙는 오입력 방지가 목적입니다. 값 자체는 사용자 몫이고 상한만 운영 안전 장치입니다. 상수와 migration CHECK 값이 같은지 시험이 대조합니다. |
| 켜기 조건 | 시각, 한도, 근거·동의 확인(`basis_confirmed: true`)이 모두 있어야 합니다. 서버(도메인)와 DB(CHECK, trigger)가 각각 검증합니다. | 서버 검증 요구. DB는 직접 SQL로도 우회할 수 없게 합니다. |
| 확인 기록 | 켤 때마다 새로 확인합니다. 설정 행에 확인자, 시각, 역할, 문구 버전(`manager.morning_check.basis.v1`)을 저장하고 감사 기록에 `manager.morning_check.on`과 `manager.morning_check.basis_confirmed` 두 행(행위자, `ts`)을 남깁니다. 꺼도 마지막 확인 기록은 남고, 다시 켤 때 이전 확인을 재사용하는 SQL은 trigger가 거절합니다. | '누가 언제 확인했는지' 감사 요구. |
| CAS | 저장마다 version이 하나 오르고, epoch는 켜짐/꺼짐이 바뀔 때만 오릅니다. 행이 없으면 version 0, epoch 0을 기대합니다. 같은 값 저장은 거절합니다. | 값만 바꿔도 진행 중인 점검(epoch 일치 검사)을 멈추지 않기 위해서입니다. |
| 전역 플래그 | '기능 제공 여부'로만 남깁니다. 제공하지 않으면 읽기는 되고 끄기는 되며 켜기는 409 `morning_check_feature_unavailable`입니다. tick의 점검 열기도 플래그가 꺼져 있으면 조립되지 않습니다. | 설정 화면이 '기능이 꺼져 있음' 안내를 보일 수 있어야 합니다. |
| env | `MANAGER_MORNING_CHECK_MONTHLY_BUDGET_KRW` 읽기 경로를 삭제하고 `.env.example`에서 지웠습니다. src에 이 이름이 남아 있지 않은지 시험합니다. | 'env 기본값에 기대지 않음'. |
| 기존 행 | 0252가 기존 행을 모두 꺼짐으로 되돌리고 시각과 한도를 비웁니다. 감사 기록 `manager.morning_check.reset_to_off`를 남깁니다. | 시스템 기본 켜짐과 env 한도로 만든 행은 점주의 결정이 아닙니다. |

### 3.2 경계 동작(시험으로 고정)
- 켜는 날 점검 시각이 이미 지났으면(같은 시각 포함) 다음 한국 날짜부터 시작합니다(`active_from`). 켜자마자 모델 비용이 드는 점검이 도는 일이 없습니다. 시각 전이면 오늘부터입니다.
- 켜진 채로 점검 시각을 바꾸면 다음 한국 날짜부터 적용합니다. 오늘 점검은 바꾸기 전 시각을 따릅니다(`previous_check_minute`, `check_minute_effective_from`). 같은 날 두 번 바꿔도 오늘 적용 중인 시각이 유지됩니다. 꺼져 있는 동안의 변경은 점검이 열리지 않으므로 즉시 적용합니다.
- 이미 열린 날은 끄고 켜도 다시 열리지 않습니다(기존 UNIQUE 유지). 지난 날짜는 되살리지 않습니다.
- 하루 증거 trigger(`require_morning_day`)도 같은 규칙으로 시각과 시작일을 확인합니다.
- 한 번도 켜지지 않은 매장, 켰다가 끈 매장은 tick이 아무것도 열지 않습니다.
- 끄면 진행 중인 점검 run과 Case를 멈추는 기존 동작은 그대로입니다(시험 유지).

### 3.3 권한과 범위
- 읽기: owner, hq_admin, store_manager. 변경: owner, hq_admin. staff와 점장은 변경 거절(어댑터와 API 모두), staff는 읽기도 403.
- 다른 테넌트 매장 또는 없는 매장 ID는 `PermissionDenied`(403)이며 행이 생기지 않습니다. 매장 점장은 자기 매장 밖을 읽지 못합니다. owner와 hq_admin은 테넌트 전 매장이 범위입니다(기존 `manager_repository_scope_allowed` 규칙).

### 3.4 API와 화면
- `GET/POST /v1/manager/morning-check`. 응답에 `configured`, `check_time`, `next_check_time/from`, `starts_on`, `monthly_budget_krw`, `spent_krw`, `last_check`, `changed_at/by_role/by_self`, `basis_confirmed_*`, `can_change`, `feature_available`, `limits`를 담고 사용자 ID는 담지 않습니다.
- 화면 `/settings/morning-check`(설정 내비 '자동화와 알림' 묶음, 아이콘 `schedule`, 화면 ID `W-MORNING-CHECK`): 켜기/끄기, 시각 선택(목록), 월 비용 한도 입력, 근거·동의 체크(켜는 요청에만), 현재 상태, 마지막 변경자·시각, 확인 기록, 전역 기능 닫힘 안내, 권한 없는 역할의 읽기 전용/접근 불가 안내.

## 4. 변경 파일

경로는 `C:/Users/aquap/.codex/worktrees/p71-mset` 기준입니다.

### 새 파일
- migration: `src/infrastructure/persistence/migrations/0252_p71_mset_morning_owner_settings.sql`(열 추가, NULL 허용, 제약, 기존 행 꺼짐 전환), `0253_p71_mset_morning_owner_guards.sql`(값 범위 함수, 점주 첫 저장 trigger와 정책, 변경 trigger, 하루 증거 trigger)
- API/웹: `web/lib/manager-morning-check.ts`, `web/components/MorningCheckSettings.tsx`, `web/app/api/manager/morning-check/route.ts`, `web/app/settings/morning-check/page.tsx`
- 시험: `test/unit/domain/test_manager_morning_check_sql_parity.py`, `web/lib/manager-morning-check.test.ts`, `web/components/MorningCheckSettings.test.tsx`, `web/app/api/manager/morning-check/morning-check-routes.test.ts`, `e2e/tests/morning-check-settings.spec.ts`(작성만, 미실행)

### 수정한 파일(p7h가 만든 파일 포함)
- 도메인/포트/유스케이스/API: `src/domain/entities/manager_morning_check.py`(전면 개정), `src/domain/interfaces/ports/manager_morning_check.py`(`adopt_stores`, `set_enabled` 삭제, `change` 추가, 보기 필드 확장), `src/application/use_cases/manager_morning_check.py`(`change`, 기능 제공 여부, 점검 pass에서 설정 인수 삭제), `src/infrastructure/api/manager_morning_check.py`(본문·응답 확장, 오류 코드)
- 어댑터: `src/infrastructure/persistence/manager_morning_settings.py`(전면 개정), `src/infrastructure/persistence/manager_morning_days.py`(후보 조회에 시작일 조건, 한도 null 방어)
- 조립: `src/infrastructure/composition/manager_agent.py`, `src/infrastructure/composition/parts.py`, `.env.example`
- 기타: `src/infrastructure/governance/manager_data.py`(표 설명 문구), `web/lib/settings-nav.ts`, `e2e/qa/screens.manifest.ts`, `web/lib/api/generated.ts`(재생성), `web/app/fonts/subset/*`(재생성)
- 기존 시험(제품 의미가 바뀌어 고침): `test/integration/test_manager_morning_check_pg.py`, `test/integration/test_manager_morning_check_graph_pg.py`, `test/unit/domain/test_manager_morning_check.py`, `test/unit/api/test_manager_morning_check_api.py`, `test/unit/infrastructure/test_manager_morning_check_composition.py`. 기대값을 약하게 바꾸지 않았고, 기본 켜짐과 tick 인수를 전제한 시험을 '점주가 저장해야 켜짐'으로 바꿨습니다.

## 5. RED 증거

- 도메인: `pytest test/unit/domain/test_manager_morning_check.py` 구현 전 `ImportError: cannot import name 'MORNING_BASIS_REF'` exit 2 (`red-domain.log`). 구현 뒤 90 passed.
- API: `pytest test/unit/api/test_manager_morning_check_api.py` 구현 전 `34 failed, 2 passed` exit 1 (`red-api.log`). 구현 뒤 36 passed.
- PG: 새 migration 0252/0253을 치운 상태에서 새 PG 시험 3개를 실행해 `UndefinedColumn: column "changed_by_role" does not exist`로 2 failed, 1 error, exit 1 (`red-pg.log`). 이 RED는 '스키마가 없다'는 종류이며, PG 시험은 도메인·API 구현 뒤에 작성했습니다.
- 웹: 구현 파일(lib, component, route)을 치운 상태에서 새 vitest 3개 파일이 모두 import 실패, `3 failed`, exit 1 (`red-web.log`). 웹 시험은 구현과 함께 작성했습니다.

## 6. GREEN 증거

명령은 모두 트리 루트에서 preamble의 환경 변수(전용 DB `storeos_p71_mset`)와 `uv run --frozen --no-sync pytest ... --tb=short`를 썼습니다.

| 범위 | 결과 |
|---|---|
| 도메인 단위 `test_manager_morning_check.py` | 90 passed, exit 0 |
| API 단위 `test_manager_morning_check_api.py` | 36 passed, exit 0 |
| 조립 단위 + 도메인 + API 3개 파일, SQL 대조 | 134 passed, 2 passed, exit 0 |
| PG `test_manager_morning_check_pg.py` | 첫 전체 실행 `39 passed, 1 skipped, 2 failed`(시험 코드 결함 2건: LIKE의 `%` 이스케이프, 범위 밖 시각 0 사용). 고친 뒤 해당 2건 재실행 `2 passed`(`pg2.log`) |
| PG graph `test_manager_morning_check_graph_pg.py` | 6 passed, exit 0 (`graph1.log`) |
| PG 최종 두 파일 함께 | `47 passed, 1 skipped, 1 error`(`pg-final2.log`). error 1건은 `test/conftest.py clean_db`의 `TRUNCATE`가 `out of shared memory (max_locks_per_transaction)`로 setup에서 실패한 것으로 같은 서버를 쓰는 다른 흐름의 부하 때문으로 봅니다(앞선 실행에서는 다른 시험이 같은 오류를 냈음). 오류가 난 시험 2개를 다시 실행해 `2 passed`(`pg-final3.log`). skip 1건은 '11:30 이전에 켜면 오늘부터 시작' 시험으로 한국 시간 11:30 이후에는 건너뜁니다(시간대 의존). 이 실행 뒤에 `ruff format`이 PG 시험 파일의 공백만 바꿨고 그 파일을 다시 돌리지는 않았습니다. |
| 하네스 관련 11개 파일(BFF 경로 대조, 클린 아키텍처, 선언된 표면, import 순서, env 대조, 거버넌스, 라벨 표, QA 화면 매니페스트 등) | 200 passed, exit 0 (`harness1.log`) |
| `test/unit/{domain,application,api,infrastructure,runtime,persistence}` | 3871 passed, 2 skipped, 1 xfailed, exit 0 (`unit-sel.log`) |
| `test/harness` 전체 | 841 passed, 2 skipped, 5 failed (`harness-all.log`). 실패 5건은 모두 `test_memory_citations_resolve.py`이고 `src/application/use_cases/manager_instruction_conflicts.py`가 이 트리에 없어서입니다(m21 복사본의 선결 문제이며 이번 변경과 무관). |
| 웹 vitest 전체 | 305 files passed, 3 skipped / 3746 passed, 6 skipped, exit 0 (`web-full2.log`). 중간에 폰트 서브셋 낡음과 `aria-busy` 누락 두 센서가 실제로 발화해서 고쳤습니다. |
| `pnpm --dir web run typecheck`, `typecheck:e2e` | 모두 exit 0 |
| `eslint`(신규 웹 파일) | 오류 0, 경고 0 (e2e spec은 웹 eslint 범위 밖이라 무시 경고만) |
| `generate_openapi_types.py --check` | `OpenAPI TypeScript contract is current` |
| `ruff check`, `ruff format --check`, `mypy`(변경 소스 9개) | 모두 통과 |
| migration 0252의 기존 행 전환 | 기존 형태의 켜짐/꺼짐 행 2개를 롤백 트랜잭션에서 전환해 모두 꺼짐, 시각·한도 비움, 새 제약 검증 통과, 감사 행 2개 확인(`legacy_conversion_check.py`) |

시험이 확인하는 내용: 한도 없이 켜기 거절(행이 없을 때와 있을 때, 아무것도 쓰이지 않음), 확인 체크 없이 켜기 거절, 시각 없이 켜기 거절, 허용 범위 밖 시각·한도 거절(꺼진 채 저장도 거절), 확인자·시각·역할이 행과 감사 기록 두 행에 남음, 본사 관리자 경로, store_manager·staff 변경 거절, staff 읽기 거절, 다른 매장 점장·다른 테넌트 매장·없는 매장 거절, 한도와 시각 반영(켠 값으로 하루 증거의 cap), 시각 변경이 내일부터 적용되고 오늘은 이전 시각으로 열림, DB가 새 시각을 적용하지 않는 날의 증거를 거절, 켜는 날 시각이 지났으면 다음 날 시작(모델 호출 없음), 한도 변경은 epoch와 진행 중 점검에 영향 없음, 끄면 진행 중 점검 run과 Case 중지(기존 동작), 끈 뒤 한도·확인 기록 보존과 다시 켤 때 새 확인 요구, 이미 열린 날은 다시 열리지 않음, tick은 켜지 않은 매장에 아무것도 열지 않음, 직접 SQL로 규칙을 우회하는 변경과 오래된 확인 재사용 거절, 오늘 또는 내일이 아닌 시작일 거절.

## 7. 미완료·위험

- Playwright spec(`e2e/tests/morning-check-settings.spec.ts`)은 작성만 했고 실행하지 않았습니다(미실행). 320px/375px 가로 넘침 확인도 이 spec에 있으며, 브라우저로는 확인하지 못했습니다. 화면은 기존 `.reg-board`, `.field`, `.reg-row` 계열 CSS만 쓰고 래퍼에 `overflowWrap: anywhere`를 줬지만 실측은 통합 담당 몫입니다. `/settings/morning-check`는 `e2e/qa/screens.manifest.ts`에 등재해 QA 스모크와 접근성 spec이 함께 훑습니다(이것도 미실행).
- 계획서가 아직 '기본 켜짐'으로 적혀 있습니다: `docs/plans/PLAN_70_autonomous_manager_agent.md` 57행(A2)과 472행(7.8). 사용자 결정 D2-10은 '기본 꺼짐, 점주가 설정 화면에서 켠다'이므로 두 줄을 고쳐야 합니다. 이번 흐름은 문서를 고치지 않았습니다. 앞선 `docs/release/plan71/stream-reports/stream-p7h-20261010.md`도 같은 이유로 낡았습니다.
- PG 시험 하나는 한국 시간 11:30 이후 skip됩니다('시각 전에 켜면 오늘부터'). 같은 규칙은 도메인 단위 시험이 시계를 주입해 고정하고, DB가 시작일 오늘을 받는 것은 직접 SQL 시험이 시계와 무관하게 고정합니다.
- 근거·동의 문구는 웹 상수(`MORNING_BASIS_STATEMENT`)이고 서버는 문구 버전(`manager.morning_check.basis.v1`)만 기록합니다. 문구를 바꾸면 버전을 올려야 하며 웹 시험이 문구를 고정해 알려 줍니다. 문구 자체의 법적 적합성은 제품 결정입니다. 이 확인은 점주의 주장을 기록할 뿐 검증하지 않으며 법적·동의 근거를 대신하지 않습니다.
- 매장 월 비용 한도는 기존처럼 점검을 열기 전에만 판단합니다. 실행 중 초과는 run별·테넌트 월 한도만 막습니다(p7h 한계 그대로).
- 시스템 안전 상한 300,000원과 시각 범위 05:00~11:30(30분)은 이번 흐름이 정한 값입니다. 사용자 값이 아니라 오입력 방지 범위이며, 바꾸려면 도메인 상수와 새 migration의 제약·함수를 함께 고쳐야 합니다(대조 시험이 불일치를 잡습니다).
- 매장 목록 일괄 조회 API는 없습니다. 화면은 매장을 골라 한 곳씩 읽습니다.
- 전역 플래그가 꺼져 있어도 점주는 켜기만 막힌 채 값을 미리 저장할 수 있습니다. 플래그가 켜진 뒤 첫 켜기는 근거·동의 확인을 새로 받습니다.
- `test_memory_citations_resolve.py` 5건 실패는 이 트리의 선결 문제입니다(위 6절).

## 8. 통합 시 주의

### 새 migration
- `0252_p71_mset_morning_owner_settings.sql`, `0253_p71_mset_morning_owner_guards.sql`. 두 파일은 p7h의 `0218`~`0220`이 먼저 적용된 DB를 전제합니다(표와 trigger를 고치고 `app.require_morning_setting()`, `morning_setting_adoption`, `morning_setting_adopt` 정책을 지웁니다). 0218~0220이 없으면 실패합니다. 번호 0252~0253만 썼고 0001~0191은 건드리지 않았습니다.
- 0252는 기존 `agent_manager_morning_settings` 행을 모두 꺼짐으로 되돌리고 시각과 한도를 비웁니다(`ALTER TABLE ... DISABLE TRIGGER USER`를 migration 안에서 쓰므로 migration 실행 계정이 표 소유자여야 합니다).
- 다른 흐름이 `app.require_morning_day()`나 `app.guard_morning_setting_update()`를 다시 정의하면 적용 순서에 따라 서로 덮어씁니다. 이 두 함수는 이번 흐름만 고쳤습니다.

### 공유 파일의 변경 구간(함수·심볼 단위)
- `src/infrastructure/composition/manager_agent.py`
  - `ManagerAgentServices`: 필드 `morning_settings` 삭제(`morning_days`만 남음). `build_manager_agent_services`의 `return ManagerAgentServices(..., staff_contacts, morning_days)`가 위치 인자이므로 다른 흐름이 필드를 추가하면 순서 충돌이 납니다.
  - `build_manager_agent_services`: 점검 블록이 `PostgresManagerMorningDays`만 조립합니다(`morning_check_enabled()`일 때).
  - `morning_check_enabled`: 문서만 바뀜. `morning_check_monthly_budget_krw` 함수와 `DEFAULT_CHECK_MINUTE_KST` import 삭제.
  - `build_native_due_pass`: 점검 병합 블록이 `services.morning_days`만 확인하고 `consume_manager_morning_checks(tenant_id, days=..., salt_version=...)`를 부릅니다.
- `src/infrastructure/composition/parts.py`: `build_manager_morning_check_service`가 플래그와 무관하게(DSN만 있으면) 서비스를 만들고 `feature_available=morning_check_enabled()`를 넘깁니다. 플래그가 꺼졌을 때 None이던 이전 동작과 다릅니다.
- 공개 이름 변화: `set_morning_check`, `DEFAULT_CHECK_MINUTE_KST` 삭제. `change_morning_check`, `parse_check_time`, `validate_*`, 상수 추가. `MorningCheckSetting`의 `check_minute`, `monthly_budget_krw`가 `None` 허용. 포트 `ManagerMorningSettingsPort`는 `adopt_stores`/`set_enabled` 삭제, `change(check_minute=..., monthly_budget_krw=..., basis_confirmed=...)` 추가. `ManagerMorningCheck` 생성자에 `feature_available`(필수 키워드)가 생겼습니다.
- `web/lib/api/generated.ts`: 재생성했습니다(`ManagerMorningCheckBody`, `ManagerMorningCheckDTO`, `ManagerMorningLimitsDTO`, `ManagerMorningLastCheckDTO`가 바뀜). 다른 흐름도 재생성하므로 병합 뒤 `pnpm run api:generate`를 다시 돌려 주세요.
- `web/app/fonts/subset/*`(woff2 2개와 `ranges.json`): 새 화면 문구 때문에 kr-core가 1개 음절 늘었습니다. 다른 흐름도 문구를 바꾸므로 병합 뒤 `node scripts/build-font-subsets.mjs`를 다시 돌려야 합니다(`font-subset.test.ts`가 낡음을 잡습니다).
- `web/lib/settings-nav.ts`: `SETTINGS_ENTRIES`의 `policy` 항목 바로 뒤에 `morning-check` 항목 추가(화면 ID `W-MORNING-CHECK`, 묶음 `autonomy`, 아이콘 `schedule`).
- `e2e/qa/screens.manifest.ts`: `/settings/morning-check` 한 줄을 `/settings/members` 뒤에 추가.
- `.env.example`: 환경 변수 `MANAGER_MORNING_CHECK_MONTHLY_BUDGET_KRW` 줄 삭제와 `MANAGER_MORNING_CHECK_ENABLED` 주석 개정. 배포 설정에 이 변수가 있으면 지워야 합니다(이 트리에서는 `docs/release/plan71/stream-reports/stream-p7h-20261010.md`의 역사적 언급만 남았습니다).
- `src/infrastructure/governance/manager_data.py`: `agent_manager_morning_settings` 표 설명 문구만 변경. 이 표가 이제 사용자 ID(변경자, 확인자)를 담으므로 데이터 거버넌스 담당이 보존·삭제 분류를 검토해야 합니다.
- 새 라우트·화면 등록부: `required_plan40_flag`는 이미 `/v1/manager/morning-check` 접두어를 `AGENT_MANAGER_CONVERSATION`에 연결하고 있어 수정이 없습니다. BFF 경로 대조(`test_bff_backend_path_parity.py`)는 새 BFF 라우트를 포함해 통과했습니다. `*_LABEL` 이름의 상수를 새로 만들지 않아 라벨 표 미등재 상한 27은 그대로입니다. `assistant-surfaces.test.ts`의 AgentOwnerShell 목록은 이 화면이 `AppShell`이라 해당이 없습니다.

### 실행 순서 제안
1. 병합 뒤 migration을 새 DB에 전부 적용해 0218~0220 다음 0252, 0253이 통과하는지 확인합니다.
2. `pnpm run api:generate`, `node scripts/build-font-subsets.mjs` 재실행.
3. W에서 `e2e/tests/morning-check-settings.spec.ts`와 `e2e/qa` 스모크·접근성·320px 시험을 실행합니다.
4. 계획서 PLAN_70의 57행과 472행을 '기본 꺼짐, 점주가 설정'으로 고칩니다.
