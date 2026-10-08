# PLAN_70 Phase 2 route 삭제 실행 기록 (p2-run-routes)

상태: 완료 (R1 `47830934`, R2 `ab7a4287`, R3 `43e34bc3`, R4 `faa2ae79`, 종합 확인 완료)

공통 메모
- 사용자 결정 P2-Q9에 따라 제거 권고 9개 route만 지웁니다. 같은 경로의 다른 method(POST growth customer-segments, POST growth campaigns)와 조건부·유지 권고 route는 건드리지 않습니다.
- 커밋 꼬리말은 지시문의 `Claude Opus 5.5` 대신 시스템 지침의 `Claude Sonnet 5.5`를 썼습니다(실제 작성 모델 기준, 앞 실행 기록과 같은 처리).
- `docs/qa/*.json`, `matrix-backend.md`, `inventory.md`는 명세 C.4에 따라 route 제거 커밋에서 고치지 않고 보류합니다. 이유: 이 파일들은 HEAD보다 오래됐고, PLAN68 동결 증거(`freeze.json`, `qualification.json`)가 해시를 기록합니다. 어떤 시험도 이 파일을 읽지 않는 것을 `git grep`으로 확인했습니다. 소유자가 정리 시점을 정해야 합니다.
- 작업 도구: scratchpad `plan70/routes_tools/rmblock.py`(들여쓰기 블록 삭제, CRLF 보존, 줄 수 기대값 검사).
- 작업 트리의 CRLF(autocrlf)는 그대로 보존했습니다. 커밋 때 git의 CRLF 경고는 정상입니다.

## 절 목록

- R1: 묶음 10 읽기 3개(growth customer-segments GET, campaigns GET, dispatch-preview GET)와 묶음 12 route 1번(schedules/drafts/{id} GET)
- R2: 묶음 6 control/stores GET
- R3: 묶음 5 incidents assign, close
- R4: 묶음 7 pos connections GET, pos events GET (P2-Q1 보안 표시 시험 단언 수정 포함)
- 종합 확인: pytest test/harness test/unit test/security 1회

## R1 (커밋 47830934)

- 재확인(지우기 직전 검색): 4개 route 모두 웹 UI, `archive/mobile/`, `e2e/**`(01-idor 항목은 POST campaigns뿐), `scripts/seed/**`에 호출처가 없었습니다. BFF는 growth 두 파일의 GET 분기와 schedules catch-all의 `drafts` 자원이 있었고, `dispatch-preview` BFF는 W2에서 이미 지워져 '이미 없음'으로 처리했습니다. pytest 호출처는 명세와 같았습니다(growth PG 시험 1곳, schedule PG 시험 2곳, 게이트 가족 등재, 보안 존재 단언). 새 호출처 없음.
- 지운 것
  - `src/infrastructure/api/growth.py`: 핸들러 3개와 서비스 메서드 `list_customer_segments`, `list_campaigns`, `campaign_dispatch_preview` 133줄. 공유 코드(`_segment_item`, `_campaign_item`, `_active_customer_rows`, `_customer_from_row`, `build_customer_segment`)는 남겼습니다.
  - `src/infrastructure/api/schedules.py`: 핸들러와 서비스 메서드 `draft_detail`, 응답 모델 `ScheduleDraftEnvelopeDTO`. `self_schedule` 설명 글에 개정 문장을 덧붙였습니다.
  - BFF: `web/app/api/growth/customer-segments/route.ts`, `web/app/api/growth/campaigns/route.ts`의 GET 분기와 쓰지 않게 된 import, schedules catch-all의 GET 허용 자원 `drafts`.
  - `web/lib/api/generated.ts` 재생성(`pnpm run api:generate`): 경로 262에서 260, 스키마 446에서 445.
- 옮긴 것: 이전 초안의 `input_stale` 단언 2곳(`test_schedule_api_pg.py`, `test_schedule_vacancy_draft_binding_pg.py`)을 SQL 대신 `GET /v1/schedules/cycles/{id}`의 `versions[].input_stale`로 옮겼습니다. `input_stale`이 읽을 때 계산되는 값(`current_input_watermark` 비교)이라 SQL로는 같은 값을 얻을 수 없고, 사이클 상세가 같은 계산을 모든 버전에 적용하기 때문입니다.
- 대체 시험 판단: `test_growth_api_pg.py`의 동의 철회 뒤 후보 0 단언은 이 route가 유일한 HTTP 확인이었습니다. 같은 규칙은 `test_campaign_opportunity_api_pg.py::test_campaign_preview_manual_result_loop_rechecks_consent`의 기회 계획 단언(`consent_missing_or_revoked` 제외 1건)이 계속 잽니다. 그래서 대체 시험을 새로 만들지 않았습니다.
- 고친 센서: `test/unit/api/test_feature_gate_families.py`(dispatch-preview 등재 항목과 개수 문구 14개에서 13개), `test/security/test_campaign_direct_dispatch_forbidden.py`(dispatch-preview 경로 존재 단언 1줄, 보안 시험 함수 삭제 없음), `web/app/api/schedules/[[...operation]]/route.test.ts`(drafts GET 404 시험 1개 추가).
- RED 확인: 게이트 가족 등재 항목을 먼저 지우자 dispatch-preview 미등재로 실패했습니다. 백엔드 drafts GET을 지운 뒤 BFF를 그대로 두었을 때 `test_bff_backend_path_parity`가 `/v1/schedules/${resource}/${id}`의 drafts 값 불일치로 실패했습니다. 이후 BFF를 고쳐 통과했습니다.
- 문서: `docs/specs/SPEC_화면_배선.md`의 '당시 진단' 블록에 2026-10-07 PLAN_70 개정 문단을 덧붙였습니다. `docs/audits/diagnosis_20260827_원본`, `docs/release/plan68/evidence/**`는 기록물이라 건드리지 않았습니다.
- 실행한 명령과 결과
  - `ruff check`, `ruff format --check`(바뀐 py 파일 7개): 통과(E501 한 줄은 고친 뒤 재실행)
  - `mypy` 전체: 697 source files 이슈 없음
  - pytest(게이트 가족, route 게이트 범위, 플래그, OpenAPI 생성 일치, schedule API 단위, 캠페인 기회 API 단위, BFF 경로 일치, 쓰기 봉투, case action callers, 캠페인 직접 발송 금지 보안): 162 passed
  - PG(55468) `test_growth_api_pg`, `test_campaign_opportunity_api_pg`, `test_schedule_api_pg`, `test_schedule_vacancy_draft_binding_pg`: 48 passed
  - `pnpm run typecheck` 통과, `pnpm --dir web lint` 오류 0 경고 33, vitest 6개 파일 70개 통과, `pnpm run api:check` 통과
- 유지로 바뀐 항목: 없음.
- 남은 문제: `docs/qa/*.json` 보류(위 공통 메모). `docs/audits/diagnosis_20260827_원본/04_spec_gap.md:113`이 GRO-03을 `dispatch-preview` 구현됨으로 적고 있으나 진단 원본 기록이라 그대로 둡니다. 보안 기준선 상수는 건드리지 않았습니다(삭제한 보안 시험 함수 없음).

## R2 (커밋 ab7a4287)

- 재확인: `GET /v1/control/stores`의 호출처는 시험 3곳뿐이었습니다(`test_control_plane_api_pg`, `test_member_lifecycle_pg`, `test_member_roster_pg`의 `_stores` 도우미). 웹 UI, BFF, catch-all 허용목록, `archive/mobile/`, `e2e/**`(01-idor에는 `PUT tenant-policy`만 있음), `scripts/seed/**`에는 없었습니다. 웹의 매장 목록은 `GET /v1/stores`입니다. 새 호출처 없음.
- 지운 것: `src/infrastructure/api/control_plane.py`의 핸들러와 `PostgresControlPlaneService.list_stores`(40줄). 같은 이름의 다른 클래스 메서드(`product_approvals`, `onboarding`, `main`)와 `is_tenant_wide`는 남겼습니다. `web/lib/api/generated.ts` 재생성(경로 260에서 259).
- 옮긴 것(명세는 '단언만 지운다'였으나 보증이 사라지지 않도록 살아 있는 route로 옮겼습니다)
  - `test_control_plane_api_pg.py::test_store_and_membership_scope_is_durable_role_and_tenant_scoped`: 401, 매니저 범위, 본사(`hq_admin`, `store_id` 없음), 역할이 어긋난 오너 403, 비활성 멤버십 403을 `GET /v1/control/memberships`로 옮겼습니다. 둘 다 `_active_memberships`를 지납니다.
  - `test_member_lifecycle_pg.py`: 종료 뒤 다른 매장 권한이 남는 단언을 `control/memberships`로 옮겼습니다.
  - `test_member_roster_pg.py::test_scope_partition_is_explicit_for_hq_owner_manager_staff_and_auditor`: IAM-03의 역할별 매장 집합 단언을 `GET /v1/stores`로 옮겼습니다. 시험 앱에 `PostgresProductApprovalService`를 연결했습니다. 옛 route가 있는 상태에서 새 route가 같은 기대 집합(owner, hq는 2개 매장, manager, staff, auditor는 1개, tenant-b는 자기 매장)을 내는 것을 먼저 확인했습니다.
- 고친 센서: 없음. 등재 사전에 이 route 항목이 없습니다(`/v1/control`은 접두사 면제). RED는 route를 지운 직후 `test_generated_types_are_byte_current`가 실패하는 것으로 확인하고, `pnpm run api:generate` 뒤 통과했습니다.
- 보안 기준선: 보안 표시 시험 함수 삭제 없음, 상수 변경 없음.
- 실행한 명령과 결과
  - `ruff check`, `ruff format --check`(바뀐 py 4개): 통과. `mypy` 전체: 697 source files 이슈 없음.
  - PG(55468) + 단위 + 하네스(`test_control_plane_api_pg`, `test_member_lifecycle_pg`, `test_member_roster_pg`, `test_tenant_quota`, `test_assignable_members_pg`, `test_hq04_staff_b_auth_pg`, `test_member_lifecycle`, `test_member_role_change`, `test_member_mutation_dispatch`, `test_reassign_target_source`, `test_openapi_types_generation`, `test_plan40_route_gate_coverage`, `test_feature_gate_families`, `test_bff_backend_path_parity`): 233 passed.
  - `pnpm run typecheck` 통과, lint 오류 0 경고 33, vitest(api/contracts, bff-seam) 28개 통과, `pnpm run api:check` 통과.
- 유지로 바뀐 항목: 없음. 남은 문제: 없음(`docs/qa` 보류는 공통 메모).

## R3 (커밋 43e34bc3)

- 재확인: `assign`, `close`의 호출처는 `test_incidents_api.py`의 route 집합 단언과 `test_plan40_feature_flags.py`의 F09 접두사 예시(`/v1/incidents/i-1/close`)뿐이었습니다. 웹 UI, BFF(`manager-catchall-routes.ts`의 `INCIDENT_ACTIONS`에 `facts`, `acknowledge`, `take-over`, `manual-attestations`, `reopen`만 있음), `archive/mobile/`, `e2e/**`, `scripts/seed/**`에는 없었습니다. 새 호출처 없음.
- 지운 것: `src/infrastructure/api/incidents.py`의 핸들러 `assign_owner`(18줄)와 `close_with_attestation`(16줄). 서비스 메서드 `acknowledge`, `attest_closure`와 요청 모델 `AcknowledgeBody`, `ClosureAttestationBody`는 `acknowledge`, `manual-attestations` 핸들러가 함께 쓰므로 남겼습니다. `web/lib/api/generated.ts` 재생성(경로 259에서 257, 스키마 445 유지).
- 고친 센서와 시험: `test_incidents_api.py`에서 assign, close 기대를 지우고 '두 경로가 없다' 단언을 먼저 더해 실패(RED)를 확인한 뒤 route를 지워 통과시켰습니다. `test_plan40_feature_flags.py`의 F09 예시를 살아 있는 `/v1/incidents/i-1/manual-attestations`로 바꿨습니다(접두사 기반이라 같은 보증 유지).
- 보안 기준선: 보안 표시 시험 함수 삭제 없음, 상수 변경 없음. `test_write_envelope_parity`, `test_case_action_callers` 등재는 이 두 route와 무관해 변경하지 않았습니다.
- 실행한 명령과 결과
  - `ruff check`, `ruff format --check`(바뀐 py 3개): 통과. `mypy` 전체: 697 source files 이슈 없음.
  - PG(55468) + 단위 + 하네스 + 보안 + 준비(`test_incidents_api`, `test_plan40_feature_flags`, `test_openapi_types_generation`, `test_plan40_route_gate_coverage`, `test_feature_gate_families`, `test_incident_pg`, `test_redacted_summary_read_pg`, `test_staff_invitations_pg`, `test_incident_forbidden_actions`, `test_trace_ref_opacity`, `test_plan40_connector_boundaries`, `test_bff_backend_path_parity`, `test_write_envelope_parity`, `test_contract_enum_label_parity`, `test_feature_screen_param_parity`, `test_list_detail_links_land`, `test_case_action_callers`): 287 passed.
  - `pnpm run typecheck` 통과, lint 오류 0 경고 33, vitest(api/contracts, manager-catchall-routes) 15개 통과, `pnpm run api:check` 통과.
- 유지로 바뀐 항목: 없음. 남은 문제: 없음.

## R4 (커밋 faa2ae79)

- 재확인: `connections`, `events`의 호출처는 `test_pos_webhook_api_pg.py`의 시험 2개(보안 표시 1개 포함)뿐이었습니다. 웹 UI, BFF, catch-all 허용목록, `archive/mobile/`, `e2e/**`(01-idor의 POS 항목은 웹훅 수신), `scripts/seed/**`에는 없었습니다. 새 호출처 없음. 대조 route(`GET·POST /v1/pos/reconciliation`)와 웹훅 수신은 지우지 않았습니다.
- 지운 것: `src/infrastructure/api/pos_webhooks.py`의 핸들러 2개, 서비스 메서드 `list_connections`(29줄), `list_event_markers`(18줄). 명세에 없던 연쇄 고아 `_resolved`, 상수 `_STATUS_ROLES`, 쓰지 않게 된 import(`Annotated`, `Query`, `require_store_in_scope`)도 함께 지웠습니다. `_resolve_secret`은 수신 경로(`receive`)가 쓰므로 남겼습니다. 모듈 설명 글에 개정 문장을 덧붙였습니다. `web/lib/api/generated.ts` 재생성(경로 257에서 255, 합계 262에서 255로 명세 예측과 같음).
- 보안 표시 시험 1개 수정(P2-Q1): `test_webhook_and_connection_status_fail_closed`의 조회 route 403 단언 2개(staff, 타 테넌트)를 지우고, 두 경로가 OpenAPI에 없다는 단언과 수신 route가 있다는 양성 대조로 바꿨습니다. 나머지 fail-closed 단언(서명 오류, 오래된 시각, 비밀 포함 본문, 타 테넌트, 리졸버 없음, 비활성 연결)은 그대로입니다. 지운 보안 시험 함수는 없습니다. 보안 기준선 상수는 고치지 않았습니다.
- 옮긴 것: `test_signed_webhook_is_normalized_idempotent_and_marks_local_downstream`의 이벤트별 `downstream_status`와 `signature_verified` 단언을 SQL 직접 읽기로 옮겼고, 연결 상태 조회 단언(`credential_configured` 등 읽기 모델 가림)은 route와 함께 지웠습니다. 쓰지 않게 된 `_auth` 도우미를 지웠습니다.
- 문서: `docs/plans/PLAN_61_workflow_engine.md`의 POS 실측 표 아래에 개정 문단과 제거 표기를 덧붙였습니다.
- RED 확인: 조회 route가 있는 상태에서 route 부재 단언을 먼저 넣자 보안 시험이 그 단언에서 실패했고(같은 파일의 나머지 12개 통과), route를 지운 뒤 통과했습니다.
- 실행한 명령과 결과
  - `ruff check`, `ruff format --check`(바뀐 py 2개): 통과(미사용 import 3개는 `ruff --fix`). `mypy` 전체: 697 source files 이슈 없음.
  - PG(55468) + 단위 + 보안 + 하네스(`test_pos_webhook_api_pg`, `test_margin_manual_entry_pg`, `test_workspace_provisioning_pg`, `test_pos_reconciliation_pg`, `test_pos_signed_envelope`, `test_pos_business_date_is_korean`, `test_pos_webhook_normalization`, `test_pos_reconciliation`, `test_openapi_types_generation`, `test_plan40_route_gate_coverage`, `test_feature_gate_families`, `test_bff_backend_path_parity`, `test_write_envelope_parity`): 227 passed.
  - `test_security_gate_scope`: 기준선 표류 시험 1개 실패(기준선 실패, 이번 변경 전에도 같음).
  - `pnpm run typecheck` 통과, lint 오류 0 경고 33, vitest(api/contracts) 2개 통과, `pnpm run api:check` 통과.
- 유지로 바뀐 항목: 없음. 남은 문제: PLAN_66 IMP-01(연결별 상태를 안전한 관리 경로로 제공)은 `docs/release/plan66/implementation-status.json`에서 `pending`이고 증거가 없어서 제거한 route와 묶인 완료 기록은 없습니다. 다만 연결 상태를 읽는 표면이 이제 없으므로, IMP-01을 구현할 때는 새 읽기 표면을 만들어야 합니다(요건 문장은 건드리지 않았습니다).

## 종합 확인

- 커밋 4개: R1 `47830934`, R2 `ab7a4287`, R3 `43e34bc3`, R4 `faa2ae79`. 되돌린 묶음 없음, 유지로 바뀐 항목 없음. 9개 route를 모두 지웠습니다(`growth customer-segments` GET, `growth campaigns` GET, `dispatch-preview` GET, `schedules/drafts/{id}` GET, `control/stores` GET, `incidents/{id}/assign`, `incidents/{id}/close`, `pos/connections` GET, `pos/events` GET).
- OpenAPI 계약: 경로 262에서 255(명세 C.1 예측과 같음), 스키마 446에서 445. `pnpm run api:check` 통과.
- 종합 실행: `PYTHONUTF8=1 uv run --frozen --no-sync pytest test/harness test/unit test/security`를 PG 환경 변수 없이 1회 실행했습니다. 결과 3 failed, 7527 passed, 125 skipped(358초). 실패 3건은 모두 기준선 실패입니다: `test_env_key_parity::test_src_env_reads_are_documented_in_env_example`, `test_security_gate_scope::test_the_baseline_has_not_drifted_far_behind_reality`, `test_tracked_binary_assets_stay_bounded::test_tracked_binary_assets_do_not_grow_past_the_frozen_ceiling`. 새 실패 0건. 통과·건너뜀 수는 앞 묶음(PD2, DG)의 종합 실행과 같습니다(7527, 125 skipped).
- 묶음별 PG 시험(55468, 한 번에 한 프로세스)은 R1 48, R2 30(+단위·하네스 포함 233), R3 287(PG, 단위, 하네스, 보안, 준비 혼합), R4 227(혼합)이 모두 통과했습니다.
- 실행하지 않은 것: Playwright, `pnpm run verify`, `pnpm --dir web build`, `pytest test` 전체, 웹 vitest 전체(영향받는 파일만 실행).
- 보안 기준선: 지운 보안 표시 시험 함수 0개, 단언만 고친 보안 시험은 2개(`test_f10_exposes_preview_and_manual_routes_but_no_effect_route`의 dispatch-preview 존재 단언 1줄, `test_webhook_and_connection_status_fail_closed`의 조회 403 단언 2개를 route 부재 단언으로 교체). `test_security_gate_scope.py` 상수는 고치지 않았습니다.
- 명세와 다르게 한 것 4가지
  1. 커밋 꼬리말을 `Claude Sonnet 5.5`로 썼습니다(실제 작성 모델 기준, 앞 실행과 같음).
  2. R2에서 `control/stores` 단언을 지우지 않고 살아 있는 route(`control/memberships`, `GET /v1/stores`)로 옮겼습니다. IAM-03 역할별 매장 범위 보증을 유지하기 위해서이며, 옛 route가 있는 상태에서 기대 집합이 같음을 먼저 확인했습니다.
  3. R1에서 이전 초안 `input_stale` 단언을 명세의 'SQL로 읽기' 대신 `GET /v1/schedules/cycles/{id}`의 `versions`로 옮겼습니다(`input_stale`이 읽을 때 계산되는 값이라 SQL로 재현할 수 없음).
  4. R4에서 명세의 연쇄 고아 목록에 없던 `_resolved`, `_STATUS_ROLES`, 미사용 import 3개도 함께 지웠습니다.
- 소유자 확인이 필요한 것
  - `docs/qa/*.json`, `matrix-backend.md`, `inventory.md`, `test-plan.md`, `report-20260824.md`의 9개 route 항목은 정리하지 않았습니다(명세 C.4, PLAN68 동결 증거의 해시와 얽힘). 정리 시점을 소유자가 정해야 합니다.
  - R1의 `dispatch-preview` 제거로 'GRO-03은 preview까지 구현됨'이라는 `docs/audits/diagnosis_20260827_원본/04_spec_gap.md:113` 기록과 현재 코드가 어긋납니다(진단 원본이라 그대로 둠).
  - PLAN_66 IMP-01(연결별 상태 제공)은 `pending`이고, 제거한 `pos/connections`가 읽기 표면 후보였으므로 구현할 때 새 표면이 필요합니다.
  - 보류로 남긴 조건부 제거 9개 route와 '유지' 권고 route는 건드리지 않았습니다.
- 환경 메모: `rmblock.py`(scratchpad `plan70/routes_tools/`)는 들여쓰기 블록을 줄 수 기대값과 함께 지웁니다. 작업 트리는 CRLF(autocrlf)이며 모든 편집이 줄바꿈을 보존했습니다. 이 묶음 중에는 `next typegen`을 실행하지 않아 `web/next-env.d.ts`는 바뀌지 않았습니다.

상태: 완료 (R1~R4 커밋, 종합 확인 완료)
