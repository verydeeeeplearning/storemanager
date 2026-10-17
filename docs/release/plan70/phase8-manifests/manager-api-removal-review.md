# Phase 8 매니저 API 제거 사전검토

**상태: 사전검토입니다. 최종 삭제 후보는 Phase 7 gate 후 재확인합니다.**

2026-10-09에 `codex/plan70-phase6` 워크트리의 HEAD `e036b9b1`과 그 위의 미커밋 구현을 읽었습니다. Phase 6의 새 경로는 구현·검증 중이며, 이 자료는 Phase 7 구현·gate 전에 작성한 사전검토입니다. 아래 표는 삭제 승인을 받은 목록이나 새 경로의 완료 선언이 아닙니다. 사용자 승인 요청은 실제 변경·보존 범위를 확정한 뒤 coordinator가 진행합니다.

대상은 [dead-code-inventory §5·§6](../dead-code-inventory-20261007.md)의 등급 4와 등급 5에 중복 등재된 매니저 API **10개 메서드·경로 쌍**입니다. `/v1/manager/*` 전체를 제거하는 검토가 아닙니다. [PLAN_70 8.4·8.5](../../../plans/PLAN_70_autonomous_manager_agent.md)는 옛 단계 경로를 닫고 관련 API·BFF·생성 계약을 함께 정리하도록 합니다.

## 현재 호출과 잠정 제거 범위

표의 위치는 현재 워크트리 기준입니다. 검색은 `src`, 제품 `web/components`·`web/app`·`web/lib`, BFF, `e2e`, 관련 시험으로 나누어 했습니다. 생성된 OpenAPI 경로 문자열과 시험 호출은 제품 화면의 호출로 세지 않았습니다. 저장소 밖의 API 호출자는 이 조사로 확인할 수 없습니다.

| 번호 | API와 실제 handler | 현재 BFF·제품 화면 소비 | 잠정 제거 범위와 보존할 것 | 새 경로의 대체 범위·최종 확인 조건 |
|---|---|---|---|---|
| 1 | `POST /v1/manager/cases/{case_id}/reassign-requests` — `manager.py:2288`, service `record_reassignment:861` | 해당 BFF와 제품 호출을 찾지 못했습니다. `test_manager_instruction_conflicts_api.py`가 호출합니다. | route·handler·API 전용 `CaseReassignRequestDTO:149`와 `RecordManagerReassignment` use case를 제거 후보로 둡니다. 아래 GET과 함께 API 투영 helper를 정리할 수 있습니다. **Case assign·takeover와 그 충돌 guard는 남깁니다.** | 여러 사람의 재할당 요청을 쌓는 기능은 새 대화나 즉시 assign으로 동등하게 대체되지 않았습니다. 이 요청 API를 닫는 범위를 명시하고, 실제 assign 경로와 보류 중 요청의 처리 방침을 재확인해야 합니다. |
| 2 | `GET /v1/manager/cases/{case_id}/reassign-requests` — `manager.py:2297`, service `reassignment_head:878` | 해당 BFF와 제품 호출을 찾지 못했습니다. 위 요청 계열의 API 시험 대상입니다. | route·handler·service 조회 wrapper·`_reassignment_projection:887`을 위 POST와 묶어 제거 후보로 둡니다. 요청 head를 읽는 DB 내부 guard까지 지우지는 않습니다. | 새 활동 화면은 사건·상태를 보여 주며 재할당 요청들의 conflict head를 반환하지 않습니다. 후속 guard와 보존된 요청 메타데이터가 필요 없는지 Phase 7 뒤에 다시 확인합니다. |
| 3 | `GET /v1/manager/intents/{intent_id}` — `manager_intents.py:493` | 단건 BFF는 없습니다. 대화 UI는 `GET /api/manager/intents?message_id=...`로 목록을 읽습니다(`ManagerConversationSurface.tsx:332`). 단건 API는 unit·PG에서 사용합니다. | **단건 route와 handler만** 제거 후보입니다. `IntentDraftDTO`, `_draft`, `IntentReviewItemDTO`, 목록 응답과 원래 접수 결과 복원은 남깁니다. `get` 서비스·저장소 메서드는 가족 경로와 새 내부 소비를 별도로 확인한 뒤 판단합니다. | 새 경로도 같은 목록 API를 사용하며 원래 목표·완료 조건과 접수 결과를 반환합니다. Phase 7 목표·책임 화면이 단건 조회를 새로 쓰지 않는지 재검색합니다. |
| 4 | `GET /v1/manager/intents/{intent_id}/family` — `manager_intents.py:503` | BFF·제품 호출을 찾지 못했습니다. `test_manager_intent_families_api.py`에서 호출합니다. | route·handler와 가족 검토 전용 DTO를 제거 후보로 둡니다. 아래 두 명령과 함께 `configured_families`, `original`, `_family` helper를 정리할 수 있습니다. | 이 family는 **옛 미접수 초안의 교정 계열**입니다. native `goal_id`에 여러 업무를 묶는 목표와 다른 계약입니다. 새 목표 조회를 family 조회의 동등 대체로 표시하지 않습니다. |
| 5 | `POST /v1/manager/intents/{intent_id}/corrections` — `manager_intents.py:519` | BFF·제품 호출을 찾지 못했습니다. 가족 API·PG 시험이 호출합니다. | route·handler, `IntentCorrectionBody`, `IntentCorrectionReceiptDTO`를 제거 후보로 둡니다. `ManagerIntentFamilies.prepare_correction`와 legacy 예약·게시 연결은 옛 단계 consumer를 닫은 뒤 함께 판단합니다. | 옛 계약은 **미접수 TASK 하나의 완전한 교정 입력을 예약**합니다. 대화 UI의 수정 동작은 dismiss 뒤 새 입력을 보내는 흐름이므로 계열 CAS·기존 원본 결속까지 대체했다고 볼 수 없습니다. |
| 6 | `POST /v1/manager/intents/{intent_id}/family/adoptions` — `manager_intents.py:568` | BFF·제품 호출을 찾지 못했습니다. 가족 API·PG 시험이 호출합니다. | route·handler, `IntentFamilyAdoptionBody`, `IntentFamilyAdoptionReceiptDTO`를 제거 후보로 둡니다. 가족 공용 DTO·use case·port·repository의 전체 삭제는 legacy 소비 종료와 함께 판단합니다. | 여기서 adoption은 **교정 후보 초안 선택**이며 응답의 `execution_approved`와 `operationally_accepted`는 모두 false입니다. 업무 접수 confirm, Case takeover, 직원 연락 승인과 바꿔 부르지 않습니다. |
| 7 | `POST /v1/manager/intents/{intent_id}/confirm` — `manager_intents.py:627` | 단건 BFF는 없습니다. 대화 UI와 native E2E는 `/api/manager/intents/confirm` 배치 경로를 사용합니다. 옛 PG에는 단건 호출이 있습니다. | 단건 route와 `confirm_one` wrapper를 제거 후보로 둡니다. **배치 `/intents/confirm`, 접수 use case, `IntentReviewBody`, `IntentBatchItem/Body`, `IntentCommandDTO`, `IntentOutcomeDTO`와 `_command`는 남깁니다.** | 배치 API의 `items` 한 개로 개별 업무 접수를 할 수 있습니다. 목표 묶음은 전 항목을 한 요청으로 보내야 하므로 단건 API를 목표 접수 대체 경로로 남길 이유가 없습니다. 멱등·원래 접수 snapshot 복원·전체 목표 원자 접수 시험은 유지합니다. |
| 8 | `GET /v1/manager/policies/{feature_id}/versions` — `manager.py:2173`, service `policy_versions:1061` | `web/app/api/manager/policies/[featureId]/versions/route.ts`는 남아 있지만 제품 fetch는 없습니다. 실제 `/settings/policy` 화면(`page.tsx:44`)의 `DelegationPolicySurface.tsx:137`은 전체 `/api/manager/policies`를 읽습니다. | 해당 route·조회 wrapper·versions BFF를 제거 후보로 둡니다. **`DelegationPolicyListDTO`, 정책 versions/effective DTO, 전체 GET/POST policies와 activate API·BFF·화면은 남깁니다.** | 전체 정책 조회가 이미 versions와 effective를 제공합니다. 새 기억·프로필 저장소가 정책 버전 DB, 실제 권한 컴파일과 승인 효력을 대체한 것으로 간주하지 않습니다. Phase 7 이후 정책 편집·활성화의 살아 있는 소비를 다시 확인합니다. |
| 9 | `GET /v1/manager/connections` — `manager.py:2211`, service `connections:1688` | `web/app/api/manager/connections/route.ts`와 BFF 시험은 있습니다. 제품 화면 호출은 찾지 못했습니다. | route·handler·전용 service 조회, `ManagerConnectionListDTO`·`ManagerConnectionDTO`, connections BFF를 제거 후보로 둡니다. POS 연결 원천·자격증명·연결 설정·실제 자료 읽기는 남깁니다. | 이 API는 `pos_connections`의 연결 기록만 반환하고 자격증명 해결·외부 수신·효과를 증명하지 않습니다. 활동 화면이나 매장 기억이 이 조회의 동등 대체 API는 아닙니다. Phase 7 연락/자료 조회가 이 BFF를 쓰지 않는지 재확인합니다. |
| 10 | `GET /v1/manager/action-receipts/{receipt_id}` — `manager.py:2223`, service `action_receipt:1726` | `web/app/api/manager/action-receipts/[receiptId]/route.ts`와 BFF 시험은 있습니다. 제품 화면 호출은 찾지 못했습니다. Case 상세는 자체 `execution_receipts` 필드를 표시합니다(`ManagerCaseDetailSurface.tsx:516`). | route·handler·전용 service 조회·`ActionReceiptDTO`·receipt BFF를 제거 후보로 둡니다. **driver_calls, outbox, provider receipts, Case receipt links와 상세 응답의 실행 증거 필드는 남깁니다.** | 현재 API는 driver call 또는 customer-case provider receipt를 조회합니다. native 도구 영수증, 비공개 operational result, 사람 completion confirmation과 다른 기록입니다. 활동·Case 상세는 현재 상태와 연결 증거를 보여 주지만 이 상세 조회 전체를 대체한다고 주장하지 않습니다. |

위 표는 현재 10개 route 모두를 잠정 제거 후보로 둡니다. 공유 구현·DB 객체를 그 10개와 같은 묶음으로 일괄 삭제하는 제안은 아닙니다. 실제 수정 diff와 Phase 7 이후 호출 대조 결과를 붙인 다음에 최종 범위를 확정합니다.

## 단건 confirm과 배치 confirm의 보존 경계

두 route는 같은 `configured().confirm(...)`을 부릅니다. 단건은 URL의 intent ID와 `IntentReviewBody` 한 개를 tuple로 넘기는 wrapper이고, 배치는 `IntentBatchItem`의 ID·draft version·expected version·preview hash·target refs 전부를 넘깁니다. `IntentBatchItem`이 `IntentReviewBody`를 상속하므로 단건 wrapper를 지울 때 이 모델까지 지우면 배치 계약이 깨집니다.

실제 대화 화면은 정확한 항목들을 `intentConfirmationItems`로 묶고 같은 검토 내용의 재전송에 같은 키를 사용합니다(`ManagerConversationSurface.tsx:343~365`). native repository는 목표에 속한 모든 intent ID가 검토 요청에 들어 있는지 확인하고 하나의 transaction에서 접수합니다(`autonomous_manager_intents.py:680`). 이 전체 목표 결속과 저장된 command receipt·accepted snapshot·Case 참조는 보존 대상입니다.

옛 `ManagerIntents`와 새 `AutonomousManagerIntents`가 모두 같은 공개 confirm 계약을 제공합니다. 옛 서비스·결정 기반 저장소는 Phase 8의 전체 단계 경로 제거에서 판단할 수 있지만, 배치 route·공유 domain 접수 엔티티·native 저장소까지 제거하는 범위로 넓히지 않습니다. 단건 조회를 지워도 목록 API의 `IntentDraftDTO`와 private review metadata는 유지합니다.

## 가족·정정·후보 선택과 legacy consumer

가족 API 세 개는 `ManagerIntentFamilies`, `ManagerIntentFamilyRepositoryPort`, `PostgresManagerIntentFamilyRepository`와 `MANAGER_INTENT_FAMILIES_ENABLED`로 조립합니다(`parts.py:1316~1365`). 이 조립은 같은 실제 legacy `PostgresManagerIntentRepository`와 `PostgresManagerIntentAcceptanceRepository`를 요구합니다. 현재 native 조립은 `AutonomousManagerIntents`를 사용하고 가족 서비스를 만들지 않습니다(`composition/manager_agent.py:143~176`).

그러나 가족 저장소 파일은 API에서만 쓰는 파일이 아닙니다. legacy 게시 저장소가 `fence_intent_families`와 후보 게시 helper를 import하고, legacy 접수 저장소도 같은 fence를 부릅니다(`manager_intent_repository.py:58,404`, `manager_intent_acceptance_repository.py:68,660`). 따라서 3개 route를 지운 직후 repository 파일을 통째로 지우면 rollback 경로의 import·게시·접수가 깨질 수 있습니다. 단계 consumer와 이 import를 함께 닫는 Phase 8 묶음에서 제거해야 합니다.

가족의 논리 버전·head preview hash·candidate hash·교정 예약 원천은 native 목표의 `goal_id`·원래 목표·완료 조건·전 항목 접수와 다른 계약입니다. 남길 native 목표 계약을 가족 DTO 제거와 함께 줄이지 않습니다. 관련 DB는 0156의 가족·교정 예약·후보·선택 기록과 함수이며, DROP 순서와 보존된 접수 참조는 별도 DB manifest에서 확인합니다. 이 문서로 DB 삭제를 승인하지 않습니다.

## Case 인수·재할당과 정책·증거의 공유 경계

재할당 요청 POST/GET은 여러 요청과 충돌 head를 기록·조회하는 표면입니다. 기존 `POST /cases/{id}/assign`은 실제 Case 담당을 바꾸고, `POST /cases/{id}/takeover`는 사람이 직접 인수합니다. Case 상세는 허용된 명령을 기존 BFF로 보냅니다(`ManagerCaseDetailSurface.tsx:49~69,363`). 두 살아 있는 명령은 10개 후보에 포함하지 않습니다.

`PostgresManagerInstructionConflictRepository`는 assign의 `prepare_assignment`·`finish_assignment`에도 연결돼 있습니다(`manager.py:1486,1501`). 재할당 요청 표면을 없애더라도 이 저장소·원래 승인 결속·0155의 공용 Case 보류 guard를 통째로 제거할 근거는 되지 않습니다. 기존 pending head가 있는 Case의 assign·stop·takeover가 계속 적법하게 동작하는지 Phase 8 DROP 시험에서 확인해야 합니다.

정책 versions endpoint의 service는 살아 있는 전체 `policies` 조회로 위임하는 wrapper입니다. `DelegationPolicyListDTO`, `DelegationPolicyVersionDTO`, `DelegationPolicyEffectiveDTO`와 정책 repository·권한 컴파일은 전체 조회·쓰기·활성화에서 공유합니다(`manager.py:943,978,1061,1070`; `manager_contracts.py:591~653`). 버전 조회 BFF만 지우는 범위와 정책 기능 전체 제거를 구분합니다.

connections와 action receipts는 현재 전용 DTO만 해당 GET에 사용됩니다. 그러나 underlying POS 연결, 외부 driver/provider 영수증, outbox, Case links는 다른 제품과 runtime의 원천입니다. endpoint가 사용되지 않는다는 이유로 그 원천이나 감사·승인 근거를 지우지 않습니다. native 결과 본문·사람 확인 기록도 이 두 GET의 응답 타입과 섞지 않습니다.

## BFF·시험·생성 계약의 동반 정리 후보

API 삭제를 실제로 승인하고 적용할 때 확인할 범위입니다. 현재는 파일을 변경하거나 시험을 실행하지 않았습니다.

| 영역 | 함께 정리할 후보 | 반드시 남기거나 다시 확인할 부분 |
|---|---|---|
| BFF | `web/app/api/manager/policies/[featureId]/versions/route.ts`, `connections/route.ts`, `action-receipts/[receiptId]/route.ts` | `intents/route.ts`, `intents/confirm/route.ts`, `intents/dismiss/route.ts`, policies 전체 조회·쓰기와 activate, Case 상세·명령 BFF는 남깁니다. 앞의 7개 API에는 현재 전용 BFF를 찾지 못했습니다. |
| 가족 시험 | `test_manager_intent_families_api.py`, `test_manager_intent_families_pg.py`, `test_manager_intent_families.py`, family composition 시험 | legacy consumer 제거와 함께 판단합니다. publication clock PG가 가족 PG fixture를 import하므로, 아직 살아 있는 시험의 fixture를 먼저 확인합니다. native 전체 목표·현재 권한·private hash 검증은 남깁니다. |
| 단건 조회·confirm 시험 | `test_manager_intents_api.py`, `test_manager_intents_api_pg.py`의 해당 단건 부분 | 이 파일들은 목록·배치 접수·dismiss·접수 복원·IDOR도 검사합니다. 파일 전체를 지우지 않습니다. 새 경로의 private review와 grouped goal atomic acceptance·안정된 재전송 키 시험을 남깁니다. |
| 재할당 요청 시험 | `test_manager_instruction_conflicts_api.py`의 두 route 부분 | assign의 실제 충돌 guard·원래 승인·Case CAS·공용 trigger 시험을 남깁니다. 조회 route 삭제가 conflict DB 전체 제거를 의미하지 않습니다. |
| 정책 BFF·backend 시험 | `web/app/api/manager/policies/policy-version-routes.test.ts`, `test_manager_api.py`, `test_delegation_policy_pg.py`의 versions route 부분 | policy-version BFF 시험 파일은 activate도 검사합니다. 전체 정책 편집·활성화·effective 권한 시험은 남깁니다. |
| 연결·영수증 BFF 시험 | `web/app/api/manager/manager-evidence-routes.test.ts`의 두 전용 BFF 검사 | 실제 provider receipt·outbox 감사·Case 실행 근거 시험은 유지합니다. BFF가 모두 사라지면 이 전용 파일의 남은 소비도 다시 확인합니다. |
| 계약·센서 | OpenAPI 재생성, BFF/backend 경로 대조, feature-flag route 대조, 쓰기 봉투·Case 명령 소비 센서와 QA 인벤토리 | 생성 타입은 손으로 부분 삭제하지 않습니다. `feature_flags.py`의 reassign-requests와 connections/action-receipts 분기만 해당 범위에 맞춰 정리하고, 살아 있는 manager 접두사·배치 DTO와 guard를 유지합니다. [목록 §9.2](../dead-code-inventory-20261007.md#92-route-를-지울-때-공통으로-따라오는-작업-dc-b-32)의 실제 현행 센서를 다시 읽습니다. |

## 최종 승인자료에 필요한 재확인

Phase 7 gate가 끝난 뒤 같은 10개를 router·BFF·제품 화면·generated DTO·Python 호출처·시험으로 다시 대조합니다. 특히 새 목표 진척·반복 책임 상세·직원 연락 흐름이 단건 intent·connection·receipt 조회를 소비하기 시작했는지 확인합니다. 새 소비가 생기면 현재 표의 제거 범위를 그대로 적용하지 않습니다.

최종 자료에는 실제 삭제 diff, 함께 사라지는 API 전용 코드, 남는 배치 접수·Case 제어·정책·외부 증거 계약, 공유 DB 객체의 보존/DROP 순서와 기존 pending 상태 처리 결과를 붙입니다. Phase 5~7 새 경로의 기본 선택·PG·매니저 Playwright 및 Phase 8 전체 gate 결과는 실제 실행 기록으로 연결합니다. 그 자료가 준비되기 전에는 승인 질문이나 삭제를 진행하지 않습니다.

이번 작업은 이 문서 한 파일의 작성과 소스·계획서·시험의 읽기만 수행했습니다. source/API/BFF/시험/DDL 변경, PG·브라우저·커밋은 하지 않았습니다.
