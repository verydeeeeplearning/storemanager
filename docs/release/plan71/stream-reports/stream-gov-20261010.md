# gov 흐름 보고서: P71-F060 B1 + F061 B1 (매니저 자료의 반환·파기 종류 포함)

상태: 구현과 검증을 마쳤습니다. 작업 트리 `C:/Users/aquap/.codex/worktrees/p71-gov`, DB `storeos_p71_gov`. 커밋·푸시는 하지 않았습니다.

공통 실행 환경(모든 명령 앞에 적용): 트리 루트에서 `UV_PROJECT_ENVIRONMENT=C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/.venv`, `PYTHONUTF8=1`, `STOREOS_REQUIRE_PG=1`, `STOREOS_TEST_ADMIN_DSN`·`STOREOS_TEST_APP_DSN`·`STOREOS_TEST_SANDBOX_CONTROL_DSN`이 모두 `127.0.0.1:55468/storeos_p71_gov`를 가리킵니다. 명령은 `uv run --frozen --no-sync pytest <파일> --tb=short`입니다.

## 목표

점주가 이용을 종료하거나 파기를 요청할 때, 새 매니저 자료(대화, 기억, 메모와 질문, 사례)가 자료 반환과 파기 대상에서 빠지지 않게 합니다. 근거는 PLAN_68 R68-16 '새 대화·기억·음성이 반환·파기·감사 경계에 포함'(`docs/plans/PLAN_68_agent_first_manager.md:127`, `docs/plans/PLAN_68C_agent_manager_verification.md:124`)입니다.

코드에서 다시 확인한 사실은 다음과 같습니다.
- 반환 종류는 18개(`src/domain/services/governance.py` `ALLOWED_MANIFEST_KINDS`), 파기 종류는 21개(`ALLOWED_PURGE_KINDS`)였고 `agent_*`, `manager_*` 표는 어느 쪽에도 없었습니다. 조사 보고서와 일치합니다.
- 매니저 표는 모두 67개입니다. 마이그레이션 정적 분석과 적용된 DB 카탈로그가 같은 67개를 보였습니다.
- 파기 실행기(`store.py` `_execute_item`)는 기존에 로컬 표 4종(sales, forecasts, telemetry, redacted_summary)만 실제로 지웠습니다. 나머지 종류는 `held`, `retention_review`로 남습니다.
- 반환 파일은 앱 역할 연결로 만들어지고 RLS가 적용됩니다. 매니저 표 일부는 소유자 본인 행만 보이고, 일부(수락된 작업 스냅샷, 목표, 책임)는 `app.manager_principal_kind='human'`과 `app.manager_membership_ref`로 묶인 사람 행위자만 읽습니다. 이 바인딩이 없으면 반환 파일이 오류 없이 빈 상태로 나옵니다(RED 2에서 실제로 확인했습니다).
- 대화·메모·산출물 표에는 앱 역할의 DELETE 권한이 없고, 판단·사례 원장 약 35개 표에는 DELETE를 막는 변경 불가 트리거가 있습니다. 대화 표를 외래 키로 참조하는 파생 기록과 판단 원장(`agent_action_decisions.intent_id`가 `agent_intent_revisions`를 참조)이 있어서, 대화 전체를 삭제하려면 판단 원장 삭제 결정이 필요합니다.
- 음성(F012) 자료 표는 아직 없습니다. 표가 생기면 아래 센서가 분류를 요구합니다.

## 설계 결정

### 새 종류

| 구분 | 종류 | 내용 |
|---|---|---|
| 반환 | `manager_conversations` | 대화 본체, 메시지, 본문, 해석, 계획, 근거, 항목 결과 |
| 반환 | `manager_intents` | 제안 초안·개정본, 수락된 작업·책임 스냅샷, 반복 책임, 목표 |
| 반환 | `manager_cases` | 업무 사례, 비공개 메모와 질문, 운영 산출물, 사람 확인 |
| 반환 | `manager_memory` | 점주 기억(`agent_store`)과 승인 대기 제안(`pending_writes`) |
| 반환 | `agent_workspace` | 에이전트 작업 문서(`agent_store`의 `store` 이름공간) |
| 파기 | `manager_conversation` | 파생 기록이 없는 대화를 삭제. 있으면 보류 |
| 파기 | `manager_case_note`, `manager_operational_output` | 비공개 메모·질문, 운영 산출물을 삭제 |
| 파기 | `manager_memory`, `agent_workspace` | 기억·수신 영수증·승인 대기 제안, 작업 문서를 삭제 |
| 파기 | `manager_case`, `manager_intent` | 목록에 올리고 보류(보존 결정 대기) |

### 표별 분류(67개 전수, 정본은 `MANAGER_TABLE_DISPOSITION`)

반환 열은 반환 종류, 파기 열은 파기 종류입니다. '-'는 해당 없음입니다.

| 표 | 반환 | 파기 | 이유 |
|---|---|---|---|
| agent_conversations, agent_conversation_contents, agent_conversation_messages | manager_conversations | manager_conversation 삭제 | 비공개 대화 본문. 파생 기록이 없을 때만 삭제 |
| agent_conversation_stores | - | manager_conversation 삭제 | 매장 연결 행. 반환 범위를 거르는 데 사용 |
| agent_message_processing, agent_conversation_commands | - | manager_conversation 삭제 | 큐 상태와 재생 캐시. 개인 내용 없음. 처리 중이면 대기 |
| agent_message_interpretations, agent_manager_plan_results, agent_manager_work_evidence, agent_manager_message_item_results | manager_conversations | manager_conversation 보류 | 메시지의 가공본. 외래 키·변경 불가 트리거로 묶여 있어 이 기록이 있으면 대화를 보류 |
| agent_manager_message_run_requests, agent_manager_message_publications, agent_manager_wakeups | - | manager_conversation 보류 | 해시·식별자·영수증. 대화를 보류하는 근거로만 사용 |
| agent_intent_drafts, agent_intent_revisions | manager_intents | manager_conversation 보류 | 제안 내용. 판단 원장이 개정본을 참조 |
| agent_intent_publications, agent_intent_publication_items, agent_intent_dismissals, agent_intent_families, agent_intent_family_candidates, agent_intent_family_adoptions, agent_intent_correction_reservations, agent_manager_intent_proposals | - | manager_conversation 보류 | 영수증·정정 계보. 내용은 반환하는 개정본의 사본 |
| agent_intent_commands | - | manager_intent 보류 | 수락 명령의 재생 캐시 |
| agent_accepted_intent_snapshots, agent_accepted_responsibility_snapshots, agent_responsibilities, manager_goals | manager_intents | manager_intent 보류 | 수락된 작업·책임·목표. 변경 불가 원장 |
| agent_accepted_intent_links, agent_accepted_responsibility_links, agent_accepted_intent_family_provenance | - | manager_intent 보류 | 연결 행 |
| manager_cases | manager_cases | manager_case 보류 | 사례 본체. 판단·감사 원장이 참조 |
| agent_manager_case_notes | manager_cases | manager_case_note 삭제 | 점주 비공개 메모·질문. 삭제 트리거 없음 |
| agent_manager_operational_outputs | manager_cases | manager_operational_output 삭제 | 점주 비공개 산출물. 삭제 트리거 없음 |
| agent_manager_human_attestations | manager_cases | - | 사람 확인 증거. DB 트리거가 보존 기한이 지난 행만 삭제를 허용하므로 만료 삭제 함수에 맡김 |
| agent_store | manager_memory, agent_workspace | manager_memory, agent_workspace 삭제 | 이름공간이 `manager_memory`·`manager_memory_receipts`(점주 기억), `store`(작업 문서)인 행만 매장에 귀속 |
| manager_case_events, manager_case_links, manager_reassign_*, agent_manager_case_tool_receipts, agent_manager_case_run_bindings, agent_manager_action_choices, agent_manager_deadline_sources, agent_manager_recheck_results, agent_manager_reassessment_results, agent_manager_events, agent_action_decisions, agent_action_heads, agent_decision_selections, agent_responsibility_commands, agent_responsibility_rounds, agent_tool_authorizations, agent_trajectory_events | - | - | 감사·판단 원장. 식별자와 해시만 담고 변경 불가. 삭제는 보존 결정이 필요 |
| agent_wakeup_commitments, agent_wakeup_claims, agent_source_event_receipts, agent_manager_worker_heartbeats, manager_decision_signing_keys, agent_trace_baselines | - | - | 처리 장치(임대, 하트비트, 서명 키, 기준선). 개인 내용 없음 |
| agent_soft_memories, agent_soft_memory_events | - | - | 사용자 단위 선호 기억. 매장에 귀속되지 않음. 결정 필요 |
| manager_vacancy_contact_* 4개 | - | - | 결원 연락 원장. 승인·발송 경계가 소유. 결정 필요 |

`pending_writes`는 `agent_*`·`manager_*` 표가 아니지만, 점주 기억 승인 제안(`kind='product_proposal'`, `target='manager_memory'`)에 기억 본문 미리보기가 들어 있어 `manager_memory`에 포함했습니다. 기존 기억 삭제 경로(`manager_memory.py` `_delete_proposals`)도 같은 이유로 이 행을 지웁니다. `audit_log`의 `manager.memory.*` 행은 해시 참조만 담은 감사 기록이라 제외했습니다.

### 핵심 결정과 근거

1. 반환은 요청 관리자 본인이 읽을 수 있는 행만 담습니다. 비공개 대화·메모·산출물이 소유자별 RLS로 보호되므로, 점주가 다른 직원의 비공개 기록을 받으면 안 된다는 보수적 판단입니다(사용자 결정 1).
2. 한 매장 반환에는 그 매장에만 속한 대화만 담고, 여러 매장에 걸친 대화는 제외합니다. 다른 매장 내용이 섞이지 않게 하기 위해서입니다. 제외 사실은 반환 대상 설명(reason)에 적습니다(사용자 결정 2).
3. 반환 파일을 준비·다운로드·내보내기 확인하는 모든 경로에서, 매니저 종류가 포함될 때만 `bind_manager_reader_for`를 호출해 호출자 트랜잭션에 사람 행위자 문맥을 묶습니다. 두 번째 연결을 열면 같은 트랜잭션이 잡은 잠금을 기다리므로 호출자 커서를 사용합니다.
4. 파기는 비공개 행을 요청자 RLS로는 모두 볼 수 없으므로, 대상 식별자 목록을 서비스 연결로 센 뒤 승인합니다. 내용은 읽지 않고 식별자만 읽습니다. 서비스 연결이 없으면 계획 단계에서 503(`purge_execution_not_configured`)로 거절합니다.
5. 삭제는 DELETE 트리거가 없는 표만 대상으로 합니다(`DELETED_TABLES`). 판단·사례·수락 원장은 기존 규칙(`held`, `retention_review`)과 같은 방식으로 보류하고, 파기 완료로 표시하지 않습니다. 보류가 남으면 요청 상태는 `partial`입니다.
6. 파생 기록이 있는 대화는 삭제하지 않고 보류합니다(증거: 14개 파생 표 중 하나라도 행이 있으면 보류하고 표별 건수를 effect에 기록). 처리 중 임대가 살아 있는 대화는 `pending`으로 둡니다.
7. 복원 차단은 기존 방식(묘비와 완료된 효과가 모두 있을 때만 차단)을 매니저 식별자에 맞게 옮겼습니다. INSERT 거절(트리거)과, 트리거를 건너뛰는 데이터 복원에 대비한 app 역할 SELECT 제한 정책을 모두 추가했습니다. 복원된 행은 `reconcile_purge`가 pending으로 되돌리고 `execute_purge`가 다시 지웁니다.
8. 동기화 목록이 스스로를 세지 못하는 문제(메모리 'sync-list-cannot-count-itself')에 대한 센서를 추가했습니다. 새 `agent_*`·`manager_*` 표가 분류되지 않으면 실패합니다.

### 파기 대상 식별자 형식

대화·사례·메모·산출물은 UUID 문자열입니다. `agent_store` 행은 `agent_store/<이름공간을 /로 이은 값>/<key>`, 승인 대기 제안은 `pending_writes/<id>`입니다. 이름공간 첫 원소가 `manager_memory`·`manager_memory_receipts`이면 `manager_memory`, `store`이면 `agent_workspace`로 분류합니다.

## 변경 파일

신규 파일
- `src/infrastructure/governance/manager_data.py` (638줄): 표 분류 레지스트리, 사람 행위자 바인더, 파기 대상 열거 SQL, 삭제·보류 실행기, 대사용 부재 확인.
- `src/infrastructure/persistence/migrations/0211_governance_manager_data_fences.sql` (106줄): 복원 차단 함수 1개와 트리거 5개, SELECT 제한 정책 10개.
- `test/integration/governance_manager_data.py`: 실제 native 경로로 매니저 행을 만드는 시험용 시더(`ConversationRepository`, `ManagerMemoryService`, `PostgresTenantStore`).
- `test/integration/test_governance_manager_scope_pg.py`: DB 카탈로그 센서 3개.
- `test/harness/test_governance_manager_scope.py`: 마이그레이션 정적 분석 센서 7개.

수정 파일
- `src/domain/services/governance.py` (+15): 반환 종류 5개, 파기 종류 7개.
- `src/infrastructure/governance/return_artifact.py` (+225 -11): `ReturnSource`에 `scope_sql`·`identity` 추가, 질의를 이름 있는 인자로 전환, 새 원천 20개, 반환 제외 범위를 `limitations`에 추가.
- `src/infrastructure/governance/store.py` (+93 -6): `_MANIFEST_QUERIES` 5개 추가, 건수 질의 인자 규칙 일반화, 사람 행위자 바인딩 호출 4곳, 파기 계획의 대상 열거, 실행기·대사 분기.
- `web/lib/data-return.ts` (+5, CRLF 유지): 반환 범위 라벨 5개. 기존 센서 `test_return_kind_labels_match_only_verified_return_adapters`가 라벨과 `RETURN_SOURCES`의 일치를 요구합니다.
- `web/lib/data-return.test.ts` (+7), `test/unit/domain/test_governance.py` (+21).
- `test/integration/test_governance_return_artifact_pg.py` (+243), `test/integration/test_governance_purge_effects_pg.py` (+323).

사용하지 않은 것: migration 0212, `src/domain/interfaces/ports/__init__.py`, `src/infrastructure/composition/*`, `web/lib/api/generated.ts`, PLAN70 매니저 화면·에이전트 파일.

## RED 증거

기준선(변경 전): `pytest test/integration/test_governance_return_artifact_pg.py test/integration/test_governance_purge_effects_pg.py` 31 passed, EXIT=0.

RED 1 (반환, 종류 없음): `pytest test/integration/test_governance_return_artifact_pg.py -k manager -x` → 1 failed. `src.domain.errors.InvalidValue: unsupported governance resource kind: agent_workspace`. 시더는 이 시점에 이미 native 경로로 행을 만들었습니다(setup 9.26초).

RED 2 (반환, 조용한 빈 파일): 종류를 추가한 뒤 `pytest ... -k "native or manager"` → 1 failed, 1 passed. `assert 0 == 1`, 항목 `('manager_intents', 'agent_accepted_intent_snapshots')`. DB에는 수락된 작업 스냅샷이 1건인데 반환 파일에는 0건이었습니다. 원인은 해당 표의 RLS가 사람 행위자 바인딩을 요구하는데 거버넌스 연결에는 없었기 때문입니다. 오류 없이 빈 결과가 나오므로 데이터 대조 시험이 없었다면 놓쳤을 결함입니다. `bind_manager_reader_for`를 연결한 뒤 통과했습니다.

RED 3 (파기, 복원 차단 없음): 마이그레이션 0211 추가 전 `pytest test/integration/test_governance_purge_effects_pg.py -k "manager or native or lease or tenant_scope_purge_covers or private_conversation or restored"` → 5 failed, 3 passed.
- `Failed: DID NOT RAISE RestrictViolation`: 파기한 대화의 같은 식별자를 다시 삽입해도 거절되지 않았습니다(진짜 RED).
- `psycopg.errors.UndefinedObject: trigger "purged_resource_restore_fence" for table "agent_conversations" does not exist`: 데이터 복원 시뮬레이션이 시작되지 못했습니다(진짜 RED).
- `UndefinedFunction: operator does not exist: uuid = text` 2건: 제 열거 SQL이 같은 인자를 uuid와 text 문맥에 모두 써서 생긴 구현 결함이었습니다. 인자를 `store`와 `store_text`로 나눠 고쳤습니다.
- `{'pending'} == {'held'}` 1건: 시험의 가정이 틀렸습니다. 사례 시험의 대화는 처리 임대가 살아 있어서 의도대로 `pending`이었습니다. 시험에서 처리를 '접근 권한 회수로 종료'(DB가 허용하는 실제 종료 경로)시킨 뒤 보류를 확인하도록 고쳤습니다.

변조 확인(시험이 실제로 잡는지): 0211의 SELECT 제한 정책을 항상 참으로 바꾸자 `-k stays_hidden` 시험 2개가 `assert (1,) is None`으로 실패했습니다. 원복 후 통과했습니다.

## GREEN 증거

새·확장 시험(모두 PG 필요):
- 반환 4개: 대화·기억·작업 문서가 이 매장 것만 담기고 건수·해시가 승인 목록과 같음, 다른 매장 A2·여러 매장 대화·다른 직원의 비공개 대화·다른 고객사 행 0건, native 사례·질문·제안·수락 스냅샷이 DB 정답 건수와 같음, 운영 산출물, 다른 관리자가 준비하면 `approved return selection` 409(fail closed).
- 파기 7개: 파생 기록 없는 비공개 대화(요청자 것과 다른 직원 것)를 모두 삭제하고 다른 매장·여러 매장·다른 고객사 대화는 유지, 묘비 2건과 effect 기록, 같은 식별자 재삽입 거절, 복원 데이터는 app 역할에 보이지 않다가 대사 후 다시 삭제, 테넌트 범위는 여러 매장 대화까지 포함하고 다른 고객사는 제외, 기억·수신 영수증·승인 대기 제안·작업 문서 삭제와 재삽입 거절, 사례 메모는 삭제하되 도구 영수증(감사 원장)은 유지, 사례·수락 작업·처리된 대화는 보류되어 DB에 그대로 남음, 처리 임대가 살아 있으면 삭제하지 않음.
- 센서 10개(harness 7, PG 3): 67개 표 전수 분류(양방향), 분류와 `RETURN_SOURCES` 일치, 종류가 도메인 허용 목록에 있음, 삭제 대상 표에 DELETE 트리거 없음(DB 카탈로그), 모든 파기 종류가 실제 스키마에서 열거됨.
- 도메인 1개, 웹 1개.

실행한 명령과 결과:
1. `pytest test/integration/test_governance_return_artifact_pg.py -k "native or manager" --tb=short` → 3 passed (변경 직후), 최종 26개 전체는 아래 5번에 포함.
2. `pytest test/integration/test_governance_purge_effects_pg.py -k "manager or native or lease or tenant_scope_purge_covers or private_conversation or restored"` → 8 passed, EXIT=0.
3. `pytest test/harness/test_governance_manager_scope.py test/integration/test_governance_manager_scope_pg.py` → 10 passed, EXIT=0.
4. 거버넌스 관련 전체(위 파일 + `test_governance_lifecycle_pg.py`, `test_manager_private_retention_pg.py`, `test_okf_purge_worker_pg.py`, `test_operation_evidence_retention_pg.py`, `test_purge_admission_pg.py`, `test_purge_parent_scope_pg.py`, `test/security/test_checkpoint_retention_pg.py`, `test/security/test_manager_checkpoint_retention_pg.py`, 단위 `test_governance_api.py`, `test_governance.py`, `test_native_manager_review_source_retention.py`, `test_purge_receipt_verification.py`, `test_checkpoint_retention*.py`, `test_governance_composition.py`, `test_manager_private_retention.py`) → 141 passed, EXIT=0 (228.71초).
5. 같은 목록에 `test_clean_arch_boundaries.py`, `test_domain_import_order.py`, `test_contract_enum_label_parity.py`, `test_connection_factory_contract.py`, `test_db_isolation_covers_every_table.py`를 더한 최종 실행 → 190 passed, 1 failed (아래 '미완료·위험' 참조), 239.61초.
6. `pytest test/harness` 전체 → 830 passed, 2 skipped, 1 failed (같은 1건), 402.54초.
7. 웹: `pnpm exec vitest run components/DataReturnWorkspace.test.tsx "app/api/data-return" lib/data-return.test.ts` → 3 files, 7 tests passed. `pnpm run typecheck` 통과(출력 오류 없음).
8. `ruff check`·`ruff format --check` 변경 파일 10개 통과, `mypy` 변경 소스 4개 "no issues found".

## 미완료·위험

미완료(이번 B1 범위 밖, 후속 후보)
- 파생 기록이 있는 대화, 수락된 작업·책임·목표, 사례 본체는 삭제하지 않고 보류합니다. 실제로 지우려면 DB에 거버넌스 승인에 근거한 삭제 경로(변경 불가 트리거 약 35개가 공유하는 `reject_manager_event_mutation` 등을 승인된 파기 요청에 한해 허용)와 판단 원장 처리 방침이 필요합니다. 외래 키 때문에 대화 하나를 지우려면 개정본, 개정본을 참조하는 판단 원장까지 건드려야 합니다(F061 B2 후보).
- 만료된 대화(`expires_at` 경과)는 RLS로 숨겨질 뿐 물리 삭제 경로가 없습니다. 코드에서 `DELETE FROM agent_conversation*`을 찾지 못했습니다. 이번 파기에서는 서비스 연결이 만료 행도 열거하므로 파기 요청 때는 지워지지만, 주기 삭제는 없습니다.
- 파기 계획·대사 화면과 BFF는 여전히 없습니다(F061 B3).
- Playwright 시험은 실행하지 않았습니다. 새 spec도 쓰지 않았습니다(반환 범위 체크박스 5개가 늘었을 뿐 흐름은 같습니다).

위험
- `test/harness/test_connection_factory_contract.py::test_factory_results_are_only_used_as_context_managers` 1건이 실패합니다. 지적 위치는 `infrastructure/evaluation/manager_admission_scenario.py:76`이고 이 파일은 후보 트리의 미추적 파일입니다. 제 변경 파일이 아니며 이번 작업 전후와 무관합니다.
- 반환 파일의 한도(10000행, 16MB)에 대화·기억이 더해져 더 쉽게 닿습니다. 초과하면 요청이 거절되고 범위를 좁혀야 합니다.
- 요청자와 준비자가 다른 관리자이면 비공개 선택이 달라 `approved return selection` 409로 실패합니다. 안전한 방향의 실패이지만, 운영 절차에서 요청한 사람이 준비·다운로드까지 해야 합니다.
- 0211의 SELECT 제한 정책은 `agent_store`, 대화 표 6개, 메모·산출물, `pending_writes`의 app 역할 읽기에 행마다 거버넌스 표 조회를 더합니다. `governance_purge_items_resource_idx`로 색인 조회이지만 실측하지 않았습니다. `agent_store`는 첫 이름공간이 해당 값이 아니면 조회를 건너뛰도록 짰습니다.
- `agent_store` 쓰기마다 트리거가 실행됩니다(이름공간 판정은 배열 분해 한 번).
- 승인 후 새로 생긴 행은 승인 목록에 없으므로 지워지지 않습니다. 기존 종류와 같은 규칙입니다.
- 다른 사용자 권한으로 만든 수락 스냅샷 등은 `accepted_by = 요청자`일 때만 요청자에게 보입니다. 반환 결과는 요청자 기준입니다.
- 테넌트 범위 파기에서는 여러 매장 대화도 삭제 대상입니다. 매장 범위에서는 열거하지 않습니다.

## 통합 시 주의

변경 파일 목록은 '변경 파일' 절과 같습니다.

공용 파일 변경(줄 기준, 모두 최소 변경)
- `src/domain/services/governance.py`: 두 frozenset에 항목 추가(+15). 다른 흐름이 이 두 집합을 건드리면 병합 충돌이 납니다.
- `src/infrastructure/governance/store.py`: import 블록(+7), `_MANIFEST_QUERIES` 항목 5개, `request_store_offboarding`의 인자 규칙 3줄과 바인딩 1줄, `_transition_offboarding`·`prepare_return_artifact`·`download_return_artifact`의 바인딩 호출, `plan_purge` 루프 앞 열거와 분기, `_enumerate_manager_refs` 메서드, `_execute_item`의 분기 2줄, `reconcile_purge`의 분기 2줄. 거버넌스를 건드리는 다른 흐름(F058~F059의 거버넌스 연동, F063 보고서 내보내기 등)이 있으면 같은 함수를 수정했는지 확인해야 합니다.
- `src/infrastructure/governance/return_artifact.py`: `capture_resource`와 `selection_digest`를 일반화했습니다. 기존 18종의 선택 해시는 변하지 않습니다(첫 열 하나가 식별자인 경우 같은 문자열). 기존 시험 31개가 통과했습니다.
- `web/lib/data-return.ts`: 라벨 5개(+5, CRLF). F060 화면을 고치는 흐름이 있으면 같은 객체를 수정했는지 확인해야 합니다. 라벨은 `RETURN_SOURCES` 키와 일치해야 합니다.
- 건드리지 않은 공용 파일: `ports/__init__.py`, `composition/*.py`, `generated.ts`. 신규 포트도 없습니다.

migration: 0211만 사용했습니다. 0212는 쓰지 않았습니다. 0211은 표 구조와 기존 정책을 바꾸지 않고 트리거와 제한 정책만 추가합니다. 적용 순서는 0117, 0120(governance 표) 뒤여야 하며 번호상 문제 없습니다. `app.reject_purged_manager_restore()`는 `SECURITY DEFINER`입니다.

센서 영향: 새 `agent_*`·`manager_*` 표를 추가하는 다른 흐름은 `MANAGER_TABLE_DISPOSITION`에 분류를 추가해야 `test_governance_manager_scope.py`가 통과합니다. 이 점은 병합 시 다른 흐름의 마이그레이션이 매니저 표를 만들면 반드시 부딪히는 의도된 장치입니다. 병합 후 `pytest test/harness/test_governance_manager_scope.py`를 먼저 실행하면 분류 누락을 바로 알 수 있습니다.

W에서 실행할 확인: Playwright 시험은 실행하지 않았습니다. `pnpm run api:check`는 API 응답 형태가 바뀌지 않아 실행하지 않았습니다(반환 종류는 문자열 목록이라 OpenAPI 스키마가 같습니다).

## 사용자 결정 필요

각 항목은 현재 보수적으로 처리했습니다(반환에는 포함, 파기는 기존 규칙과 같은 방식).

1. 다른 직원의 비공개 대화·메모·산출물 반환: 현재는 요청한 관리자 본인이 읽을 수 있는 것만 반환합니다. 선택지는 직원별 개별 반환, 테넌트 소유자에게 전체 반환, 반환 제외입니다. 파기는 이미 전체를 대상으로 합니다.
2. 여러 매장에 걸친 대화: 한 매장 반환·파기에서는 제외하고, 테넌트 파기에서만 삭제합니다. 한 매장 이탈 때 이 대화를 어떻게 나눌지 결정이 필요합니다.
3. 판단 원장, 사례 본체, 수락된 작업·책임·목표, 처리된 대화의 삭제 또는 비식별화와 보존 기간: 현재 `held`(retention_review)입니다. 법적 보존 의무와 정보주체 삭제 요구의 우선순위는 사람의 결정입니다. 비식별화를 선택하면 변경 불가 트리거와 해시 검증 제약(대화 본문은 `content_sha256 = sha256(body)` 제약이 있음)을 바꾸는 migration이 필요합니다.
4. 감사 원장(`manager_case_events`, 도구 영수증, `audit_log` 등)은 파기 대상에서 제외했습니다. 보존 기간을 정해야 합니다.
5. 사람 확인 증거(`agent_manager_human_attestations`): 반환에는 포함하고 파기는 만료 삭제 함수에 맡겼습니다. 즉시 삭제 허용 여부가 결정 사항입니다.
6. 사용자 단위 선호 기억(`agent_soft_memories`): 매장에 귀속되지 않아 제외했습니다. 테넌트 파기와 개인 삭제 요구 범위를 정해야 합니다.
7. 결원 연락 원장(`manager_vacancy_contact_*`): 승인·발송 경계가 소유하므로 제외했습니다.
8. 음성 자료: 표가 없어 대상이 없습니다. F012 구현 때 분류가 필요하며 센서가 강제합니다.
9. `agent_store`의 다른 이름공간(예: `shared`)은 매장 귀속이 아니라 제외했습니다.
