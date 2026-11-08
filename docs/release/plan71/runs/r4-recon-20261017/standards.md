# R4 정찰: P71-F045 / P71-F046 코드 공백 (standards)

상태: 완료 (읽기 전용 조사, 소스·시험·마이그레이션 수정 없음, 서버·DB 미사용)
작업 트리: C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저 (브랜치 codex/plan71-handoff-20261017)
조사 방법: 코드와 시험을 정적으로 읽었다. 시험을 실행하지 않았으므로 아래 '막힌다/안 막힌다' 판단은 코드 경로 분석이며, 첫 반례 시험을 돌려 확정해야 한다.

## 절 목록
1. P71-F045 기준·매뉴얼 작성·검토·버전 배포
2. P71-F046 매장 수행·기준 전환·예외·본사 결과
3. view-046.edge 항목별 대조표
4. 알려진 시험 공백 2건 판단
5. 권장 구현 순서
6. 같은 파일을 건드리는 충돌 지점

---

## 1. P71-F045 · 기준·매뉴얼 작성·검토·버전 배포

- 현재 구현
  - 있는 것: 초안 생성·수정(revision CAS)·검토(review 봉인)·발행(publish)이 서버에 있다. 근거는 src/infrastructure/api/operation_standards.py:352-432, src/infrastructure/persistence/work_plan_drafts.py:79-211, src/infrastructure/persistence/work_plan_authoring.py:481-747이다. 발행은 한 트랜잭션에서 선언 저장, 배포 헤더·대상 기록, 진행 세션 교체, 영수증 기록을 함께 처리한다(work_plan_authoring.py:694-746).
  - 서버가 강제하는 것: (a) HQ 역할을 매 요청마다 실시간 멤버십으로 확인한다(work_plan_drafts.py:38-43). (b) 초안 본문 digest, revision, 기준 version 중 하나라도 달라지면 review·publish가 409로 거절된다(work_plan_authoring.py:499-503, 668-679, work_plan_draft.py:377-395). (c) 발행된 초안은 DB 트리거가 수정을 막는다(migrations/0127_hq_work_plan_drafts.sql:93-96). (d) review·publication 행은 append-only이다(0127:102-110). (e) 발행된 선언에 항목·gate를 뒤늦게 추가하는 시도는 거절된다(test_hq_publication_integrity_pg.py:126). (f) 발행 시점에 매장별 해석이 바뀌면 옛 preview 승인이 거절된다(work_plan_authoring.py:676-679, test_hq_work_plan_authoring_pg.py:226, 246).
  - 없는 것: 아래 공백 1~6.

- 작업표 대비 공백
  1. 검토자 본인 승인 금지가 없다. 'review'는 다른 사람의 승인 단계가 아니라 같은 HQ 계정이 호출하는 미리보기·봉인 단계이다. 작성자, 검토자, 발행자가 같은 사람이어도 모두 성공한다. 근거: review()는 reviewed_by에 호출자 actor_id만 기록하고 작성자(draft.created_by)와 비교하지 않는다(work_plan_authoring.py:526-547). publish()도 identity.actor_id를 draft.created_by나 review.reviewed_by와 비교하지 않는다(work_plan_authoring.py:652-680). 시험 test_empty_tenant_authors_first_brand_version_via_real_http(test_hq_work_plan_authoring_pg.py:115)는 한 계정이 생성부터 발행까지 마친다. test_draft_author_reviewer_and_publisher_remain_distinct_and_replay_safe(test_hq_publication_integrity_pg.py:56)는 세 사람이 달라도 기록된다는 것만 보이며, 같을 때 거절한다는 단언은 없다.
  2. 검토가 '승인'으로 기록되지 않는다. hq_work_plan_reviews는 '이 digest를 보았다'는 봉인이며 승인·반려 상태나 사유 컬럼이 없다(0127:43-56). 따라서 반려, 수정 요청, 승인 대기 상태가 없다. 사람의 확인은 화면의 confirmed 상태(web/components/OperationStandardsAuthor.tsx)에만 있고 서버는 이를 받지 않는다. 작업표 효과·판정 칸의 '정확한 승인'을 서버 기록으로 증명할 수 없다.
  3. 검토 없이 선언을 실효시키는 우회 경로가 두 곳 열려 있다. (a) POST /v1/operations/templates(operation_sessions.py:2658-2670, create_template 741-828)는 owner·hq_admin·store_manager가 요청 본문의 effectiveFrom으로 매장 기준 새 버전을 직접 만든다. 초안, 검토, 배포 기록이 없다. (b) operation_templates INSERT 정책은 브랜드 기준에 owner·hq_admin, 매장 기준에 store_manager까지 직접 허용한다(0128_declaration_acknowledgements.sql:154-170, 0062_f02_operation_sessions.sql:629). 선언이 실효하려면 hq_work_plan_publications 행이 있어야 한다는 FK·트리거가 없다. 시험이 이 구조를 오히려 전제한다: 배포 대상 0건이어도 선언이 모든 매장에 실효한다(test_operation_effective_declaration_pg.py:45-65). 따라서 '검토한 기준만 발행'은 HQ 작성 API 경로를 쓸 때만 성립한다.
  4. 수신 대상이 적용 대상을 덮는다는 서버 검증이 없다. 브랜드 선언은 모든 매장에 실효하지만 notificationStoreIds는 1개 이상이면 되고(operation_standards.py:159-161), 서버는 대상이 현재 매장 집합의 부분집합인지만 확인한다(work_plan_authoring.py:347-348). 따라서 50개 매장에 실효하는 기준을 1개 매장에만 배포 기록으로 남길 수 있고, 나머지 49개 매장은 수신 기록 없이 새 기준으로 세션을 만든다. 작업표의 '받는 매장과 기준 버전·도달 상태 일치'를 서버가 보장하지 않는다.
  5. 개정 재검토에 변경 내용이 없다. 발행된 초안은 수정할 수 없고(work_plan_drafts.py:190-191) 개정은 새 초안으로 시작하며, 이전 발행본과 연결하는 값은 baseVersion 숫자뿐이다(work_plan_drafts.py:121-122). 이전 대비 차이를 서버가 계산하거나 검토 봉인에 넣지 않는다(WorkPlanReview.payload, work_plan_draft.py:331-362에 차이 필드가 없다). 검토자는 무엇이 달라졌는지를 서버 근거 없이 화면 비교에 의존한다. 작업표 문구('개정 재검토 완성')의 해석 여지가 있어 사용자 확인이 필요하다.
  6. 근거 문서와 연결하는 필드가 없다. 작업표 입력의 '근거 문서'에 해당하는 참조가 ManualItemBody(operation_standards.py:48-81)와 초안 body에 없다. 원천 변경 거절은 기준 version CAS로만 대신한다.
  - 확인했으나 공백이 아닌 것: 화면 작성 권한과 API 권한은 같다(owner·hq_admin만, work_plan_drafts.py:38-40). 발행 후 초안 수정은 DB 트리거가 막는다. 발행 후 같은 초안에 대한 review 추가는 앱 코드만 막고(work_plan_authoring.py:504-509) DB는 막지 않지만, publish가 이전 영수증을 그대로 돌려주므로 영향이 없다.

- 첫 반례 시험 후보
  1. test_same_actor_cannot_review_and_publish_own_draft: 한 hq_admin이 초안 생성, review, publish를 모두 하면 지금은 200이지만 403 또는 422여야 한다. 픽스처: test_declaration_inbox_pg.py의 client·HQ, test_hq_work_plan_authoring_pg.py의 _create/_review/_publish, 두 번째 hq_admin 멤버십(test_hq_publication_integrity_pg.py:62-67 방식).
  2. test_direct_template_insert_without_publication_is_not_effective: authenticated 또는 app 역할로 operation_templates 새 버전을 직접 INSERT하거나 POST /v1/operations/templates를 호출한 뒤 effective 읽기가 그 선언을 돌려주면 안 된다. 지금은 돌려준다. 픽스처: test_hq_publication_integrity_pg.py:129-131의 SET LOCAL ROLE authenticated 방식과 hq_sessions 픽스처.
  3. test_publish_rejects_notification_set_not_covering_applicable_stores: 매장 2곳에 해석되는 브랜드 선언에 대상 1곳만 넣으면 거절되어야 한다. 지금은 201이다. 픽스처: STORE_2가 있는 test_operation_session_declaration_pg.py의 hq_sessions.

- 구현 크기: M. 공백 1·2는 review 테이블에 승인 상태 컬럼, 마이그레이션, API 필드, 기존 시험 갱신이 필요하다. 공백 3은 INSERT 정책과 레거시 작성자(bootstrap_standards, 표준 시드, 매장 직접 작성 화면)를 함께 조정해야 해서 가장 위험하다. 공백 4는 S이다.

- 사용자 결정이 필요한가: 예. 질문 한 줄: 'HQ 기준 발행에 작성자와 다른 사람의 승인(2인 승인)을 의무로 할지, 한 사람이 작성·검토·발행해도 되는 소규모 운영을 허용할지, 그리고 매장 관리자의 직접 기준 작성(POST /v1/operations/templates)을 계속 허용할지?'

---

## 2. P71-F046 · 매장 수행·기준 전환·예외·본사 결과

- 현재 구현
  - 있는 것: (a) 배포 수신함과 행위자 귀속 수신 기록이 있다(src/infrastructure/api/declaration_inbox.py:125-236, persistence/declaration_inbox.py:378-454). 수신은 매장·행위자별 불변 기록이며 작업 완료로 읽지 않는다. (b) 세션은 생성 시 선언을 고정한다. 판·digest·snapshot은 DB 트리거가 동결한다(0062:296-310). 진행 중 세션은 새 기준이 발행되어도 바뀌지 않는다(keep). (c) switch는 HQ review·publish에서만 가능하다. 영향받는 모든 적격 세션에 교체 지시, 영향 digest, 사유가 있어야 한다(work_plan_draft.py:293-309, operation_standards.py:179-192). 교체 연결은 DB 트리거가 검토 봉인과 대조한다(0134_hq_session_replacements.sql:51-90). 새 세션은 증빙 없이 생성되어야 한다(0134 require_session_replacement_record, 같은 파일 마지막 절). (d) 증빙 제출은 도메인에서 OPEN·COLLECTING·ASSESSING·EXCEPTION이 아니면 거절한다(domain/entities/operation_session.py:408-414). (e) 예외 사례는 switch 때 함께 취소된다(operation_session_versions.py:115-163, test_hq_session_switch_cases_pg.py).
  - 없는 것: 아래 공백 1~7.

- 작업표 대비 공백
  1. 구·신 기준 혼합이 새 세션 생성 경로에서 가능하다. POST /v1/operations/sessions에서 declarationRef와 expectedContentSha256을 생략하면(두 필드는 선택이며 쌍으로만 요구된다, operation_sessions.py:235-254) `_scheduling_plan`의 레거시 분기가 매장 계층의 지정 버전을 그대로 고른다. 이 분기는 effective_from과 현재 시각을 비교하지 않고, 더 새로운 유효 버전이 있는지도 보지 않는다(operation_sessions.py:1436-1446). 따라서 v2가 이미 유효한데 v1로 새 세션을 만들 수 있고, 아직 시행 전인 미래 버전으로도 만들 수 있다. 명시 참조 경로는 이를 막는다(operation_sessions.py:1447-1461, test_operation_session_declaration_pg.py:258-270). 레거시 분기에 대한 반례 시험은 없고, 레거시 경로를 허용하는 시험만 있다(같은 파일 303-310, 274-286).
  2. 미도달 완료를 구별할 수 없다. 세션 생성·시작·증빙·종료 어느 경로도 배포 대상 또는 수신 기록을 조회하지 않는다. operation_sessions.py에는 declaration_acknowledgements, declaration_distribution_targets, reached_at 참조가 없다(src 전체 검색에서 수신 관련 접근은 persistence/declaration_inbox.py와 declaration_distributions.py뿐이다). 설계 의도(배포 대상은 적용 대상이 아니다)는 시험 test_effective_brand_inherits_without_any_notification_target(test_operation_effective_declaration_pg.py:45)이 고정한다. 그러나 그 결과 수신하지 않은 매장·직원이 새 기준으로 점검을 완료해도 완료 기록에 '미도달 상태 수행' 표시가 없다.
  3. 수신 단위가 매장이다. receiptState는 매장당 1개이며 같은 매장에서 아무나 1명이 확인하면 confirmed가 된다(persistence/declaration_inbox.py:235-247). 해당 세션 항목의 담당 직원이 확인했는지는 알 수 없다. 작업표의 '직원 수신' 단위와 어긋난다.
  4. 본사 결과가 수신 현황까지만 있다. 배포 목록은 대상 수, 확인 수, 미확인 수만 준다(persistence/declaration_inbox.py:268-312). 배포 버전별·매장별 세션 수행 결과(완료, 진행, 예외, 교체됨, 미수신)를 읽는 경로가 없다. 화면 문구도 '수행 결과와 기준 승인 상태는 별도로 관리합니다'라고만 말한다(web/components/OperationDistributionInbox.tsx:189). 세션 목록은 매장 하나씩만 조회되고 요약에 templateVersion·declaration 정보가 없다(operation_sessions.py:79-101, 487-512). 따라서 '다매장 결과'와 '구·신 기준 혼합' 모두 본사 화면에서 확인할 수 없다.
  5. keep/switch 선택이 매장에 보이지 않는다. 배포 헤더에 inFlightPolicy가 없고(declaration_inbox.py:37-49, persistence/declaration_inbox.py:99-113), 세션 상세에도 '더 새로운 유효 기준이 있다'는 표시가 없다(OperationSessionDTO, operation_sessions.py:425-449). 교체된 세션은 transitions로 보이지만 유지된(keep) 세션은 구 기준으로 진행된다는 사실이 직원·관리자에게 표시되지 않는다.
  6. 취소된 세션이 목록에서 진행 중으로 보인다. 목록의 briefingProjection은 closed가 아니면 suppressed_in_progress이므로 cancelled도 그렇게 표시된다(operation_sessions.py:1827-1833). 교체 관계(transitions)는 목록에 없다.
  7. 비사진 증빙의 시각·해시를 클라이언트가 정한다. check, text, acknowledgment 증빙은 observedAt과 contentSha256을 요청 본문 그대로 쓰며, 미래 시각만 거절한다(operation_sessions.py:1991-1996). 세션 시작·영업일 하한이 없다. 사진 증빙만 서버가 보관한 사진에 결속한다(1997-2030). 이는 4절 공백 2건과 직접 연결된다.
  - 확인했으나 공백이 아닌 것: 무단 switch는 HQ 경로 밖에서 API로 만들 수 없다. 세션 취소 호출은 operation_session_versions.py:180 한 곳이며 repo에 다른 cancel 사용처가 없다(검색 결과 도메인 정의 외에는 알림 미리보기의 상태 확인뿐). 다만 DB 정책은 owner·hq_admin·store_manager의 직접 UPDATE를 허용하고 전이표도 모든 진행 상태에서 cancelled를 허용한다(0062:299-318, 520-546). 따라서 API가 아닌 raw SQL이나 Data API로는 교체 기록 없이 세션을 취소할 수 있다(공백 8).
  8. (공백 7의 연장) raw SQL 또는 Data API로 교체 연결 없는 세션 취소가 가능하다. 취소만으로는 새 기준이 적용되지 않으므로 무단 switch가 완성되지는 않지만, 진행 중 업무가 감사 기록 없이 사라진다.

- 첫 반례 시험 후보
  1. test_legacy_schedule_without_declaration_ref_rejects_superseded_or_future_store_version: 매장 기준 v1과 v2(둘 다 유효)를 심고, declarationRef 없이 templateVersion=1로 POST하면 409여야 한다. 지금은 201이다. 미래 효력 v2에 대해서도 같다. 픽스처: test_operation_session_declaration_pg.py의 hq_sessions, plant, payload, `replace(declaration, version=2, effective_from=NOW)`.
  2. test_result_read_model_flags_completion_without_receipt: 새 조회(예: GET /v1/operations/distributions/{id}/results)가 대상 매장별 receiptState와 해당 버전 세션의 lifecycle 집계를 함께 주고, 수신 미확인 매장의 종료 세션을 completedWithoutReceipt로 표시해야 한다. 지금은 경로가 없어 404이다. 픽스처: test_declaration_inbox_pg.py의 _distribution, hq_sessions의 세션 생성, 한 매장만 수신.
  3. test_session_summary_exposes_pinned_version_and_superseded_flag: keep으로 발행한 뒤 구 세션의 목록·상세에 pinnedDeclarationRef와 supersededBy가 있어야 한다. 지금은 없다. 픽스처: test_hq_session_switch_pg.py의 _published, _schedule, _keep.

- 구현 크기: L. 근거: (a) 레거시 분기 강화는 S이지만 레거시 호출자(web, 시드, e2e)를 확인해야 한다. (b) 본사 결과 조회는 새 SQL과 DTO와 화면이 필요한 M~L이다. (c) 직원 단위 수신은 새 테이블 또는 기존 수신 기록과 세션 항목의 결합 규칙이 필요하다. (d) 증빙 DB 가드(4절)는 마이그레이션과 기존 시험 보정이 필요한 M이다.

- 사용자 결정이 필요한가: 예. 질문 한 줄: '수신을 확인하지 않은 매장·직원이 새 기준으로 점검을 시작하거나 완료할 수 있게 둘지(허용하고 본사 결과에 미확인 수행으로 표시), 아니면 수신 확인 전에는 시작 또는 완료를 막을지?' 현재 설계는 허용 쪽이다(test_operation_effective_declaration_pg.py:45).

---

## 3. view-046.edge 항목별 대조표

| edge 항목 | 코드 | 시험 | 판정 |
|---|---|---|---|
| 구·신 기준 혼합 (진행 세션 보호) | 세션 판은 DB 트리거가 동결한다(0062:296-310). 교체는 HQ review·publish로만 일어난다(operation_session_versions.py:166-240) | keep 시 기존 세션 유지(test_hq_work_plan_authoring_pg.py:595), switch 시 이전 세션 취소·새 세션 생성(test_hq_session_switch_pg.py:149-250) | 진행 세션 보호는 충족 |
| 구·신 기준 혼합 (새 세션 생성) | 레거시 분기가 효력과 최신 여부를 보지 않는다(operation_sessions.py:1436-1446) | 반례 시험 없음 | 공백 1 |
| 구·신 기준 혼합 (표시) | 목록·배포 헤더·세션 상세에 keep 여부와 더 새로운 기준 표시가 없다 | 없음 | 공백 4·5·6 |
| 미도달 완료 | 완료 경로가 수신 기록을 보지 않고, 본사 결과가 수신 현황까지만 있다 | 배포와 수행을 분리한다는 시험만 있다 | 공백 2·3·4 |
| 무단 switch 방지 (API) | 검토 봉인의 영향 digest, 모든 적격 세션 교체, 사유, 교체 연결 트리거 | test_hq_session_switch_pg.py:212, 348, 381, test_hq_replacement_publication_binding_pg.py:60 | 충족 |
| 무단 switch 방지 (DB 직접 취소) | owner·hq_admin·store_manager의 UPDATE와 전이표가 cancelled를 허용 | 없음 | 공백 8 |

## 4. 알려진 시험 공백 2건 판단

### (1) 취소된 옛 세션에 HTTP로 증빙을 제출하는 경우 — 코드는 막지만 시험이 없다
- 경로: POST evidence → submit_evidence(operation_sessions.py:2032) → 세션을 FOR UPDATE로 읽는다 → expectedVersion이 현재 버전(취소로 +1)과 같아야 한다 → `_evidence_facts`·`_validate_consent`(쓰기 없음) → OperationSession.record_result가 CANCELLED이므로 IllegalTransition을 던진다(domain/entities/operation_session.py:408-414). translate가 이를 409 operation_session_conflict로 바꾼다(operation_sessions.py:2620). 증빙 INSERT는 record_result 뒤에 있으므로(2110) 아무것도 기록되지 않는다.
- 2차 방어: 같은 요청이 item UPDATE를 하면 DB 트리거가 종료 상태 세션 항목 변경을 거절한다(0062:366-370). 스태프 UPDATE 정책도 cancelled를 막는다(0062:544).
- 남은 위험: 증빙 INSERT 자체에는 세션 상태 조건이 없다. 정책(0062:588-604)과 트리거(0344 require_stored_photo_evidence)가 모두 세션 lifecycle을 보지 않는다. 따라서 API 밖(raw SQL, Data API)에서 취소 또는 종료된 세션에 증빙 행만 INSERT하는 것은 막히지 않는다. 항목 UPDATE는 트리거가 막으므로 완료 상태로는 못 바꾼다.
- 시험 상태: 취소·종료 세션에 증빙을 내는 시험이 repo에 없다(test/integration/test_operation_session*.py, test_hq_session_switch*.py, test/security/test_operation_evidence_scope.py 검색). HTTP 경로는 특성화 시험(통과 예상)으로, DB 경로는 반례 시험(실패 예상)으로 추가해야 한다.
- 보완 설계: BEFORE INSERT ON operation_item_evidence 트리거에서 부모 세션이 closed·cancelled이면 거절한다.

### (2) 원시 SQL로 옛 세션 증빙을 새 세션에 복사하는 경우 — 사진은 막히고 사진 외 증빙은 막히지 않는다
- 사진 증빙: 막힌다. operation_item_evidence에 UNIQUE(tenant_id, evidence_ref)가 있고(0062:168), 사진은 evidence_ref가 저장된 manual_check와 해시·촬영 시각·제출자까지 일치해야 한다(0344 트리거). 같은 사진을 새 세션에 붙이려면 같은 evidence_ref가 필요하므로 중복 위반이 난다.
- 사진 외 증빙(check, text, acknowledgment): 막히지 않는다. evidence_ref는 형식만 맞으면 되는 불투명 문자열이어서 새 참조로 같은 content_sha256·observed_at을 INSERT할 수 있다. RLS는 submitted_by가 호출자 본인이고 관리자 역할이거나 담당 직원이면 허용한다(0062:588-604). 이후 항목을 done으로 올릴 때 트리거는 증빙 개수와 수락 증빙 존재만 보므로(0062:405-430) 통과한다.
- 교체 세션의 '증빙 없음' 불변식은 세션 INSERT가 커밋되는 시점에만 지연 제약 트리거로 검사한다(0134 require_session_replacement_record, AFTER INSERT ON operation_sessions, DEFERRABLE INITIALLY DEFERRED). 따라서 같은 트랜잭션 안에서 세션과 증빙을 함께 넣으면 막히지만, 커밋 후 별도 트랜잭션의 복사는 검사되지 않는다.
- 시험 상태: test_hq_session_switch_pg.py:234-252, 312-315는 게시 코드가 증빙을 복사하지 않는다는 것만 확인한다. 복사 시도를 거절하는 시험은 없다.
- 이 위험은 raw SQL에만 있지 않다. 공백 7처럼 HTTP에서도 비사진 증빙의 observedAt·contentSha256을 클라이언트가 정하므로, 세션 시작 이전 시각과 옛 해시로 같은 증빙을 새 세션에 제출할 수 있다. 서버가 막지 못하는 것은 '이 증빙이 이 세션 시작 이후에 만들어졌다'는 사실이다.
- 보완 설계: (a) 후속 세션(predecessor_session_id가 있는 세션)에는 선행 세션 증빙과 같은 content_sha256을 가진 증빙 INSERT를 트리거로 거절한다. (b) 모든 종류 증빙에서 observed_at이 세션 생성 시각(또는 영업일 시작) 이후여야 한다는 DB 제약을 둔다. (b)는 사진 외 증빙의 현장 시각 입력 방식과 충돌할 수 있어 결정이 필요하다.

---

## 5. 권장 구현 순서

1. F046 공백 1(레거시 분기 강화)과 4절 (1) 특성화 시험. 범위가 작고 다른 작업과 독립적이다. 먼저 레거시 호출자(web/lib/operation-routes.ts, e2e, 시드)에서 declarationRef 생략 호출을 조사한다.
2. 4절 DB 증빙 가드(종료 세션 거절, 후속 세션 중복 해시 거절). 한 마이그레이션으로 묶는다. 기존 시험 중 종료 세션 뒤 증빙을 INSERT하는 시험이 있는지 먼저 확인한다.
3. F045 공백 4(수신 대상 포괄성)와 공백 3(검토 없는 실효 경로 처리). 공백 3은 사용자 결정(매장 직접 작성 허용 여부) 후에 한다.
4. F045 공백 1·2(검토자 분리, 승인 기록). 사용자 결정 후 review 테이블 확장과 API 변경을 한다.
5. F046 공백 2·3·4·5·6(본사 결과 조회, 세션 요약의 고정 버전·superseded 표시, 직원 단위 수신). 3~4 이후에 한다. 새 읽기 모델이므로 F045 발행 영수증 형식이 확정된 뒤가 안전하다.

## 6. 같은 파일을 건드리는 충돌 지점

- src/infrastructure/api/operation_sessions.py: F046 공백 1(`_scheduling_plan`), 공백 4·5·6(`_SESSION_LIST_SQL`, `OperationSessionSummaryDTO`, `OperationSessionDTO`), 공백 7(`_evidence_facts`), F045 공백 3(`create_template`)이 모두 이 2,900줄 파일에 있다. 한 작업자가 순서대로 처리하거나, 파일 단위 잠금이 필요하다.
- src/infrastructure/persistence/work_plan_authoring.py: F045 공백 1·2·4(review·publish)와 F046의 영수증·교체 흐름(publish가 replace_reviewed_sessions를 호출)이 같은 publish 트랜잭션에 있다. 영수증 JSON(receipt) 필드를 바꾸면 publication 복원 시험(test_hq_work_plan_authoring_pg.py:709)과 웹 파서(web/lib/operation-standards.ts)가 함께 바뀐다.
- src/infrastructure/persistence/migrations: F045(승인 컬럼)와 F046(증빙 트리거)이 각각 새 번호를 쓴다. 번호 충돌을 피하려면 한 쪽이 먼저 번호를 예약한다. 0344 이후 번호를 쓴다(다른 R4 조사와도 번호가 겹치지 않도록 확인).
- src/infrastructure/persistence/declaration_inbox.py 와 src/infrastructure/api/declaration_inbox.py: F046 공백 3·4·5(직원 단위 수신, 결과 조회, inFlightPolicy 노출)가 수정한다. F045가 배포 헤더 형식(declaration_distributions)을 바꾸면 여기와 web/lib/operation-distributions.ts가 영향을 받는다.
- test/integration/test_hq_session_switch_pg.py 와 test_hq_work_plan_authoring_pg.py: F045·F046 시험이 같은 헬퍼(_published, _schedule, _keep, _create, _review, _publish)를 공유한다. 헬퍼 서명을 바꾸면 두 기능의 시험이 동시에 깨진다.
- web/components/OperationStandardsAuthor.tsx 와 OperationDistributionInbox.tsx: F045 승인 단계 UI와 F046 결과 UI가 별개 파일이지만 web/lib/operation-standards.ts, web/lib/operation-distributions.ts 의 파서를 공유한다. 서비스 결과에 필드를 추가하면 응답 모델이 extra="forbid"이므로(declaration_inbox.py:34, operation_standards.py:44) 서비스 결과가 model_validate에서 거절된다. 따라서 응답 모델, 서비스, 웹 파서를 같은 변경에서 함께 갱신해야 한다.
