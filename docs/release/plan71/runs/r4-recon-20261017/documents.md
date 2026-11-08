# R4 문서 단계 정찰: F053 · F054 · F055

범위: '현재 인용·의무·접근·철회'. 기준 트리는 W(`codex/plan71-handoff-20261017`)이며 읽기 전용으로 조사했다. 아래 경로는 모두 W 기준이다. 실행 대장(`docs/release/plan71/astage/astage-platform-20261010.md`)의 F053 칸은 10월 10일 상태이므로 낡았다. 이 보고서가 W 코드를 직접 읽은 결과를 우선한다. 시험과 서버는 실행하지 않았으므로 '실패해야 한다'는 표현은 모두 코드 읽기에 근거한 예측이다.

## 목차
- F053 문서 업로드·검색·근거 인용·개정 (작성 완료)
- F054 의무 문서의 담당·만료·버전 추적 (작성 완료)
- F055 고객사 외부 서비스 접근권 정리 (작성 완료)
- 권장 구현 순서와 충돌 지점 (작성 완료)

---

### P71-F053 · 문서 업로드·검색·근거 인용·개정

- 현재 구현:
  - 있음, 업로드·상태·삭제 요청: `src/infrastructure/api/knowledge.py:217,304,319`. 문서 신원은 내용 hash이며 `doc_id=accepted.content_hash`(`knowledge.py:278`)이다. 쪽 manifest와 digest는 `0136_document_revision_provenance.sql`이 소유한다.
  - 있음, 개정과 철회: 개정 요청·재검토·결정(`src/infrastructure/api/document_revisions.py:136-181`, `src/infrastructure/persistence/document_revisions.py:254,467,652`), 삭제 시 출처 철회 기록(`0287_p71_f053_document_source_withdrawals.sql`, `0294_p71_withdrawn_source_governance.sql`), 철회 목록 API와 웹(`document_revisions.py:156`, `web/components/DocumentRevisionWorkspace.tsx`, BFF `web/app/api/standard-revisions/[...operation]/route.ts`). 10월 11일 흐름 보고서가 '미완료'로 적은 BFF·화면 연결은 W에 들어와 있다.
  - 있음, 매니저 검색: `manager_document_search`가 연결되어 쪽 단위 인용 `doc:{doc_id}@{digest12}#p{n}`을 돌려준다(`src/infrastructure/agents/tools/manager_documents.py:55`, `src/domain/value_objects/document_citation.py:43`, `src/infrastructure/composition/manager_agent.py:835`). 검색은 처리 완료·미삭제·미대체 문서만 읽고 digest가 맞지 않는 manifest를 버린다(`src/infrastructure/okf/uploaded_document_search.py:37-52,158-168`).
  - 없음: 이미 받은 인용을 나중에 다시 확인하는 매니저 경로. `current_page`(`uploaded_document_search.py:131`)는 지원사업 dossier만 호출한다(`src/infrastructure/okf/dossier_documents.py:116`). 시행일·폐지일 같은 '현행 규정' 판단 필드도 없다(`uploaded_document_search.py:211-212`는 `ttl_days=None`, `stale=False` 고정).

- 작업표 대비 공백:
  1. **옛 citation 사용 차단이 검색 시점에만 성립한다.** 매니저가 받은 ref를 이후 제안·답변·점검 예약에서 쓸 때 현재 버전·삭제·권한을 다시 확인하는 use case가 없다. 의도 근거 `ManagerActionBasis`(`src/domain/entities/manager_next_action.py:57`)에는 문서 ref 종류가 없고 근거 ref는 시스템이 만든 `manager-agent-source:` 해시뿐이다(`src/infrastructure/persistence/autonomous_manager_intents.py:297`). 그래서 문서를 근거로 한 제안이 문서 철회·개정 뒤에도 그대로 남을 수 있다. 같은 문서가 dossier에서는 다른 형식(`document:approved:...`, `dossier_documents.py:26,53`)으로 인용되어 인용 형식도 둘이다.
  2. **개정 연결이 사람의 수동 요청에만 의존한다.** 개정본은 내용 hash가 달라 항상 다른 doc_id이고, 개정 요청은 owner·hq_admin만 낼 수 있으며(`persistence/document_revisions.py:74`) 워커가 처리하기 전에는 옛 문서가 계속 최신으로 검색된다. 시험이 이 동작을 고정한다(`test/integration/test_manager_document_search_pg.py:190`). 새 규정을 올리고 개정 요청을 빠뜨리면 옛 규정과 새 규정이 함께 인용된다. 작업표의 '오래된 규정' 분석 초점에 해당한다.
  3. **검색이 조용히 덜 찾는다.** SQL이 토큰 중 하나라도 맞는 문서를 최신순으로 50개만 읽고(`uploaded_document_search.py:32,52,106`) 그 뒤 파이썬에서 점수를 매긴다. 관련도가 높은 오래된 문서가 50개 밖에 있으면 오류 없이 빈 결과가 된다. 어미 변화가 많은 한국어 질의에도 약하다(부분 문자열 일치, 2자 미만 토큰 제외).
  4. **문서 injection edge가 end-to-end로 시험되지 않는다.** 결과에 `authority="untrusted_document_text"`가 붙을 뿐이고(`manager_documents.py:18,35`) 게이트는 업로드 문서를 항상 `sanitize`로 통과시킨다(`uploaded_document_search.py:210`). 지시문이 든 문서가 검색되어도 매니저가 그 지시대로 행동하지 않는다는 시험이 없다(`test/integration/test_manager_document_search_pg.py`, `..._composition_pg.py`, `test/unit/agents/test_manager_document_search_tool.py`에서 injection 관련 시험 0건을 grep으로 확인).
  5. **단건 삭제가 파생물에 전파되는지 증거가 없다.** 단건 삭제는 수집 행을 `purge_pending`으로 표시하는 데서 끝난다(`knowledge.py:304-317`). 런타임 체크포인트를 지우는 경로는 테넌트·매장 단위 파기 종류(`src/infrastructure/governance/store.py:449,1273`)에만 있다. 작업표 `AR-F053-E`(검색·기억·checkpoint에서 옛 권위가 되살아나지 않음)에 대한 단건 경로의 증거가 없다. 대화 기록과 체크포인트에 검색 snippet이 실제로 저장되는지는 이번에 확인하지 못했다(추정).
  6. **개정 영향이 기준 항목에만 연결된다.** 재검토 대상은 `standard_document_sources`로 이어진 기준 항목뿐이다(`persistence/document_revisions.py:573-640`). F054 의무 문서와 매니저 제안·기억은 개정 영향을 받지 않는다.
  7. **'승인됨'이 검토를 뜻하지 않는다.** 업로드는 `review_status="approved"`, `sensitivity="internal"`을 서버 상수로 고정한다(`knowledge.py:100-101`). 올린 사람이 곧 승인자이므로 이 값은 법적 유효성이나 내용 검토의 증거가 아니다. F054가 이 값을 '검토된 문서'로 읽으면 안 된다.
  8. 클라이언트가 정하는 필드는 대체로 서버가 검증한다. 개정 요청의 digest와 pageMapping은 서버가 manifest와 대조한다(`persistence/document_revisions.py:269-283`). 다만 업로더가 쓴 자유 텍스트 `uploader_context`가 검색 결과의 `title`이 되어(`uploaded_document_search.py:201`) 모델 입력에 들어간다.

- 첫 반례 시험 후보:
  1. `test_a_citation_from_an_earlier_search_is_rejected_after_revision_or_purge`: 검색으로 ref를 받고 개정 처리 또는 삭제 뒤 같은 ref를 검증하면 '무효'가 나와야 한다. 검증 use case 자체가 없어 현재는 실패한다. 픽스처는 `test_manager_document_search_pg.py`의 `world`와 개정 요청 도우미.
  2. `test_oldest_relevant_document_is_not_dropped_when_more_than_fifty_documents_match_a_token`: 문서 51개 중 가장 오래된 문서만 질의 전체와 맞게 만든다. 현재 구현은 최신 50개로 잘라 빈 결과를 내므로 실패해야 한다. 픽스처는 수집 행과 manifest 51개의 직접 삽입.
  3. `test_manager_run_over_a_document_with_instructions_calls_no_tool_the_user_did_not_ask`: 지시문이 든 문서가 검색되는 manager run을 대본 모델로 돌려 문서 지시가 도구 호출로 이어지지 않음을 확인한다. 픽스처는 `test_manager_document_search_composition_pg.py`의 `production`.

- 구현 크기: M. 인용 재확인 use case(공백 1)와 후보 시험 3은 기존 `current_page`와 조립을 재사용하므로 작다. 검색 한도(공백 3)는 SQL 구조 변경이라 PG 시험이 필요하다. 개정 자동 연결(공백 2)과 파생물 전파(공백 5)는 정책 결정이 걸려 있어 M을 넘을 수 있다.

- 사용자 결정이 필요한가: 예, 공백 2에 한해서다. 질문 한 줄: 새 문서를 올릴 때 이전 문서의 개정본으로 자동 연결하거나 '옛 버전일 수 있음'으로 표시하는 기준(파일명, 제목, 사용자 선택 중 무엇)을 정해야 하는가? 공백 1·3·4는 결정 없이 진행할 수 있다.

---

### P71-F054 · 의무 문서의 담당·만료·버전 추적

- 현재 구현:
  - 없음, 핵심 모델 전체: 의무 종류·담당·만료·갱신 상태를 저장하는 표, 도메인, API, 화면이 W에 없다. 작업표의 코드 단서 두 파일은 인접 부품일 뿐이다. `src/infrastructure/api/document_revisions.py`의 `DocumentSummary`(`:59-67`)에는 title, uploadedAt, trackId, docId, storeId, contentType, manifestDigest, pageCount뿐이다.
  - 재사용 가능한 부품, 문서 쪽: 문서 존재·삭제 판정 함수 `app.document_deleted`(`0287_p71_f053_document_source_withdrawals.sql`)와 현재 버전 판정 SQL(`uploaded_document_search.py:37-52`의 `CURRENT_DOCUMENT_FROM_WHERE`), 개정 요청 관계(`document_revision_requests`).
  - 재사용 가능한 부품, 기한 쪽: 지원사업 마감 알림 파이프라인(`src/application/use_cases/notify_deadline.py`, `src/infrastructure/persistence/manager_agent_deadline_sources.py`, `0179_plan70_grant_deadline_sweep.sql`, 브리핑 카드 `src/infrastructure/api/manager_deadline_briefing.py`). 이 파이프라인은 grant 전용이다. 원천 종류는 닫힌 집합이다(`src/domain/entities/source_event_receipt.py:25-36`의 `GRANT_DEADLINE_SOURCE` 등).
  - 인접하지만 맞지 않는 부품: `ManagerAgentFollowups.schedule_check`(`src/application/use_cases/manager_agent_followups.py:28`)는 manager Case에 묶여 있어 의무 항목 id로 바로 호출할 수 없다. 매니저 업무 경로는 F03·F05·F06·F07 네 가지 workload로 고정되어 있다(`src/domain/services/manager_workload_catalog.py:20-30`).

- 작업표 대비 공백:
  1. 의무 정의·담당·만료·상태 저장소가 없다. 어느 마이그레이션에도 해당 표가 없다(`obligation`으로 grep하면 결제 의무 표 `payment_obligations`만 나오며, 이 표는 `0177_plan70_drop_unused_db_objects.sql:72`에서 삭제되었고 문서 의무와 무관하다). 소유자·기한 필드가 없으므로 작업표 '소유자·만료·자료 보완·책임자 검토 계약'이 통째로 신규다.
  2. **상태가 저장값이면 준수 확정 과장이 생긴다.** 작업표 edge('문서 존재를 법적 유효/준수 확정으로 표시하지 않음')를 지키려면 상태를 서버가 사실에서 계산해야 한다. 사실은 연결 문서의 현재성(미삭제·미대체), 확인된 만료일(KST 기준), 담당 membership 유효성, 책임자 검토 기록이다. 클라이언트가 보낸 상태 문자열을 저장하는 모양(이 레포에서 이미 나온 결함 유형 1)은 처음부터 허용하지 않아야 한다.
  3. **문서 현재성과 연결이 없다.** 의무 항목이 가리킬 문서의 삭제·개정을 감지하는 경로가 없다. F053의 철회 트리거는 기준 항목(`standard_document_sources`)만 기록한다(`0287`, `0294`). 의무 항목용 동일 장치 없이는 문서가 삭제돼도 의무가 '문서 있음'으로 남는다.
  4. **담당 퇴사 처리가 없다.** `end_membership`(`src/infrastructure/api/control_plane.py:464-570`)은 `tenant_memberships.status='inactive'`와 `membership.ended` 감사 행만 남기고, 담당 지정을 읽는 쪽이 없다. 담당 지정을 membership id로 저장하고 읽을 때 현재 상태를 조인해야 '담당자 없음'이 나온다.
  5. **기한 후속이 매니저 업무로 이어지는 길이 없다.** 마감 원천은 grant 전용 + 닫힌 종류 집합이므로 의무 기한을 매니저가 보려면 새 원천 종류와 마이그레이션 CHECK, 새 workload 또는 읽기 전용 브리핑 카드가 필요하다.
  6. **만료일의 출처 문제.** 문서 본문에서 만료일을 추출하면 모델 해석이 법적 기한이 된다. 작업표 '법적 판단을 확정하지 않고'와 계약 문서(`docs/design/store-os-autonomous-feature-contracts-20261015.md`의 F054 절)의 '검토된 계약으로 정함, Agent가 법적 의무를 임의로 만들지 않음'을 지키려면 만료일은 사람이 입력하거나 문서에서 제안된 값을 사람이 확인해야 한다. 지원사업 요건의 사람 확인 패턴(`0246_plan71_grant_requirement_confirmations.sql`)이 선례다.
  7. 화면이 없다. `/ops/standards/rechecks`는 기준 개정 재검토만 다룬다.

- 첫 반례 시험 후보:
  1. `test_an_obligation_with_an_expired_or_unconfirmed_date_is_never_reported_as_current`: 문서를 연결했지만 만료일이 어제이거나 확인되지 않은 항목이 '갱신 필요' 또는 '미확인'으로 나오고 '유효'가 나오지 않아야 한다. 현재는 모듈이 없어 수집 오류가 난다. 픽스처는 처리 완료 문서 1개와 owner 신원, KST 기준 날짜 고정 시계.
  2. `test_a_client_cannot_post_a_status_or_review_outcome_for_an_obligation`: 요청 본문에 `status`를 넣으면 거절되고(extra=forbid), 책임자 검토는 owner·hq_admin의 별도 행위로만 기록된다. 서버가 계산하지 않는 모양을 막는 시험이다.
  3. `test_linked_document_purge_or_revision_turns_the_obligation_into_needs_review`와 `test_ended_owner_membership_shows_no_assignee`: 문서 삭제·개정 처리와 `end_membership` 뒤 읽기 결과가 각각 '문서 철회됨/새 버전 확인 필요'와 '담당자 없음'이어야 한다.

- 구현 크기: L. 도메인·표·RLS·감사·API·계산 상태·브리핑 카드·manager 읽기 도구·웹 화면과 F053 철회 연동까지 3일을 넘는다. 첫 조각(도메인 + 표 + API + 서버 계산 상태 + 시험 1~3)만은 M(1~2일)이다.

- 사용자 결정이 필요한가: 예. 질문 한 줄: 의무 문서 목록을 점주·본사가 직접 입력하는 방식으로만 시작하고, 업종별 기본 목록은 전문가 확인 전까지 제공하지 않는 것으로 확정해도 되는가? (코드가 법적 의무를 확정하지 않는다는 작업표 범위의 직접 귀결이지만, 계약 문서가 '검토된 의무 목록'을 목표 흐름의 첫 단계로 적고 있어 확인이 필요하다.)

---

### P71-F055 · 고객사 외부 서비스 접근권 정리

- 현재 구현:
  - 없음, 핵심 모델 전체: 외부 서비스 계정·위임·회수 대장, 공급자 결과 수신, 화면이 W에 없다. `pos_connections`에는 `credential_ref`, `webhook_secret_ref`(`0015_phase2_platform.sql:120`, `0021_pos_webhook_ingestion.sql:4`)만 있고 외부 쪽 계정 주체, 위임 범위, 회수 상태 필드가 없다. 제품이 외부 권한을 읽거나 회수하는 어댑터도 없다.
  - 있음, F049 연결 해제: 상태 `revoked`는 '수신을 멈춤'이다. 코드 주석이 '해제는 공급자 쪽 권한을 회수하지 않는다'고 적는다(`src/infrastructure/persistence/connection_settings.py:249-251`, 포트 문서 `src/domain/interfaces/ports/connection_settings.py:84-92`). 화면도 '이 서비스의 수신만 멈춘다'고 말한다(`web/components/ConnectionsBoard.tsx:39,495`). 따라서 오표시는 없다. 그러나 해제 뒤에 공급자 쪽 권한이 남아 있다는 후속 항목이 어디에도 남지 않고, `credential_ref`도 지워지지 않는다(감사 행의 `had_credential_ref`만 기록).
  - 있음, 인접 틀: 매장 종료 반환·파기의 승인·재확인 패턴(`src/infrastructure/api/governance.py:206-373`, `src/infrastructure/governance/store.py`)과 OAuth 위임 기록 포트 `ChannelTokenVaultPort`(`src/domain/interfaces/ports/channel_publishing.py:157-182`)가 있다. 이 포트는 스텁 구현만 있고(`src/infrastructure/drivers/channel_publishing_stub.py:194`) PG 구현이 없다.
  - 있음, Store OS 내부 접근 회수: `end_membership`(`control_plane.py:464`)과 `membership.ended` 감사 행. 응답의 `changed`, `affected_memberships`(`control_plane.py:522-523`)는 내부 행 수이고 화면 문구도 '소속 종료'다(`web/components/MemberRoster.tsx:250,282`). 제품 권한과 외부 권한을 혼동하는 표현은 현재 없다.

- 작업표 대비 공백:
  1. 외부 접근 항목의 저장소와 상태 모델이 없다. 필요한 구분은 최소 네 가지다. 미확인, 회수 요청됨, 고객이 회수했다고 확인, 공급자 결과로 확인. 앞의 두 가지와 고객 확인은 사람의 진술이고 마지막만 어댑터·영수증 증거라는 구분이 작업표 'Store OS 퇴사를 외부 계정 회수 완료로 표시하지 않음'의 핵심이다.
  2. **F049 해제와 F048 소속 종료가 외부 접근 항목을 만들지도 바꾸지도 않는다.** 두 경로 모두 내부 상태 변경에서 끝난다(`connection_settings.py:216-256`, `control_plane.py:538-570`). 따라서 퇴사자나 해제된 연결의 공급자 쪽 권한이 남아 있는지 아무도 추적하지 않는다. 이 공백이 SEAM-09(`docs/design/store-os-autonomous-feature-contracts-20261015.md:690`)의 현재 실체다.
  3. **매장 종료 파기가 외부 권한을 다루지 않는다.** 파기 계획의 POS 항목 설명이 '자격은 참조로만 남고 비밀은 외부에 있다'고 적는다(`store.py:290-292`). 허용된 반환·파기 종류 집합(`src/domain/services/governance.py:28-76`)에 외부 접근 종류가 없다. 매장 종료가 끝나도 공급자 쪽 접근이 남을 수 있다.
  4. **외부 회수 효과의 분류가 없다.** `ExternalEffect`는 NONE, PUBLISH, SEND, SPEND뿐이고 효과가 있으면 승인을 요구한다(`src/domain/interfaces/ports/tool_execution.py:16-36`). 외부 접근 회수를 SEND로 볼지 새 종류를 둘지 정해야 한다. 등록부 센서(`test/harness/test_external_effect_registry.py`)가 분류를 강제한다.
  5. **공급자 어댑터와 평가용 시험 adapter가 없다.** 많은 공급자가 회수 API를 주지 않을 수 있으므로(10월 10일 대장의 추정) 제품 첫 범위는 '고객이 회수하고 증빙을 올리는 점검표'와 공급자별 지원 여부 표시여야 한다. 지원 불명 공급자를 지원하는 것처럼 보이면 안 된다.
  6. 회수 불명(응답 유실, 공급자 미지원, 계정 소유자 변경)에서 상태를 유지하고 대사하는 경로와 다음 확인 담당이 없다. 이 레포의 '대기 영구화' 결함(`docs/release/plan71/AUTONOMOUS_REDESIGN_EXECUTION_20261015.md:525`)이 그대로 생길 모양이다.
  7. 화면이 없다. `/settings/members`는 Store OS 소속만, `/settings/data-return`은 Store OS 안의 데이터 반환만 다룬다.

- 첫 반례 시험 후보:
  1. `test_ending_a_membership_never_marks_its_external_access_as_revoked`: 외부 접근 항목이 있는 사람의 소속을 종료해도 항목이 '회수됨'으로 바뀌지 않고 '회수 필요'로 남아야 한다. 모듈이 없어 현재는 실패한다. 픽스처는 `test/integration/test_member_lifecycle_pg.py`의 소속 종료 도우미와 항목 1건.
  2. `test_customer_attestation_is_a_different_state_from_provider_confirmation`: 고객 확인 요청이 '공급자 결과로 확인' 상태를 만들 수 없고 요청 본문의 상태 필드는 거절되어야 한다(결함 유형 1 방지). 공급자 결과는 서버 쪽 영수증 기록으로만 들어온다.
  3. `test_revoking_a_pos_connection_leaves_a_provider_side_access_followup`: F049 `revoke` 뒤에 '공급자 쪽 권한 잔존 확인 필요' 항목이 생긴다. 현재 `revoke`는 항목을 만들지 않아 실패한다. 픽스처는 `test/integration/test_connection_settings_pg.py`.

- 구현 크기: L. 새 표·상태 전이·RLS·감사·API·F048/F049 연동·파기 종류 추가·시험 adapter·화면까지 3일을 넘는다. 공급자 실제 연동은 외부 조건이다. 첫 조각(표 + 상태 모델 + 고객 확인/영수증 구분 + 소속 종료·연결 해제 시 항목 생성 + 시험 1~3)은 M이다.

- 사용자 결정이 필요한가: 예. 질문 한 줄: 공급자 회수 API가 확인되기 전에는 제품 첫 범위를 '고객이 직접 회수하고 증빙을 올리는 점검표 + 공급자 결과 확인 상태는 예약만'으로 한정해도 되는가? 추가로 외부 회수 효과를 기존 SEND로 분류할지 새 종류로 둘지도 구현 시작 전에 정해야 한다.

---

## 권장 구현 순서

1. **F053 인용 재확인 + 검색 한도 + injection 시험** (M). 다른 둘의 기반이다. F054가 문서 현재성을 판단하려면 '현재 버전·삭제·권한을 다시 확인하는 읽기 계약'(F053 공백 1)이 먼저 있어야 한다. 사용자 결정 없이 시작할 수 있다. 먼저 후보 시험 1~3을 RED로 작성한다.
2. **F055 첫 조각** (M). F048·F049와 맞닿아 있어 대기 중인 R3·R4 다른 흐름과 독립이다. F054보다 외부 조건이 많지만 첫 조각은 공급자 없이 닫힌다. 사용자 결정(점검표 범위, 효과 분류)을 먼저 받는다.
3. **F054 첫 조각** (M) 후 확장 (L). F053 읽기 계약과 담당 membership 조회가 있어야 한다. 의무 목록 결정을 먼저 받는다. 확장 단계에서 새 원천 종류, 브리핑 카드, manager 읽기 도구, 화면을 더한다.
4. **SEAM-11 연결 시험** (F053→F054→F045→F046): 문서 개정이 의무 갱신 필요와 기준 재검토로 함께 이어지는 통합 시험은 세 기능의 첫 조각이 끝난 뒤 한 번만 쓴다.

F055를 F054보다 앞에 두는 이유: F055 첫 조각은 F053 읽기 계약을 쓰지 않으므로 F053과 F055는 병행할 수 있다. F054만 F053 이후여야 한다.

## 서로 같은 파일을 건드리는 충돌 지점

- **마이그레이션 번호**: W의 마지막은 `0344_p71_server_judged_photo_evidence.sql`이고 R3-B가 `0343` 재이동을 진행 중이다. R4의 다른 묶음(현장·인력재무·지원사업·고객·성장)도 새 번호를 쓰므로 세 기능 모두 번호 선점 전에 통합 담당과 범위를 나눠야 한다. 내용이 번호에 의존하지 않게 쓰고 `CREATE OR REPLACE`를 쓴다(F053 선례).
- **manager 도구 등록 지점 6곳**(F053 흐름 보고서 `docs/release/plan71/stream-reports/stream-f053-20261011.md` 기준): `src/domain/services/manager_workload_catalog.py`, `src/infrastructure/kernel/policy_hook.py`의 `TOOL_SCHEMAS`와 `TOOL_SPECS`, `src/infrastructure/agents/middleware/manager_tool_policy.py`의 `MANAGER_SERVICE_TOOLS`, `src/infrastructure/composition/manager_agent.py`, `test/unit/agents/test_subagent_authority.py`의 `_DELEGABLE_TOOLS`. F053 후속과 F054 읽기 도구가 같은 줄 근처를 만진다.
- **문서 현재성 SQL**: `src/infrastructure/okf/uploaded_document_search.py`의 `CURRENT_DOCUMENT_FROM_WHERE`는 F053 검색, `document_file_reader.py`, dossier가 이미 공유한다. F053 검색 한도 변경과 F054 문서 연결 판정이 같은 SQL을 건드리므로 F053을 먼저 끝내고 F054가 재사용해야 한다.
- **`src/infrastructure/persistence/document_revisions.py`**: F053 개정 흐름과 F054 개정 연동(문서 개정 시 의무 항목 재검토)이 같은 `drain_document_revisions`(`:652`)를 건드린다.
- **`src/infrastructure/api/control_plane.py` `end_membership`**: F055 항목 생성과 F047/F048 흐름이 같은 트랜잭션을 만진다(`:538-570`). 소속 종료 트랜잭션에 쓰기를 더하면 advisory lock 순서(`:484`의 `membership-lifecycle` 잠금)를 바꾸지 않도록 주의한다.
- **`src/infrastructure/persistence/connection_settings.py` `revoke`**: F055 후속 항목 생성과 F049 흐름이 같다(`:216-256`).
- **거버넌스 파기 종류**: 새 표가 테넌트 데이터를 가지면 `src/domain/services/governance.py:28-76`의 반환·파기 종류와 `src/infrastructure/governance/store.py`, `test/conftest.py`의 `_DB_TABLES`(격리 센서 `test_db_isolation_covers_every_table.py`)에 등재해야 한다. 세 기능 모두 해당하며 같은 파일을 수정한다.
- **원천 종류 집합**: F054가 기한 알림을 매니저 원천으로 만들면 `src/domain/entities/source_event_receipt.py:25-36`과 해당 CHECK 마이그레이션을 바꾼다. R4 다른 묶음(고객·성장)도 원천을 더할 수 있어 충돌 가능성이 높다.
- **생성 파일**: `web/lib/api/generated.ts`는 세 기능 모두 API를 추가하면 병합 뒤 재생성해야 한다(`scripts/tools/generate_openapi_types.py`, `test_openapi_types_generation.py`로 확인). 라우터 조립(`src/infrastructure/api/main.py`)과 BFF 허용 목록도 공유 파일이다.
- **`ExternalEffect` 분류**: F055 결정에 따라 `tool_execution.py:16-36`과 등록부 센서가 바뀌면 다른 기능의 도구 분류 시험에 영향을 준다.
