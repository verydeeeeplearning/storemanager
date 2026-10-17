# l2conn 보고서 (P71-F049 B단계 후보 2: 연결 설정과 연결 행 생성 경로)

작업 트리: C:/Users/aquap/.codex/worktrees/p71-l2conn / DB: storeos_p71_l2conn / migration 배정: 0257~0259 (0257 하나만 사용, 0258과 0259는 비어 있음)
환경 스크립트: scratchpad/l2conn-env.sh
상태: 구현과 검증 완료. 남은 일은 '미완료·위험' 절(Playwright 미실행, 확인기 부재, 임시 문안 등)을 따른다.

## 목표
점주(owner)와 본사 관리자(hq_admin)가 설정 화면(`/settings/connections`)에서 공급자 연결을 추가, 수정, 해제하는 제품 경로를 만든다.
- 연결 종류는 기존 두 표를 따른다. POS는 `pos_connections`(공급자 `tossplace`, `codef`, `pos_partner`), 리뷰는 `review_connections`(플랫폼 `google`, `naver`, `kakao`, `baemin`)이다.
- 실제 공급자 인증(OAuth, 키 검증)은 외부 조건이므로 이번에는 '연결 대기(자격 미확인)' 행만 만든다. 자격 증명 값은 받지도 저장하지도 않는다.
- 연결 상태 모델(대기, 확인됨, 오류, 해제)과 전이, 상태별 다음 행동, 해제 뒤 수신 중지, 같은 매장과 공급자의 중복 정책을 정한다.

## 현재 상태 확인
정적 확인한 사실이다(코드 위치는 이 작업 트리 기준).
1. `INSERT INTO pos_connections`, `INSERT INTO review_connections`를 실행하는 `src/` 코드는 0건이었다. 행을 만드는 곳은 시험 시드와 운영자 DB 작업뿐이었다.
2. `pos_connections`(0015, 0021, 0109)는 `merchant_ref`, `credential_ref(cred://만 허용)`, `consent_version`이 모두 NOT NULL이고 `status`에 CHECK가 없었다. `(tenant_id, store_id, provider)`가 UNIQUE다. `webhook_secret_ref`는 NULL 허용이며 `contract_version`/`contract_migration_state` 기본값이 `v1`/`legacy`다.
3. `review_connections`(0095)는 `webhook_secret_ref`가 NOT NULL(cred://), `consent_granted` 기본 false, `status` CHECK 없음, `(tenant_id, store_id, platform)` UNIQUE였다.
4. 수신 쪽 중지 조건: POS는 `status == 'active'`일 때만 `consent_granted`가 참이 된다(`pos_webhooks.py`, 도메인 `ingest_pos_webhook`이 `ConsentRequired`로 거절, HTTP 403). 단 연결 행 조회 직후 계약 버전 검사가 먼저 실행되어, 계약이 v2 active가 아닌 행은 상태와 무관하게 422가 먼저 났다. 리뷰는 `status != 'active'`이면 `UnknownReviewConnection`(404, 존재하지 않는 것과 같게 처리)이다.
5. 시크릿 선례: 모든 코드가 `cred://` 참조만 다루고, 값은 환경에서 주입한 매핑(`ScopedCredentialResolver`, `POS_SECRET_REFS_JSON`)으로만 해석한다. 시크릿을 쓰는(저장하는) 포트나 화면은 레포에 없다. 도메인 `assert_no_raw_secrets`가 시크릿 모양 필드를 거절한다.
6. 감사 기록 선례: `audit_log(id,tenant_id,actor_id,action,target,ts,diff_ref)`에 `diff_ref`를 JSON으로 적는 방식이 `pos_reconciliation.py`, `manager_morning_settings.py`에 있다. 설정 쓰기 API 선례는 `manager_morning_check.py`(라우터), `application/use_cases/manager_morning_check.py`, `domain/interfaces/ports/manager_morning_check.py`다.
7. 이미 있던 읽기: `GET /v1/manager/connections`(`manager.py`, POS만, 연결 상태, 마지막 수신, 건수), BFF `web/app/api/manager/connections/route.ts`(GET만), 화면 `ConnectionsBoard`(읽기 전용, 버튼 없음), 파서 `manager-connections.ts`(`connector !== 'pos'`면 응답 전체를 버림, 상태 라벨 `active`만 '사용 중').
8. 플래그: `/v1/manager/connections*`는 `MANAGER_CASES_READ`에 이미 매핑되어 있다(`feature_flags.py` 85행). 같은 접두사 아래에 쓰기 경로를 두면 새 플래그나 배포 설정 변경이 필요 없다.
9. 라벨 센서: `test/harness/test_web_label_tables_are_registered.py`의 상한 27(센서가 이름을 모르는 `*_LABEL(S)` 표 수)이 있어, 새 라벨 표는 `test_contract_enum_label_parity.py`의 `Pair`로 등재해야 한다.
10. 기존 시험 두 개가 새 계약과 부딪힌다: `test_pos_webhook_api_pg.py`는 `status='inactive'`로 비활성 연결을 만들고(어휘 CHECK가 거절), `test_manager_api.py`는 `/v1/manager/connections`가 `{"get"}`뿐이라고 단언한다. 둘 다 새 어휘와 새 경로에 맞게 고쳤다('변경 파일' 참조).
11. F050 파일 가져오기를 만드는 `l1import` 흐름의 경로 이름은 아직 알 수 없다(그 보고서는 절 목록만 있는 상태). 화면에는 링크 자리만 둔다.

## 설계 결정
### 1. 상태 모델과 전이
| 상태 | 뜻 | 수신 | 다음 행동(서버가 `next_action`으로 내려줌) | 화면 문구 |
|---|---|---|---|---|
| `pending` | 연결 대기. 점주가 요청했고 공급자 승인과 자격 확인이 끝나지 않음 | 받지 않음 | `wait_for_provider` | '연결 대기'. 공급자 승인과 자격 확인을 기다리며, 끝나기 전에는 자료를 받지 않음 |
| `active` | 확인됨. 자격 확인이 끝나 수신을 받음 | 받음 | `none` | '사용 중'(기존 라벨 유지) |
| `error` | 오류. 확인 실패 또는 확인된 뒤 문제 | 받지 않음 | `fix_or_use_alternative` | '오류'. 연결 정보를 확인하거나 다른 방법으로 자료를 올리라는 안내 |
| `revoked` | 해제됨. 점주가 끊음. 행과 이력은 남음 | 받지 않음 | `reconnect` | '해제됨'. 다시 연결 버튼 |

전이 표(도메인 `provider_connection.next_status`, 이 밖의 조합은 `IllegalTransition`):
- pending + verified -> active, pending + verification_failed -> error, active + verification_failed -> error, error + verified -> active
- pending/active/error + settings_changed -> pending (확인된 연결의 외부 번호를 바꾸면 다시 확인 대기)
- pending/active/error + revoked -> revoked
- revoked + reconnected -> pending

불변식 세 가지를 시험으로 고정했다: (1) 수신 상태는 `active` 하나, (2) 점주의 동작(수정, 해제, 재연결)은 `active`를 만들 수 없음(`active`는 `verified`만 만든다), (3) 해제에서 돌아오는 길은 재연결이 만드는 `pending` 하나.
- '확인됨' 라벨: 기존 `active` 라벨 '사용 중'을 바꾸지 않았다. 이 화면이 공급자 계정의 현재 상태를 보증하지 않는다는 기존 결정(platform 흐름)을 유지하기 위해서이며, 사용자가 말한 '확인됨'은 도메인 문서와 보고서에서 `active`의 뜻으로만 쓴다. 라벨을 '확인됨'으로 바꿀지는 기획 확인 사항이다.
- `active`로 가는 경로(공급자 자격 확인)는 외부 조건이라 만들지 않았다. 도메인 전이와 `ConnectionSettings.record_verification`(서버 쪽 호출, HTTP 경로 없음)만 있고, 호출하는 확인기는 후속이다. 참조 없이 `active`가 되는 쓰기는 DB 제약이 거절한다.

### 2. 자격 증명과 비밀
- 요청 본문은 `extra="forbid"`다. 키, 토큰, 비밀번호, `credential_ref`, `webhook_secret_ref`를 받을 칸이 없고, 보내면 422다. BFF도 알려진 다섯 칸 외의 키가 있으면 상류를 부르지 않는다. 화면에는 비밀 입력 칸이 없고 시험으로 고정했다.
- 받는 값은 매장, 종류, 공급자, 외부 번호(가맹점 번호나 계정 번호, 선택, 120자 이하, 공백이나 `://` 불가), 동의 확인뿐이다. 외부 번호는 비밀이 아니라고 보지만, 기존 시험이 `merchant_ref` 값이 목록 응답에 새지 않는다는 점을 고정해 두었으므로 응답에는 원문 대신 `external_ref_set`(설정 여부)만 내린다.
- 새 행은 `credential_ref`, `webhook_secret_ref`가 NULL이다(0257이 NOT NULL을 풂). 기존 선례는 '비밀 값은 환경 매핑에만, 행에는 `cred://` 참조만'이며 이를 바꾸지 않았다. 비밀을 쓰는 포트는 레포에 없어 이번 범위에 만들지 않았다.
- 해제는 자격 참조를 지우지 않는다. 공급자 쪽 권한은 이 서비스가 회수하지 못하므로(F055 외부 조건) 화면의 해제 확인 문구가 그 사실을 말한다. 감사 기록에는 자격 참조가 있었는지만 남겨 운영자가 정리할 단서가 되게 했다.

### 3. 중복 정책
- 같은 테넌트 안에서 (매장, 공급자)는 연결 하나다(기존 UNIQUE 유지). 해제되지 않은 행이 있으면 추가는 409 `connection_already_exists`이고 아무것도 쓰지 않는다. 같은 매장의 다른 공급자, 다른 매장의 같은 공급자는 허용한다.
- 해제된 행이 있으면 새 행을 만들지 않고 같은 행을 `pending`으로 되돌린다(재연결, 결과 `reconnected`, 201). 수신 이력(`pos_webhook_events.connection_id` FK)과 감사 이력을 한 연결 아래에 잇기 위해서이며, 지난 해제 시각은 비우고 감사 기록(`connection.revoked`)에 남는다.
- 같은 테넌트의 다른 매장이 해제되지 않은 연결로 같은 외부 번호를 쓰면 409 `external_ref_in_use`다. 해제된 연결의 번호는 풀린다. 다른 테넌트와의 겹침은 판단하지 않는다(RLS 때문에 보이지 않고, 겹침 여부가 존재 오라클이 되므로 막지 않는 쪽이 안전하다).
- 동시 추가는 UNIQUE 위반을 같은 409로 접는다.

### 4. 권한과 경계
- 쓰기 역할은 `CONNECTION_MANAGER_ROLES = {owner, hq_admin}`이다(use case가 포트 호출 전에 확인). 매장 관리자는 읽기만 한다(기존 읽기 경로 규칙).
- 저장소는 한 트랜잭션에서 테넌트 범위(GUC)를 적용하고 `require_store_in_scope`로 매장 범위를 확인한다. 다른 테넌트 매장은 403, 다른 테넌트의 연결 id는 RLS로 보이지 않아 404다(존재 여부를 알리지 않음). 연결은 `{connector}/{id}` 경로로만 부르며 pos id를 review로 부르면 404다.
- 대상 행은 `FOR UPDATE`로 잠가 전이와 감사 기록을 함께 커밋한다.

### 5. 해제와 수신 중지
- 해제는 `status='revoked'`, `revoked_at`을 쓰고 행, 수신 이력, 판매 행을 지우지 않는다. 두 수신 경로는 이미 `active`만 받으므로 해제 즉시 수신이 멈춘다. POS는 계약 버전 검사가 상태 검사보다 먼저 실행되어 계약 미이전 연결의 해제 뒤 응답이 422로 갈리던 점을, 상태 검사를 앞으로 옮겨(`pos_webhooks.py` 3줄) 403으로 통일했다. 이 변경이 필요하다는 것은 변이 시험으로 확인했다.
- 해제는 멱등이다(두 번째는 200 `unchanged`, 감사 기록 추가 없음). 요청은 `{"confirmed": true}`가 있어야 한다.
- 수정(`PATCH`)은 외부 번호만 바꾸고 본문은 `external_ref` 한 칸이다(빈 본문은 거절, 지우려면 null). 값이 같으면 `unchanged`, 해제된 연결은 409 `connection_state_conflict`다.

### 6. 이력과 감사
- 새 표 없이 `audit_log`에 남긴다. action은 `connection.created|reconnected|updated|revoked|verified|failed`, target은 `pos:<id>`/`review:<id>`, `diff_ref`는 JSON(`store_id`, `provider`, `from`, `to`, 확인 결과는 `actor`, `reason`). 외부 번호 값과 자격 참조는 넣지 않는다. 그래서 RLS 등재와 `test/conftest.py` `_DB_TABLES` 변경이 필요 없다(두 연결 표는 이미 등재).

### 7. 동의
- 점주는 추가 때 동의 체크가 필요하다(서버가 strict 불리언 `true`를 요구). 서버는 `CONNECTION_CONSENT_VERSION="connection-consent.v1"`을 `consent_version`에 저장한다(리뷰 연결은 `consent_granted=true`). 수신 경로가 비어 있지 않은 동의 버전을 동의 기록으로 읽는 기존 규칙을 따른다. 동의 문구는 임시 문안이며 기획 확인이 필요하다('미완료·위험').

### 8. API
| 메서드와 경로 | 용도 | 응답 |
|---|---|---|
| `GET /v1/manager/connections` (기존, 확장) | 목록. 두 종류를 합치고 `external_ref_set`, `status_changed_at`, `revoked_at`, `status_reason`, `next_action` 추가 | 200 |
| `POST /v1/manager/connections` | 추가 또는 재연결. 본문 `store_id, connector, provider, external_ref, consent_acknowledged` | 201, `outcome` created/reconnected |
| `PATCH /v1/manager/connections/{connector}/{connection_id}` | 외부 번호 수정. 본문 `external_ref` | 200, updated/unchanged |
| `POST /v1/manager/connections/{connector}/{connection_id}/revoke` | 해제. 본문 `confirmed: true` | 200, revoked/unchanged |
거절: 403 forbidden, 404 connection_not_found, 409 connection_already_exists / external_ref_in_use / connection_state_conflict, 422 invalid_connection, 503 not_configured. 기존 BFF 패턴(`managerProxyContext`, `proxyManagerJson/Patch`)을 따르고 화면에 알리는 409 이유는 고정 세 코드만 통과한다.

### 9. 웹
- `/settings/connections` 화면(`ConnectionsBoard`)에 연결 추가 폼(매장, 종류, 공급자, 외부 번호, 동의 체크, '연결 요청'), 카드별 '번호 수정', '연결 해제'(확인 문구를 거친 뒤 '해제 확인'), '다시 연결'(해제된 카드, 추가 폼을 같은 값으로 채움)을 붙였다. 점주와 본사 관리자 외에는 버튼이 보이지 않는다(서버가 다시 확인). 새 CSS를 만들지 않고 기존 `.field`, `.reg-*`, `.button` 규칙을 썼다.
- 상태별 다음 행동: 대기(공급자 승인과 자격 확인 대기, 자료를 받지 않음, 판매 자료는 파일로 대신 올리는 기능 준비 중), 오류(연결 정보를 확인하거나 다른 방법으로 올리기, 오류 코드 표시), 해제(해제 시각, 이전 수신 기록 보존, 다시 연결). 리뷰 연결에는 대체 방법을 약속하지 않는다(화면에 리뷰 직접 입력 UI가 없음).
- 실패 문장은 중복, 번호 충돌, 상태 변화, 찾을 수 없음, 권한 없음, 입력 오류, 서버 오류로 서로 다르다. '이미 있음', '상태 변화', '찾을 수 없음'은 목록을 다시 읽는다.

## 변경 파일
신규(백엔드)
- `src/domain/entities/provider_connection.py` (상태, 전이, 공급자, 외부 번호 규칙)
- `src/domain/interfaces/ports/connection_settings.py` (포트와 값 객체. 새 모듈이며 `ports/__init__.py`는 건드리지 않음)
- `src/application/use_cases/connection_settings.py`
- `src/infrastructure/persistence/connection_settings.py` (PG 구현)
- `src/infrastructure/api/connection_settings.py` (라우터)
- `src/infrastructure/persistence/migrations/0257_p71_connection_settings.sql`
신규(시험)
- `test/unit/domain/test_provider_connection.py`, `test/unit/application/test_connection_settings.py`
- `test/integration/test_connection_settings_pg.py` (PG 50개)
- `test/harness/test_connection_settings_registries.py` (웹, 도메인, SQL 어휘 대조 센서 7개)
신규(웹)
- `web/lib/connection-settings.ts`(+`.test.ts`), `web/lib/manager-connection-mutations.ts`(+`.test.ts`)
- `web/app/api/manager/connections/[connector]/[connectionId]/route.ts`, `.../revoke/route.ts`, `web/app/api/manager/connections/connection-settings-routes.test.ts`
- `e2e/tests/settings-connections.spec.ts` (작성만, 미실행)
수정
- `src/infrastructure/api/manager.py` (`connections()` 한 메서드: 리뷰 연결 합치기, 새 필드. import 1줄)
- `src/infrastructure/api/manager_contracts.py` (`ManagerConnectionDTO` 필드와 검증, import 1줄)
- `src/infrastructure/api/pos_webhooks.py` (`receive`에 상태 검사 3줄)
- `src/infrastructure/api/main.py` (import 3줄, `create_app` 인자 1개, 기본 조립 2줄, 라우터 등록 6줄)
- `src/infrastructure/composition/parts.py` (`build_connection_settings_service` 함수 1개)
- `web/app/api/manager/connections/route.ts` (POST 추가), `web/app/settings/connections/page.tsx`, `web/components/ConnectionsBoard.tsx`, `web/lib/manager-connections.ts`, `web/lib/settings-nav.ts`(설명 한 줄)
- `web/lib/api/generated.ts` (재생성), `web/app/fonts/subset/*`(재생성)
- 기존 시험 보정: `test/integration/test_manager_case_api_pg.py`(기대 dict에 새 필드 5개), `test/integration/test_pos_webhook_api_pg.py`(`inactive` -> `revoked`), `test/unit/api/test_manager_api.py`(경로 단언), `test/unit/api/test_manager_connection_contract.py`(새 필드와 새 시험 4개), `web/components/ConnectionsBoard.test.tsx`, `web/lib/manager-connections.test.ts`(새 필드와 새 시험), `test/harness/test_contract_enum_label_parity.py`(Pair 4개 등재)

## RED 증거
- 도메인, use case, PG 시험 (모듈 없음으로 수집 실패):
  `uv run --frozen --no-sync pytest test/unit/domain/test_provider_connection.py test/unit/application/test_connection_settings.py test/integration/test_connection_settings_pg.py --tb=line` -> EXIT=2, `ModuleNotFoundError: No module named 'src.application.use_cases.connection_settings'`, 3 errors during collection (로그 scratchpad/l2conn-red-py.log). 새 모듈 시험이라 수집 단계에서 빨갛고, 동작 수준 RED는 PG 시험의 변이 확인으로 보완했다(아래).
- 웹 (구현 전 상태의 `ConnectionsBoard.tsx`와 `manager-connections.ts`를 base-m21 사본으로 잠시 되돌려 새 시험을 실행하고 원복):
  `pnpm exec vitest run components/ConnectionsBoard.test.tsx lib/manager-connections.test.ts` -> EXIT=1, 2 files failed, 33 failed / 27 passed (scratchpad/l2conn-red-web.log). 원복 후 같은 명령 GREEN.
- 변이 확인 (RED가 시험의 힘을 보여 줌)
  - `pos_webhooks.py`의 상태 검사를 `if False:`로 무력화하고 `-k "legacy_contract or pending_connection_does_not_receive"` 실행 -> 1 failed, 1 passed(해제된 계약 미이전 연결이 422로 나감). 원복 확인(scratchpad/l2conn-mutation-status-check.log). 두 번째 시험은 기존 `consent_granted` 계산이 같은 방어를 해서 통과하며, 두 겹 방어임을 확인했다.
  - 웹 BFF의 공급자 목록과 허용 detail에 값을 끼워 넣고 `test_connection_settings_registries.py` 실행 -> 2 failed, 5 passed. 원복(scratchpad/l2conn-mutation-registries.log).

## GREEN 증거
모든 명령은 `source scratchpad/l2conn-env.sh` 뒤 트리 루트에서 실행했다(PG 시험은 STOREOS_* 환경 설정).
- 도메인과 use case: `uv run --frozen --no-sync pytest test/unit/domain/test_provider_connection.py test/unit/application/test_connection_settings.py --tb=short` -> EXIT=0, 57 passed.
- 핵심 PG 시험: `uv run --frozen --no-sync pytest test/integration/test_connection_settings_pg.py --tb=short` -> EXIT=0, 50 passed in 745.58s (로그 scratchpad/l2conn-green2.log). 앞선 첫 실행은 30 passed 뒤 `OutOfMemory: out of shared memory`(max_locks_per_transaction, `clean_db` TRUNCATE)로 setup 오류가 났고, 같은 파일을 다시 돌려 통과했다. 같은 서버를 쓰는 다른 흐름과 겹친 주변 상태로 보이며 원인은 미확정이다.
  시험이 확인하는 것: 추가가 자격 참조 없는 `pending` 행을 만들고 응답에 외부 번호가 없음, 리뷰 연결의 동의 기록, 비밀 칸 6종 거절과 아무것도 쓰지 않음, 잘못된 요청 8종 422, 역할 4종(owner, hq_admin 허용 / store_manager, staff, auditor 403), 다른 테넌트 매장 403과 연결 id 404, 종류 혼동 404, 중복 409와 감사 한 줄, 다른 공급자와 다른 매장 허용, 외부 번호 충돌과 해제 뒤 해방, 다른 테넌트 같은 번호 허용, 수정 시 pending 유지와 감사, 동일 값 무변경, 지우기, 본문 칸 제한, 확인된 연결 수정 뒤 수신 중지, 해제된 연결 수정 409, 해제 확인 필수, 해제 뒤 POS 수신 403과 새 이벤트/판매 행 0건 증가와 연결/이력/감사 보존, 계약 미이전 해제 연결 403, 대기 상태는 자격이 있어도 수신 안 함, 리뷰 해제 뒤 404, 해제 멱등, 이웃 연결 불변, 감사 행에 번호/참조 값 없음, 재연결이 같은 행을 pending으로, 재연결 뒤에도 수신 안 함, DB 제약(참조 없는 active 거절, 어휘 밖 상태 거절), 확인 결과 기록(참조 필요, active/error 전이, 해제 연결 거절, 감사 actor 없음), 목록(두 종류, 새 상태, 다음 행동, 값 비노출), 리뷰 수신 건수, staff 읽기 403.
- 웹 (연결 화면과 BFF): `pnpm exec vitest run components/ConnectionsBoard.test.tsx lib/manager-connections.test.ts lib/connection-settings.test.ts lib/manager-connection-mutations.test.ts app/api/manager/connections lib/font-subset.test.ts` -> EXIT=0, 6 files 135 tests passed (scratchpad/l2conn-web-final.log). 개별 수: ConnectionsBoard 32, manager-connections 28, connection-settings + mutations + 라우트 3 files 68.
- 웹 넓은 회귀: `pnpm exec vitest run lib app/api/manager app/settings components` -> EXIT=0, 275 files 3443 tests passed (scratchpad/l2conn-web-wide.log). `lib/font-subset.test.ts`는 서브셋 재생성 전 1 failed, 재생성 뒤 통과.
- 타입과 정적: `pnpm --dir web run typecheck` -> EXIT=0. `pnpm exec eslint`(변경한 web 파일 전부) -> EXIT=0. `ruff check`, `ruff format --check`(변경한 Python 15개) 통과. `mypy`(새 모듈과 변경 소스 10개) -> Success: no issues found. `e2e` tsc(`tsc -p e2e/tsconfig.json --noEmit`) EXIT=0.
- 등록부와 센서: `pytest test/harness/test_connection_settings_registries.py test/harness/test_contract_enum_label_parity.py test/harness/test_web_label_tables_are_registered.py test/harness/test_clean_arch_boundaries.py test/harness/test_domain_import_order.py test/harness/test_bff_backend_path_parity.py` -> 185 passed. 라벨 상한 27은 그대로이며 새 라벨 표 4개는 Pair로 등재했다. 생성 타입: `generate_openapi_types.py --check`가 내 변경으로 drift였고 재생성 뒤 current. 폰트 서브셋: `node scripts/build-font-subsets.mjs`로 재생성(`font-subset.test.ts`는 재생성 전 1 failed였음).
- 회귀(PG): `test_manager_connections_read_model_pg`, `test_manager_case_api_pg`, `test_pos_webhook_api_pg`, `test_review_webhook_pg`, `test_manager_agent_profile_pg` -> 41 passed 1 error. error 1건은 위와 같은 `OutOfMemory` setup 오류였고 그 파라미터(`Infinity`)만 다시 돌려 1 passed.
- 회귀(비PG): `test/unit/api/test_manager_connection_contract.py`, `test_openapi_types_generation`, `test_plan40_route_gate_coverage`, `test_manager_api`, `test_user_scope_call_sites`, `test_app_hardening`, `test/unit/test_qa_screen_manifest.py` 통과(첫 실행에서 `test_manager_api` 경로 단언 1개가 새 경로 때문에 실패해 고쳤고 다시 통과).
- PG 회귀 추가: `test_phase2_platform_schema`, `test_plan70_phase2_dropped_db_objects_pg`, `test/security/test_pos_signed_envelope.py`, `test/unit/agents/test_manager_agent_profile.py` -> EXIT=0, 58 passed. 거버넌스 4개(`test_governance_return_artifact_pg`, `_lifecycle_pg`, `_purge_effects_pg`, `_manager_scope_pg`; 데이터 반환이 `pos_connections`를 읽음) -> EXIT=0, 50 passed.
- 선별 harness: `test_governance_manager_scope`, `test_no_blocking_uniqueness`, `test_null_store_membership_exemptions`, `test_review_webhook_wiring`, `test_sensor_tables_have_a_writer`, `test_revocation_table_has_a_single_writer`, `test_external_effect_registry`, `test_approval_queue_producer`, `test_plans_are_registered`, `test_notification_source_of_truth`, `test_langchain_ecosystem`, `test_harness_selfcheck` -> EXIT=0, 105 passed.
- 마지막 통합 실행(코드 확정 뒤): `pytest test/integration/test_connection_settings_pg.py test/integration/test_manager_connections_read_model_pg.py test/integration/test_manager_case_api_pg.py test/integration/test_pos_webhook_api_pg.py test/integration/test_review_webhook_pg.py test/unit/domain/test_provider_connection.py test/unit/application/test_connection_settings.py test/unit/api/test_manager_connection_contract.py test/unit/api/test_manager_api.py test/harness/test_connection_settings_registries.py --tb=short` -> EXIT=0, 178 passed in 275.26s (scratchpad/l2conn-final-py.log). 이 실행에서는 `OutOfMemory` 오류가 없었다.
- 마지막 정적 검사: `pnpm --dir web run typecheck` EXIT=0, 변경 web 파일 eslint EXIT=0, `ruff check src`와 변경한 시험 파일 통과, `ruff format --check` 19개 파일 통과.

## 미완료·위험
1. `test/harness` 전체(약 1700개)와 `test/unit/api` 전체를 한 번에 돌리는 실행은 25% 지점(약 440개, 실패 0)에서 너무 느려 중단했다(scratchpad/l2conn-harness-full.log, EXIT=127은 내가 프로세스를 끈 것이다). 대신 이 변경과 닿는 센서를 골라 위 'GREEN 증거'처럼 실행했다. 전체 스위트와 전체 vitest는 실행하지 않았다. 실행체 digest 핀을 쓰는 시험(`test_agent_run_factory_pg` 등), `pnpm build`, 실제 워커 프로세스도 실행하지 않았다.
2. Playwright 시험은 `e2e/tests/settings-connections.spec.ts`를 작성만 했고 실행하지 않았다(tsc 통과만 확인). 시드 상태 `onboarding:active`의 역할이 owner나 hq_admin이 아니면 첫 시험이 실패한다. 320px 넘침 확인(요소 좌표 검사)은 통합 담당이 W에서 실행해야 한다. jsdom 시험은 CSS 규칙 문자열 확인뿐이다.
3. 공급자 자격 확인(pending -> active)은 만들지 않았다. 점주가 추가한 연결은 확인기가 생기기 전까지 계속 '연결 대기'이며 자료를 받지 않는다. 이는 의도한 상태이나, 제품 화면에서 연결이 `active`가 되는 경로는 아직 없다. 확인기가 생길 때 POS는 `contract_version='v2'`, `contract_migration_state='active'`도 함께 올려야 수신이 실제로 열린다(`record_verification`은 이 두 열을 건드리지 않는다).
4. 동의 문안은 임시다. 화면 체크박스 문장('이 매장의 판매 또는 리뷰 자료를 연결 확인 뒤 수집하는 데 동의합니다')과 `CONNECTION_CONSENT_VERSION` 값, 연결 해제 확인 문구, '연결 대기' 안내 문구는 기획 확인이 필요하다.
5. `review_connections`는 데이터 반환/삭제(governance) 목록에 없다(기존에도 `pos_connections`만 있음). 새 열(`account_ref` 등)은 거기에 노출되지 않는다. 이번 변경이 만든 공백은 아니지만 연결 설정이 생기면서 리뷰 연결 행이 실제로 생기므로 후속 확인이 필요하다.
6. 외부 번호 겹침 검사는 같은 테넌트 안에서만 한다. 서로 다른 테넌트가 같은 가맹점 번호를 주장하는 경우는 막지 않는다(전역 UNIQUE는 존재 오라클이 되고 공급자 계정 소유 증명 없이 판단할 수 없다).
7. 해제는 공급자 쪽 접근권을 회수하지 않는다(F055). 화면 문구로만 안내한다.
8. 0257이 기존 행에 새 제약을 건다. 운영 DB에 어휘 밖 `status`나 참조 없는 `active` 행이 있으면 마이그레이션이 크게 실패한다(의도). 적용 전에 `SELECT status, count(*) FROM pos_connections GROUP BY 1`로 확인한다.
9. 동시 실행 시험(경쟁 추가)은 UNIQUE 위반 번역 코드가 있으나 직접 경쟁시키는 시험은 만들지 않았다.
10. 화면에서 `store_manager`는 읽기만 한다. 본사 관리자(`hq_admin`)의 쓰기는 PG 시험으로 확인했지만 화면 역할 분기(`canManageConnections`)는 단위 시험이다.

## 통합 시 주의
### migration
- 0257만 사용(`0257_p71_connection_settings.sql`). 0258, 0259는 비어 있다. 두 연결 표의 `credential_ref`/`webhook_secret_ref`/`merchant_ref` NOT NULL을 풀고, `status` 어휘 CHECK, `active` 참조 필수 CHECK, 새 열(`status_changed_at`, `revoked_at`, `status_reason`, review의 `account_ref`)을 더한다. 다른 흐름이 같은 두 표를 바꾸면 충돌한다.

### 공용 파일과 변경 구간 (파일, 함수 단위)
- `src/infrastructure/api/main.py`: import 3줄(`ConnectionSettings`, `create_connection_settings_router`, `build_connection_settings_service`), `create_app(...)` 인자 `connection_settings_service` 1개(`manager_morning_check_service` 바로 아래), 기본 조립 `if connection_settings_service is None:` 2줄(morning check 조립 바로 아래), `app.include_router(create_connection_settings_router(...))` 6줄(morning check 라우터 등록 바로 아래).
- `src/infrastructure/composition/parts.py`: `build_connection_settings_service()` 함수 1개 추가(`build_manager_morning_check_service` 바로 위). `composition/__init__.py`, `runtime.py`, `ports/__init__.py`는 건드리지 않았다.
- `src/infrastructure/api/manager.py`: `PostgresManagerService.connections()` 메서드 전체와 import 1줄(`provider_connection.next_action as connection_next_action`). 다른 흐름이 이 메서드를 건드리면 충돌한다(platform 흐름이 마지막으로 수정한 곳).
- `src/infrastructure/api/manager_contracts.py`: `ManagerConnectionDTO`(필드 5개, 검증 3개)와 import 1줄. 
- `src/infrastructure/api/pos_webhooks.py`: `PostgresPosWebhookService.receive`의 `PosConnectionNotFound` 직후 상태 검사 3줄. F051 계약을 만지는 `l1import` 흐름이 `receive`를 고치면 충돌 가능성이 있다.
- `web/lib/api/generated.ts`: 직접 합치지 말고 모든 흐름을 합친 뒤 `uv run --frozen --no-sync python scripts/tools/generate_openapi_types.py`로 다시 생성한다(내 변경분: 경로 2개, 스키마 4개 `ConnectionAddBody/EditBody/RevokeBody/SettingDTO`, `ManagerConnectionDTO` 한 줄). 변경 전 파일은 scratchpad/l2conn-generated.before.ts.
- `web/app/fonts/subset/*`: 바이너리다. 병합 뒤 `node scripts/build-font-subsets.mjs`로 다시 만든다(`font-subset.test.ts`가 낡음을 잡는다).
- `web/lib/settings-nav.ts`: 설명 문장 한 줄. `web/app/settings/connections/page.tsx`, `ConnectionsBoard.tsx`, `manager-connections.ts`는 platform 흐름의 파일을 확장한 것이라 platform 쪽 후속 수정과 충돌할 수 있다.
- `test/harness/test_contract_enum_label_parity.py`: `_PAIRS`에 Pair 4개 추가(`PROVIDER_LABEL` 쌍 바로 아래). 다른 흐름이 같은 위치에 Pair를 더하면 병합 충돌은 나지만 의미 충돌은 없다.
- 기존 시험 보정 4곳은 위 '변경 파일'을 본다. 특히 `test_manager_case_api_pg.py`의 기대 dict와 `test_manager_api.py`의 경로 단언은 `ManagerConnectionDTO`와 같은 변경 단위다.

### 다른 흐름과의 연결
- l1import(F050 파일 가져오기): 연결 카드의 '파일로 대신 올리는 기능은 준비 중입니다' 안내가 있다. 그 흐름이 화면 경로를 정하면 `web/lib/manager-connections.ts`의 `FILE_IMPORT_HREF`(현재 null)에 넣는다. 값이 있으면 문구가 '파일 가져오기로 대신 올릴 수 있습니다'로 바뀌고 링크가 나온다. 그 경로 이름은 지금 알 수 없어 '통합 시 연결'로 남긴다.
- 토스플레이스, Google 리뷰 등 공급자별 흐름: 이 경로가 만드는 `pending` 행을 입력으로 받는다. 확인기는 `ConnectionSettings.record_verification(tenant_id, connector=..., connection_id=..., outcome='verified'|'failed', reason=...)`를 부르면 된다(참조 필요 조건은 DB와 저장소가 확인한다).
- 플래그: 새 플래그 없음. `/v1/manager/connections*` 전체가 `MANAGER_CASES_READ` 뒤에 있다(쓰기도 같은 플래그).
- 실행체 digest: `src/` 파일이 늘었으므로 digest 핀을 쓰는 시험/리허설(`test_agent_run_factory_pg` 등)은 이번에 실행하지 않았다. 통합 때 확인이 필요하다.
