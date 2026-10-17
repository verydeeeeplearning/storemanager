# Phase 8 DB 의존 관계 사전검토

**상태: Phase 6 구현을 읽은 사전검토입니다. Phase 7 품질 게이트 뒤에 최종 제거 명세를 확정합니다.**

2026-10-09에 `codex/plan70-phase6` 작업 트리의 HEAD `e036b9b1`과 커밋하지 않은 Phase 6 구현을 대조했습니다. 0189까지의 SQL 파일을 읽었으며, 실제 DB 변경과 DROP 시험은 이 검토에서 수행하지 않았습니다. 적용한 migration은 고치지 않고 새 migration으로 정리합니다.

기준은 [PLAN_70 Phase 8](../../../plans/PLAN_70_autonomous_manager_agent.md), [설계 4.8절](../../../design/autonomous-manager-agent-design-20261007.md), [원 조사 r5 4.2·5.3절](../evidence/r5-pipeline-map.md)입니다. 새 Phase 6도 옛 claim 표와 일부 보조 모듈을 사용하므로, 과거 목록만으로 삭제하면 예약 실행이 깨집니다.

## 제거 대상과 남길 기록

| 묶음 | 과거 목록의 테이블 | 제거 전에 바꿀 연결 |
|---|---|---|
| 메시지 단계 | `agent_manager_message_run_requests`, `agent_manager_message_item_results`, `agent_message_interpretations` | 옛 해석·게시·항목 결과 소비를 닫습니다. 새 메시지 입력과 `agent_manager_wakeups`·`agent_manager_message_publications`는 남깁니다. 메시지 처리 상태의 새 run 투영도 남깁니다. |
| 계획·게시 | `agent_manager_plan_results`, `agent_intent_publications`, `agent_intent_publication_items` | 옛 초안 claim·게시 제약 트리거를 제거합니다. 새 producer run·tool call과 묶인 제안, 초안, revision, 접수 영수증은 남깁니다. |
| 교정 계열 | `agent_intent_families`, `agent_intent_correction_reservations`, `agent_intent_family_candidates`, `agent_intent_family_adoptions`, `agent_accepted_intent_family_provenance` | 초안·접수 snapshot·기각·책임 snapshot에 연결된 family 트리거도 함께 제거합니다. 공유 접수 모델과 native 목표 묶음은 남깁니다. |
| 결정 | `agent_action_decisions`, `agent_action_heads`, `agent_decision_selections`, `manager_decision_signing_keys` | 남기는 접수 링크 두 표의 결정 FK와 옛 bundle 함수·결정 writer 소비를 정리합니다. 검토 hash, 원래 접수자, producer run, 현재 권한 검사는 새 경로에서 유지합니다. |
| 깨우기·재관찰 | `agent_wakeup_claims`, `agent_manager_recheck_results`, `agent_manager_reassessment_results` | Phase 6의 예약 claim과 원자적 run 연결을 새 계약으로 옮깁니다. 약속 원장, 원천 영수증, Case별 도구 영수증과 결과는 남깁니다. |
| 옛 회차 | `agent_responsibility_rounds` | Phase 7의 실제 회차·중지 계약이 대신해야 합니다. 반복 약속 binding·Case 회차 트리거와 heartbeat 함수의 옛 참조를 정리합니다. |

위 여섯 묶음은 원 조사에서 제거 대상으로 분류한 **19개 표**입니다. 별도 판단 대상 네 표는 `agent_manager_work_evidence`, `manager_reassign_heads`, `manager_reassign_requests`, `manager_reassign_audit`입니다. 업무 근거는 새 초안·결과에 고정한 원천으로 대체되는지 확인합니다. 재배정 장치의 제거는 PLAN_70 0.3절 결정 4에 따릅니다. `assign`·`takeover`의 현재 권한, Case 버전 확인과 사건 기록은 유지하며, 옛 요청 head·HOLD 구현을 남겨야 한다는 뜻은 아닙니다.

`agent_accepted_intent_snapshots`, `agent_accepted_intent_links`, `agent_intent_commands`, `agent_responsibilities`, 책임 접수 snapshot·링크는 살아 있는 접수·반복 책임 기록입니다. `agent_message_processing`의 lease·generation·attempt 처리는 표 전체 삭제와 분리하여 새 입력·상태 조회 호출을 확인합니다. 옛 soft memory 표는 `agent_store` 선택만으로 삭제하지 않습니다.

## 새 Phase 6에서 확인한 제거 대상 연결

| 현재 위치 | 실제 참조 | Phase 8에서 필요한 변경 |
|---|---|---|
| `0187`의 `app.require_operational_manager_wakeup()`와 `app.require_operational_wake_bundle()` | 예약 입력의 `agent_wakeup_claims` 행과 run 연결을 검사합니다. | native 예약 입력의 claim·완료·lease 증거로 교체합니다. 입력과 run이 같은 트랜잭션에서 연결되는 보장을 없애지 않습니다. |
| `manager_agent_case_wakeups.py:122`, `manager_agent_due_attention.py:60` | 같은 claim 표를 직접 읽습니다. | 저장소 SQL과 소비 use case를 새 계약으로 함께 옮깁니다. SQL 함수만 바꿔도 해결되지 않습니다. |
| `composition/manager_agent.py:103`·`:104`와 native 저장소들의 import | `PostgresSourceReceiptInbox`, `PostgresManagerWakeupClaims`, 원천 영수증 helper, `tenant_transaction`을 옛 단계 모듈에서 가져옵니다. | 유지할 공통 inbox·claim·트랜잭션 helper와 제거할 단계 target·consumer를 나눕니다. 파일명으로 통째로 지우지 않습니다. |
| `0186`의 `app.require_wakeup_commitment_binding()` | native followup 분기 뒤에 옛 책임 회차 표와 결정 writer 분기가 남습니다. | Phase 7의 책임 약속 분기를 남기고 옛 회차·결정 writer 분기를 정리합니다. 각 목적의 대상·현재 상태·시간 범위 검사를 유지합니다. |
| `autonomous_manager_intents.py:74`, `manager_agent_followups.py:57` | `manager_work_evidence.MANAGER_RESULT_FACTS`를 가져옵니다. 이 모듈은 옛 해석 저장소도 import합니다. | 공통 결과 사실 목록을 별도 정본으로 옮기고 모든 현재 소비를 갱신한 뒤 옛 근거 저장소를 제거합니다. |
| `manager_worker_heartbeat.py:42`가 부르는 `app.record_manager_worker_heartbeat()` | 최신 정의는 `0172`이며 옛 wakeup claim을 읽습니다. | 계속 사용하는 heartbeat·liveness 계약에 맞게 함수를 새로 정의합니다. 새 경로의 가동 상태 조회를 보존합니다. |

## 보존하는 표에 걸린 제약과 트리거

`agent_accepted_intent_links`의 `(tenant_id, decision_id)` FK는 `0140:276`에서, `agent_accepted_responsibility_links`의 같은 FK는 `0170:47`에서 `agent_action_decisions`를 참조합니다. 결정 표를 지우기 전에 두 FK와 관련 producer 계약을 명시적으로 정리합니다. 새 native 접수의 nullable 결정 ID와 producer run 결속은 `0183`에서 이미 나뉘었으며, 원래 검토 내용과 접수 결과 복원은 유지해야 합니다.

보존하는 표에 남는 옛 트리거도 제거 순서에 포함합니다.

| 표 | 옛 트리거 또는 함수 | 처리 기준 |
|---|---|---|
| `agent_intent_drafts` | `initial_intent_claim`, `atomic_intent_publication`, `atomic_intent_family_candidate` | 옛 producer 분기만 제거합니다. `autonomous_intent_source`와 native proposal bundle은 남깁니다. |
| `agent_intent_revisions` | `intent_revision_binding` → `require_intent_revision_binding` | `0184`는 옛·native producer를 분리합니다. 옛 분기 제거 뒤 `autonomous_intent_revision_binding`을 유지합니다. |
| `agent_intent_commands`, `agent_accepted_intent_snapshots`, `agent_accepted_intent_links` | `accepted_*_bundle` → `require_accepted_intent_bundle` | `0183`의 옛 producer 분기를 제거하고 `autonomous_accepted_*`의 실제 원자 접수 검사를 유지합니다. |
| 접수 snapshot·기각·책임 snapshot | `accepted_intent_family_current`, `dismissed_intent_family_current`, `accepted_intent_family_terminal`, `dismissed_intent_family_terminal`, `accepted_responsibility_family_current` | family 표보다 먼저 정리합니다. native 접수·기각·책임의 새 보장을 함께 검사합니다. |
| 책임 snapshot·링크 | `accepted_responsibility_snapshot_bundle`, `accepted_responsibility_link_bundle` | Phase 7의 native 책임 접수 bundle과 대조하여 옛 결정 기반 검사를 정리합니다. |
| `manager_cases` | `responsibility_round_case` → `require_manager_responsibility_round_case` | 옛 회차 표보다 먼저 정리하고 새 회차의 Case·run·부모 책임 결속을 보존합니다. |
| `agent_wakeup_commitments` | `wakeup_commitment_binding` | 앞 절의 native 목적별 binding으로 교체합니다. |
| `agent_manager_wakeups` | `operational_manager_wakeup_binding`, `operational_wake_atomic_bundle` | 옛 claim 표만 새 증거로 바꿉니다. 트리거 전체 제거로 원자 연결 검사를 없애지 않습니다. |

## 공용 Case와 발송 경로

공용 Case의 네 트리거를 같은 방식으로 지우지 않습니다.

- `manager_case_reassign_hold`와 `manager_case_assignment_hold`는 재배정 HOLD 함수가 없어진 뒤 남아서는 안 됩니다. `PostgresManagerService` 생성자와 assign의 `prepare_assignment`·`finish_assignment` 호출도 함께 정리합니다. 기존 pending head가 있는 업무의 중지·인수·재할당 결과를 검증합니다.
- `manager_case_cancels_monitoring_wakeup`는 `0186`에서 `case_agent_followup`까지 취소하며 담당 변경도 검사합니다. PLAN_70 8.1의 예외에 따라 이 장치를 유지하거나, 같은 보장을 새 트리거로 바꾼 뒤 active 약속이 0개인지를 확인합니다.
- `manager_case_recheck_matches_ledger`는 native followup의 `next_check_at`과 약속 원장을 맞추는 현재 장치입니다. 옛 recheck 목적 정리와 native 원장 일치 보존을 함께 판단합니다.
- `app.restrict_manager_case_update()`는 `0186`의 새 도구 영수증 검사와 공용 Case 상태 전이를 포함합니다. `0051`의 옛 본문으로 되돌리지 않습니다. 근무·마진·지원사업 갱신을 모두 시험합니다.

공용 `PostgresRunQueue.claim_due()`는 `manager_vacancy_contact_runtime_links`, `manager_vacancy_contact_preparations`, `manager_cases`를 직접 조인합니다(`run_queue.py:167`부터). 이 연락 표는 19개 제거 목록에 없으며 F03 제품 연락과 승인·outbox에서도 사용합니다. Phase 7의 새 연락 결속과 야간 보류를 적용한 claim·실제 발송 경계를 유지합니다. `approval_reader`, `product_approvals`, `aggregate_dispatch`, `contact_prepared`, `schedules`의 공용 연락 import도 최종 대조 대상입니다.

## 최종 명세를 확정할 때

정적 SQL 검색으로 직접 표 참조와 함수 호출, CREATE/DROP TRIGGER 순서, CREATE TABLE의 FK를 찾았습니다. 이 검색은 discovery 자료입니다. 동적 SQL·DO 블록·ALTER TABLE FK·함수 overload·실제 `pg_depend`를 모두 해석한 DB 목록은 아닙니다. 상세 추출은 작업용 `tmp/plan70-p8-static-db-links-20261009.json`에 남겼습니다.

Phase 7 뒤에는 같은 후보를 현재 소스와 대조하고 전용 로컬 DB에서 실제 함수·트리거·FK 의존을 조회합니다. DROP 순서는 **공용 및 보존 표의 옛 트리거 정리 → 대체할 함수 정의와 옛 함수 제거 → FK 정리 → 자식에서 부모 순서의 표 제거**로 확정합니다. `CASCADE`로 보존 대상까지 제거하는 방식으로 숨은 의존을 해결하지 않습니다.

최종 검증에는 다른 capability의 run claim, 근무·마진·지원사업 Case 갱신, 원천 영수증 저장, native 접수·책임 회차, 중지 뒤 약속 취소, 직원 연락 승인·발송을 포함합니다. 웹·OpenAPI·전체 품질 게이트와 매니저 Playwright 전체의 실제 실행 기록은 최종 완료 때 연결합니다. 운영 DB 적용과 데이터 처리는 이 로컬 검토 범위에 포함하지 않습니다.
