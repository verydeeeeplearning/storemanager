# R4 고객 단계 정찰 보고서 (customer)

상태: 완료 (F035~F038, 권장 순서, 충돌 지점). 읽기 전용 조사이며 소스·시험·마이그레이션을 수정하지 않았다. 작업 트리는 C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저 (브랜치 codex/plan71-handoff-20261017)이다. 시험·서버·DB는 실행하지 않았고 모든 근거는 정적 확인이다.

범위 정의: R4-고객 = 예약 자원 원장, 실제 채널, 고객 조치·회신·재개 (docs/release/plan71/AUTONOMOUS_REDESIGN_EXECUTION_20261015.md:242). 연결 인수는 SEAM-06(F035→F037→F038, '미해결 고객에게 캠페인·중복 연락', docs/design/store-os-autonomous-feature-contracts-20261015.md:687)이다.

## 절 목록
- P71-F035 문의 분류·응답 준비·후속 : 완료
- P71-F036 예약·변경·취소·노쇼·재예약 : 완료
- P71-F037 리뷰 답변·불만 회복·고객 확인 : 완료
- P71-F038 단골·재방문·갱신 캠페인 : 완료
- 권장 구현 순서 / 같은 파일 충돌 지점 : 완료

## 사전 확인 (4개 기능 공통)
- 10월 10일 A단계 조사(docs/release/plan71/astage/astage-commerce-20261010.md:102-208)는 옛 줄 번호를 쓴다. 이 보고서는 현재 트리에서 다시 확인한 줄만 근거로 쓴다. 약어: CC = src/infrastructure/api/customer_cases.py, CCE = src/domain/entities/customer_case.py, CCU = src/application/use_cases/customer_cases.py, REPO = src/infrastructure/persistence/customer_case_repository.py, GR = src/infrastructure/api/growth.py.
- 이미 반영된 것: 재오픈 신호의 서버 유도(CC:931-972, CCE:446-494), 응답 기록 시 waiting_customer 전이(CC:917-927), 답변류 종결에 마지막 응답 뒤 고객 회신 요구(CCE:872-876). 근거는 docs/release/plan71/stream-reports/stream-customer-20261010.md이다.
- 네이티브 매니저 Agent의 고객 도구는 0개이다. src/infrastructure/agents 아래에서 customer를 검색한 결과가 standard_judge.py의 주석 한 줄뿐이고 tools 디렉터리에 고객·예약·캠페인 도구가 없다(도구 목록: manager_inventory.py, manager_staff_contact.py, manager_case_followups.py 등). 따라서 R4-고객의 '고객 조치·회신·재개'는 API만 있고 Agent가 부르는 경로가 없다. R3-B의 manager_inventory.py와 skills/manager/inventory-fulfillment 구조가 따를 선례이다.

### P71-F035 · 문의 분류·응답 준비·후속
- 현재 구현: 수기 접수·목록·상세·사실 요청/응답·초안·수기 게시 진술·회신(재오픈)·종결 API가 있고 원장(0055_customer_cases.sql)은 append-only 트리거와 상태 전이 트리거를 갖는다(0055:170-278, CC:1049-1204). 접수와 전이는 manager_cases에 투영한다(CC:604-649, CC:698-703). 자동 인입 채널, 분류 계산, 답변 생성, 공급자 발송은 없다(CC:1 머리 주석 '발송 없음').
- 작업표 대비 공백:
  1. 분류를 서버가 하지 않는다. case_type, severity, sensitivity, sla_due_at, occurred_at, customer_subject_ref, order_or_reservation_refs를 모두 요청 본문이 정한다(CC:118-141, CC:670-691). 서버는 값의 존재만 검사한다. sensitivity는 저장 외에 분기에 쓰이지 않는다(CCE, CC, CCU 어디에도 sensitivity 조건문이 없다. grep 결과 CC:132·306·370·687과 CCE:253·278 선언·전달뿐). 즉 'high' 민감 사건도 일반 사건과 같은 경로로 게시된다. 클라이언트가 권한 필드를 정하는 결함(1번)과 읽기만 있는 필드(2번)에 해당한다.
  2. 초안의 사실 대조가 없다. factual_claim_refs, policy_warnings, body_sha256은 모두 클라이언트 값이고(CC:144-155), draft()는 이 참조가 해당 사건의 사실 응답에 있는지 검사하지 않는다(CC:708-762). preview_hash도 클라이언트가 보낸 body_sha256으로 계산해 본문과 해시가 맞는지 서버가 모른다(CC:732-742). 사실 요청이 응답 없이 열려 있어도 facts_requested→draft_ready가 허용된다(CCE:362-368). 작업표 edge '허위 답변 방지'를 도달할 수 없다.
  3. 승인 단계에 쓰는 곳이 없다. awaiting_response_approval 상태는 DB·도메인에 있으나 이 상태로 보내는 코드가 없고(grep: src에서 AWAITING_RESPONSE_APPROVAL은 CCE뿐), draft_ready에서 곧바로 published_manually_attested로 간다(CCE:369-375, CC:895-929). 게시 진술은 초안 판 번호가 존재하는지만 본다(CCE:754-766). 게시 채널이 초안 채널과 같은지, 초안의 policy_warnings가 비었는지, 승인 레코드가 있는지 검사하지 않는다. '정확한 승인' 효과 계약과 어긋난다.
  4. 공급자 영수증 경로가 없다. record_provider_publish_receipt는 도메인에만 있고(CCE:769-802) API·유스케이스 호출이 없으며 connector_ref는 쓰는 곳이 없다(REPO가 읽고 쓰기만 하고 입력은 항상 None: CCU:60-86에 인자 없음). publish_provider_accepted/delivered 상태, customer_case_provider_receipts, connectorState 'configured'는 도달 불가이다(읽기만 있는 상태, 2번). 실제 채널(스마트스토어 문의 등)은 미정이므로 이 공백은 외부 조건이 있으나, 채널 포트와 영수증 기록 배선은 시험 adapter로 먼저 만들 수 있다.
  5. 고객 회신 뒤 종결이 새 회신에 답했는지 확인하지 않는다. reopened→triaged→resolved가 허용되고(CCE:407-414, 354-361), 답변류 종결 조건은 '마지막 응답 뒤 고객 회신이 존재한다'뿐이다(CCE:453-467, 872-876). 그래서 고객이 다시 쓴 뒤 새 응답 없이 'answered'로 종결할 수 있다(이전 게시 진술과 새 회신이 모두 있으므로 통과). 작업표 AR-F035-E의 '원장만 종결·새 회신' 장면이 거짓 해결로 통과한다.
  6. 후속 시한이 읽기만 있다. customer_case_resolutions.follow_up_at은 도메인·DTO·DB에 있으나 ResolveBody에 입력 필드가 없고(CC:212-217) 아무 코드도 값을 쓰지 않는다(grep follow_up_at: CC:289·493 읽기뿐, CCU의 close_customer_case가 follow_up_at을 만들지 않음 CCU:255-262). sla_due_at 초과를 감시하는 worker도 없다(src/infrastructure/runtime에 customer_case 참조 0건). 따라서 '후속'은 사람 기억에 달려 있다.
  7. 초안 채널 검사가 내부 채널을 허용한다. 초안 채널은 channel_refs 또는 모든 상호작용의 채널이면 통과하는데(CC:719-722), 상호작용 채널에는 internal_fact_request:staff 같은 내부 채널이 포함된다. 도메인에는 _is_customer_channel이 있으나(CCE:424-431) draft()는 쓰지 않는다. 내부 사실 확인 채널로 고객 응답 초안을 저장할 수 있다.
  8. system 사실 요청은 응답 경로가 없다. 요청은 requested_from='system'을 받지만(CC:158-165) 응답 API는 PermissionDenied로 막는다(CC:857-858). system 응답자가 없으므로 이 요청은 영구히 열려 있다(읽기만 있는 상태).
  9. 접수 중복 제거가 외부 메시지 id가 있을 때만 된다(REPO create: external_message_id None이면 검사 없음). id 없는 수기 접수는 같은 문의가 다중 사건이 된다. 작업표 edge '중복 채널'이 닿지 않는다.
  10. 플랫폼 support와의 혼동 방지는 이름·주석뿐이다. /support(web/app/support/page.tsx)와 /v1/inquiries(src/infrastructure/api/internal_operations.py:4702-4800, 테이블 inquiry_threads)는 점주→본사·플랫폼 문의이고 고객 문의가 아니다. 두 경로를 구분하는 시험이 없다(A단계 평가 공백 그대로).
  11-1. 네이티브 매니저의 업무 경로에 고객 사건이 없다. MANAGER_WORKLOAD_ROUTES가 F03, F05, F06, F07만 등록하고(src/domain/services/manager_workload_catalog.py:16-24) 결과 사실도 네 종류뿐이다(:26-31). F08은 경로·컨텍스트 도구·결과 사실이 없어 고객 사건이 접수돼도 Agent가 깨어나 처리하는 경로가 없다. 후속 확인 예약 도구 schedule_check(src/infrastructure/agents/tools/manager_case_followups.py:37)는 이미 있어 SLA·고객 확인 대기 시한에 재사용할 수 있다(별도 SLA worker를 새로 만들 필요가 줄어든다).
  11. 최소 자료 초과: 본문은 redacted: 참조만 받고 원문은 quarantine 참조로 쓰기 전용이라(0055:155-168, 332) 구조적으로 안전하다. 다만 customer_subject_ref와 order_or_reservation_refs는 형식 제한이 없는 자유 문자열이고(CC:133-138) 같은 매장의 실재 고객·주문인지 확인하지 않아 서로 다른 매장의 참조나 개인 식별 문자열이 들어갈 수 있다(2번 아님, 1번 유형).
- 첫 반례 시험 후보:
  1. test_resolving_after_a_new_customer_reply_without_a_new_response_is_refused: 접수→초안→게시 진술(waiting_customer)→고객 회신(reopened)→triaged→answered 종결이 422여야 한다. 지금은 통과한다(공백 5). 픽스처는 test_customer_case_api_pg.py:92-270의 흐름과 _seed(:25-60)로 충분하다. 사건 상태 전이에 triaged 단계가 필요하므로 사실 요청·응답 한 쌍을 더한다.
  2. test_draft_citing_a_fact_that_no_response_in_the_case_supports_is_refused_or_warned: factualClaimRefs=['fact:invented'] 초안이 422 또는 policy_warnings에 'unsupported_claim'이어야 한다. 지금은 그대로 draft_ready가 된다(공백 2).
  3. test_manual_publish_requires_the_approved_draft_channel_and_clean_warnings: policyWarnings가 있는 초안이나 다른 채널로 게시 진술을 보내면 거절이어야 한다. 지금은 통과한다(공백 3). 같은 파일에 추가하고 별도 픽스처는 필요 없다.
- 구현 크기: L. 서버 분류·사실 대조·승인 전이·후속 시한·sla 감시 worker·영수증 배선·native 도구·UI가 한꺼번에 필요하다. 다만 공백 5·2·3·7은 각각 S(CCE·CC 소수정+시험)이며 먼저 떼어 낼 수 있다. 마이그레이션이 필요한 것은 follow-up/SLA(공백 6)와 서버 분류 결과 저장 정도이다(0345 이후 번호는 R3-B와 충돌 확인 필요).
- 사용자 결정이 필요한가: 예. 질문: 사실 대조가 어긋난 초안을 거절(422)할지, 경고를 붙여 점주가 최종 판단하게 할지 정해 주십시오. (보조 결정: 답변류 종결 시 점주 단독 종결을 허용할 사건 유형이 있는지는 stream-customer-20261010.md '미완료·위험 1'이 이미 열어 둔 질문이다.)

### P71-F036 · 예약·변경·취소·노쇼·재예약
- 현재 구현: 예약 원장은 없다. 예약 표·상태·수용량·공급자 연동이 src, migrations, web 어디에도 없다. grep 'booking|bookable|resource_slot'은 migrations와 web에서 web/lib/ops-deep.ts:199의 근무 중복 배정 라벨뿐이고, src의 'reservation'은 모두 재고 예약(0318_p71_physical_stock_reservations.sql)·모델 예산·게시 예약이다. 유일한 접점은 고객 사건의 문자열 배열 order_or_reservation_refs(0055:13, CC:136-138)이며 형식·존재·상태 검증이 없다. 최신 migration은 0344이다(src/infrastructure/persistence/migrations).
- 작업표 대비 공백:
  1. 예약 자원 원장이 전혀 없다. 후보/확정/취소/재예약 상태, version, 슬롯·수용량, hold 만료, 이벤트 원장이 모두 새 계약이다(작업표 '예약 typed계약'). 읽는 곳도 쓰는 곳도 없다.
  2. 이중 확정 방지 불변식을 걸 자리가 없다. DB 수준 수용량 제약이 필요하다. 선례는 재고의 inventory_reservation_capacity 트리거(0318:149)이며, 시간 구간 겹침을 막는 EXCLUDE 제약은 이 레포에서 쓰인 적이 없다(grep 'EXCLUDE USING|btree_gist' 결과 0건). 4번 유형(트리거 없이 다른 작성자가 우회)을 처음부터 막으려면 DB 트리거 또는 EXCLUDE로 설계해야 한다.
  3. 취소 후 옛 안내 차단이 없다. 고객 안내는 F035 초안·게시 진술인데(CC:895-929, CCE:746-766) 게시 진술 앞에 예약 상태를 확인하는 조건이 없다. 작업표 edge '취소 직전 안내'의 반례가 아직 만들어질 수 없다.
  4. 노쇼는 추정이 아니라 사람이 기록한 사실이어야 한다(docs/design/agent-manager-smb-expansion.md:56, '고객 회신과 예약 시스템 상태가 모두 확인돼야 예약 확정으로 표시'). 이를 강제할 상태·입력이 없다.
  5. 예약 원천이 정해지지 않았다. 사용자 결정 기록은 '예약 원천은 수기 입력과 파일 가져오기로 F036의 상태 계약을 먼저 검증하고 네이버 예약 연동은 전제로 하지 않음'이다(docs/release/plan71/backlog/integration-backlog-20261010.md:58,68, docs/release/plan71/runs/c11-external-conditions-20261010.md:222). 파일 가져오기는 F050(원본→preview→승인 배치) 계약에 달려 있고 그 구현은 sales CSV 한정이다(migrations 0254~0256).
  6. 고객 사건과 예약의 연결이 불투명 참조이다. order_or_reservation_refs는 booking:<uuid> 형식이나 매장 소속을 확인하지 않는다(CC:136-138). 이 배열은 추가만 가능하다(0055:193-197).
  7. 화면·BFF·Agent 도구가 없다. 접수 폼에 예약 입력 칸이 없고(web/lib/customer-intake.ts) 예약 목록·상세가 없으며 native 도구도 없다. 새 라우트는 등록부 넷(feature_flags, BFF 경로 센서, screens.manifest, OpenAPI 생성물)을 지난다(메모리 '새 라우트는 등록부 넷을 지난다').
- 첫 반례 시험 후보(전부 계약이 생긴 뒤에만 쓸 수 있다. 지금은 실패 이전에 대상 자체가 없다):
  1. test_last_seat_is_confirmed_exactly_once_under_concurrent_confirms: 수용량 1의 슬롯에 후보 2건을 동시에 확정하면 하나는 409여야 한다. 픽스처는 두 DB 연결(threading)과 슬롯 1개, 후보 2건이다. 실패해야 하는 이유는 trigger/EXCLUDE 또는 CAS가 없으면 둘 다 확정되기 때문이다.
  2. test_guidance_for_a_cancelled_booking_is_refused_at_manual_publish: 예약 취소 뒤 그 예약에 연결된 초안의 게시 진술이 거절이어야 한다. 지금은 대상 자체가 없다.
  3. test_no_show_is_only_recorded_from_a_human_attestation_after_slot_end: 슬롯 종료 전 노쇼 기록과 근거 없는 노쇼 기록이 거절이어야 한다.
- 구현 크기: L. 새 마이그레이션(bookings, booking_events, 슬롯/자원, hold 만료, 이중 확정 제약), 도메인·유스케이스·API·등록부 넷·OpenAPI 생성물·BFF·화면·native 도구가 새로 필요하다. 수기 입력 원장 본체만이면 M(1~2일)이지만 R4 범위의 '예약 경합·고객 종결 AR'까지 포함하면 3일 이상이다.
- 사용자 결정이 필요한가: 예. 질문: 예약의 자원 단위를 무엇으로 시작할지 정해 주십시오(시간 슬롯 하나의 정원형, 좌석·테이블 단위, 담당자/룸 단위 중 하나. 업종별 동적 자원이 철학상 목표이므로 '정원형 슬롯 + 업장이 정의하는 자원 이름'으로 시작해도 되는지 확인이 필요합니다). 예약금·환불은 별도 효과 계약이라 이번 범위에서 제외해도 되는지도 함께 확인이 필요합니다.
- 설계 선례(재사용 후보): 재고 실물 예약 inventory_reservations/inventory_reservation_events(0318_p71_physical_stock_reservations.sql)가 hold(만료 최대 14일)·release·consume 이벤트, DB 트리거의 수용량 검사(:149), 쓰기 주체 검사(app.current_actor_id, app.manager_conversation_member, :181-)를 이미 갖는다. 예약 원장은 이 모양(hold 만료·이벤트 원장·트리거가 계산하는 허용량)을 따르면 4번 유형(우회 가능한 불변식)을 처음부터 피한다.

### P71-F037 · 리뷰 답변·불만 회복·고객 확인
- 현재 구현: 리뷰는 두 길로 들어온다. 인증 점주 호출 POST /v1/growth/reviews(GR:2792-2799, 서비스 GR:759-807)와 서명 웹훅(src/infrastructure/api/review_webhooks.py:102). 답변 초안은 POST /v1/growth/reviews/{id}/draft-reply(GR:2810-2822)가 별점 3구간 고정 문장에 어조·서명을 붙여 review_replies에 'draft'로 저장한다(GR:823-859, src/domain/entities/phase2_growth.py:76-93). 불만 회복 사건은 F035의 review_issue 사건이 맡으며 둘은 연결되지 않는다. 외부 게시용 승인·게시 상태기계(src/domain/entities/channel_publication.py, src/application/use_cases/channel_publishing.py)와 포트·대역(src/infrastructure/drivers/channel_publishing_stub.py)이 있으나 영속 저장소와 라우트가 없다.
- 작업표 대비 공백:
  1. 리뷰와 고객 사건이 연결되지 않는다. review_webhooks.py와 GR에 customer_case를 만드는 코드가 없고, GR의 customer_cases 참조는 최근 30일 review_issue 건수를 세는 읽기 한 곳뿐이다(GR:1380-1388). 사건은 점주가 수기로 접수해야 하고 접수 때 sourceRef를 문자열로 적는다(CC:118-122). 같은 리뷰의 중복 사건을 막는 키도 없다(외부 메시지 id를 점주가 넣을 때만 중복 제거, REPO create). view-037.normal의 첫 단계가 닿지 않는다.
  2. 답변이 리뷰 내용을 읽지 않는다. render_review_reply는 rating만 본다(phase2_growth.py:81-93). 5점인데 내용이 불만인 리뷰, 1점인데 칭찬인 리뷰에 같은 상용구가 나간다(작업표 AR-F037-E 별점·내용 불일치). 어조 문자열이 답변 본문 앞에 그대로 붙는다(phase2_growth.py:88-93의 f-string). 호출마다 새 초안 행이 생기고 판 번호·멱등 키가 없다(GR:841-855).
  3. 두 초안 체계가 병존한다. review_replies(상태는 'draft'만 쓰고 published_at을 쓰는 코드가 없다: src에서 review_replies를 쓰는 곳은 GR:846 INSERT뿐)와 customer_case_drafts(판 번호·preview_hash 있음). 어느 쪽이 승인·게시의 원천(content_ref)인지가 미결이다(stream-l5social-20261010.md:105).
  4. 승인→게시 경로가 영속·배선되지 않았다. ChannelPublishing은 PublicationLedgerPort·ContentSourcePort·PublishingConnectionPort·토큰 금고를 받는데 구현이 시험 대역뿐이고(grep: src의 구현은 channel_publishing_stub.py), 게시/승인 표를 만드는 migration이 없으며(CREATE TABLE ... publication은 hq/agent 계열뿐) API 라우트도 없다. '승인한 본문만 게시, 승인 뒤 변경은 재승인'은 메모리 대역에서만 성립한다. 실제 Google 호출은 외부 조건(Google Business Profile OAuth·승인, implementation-status.json F037 external_condition)이며 네이버·카카오맵·배민은 공식 답글 API가 없어 사람 게시이다.
  5. 미승인 보상 차단이 코드에 없다. 환불·교체 종결(refunded_manually, replaced_manually)은 게시 진술과 고객 회신만 있으면 된다. CompletionContract에 required_approvals를 넣지 않고 approvals 인자는 항상 비어 있다(CC:996-1000, CCE:805-831, 845-875). 종결의 factRefs는 클라이언트 문자열이며 그대로 관리자 Case 이벤트의 evidence_refs에 기록된다(CC:1000, 1010). 조치(무엇을 얼마나 했는지) 원장이 없어 '조치 결과 확인'은 사유 코드 한 줄이다.
  6. 리뷰 수정·재수신이 이전 본문을 지운다. 수기 수집과 웹훅 모두 같은 source_row_id에 DO UPDATE SET body=…로 덮어쓴다(GR:782-790, review_webhooks.py:285-288). 리뷰 revision 표가 없어 '리뷰 수정·중복·비공개 전환·불만 재발 시 새 검토'에서 이전 초안·조치가 어느 본문에 대한 것인지 알 수 없다.
  7. 공개 답변의 개인정보 제외를 강제하는 경계가 없다. 지금은 상용구라 우연히 안전하지만 tone·signature는 300자 자유 문자열이고(GR:174-178) 답변이 리뷰·사실을 읽도록 고치는 순간 개인정보가 공개 문안에 들어갈 수 있다. 공개 게시 경계에 개인정보 검사가 없다(redacted_summaries 저장소 0078은 사건 본문 참조용이다).
  8. 고객 확인 전 종결 방지는 F035에서 반영됐으나 우회가 있다. F035 공백 5와 같은 뿌리로, 새 고객 회신 뒤 새 응답 없이 종결된다. 또한 공개 리뷰 답글처럼 고객이 다시 쓰지 않는 사건은 no_response로만 닫히는데 대기 최소 시간이 없어 게시 직후 같은 날 종결이 통과한다(test_customer_case_api_pg.py:166, 190의 흐름이 같은 날 11:00 게시, 12:00 no_response 종결을 정상으로 단언한다).
  9. 리뷰 화면·BFF가 없다. web/app/api/growth 아래에 reviews 라우트가 없고(campaigns, customer-segments, campaign-opportunities, location-briefs, social-posts뿐), draft-reply 참조는 web/lib/api/generated.ts뿐이다. 리뷰 초안 라우트(draft-reply)는 require_store_feature 호출도 없다(GR에서 require_store_feature는 F10 경로에만 있다: GR:1846, 1862, 2061, 2147, 2162). 유료 기능 귀속은 이미 보류 결정이다(pending-user-decisions-20261011.md:60).
  10. 절차 개선 연결(불만 재발 → 절차 변경)은 작업표가 F009 몫으로 명시했다. 이번 범위에서 만들지 않는다.
- 첫 반례 시험 후보:
  1. test_review_reply_draft_reads_the_review_text_not_only_the_star_rating: rating=5, text='음식이 차갑고 직원이 불친절했다'인 리뷰에 상용구 감사 문장이 나가면 실패여야 한다. 현재는 별점만 보므로 감사 상용구가 나간다. 단위 시험(test/unit/phase2/test_growth.py 선례 :48)과 PG 시험 한 쌍이면 된다.
  2. test_refunded_resolution_requires_an_approval_reference: 환불 종결을 승인 참조 없이 요청하면 422여야 한다. 현재는 게시 진술과 고객 회신만 있으면 200이다. 픽스처는 test_customer_case_api_pg.py의 전체 루프(:92-270)에 고객 회신 단계를 더한 것이다.
  3. test_low_rating_review_ingest_opens_exactly_one_linked_review_issue_case: 1점 리뷰 수집 뒤 source_ref가 review:<id>인 사건이 정확히 하나 있고 같은 리뷰를 수정 재수집해도 둘이 아니어야 한다. 현재는 0건이다. 픽스처는 test_growth_api_pg.py의 리뷰 수집(:95)과 customer_cases 조회를 합친다.
- 구현 크기: L. 리뷰 revision 표와 사건 연결 키, 사실 기반 답변 초안(Decision 판단 DM05/DM11과 코드 검사 분리), 승인 레코드·보상 한도, 게시 영속 저장소 3개 표와 라우트, 공개 문안 개인정보 검사, 리뷰 BFF·화면, native 도구가 함께 필요하다. 상용구 제거와 보상 승인 참조(시험 후보 1·2)만이면 M.
- 사용자 결정이 필요한가: 예. 질문: 환불·교체 같은 보상을 점주 승인 없이 Agent가 집행해도 되는 위임 한도가 있습니까, 아니면 모든 보상을 건별 승인으로 둘까요? (보조: 리뷰 답변의 원천을 customer_case_drafts 쪽으로 합치는 것을 기본으로 삼아도 됩니다. review_replies는 읽기 전용 이력으로 남깁니다.)

### P71-F038 · 단골·재방문·갱신 캠페인
- 현재 구현: 고객 프로필 PUT /v1/growth/customers(GR:2878-2891, 서비스 GR:999-1059), 세그먼트(GR:1130-1191), 캠페인 초안(GR:1193-1254), 기회 판단(GR:1256-1670), 불변 발송안(GR:1810-1972), 수기 결과 증명과 관찰(GR:2108-2266). 대상 계산은 동의→수신거부→최소 방문→빈도 상한 순으로 제외하고 해시·워터마크를 남긴다(GR:1671-1792). 수신거부는 동의 기록 없이 되돌리지 않는다(resolve_opt_out 호출, GR:1061-1109, migration 0226). 동일 계획의 멱등 재요청은 철회 고객이 있으면 409로 거절한다(GR:1794-1808, 1846). 발송 경로는 없다(GR 머리 주석). 시험은 test/integration/test_campaign_opportunity_api_pg.py 12개(:202, 331, 477, 498, 511, 538, 552, 585, 711, 721, 756, 777).
- 작업표 대비 공백:
  1. 수기 결과의 수신거부가 프로필에 반영되지 않는다. attest_manual_campaign_result는 opt_outs 정수를 두 표에 저장할 뿐 customer_profiles를 갱신하지 않는다(GR:2108-2242). 프로필의 opted_out을 바꾸는 유일한 경로는 점주가 직접 보내는 save_customer이다(GR:999-1059). 그래서 '수신거부 반영 뒤 다음 계획 대상 변화'가 닿지 않는다. 이는 이미 결정 대기 항목이다(docs/release/plan71/decisions/pending-user-decisions-20261011.md:92).
  2. 수기 결과가 계획의 대상 규모를 검증하지 않는다. sends는 deliveries/opt_outs/complaints 이상이라는 모양 검사만 받고(GR:477-491 model_validator) 얼린 audience의 eligible_subject_refs 길이와 비교하지 않는다. 한 계획 판에 결과를 여러 번 기록할 수 있어(멱등 키만 유일) 합계가 대상 수를 넘을 수 있다(GR:2160-2200에 계획별 누적 검사 없음).
  3. 빈도 상한의 원천이 클라이언트 값이다. sends_in_period와 visits는 요청 본문이 정하고 save_customer가 그대로 덮어쓴다(GR:229-237, 1036-1044의 ON CONFLICT DO UPDATE SET sends_in_period=EXCLUDED…). 일반 동기화가 0을 보내면 상한이 풀린다. 실제 발송·접촉 원장에서 유도하는 값이 아니다(1번 유형, 2번 유형: 읽는 곳만 있고 쓰는 실제 발송 경로가 없다).
  4. 정보성/광고 목적 분리가 없다. 동의 조회가 purpose='marketing', channel='kakao_friendtalk'로 고정이고(GR:732, 740, 1122) 세그먼트 purpose는 저장만 되며 대상 계산이 쓰지 않는다(GR:245, 1161-1168). 캠페인 채널도 'kakao_friendtalk'로 고정이다(GR:1232-1240). 동의 기록 자체는 purpose·channel을 일반 문자열로 받으므로(src/infrastructure/governance/consent.py, 0119) 목적 열거형만 정하면 된다.
  5. 승인이 실제 승인이 아니다. campaigns.template_approved는 클라이언트 불리언이고(GR:259, 1246), 계획 status도 요청 본문의 preview/adopted/held 라벨이다(GR:353). 'adopted'는 승인 이벤트가 아니고 승인 레코드·준비본 해시 결속·승인자가 없다. 효과 정책이 요구하는 '정확한 대상·문안 승인'은 승인 표와 outbox 연결이 선행이다(구현은 없다).
  6. 발송 직전 재검사가 존재하지 않는다. 대상 재검사는 계획 생성과 멱등 재생 때만 있고, 코드 주석이 '발송 경로가 생기면 발송 직전 재검사도 같은 판단을 해야 한다'고 직접 남겼다(GR:1794-1808). 야간 제한도 계획의 scheduled_at에서만 검사한다(GR:359-375). 작업표 edge '수신거부·목적 변경·야간·옛 audience 승인 거절'의 실행 시점 부분이 대상 자체가 없다.
  7. SEAM-06(미해결 고객에게 캠페인·중복 연락)이 구조적으로 닿지 않는다. 대상 제외 사유는 네 가지뿐이고 미해결 고객 사건이 없다(GR:1708-1722). 고객 사건의 customer_subject_ref(CC:133-135, 자유 문자열)와 프로필의 customer_ref가 같은 키라는 보장이 없다. 사건은 최근 30일 review_issue 건수 대비 프로필 수의 비율로만 기회 판단에 들어간다(GR:1380-1388, 1434-1445). 다른 캠페인과의 중복 접촉을 막는 접촉 원장도 없다(빈도는 단일 정수 하나).
  8. 실제 채널이 없다. 유일한 채널·동의 어휘가 kakao_friendtalk인데 카카오는 보류이고 대체 채널이 없다(implementation-status.json F038 external_condition status 'held'). 발송 어댑터·영수증·전달 확인이 없어 'AR-F038-N 허용 대상에게 1회 전달'은 외부 조건이다. 로컬에서는 시험 adapter로 승인→발송 요청→영수증 대사까지만 만들 수 있다.
  9. 회신·재방문 추적이 집계 수준이다. 관찰은 sends/deliveries/opt_outs/complaints/redemptions 합계만 받고(GR:456-475) 고객별 반응이 F035 사건으로 이어지지 않는다. complaints 숫자는 고객 사건과 대사되지 않는다. visits도 POS 판매와 연결돼 있지 않다.
  10. 제품 화면이 반쪽이다. 고객 프로필 등록, 수기 결과 입력, 관찰 조회용 BFF 라우트와 화면이 없다(web/app/api/growth 아래에 customers, results, observations 없음). 그래서 제품 화면에서는 고객 대상을 만들 수 없다.
- 첫 반례 시험 후보:
  1. test_manual_result_cannot_report_more_sends_than_the_frozen_audience_across_repeated_results: 대상 3명인 계획에 sends=5를 보내면 422, sends=2를 두 번 보내면 두 번째가 409여야 한다. 현재는 모두 통과한다(공백 2). 픽스처는 test_campaign_opportunity_api_pg.py:202의 전체 루프(계획 생성까지)를 재사용한다.
  2. test_profile_sync_cannot_lower_the_frequency_counter: sends_in_period=3인 프로필을 sendsInPeriod=0으로 다시 저장해도 상한 판단이 유지되어야 한다(최대값 유지 또는 접촉 원장에서 유도). 현재는 0으로 덮이고 다음 계획 대상에 다시 들어간다. 픽스처는 :552의 빈도 상한 시험.
  3. test_open_customer_case_subject_is_excluded_from_the_campaign_audience: customer_cases.customer_subject_ref가 프로필 customer_ref와 같고 상태가 resolved가 아닌 고객이 excluded_counts_by_reason에 'open_customer_case'로 집계되어야 한다. 현재는 적격 대상에 들어간다(공백 7). 픽스처는 pg_admin으로 customer_cases 행을 직접 삽입한다. (고객 식별 키 결정이 선행되어야 시험의 기대 형태가 확정된다.)
- 구현 크기: L. 목적 열거형과 동의 분기, 접촉 원장(발송 요청·영수증·빈도 파생), 승인 레코드와 준비본 결속, 발송 직전 재검사 함수와 시험 adapter, 고객별 결과 입력(DTO 변경), SEAM-06용 식별 키와 제외 사유, BFF·화면 3종, 새 migration 여러 개가 필요하다. 시험 후보 1·2 수준의 안전 규칙(결과 규모 검증, 빈도 파생)만이면 S~M이다.
- 사용자 결정이 필요한가: 예. 질문: 수기 결과의 수신거부를 고객별 식별자 목록으로 받아 프로필에 반영해도 됩니까(pending-user-decisions-20261011.md:92에 이미 대기 중이며 DTO가 바뀝니다)? 함께 미결인 항목은 같은 문서 :93-95(멱등 재생 시 stale 표시, 5% 상한에 동의 철회 포함 여부, 해제에 필요한 재동의 증빙 수준)입니다. 추가 질문: 미해결 고객 사건이 있는 고객을 캠페인에서 자동 제외할 상태 범위(resolved를 제외한 전체인지)도 정해 주십시오.

## 권장 구현 순서

원칙: 위 4개 기능의 공통 선행 조건은 F035의 '거짓 해결 차단'과 '고객 식별 키'이다. F037은 F035의 사건·사실·채널 효과를 쓰고(작업표 '035 Case/facts·채널 효과'), F038의 SEAM-06은 F035 사건과 프로필이 같은 고객을 가리켜야 닿는다. F036은 새 원장이라 병렬이 가능하지만 F035의 게시 진술 한 곳에서 만난다. 아래 단계는 한 단계가 끝나 PG 시험이 통과한 뒤 다음으로 넘어가는 순서이다.

1. R4-C1 · F035 거짓 해결 차단 묶음 (S~M, 마이그레이션 없음). 새 회신에 답하지 않은 종결 거절(공백 5), 초안 채널을 고객 채널로 제한(공백 7), 초안 사실 대조(공백 2, 거절 또는 경고는 사용자 결정), 게시 진술의 초안 채널·경고 결속(공백 3), 환불·교체 종결의 승인 참조(F037 공백 5). 파일은 CC, CCE, CCU, test_customer_case_api_pg.py뿐이다. 이유: 가장 작은 변경으로 AR-F035-E, AR-F037-E를 닫고, 뒤 단계가 이 규칙을 전제로 하기 때문이다.
2. R4-C2 · 고객 식별 키와 서버 분류 (M, 마이그레이션 1개). customer_subject_ref를 프로필 customer_ref·동의 subject_id와 같은 키로 검증(같은 매장 실재 확인)하고, severity·sensitivity·sla_due_at을 서버 정책이 정하며 점주 재정의는 기록으로 남긴다. sensitivity 'high'가 게시 전 추가 확인을 강제하게 한다. 이유: F038의 SEAM-06과 F036의 예약 연결이 이 키를 쓴다.
3. R4-C3 · F036 예약 원장 (L, 마이그레이션 여러 개, 1과 병렬 가능). 정원형 슬롯 + hold 만료 + 이벤트 원장 + 트리거 수용량 검사(0318 선례). 수기 입력 먼저, 파일 가져오기는 F050 계약 뒤. 취소 후 안내 차단은 F035 게시 진술에 예약 상태 조회를 한 줄 거는 것으로 끝낸다(1단계 뒤에 한다).
4. R4-C4 · F035 후속·실제 채널·Agent 경로 (M~L). follow_up_at 입력과 schedule_check 기반 SLA·고객 확인 대기 시한, F08 업무 경로 등록(manager_workload_catalog.py)과 native 도구(읽기·초안·사실 요청), 채널 포트와 공급자 영수증 기록 배선(시험 adapter). 이 단계 전에는 Agent가 고객 사건을 처리할 수 없다.
5. R4-C5 · F037 불만 회복 (L). 리뷰 revision 표와 리뷰→사건 연결, 사실 기반 답변 초안, 승인 레코드와 ChannelPublishing 영속 저장소·라우트, 공개 문안 개인정보 검사. 4단계의 채널 포트를 그대로 쓴다.
6. R4-C6 · F038 안전 규칙 (S~M)은 1단계와 병렬로 먼저 해도 된다: 결과 sends 규모 검증과 반복 누적 제한, 빈도 카운터 파생. 이어 목적 열거형·접촉 원장·발송 직전 재검사·승인 결속(L)과 SEAM-06 제외 사유(2단계 뒤), 마지막에 BFF·화면.
7. R4-C7 · 연결 인수. SEAM-06(미해결 고객 사건이 있는 고객과 철회 고객에게 캠페인이 나가지 않음)과 AR-F035-E, AR-F036-E, AR-F037-E, AR-F038-E를 실제 trace로 확인한다. 합성 seed만 쓰고 외부 계정이 필요한 발송·게시는 시험 adapter로 차단한다.

사용자 결정(구현 착수 전에 필요한 것): ① 초안 사실 불일치 시 거절/경고(F035), ② 예약 자원 단위와 예약금·환불 제외 여부(F036), ③ 보상의 위임 한도(F037), ④ 수기 결과의 고객별 수신거부 반영, 미해결 사건 고객 제외 범위(F038, 기존 대기 항목 pending-user-decisions-20261011.md:92-95 포함). 1단계의 환불 승인 참조 형식은 승인 계약 006의 형식을 먼저 확인해야 한다.

## 서로 같은 파일을 건드리는 충돌 지점

1. src/infrastructure/api/customer_cases.py, src/domain/entities/customer_case.py, src/application/use_cases/customer_cases.py, test/integration/test_customer_case_api_pg.py: F035(1·2·4단계), F036(게시 진술 훅), F037(종결 승인, 리뷰 연결)가 모두 고친다. 반드시 한 소유자가 1단계를 끝낸 뒤 나머지가 소비한다. reopen_customer_case·resolve_customer_case의 시그니처가 이미 한 번 바뀌었다(stream-customer-20261010.md '통합 시 주의').
2. src/infrastructure/api/growth.py(3076줄)와 src/domain/entities/phase2_growth.py: F037(리뷰 초안·수집), F038(프로필·대상·계획·결과)이 같은 파일이며 R4-성장의 F039(SNS), F040(한산 시간 캠페인), F042도 같은 파일을 고친다(astage-commerce-20261010.md:396). R4-고객과 R4-성장을 병렬로 돌리면 가장 먼저 충돌한다. 파일 분할(리뷰·고객·캠페인 서비스 분리)을 먼저 하는 선택지가 있으나 이번 정찰 범위 밖이다.
3. 마이그레이션 번호: 최신 파일은 0344(미추적, src/infrastructure/persistence/migrations/0344_p71_server_judged_photo_evidence.sql)이고 다른 정찰 보고서가 0345대를 이미 가정한다(workforce.md:29). 0343 이하는 수정하지 않는다(HANDOFF_next_agent_20261017.md §4). 번호는 한 곳에서 배정해야 한다.
4. 새 라우트 등록부 넷: src/infrastructure/api/main.py, src/infrastructure/api/feature_flags.py, web/lib/manager-bff.ts, web/lib/api/generated.ts(생성물). 지금 작업 트리에서 manager-bff.ts와 generated.ts가 이미 수정 상태(다른 정찰·구현이 건드린 미커밋 변경)이므로 병합 시 generated.ts는 scripts/tools/generate_openapi_types.py로 재생성하고 --check로 확인한다.
5. Agent 도구 등재 세 곳: src/infrastructure/agents/tools/manager_reads.py, src/infrastructure/kernel/policy_hook.py, src/domain/services/manager_workload_catalog.py. R3-B 인벤토리, 재무 정찰(finance.md:52)과 같은 곳이라 도구 이름 상수(MANAGER_AGENT_*_TOOL_NAMES)를 한 번에 하나의 작업만 추가한다.
6. 채널 게시 포트: F037(구글 리뷰 답글)과 F039(Meta 게시)가 같은 ChannelPublishing 영속 저장소를 필요로 한다(growth.md:27의 L 규모 항목과 중복). 승인·게시 표를 한 번만 만들고 두 기능이 소비해야 한다.
7. 화면 파일: web/components/CustomerCaseIntake.tsx, CustomerReplyForm.tsx, web/lib/customer-intake.ts, customer-reply.ts(F035/F036/F037), web/app/store/campaigns/page.tsx와 CampaignPlanSection(F038, F039). 폰트 서브셋 센서가 신규 한글 문구에 반응한다(메모리 '폰트 서브셋이 주석을 센다').

## 정찰의 한계
- 시험·서버·DB를 실행하지 않았다. '현재는 통과한다/실패한다'는 코드를 읽은 정적 판단이며, 첫 반례 시험을 실제로 돌려 RED를 확인하는 일은 구현 단계의 첫 작업이다.
- web 쪽은 BFF 허용 필드와 라우트 존재만 확인했고 화면 동작은 확인하지 않았다.
- 10월 10일 A단계 보고서의 사실 중 현재 코드와 달라진 것(재오픈 신호 유도, waiting_customer 전이, 철회 고객의 멱등 재생 거절)은 반영 완료로 보고 공백에서 뺐다. 나머지는 현재 줄 번호로 다시 확인했다.
