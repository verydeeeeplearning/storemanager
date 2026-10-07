# T1 인계 — 문서 개정 → 영향 항목 재검토 연결

> 2026-09-11 후속 구현: 이 문서의 아래 출발점은 조사 당시 기록이다. 로컬 구현과 현재
> 증거·제한은 [로컬 후속 구현](../local-continuation-20260911.md) 및 구현 대장을 따른다.
> manifest·중립 출처·worker 호출·검토 API/BFF/UI·후속 발행·두 매장 수행 경로가 추가됐다.
> 실제 업체/고객·지원 포맷 전체와 출시 게이트의 완료를 선언한 것은 아니다.

## 목표와 현재 출발점

PLAN66 §6.9 HQ-02/04, PLAN61 S5·Phase 7.3의 남은 문서 재검토 경로를 완성한다. **본사가 문서와 기준 항목의 출처 관계를 지정하고 개정본을 올리면, 실제 처리된 변경 span을 인용한 항목만 재검토 목록에 나타나며 권한 있는 본사의 결정과 후속 기준 버전까지 추적**할 수 있어야 한다.

수기 저작·기준 개정·매장 예외·keep/switch는 이미 합류했다. 현재 3,778파일 후보에서 HQ02 부분 수신 3 passed, HQ03 기본 수신/수행/마감은 독립 초기화 5회 각각 3 passed다. 정본 `.omx/plan66/hq-current-browsers-20260911/results.json`의 snapshot SHA는 `2c0fee55ee9eae447598c6ac978a36841d01701f5dbb7e449a9dc06ae1aa1800`이며 매회 고객 흐름 1건 + setup 2건이다. 이 기능들을 다시 구현하지 않는다. 이후 전체 backend 8,458 통과/39 외부·보존 skip, 보안 989 통과, 빌드/타입 검증을 확인했다. 이 통과가 아래 재검토 경로의 구현 완료를 뜻하지 않는다.

이 문서는 **read-only 조사에 따른 구현 제안**이다. 아래 제안 API·추가 DTO·테이블은 아직 존재하거나 확정됐다고 주장하지 않는다. 코드·활성 문서·DB·runner 변경이나 새 세션 생성은 하지 않았다.

## 먼저 알아야 할 실제 연결 조건

| 현재 소스/계약 | 확인한 사실 | 구현 방향 |
|---|---|---|
| `src/infrastructure/api/knowledge.py:217` → `KnowledgeIngestionPort.enqueue` | 업로드의 `docId = accepted.content_hash`, 멱등키도 내용 해시다. 개정된 바이트는 **새 docId**다. 요청에는 구 문서/논리 문서의 개정 관계가 없다. | 기존 docId 의미를 바꾸지 않는다. 본사가 명시한 **구 docId → 새 docId 관계**를 서버에서 검증·저장한다. 파일명·업로드 순서로 개정을 추측하지 않는다. |
| `src/infrastructure/okf/ingest_queue.py::reindex` | 같은 docId의 기존 잡을 pending으로 되돌린다. 저장 키/원본을 새 바이트로 바꾸는 개정 API가 아니다. | reindex 호출만으로 “새 문서 개정”이라고 보고하지 않는다. 같은 내용 재인입은 새 재검토 0건이어야 한다. |
| `src/infrastructure/okf/raganything_ingest.py::ingest_parsed_document` | `parse_document` → `FurniturePartition` → `insert_content_list`; 결과에 원래 순서의 `kept` 블록과 `page_idx`가 있다. | 이 실제 파서 결과에서 재현 가능한 span manifest를 만든다. LLM이 주장한 페이지 번호/해시를 신뢰 입력으로 받지 않는다. |
| `src/infrastructure/okf/ingest_handler.py:139/152` | 원본 읽기 후 텍스트/파싱 갈래로 나뉜다. `confirm_ingested`로 KP 성공을 확인하지만 handler 반환은 현재 None이다. 파싱 결과/쪽수/쪽별 해시를 재검토용으로 영속화하지 않는다. | 검증된 인입 결과를 typed DTO로 전달한다. **업로드 201 시점이 아니라 파싱·KP 성공 확인 뒤**가 이벤트 발생 지점이다. |
| `src/infrastructure/okf/ingest_worker.py:126` → `mark_ingest_processed` | State Plane의 claim/재시도/processed 전이와 KP 색인은 별도 트랜잭션이다. 현재는 handler 성공 직후 processed를 기록한다. | processed 기록과 재검토 처리 의도의 누락이 생기지 않게 State Plane에 durable event/manifest를 남긴다. 이벤트 소비는 기존 worker의 bounded drain에 연결하는 방향을 권한다. 새 에이전트 프레임워크는 필요 없다. |
| `scripts/workers/run_okf_ingest_worker.py` | 실제 production 진입점이다. 서비스 연결, Storage, KP, provider callback을 조립해 handler/drain을 호출한다. | 새 callback/포트가 이 진입점까지 조립됐는지 실제 스모크로 검증한다. 함수만 추가하고 끝내지 않는다. |

### 이벤트·입력 추천 계약

기존 immutable docId를 유지하면서, 최소 인입 결과/관계를 다음 의미로 설계한다.

- **인입 결과:** tenant/workspace, trackId, docId/contentHash, 실제 pageCount, parser/canonicalization 버전, 페이지 또는 명시적으로 선택한 span별 hash, 원문 저장 ref, manifest digest. 원문 전체를 이벤트나 일반 로그에 복사하지 않는다.
- **개정 의도:** 허가된 본사가 선택한 oldDocId와 newDocId, 대상 문서/매장 범위, 선택 당시 원본/새 manifest digest, 작성자·당시 멤버십·시각, 재실행 식별자. 두 문서가 같은 허용 범위에 속하고 새 문서가 처리 완료됐는지 서버가 재확인한다.
- **적용 입력:** 기존 grounding은 oldDocId를 가리키므로 `revised={(old_doc_id, old_page_idx): verified_new_excerpt_hash}`로 변환한다. newDocId를 그대로 key로 넣으면 기존 인용과 매칭되지 않아 0건이 된다. 새 문서/쪽의 실제 위치는 개정 관계에서 별도로 보존한다.
- **처리 결과:** event 식별자, 해당 manifest, 새로 열린 review ID들, 동일 사건 재처리 여부, 실패/재시도 상태를 기록한다. “새 review 0건”이 무변경인지, 인용이 없는지, 실패인지 구분한다.

KP 성공 뒤 State 저장이 실패할 수 있다. 권장 경계는 **인입 결과/개정 이벤트 의도 + processed 기록을 같은 State 트랜잭션에 저장**, 이후 이벤트 claim → 영향 판정 → review 저장/완료를 재실행 가능한 처리로 잇는 것이다. 재개 시 이미 성공한 KP 인입을 검증 없이 다시 임베딩하지 않는다. 기존 어댑터는 각자 연결/트랜잭션을 여므로 같은 cursor를 받을 수 있도록 최소 확장하거나 한 use case 트랜잭션으로 묶는다.

## 그대로 재사용할 판정·포트·저장 계약

`src/application/use_cases/flag_revised_standards.py`:

```python
def flag_revised_standards(
    *,
    tenant_id: str,
    revised: Mapping[tuple[str, int], str],
    groundings: DocumentGroundingReaderPort,
    reviews: StandardRevisionReviewPort,
) -> tuple[str, ...]: ...
```

문서 ID 집합으로 조회를 좁혀 `spans_for_documents`를 호출하고, `revision_impact.flag_affected_items`가 **doc/page 일치 + 다른 hash**인 항목만 선택한다. 반환은 영향 개수 전체가 아니라 **이번에 실제 새로 열린 review ID**다. 같은 사건 재처리는 빈 tuple이 정상이다.

- `src/domain/services/revision_impact.py`: `DocumentSpan(doc_id, page_idx, excerpt_hash)`, `ItemGrounding(template_id, template_version, item_id, span)`, `StandardRevisionReview`. docId의 `#` 금지, page_idx ≥ 0, 64자리 소문자 hash 계약을 유지한다.
- `src/domain/interfaces/ports/work_plan.py:286/301`: 현재 reader는 `spans_for_documents(tenant_id, doc_ids)`, writer는 `open_reviews(reviews)`뿐이다. 목록/상세/결정 포트는 추가해야 한다. domain/application은 infrastructure를 import하지 않는다.
- `src/infrastructure/persistence/grounding_repository.py::PostgresGroundingRepository.spans_for_documents`: `work_item_groundings`의 document 행을 tenant/docIds로 좁혀 읽는다. 서비스 연결 경로에서도 tenant WHERE를 제거하지 않는다.
- `src/infrastructure/persistence/declaration_distributions.py::PostgresStandardRevisionReviews`: open만 구현돼 있다. `(tenant, template, version, item, new_excerpt_hash)` 충돌은 DO NOTHING이며 실제 INSERT의 RETURNING만 반환한다. 배포 writer와 재검토 writer는 다른 권한이다. (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) 같은 계약의 운영 구현은 `src/infrastructure/persistence/document_revisions.py` 의 `_RevisionTransaction.open_reviews` 이며, 이 작업의 기반은 그쪽이다.
- `0105_declaration_distribution.sql`: `standard_revision_reviews`의 state는 pending/accepted/rejected. item까지 복합 FK, FORCE RLS, owner/HQ INSERT·state UPDATE, owner/HQ/store_manager/auditor SELECT, DELETE/TRUNCATE 금지다. **현재는 state만 UPDATE 가능하고 결정자·시각·사유·CAS 이력이 없다.** API에 노출할 때 단순 UPDATE만 붙이지 않는다.
- 현 read policy의 `f02_has_store_role(NULL, ...)`는 tenant 역할 검사다. 새 read model은 정확한 부모 template/version과 문서의 읽기 범위를 함께 대조하고 raw authenticated/app 읽기에도 동일한 경계를 시험한다. `0129_work_plan_gate_read_scope.sql`의 정확한 부모 선언 EXISTS 패턴이 참고다.

**판정·UI·권한에서 별도인 것:** `/v1/standards/confirm`과 `StandardConfirmation`은 기존 항목의 확인 근거/M2 권한을 만든다. 이번 문서 재검토를 그 API의 무조건적인 confirm 호출로 대체하지 않는다. 수신 확인 영수증도 이번 review 결정이 아니다.

## T1 권장 구현 순서와 책임

1. **문서 관계·span provenance의 수직 경로부터 연다.** processed 문서 선택/개정 관계를 허가된 본사가 만들고, 기준 항목이 실제 문서·쪽을 참조할 수 있는 제품 writer를 제공한다. 현재 `work_item_groundings(kind=document)`는 production 공급자가 없고 `admitted().documents`도 pageCount 출처 부재로 fail-closed다. 직접 SQL로 document grounding을 심는 E2E를 최종 인수로 삼지 않는다. 출처 연결과 M3/차단 권한 승격을 별도 계약으로 유지한다.
2. **실제 ingestion 완료 이벤트를 잇는다.** 검증된 span manifest/구·신 관계에서 기존 flag use case를 호출한다. 이벤트 재실행·부분 실패·worker 종료 뒤 누락/중복 0을 먼저 실 PG로 확인한다. 페이지 전체를 새로 승인 대기로 올리는 단축 구현은 금지한다.
3. **본사 read/decision 경로를 제공한다.** 제안 API는 `GET /v1/operations/standards/revision-reviews`, `GET /.../{reviewId}`, `POST /.../{reviewId}/decisions`다. 이름은 구현 제안이다. 응답은 review/source manifest/정확한 template-version-item·old/new hash·상태·결정 이력·허용 action을 포함한다. tenant/actor는 verified identity에서만 얻고 결정 직전 현재 멤버십과 부모 범위를 다시 검사한다.
4. **결정과 새 기준 연결을 보존한다.** 명령에 expected review version/digest와 명시적 decision을 포함한다. 결정자·당시 멤버십·시각·사유·연결된 후속 draft/publication을 불변 이력으로 남긴다. 중복 동일 명령은 같은 결과, 반대 결정/오래된 review는 409, 권한 회수 뒤 replay는 거절한다. 새 기준 작성이 필요한 수용은 기존 target-head draft → review → publish/keep/switch 경로로 연결한다. 과거 pin과 증빙을 직접 수정하지 않는다.
5. **독립된 작은 UI를 기존 본사 작성 화면에서 연결한다.** 예: `/ops/standards/rechecks`의 대기 목록/상세와 `OperationStandardRevisionReviews` 컴포넌트. old/new 원문·쪽·영향 항목·이미 진행 중인 점검을 보여 주고, “새 기준으로 검토”는 실제 초안/발행까지 연결한다. 범위가 적절하면 기존 `/ops/standards`의 하위 컴포넌트로 두어도 된다. 새 페이지를 만들면 metadata/QA manifest/readability 센서를 함께 등록한다.
6. **BFF와 조립까지 마무리한다.** 기존 `web/app/api/operation-standards/[[...operation]]/route.ts`는 경로 allowlist, 동일 origin, JSON/크기 제한, owner/HQ role, no-store를 강제한다. 신규 경로만 엄격히 추가하거나 전용 작은 BFF를 둔다. 기존 owner/HQ 작성 role을 broadening하지 않는다. API main/composition, generated OpenAPI, ports 계약 센서와 TESTING/HQ 기록을 한 묶음으로 갱신한다.

## 구현 전에 분리할 모호한 경계와 추천

이 세 항목은 단순 함수 연결로 숨길 수 없는 현재 모델의 경계다. 기존 결정으로 정할 수 있는 방향은 아래처럼 권한다. 새 프레임워크나 법정 기준값을 확정하는 작업은 아니다.

| 경계 | 근거 | 추천 및 제한 |
|---|---|---|
| 문서 버전 정체성/페이지 대응 | 업로드 docId는 contentHash이고 기존 span key는 doc/page뿐이다. 페이지 삽입/삭제·여러 excerpt/쪽의 정규화 기준은 미정이다. | immutable docId 유지 + 명시 old→new 관계를 채택한다. canonicalization/version을 저장하고, 대응이 모호한 페이지를 조용히 같은 쪽으로 간주하지 않는다. 첫 지원 포맷/페이지 대응 범위는 기존 파서 출력의 실제 표본으로 고정·표시한다. |
| 항목의 문서 참조와 성숙도 | `Grounding(kind=document)`는 M3 의미를 갖지만 현재 검증된 pageCount 공급/문서 admission은 없다. | 재검토용 출처 연결만으로 M3/자동 차단을 부여하지 않는다. 검증된 manifest에 대한 중립적 provenance 링크를 먼저 저장·읽는 방향을 권한다. 기존 grounding reader와의 호환을 설계하고, 실제 M3 승격을 포함하려면 기존 admission/소유자 기준을 먼저 충족해야 한다. |
| accepted/rejected 의미와 다중 span | 현재 테이블은 state 3개뿐이고 review ID/UNIQUE는 doc/page를 포함하지 않는다. 동일 항목의 여러 근거가 같은 new hash를 갖는 경우 근거가 접힐 수 있다. | accepted가 새 기준 발행인지 “현재 기준 유지 판단”인지 화면/감사/후속 동작에 동일하게 고정한다. **추천은 새 기준이 필요한 수용을 successor publication에 결속**, 기존 기준 유지 판단은 사유를 남기는 별도 명시적 결과로 표현하는 것이다. 실제 다중 span 반례를 먼저 만들고 근거 누락이 확인되면 기존 review ID를 보존하는 최소 자식 근거/식별 확장을 검토한다. 상태 이름만 바꿔 해결됐다고 하지 않는다. |

최종 업무 의미가 PLAN61/66 또는 기존 제품 명세로 결정되지 않는 부분은 짧은 결정 기록으로 PM·도메인 소유자와 연결한다(D66-12). 다른 독립 구현·로컬 반례 검증을 전역 승인 대기로 멈추지 않는다.

## 반드시 확인할 반례와 완료 조건

- 같은 span 결과로 문서를 재업로드하거나 reindex하면 새 pending 0. 같은 문서의 다른 쪽만 바뀌면 무관 항목 0. 같은 사건 중복/동시 처리에도 pending과 사건 완료 기록이 수렴한다.
- 새 contentHash/docId를 등록해도 **명시 oldDocId의 참조 항목**을 정확히 찾는다. 파일명 동일만으로 관계를 만들지 않는다. 다른 tenant/매장 문서·잘못된 manifest hash·존재하지 않는 page_idx·실패/파기 중인 새 인입은 거절한다.
- KP 성공 후 State 저장 실패, event 기록 후 worker 종료, review 저장 중 실패를 주입한다. processed가 누락된 review 처리를 숨기지 않고, 재개가 외부 인입을 무조건 중복 수행하지 않는다.
- owner/HQ 정상 조회·결정, store_manager/auditor의 허용 읽기, 직원/타매장/타tenant/철회된 권한의 음성을 **HTTP 및 raw app/authenticated RLS** 양쪽에서 확인한다. 단순 tenant-only 목록으로 출처/항목 정보를 누출하지 않는다.
- 결정의 CAS·동일 재전송·응답 유실·반대 결정 경합, review 이후 더 최신 문서 개정/후속 draft 변경, review ID와 타 publication의 잘못된 결속을 검증한다. 기존 0135 결속 반례를 이 새 관계에도 적용한다.
- 실제 웹 인수는 계정/매장만 준비한 뒤 **문서 업로드/출처 연결 → 개정본 지정 → 실제 worker 결과 → 영향 항목 목록 → 본사 결정/필요한 새 기준 발행 → 두 매장 수신/수행/본사 결과**를 관통한다. 파서/provider를 대체한 국소 시험과 실제 worker/parser 실행 증거를 구분하고, DB 업무 seed나 만들어 준 review ID만으로 제품 완료를 주장하지 않는다.
- 기존 HQ02/HQ03/S1/S2 흐름과 변경 영향 회귀를 유지한다. `test_distribution_engine_gaps.py`의 해당 부재 항목 (두 부재 항목은 PLAN_70 Phase 2에서 제거)은 production caller와 양성/권한·재실행 시험이 함께 존재할 때만 전환한다. `draft_declaration_from_document` (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) 등 다른 미결 엔진을 억지로 이 작업 완료에 포함하거나 부재 목록에서 일괄 삭제하지 않는다.

## 공유 파일·의존성·제출 형식

T1 전용 책임은 문서 재검토 domain/use case/adapter/API/UI/시험의 신규 작은 모듈이다. 다음 파일은 **root와 편집 범위를 먼저 맞춘다**: `knowledge.py`, `ingest_handler.py`, `ingest_worker.py`, `ingest_processor.py`, worker 진입점, `grounding_repository.py`, `declaration_distributions.py`, `ports/work_plan.py` 및 재수출, `operation_standards.py`, 본사 author/revision 컴포넌트, API main/composition, `test/conftest.py`, generated types, QA manifest, TESTING/PLAN61/66/실행 대장.

기존 migration 0101/0105와 0131/0133~0135를 고쳐 쓰지 않는다. 조사 시 migration-allocation의 다음 번호는 0136이었지만 **예약이 아니므로 root에게 배정받아야 한다**. RLS, audit/state CAS, source manifest/관계가 필요하면 같은 변경의 migration/port/DTO/테스트로 묶는다.

초기 테스트 출발점: `test/integration/test_standard_revision_review.py` (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원), `test/security/test_declaration_distribution_authority.py`, `test/security/test_knowledge_upload_authz.py`, `test/integration/test_knowledge_upload_pg.py`, `test/integration/test_okf_ingest_handler.py`, `test/integration/test_okf_ingest_queue.py`, 본사 S1/S2 경합·관계 시험. 목표 환경은 해당 작업의 사설 State/KP/Storage/worker와 사설 `.next`이며 root의 실행 중 DB/runner를 사용하지 않는다. 실행 전에 관련 HARNESS/e2e-control/OKF·LangChain 지침을 읽고, 실제 파서/framework API를 변경할 때 설치본/공식 문서를 확인한다.

제출은 최신 root baseline SHA에 대한 좁은 파일 manifest, source/DB migration 적용 범위, 실제 RED/GREEN·독립 검토, 실패/재시도 로그, 웹/worker/PG 증거, 실제 남은 조건을 포함한다. root 통합 뒤 전체 게이트와 PLAN66 완료 판정은 root가 수행한다.
