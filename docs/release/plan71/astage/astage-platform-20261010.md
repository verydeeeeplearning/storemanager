# PLAN71 A단계 조사: 본사 기준·수행, 계정·연결·자료 (P71-F045 ~ F055)

조사 대상: W `C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저` (읽기 전용 조사). 기본 경로 표기는 W 기준 상대 경로입니다. 실행 여부를 따로 적지 않은 항목은 모두 정적 확인입니다.

## 담당 기능 목록
- P71-F045 · 기준·매뉴얼 작성·검토·버전 배포 (완료)
- P71-F046 · 매장 수행·기준 전환·예외·본사 결과 (완료)
- P71-F047 · 계정·매장 생성·초대·동의·역할 진입 (완료)
- P71-F048 · 명부·역할 변경·이동·퇴사·접근 회수 (완료)
- P71-F049 · 연결 설정·권한·상태·해제·지원 표시 (완료)
- P71-F050 · 파일·직접 입력·API 자료 import와 매핑 (완료)
- P71-F051 · 판매 원천의 서명·품질·정정·재수집·대사 (완료)
- P71-F052 · 업종별 시작 구성·첫 가치·납품 범위 (완료)
- P71-F053 · 문서 업로드·검색·근거 인용·개정 (완료)
- P71-F054 · 의무 문서의 담당·만료·버전 추적 (완료)
- P71-F055 · 고객사 외부 서비스 접근권 정리 (완료)


---

## P71-F045 · 기준·매뉴얼 작성·검토·버전 배포

사용자 결과: 본사 담당자가 화면에서 점검 기준을 처음 작성하거나 개정하고, 적용 범위(매장별 상속·예외)를 미리 확인한 뒤 검토한 내용 그대로 발행하면, 받는 매장과 기준 버전과 도달 상태가 일치합니다. 작업표의 `current_scope`는 existing입니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 본사 초안 body: `src/infrastructure/api/operation_standards.py:48-100`(ManualItemBody, ManualPlanBody). 현재 head와 과거 원천 읽기: `GET /v1/operations/standards/head`(`operation_standards.py:323`), `GET /sources/{template_id}/{version}`(`:339`), 구현 `src/infrastructure/persistence/work_plan_authoring.py:204`(head), `:261`(source). 근거 문서 원천 연결: `POST /v1/operations/standard-revisions/sources`(`src/infrastructure/api/document_revisions.py:116`), 화면 `web/components/DocumentRevisionWorkspace.tsx:157`(linkSource). 시험: `test/integration/test_hq_revision_reads_pg.py`(빈 head, 미래 head, 상속·예외, 서명 불일치 body 거절 등 13개 안팎), `test/integration/test_document_revision_lifecycle_pg.py` | 있음·연결됨 | 라우터는 `src/infrastructure/api/main.py:885-895`에서 조립됩니다. 다만 작성 초안 body에는 근거 문서 입력이 없고, 근거 연결은 발행 뒤 별도 화면에서 합니다. 검토 항목은 `maturity: M0`, `canBlock: False`로 고정되어(`work_plan_authoring.py:417`, 응답 모델 `operation_standards.py:222-225`) 화면에 '기준 근거 확인 전 · 자동 차단 권한 없음'으로 표시됩니다. 작업표의 입력 '근거 문서'가 초안 단계에서 쓰이는지는 계약 확인이 필요합니다(추정: 쓰이지 않음). |
| compute | 범위 preview: `work_plan_authoring.py:334`(_preview), `:85`(_preview_view), 상속·예외 해석 `_CursorRepository`(`:52`). 도메인 `src/domain/entities/work_plan_draft.py:377`(require_current_review). 영향 세션 파악 `capture_session_impacts`(`work_plan_authoring.py:518`, 발행 때 재호출 `:681`). 시험: `test/unit/api/test_operation_standards_api.py`, `test/unit/domain/test_work_plan_author_order.py`, `test_hq_work_plan_authoring_pg.py:193`(미래 발효·수신 대상 밖), `:209`(기존 매장 예외가 검토 화면에 보임) | 있음·연결됨 | 정적 확인입니다. |
| prepare | 초안 `POST /drafts`(`operation_standards.py:352`), `PUT /drafts/{id}`(`:382`, expectedRevision CAS), 검토 `POST /drafts/{id}/reviews`(`:396`, `work_plan_authoring.py:481`)가 불변 review 행(`hq_work_plan_reviews`)과 digest를 저장합니다. 화면 `web/components/OperationStandardsAuthor.tsx`, `OperationStandardsImpact.tsx`, `/ops/standards`(`web/app/ops/standards/page.tsx`), BFF `web/app/api/operation-standards/[[...operation]]/route.ts`. 시험: `test_hq_work_plan_authoring_pg.py:156`(미완성 초안은 저장되지만 검토 거절), `:172`(정확한 재전송은 같은 identity), `web/components/OperationStandardsAuthor.test.tsx`(9개) | 있음·연결됨 | 개정은 `OperationStandardsRevision.tsx`가 head를 복사해 새 초안을 시작합니다(`OperationStandardsRevision.test.tsx` 12개). |
| act | 발행 `POST /drafts/{id}/publish`(`operation_standards.py:415`, `work_plan_authoring.py:633`): 현재 head, review digest, 매장 해석, 세션 영향을 모두 재확인한 뒤 선언을 심고(`PostgresStandardsWriter.plant_in_transaction`) 배포 기록(`_record_distribution` `:588`)과 영수증(`hq_work_plan_publications`)을 한 트랜잭션에 씁니다. 시험: `test_hq_publication_integrity_pg.py`(늦은 자식 append 거절, 부분 대상 롤백), `test_hq_work_plan_authoring_pg.py:246`(바뀐 초안이나 전진한 head에서는 옛 review 발행 거절), `:226`(검토 뒤 매장 해석이 바뀌면 재검토), `:292`(중간 실패 시 전체 롤백), `:347`(첫 버전 동시 발행 승자 1명) | 있음·연결됨 | 외부 채널 발송이 아니라 DB 안의 선언·배포 기록이므로 outbox 대역 문제는 없습니다. |
| verify | 발행 영수증 복구 `GET /drafts/{id}/publication`(`operation_standards.py:372`, `work_plan_authoring.py:289`), 화면의 '발행 기록 확인'. 시험: `test_hq_work_plan_authoring_pg.py:709`(클라이언트 상태를 잃어도 영수증 복구), `:595`(keep 발행이 열린 세션의 pin과 snapshot 보존), `e2e/hq/hq-standard-authoring.spec.ts`(브라우저에서 첫 기준 작성, 발행, 새로고침 복구. 이 조사에서는 실행하지 않음) | 있음·연결됨 | 도달 상태(매장별 수신·확인)는 F046의 수신함이 소유합니다. |
| 화면 | `/ops/standards`, `/ops/standards/rechecks`(`web/app/ops/standards/rechecks/page.tsx`, 개정 재검토), `/ops/distributions`. 시험: `e2e/hq/hq-standard-authoring.spec.ts`, `e2e/hq/hq-revision.spec.ts`(개정, 매장 예외, 미래 head, 과거 복원), `e2e/hq/hq-document-revision.spec.ts` | 있음·연결됨 | 모바일 폭 가로 넘침과 가독성은 첫 작성 e2e가 이미 단언합니다. |

평가 공백
- 첫 작성, 개정, 문서 개정 재검토의 e2e 세 파일(`e2e/hq/*.spec.ts`)은 이 조사에서 실행하지 않았습니다. 현재 커밋에서 통과하는지는 미확인입니다.
- 작업표 실패 시나리오 중 '원천 변경'(근거 문서가 바뀐 뒤 옛 preview 승인)은 문서 개정 쪽(`test_document_revision_lifecycle_pg.py:475`, 정확한 후속 발행이 있어야 replace 수락)에 시험이 있습니다. 그러나 작성 화면에서 '근거 문서가 바뀐 뒤 이전 review로 발행'을 거절하는 시나리오는 찾지 못했습니다(추정: 공백). 검토 이후 head, 매장 해석, 세션 영향이 바뀌는 경우의 거절은 시험이 있습니다.
- '동시 편집'은 서버 CAS(`PUT /drafts`의 expectedRevision)와 화면의 409 처리(`OperationStandardsAuthor.tsx:176`, `OperationStandardsAuthor.test.tsx:108`)가 따로 있습니다. 두 브라우저가 같은 초안을 실제로 고치는 e2e는 찾지 못했습니다.

외부 조건
- 없음. DB와 웹만으로 확인할 수 있습니다(PG와 브라우저 시험은 이 조사에서 실행하지 않았습니다). 알림 채널(Kakao 등) 발송은 이 기능의 범위가 아니며 수신함 기록만 만듭니다.

다음 B단계 후보
1. 작성 화면의 '근거 문서' 연결 공백을 정리합니다. 변경 파일: `web/components/OperationStandardsAuthor.tsx`, `src/infrastructure/api/operation_standards.py`(ManualItemBody). 하위 계약: 053의 원본 version과 `POST /standard-revisions/sources`. 실행 시험: `web/components/OperationStandardsAuthor.test.tsx`, `test/integration/test_hq_work_plan_authoring_pg.py`. 끝나면 확인할 실제 상태: 발행한 버전의 항목이 문서 페이지에 연결되고, 문서 개정 시 재검토 대상으로 표시됩니다. F053과 파일이 겹칠 수 있고, PLAN70 Phase 7·8과는 겹치지 않는 것으로 추정합니다.
2. 'review 이후 근거 원천이 바뀌면 발행 거절' 시험을 추가합니다. 변경 파일: `test/integration/test_hq_work_plan_authoring_pg.py` 또는 새 PG 시험, 필요하면 `work_plan_authoring.py:633` publish의 재확인 목록. 끝나면 확인할 실제 상태: 옛 reviewDigest로 발행하면 409이고 `hq_work_plan_publications`에 행이 생기지 않습니다.
3. 현재 커밋에서 위 e2e 세 파일과 `test_hq_work_plan_authoring_pg.py`를 실제 PG로 한 번 실행해 기준 증거를 남깁니다. 이는 B단계가 아니라 C00 기준선 작업이며, PG 환경이 필요합니다.

---

## P71-F046 · 매장 수행·기준 전환·예외·본사 결과

사용자 결과: 매장 담당자와 직원이 본사가 배포한 기준을 각자 확인하고 수행하며, 진행 중인 점검은 시작할 때의 기준 버전을 유지한 채 본사가 매장별 수신·수행·예외·전환 결과를 확인합니다. `current_scope`는 existing입니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 배포·수신 원천: `src/infrastructure/api/declaration_inbox.py:151`(`GET /v1/operations/distributions`), `:162`(`/distribution-inbox`), `:178`(`/distributions/{id}`), `:195`(acknowledgements). 현재 적용 기준: `GET` effective declaration(`src/infrastructure/api/operation_sessions.py:2404`, 구현 `:1298`). 시험: `test/integration/test_declaration_inbox_pg.py`(16개: 예약 발효, 매장 예외, 페이지, 교차 테넌트 비노출), `test_operation_effective_declaration_pg.py`(10개: 상속·예외, 미래 버전이 현재를 대체하지 않음) | 있음·연결됨 | 배포 기록은 F045 발행이 만듭니다. |
| compute | 세션이 쓸 기준 고정: `operation_sessions.py:1409`(_scheduling_plan)가 declaration_ref와 content digest를 현재 선택과 대조해 옛 pin 예약을 거절합니다(`:1443`). 시험: `test_operation_effective_declaration_pg.py:162`(조회 뒤 기준이 바뀌면 옛 pin 예약 불가), `test_operation_session_declaration_authority_pg.py`, `test_operation_session_declaration_pg.py` | 있음·연결됨 | 구·신 기준 혼합 방지는 pin과 digest 대조로 구현되어 있습니다. |
| prepare | 전환 준비: F045 review의 `inFlightPolicy` keep/switch, `sessionImpacts`, `replacements`, `switchReason`(`operation_standards.py:155-195`, `work_plan_authoring.py:556` _validate_switch). 화면 `OperationStandardsImpact.tsx`(담당자 재지정과 사유 필수). 시험: `test_hq_session_switch_pg.py`(10개: keep 봉인, 두 매장 원자 전환, 검토 이후 변경 거절, 증빙 보존), `test_hq_session_switch_cases_pg.py`(전환 시 예외 케이스 종료, 지연된 예외 투영이 종료 세션을 되살리지 못함), `test_hq_session_switch_guard_pg.py`, `test_hq_replacement_publication_binding_pg.py` | 있음·연결됨 | 무단 switch는 review에 영향 세트 digest가 없으면 거절됩니다(`DraftReview.bound_switch`, `operation_standards.py:180`). |
| act | 직원 수신 확인 `POST` acknowledge(`declaration_inbox.py:223`), 점검 수행 submit_evidence(`operation_sessions.py:2489`), 면제 `:2511`, 재지정 `:2533`, 세션 시작·마감 `:2601`, `:2617`. 시험: `test_declaration_inbox_pg.py:84`(수신 확인은 수행과 분리), `:229`(중복 클릭 수렴), `:212`(해지·이동된 구성원은 확인 불가), `:456`(서버 영수증 위조 불가) | 있음·연결됨 | 수신 확인(reached)과 수행 완료를 별개 기록으로 둡니다. |
| verify | 본사 결과: `/ops/distributions`(수신 현황), `/ops/checklist-status`, `/ops/sessions/[sessionId]`. 시험: `web/app/ops/checklist-status/hq03-page.test.tsx`, `web/app/ops/sessions/[sessionId]/hq03-detail-authority.test.tsx`, `web/components/OperationDistributionInbox.test.tsx`(12개: 부분 확인, 레거시 영수증은 미귀속 표시, 409 뒤 새로 읽기, 해지 시 확인 비활성). e2e: `e2e/hq/hq02-distribution-inbox.spec.ts`, `e2e/hq/hq03-execution.spec.ts`(본사 작성, 두 매장 직원 수신·수행, 관리자 마감), `e2e/hq/hq-revision.spec.ts:243`(진행 중 두 매장 점검 전환 뒤 새 점검 수행) | 있음·연결됨 | e2e는 이 조사에서 실행하지 않았습니다. |
| 화면 | 직원 `/work/standards`, `/work/inspections/[sessionId]`, 관리자 `/notifications/standards`, 본사 `/ops/distributions`. 시험: `web/app/work/hq03-work-entry.test.tsx`, `web/app/work/inspections/[sessionId]/hq03-staff-detail-flow.test.tsx`, `web/app/notifications/standards/page.test.tsx` | 있음·연결됨 | 직원 화면이 `/ops`, `/store` 링크를 노출하지 않는지 시험이 있습니다. |

평가 공백
- 작업표의 '예외 복귀'(수행 중 예외가 생긴 뒤 정상 점검으로 돌아가는 경로)를 직접 단언하는 시험을 찾지 못했습니다. 전환 시 예외 케이스를 종료하는 시험(`test_hq_session_switch_cases_pg.py:127`)은 있으나, 예외 발생 후 같은 pin으로 복귀하는 시나리오는 확인하지 못했습니다(추정: 공백).
- '미도달 완료 처리 방지'는 수신함 시험이 reached와 execution을 분리한다는 것만 보입니다. 수신 확인이 없는 매장이 본사 결과 화면에서 '완료'로 집계되지 않는다는 단언은 `hq03-page.test.tsx`에서 확인하지 못했습니다(추정: 공백).
- 다매장 결과 화면은 `/ops/distributions` overview 모드가 있으나 e2e는 2개 매장 기준입니다.

외부 조건
- 없음. 직원 단말 푸시는 범위 밖(웹 우선 결정)입니다. 사람의 실제 수신·수행 판정은 별도 증거로 보존해야 하며 모델 응답으로 대체하지 않습니다.

다음 B단계 후보
1. 미도달 매장이 '완료'가 아님을 단언하는 시험을 추가하고 필요하면 화면 문구를 보강합니다. 변경 파일: `web/app/ops/checklist-status/page.tsx`, `web/app/ops/checklist-status/hq03-page.test.tsx`, `test/integration/test_declaration_inbox_pg.py`. 실행 시험: 두 시험 파일. 끝나면 확인할 실제 상태: 수신 확인이 없는 매장은 본사 화면에서 미도달로 표시되고 완료 건수에 들어가지 않습니다. F045 발행 기록에 의존하며 PLAN70 Phase 7·8과 겹치지 않는 것으로 추정합니다.
2. 예외 복귀 시나리오(수행 중 예외 뒤 같은 pin으로 복귀)를 PG 시험으로 추가합니다. 변경 파일: `test/integration/test_hq_session_switch_cases_pg.py` 근처의 새 시험, `src/infrastructure/api/operation_sessions.py:1906`(_project_current_exception) 확인. 끝나면 확인할 실제 상태: 예외 케이스 해소 뒤 세션 pin과 digest가 시작 때와 같습니다.

---

## P71-F047 · 계정·매장 생성·초대·동의·역할 진입

사용자 결과: 점주가 로그인한 뒤 작업공간과 매장을 만들고 동의를 거쳐 유효한 역할로 진입하며, 직원은 초대 링크로 수락해 자기 매장 권한만 얻습니다. 미동의, 철회, 구 문안, 만료 초대에서는 해당 수집·사용을 차단하고 허용된 기능은 유지해야 합니다. `current_scope`는 existing입니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 인증 신원: `src/infrastructure/auth/identity_claims.py:135`(read_membership), 사용자 범위 신원 `UserScopeIdentity`. 작업공간 프로비저닝: `src/infrastructure/api/onboarding.py:1555`(PostgresWorkspaceProvisioningService), `POST` provisional workspace(`onboarding.py:1771`). 매장 생성·지도 확인·확정: `onboarding.py:588`(create_store), `:832`(search_map), `:847`(confirm_map), `:858`(commit_store). 초대: `src/infrastructure/api/invitations.py:283`(발급), `:411`(수락), `GET /v1/invitations/preview`(`:772`), `POST /v1/invitations/accept`(`:786`). 동의 문안·이력: `src/infrastructure/api/control_plane.py:879`(`/v1/control/consents/terms`), `:887`(history), `:895`(POST), `:913`(revoke), `src/infrastructure/governance/consent.py:70`(PostgresConsentStore), 별도 거버넌스 표면 `src/infrastructure/api/governance.py:130-191`(consent-terms, consent-events, consent-current). 시험: `test/integration/test_workspace_provisioning_pg.py`(멱등, 디렉터리 실패 시 롤백, owner 멤버십 생성), `test_onboarding_api_pg.py`(결제 없이 commit 거절, 유사 매장 질의, 다른 테넌트 비노출), `test_staff_invitations_pg.py`(초대 권한, 1회 사용, 만료·철회, 미리보기), `test/security/test_invitation_token.py`(토큰 추측 불가, 원문 미저장, 존재 여부 비노출), `test_consent_event_history_pg.py`(불변 이벤트, 승인된 정확한 문안만 허용, 구 문안은 개정 뒤 거절) | 있음·연결됨 | 라우터는 `main.py`에서 조립됩니다(초대 `main.py:863`). 동의 저장소가 둘입니다(control-plane 소비자 표면 `/v1/control/consents`와 governance `consent-events`). 어느 쪽이 제품 정본인지 B단계에서 정해야 합니다(추정: 웹은 `/v1/control/consents`만 호출). |
| compute | 동의 충족 판단: `web/lib/consent-contract.ts`(approvedConsentSatisfied), `web/lib/consent-server.ts`(requiresConsent, 승인된 현재 문안과 ledger 근거 grant만 충족으로 인정, 조회 실패는 미충족). 역할 진입 분기: `web/lib/entry-routing.ts`(entryDestination), `web/app/page.tsx`. 시험: `web/lib/consent-server.test.ts`, `web/lib/consent-contract.test.ts`, `web/components/ConsentTermsForm.test.tsx`, `ConsentSurface.test.tsx`, `test_consent_upgrade_consumers_pg.py:164`(v2 grant 철회 뒤 v1 참조를 소비자가 거절), `:243`(철회된 새 버전 뒤 옛 grant로 새 dossier 불가) | 있음·연결됨 | 정적 확인입니다. |
| prepare | 매장 설정: `/onboarding`, `/onboarding/stores/[storeId]`, `/settings/stores`, 지도 후보는 `onboarding.py:478`(_replace_candidates). 초대 수락 입력 `AcceptInvitationBody`(`invitations.py:195-230`)와 화면 `web/components/InviteAccept.tsx`, `web/app/invite/[token]/page.tsx`. 동의 화면 `/consent-terms`(`web/app/consent-terms/page.tsx`), `/settings/consents` | 있음·연결됨 | 매장 확정(`commit_store`)은 결제 상태를 전제 조건으로 둡니다(`test_onboarding_api_pg.py:142` TestPaymentIsTheGate). 결제 공급자 연결은 F-결제 기능이 소유하며 이 조사 범위 밖입니다. |
| act | 초대 수락은 직원 행(self_consent_ref, is_minor, hire_date)과 멤버십을 한 트랜잭션에 기록하고 디렉터리 실패 시 롤백합니다(`invitations.py:600-640`, `test_staff_invitations_pg.py:658` TestFailureLeavesNothingBehind). 동의 기록 `control_plane.py:895`는 활성 멤버십을 요구합니다. 시험: `test_staff_invitations_pg.py:524`(토큰 1회 사용, 만료, 철회, 수락된 초대 철회 불가), `:696`(다른 테넌트 계정은 탈취 아닌 충돌), `:799`(본인 동의 누락 422, 미성년 플래그), `:856`(만 19세를 KST 달력으로 계산) | 있음·연결됨 | 정적 확인입니다. |
| verify | 진입 확인: 웹 루트 `web/app/page.tsx`가 로그인, 동의 필요 여부, 온보딩 상태 순으로 분기합니다. e2e: `e2e/tests/consent-terms.spec.ts`, `e2e/tests/onboarding-grace.spec.ts`, `e2e/live/tests/05-invitation-completion.spec.ts`(초대 완료). 단위: `test/unit/auth/test_identity_claims.py`, `test/unit/test_workspace_provisioning_composition.py` | 있음·연결됨 | e2e는 이 조사에서 실행하지 않았습니다. 실제 Identity Platform 로그인은 포함되지 않습니다. |
| 화면 | `/login`, `/consent-terms`, `/onboarding`, `/onboarding/intro`, `/onboarding/dday`, `/onboarding/stores/[storeId]`, `/invite/[token]`, `/settings/consents`, `/settings/stores` | 있음·연결됨 | |

결함 후보와 미배선 후보
- 결함(정적 근거): 직원 초대 수락의 동의 증빙이 승인된 문안 이벤트와 연결되지 않습니다. 서버 입력 `self_consent_ref`는 1~200자 문자열이면 통과하고(`src/infrastructure/api/invitations.py:207`), 화면은 `consent:${CONSENT_VERSION}` 상수를 그대로 보냅니다(`web/components/InviteAccept.tsx:66`). 그 상수는 `web/lib/consent-terms.ts:13`의 `draft-2026-08-17`이며, 같은 파일 5행 주석이 '승인 문안의 공급원이 아니다'라고 밝힙니다. 따라서 문안이 바뀌거나 철회되어도 직원 등록의 동의 근거는 달라지지 않습니다. `test_staff_invitations_pg.py:799`는 빈 값만 거절합니다. 계약 `consent_event_history`의 승인된 정확한 문안 요건(`test_consent_event_history_pg.py:157`)과 어긋납니다.
- 미배선 후보(정적 근거): 웹의 동의 필수 게이트는 루트(`web/app/page.tsx`)와 `/consent-terms`에서만 호출됩니다. `grep`으로 확인한 `requiresConsent` 호출처는 두 곳이고 `web/proxy.ts`에는 동의 검사가 없습니다. 따라서 로그인했지만 동의하지 않은 사용자가 `/store` 등을 직접 주소로 열면 이 게이트를 거치지 않을 수 있습니다(추정, 실제 접근 가능 여부는 각 페이지의 서버 권한 확인에 따릅니다). 백엔드 쪽 수집 차단은 소비자별(운영 증빙 `operation_sessions.py:1863-1886`의 active consent 확인, 캠페인, dossier)로만 있고 일반 정책 게이트는 찾지 못했습니다.

평가 공백
- 작업표의 '구 문안' 시나리오 중 직원 초대 수락 쪽은 시험이 없습니다(위 결함 후보). 점주 동의 쪽은 `test_consent_event_history_pg.py:157`이 있습니다.
- '동의 철회 뒤 해당 수집만 차단하고 허용 기능은 유지'를 화면까지 관통해 확인하는 e2e는 찾지 못했습니다. 철회 소비자 시험(`test_consent_upgrade_consumers_pg.py`)은 백엔드 경계까지입니다.
- 매장 생성부터 유효 역할 진입까지 한 흐름을 실제 PG와 브라우저로 잇는 시험은 `e2e/live` 계열에 일부만 있는 것으로 보이며(추정), 이 조사에서는 확인하지 않았습니다.

외부 조건
- 실제 Identity Platform(Google) 로그인과 토큰 갱신은 로컬에서 대역 없이 확인할 수 없습니다. 작업표도 '실인증 별도'로 둡니다. 결제 연결(Toss 등)은 매장 확정 조건이지만 이 기능의 범위가 아니며, 보류 중인 외부 조건을 해제하지 않았습니다. 지도 검색(`search_map`)은 외부 공급자 대역을 쓰는 시험 구성입니다(`test/unit/infrastructure/test_onboarding_mock_adapters.py`).

다음 B단계 후보
1. 직원 초대 수락의 동의 근거를 승인된 문안 이벤트와 연결합니다. 변경 파일: `src/infrastructure/api/invitations.py`(수락 시 `consent_current`로 승인 문안·digest 검증), `web/components/InviteAccept.tsx`(상수 대신 문안 카탈로그 참조), `web/lib/consent-terms.ts`. 하위 계약: 승인된 직원 개인정보 동의 문안 purpose 정의(전체 완료 전 연결). 실행 시험: `test/integration/test_staff_invitations_pg.py`(구 문안·미승인 문안 거절 케이스 추가), `test/security/test_staff_consent.py`, `web/components/InviteAccept` 단위. 끝나면 확인할 실제 상태: 문안 버전이 바뀐 뒤 같은 `selfConsentRef`로 수락하면 거절되고, 새 버전으로 수락한 직원 행의 `self_consent_ref`가 승인된 이벤트 id를 가리킵니다. 다른 기능과 겹침: F048(멤버십), 직원 개인정보 흐름(F033 계열 추정). PLAN70 Phase 7·8과는 겹치지 않는 것으로 추정합니다.
2. 동의 게이트를 루트 한 곳에서 서버 공통 경계로 옮길지 정합니다(`web/proxy.ts` 또는 공통 레이아웃). 먼저 현재 deep link 동작을 확인하는 시험을 `web/app/` 쪽에 추가해 실제 상태를 기록합니다. 변경 파일: `web/proxy.ts`, `web/lib/consent-server.ts`. 실행 시험: `web/lib/consent-server.test.ts`, `e2e/tests/consent-terms.spec.ts`. 끝나면 확인할 실제 상태: 미동의 계정이 `/store`를 직접 열면 `/consent-terms`로 이동하고, 동의 철회 뒤에도 허용된 기능(조회 등)은 유지됩니다.
3. 동의 저장소 둘(control-plane과 governance)의 정본 관계를 문서와 시험으로 고정합니다. 변경 파일: `src/infrastructure/api/governance.py`, `control_plane.py` 소비 지점 주석과 `test/unit/runtime/test_governance_composition.py`. 위 1번과 같은 계약을 사용하므로 1번 뒤에 합니다.

---

## P71-F048 · 명부·역할 변경·이동·퇴사·접근 회수

사용자 결과: 점주나 본사가 구성원 명부를 보고 역할을 바꾸거나 종료하면, 이후 그 사람의 읽기와 실행이 바로 막히고 마지막 관리자는 보호됩니다. 기존 세션, 승인, outbox 효과가 현재 소속을 다시 확인해야 합니다. `current_scope`는 existing입니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 멤버십 원천 `tenant_memberships`. 명부 `GET /v1/control/members`(`src/infrastructure/api/control_plane.py:938`, 구현 `:395`), 내 인가 근거 `GET /memberships`(`:928`), 배정 가능 구성원 `GET /assignable-members`(`:974`). 토큰 클레임 계약 `src/infrastructure/auth/identity_claims.py:89`(validate_membership), `:111`(build_custom_attributes), `:135`(read_membership). 시험: `test/integration/test_member_roster_pg.py`(13개: 테넌트 경계, 매장 매니저는 자기 매장만, 종료 멤버십은 inactive로 보임, 인증 id 비노출), `test/unit/auth/test_identity_claims.py` | 있음·연결됨 | |
| compute | 종료·역할 변경 규칙: `control_plane.py:464`(end_membership), `:578`(change_member_role). 마지막 owner·admin 보호는 같은 테넌트 advisory lock 아래 남는 사람 수를 세어 `MemberLifecycleConflict("last_tenant_owner"/"last_tenant_admin")`로 거절합니다(`:538-541`, 역할 변경 쪽 `:670-678`). 시험: `test_member_lifecycle_pg.py:158`(마지막 owner는 중복 레거시 행이 아니라 사람 기준), `:181`(동시 owner 종료는 한 명 보존), `test_member_role_change_pg.py:150`, `:185`(암묵적 범위 전환으로 마지막 admin 제거 불가), `:292`, `:322`(종료와 역할 변경 경쟁) | 있음·연결됨 | |
| prepare | 변경 요청은 사유 필수(`EndMembershipBody`), 역할 변경은 `expectedRole` CAS(`POST /members/{id}/role`, `control_plane.py:959`). 화면 `/settings/members`(`web/app/settings/members/page.tsx`), BFF `web/app/api/members/[membershipId]/end/route.ts`, `.../role/route.ts`(각 route.test.ts). | 있음·연결됨 | |
| act | 종료는 `tenant_memberships.status='inactive'` 갱신과 `audit_log` 기록을 한 트랜잭션에 처리하고 감사 실패 시 전체 롤백합니다(`test_member_lifecycle_pg.py:208`, `test_member_role_change_pg.py:197`). 접근 회수의 실제 차단: 요청마다 `active_membership_store_ids`(`src/infrastructure/api/authz.py:77`)와 `_active_memberships`가 DB의 현재 멤버십을 다시 읽으므로 오래된 클레임은 권한을 잃습니다(`test_member_role_change_pg.py:143` 강등된 매니저의 얼어 있는 클레임). 시험: `test_member_lifecycle_pg.py:241`(옛 초대 링크로는 부활 불가), `:264`(수락과 종료 경쟁에서도 폐기된 grant가 활성으로 남지 않음), `test_member_role_change_pg.py:230`, `:249` | 있음·연결됨 | 제공자(Identity Platform) 쪽 클레임 갱신은 별도 경로입니다(`control_plane.py` 역할 변경 주석 'Provider claim refresh is separate'). |
| verify | 승인·outbox 재검증: `src/infrastructure/outbox/aggregate_dispatch.py:394-433`이 요청자·승인자 멤버십이 현재 활성인지 다시 확인합니다(`_active_membership` `:453`). 시험: `test/security/test_dispatch_revoked_membership.py:188`(승인 뒤 멤버십 해지는 효과 0), `test/security/test_member_mutation_dispatch.py:25`(HTTP로 종료·역할 변경한 요청자·승인자의 기존 승인 효과가 실행되지 않음). 세션: `operation_sessions.py:589`(_require_store가 현재 범위 확인), 재지정 `:2127`. 시험: `test_hq_session_switch_pg.py:335`(검토 뒤 담당자 해지는 전환 전체 거절), `test_operation_session_reassign_lifecycle_pg.py`. e2e: `e2e/live/tests/member-lifecycle.spec.ts`, `member-role-change.spec.ts` | 있음·연결됨 | 정적 확인입니다. |
| 화면 | `/settings/members` | 있음·연결됨 | 이동(매장 간 이동)을 하나의 동작으로 다루는 화면은 찾지 못했습니다. 현재는 기존 grant 종료와 새 초대(또는 별도 grant)의 조합입니다(`test_member_role_change_pg.py:123` 대상 grant 병합 안 함, `:166`). |

평가 공백
- 퇴사한 구성원이 담당하던 열린 운영 세션(`operation_sessions`)과 미완료 업무가 자동으로 미배정 또는 대체 필요 상태가 되는지는 확인하지 못했습니다. 종료 처리 코드(`control_plane.py:464-590`)는 세션을 건드리지 않습니다. 이후 읽기·실행은 현재 멤버십 확인으로 막히지만, 담당자 공백을 본사나 매니저에게 알리는 경로는 찾지 못했습니다(추정: 공백).
- manager agent 대화·run·후속(`manager_agent_followups` 등)이 종료된 구성원의 승인 대기 항목을 어떻게 다루는지는 `tenant_memberships`를 읽는 파일이 많다는 사실(`src/infrastructure/persistence/manager_*`)만 확인했고 개별 시험은 매핑하지 못했습니다.
- 교차 매장 우회 방지는 `test_member_roster_pg.py:246`(다른 매장·다른 테넌트 요청은 효과 0)이 있습니다.

외부 조건
- 제공자 쪽 세션 폐기(refresh token revoke)는 실제 Identity Platform이 필요합니다. 로컬에서는 DB 현재 멤버십 재확인까지만 확인할 수 있습니다. 보류 중인 외부 조건은 임의로 해제하지 않았습니다.

다음 B단계 후보
1. 구성원 종료 시 그 사람이 담당한 열린 세션과 미완료 업무를 목록으로 돌려주거나 담당자 공백으로 표시합니다. 변경 파일: `src/infrastructure/api/control_plane.py`(end_membership 응답 확장), `src/infrastructure/api/operation_sessions.py`(담당자 공백 표시), `web/app/settings/members/page.tsx`. 하위 계약: 047 membership, 세션 재지정 API(`operation_sessions.py:2127`). 실행 시험: `test/integration/test_member_lifecycle_pg.py`, `test_operation_session_reassign_lifecycle_pg.py`. 끝나면 확인할 실제 상태: 종료 응답이 영향 세션 수를 보이고, 종료된 담당자의 열린 세션을 매니저가 재지정할 수 있습니다. F046(세션 전환)과 `operation_sessions.py`가 겹치고, PLAN70 Phase 7·8과는 겹치지 않는 것으로 추정합니다.
2. 종료·강등 뒤 manager agent의 대기 항목(승인 대기, 후속)이 현재 소속을 다시 확인한다는 시험을 추가합니다. 변경 파일: `test/integration/` 아래 새 PG 시험, 필요하면 `src/infrastructure/persistence/manager_agent_followups.py`. 끝나면 확인할 실제 상태: 종료된 승인자의 항목은 실행되지 않고 재승인 대기로 남습니다. PLAN70 manager 코드와 겹칠 수 있어 확인 후 정합니다.
3. 매장 간 이동을 명시 동작으로 둘지 결정합니다(grant 종료+신규 grant). 이는 계약 결정이 필요하며 구현은 후순위입니다.

---

## P71-F049 · 연결 설정·권한·상태·해제·지원 표시

사용자 결과: 점주가 매장별로 어떤 외부 서비스(POS 등)가 어떤 범위로 연결되어 있고 마지막으로 언제 자료를 받았으며 어떤 업무가 그 연결에 의존하는지 보고, 연결을 해제하면 이후 접근이 막힙니다. 제품 검증을 마친 기능만 '지원'으로 표시합니다. `current_scope`는 partial입니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 연결 원천 테이블 `pos_connections`(`src/infrastructure/persistence/migrations/0015_phase2_platform.sql:120`: provider, merchant_ref, `credential_ref LIKE 'cred://%'`, consent_version, status, connected_at, 매장당 provider 하나), `webhook_secret_ref`(`0021_pos_webhook_ingestion.sql:4`). 읽기 API `GET /v1/manager/connections`(`src/infrastructure/api/manager.py:2267`, 구현 `:1692`)는 id, store_id, provider, status, configured_at만 돌려주고 `credential_configured=None`, `data_evidence="connection_record_only"`, `delivery_evidence="none"`, `effect_evidence="none"`으로 고정합니다(`manager.py:1708-1725`). BFF `web/app/api/manager/connections/route.ts`. 시험: `test/integration/test_manager_case_api_pg.py:460`(연결·영수증이 범위 내에서만 보이고 가려짐), `web/app/api/manager/manager-evidence-routes.test.ts` | 있음·연결됨(읽기 전용, 기록 존재만) | 'secret이 지금 해석되는가'를 답하는 영수증이 없다고 코드 주석이 밝힙니다(`manager.py:1719-1720` 주석). 마지막 수신 시각은 응답에 없습니다. |
| compute | 상태 판단은 웹훅 수신 시점에만 있습니다. `PostgresPosWebhookService.receive`(`src/infrastructure/api/pos_webhooks.py:526`)가 연결 행을 잠그고 `status == 'active'`와 `consent_version` 존재로 `consent_granted`를 계산합니다(`:598-601`). 시험: `test/integration/test_pos_webhook_api_pg.py:195`(서명 오류 403, 오래된 이벤트 422, 비밀값 포함 본문 거절, 연결 상태 fail-closed) | 있음·연결됨(수신 경로만) | 의존 업무 계산(어떤 업무가 이 연결에 의존하는가)은 없음. 지원 범위 계산은 없음(신규). |
| prepare | 연결 생성·수정·권한 범위 선택·해제 준비 API: 없음. `pos_connections` 행을 INSERT하는 코드는 시험 3개 파일뿐입니다(`test_manager_agent_profile_pg.py:63`, `test_manager_case_api_pg.py:80`, `test_pos_webhook_api_pg.py:63`). 관리자 정책 `PUT /v1/control/tenant-policy`(`control_plane.py:844`)는 `connectorSecretRefs`(`cred://`만 허용, `:95-100`)를 받지만 이는 테넌트 정책의 자격 참조 맵이며 연결 행과 연결되지 않습니다. 웹에서 `connectorSecretRefs`를 쓰는 화면: 없음 | 신규 | 제품 경로로 연결을 만드는 방법이 현재 없습니다(운영자 DB 작업 또는 시험 시드뿐). |
| act | 해제(status 변경, 자격 회수) API·화면: 없음. 수신 쪽은 비활성 연결을 거절하는 것만 시험이 있습니다(`test_pos_webhook_api_pg.py:195`). 외부 공급자 쪽 권한 회수는 F055 범위입니다 | 신규 | 해제 뒤 접근 차단은 `status != 'active'`일 때 `consent_granted=False`가 되는 수신 경로 한 곳으로만 확인했습니다. 다른 소비자(예: 수동 조회, 에이전트 도구)가 연결 상태를 보는지는 확인하지 못했습니다. |
| verify | 지원 표시 근거: 공급자별 '공식 조사→계정→제품 검증' 대장은 찾지 못했습니다(`docs/`에서 connector/support-matrix 파일 없음). POS 수신은 로컬 서명 봉투 v2만 검증하며 공급자 실서명 알고리즘은 'D66-02 integration decision'으로 남아 있습니다(`pos_webhooks.py` PosSignedEnvelope 주석). | 신규(지원 표시), 미결(공급자 실서명) | 화면에 '지원' 표시를 하려면 이 대장이 먼저 필요합니다. |
| 화면 | 연결 목록 화면: 없음. `web/app/api/manager/connections/route.ts`를 호출하는 컴포넌트는 `web`에서 찾지 못했습니다(호출은 route.test.ts뿐). `/settings/policy`에는 연결 항목이 없음(`connectorSecretRefs` 사용처 0) | 미배선(읽기 BFF만 존재), 화면 신규 | |

평가 공백
- 읽기 API 외에는 시험할 동작이 없습니다. 작업표의 '해제 뒤 접근', '다른 매장 연결 손상', 'secret 문맥화 방지' 시나리오 중 '다른 매장 연결 손상 방지'는 읽기 범위 시험(`test_manager_case_api_pg.py:460`)이 일부를 덮고, 나머지는 시나리오 자체가 존재하지 않습니다.

외부 조건
- 실제 POS 공급자 계정(Toss Place, CODEF 등)과 공급자별 인증 방식 및 서명 문서가 필요합니다. 로컬에서는 서명 봉투 v2 합성 요청까지만 확인할 수 있습니다. 공식 조사 결과(공급자가 실제로 제공하는 범위)는 이 레포에서 확인하지 못했습니다. 보류 중인 외부 조건을 해제하지 않았습니다.

다음 B단계 후보
1. 읽기 응답을 사실에 맞게 넓히고 화면에 표시합니다(연결 목록: 공급자, 매장, 상태, 마지막 수신 시각, 자료 유형). 마지막 수신은 `pos_webhook_events`(`received_at`, `downstream_status`)에서 계산할 수 있습니다. 변경 파일: `src/infrastructure/api/manager.py`(`connections`), 새 화면 `web/app/settings/connections/page.tsx`(추정 경로), BFF 기존 route. 실행 시험: `test/integration/test_manager_case_api_pg.py`, 새 웹 단위 시험. 끝나면 확인할 실제 상태: 웹훅을 한 번 수신한 연결은 마지막 수신 시각이 실제 이벤트와 같고, 수신 없는 연결은 '수신 기록 없음'으로 표시됩니다. 의존 업무 표시는 이번에 넣지 않습니다.
2. 연결 해제 API(권한은 owner/hq_admin, status 전이와 감사 기록)와 해제 뒤 수신 거절 시험을 추가합니다. 변경 파일: `src/infrastructure/api/control_plane.py` 또는 새 라우터, `test/integration/test_pos_webhook_api_pg.py`. 하위 계약: 047/048의 membership 권한. 끝나면 확인할 실제 상태: 해제한 연결로 서명된 웹훅을 보내면 거절되고 `pos_webhook_events`에 행이 늘지 않습니다.
3. '지원 표시'의 근거 대장(공급자별 검증 상태)을 먼저 정의합니다. 코드 변경이 아니라 계약 문서와 센서 정의이며, F051·F055와 같은 대장을 씁니다.

---

## P71-F050 · 파일·직접 입력·API 자료 import와 매핑

사용자 결과: 점주나 운영자가 CSV 같은 파일이나 직접 입력으로 매출 자료를 넣을 때, 오류 행을 분리한 미리보기를 보고 승인한 범위만 반영하며, 같은 거래가 API와 파일로 두 번 들어와도 중복되지 않고 원본까지 추적됩니다. `current_scope`는 partial입니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 원본 파일 입력은 운영 스크립트뿐입니다. `scripts/ops/import_manual_sales_csv.py`(`preview` `:43`, `apply_batch` `:108`, `main` `:210`): 형식 `storeos-manual-sales-v1`, 컬럼 4개(`business_date, menu_id, units_sold, source_row_id`), 최대 1MiB·1000행, 엄격 UTF-8. 직접 입력은 `POST /v1/finance/sales-entries`(`src/infrastructure/api/finance.py:2047`, 구현 `record_sales_entry` `:1796`)와 웹 `web/components/MarginEntryForm.tsx:126`, BFF `web/app/api/finance/sales-entries/route.ts`. API 원천은 POS 웹훅(F051). 시험: `test/integration/test_manual_sales_csv_pg.py`(2개), `web/components/MarginEntryForm.test.tsx` | 있음·연결됨(스크립트와 직접 입력) | 파일 원본 보관(source manifest)은 DB에 없고 `sourceSha256`이 진행 보고 파일에만 남습니다(`import_manual_sales_csv.py` result 구조). |
| compute | 행별 검증·오류 분리: `preview`가 행마다 `errors`를 만들고(`:55-94`) 같은 `source_row_id`가 파일 안에서 반복되면 모든 출현을 오류로 표시하며(`:88-96`) 전체에 `approvalDigest`를 붙입니다(`:105`). 중복키는 `manual-csv:` + sha256(버전, 매장, source_name, source_row_id)로 결정론적입니다(`:79`). 취소는 지원하지 않는 값(음수·0)은 오류로 거절(`:70`)합니다. 시험: 위 파일 `:14`(응답 유실 뒤 같은 키 재전송, 겹치는 두 파일이 중복 매출을 만들지 않음) | 있음·연결됨 | 매핑은 고정 컬럼뿐입니다. 메뉴·별칭 매핑과 열 이름 대응은 없습니다(스크립트 docstring이 'not a POS connector or menu/alias mapper'라고 명시). |
| prepare | 승인 준비본: `plan["approvalDigest"]`가 미리보기 내용 전체의 해시이고 `apply_batch`가 승인값과 대조합니다(`:119-121`). 진행 보고서를 `previous`로 받아 같은 미리보기·서버에만 재개하며 행 키 불일치를 거절합니다(`:141-149`). 화면·API 형태의 미리보기와 승인: 없음 | 있음·연결됨(CLI), 화면·API 신규 | |
| act | 반영은 기존 인증 API 한 건씩 호출입니다(`apply_batch`의 `post`). 서버 영수증이 승인된 행과 다르면 실패 처리합니다(`:178-181`). 중간 중지(`cancelled`)와 체크포인트(`checkpoint`)가 있습니다(`:116-117`). 서버 쪽 멱등: `sales` 테이블 `(tenant_id, idempotency_key)` 유일 인덱스(`0021_pos_webhook_ingestion.sql`)와 같은 키·다른 사실 시 충돌 처리(`finance.py:1827-1833`). 시험: `test_manual_sales_csv_pg.py:52`(스태프 읽기전용, 신원 범위 우회 불가) | 있음·연결됨 | 이미 반영한 행은 취소(롤백)되지 않고 보고서에 applied로 남습니다. '취소 시 합계 대사'를 하는 기능은 없습니다. |
| verify | 행·금액 대사: 보고서의 `counts`(total, applied, failed, invalid, pending)만 있습니다(`:152-160`). 금액 대사는 없습니다(수동 입력은 `units_sold`만 있고 금액 열이 없음). API와 파일의 동일 거래 식별: POS 웹훅의 `sales` 키와 `manual-csv:` 키는 이름공간이 달라 서로 같은 거래를 중복으로 알아보는 계약을 찾지 못했습니다. `source` 구분은 있습니다(수동 `user_input`, POS 목록 `finance.py:86`). 마진 계산에서 품질 차단된 POS 행을 제외하는 시험은 `test_pos_margin_eligibility_pg.py:194` | 결함 후보(교차 원천 중복), 평가 공백 | 작업표 기대 결과 'API+파일 동일 거래 중복 없음'은 같은 파일군 안에서만 시험으로 확인됩니다. |
| 화면 | 파일 업로드·매핑·미리보기 화면: 없음. 직접 입력 화면은 마진 폼 안의 매출 입력뿐이며 CSV 화면은 없습니다 | 신규 | `web`에서 `import`/CSV 업로드 라우트를 찾지 못했습니다. |

평가 공백
- 교차 원천 중복: 같은 날 같은 메뉴가 POS 웹훅과 수동 CSV로 모두 들어오면 `sales`에 두 행이 생기고 마진 집계가 이중 반영하는지 확인하지 못했습니다(추정: 방지 계약이 없음). 이를 확인하는 시험이 없습니다.
- 부분 실패 뒤 승인 범위 변경, 서버가 파일 해시를 보관하는 원본 추적, 취소 후 합계 대사는 시험이 없습니다.
- 스크립트는 사람 승인을 `approved_digest` 인자로 받는 CLI 형태이며, 사용자 화면에서 승인한다는 증거는 아직 없습니다(실제 사용자 결과 미충족).

외부 조건
- 없음(로컬에서 가능). 단 POS 쪽 API 자료는 F051의 외부 조건(공급자 서명·계정)에 의존합니다. 실제 점주 CSV 양식은 없으므로 '스키마 확장'은 대표 파일을 받은 뒤에만 정할 수 있습니다(추정).

다음 B단계 후보
1. 파일 업로드→미리보기→승인 API와 화면으로 CLI를 감쌉니다. 변경 파일: 새 `src/infrastructure/api/` 라우터 또는 `finance.py`, `scripts/ops/import_manual_sales_csv.py`의 `preview`·`apply_batch`를 도메인 서비스로 이동(클린 아키텍처 규칙상 scripts에서 `src/application`으로), 새 `web/app/store/margin` 하위 화면. 하위 계약: 원본 보관(source manifest)과 승인 기록. 실행 시험: `test/integration/test_manual_sales_csv_pg.py` 확장, 새 웹 시험. 끝나면 확인할 실제 상태: 오류가 있는 CSV를 올리면 오류 행이 분리되어 보이고, 승인한 행만 `sales`에 들어가며 행 수 합계가 미리보기 `counts`와 같습니다. F051·F053과 파일 겹침은 낮습니다. PLAN70 Phase 7·8과 겹치지 않는 것으로 추정합니다.
2. 교차 원천 중복을 확인하는 PG 시험을 먼저 추가합니다(POS 웹훅 행과 같은 날·메뉴 수동 행을 넣고 마진 집계가 어떻게 되는지 실제 결과를 기록). 변경 파일: `test/integration/test_pos_margin_eligibility_pg.py` 근처. 끝나면 확인할 실제 상태: 중복 집계 여부가 확인되고, 그렇다면 결함으로 승격해 3번 B단계로 이어집니다.
3. 취소 시 합계 대사를 보고서에 추가합니다(applied 행의 receipt 합계와 미리보기 합계 비교). 변경 파일: `import_manual_sales_csv.py`, 같은 시험 파일.

---

## P71-F051 · 판매 원천의 서명·품질·정정·재수집·대사

사용자 결과: POS에서 오는 매출 자료가 서명과 형식 검증을 통과한 것만 집계에 들어가고, 누락이나 손상이 있으면 격리되어 합계를 오염시키지 않으며, 운영자가 정정이나 재수집을 원천과 구분해 남기고 건수·금액을 대사할 수 있습니다. `current_scope`는 partial입니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 서명 봉투 v2 수신: `POST /v1/pos/webhooks/{tenant_id}/{connection_id}`(`src/infrastructure/api/pos_webhooks.py:928`), `PostgresPosWebhookService.receive`(`:526`), `PosSignedEnvelope`(`:86`), 본문 크기 제한 413, 헤더 누락 422. 공급자 매퍼 `src/infrastructure/drivers/pos_sales.py:109`(map_tossplace_sales), `:169`(map_codef_card_sales). 시험: `test/security/test_pos_signed_envelope.py`(8개), `test/unit/drivers/test_pos_sales_mapper.py`(21개: 누락 필드와 잘못된 필드 구분, 비유한수·소수·범위 거절, 빈 배치와 컨테이너 없음 구분), `test/unit/api/test_pos_webhook_normalization.py`(6개: CODEF 합계 누락을 0으로 저장 금지), `test/integration/test_pos_webhook_api_pg.py:136`(서명 검증·정규화·멱등·로컬 downstream 표시) | 있음·연결됨 | 서명은 Store OS 로컬 canonical 방식이며 공급자 실서명 알고리즘은 'D66-02' 결정으로 남아 있습니다. 조립은 `main.py:752`. |
| compute | 품질: 배치 전체 정규화 실패는 fail-closed로 거절(`pos_sales.py:9`, `test_pos_webhook_api_pg.py:277`이 422이고 이벤트·매출 행 없음). 품질 점수와 임계값 `quality_threshold=0.8`(`pos_webhooks.py:526` 인자), `pos_webhook_events.downstream_status` in `pending/ready/user_input_required`(`0021_pos_webhook_ingestion.sql`), 품질 차단 POS 행은 마진 집계 제외(`finance.py:756` `_is_pos_quality_blocked`). 시험: `test_pos_margin_eligibility_pg.py:194`(격리된 POS 행은 제외되고 검증된 행과 수동 행은 유지), `:209`(격리된 동료 매장이 본사 비교 기준선에 들어가지 않음) | 있음·연결됨 | 취소·환불 의미는 로컬 계약 밖입니다(`pos_reconciliation.py` docstring: 'Provider cancellation/refund semantics remain outside'). |
| prepare | 정정·재수집 요청: `POST /v1/pos/reconciliation`(`src/infrastructure/api/pos_reconciliation.py:749`), 본문 `PosReconciliationRequest`(`:67`, operationKind backfill/correction, 원본 sale id 연결, 행 최대 100). 규칙: backfill은 원본 행이 있으면 거절, correction은 원본 행 필수(`:170-173`). 읽기 `GET /v1/pos/reconciliation`(`:719`). 권한: 읽기 owner/hq_admin/store_manager/auditor, 쓰기 owner/hq_admin(`:36-37`) | 있음·연결됨 | |
| act | 원천 웹훅 이벤트와 정규화 `sales` 행은 다시 쓰지 않고, 정정·재수집은 append-only 장부(`pos_reconciliation_links`, relation_kind='correction')에 추가합니다(`:511` 안팎). 시험: `test_pos_reconciliation_pg.py:148`(이미 ready면 재실행은 no-op, 멱등), `:184`(pending 이벤트는 보이지만 재처리하지 않음), `:223`(격리된 이벤트에 명시적 정정을 추가하고 원천 보존), `:285`(빈 격리 이벤트는 조작된 원본 없이 재수집), `:370`(매장 매니저는 읽기만) | 있음·연결됨 | 정정의 근거는 'manual attestation'(운영자 서술)입니다. |
| verify | 대사 읽기 모델: `list_events`가 원천 행 수, 정정 행 수(`correctionRowCount`), 운영 상태(unreconciled, already_ready, awaiting_review, applied)를 돌려줍니다(`pos_reconciliation.py:84-107`, 쿼리 `:636-669`). 시험: `test_pos_reconciliation_pg.py:319`(원천과 정정 건수 보고). 금액 대사: 응답에 금액 합계 필드는 확인하지 못했습니다 | 있음·연결됨(건수), 평가 공백(금액) | 작업표 기대 결과 '원천 건수·금액을 대사'의 금액 쪽은 시험·필드를 찾지 못했습니다. |
| 화면 | 웹훅·대사를 호출하는 화면: 없음(`web`에서 `pos/reconciliation` 참조 0건). 마진 화면(`web/app/store/margin/page.tsx`)에는 POS 품질 차단을 설명하는 문구가 없습니다(grep 0건) | 신규(화면) | |

평가 공백
- 금액 대사 필드와 시험: 정정으로 합계가 바뀐 뒤 원천 금액과 정정 금액을 분리해 보여주는 읽기 모델 필드를 찾지 못했습니다.
- 작업표 실패 시나리오 4개 중 NaN(`test_pos_sales_mapper`), 서명 변조(`test_pos_webhook_api_pg.py:195`, 403), 재수집 중복 차단(`test_pos_reconciliation_pg.py:148`)은 각각 시험이 있습니다. '취소 순서'(취소가 원거래보다 먼저 도착)는 취소 의미 자체가 계약 밖이라 시험이 없습니다.
- 실제 공급자 payload 샘플로 만든 합성이 아닌 실수신 자료는 레포에 없고, 모든 시험이 합성 payload입니다(작업표의 '실수신' 요구 미충족).
- `test/unit/api/test_pos_reconciliation.py`(5개)는 단위이고 PG 통합은 6개입니다. 이번 조사에서는 실행하지 않았습니다.

외부 조건
- 공급자 실서명 알고리즘, 취소·환불 필드 의미, 실제 payload 샘플, 공급자 계정과 가맹점 연결이 필요합니다. 로컬에서는 합성 서명 봉투 v2와 합성 payload까지 확인할 수 있습니다. 이는 보류 중인 외부 조건이므로 임의로 해제하지 않았습니다.

다음 B단계 후보
1. 대사 읽기 모델에 금액을 추가합니다(원천 합계, 정정 합계, 차이). 변경 파일: `src/infrastructure/api/pos_reconciliation.py`(PosReconciliationItemDTO, 쿼리 `:636`), 필요하면 `finance.py`. 실행 시험: `test/integration/test_pos_reconciliation_pg.py`, `test/unit/api/test_pos_reconciliation.py`. 끝나면 확인할 실제 상태: 정정 뒤 응답의 원천 금액과 `sales` 행 합이 일치하고 정정 금액이 별도 필드로 보입니다. F050·F049와 파일 겹침 없음.
2. 대사 목록을 보는 최소 화면을 추가합니다(매장별 이벤트, 상태, 격리 사유, 정정 건수). 변경 파일: 새 `web/app/` 라우트와 BFF. 하위 계약: F049의 연결 목록 화면과 한 화면으로 묶는 편이 낫습니다. 실행 시험: 새 웹 단위 시험. 끝나면 확인할 실제 상태: 격리된 이벤트가 사용자 화면에서 '확인 필요'로 보이고 집계에는 들어가지 않습니다.
3. 합성이 아닌 공급자 샘플 payload를 받는 즉시 `test/unit/drivers/test_pos_sales_mapper.py`에 고정 케이스로 추가합니다(외부 자료 선행, 코드 변경 없음).

---

## P71-F052 · 업종별 시작 구성·첫 가치·납품 범위

사용자 결과: 점주가 업종을 고르면 그 업종에서 지금 가능한 첫 업무와 필요한 자료가 표시되고, POS 같은 연동이 없어도 가능한 준비와 아직 안 되는 일을 사실대로 안내받습니다. `current_scope`는 partial입니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 업종 값: `StoreCreateBody.biz_type`(`src/infrastructure/api/onboarding.py:122`)는 자유 문자열(최대 100자, 선택)이며 `stores.biz_type`에 저장됩니다. 업종 기본 구성 카탈로그는 `src/infrastructure/data/industry_defaults/cafe.json` 한 개뿐(별칭 '카페', '커피전문점', 'coffee')입니다. 로더 `src/infrastructure/catalog/industry_defaults.py`. | 있음·연결됨(카페 1종) | 'cafe.json'의 `alias_note`가 '시연 시드는 카페를 넣는다'고 밝힙니다. 다른 업종 카탈로그는 없습니다. |
| compute | 업종 기본 구성 심기: `src/application/use_cases/bootstrap_standards.py:43`(`bootstrap_standards`)가 모르는 업종이면 빈 튜플을 돌려줍니다(`:57-59`). 심는 주체는 주기 프로비저너 `src/infrastructure/runtime/automation_provisioning.py:222`(`_ensure_standards`)이며 활성 매장의 `biz_type`이 없으면 건너뛰고 로그 한 줄만 남깁니다(`:222-265`). 호출은 `scripts/workers/run_automation_scheduler.py:108`(`provision_once`). 시험: `test/integration/test_bootstrap_standards_convergence_pg.py`(6개: 반복 실행 수렴, 동시 최초 실행 수렴), `test/unit/domain/test_industry_defaults.py`, `test/unit/infrastructure/test_industry_defaults_adapter.py`, `test/integration/test_automation_provisioning_pg.py` | 있음·연결됨(워커 경유) | 이 경로는 스케줄러 워커가 실행 중이어야 합니다(별도 프로세스). 로컬 확인 범위는 PG 통합 시험까지입니다. |
| prepare | 가능 업무와 잠금 표시: `GET /v1/me/entitlements`(`onboarding.py:1863`, 구현 `:562`)는 잠긴 기능을 숨기지 않고 목록에 넣습니다. 시험: `test_onboarding_api_pg.py:315`(잠긴 기능은 숨김 없이 표시), `:326`(결제와 확정 뒤 유료 기능 해제), `:337`(다른 테넌트 매장은 잠금이 아니라 403) | 있음·연결됨 | |
| act | 업종 선택 입력: 웹 매장 등록 폼(`web/components/StoreRegistrationBoard.tsx`)에 업종 입력이 없습니다. `web`에서 `bizType` 사용처는 생성된 타입(`web/lib/api/generated.ts:677`)뿐이며 소스에서 값을 보내는 곳이 없습니다. 따라서 제품 화면으로 만든 매장은 `biz_type`이 비어 업종 기본 구성이 심어지지 않습니다. | 결함(업종 선택 경로 없음) | 증거: `grep` 결과 `web/app`·`web/components`·`web/lib` 소스에 `bizType` 0건. 영향: 첫 업무 기준이 비어 있고, 로그에만 '업종을 몰라 건너뛴다'가 남아 사용자는 이유를 모릅니다. |
| verify | 첫 가치 확인 화면: `/standards`(`web/app/standards/page.tsx`)가 '업종 기본값입니다. 아직 이 매장 기록으로 확인하지 않았습니다' 문구로 임시 기준을 구분합니다(`web/lib/standards.ts:259-262`). 시험: `e2e/tests/provisional-standard.spec.ts`, `web/lib/standards.test.ts`. 시작 화면 `/onboarding/intro`는 정적 목록(`web/app/onboarding/intro/page.tsx:22-28`)으로 '재고·발주', '지원사업', '고객 문의', '캠페인'을 약속하며 매장·업종·연동 상태와 연결되지 않습니다. | 있음·연결됨(임시 기준 표시), 결함 후보(정적 약속) | 정적 목록에 '마진 분석' 등 항목은 있으나 업종별 가능 여부와 연동 필요 자료는 표시하지 않습니다. 작업표의 '불가능한 업무 약속' 점검 대상입니다. |
| 화면 | `/onboarding`, `/onboarding/intro`, `/onboarding/stores/[storeId]`, `/standards`, `/settings/stores` | 있음·연결됨 | 지원/제외와 필요한 자료를 업종별로 보여주는 화면은 없음(신규). |

평가 공백
- 업종 미선택일 때 사용자에게 보이는 안내(작업표 edge)를 확인하는 시험이 없습니다. 현재 구현은 안내 없이 건너뜁니다.
- '납품 manifest'(무엇이 납품 범위에 들어가는지)에 해당하는 데이터는 `docs/`에서 찾지 못했습니다. 실행 대장에도 필드가 없습니다(추정: 신규).
- 선택한 업종의 첫 업무가 실제로 실행되어 결과를 내는 흐름(점검 세션 예약부터 마감)은 F046·F045의 e2e에 있으나, 업종 기본 구성으로 시작한 매장에서 이어지는 e2e는 찾지 못했습니다.

외부 조건
- 없음(로컬 DB와 웹). 연동이 필요한 업무(POS 매출 기반 분석 등)는 F049·F051 외부 조건에 따라 '연동 필요'로 표시해야 합니다. 새 업종 카탈로그의 내용(점검 항목)은 도메인 전문가 확인이 필요하며 코드로 정할 수 없습니다.

다음 B단계 후보
1. 업종 선택 입력을 매장 등록 폼에 추가합니다. 변경 파일: `web/components/StoreRegistrationBoard.tsx`, BFF `web/app/api/onboarding/stores/[[...operation]]/route.ts`(bizType 통과 확인), 지원 업종 목록은 서버가 제공하는 값 사용(`GET` 카탈로그 목록 API 신규 필요, 예: `src/infrastructure/catalog/industry_defaults.py`의 별칭 목록 노출). 실행 시험: `web/components/StoreRegistrationBoard` 단위 시험, `test/integration/test_onboarding_api_pg.py` 확장. 끝나면 확인할 실제 상태: '카페'를 고른 매장을 만든 뒤 워커 1회 실행 시 `/standards`에 임시 기준이 보입니다. F047(매장 생성)과 `StoreRegistrationBoard.tsx`가 겹칩니다. PLAN70 Phase 7·8과 겹치지 않는 것으로 추정합니다.
2. 업종 미선택 또는 미지원 업종일 때 `/onboarding/stores/[storeId]`와 `/standards`에 '업종 기본 구성 없음, 직접 작성 필요' 안내와 `/ops/standards` 링크를 표시합니다. 변경 파일: `web/app/standards/page.tsx`, `web/lib/standards.ts`. 끝나면 확인할 실제 상태: 업종 없는 매장에서 빈 목록이 아니라 이유가 표시됩니다.
3. 시작 화면 정적 목록을 `GET /v1/me/entitlements` 결과와 연결해 가능 여부를 표시합니다. 변경 파일: `web/app/onboarding/intro/page.tsx`. F049에서 만들 연결 상태 표시와 함께 정합니다.

---

## P71-F053 · 문서 업로드·검색·근거 인용·개정

사용자 결과: 본사나 점주가 문서를 올리면 처리되어 현재 권한과 버전에 맞는 근거로 검색·인용되고, 문서가 바뀌거나 삭제되면 옛 인용이 쓰이지 않으며 영향받는 기준이 재검토 대상으로 표시됩니다. `current_scope`는 existing입니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 업로드 `POST /v1/knowledge/documents`(`src/infrastructure/api/knowledge.py:366`, 서비스 `:217`): 본문 `KnowledgeUploadBody`(`:106`), 업로드 가능 역할 owner/hq_admin/store_manager, 문서 수·바이트 상한, 같은 문서 재업로드는 하나의 job. 상태 `GET /v1/knowledge/ingest-jobs/{track_id}`(`:377`), 삭제 요청 `DELETE /v1/knowledge/documents/{doc_id}`(`:385`, 202). 조립 `main.py:722`. 웹은 `web/app/api/standard-revisions/[...operation]/route.ts:16-21`(jobs, upload)를 통해 호출하고 화면은 `web/components/DocumentRevisionWorkspace.tsx`입니다. 시험: `test/integration/test_knowledge_upload_pg.py`(30개 안팎: 역할·매장 경계, 상한, 위장 실행 파일 거절, 잘못된 base64, 삭제 멱등, 삭제 표시된 문서 재업로드는 워커에 안 넘김), `test/security/test_knowledge_upload_authz.py`, `test_upload_magic_bytes.py`, `test_upload_path_traversal.py`, `test/unit/domain/test_knowledge_upload_policy.py` | 있음·연결됨 | 정적 확인입니다. |
| compute | 수집 처리: `src/infrastructure/okf/ingest_worker.py`, `ingest_processor.py`, `ingest_handler.py`, `lightrag_bridge.py`, `raganything_ingest.py`. 페이지 manifest와 digest(`0136_document_revision_provenance.sql`의 `document_page_manifests`), 처리 완료 문서만 읽기(`app.can_read_document_manifest`). 시험: `test/integration/test_okf_ingest_queue.py`, `test_okf_ingest_handler.py`, `test_okf_lightrag_bridge.py`, `test_okf_manual_ingest.py`, `test_okf_purge_worker_pg.py` | 있음·연결됨(대역 포함) | 실제 LightRAG/비전 모델 경로는 `test/okf_lightrag_stub.py` 대역과 컨테이너 검증이 따로 필요합니다(메모리 문서 'LightRAG 컨테이너 검증' 참고). 이 조사에서는 확인하지 않았습니다. |
| prepare | 검색: `src/application/use_cases/okf_retrieval.py`의 `RetrieveKnowledgeUseCase`가 검색측 injection 게이트(allow/sanitize만 반환, quarantine/block 제외, `blocked_count` 관측)를 적용합니다. 조립 `src/infrastructure/composition/runtime.py:4279`, 도구 `okf_search`(`src/infrastructure/agents/tools/kernel.py:43`, `policy_hook.py:338`). 시험: `test/security/test_okf_injection.py`, `test_okf_kp_rls.py`, `test_okf_adapter_kp_rls.py`, `test_okf_cypher_injection.py` | 있음·연결됨(커널 에이전트 경로) | 제품 manager agent 경로(`src/infrastructure/composition/manager_agent.py`, `src/infrastructure/agents/manager_agent.py`, `agents/tools/manager_*.py`)에는 `okf`, `knowledge`, `document` 참조가 0건입니다(grep). 따라서 업로드한 문서가 manager agent의 답변 근거로 검색·인용되는 경로는 현재 연결되어 있지 않습니다(정적 확인, 추정: 미배선). |
| act | 개정: `POST /v1/operations/standard-revisions/requests`(`src/infrastructure/api/document_revisions.py:136`)가 옛/새 문서와 쪽 대응(pageMapping)을 받고, 변경된 인용 쪽만 재검토 항목으로 표시합니다. 결정 `POST /reviews/{id}/decisions`(`:156`, keep 또는 replace, replace는 정확한 후속 발행이 있어야 함). 출처 연결 `POST /sources`(`:116`). 시험: `test/integration/test_document_revision_lifecycle_pg.py`(`:127` 바뀐 인용 쪽만 표시하고 반복 워커는 조용함, `:172` keep 결정 감사, `:203` 관련 없는 발행으로 replace 불가, `:475` 정확한 후속 발행과 새 출처 필요, `:588` 다른 테넌트의 같은 인용은 표시 안 함), `test/unit/api/test_document_revision_api.py`, `test/unit/domain/test_document_revision_provenance.py` | 있음·연결됨 | |
| verify | 삭제·옛 인용: `test_okf_purge_worker_pg.py`, `test_document_revision_lifecycle_pg.py:353`(삭제 대기 문서를 완료된 수집이 되살리지 못함). e2e: `e2e/hq/hq-document-revision.spec.ts`(문서 개정 재검토에서 새 기준 발행과 두 매장 직원 수행까지). 인용 해석: `test/harness/test_memory_citations_resolve.py`(메모리 인용), `test/evals/test_dossier_field_citations.py`(지원사업 dossier 필드 인용) | 있음·연결됨(개정·삭제), 평가 공백(검색 인용) | 사용자에게 보이는 '검색→출처 인용' 화면 결과를 확인하는 시험은 manager 경로에 없습니다. |
| 화면 | `/ops/standards/rechecks`(`web/app/ops/standards/rechecks/page.tsx`)의 `DocumentRevisionWorkspace`: 문서 목록, 업로드, 출처 연결, 개정 재검토. 사용자용 문서 검색 화면: 없음 | 있음·연결됨(관리), 신규(검색 화면) | 문서 manifest 읽기 권한은 `scope='tenant'` 문서와 역할(owner/hq_admin/store_manager/auditor) 조건입니다(`0136`의 `can_read_document_manifest`). |

평가 공백
- 문서 injection(작업표 edge): 수집 쪽 게이트와 단위 시험은 있으나(`test_okf_injection.py`), 업로드된 실제 문서가 manager 답변에 인용되는 경로가 없어 end-to-end 시험이 불가능합니다.
- '삭제된 문서 인용 사용 차단'은 purge 워커와 manifest 읽기 시험이 있으나, 이미 만든 인용(dossier 필드 등)이 삭제 뒤 무효 표시가 되는 흐름은 확인하지 못했습니다.
- 개정 영향이 기준(operation template item)에만 연결됩니다. 다른 소비자(지원사업 dossier 등)는 개정 영향을 받지 않습니다(추정).

외부 조건
- 실제 문서 파싱과 벡터/그래프 색인은 LightRAG와 모델·GCP 구성이 필요합니다. 로컬 대역으로 큐·상태·권한까지 확인할 수 있습니다. 실제 인프라 증거는 보류 조건입니다.

다음 B단계 후보
1. manager agent 경로에 업로드 문서 검색 도구를 승인된 범위에서 연결하고 인용 형식을 고정합니다. 변경 파일: `src/infrastructure/composition/manager_agent.py`, 새 `src/infrastructure/agents/tools/manager_documents.py`(추정 이름), `src/application/use_cases/okf_retrieval.py` 재사용. 하위 계약: 현재 매장 권한과 문서 version/ACL을 도구 입력에서 서버가 강제(LLM이 store_id를 정하지 않음), 인용에 track_id·page·manifest digest 포함. 실행 시험: `test/integration/agents/test_retrieval_tools.py` 확장, 새 manager 통합 시험. 끝나면 확인할 실제 상태: 권한 있는 매장 문서가 인용으로 돌아오고, 다른 매장·삭제된 문서는 결과에 없습니다. PLAN70 manager 구성 파일과 겹칩니다(Phase 7·8 확인 필요). F001/F054와도 겹칠 수 있습니다.
2. 삭제 뒤 기존 인용 무효 표시: `document_revisions`의 재검토 항목과 purge 워커 연결 시험을 추가합니다. 변경 파일: `src/infrastructure/persistence/document_revisions.py`, `test/integration/test_okf_purge_worker_pg.py` 근처. 끝나면 확인할 실제 상태: 삭제한 문서를 인용한 기준 항목이 재검토 목록에 '출처 삭제됨'으로 나타납니다.
3. 업로드 문서의 사용자용 검색·보기 화면은 후순위로 두고 위 1번 결과를 본 뒤 정합니다.

---

## P71-F054 · 의무 문서의 담당·만료·버전 추적

사용자 결과: 점주나 본사가 사업 운영에 필요한 문서(예: 신고증, 교육 이수증, 계약서 같은 것)별로 담당자와 만료일을 지정해 두면, 기한과 갱신 필요 여부가 표시되고 책임자 검토로 이어지며, 문서가 있다는 사실을 법적 유효 또는 준수 확정으로 표시하지 않습니다. `current_scope`는 new_contract입니다(코드 단서는 인접 파일뿐입니다).

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 문서 원본·버전은 F053의 `okf_ingest_jobs`(`src/infrastructure/persistence/migrations/0011_okf_ingest.sql`: doc_id, content_hash, source_type, trust_level, review_status, sensitivity, store_id)와 `GET /v1/operations/standard-revisions/documents`(`src/infrastructure/api/document_revisions.py:106`, `DocumentSummary` `:59`)입니다. 의무 종류, 담당자, 만료일, 갱신 주기 필드는 어느 스키마에도 없습니다(`grep`으로 `obligation`, `valid_until`, `expires_at`, `보건증`, `영업신고` 등 문서 맥락 사용처 0건, 단 `lease_expires_at`은 큐 임대 필드). | 신규(의무 모델). 문서 원본은 있음 | `DocumentSummary`에는 title, uploadedAt, trackId, docId, storeId, contentType, manifestDigest, pageCount만 있습니다. |
| compute | 만료·갱신 계산: 없음. 인접 부품으로 manager agent의 점검 예약 `ManagerAgentFollowups.schedule_check(context, case_id, due_at, tool_call_id)`(`src/application/use_cases/manager_agent_followups.py:28`)와 `WakeupCommitment`(`src/domain/entities/wakeup_commitment.py`)가 있어 기한 시점에 에이전트를 깨우는 약속은 재사용할 수 있습니다. 시험: 해당 후속 시험은 manager 쪽에 있으나 의무 문서와는 무관합니다. | 신규 | 재사용 가능 여부는 `case_id`가 manager case에 묶여 있는 계약을 의무 문서에 맞출 수 있는지에 달려 있습니다(추정: 맞출 수 있으나 확인 필요). |
| prepare | 담당 지정, 자료 보완 요청, 책임자 검토 준비: 없음. 인접 부품은 문서 개정 재검토(`document_revisions.py:151` reviews, `:156` decisions)로, 기준 항목 출처가 바뀐 경우의 keep/replace 결정만 다룹니다. | 신규 | 개정 재검토 계약을 의무 문서 갱신 결정으로 일반화할지, 별도 계약으로 둘지는 B단계 결정 사항입니다. |
| act | 갱신 요청 알림, 책임자 검토 기록: 없음. 모든 효과는 승인 경로(outbox)를 따라야 합니다. | 신규 | |
| verify | 기한 누락, 갱신 완료, 미확인 상태 추적과 '법적 판정 확정 금지' 표시: 없음 | 신규 | 작업표 edge('문서 존재를 법적 유효/준수 확정으로 표시하지 않음')를 지킬 표시 문구와 상태값(예: 확인 필요, 갱신 필요, 책임자 검토 중)을 새로 정의해야 합니다. |
| 화면 | 의무 문서 화면: 없음. 문서 관리 화면은 `DocumentRevisionWorkspace`(`/ops/standards/rechecks`)뿐이며 의무 개념이 없습니다. | 신규 | |

평가 공백
- 평가할 동작 자체가 없습니다. 정상/실패 시나리오(`view-054.normal`, `view-054.edge`)는 설계뿐입니다.
- 어떤 문서가 의무 문서인지(업종·지역별 법정 목록)는 이 레포에 데이터가 없습니다. 작업표는 법적 판단을 확정하지 않는다는 범위를 두고 있으므로, 목록은 점주가 입력하는 항목이어야 하며 제품이 제공하는 목록은 별도 전문가 확인이 필요합니다(추정).

외부 조건
- 법정 의무 문서의 종류와 갱신 주기는 법령·지자체 기준이며 확인되지 않은 정보를 코드로 확정하면 안 됩니다. 로컬에서는 사용자가 정의한 항목의 담당·기한·상태 추적까지만 대역 없이 확인할 수 있습니다. 보류 중인 법적 검토를 해제하지 않았습니다.

다음 B단계 후보
1. 사용자 정의 의무 항목의 최소 계약을 만듭니다(항목 이름, 담당자 membership, 연결 문서 track_id 선택, 만료일, 상태 enum, '법적 판단 아님' 고정 문구). 변경 파일: 새 `src/domain/entities/document_obligation.py`와 포트, 마이그레이션 SQL, `src/infrastructure/persistence/` 저장소, 새 API 라우터, `test/unit/domain/`와 `test/integration/` PG 시험. 하위 계약: F053의 문서 track_id, F048의 현재 membership 확인. 실행 시험: 새 도메인 단위 시험과 PG 시험(만료일 지난 항목이 '갱신 필요'로 계산되고 '준수'로 계산되지 않음). 끝나면 확인할 실제 상태: 만료일이 지난 항목이 API에서 '갱신 필요'로 나오고 담당자가 퇴사하면 '담당자 없음'으로 표시됩니다. F053, F048, 신규 마이그레이션 번호와 겹칠 수 있고 PLAN70 Phase 7·8과는 겹치지 않는 것으로 추정합니다.
2. 기한 알림을 기존 wakeup 계약에 연결할지 검증하는 작은 시험을 추가합니다(변경 없이 `schedule_check`를 의무 항목 id로 호출 가능한지 확인). 변경 파일: `test/` 쪽 새 시험만. 끝나면 확인할 실제 상태: 기한 시각에 follow-up 약속이 생성됩니다.
3. 화면은 위 1번 API 이후에 `/settings` 하위 또는 `/ops` 하위에 목록 한 개로 시작합니다(후순위).

---

## P71-F055 · 고객사 외부 서비스 접근권 정리

사용자 결과: 점주가 고객사의 외부 서비스(POS, 배달앱, 카드사 등)에서 Store OS 쪽 사람과 연동에 준 접근권이 무엇인지 보고 퇴사나 해지 때 실제로 회수되었는지 확인할 수 있고, Store OS 안의 멤버십 종료를 외부 계정 회수 완료로 표시하지 않습니다. `current_scope`는 new_contract입니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 외부 계정·위임 대장: 없음. Store OS 안의 접근 원천은 `tenant_memberships`(F048)이고 외부 연결 원천은 `pos_connections`(F049)입니다. `pos_connections`에는 `credential_ref`(`cred://`), `webhook_secret_ref`만 있고 외부 쪽 계정 주체, 위임 범위, 회수 상태 필드는 없습니다(`0015_phase2_platform.sql:120`, `0021_pos_webhook_ingestion.sql:4`). | 신규 | |
| compute | 승인한 범위와 실제 외부 권한의 대조: 없음. 공급자 쪽 권한을 읽는 어댑터가 없습니다. 이 레포의 `_revoke_provider_ref`(`src/infrastructure/api/onboarding.py:1140`)는 결제 공급자 고객 참조를 폐기하는 용도로, 고객사 외부 서비스 접근권과 무관합니다. | 신규 | |
| prepare | 회수 요청 준비본(불변 준비본, 정확한 승인): 없음. 인접 부품은 매장 종료 시 데이터 반환·삭제 계획입니다. `POST /v1/governance/offboarding`(`src/infrastructure/api/governance.py:206`), `/offboarding/{id}/approve`(`:221`), `/purge`(`:297`)와 `src/infrastructure/governance/store.py`가 Store OS 안의 데이터 반환·삭제만 다루고(허용 종류 `ALLOWED_MANIFEST_KINDS`, `ALLOWED_PURGE_KINDS`), 외부 계정은 대상 종류가 아닙니다. 시험: `test/integration/test_governance_lifecycle_pg.py`, `test_governance_purge_effects_pg.py`, `test_governance_return_artifact_pg.py` | 미배선(인접 승인·반환 틀은 있음), 외부 접근권 계약은 신규 | 승인(approvalRef), 법적 보존(legalHoldState), 실행 후 재확인(reconcile) 패턴은 재사용 후보입니다. |
| act | 외부 권한 회수 실행과 공급자 결과 수신: 없음. Store OS 안의 접근 회수는 `end_membership`(`src/infrastructure/api/control_plane.py:464`)이 `tenant_memberships.status='inactive'`로 바꾸는 것까지입니다. 그 코드는 외부 서비스 접근을 건드리지 않고, 결과 응답 `changed`, `affected_memberships`도 Store OS 안의 행 수입니다. | 신규 | 작업표 edge('Store OS 퇴사를 외부 계정 회수 완료로 표시하지 않음')에 필요한 구분은 현재 응답 형태가 이미 내부 행 수만 돌려주므로 오표시는 없으나, 외부 쪽 상태를 말하는 필드 자체가 없습니다. |
| verify | 실제 회수 결과 확인(공급자 쪽 사용자 목록 재조회 등): 없음 | 신규 | |
| 화면 | 외부 접근권 화면: 없음. `/settings/members`는 Store OS 멤버십만 다룹니다. 매장 종료 반환은 `/settings/data-return`(`web/components/DataReturnWorkspace.tsx`)이며 외부 접근권 설명이 없습니다(화면 문구는 '과거 상태 복원, 점검 첨부 파일과 외부 검색 자료는 별도 대상'이라고 적습니다). | 신규 | |

평가 공백
- 평가할 동작이 없습니다. 정상/실패 시나리오는 설계뿐입니다.
- 현재 사용자가 보는 화면에서 '접근 회수'라는 표현이 외부 계정까지 포함하는 것처럼 읽히는지는 멤버 화면 컴포넌트 문구를 확인해야 합니다(`web/app/settings/members/page.tsx`에는 '회수' 문구가 없고, 하위 컴포넌트는 이 조사에서 읽지 않았습니다).

외부 조건
- 실제 공급자(POS, 배달앱, 카드사 등)의 계정 관리 API 또는 관리 콘솔, 고객사 IT 담당자의 협조가 필요합니다. 많은 공급자가 외부 시스템이 사용자 접근권을 회수하는 API를 제공하지 않을 수 있습니다(추정, 공식 조사 전). 그런 경우 제품은 '고객사가 직접 회수하고 증빙을 올리는 체크리스트'까지만 제공해야 합니다. 로컬에서는 공급자 어댑터 대역과 수동 증빙 입력 흐름만 확인할 수 있습니다. 보류 중인 외부 조건을 해제하지 않았습니다.

다음 B단계 후보
1. 공급자 무관한 최소 계약을 먼저 정합니다(외부 서비스 접근 항목: 공급자, 계정 주체 표시명, 위임 범위 설명, 상태 [미확인, 회수 요청됨, 고객이 회수 확인, 공급자 결과 확인], 증빙 ref). '고객이 회수 확인'과 '공급자 결과 확인'을 서로 다른 상태로 두어 퇴사 처리와 외부 회수를 구분합니다. 변경 파일: 새 도메인 엔티티와 포트, 마이그레이션 SQL, 저장소, 라우터, PG 시험. 하위 계약: F048 현재 membership 확인, F049의 연결 목록과 공급자 식별자. 실행 시험: 새 PG 시험(멤버십을 종료해도 외부 항목 상태는 바뀌지 않음). 끝나면 확인할 실제 상태: 멤버십을 종료한 뒤 해당 사람의 외부 접근 항목이 '미확인'으로 남아 화면에 표시됩니다. F049, F054와 마이그레이션 번호가 겹칠 수 있고 PLAN70 Phase 7·8과는 겹치지 않는 것으로 추정합니다.
2. 위 항목을 `governance` 승인 패턴(approvalRef, reconcile)에 연결할지 결정합니다. 먼저 `store.py`의 승인·재확인 구조를 읽고 재사용 범위를 정하는 설계 확인입니다.
3. 공식 공급자 조사(어떤 공급자가 접근권 회수 API를 주는지)는 F049의 공식 조사 대장과 같은 문서에 기록합니다. 코드 변경이 없습니다.
