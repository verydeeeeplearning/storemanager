# R4 조사 · 지원사업 묶음 (P71-F030, P71-F031)

상태: 조사 완료 (정적 조사, 소스·시험 실행 없음, 2026-10-17)

## 0. 'P 통합 경계'의 정의
- 정의: 'P'는 별도 작업 트리 `C:/Users/aquap/.codex/worktrees/plan71-final-packet/내 가게 매니저`(detached HEAD e036b9b1, 미커밋 변경 1,435개)를 가리킨다. 이 트리는 P71-F031의 '공식 신청서 packet' 구현을 W(`plan70-phase6`, 브랜치 `codex/plan71-handoff-20261017`)와 따로 진행했다. 'P 통합 경계'는 P의 F031 구현을 W로 옮길 때 지켜야 하는 경계(무엇을 한 단위로 옮기고, 무엇이 충돌하며, 무엇을 먼저 해결하는가)이다.
- 근거 1: AUTONOMOUS_REDESIGN_EXECUTION_20261015.md:391-395 의 '6.3 W/P 통합'. 'P의 F031 도메인 강화만 따로 W에 옮기지 않는다. API·DB·UI의 정상 충족 경로를 같은 통합 단위로 연결한다. 비교 대상은 도메인, API, repository, migration, BFF, 화면, 생성 타입, 테스트/센서, lock이다.'
- 근거 2: HANDOFF_next_agent_20261013.md:103-113 이 P 상태를 '미커밋/미통합, W 미통합, legacy review packet proof 미결, 전체 64+7 active'로 기록한다. REVIEW_autonomous_redesign_v31_20261015.md:31 도 'P 작업 트리의 F031 미통합 상태'를 유지한다고 적는다.
- W는 P의 초기 산출(마이그레이션 0300~0305, dossier 라운드·사실값·거절 결과·공고 출처 capture, 첨부 다운로드 번들)까지는 이미 포함한다. 아직 W에 없는 P 전용 부분(P-ONLY)은 아래와 같다.
  - 마이그레이션 `0306_p71_application_requirement_snapshots`, `0307_p71_application_source_files`, `0308_p71_application_document_reads`, `0309_p71_application_interpretation_jobs`, `0310_p71_application_interpretation_records`, `0311_p71_application_form_drafts`.
  - 서식 파일 파서·해석 job·저장 서식 초안: `src/infrastructure/drivers/grant_application_files.py`, `src/infrastructure/agents/application_document_interpreter.py`, `application_interpretation_jobs.py`, `src/infrastructure/api/application_forms.py`(394줄), `src/infrastructure/persistence/application_document_reads.py`, `application_interpretation_reads.py`, `application_source_files.py`, `src/application/use_cases/parse_application_documents.py`, `interpret_application_documents.py`.
  - 화면: `web/components/GrantApplicationInterpretation.tsx`, `web/lib/application-interpretations.ts`.
  - 시험: `test/integration/test_application_*_pg.py` 7개, `test/unit/mon/test_dossier_final_packet_gate.py`, `test_submission_requirements_*`, `test/final_packet_builders.py`.
  - 양쪽에 있으나 내용이 다른 파일(수동 병합 필요): `src/infrastructure/api/grants.py`(W 3,800줄, P 4,901줄, 차이 1,101줄), `src/domain/entities/grant_dossier.py`, `src/domain/value_objects/grant_submission_packet.py`, `src/infrastructure/drivers/grant_application_source.py`, `web/app/store/grants/dossiers/[caseId]/page.tsx`, `test/unit/mon/test_dossier_case.py`, `test/harness/test_dossier_action_coverage.py`.
- 번호 충돌: W의 `0306_p71_manager_record_delegation_policy`, `0307_p71_standing_acceptance`, `0308_p71_derived_task_source`, `0309_p71_manager_open_task_policy`, `0310_p71_goal_outcome_criteria`, `0311_p71_goal_plan_decision_tools_policy` 가 P의 0306~0311 과 같은 번호를 다른 내용으로 쓴다. W 는 이미 0343 까지 DEV/E2E DB 에 적용했고 '0343 이하의 적용 SQL 은 수정하지 않는다'(HANDOFF_next_agent_20261017.md:49). 따라서 P 의 SQL 6개는 0344 이후 번호로 다시 매겨야 하며, P 의 PG 시험이 번호를 전제하는 곳이 있는지 확인해야 한다.
- 결론: R4 지원사업의 'P 통합 경계'는 (1) 번호 재부여 마이그레이션 6개, (2) grants.py 병합, (3) 신규 API·repository·worker·BFF·화면·시험을 한 단위로 이식하고 (4) 이식 뒤 W 의 최신 공통 계약(위임·Case 전이·trace·Decision off)에 맞춰 재검증하는 범위이다.

## 1. P71-F030 · 공고 수집·적합 후보·변경·마감 관찰
(W 기준. 경로는 작업 트리 루트 상대. 현재 구현·공백·시험 후보·크기 작성 완료)

- 현재 구현: 공고 개정은 제자리 개정과 이력 표로 반영된다(`src/application/use_cases/ingest_grants.py:96-130`, `0216_plan71_grant_revision.sql`). 공고 버전 `_version`은 요건 열과 개정 번호를 해시한다(`src/infrastructure/api/grants.py:786-802`). 요건을 읽지 못한 축은 `unknown`이고(`src/domain/services/grant_match.py:74-134`), 점주가 원문으로 확인한 기록만 그 축을 해소한다(`grants.py:1831-1927`, `0246`). 마감 점검은 목록과 같은 판정 함수를 쓴다(`src/infrastructure/runtime/grant_deadline_sweep.py:28-50`).
- 없는 것: 실제 드라이버가 요건을 읽는 경로, 개정 내용을 점주에게 보여 주는 읽기 경로, 알림을 읽는 화면, 관찰 Case.

### P71-F030 · 공백 목록
1. 요건 자동 추출이 어디에도 없다(쓰는 곳 0). `GrantCatalog.requirements` 는 `None` 이 기본이고 이를 채우는 드라이버가 없다. 주석이 '현재 드라이버는 읽지 않으므로 None'이라고 적는다(`src/domain/value_objects/driver_data.py:107-108`). `GrantRequirements(` 생성 호출은 `src/domain/services/grant_revision.py:132` 의 기본값뿐이다. 따라서 실제 기업마당·K-Startup 공고는 모두 4축이 `unknown`이고 `grant_requirements_unconfirmed` 로 막힌다(`grants.py:965-967`). 작업표 'view-030.normal: 적합 후보/부적합/미확인을 구분'에서 '적합 후보'와 '부적합'은 점주 수기 확인 없이는 실제 데이터로 도달할 수 없다. K-Startup 항목은 `supt_regin`, `aply_trgt` 를 이미 읽어 `KStartupAnnouncement` 에 담지만(`src/infrastructure/drivers/kstartup.py:55-70`) 카탈로그 요건 열로 옮기지 않는다.
2. 두 번째 자격 판정기가 살아 있다. 에이전트 도구 `draft_grant_match` 는 `Grant(eligible_biz_types=(), max_revenue_krw=None, ...)` 를 만들고 구판정 `is_eligible` 로 통과시킨다(`src/infrastructure/runtime/tool_execution.py:586-596`, `src/application/use_cases/match_and_draft.py:63`, `src/domain/services/grant_match.py:189-209`). 이 경로는 `requirement_axes_extracted` 와 점주 확인을 보지 않으므로, 요건을 읽지 못한 공고에도 `grant_applications` 초안 행이 생긴다. 이 도구는 `capability_catalog.py:166` 에 등록돼 있다. 작업표 '부족한 증빙을 적합 확정으로 표현하지 않음'을 어기는 우회로이며 F030 과 매니저 도구 계약이 만나는 지점이다.
3. 개정 내용 읽기 경로가 없다(쓰는 곳만 있음). `grants_catalog_revisions` 는 쓰기만 있고 읽는 API·화면이 없다(`grep` 결과 쓰기 `src/infrastructure/persistence/grant_catalog_revisions.py:95` 와 마이그레이션뿐). 점주 화면은 '공고 개정 N'만 보인다(`web/lib/grant-opportunity.ts:171-178`). 무엇이 바뀌었는지(마감 연장·요건 변경)와 옛 확인이 왜 무효가 됐는지 보여 주지 못한다.
4. 개정·신규 후보·변경 관찰이 알림이나 Case 로 이어지지 않는다. 알림은 D-7, D-3 마감 점검뿐이고(`grant_deadline_sweep.py` 머리말) 그 행을 읽는 점주 화면이 없다(같은 머리말 '읽는 화면 연결은 PLAN_70 Phase 6.9'). Case 프로젝션은 dossier 가 생긴 뒤에만 있다(`grants.py:2416`, 취소·제출·보완·결과 전이는 `:2875`, `:3272`, `:3326`, `:3501`). 작업표 입력 '공식 공고·개정·프로필·마감 → GrantCatalog·공고 version·관찰 Case' 의 '관찰 Case' 에 해당하는 코드가 없다. 매니저 쪽 `manager_grant_context` 도구는 수치 집계만 한다(`src/infrastructure/runtime/manager_work_sources.py:544-585`).
5. 첨부 누락이라는 상태가 없다. `GrantCatalog` 에 첨부 목록이 없고 `detail_url`, `receiving_inst` 만 있다(`driver_data.py:90-97`). 공고 원문 캡처 응답은 `requirements_available: Literal[False]` 로 고정이다(`grants.py:373-374`). 작업표 edge '첨부 누락'은 표현할 상태가 없다. 이 공백은 F031 의 P 요건 스냅샷(0306)·원본 파일(0307)이 메운다.
6. 점주 확인 한 번이 모든 미확인 축을 같은 결과로 덮는다. `confirm_requirements` 는 `covered = 읽지 못한 모든 축` 에 대해 단일 `outcome` 을 기록하고(`grants.py:1880-1907`), `explain_eligibility` 는 그 축을 곧바로 `pass` 로 올린다(`grant_match.py:96-104`). 점주가 '충족'을 고르면 매장 프로필에 값이 없는 축(`actual or "missing"`)도 `pass` 가 된다. 점주 본인의 책임이지만 축별 선택과 '무엇을 근거로 봤는지'(원문 digest)가 기록에 없다. 기록에는 공고 버전 해시만 있다.
7. 정상 도달성: 한 번도 실제 응답으로 개정을 관찰하지 못했다. 실제 기업마당 호출은 하지 않았고(`astage-finance-20261010.md` 외부 조건) 키 `BIZINFO_CRTFC_KEY`·`DATA_GO_KR_API_KEY`·Job 스케줄은 외부 조건이다.

### P71-F030 · 첫 반례 시험 후보
- `test_real_driver_row_with_no_requirements_cannot_become_a_candidate_without_owner_confirmation_through_the_agent_draft_tool`: `draft_grant_match` 를 요건을 읽지 못한 카탈로그 행으로 호출한다. 구판정이 빈 제한을 통과시켜 `grant_applications` 행이 생기므로 실패해야 한다(현재 결함). 픽스처: 매장 1, `requirement_axes_extracted=[]` 인 공고 1, 낮지 않은 confidence.
- `test_kstartup_support_region_is_read_into_the_catalog_requirements`: K-Startup 합성 항목 `supt_regin='부산'` 을 수집하면 카탈로그 `region` 과 `requirement_axes_extracted` 에 `region` 이 들어가야 한다. 지금은 비어 있어 실패한다. 픽스처: `KStartupAnnouncement` 합성 1건, `ingest_kstartup_grants`.
- `test_revision_detail_is_readable_by_the_owner`: 마감일이 바뀐 개정 뒤 `GET /v1/grants/opportunities/{id}` 가 바뀐 필드 목록과 이전 마감을 반환해야 한다. 읽는 경로가 없어 실패한다. 픽스처: 개정 2회가 적용된 공고.

### P71-F030 · 구현 크기·결정
- 크기: M(1~2일). 요건 추출(K-Startup 구조 필드 + 기업마당 본문의 한정된 규칙 또는 모델 제안·승인 경로), `draft_grant_match` 판정기 교체, 개정 읽기 API·화면. 모델 기반 본문 추출은 P 의 해석 파이프라인과 겹치므로 그 부분은 F031 통합 뒤 L.
- 사용자 결정: 예. '기업마당 본문에서 지역·매출·직원수 요건을 자동 추출할 때 모델 제안을 점주 확인 없이 `pass` 로 쓰지 않고 항상 점주 확인을 거치게 할 것인가(현재 정책 유지)'를 확인한다.

## 2. P71-F031 · 신청 직전 dossier·서류 준비·사람 제출 인계

- 현재 구현(W): 상태 기계 9개 상태와 DB 전이 트리거(`src/domain/entities/grant_dossier.py:15-24`, `0060_f06_dossier_cases.sql:306-370`), 질문·답변·문서 선택, 조사 job 연결, 초안 부착, 검토, 수기 제출 기록, 보완 요청, 취소가 있다. 전이마다 동의·공고 버전·보존·마감을 다시 확인한다(`grants.py:1333-1355`). 사실 값 답변은 서버가 `grant_answer_fact` 로 만든 ref 만 저장한다(`grants.py:2750-2760`). 공고 원문 캡처와 첨부 ZIP 다운로드가 있다(`grants.py:2978-3215`).
- 없는 것: 공고별 필수 서류 목록, 공식 서식 전체 필드, 작성 파일, 제출처·수신기관·개인정보 조건의 구조화 출처, 최종 packet 과 packet 에 결속된 검토, 결과 기록 라우트. 이 대부분은 P 에 있고(요건 스냅샷 0306, 원본 파일 0307, 문서 읽기 0308, 해석 job 0309~0310, 서식 초안 0311) W 에는 없다.

### 2.1 P 통합 경계에서 생기는 공백 (W 에 아직 없는 P 구현)
1. P 의 최종 검토 계약과 W 의 `/review` 가 맞지 않는다. P 도메인은 `packet_review` 없이 준비 완료 전이를 거절한다(P `src/domain/entities/grant_dossier.py:330-405`). 그러나 P 의 `review_dossier` 는 여전히 `packet_review` 없이 호출한다(P `src/infrastructure/api/grants.py:3151-3153`). 따라서 P 상태에서는 어떤 dossier 도 `ready_for_user_submission` 에 도달하지 못한다. 이것이 인계 문서의 'legacy review packet proof 미결'이다(HANDOFF_next_agent_20261013.md:113, `runs/finish-20261015-f031-form-path-readiness.md`). 도메인만 W 에 먼저 옮기면(3-way 병합 충돌 0건이라 기계적으로는 쉽다) W 의 정상 경로(제출 직전 상태)가 막힌다.
2. packet 을 저장하는 곳이 없다(읽는 곳만 있고 쓰는 곳이 없는 상태). P 에도 `grant_submission_packet.py` 값 객체와 단위 시험 15개(`test_grant_submission_packet.py` 10, `test_dossier_final_packet_gate.py` 5)만 있고, packet·최종 확인·요건 admission 을 저장하는 표와 마이그레이션은 0306~0311 어디에도 없다. `application-submission-context` 조회 엔드포인트도 없다(P `src/` 에서 검색 0건). 설계는 `runs/finish-20261015-f031-form-path-readiness.md` 에 있다.
3. DB 준비 완료 가드가 약하다. `ready_for_user_submission` 전이는 같은 Case 에 `approved_for_manual_submission` 검토 행이 '존재'하는지만 본다(`0060_f06_dossier_cases.sql:358-363`). 검토 행의 `artifact_version` 이 최신 초안과 같은지, 제출 자료가 있는지는 보지 않는다. 보완 요청 뒤 새 초안이 붙어도 옛 검토 행으로 통과한다(앱 경로는 매번 새 행을 넣지만 다른 작성자는 우회할 수 있다). 마감도 트리거가 보지 않는다(앱 `_require_current_source` 만 본다). P 도 이 가드를 바꾸지 않았다.
4. 마이그레이션 번호 충돌. P 의 0306~0311 은 W 의 0306~0311(위임 정책, 상시 수락, 파생 업무, 열린 업무 정책, 목표 결과 기준, 계획 도구 정책)과 번호가 같고 내용이 다르다. W 의 DEV/E2E 는 0343 까지 적용돼 있어 수정할 수 없다(HANDOFF_next_agent_20261017.md:49). 재부여한 번호가 필요하다.
5. 의존 패키지. P 는 `syhwp==0.0.8`, `pypdf==6.20.1`, `python-docx==1.2.0`, `rhwp-python==0.8.1` 을 추가했다(P `pyproject.toml:47-50`). W 의 `pyproject.toml`·`uv.lock` 에는 없다(`grep` 0건). 락 파일을 복사하지 않고 W 에서 다시 잠가야 하고, 네이티브 휠(HWP)이 W 의 Python 3.13.12 에서 설치되는지 확인해야 한다.
6. 3-way 병합 충돌(공통 조상 e036b9b1, `git merge-file` 으로 추정): `src/infrastructure/api/grants.py` 12곳, `governance/store.py` 5곳, `governance/return_artifact.py` 3곳, `composition/parts.py` 3곳, `composition/runtime.py` 2곳, `domain/services/governance.py` 2곳, `test/conftest.py` 1곳, `web/lib/data-return.ts` 1곳. `grant_dossier.py` 는 0곳. 양쪽에서 따로 추가해 공통 조상에 없는 파일은 `grant_submission_packet.py`(107줄 차이)와 `grant_application_source.py`(64줄 차이)이며 수동 병합이 필요하다. 의미 충돌은 이 수치에 포함되지 않는다.
7. 자료 생애주기 등록. P 의 새 표는 `governance.py`, `store.py`, `return_artifact.py` 에 반환·파기·복원 차단으로 등록돼 있다. W 는 같은 파일을 R3-B 재고 표 등록으로 이미 바꿨다. 병합 때 한쪽 등록이 사라지면 새 표가 반환·파기에서 조용히 빠진다. `test/conftest.py` 의 표 초기화 목록도 같다.
8. UI 가 없다. P 에는 `GrantApplicationInterpretation.tsx`(해석 결과 조회·읽기 시작)만 있고 서식 초안(`form-drafts`)·작성 파일 다운로드·packet 검토 화면은 없다(`web` 검색 결과 `generated.ts`, `data-return.ts` 뿐). API 는 P 에 있으나(`application_forms.py` 의 `inspect_form`, `create_draft`, `download`) 화면 능력이 없는 상태다.

### 2.2 W 에서 이미 확인되는 공백
9. 필수 서류 대비 누락 판정이 없다. `mark_ready_for_user_submission` 은 충돌 없는 초안과 답변 근거만 본다(`grant_dossier.py:325-337`). 문서 선택·첨부 확인·개인정보 확인이 하나도 없어도 준비 완료가 된다. `DossierAttachmentsDTO.official_form_completed: Literal[False]`(`grants.py:420`)와 `GrantApplicationSourceDTO.requirements_available: Literal[False]`(`:373`)가 고정값인 것이 이를 보인다. 작업표 normal '필수 자료와 초안을 제출 직전 상태로 준비'는 도달할 수 없다.
10. 클라이언트가 정하는 권한 필드. `GrantDossierReviewBody.review_ref` 와 `reviewed_at` 은 요청 본문 값이고 서버는 형식과 '미래가 아님'만 검사한다(`grants.py:345-355`, `:2923-2960`). 검토 시각이 상태 전이 시각(`now=body.reviewed_at`)이 되며, 어떤 검토 화면을 봤는지와 연결되지 않는다. 같은 모양으로 `GrantDossierManualSubmissionBody.submitted_at`, `portal`, `receipt_or_reference`(`:423-444`)는 사용자 진술로서 허용되지만 접수 사이트가 공고에서 확인한 값인지 검증되지 않는다. 또 `SafeFactAnswerBody`(ref 형)는 클라이언트가 준 `safe_fact_ref`·`source_sha256` 을 서버 검증 없이 저장하고 질문을 닫는다(`:291-295`, `:2740-2775`). 웹은 값 형(`SafeFactValueBody`)만 쓰므로 이 경로는 화면에 없는 API 능력이다. 조사 job 입력은 값 형만 채택하므로 실제 근거로 쓰이지 않지만, 상태는 `matched_candidate` 로 진행한다.
11. 읽는 곳만 있고 쓰는 곳이 없는 상태(반대 방향). `record_dossier_result` 서비스 메서드는 있으나 라우트가 없다(`grants.py:3460`, 라우트 목록 `:3549-3800` 에 result 없음). 따라서 `result_recorded`·`grant_dossier_results` 는 제품 경로로 기록할 수 없고 시험만 호출한다. `link_dossier_job`, `attach_dossier_artifact` 는 워커 전용이라 정상이다. 작업표의 '사람의 실제 판정/회신을 별도 증거로 보존'에서 결과 쪽이 비어 있다.
12. Case 전이가 원장과 같은 트랜잭션이 아니다. `create_dossier`, `attest_manual_submission`, `record_supplement`, `record_dossier_result` 는 DB 트랜잭션을 닫은 뒤 `self._case_projector.project/transition` 을 호출한다(`grants.py:2416`, `:3272`, `:3326`, `:3501`). 반면 `prepare_next_dossier` 는 `project_in_transaction` 을 쓴다(`:2711`). 제출 기록은 남았는데 Case 가 열려 있는 상태가 가능하다. R3-B 계획의 '같은 DB 의 원장+Case 전이를 원자화'와 같은 결함 모양이다.
13. 늦게 기록하는 수기 제출. `attest_manual_submission` 은 서버 현재 시각이 마감을 넘으면 거절한다(`grants.py:1349-1350` 의 `_require_current_source`, 호출 `:3234`). 마감 당일 밤 제출하고 다음 날 기록하면, 실제로 마감 전에 제출했어도 기록이 영구히 막힌다. 시험이 이 거절을 의도적으로 고정한다(`test/integration/test_dossier_transition_currency_pg.py:553`). 보완 요청과 결과는 마감 뒤에도 허용되는데(`:656-688`) 그 앞 단계인 제출 기록은 막혀 상태가 `submitted_manually` 에 못 간다. 이것은 정책 결정이 필요하다.
14. 작업표 edge '근거 변경·자동 제출 차단'은 대체로 있다(`submission_capability`, `external_effect_count=0`, 외부 제출 라우트 없음). 남은 것은 packet 단위의 '근거 변경'(원문 digest·작성 파일 digest 가 바뀌면 검토 무효)이며 P 에도 저장이 없다.
15. 모델 단계: 조사 초안의 실제 모델 실행과 인용 검증은 인수된 적이 없다(`astage-finance-20261010.md` verify 칸). Decision 은 off 이고 native 역할 GPT-5.5 미지원이라 P 의 독립 검토가 '정식 역할 검토'가 아니었다(`finish-20261015-f031-form-path-readiness.md` 마지막 줄).

### 2.3 첫 반례 시험 후보
- `test_ready_state_is_unreachable_without_required_documents_and_packet_review` (PG): 필수 서류 1개를 가진 요건 스냅샷이 있는 dossier 를 초안까지 진행해 `/review` 를 호출하면 거절돼야 한다. 현재 W 는 서류 선택 없이 통과하므로 실패한다. 픽스처: 매장 1, 공고 1 + 합성 요건 스냅샷(필수 서류 1), 초안 1, 선택 문서 0.
- `test_direct_sql_cannot_make_ready_with_a_stale_review_row` (PG): 보완 요청 뒤 새 초안(artifact_version 2)이 붙은 Case 에서 artifact_version 1 의 옛 검토 행만으로 `UPDATE ... state='ready_for_user_submission'` 을 app 롤로 실행한다. 트리거가 존재 여부만 보므로 통과해 시험이 실패한다. 픽스처: 두 번째 초안까지 간 Case.
- `test_submission_and_case_resolution_commit_together`: 제출 기록 직후 Case 프로젝터가 예외를 내도록 대역을 주입하고 DB 상태를 본다. `grant_dossier_manual_attestations` 행과 `submitted_manually` 가 남고 Case 가 열려 있으면 실패다. 픽스처: 실패 주입 프로젝터.
- `test_result_can_be_recorded_through_the_product_api`: `POST /v1/grants/dossiers/{id}/results` 가 있어야 한다. 라우트가 없어 404 이므로 실패한다.

### 2.4 구현 크기·결정
- 크기: L(3일 이상). P 통합은 (a) 번호 재부여 6개, (b) 12곳 병합, (c) 락 재생성, (d) 등록부 3개 병합, (e) P 전용 시험 파일 약 30개를 W 환경(PG)에서 재실행하는 일로 약 2일이다. 그 위에 packet 저장 표·요건 admission 저장·`application-submission-context` 조회·`/review` 재배선·DB 준비 완료 가드·BFF·서식 초안·packet 검토 화면이 새로 필요하다(P 에도 없음). F031 한 번의 변경으로 끝나지 않는다.
- 사용자 결정: 예. 질문 한 줄: '실제로 마감 전에 제출했지만 마감 뒤에 기록하는 수기 제출을, 제출 시각(submitted_at)이 마감 이전이면 받아들일 것인가(현재는 거절)?'

## 3. 권장 구현 순서
1. F030-A (S): 에이전트 도구 `draft_grant_match` 의 구판정(`is_eligible`)을 `explain_eligibility`+점주 확인으로 교체하고 반례 시험을 붙인다. 다른 묶음과 파일이 겹치지 않고(`tool_execution.py` 만) P 통합과 무관하다. 가장 먼저 닫는다.
2. 통합 준비 (S~M): 새 번호 대장을 정한다. P 의 0306~0311 을 W 의 0344 이후로 재부여한다. 다른 R4 조사 묶음도 0344+ 를 쓸 것이므로 번호 예약표를 먼저 만든다. `uv lock` 으로 4개 패키지 재잠금, 설치 확인.
3. P 통합 단위 (L): 한 단위로 (a) 새 표·저장소·파서·해석 job·서식 API, (b) 거버넌스 등록 3파일 병합, (c) `grant_dossier.py`·`grants.py` 병합, (d) `/review` 를 `packet_review` 로 재배선하고 DB 준비 완료 가드(검토 행의 최신 초안 결속)를 같은 마이그레이션으로 추가. 도메인 강화만 먼저 넣지 않는다(§2.1 1). 병합 직후 P 의 PG 시험을 W 의 DEV 가 아닌 pytest DB 에서 재실행한다.
4. F031 packet 수직 경로 (L): packet·요건 admission 저장 표, `application-submission-context`, 서식 초안·다운로드·packet 검토 화면, 결과 기록 라우트(§2.2 11), Case 전이 원자화(§2.2 12).
5. F030-B (M): K-Startup 구조 필드의 요건 열 반영(사용자 결정 뒤), 개정 읽기 API·화면, 관찰 Case. 알림 읽기 화면은 PLAN70 Phase 6.9 와 겹치므로 R5-경험과 함께 처리한다.
6. F030 본문 요건 자동 추출은 3번의 해석 파이프라인이 W 에서 돈 뒤에 같은 경로를 공고 단위로 확장한다. 먼저 하면 파서·job 을 두 번 만든다.

## 4. 서로 같은 파일을 건드리는 충돌 지점
| 파일 | 충돌 당사자 | 비고 |
|---|---|---|
| `src/infrastructure/api/grants.py` (W 3,800줄) | F030 후보(`_grant`, DTO, 개정 읽기), F031(검토, 결과 라우트, 원자화), P 병합(12곳) | 한 사람이 순서대로만 편집한다. F030-B 의 DTO 확장은 P 병합 뒤에 한다 |
| `src/infrastructure/persistence/migrations/` 0344+ | P 재부여 6개, F030-B, F031 packet, 다른 R4 조사 묶음 | 번호 예약표가 선행 조건 |
| `governance/store.py`, `return_artifact.py`, `domain/services/governance.py`, `test/conftest.py`, `web/lib/data-return.ts` | P 새 표 등록, R3-B 재고 표(이미 W 에 있음), R5-생애주기, R4-문서(F053~055 접근·철회) | 한쪽 등록이 사라지는 조용한 실패에 주의 |
| `src/infrastructure/composition/parts.py`, `runtime.py` | P 조립(서식 작성기, 해석 job), 매니저 도구 | 병합 3곳과 2곳 |
| `src/infrastructure/runtime/tool_execution.py`, `domain/services/capability_catalog.py` | F030-A(`draft_grant_match`), 매니저/도구 정책 변경 | 다른 묶음이 도구 목록을 바꿀 수 있다 |
| `pyproject.toml`, `uv.lock` | P 의존 4개, 다른 묶음의 의존 추가 | 락은 병합하지 않고 재생성 |
| `web/lib/api/generated.ts` | 모든 API 변경 | 생성물이므로 마지막에 한 번 재생성 |
| `web/app/store/grants/dossiers/[caseId]/page.tsx`, `web/components/GrantDossier*` | F031 UI, P 의 해석 화면 | 8줄 차이(작음) |
| `test/unit/mon/test_dossier_case.py`, `test/harness/test_dossier_action_coverage.py` | F031 시험 변경, P 병합 | 작은 충돌 |

주의: 이 보고는 소스를 실행하지 않은 정적 조사다. 병합 충돌 수는 `git merge-file` 로 추정한 텍스트 충돌 수이며 의미 충돌은 포함하지 않는다. 시험 이름은 후보이며 실제로 실패하는지는 실행하지 않았다.
