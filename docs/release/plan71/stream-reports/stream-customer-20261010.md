# customer 흐름 보고서: P71-F035 후보 1 (고객 사건 재오픈 신호 검증과 고객 확인 상태 도달)

작업 트리: `C:/Users/aquap/.codex/worktrees/p71-customer`, DB: `storeos_p71_customer`. 상태: 구현·검증 완료 (Playwright 미실행, migration 미사용). 아래 모든 명령은 공통 규칙의 환경(`UV_PROJECT_ENVIRONMENT`, `STOREOS_REQUIRE_PG=1`, 전용 DSN 3종)에서 트리 루트로 실행했습니다.

## 목표
A단계 조사(`astage-commerce.md` P71-F035, F037, 영역 요약 후보 3)의 두 사실을 코드에서 직접 다시 확인했습니다.

1. 재오픈 신호: `src/infrastructure/api/customer_cases.py`의 `reopen`이 `CompletionContract(reopen_signals=frozenset({body.reopen_signal_ref}))`로 계약을 요청 본문 값 하나로 만들었습니다. 그래서 도메인의 `reopen_signal not in completion_contract.reopen_signals` 검사가 항상 통과했습니다. 확인 완료.
2. 고객 확인 상태: `waiting_customer`로 전이하는 호출이 API에 없었습니다. 도메인과 DB 트리거(`0055_customer_cases.sql`)는 `published_manually_attested -> waiting_customer`를 허용하지만 아무도 부르지 않았습니다. 그래서 `no_response` 해결 사유(`waiting_customer` 요구)가 닿을 수 없었고, 응답 직후 `answered`로 바로 종결됐습니다. 확인 완료.

목표는 (a) 재오픈이 서버가 사건 기록과 대조해 확인한 새 고객 신호일 때만 허용되게 하고, (b) 응답을 기록하면 `waiting_customer`로 전이하며 고객 회신 없이 답변류 사유로 종결하지 못하게 하는 것입니다. 실제 외부 채널 발송(카카오 등)은 연결하지 않았습니다. 범위 밖인 F037 리뷰 초안·게시, F038 캠페인은 건드리지 않았습니다.

## 설계 결정
1. 재오픈 신호는 요청 본문에서 받지 않고 서버가 유도합니다. 도메인에 `CUSTOMER_REPLY_SIGNAL = "customer_reply"`(신호 종류)와 `customer_reply_signal_ref(interaction)`(인스턴스 참조 `customer_reply:{channel}:{externalMessageId 또는 서버 상호작용 id}`)를 두었습니다. 완료 계약은 신호 종류만 등록하고(다른 기능의 `incident_recurred` 같은 어휘 방식과 같음), 인스턴스 참조는 `customer_cases.reopen_signal_refs`와 관리자 케이스 이벤트의 `evidence_refs`에 남깁니다. `ReopenBody`에서 `reopenSignalRef` 필드를 삭제했습니다(`extra="forbid"`라 보내면 422).
2. 서버가 확인하는 원천은 사건 기록과 서버 시계입니다(`_assert_new_customer_reply`와 API의 시계 검사). 고객 회신이 아래를 모두 통과해야 새 신호입니다.
   - 채널이 사건이 아는 고객 채널이어야 합니다(`channel_refs` 또는 기존 고객 상호작용의 채널). 내부 사실 확인 채널(`internal_fact_*`)은 거절합니다.
   - 마지막 응답(수기 게시 진술, 공급자 전달 영수증)과 마지막 종결 시각보다 엄격히 나중이어야 합니다.
   - 본문 참조(`redacted_body_ref`)나 출처 참조(`source_ref`)가 기존 상호작용과 같으면 재전송으로 보고 거절합니다.
   - 같은 신호 참조의 재사용은 거절합니다(기존 유일성 검사). 같은 `(채널, externalMessageId)`는 DB 유일 인덱스로도 막힙니다.
   - 회신 시각이 서버 시계보다 5분 넘게 앞서면 거절합니다(`PostgresCustomerCaseService(clock=...)`로 주입 가능, 기본은 현재 UTC).
3. 응답을 기록하면 고객 확인 대기로 갑니다. `attest`가 게시 진술을 저장한 뒤 새 유스케이스 `await_customer_response`(기존 `transition_customer_case(WAITING_CUSTOMER)` 사용)로 `waiting_customer`까지 한 트랜잭션에서 적용합니다. DB 트리거가 갱신당 version +1만 허용하므로 저장소에 `compare_and_set_steps`를 추가했고(기존 `compare_and_set`은 이를 호출), 결과 version은 +2입니다. 중간 상태에서 멈추면 `no_response`가 닿지 않으므로 한 트랜잭션으로 묶었습니다. `CustomerCase`에는 `waiting_customer`가 응답 증거 없이 존재할 수 없다는 불변식을 추가했습니다.
4. 답변류 종결(`answered`, `corrected`, `replaced_manually`, `refunded_manually`)은 마지막 응답 뒤에 고객 채널로 들어온 상호작용이 있어야 합니다(`has_customer_reply_since_last_response`). 내부 사실 확인 답변과 우리가 보낸 상호작용은 세지 않습니다. 완료 계약 검사 뒤에 적용하므로 기존 `external_receipt:` 등 완료 증거 오류가 먼저 나옵니다. `no_response`는 `waiting_customer`에서만(기존 규칙), `invalid`는 어느 상태에서나 확인 없이 가능합니다.
5. 화면은 같은 규칙을 따릅니다. `customerRepliedSinceResponse`를 상세 응답에서 계산해(백엔드와 같은 규칙) 답변류 사유를 잠그고, 잠금 사유와 '고객 회신을 기다리는 중입니다' 안내를 한국어로 표시합니다. BFF 검증기(`customer-reopen`)에서도 `reopenSignalRef`를 뺐습니다.
6. 선택하지 않은 대안: (a) 신호를 요청 본문에 두고 서버가 형식만 검사하는 안은 본문 값이 신호를 고르는 문제가 그대로라 제외했습니다. (b) 리뷰 웹훅 행(`reviews`)과 대조하는 안은 수기 접수 사건이 도달할 수 없어 제외했고, F037 연결 단계의 몫입니다. (c) DB 트리거에 확인 규칙을 넣는 안은 migration이 필요해 이번에는 하지 않았습니다(0209~0210 미사용).

## 변경 파일
모두 `C:/Users/aquap/.codex/worktrees/p71-customer/` 아래입니다. 변경 줄 수는 W 트리 대비 양쪽 줄 수 합계입니다.
- `src/domain/entities/customer_case.py` (95): 신호 상수·유도 함수, `has_customer_reply_since_last_response`, 새 회신 검증, `reopen_customer_case` 시그니처(`reopen_signal_ref` 삭제), `resolve_customer_case` 고객 확인 규칙, `waiting_customer` 불변식.
- `src/application/use_cases/customer_cases.py` (21): `await_customer_response` 추가, `record_customer_response`의 `reopen_signal_ref` 삭제.
- `src/infrastructure/api/customer_cases.py` (46): `ReopenBody` 필드 삭제, `attest`의 대기 전이, `reopen`의 시계 검사·고정 신호 종류·유도 참조 증거, 서비스 `clock` 인자.
- `src/infrastructure/persistence/customer_case_repository.py` (150, 대부분 `compare_and_set` 본문 이동): `_compare_and_set_in_cursor`, `compare_and_set_steps` 추가. `compare_and_set` 동작은 같습니다.
- `web/lib/customer-reply.ts` (56), `web/components/CustomerReplyForm.tsx` (9): 고객 회신 판정, 사유 잠금, 안내 문구.
- `web/lib/manager-bff.ts` (2): `customer-reopen` 검증에서 `reopenSignalRef` 삭제.
- `web/lib/api/generated.ts` (생성물): `OPENAPI_SHA256` 줄과 `ReopenBody` 줄만 바뀝니다(`generate_openapi_types.py`로 재생성, `--check` 통과).
- 시험: `test/unit/customer/test_customer_case_confirmation.py` (신규, 18개), `test/integration/test_customer_case_api_pg.py` (기존 전체 루프 1개 수정, 신규 6개 함수/11 케이스), `test/unit/customer/test_customer_case.py`, `test/unit/customer/test_customer_case_redacted_ref.py`, `test/e2e/test_plan40_local_feature_loops.py`(새 규칙에 맞춘 기존 시험 수정), `web/lib/customer-reply.test.ts`, `web/components/CustomerReplyForm.test.tsx`.

## RED 증거
구현 전에 시험을 먼저 쓰고 실패를 확인했습니다.
1. `uv run --frozen --no-sync pytest test/unit/customer/test_customer_case_confirmation.py --tb=line` -> 수집 단계 `ImportError: cannot import name 'await_customer_response'`, EXIT=2.
2. `uv run --frozen --no-sync pytest test/integration/test_customer_case_api_pg.py --tb=line` -> 11 failed, 4 passed, EXIT=1. 실패 원인은 `published_manually_attested == waiting_customer` 불일치, `answered` 종결이 200으로 통과, 재오픈 거절 케이스 6종 전부 거절되지 않음입니다.
3. 구 코드가 위조 신호를 받는지 임시 PG 프로브로 직접 확인했습니다(프로브 파일은 확인 뒤 삭제). 구 코드에서 `channel="naver"`(사건에 없는 채널), 기존 본문·출처 참조 재사용, 응답 시각보다 이른 `occurredAt`, 임의 문자열 `reopenSignalRef="anything-i-like"`로 보낸 재오픈이 `status=200`, 상태 `reopened`, `reopenSignalRefs=['anything-i-like']`로 통과했습니다.
4. `pnpm exec vitest run lib/customer-reply.test.ts components/CustomerReplyForm.test.tsx` -> 7 failed, 30 passed, EXIT=1.

## GREEN 증거
- 신규·수정 단위와 회귀(비 PG): `uv run --frozen --no-sync pytest test/unit/customer test/unit/api/test_customer_cases_api.py test/unit/api/test_openapi_types_generation.py test/unit/api/test_plan40_feature_flags.py test/unit/api/test_plan40_route_gate_coverage.py test/unit/domain/test_redacted_summary.py test/e2e/test_plan40_local_feature_loops.py test/readiness/test_plan40_connector_boundaries.py test/harness/test_clean_arch_boundaries.py test/harness/test_domain_import_order.py test/harness/test_bff_backend_path_parity.py test/harness/test_write_envelope_parity.py test/harness/test_case_action_callers.py test/harness/test_contract_enum_label_parity.py test/harness/test_bff_state_filters_match_the_backend.py test/harness/test_feature_screen_param_parity.py test/harness/test_list_detail_links_land.py test/harness/test_security_skip_guard.py` -> 306 passed, EXIT=0.
- PG: `test/integration/test_customer_case_api_pg.py` 15 passed, `test/security/test_customer_case_persistence_security.py` 5 passed, `test/security/test_customer_case_scope.py` 1 passed, `test/integration/test_redacted_summary_pg.py` 8 passed. 모두 EXIT=0.
- 한 번에 묶어 돌린 첫 회귀에서 `test_customer_case_rls_and_quarantine_privilege_fail_closed`가 fixture 단계 `psycopg.errors.OutOfMemory: out of shared memory`(`max_locks_per_transaction`)로 error였습니다. 코드 결함이 아니라 PG 잠금 한도 문제이며, 단독 실행에서 5 passed입니다.
- 시험 민감도 확인: 시계 검사를 무력화하고 채널 검사를 `if False`로 바꾼 임시 변경에서 재오픈 거절 시험 3개(미지 채널, 내부 채널, 미래 시각)가 실패했고, 변경은 원복했습니다.
- 웹: `pnpm exec vitest run lib/customer-reply.test.ts lib/customer-intake.test.ts components/CustomerReplyForm.test.tsx components/CustomerFactCheck.test.tsx components/CustomerCaseIntake.test.tsx lib/case-detail.test.ts lib/feature-views.test.ts lib/bff-seam.test.ts lib/manager-bff.test.ts lib/api/contracts.test.ts lib/manager-catchall-routes.test.ts` -> 11 files, 229 passed. `lib/font-subset.test.ts lib/brand-font.test.ts` 12 passed, `node scripts/build-font-subsets.mjs --check` 일치. `pnpm --dir web run typecheck` EXIT=0, eslint(변경 5개 파일) EXIT=0.
- 정적 검사: 변경 py 9개에 `ruff check` 0 오류, `ruff format --check` 통과, `mypy` 4개 소스 `no issues found`. `generate_openapi_types.py --check` 통과(재생성 뒤).

## 미완료·위험
1. 동작 변경: 응답을 기록한 사건은 고객 회신이 기록되기 전에는 `answered` 등으로 닫히지 않습니다. 공개 리뷰 답글처럼 고객이 다시 쓰지 않는 사건은 `고객 회신 없음(no_response)`으로 닫게 됩니다. 지시문('고객 확인 없이 resolved로 종결하려 하면 거절되거나 정해진 사유가 필요')을 그대로 따랐습니다. 제품이 점주 단독 종결을 일부 유형(예: `inquiry`)에 허용해야 하면 `resolve_customer_case`의 조건에 사건 유형·민감도 분기를 넣는 후속 결정이 필요합니다. 확인이 필요한 결정입니다.
2. 고객 회신 뒤 종결 경로가 깁니다. 회신이 기록되면 상태는 `reopened`이고 `reopened -> resolved` 전이는 도메인과 DB 트리거 모두에 없어서, 사실 확인 요청·응답으로 `triaged`를 거쳐 닫거나 다시 초안·게시 진술·대기를 반복해야 합니다. 이를 줄이려면 migration(0209 후보, 트리거 함수 교체)과 전이 추가가 필요하며 이번에는 하지 않았습니다.
3. '서버가 확인한 원천'의 한계: 외부 채널 증명(커넥터·서명 웹훅)은 없습니다. 서버는 사건 기록, 유일성, 시계로 검증하고, 회신 자체의 존재는 쓰기 권한이 있는 점주·본사 역할의 입력과 `redacted:` 참조에 의존합니다. 리뷰 웹훅 행과의 연결은 F037 후속입니다.
4. 고객 확인 규칙은 도메인·API에서만 강제합니다. DB 트리거는 `published_manually_attested -> resolved`를 계속 허용하므로 API를 거치지 않는 직접 SQL은 막지 못합니다.
5. API 계약 변경: `POST /v1/customer-cases/{id}/customer-response`에서 `reopenSignalRef`를 보내면 422이고, `manual-publish-attestations` 응답의 `version`이 +2, `state`가 `waiting_customer`입니다. 이 필드를 보내던 웹 화면은 없었고(`grep` 확인), BFF 검증기와 생성 타입을 함께 고쳤습니다.
6. Playwright 브라우저 시험은 실행하지 않았습니다. 이 흐름이 새로 만든 spec도 없습니다(화면 변화는 vitest로 확인).
7. 이번에 하지 않은 것: 게시 진술·대기 전이 때 `manager_cases` 투영 갱신(A단계 후보 3), 초안의 사실 대조(후보 2), 문서(`docs/plans/PLAN_42_customer_case_lifecycle.md`, `TESTING.md`) 갱신.

## 통합 시 주의
- migration 사용: 없음 (배정 0209~0210 미사용).
- 새 라우트·화면·포트 없음. 등록부(`feature_flags.py`, `test_bff_backend_path_parity.py`, `screens.manifest.ts`, `assistant-surfaces.test.ts`, 폰트 서브셋)는 바꾸지 않았고, 관련 센서는 위 회귀에서 통과했습니다.
- 공용 파일 변경 줄:
  - `web/lib/api/generated.ts`: 2행 `OPENAPI_SHA256` 값과 `src__infrastructure__api__customer_cases__ReopenBody` 줄(`"reopenSignalRef" : string;` 삭제). 다른 흐름과 병합한 뒤 `uv run --frozen --no-sync python scripts/tools/generate_openapi_types.py`로 재생성하고 `--check`로 확인하는 것이 안전합니다.
  - `web/lib/manager-bff.ts`: `case 'customer-reopen'` 필수 필드에서 `reopenSignalRef: text(1, 500),` 1개 삭제.
  - `src/domain/interfaces/ports/__init__.py`, `src/infrastructure/composition/*.py`, `runtime.py`: 변경 없음.
- 충돌 가능성: `src/domain/entities/customer_case.py`, `src/infrastructure/api/customer_cases.py`, `src/application/use_cases/customer_cases.py`, `test/integration/test_customer_case_api_pg.py`는 F036·F037 흐름이 같은 파일을 수정할 수 있습니다(A단계 파일 겹침 지도). 특히 `reopen_customer_case`·`record_customer_response`의 시그니처가 바뀌었고(`reopen_signal_ref` 삭제), `resolve_customer_case`가 답변류에 고객 회신을 요구합니다. F037이 이 상태 기계를 쓰면 이 규칙을 전제로 해야 합니다.
- 줄바꿈: `ruff format`이 `src/infrastructure/api/customer_cases.py`를 LF로 바꿨습니다(`.gitattributes`의 `*.py text eol=lf`와 일치). 나머지 편집 파일은 기존 줄바꿈을 보존했습니다.
- 기존 시험 수정(동작 변경에 따른 정당한 수정): `test_customer_case.py` 4개(응답 직후 `answered` 종결을 대기 뒤 `no_response`로, 신호 형식을 유도 참조로), `test_customer_case_redacted_ref.py` 2개(`reopenSignalRef` 제거, 거부 시험 추가), `test_plan40_local_feature_loops.py` 1개, `test_customer_case_api_pg.py` 전체 루프 1개.
