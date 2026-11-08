# R4 조사 · P71-F017 사고·설비·안전 사건 대응과 복구

조사일: 2026-10-17. 읽기 전용 조사이며 소스, 시험, 마이그레이션은 수정하지 않았다. 작업 트리는 `C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저`(브랜치 `codex/plan71-handoff-20261017`)이고, 아래 경로는 모두 이 트리 기준이다.

## 절 목록
1. 작업표 요구
2. P71-F017 · 현재 구현
3. 작업표 대비 공백
4. 질문별 확인 결과 (클라이언트 결정 필드, 복구 증거 결속, 긴급 연결과 승인 대기)
5. 첫 반례 시험 후보
6. 구현 크기와 사용자 결정
7. 권장 구현 순서와 충돌 지점

## 1. 작업표 요구 (docs/release/plan71/feature-work-packages.md:277-291)

- 구현할 차이: 사건 분류, 검토된 runbook, 책임자, 사람 연결, 복구 증거 연결. 긴급 연결을 승인 대기로 지연시키지 않는다.
- 입력 → 정본 → 결과: 사고 신고, 신호, 검토된 runbook이 incident, 담당, 복구 증거가 된다. 복구 책임과 실제 증거를 추적한다. 모델 단독 안전 확정, 자동 112/119/기관 신고, 시설 원격제어는 제공하지 않는다.
- 정상 인수 view-017.normal: 확인된 위험에 맞는 사람 연결과 복구 추적.
- 실패·회복 인수 view-017.edge: 긴급 상황에서 승인 대기 지연, 자동 기관 신고, 모델 안전 확정이 없다.
- 효과·판정: 사람의 실제 판정과 회신을 별도 증거로 보존하고, 모델 응답으로 대체하지 않는다.
- 분석 초점: 위험 과소평가, 긴급 연결 지연, 잘못된 종결.

## 2. P71-F017 · 현재 구현

- 현재 구현: 접수(`src/infrastructure/api/incidents.py:491-542`), 사실 추가(`:707-737`), 확인(`:739-769`), runbook 단계 기록(`:771-807`), 종결 증명(`:809-846`), 재개(`:848-880`), 인수(`:882-914`), 연락 미리보기(`:916-951`)가 모두 있다. 상태 전이는 도메인(`src/domain/entities/incident.py:296-552`)과 DB 트리거(`src/infrastructure/persistence/migrations/0058_f09_incident_lifecycle.sql:181-257`)가 이중으로 제한한다. 심각도는 서버가 계산한다(`src/application/use_cases/incidents.py:17-33`). 이력은 append-only이며 RLS가 적용된다(`0058...sql:259-302`).
- 자동 기관 신고와 원격제어 부재는 구현과 시험으로 고정되어 있다. 해당 경로 4개는 404이고(`test/integration/test_incident_pg.py:222-230`), 응답에는 `externalEffectPerformed=false`, `executionPerformed=false`, `INCIDENT_LIMITATIONS`가 실린다(`incidents.py:361-371`). 모델이 incident를 쓰는 경로는 `src` 전체에서 찾지 못했다.
- 사람 우선 안내는 문자열 코드 하나뿐이다. 안전·의료 유형은 `call_112_or_119_directly`, 개인정보·보안은 담당자 연락, 그 외 S3는 책임자 연락이다(`src/domain/services/incident_case_projection.py:41-54`).
- 없는 것: runbook 등록 경로, 복구 증거의 실재 확인, 심각도 재평가, 긴급 연결 실행 경로, 책임자 지정과 에스컬레이션, 연락 대상의 서버 보관 정보 확인. 상세는 3절이다.

## 3. 작업표 대비 공백

### 3.1 항목별 대조표

| 작업표 항목 | 판정 | 근거 |
|---|---|---|
| 사건 분류 | 부분 | 유형은 클라이언트가 고르고, 심각도는 클라이언트가 답한 두 불리언으로 계산한다. 이후 재평가 경로가 없다 (공백 1, 2). |
| 검토된 runbook | 사실상 없음 | 운영에서 runbook을 등록하는 코드가 없다 (공백 3). |
| 책임자 | 부분 | 확인한 사람이 곧 책임자가 되며, 다른 사람 지정과 기한 경과 에스컬레이션이 없다 (공백 7). |
| 사람 연결 | 문자열 안내와 미리보기뿐 | 실행 경로가 없다 (공백 5, 6). |
| 복구 증거 연결 | 없음 | 증거 참조는 형식만 검사한다 (공백 4). |
| 긴급 연결을 승인 대기로 지연시키지 않음 | 구현 대상이 없어 비어 있음 | 유일한 연결 API가 승인 대기 계약이다 (공백 5). |
| 자동 기관 신고, 모델 안전 확정, 원격제어 없음 | 충족 | 404 시험과 `INCIDENT_LIMITATIONS`. |

### 3.2 공백 목록

1. **심각도가 클라이언트 진술 두 개로 결정되고, 사실이 늘어도 다시 계산하지 않는다 (위험 과소평가).**
   - 접수 본문의 `currentDanger`(`incidents.py:104`)와 `majorOperationalImpact`(`:105`)를 그대로 `classify_incident_severity`에 넣는다(`:494-498`). 안전·의료와 개인정보·보안만 유형으로 S3가 고정되고(`use_cases/incidents.py:25-26`), 나머지 유형은 두 불리언이 모두 거짓이면 S1이다(`:31-33`). 예를 들어 화재를 `facility_issue_reported`로 신고하고 `currentDanger=false`로 답하면 S1이며, 사람 우선 안내(`incident_case_projection.py:52`)가 붙지 않고 점주 주의 등급도 DECISION에 그친다(`:57-63`).
   - 심각도, 신뢰도, 유형은 DB 트리거가 갱신을 막는다(`0058...sql:188-205`). 뒤에 점주가 `known` 사실로 위험을 확인해도(`incidents.py:730-732`) 심각도를 올리는 API도 도메인 함수도 없다. 즉 과소평가를 고칠 방법이 없다.
   - 사실의 `fact_code`는 열린 어휘이고(`:85-87`) 심각도 계산은 사실을 읽지 않는다.
2. **시각을 클라이언트가 정하고 상한이 없다.**
   - `startedAt`, `nextCheckAt`(`:102-103`), `occurredAt`(`:141`, `:147`, `:155`)는 클라이언트 값이다. 도메인은 시각이 뒤로 가는 것만 막고(`incident.py:314-315`) 미래 값은 막지 않는다. 신호 경로만 서버 시각으로 미래 관찰을 거절한다(`incidents.py:558-559`).
   - `nextCheckAt`에 최대 간격이 없다. 직원이 안전 사고를 접수하며 확인 기한을 수년 뒤로 두면, 케이스 만료 시각(`incident_case_projection.py:83-86`)도 함께 밀린다. 기한이 지난 사건을 찾아 올리는 워커도 없다(`src/infrastructure/runtime/incident_signals.py:63-84`는 생성 신호만 읽는다).
   - `startedAt`은 runbook 선택의 기준 시각이기도 하다(`incidents.py:503`). 클라이언트가 유효 기간을 고를 수 있다.
3. **검토된 runbook을 등록하는 경로가 없다 (읽는 곳은 있고 쓰는 곳은 없다).**
   - 앱 역할은 `incident_runbook_versions`에 SELECT만 가진다(`0058...sql:304`, `:308`). `src`에서 INSERT하는 곳이 없고, 행을 넣는 곳은 시험 하나뿐이다(`test/security/test_incident_rbac_rls.py:63`).
   - 결과적으로 운영 DB에서는 모든 incident가 `blocked_unreviewed`이고, 단계 기록은 항상 409다. 시험이 이를 정상으로 고정한다(`test/integration/test_incident_pg.py:99-100`, `:140-152`). 점주 화면도 같은 이유로 단계 버튼을 만들지 않는다(`web/lib/incident-closure.ts:11-16`).
   - 등록된 runbook이 있어도 종결은 단계 완료를 요구하지 않는다(공백 4의 종결 조건 참조). `forbidden_actions`는 조회 응답에만 실리고(`incidents.py:326`, `:979-980`) 실행 쪽에서 쓰이지 않는다(0082 주석상 감사 기록).
4. **복구 증거가 서버 보관 증거와 결속되지 않는다 (잘못된 종결).**
   - 종결 본문의 `evidenceRefs`와 `residualRiskRef`는 정규식 형식만 본다(`incidents.py:156-157`, 도메인 `incident.py:85-91`, `:177-178`). 어떤 테이블도 조회하지 않는다. DB는 형식조차 확인하지 않고 배열이 비어 있지 않은지만 본다(`0058...sql:143`, `:152`).
   - 시험이 이를 증명한다. 존재하지 않는 `evidence:human-handoff`로 종결이 성공한다(`test_incident_pg.py:154-171`). `evidence:done`, `risk:none`도 같다(`:475-488`).
   - 접수 요약 참조도 같다. `redacted_summaries` 테이블이 있으나(`0078_redacted_summaries.sql:10`) incidents에는 FK도 존재 확인도 없다(`0058...sql:54-57`, `incidents.py:99-101`).
   - 종결 조건이 약하다. 종결은 사실 1건, 단계 1건, 책임자 외 확인자를 요구하지 않는다(`incident.py:498-524`). S3 사건도 확인 뒤 즉시 `false_alarm`이나 `restored`로 닫을 수 있다.
   - 복구 신호를 읽는 쪽도 없다. 연동 장애 사건은 outbox가 dead_letter가 된 것을 읽어 열리지만(`incident_signals.py:77-80`), 그 outbox가 이후 성공했는지 확인하는 경로가 없다.
5. **긴급 연결 경로가 없고, 유일한 연결 API는 승인 대기 계약이다.**
   - `POST /v1/incidents/{id}/approval-request`는 R3, A1 미리보기만 반환한다(`incidents.py:299-316`). `approvalCreated=false`, `outboxCreated=false`가 고정 리터럴이다(`:312-313`). 미리보기를 받아 승인과 outbox를 만드는 소비자는 `src`에 없다(`prepare_incident_contact_preview` 호출처는 `incidents.py:927` 하나이고 시험 외 소비자 없음). 웹도 이 경로를 호출하지 않는다(`web/lib/api/generated.ts:138`, `:522-523`에 타입만 있다).
   - 따라서 "긴급 연결을 승인 대기로 지연시키지 않음"은 위반이 아니라 구현 자체가 없다. 긴급 상황에서 점주가 받는 것은 안내 문자열 하나뿐이다(`incident_case_projection.py:36-38`). 누구에게 어떻게 연결할지, 연결했는지, 회신이 왔는지를 기록하는 곳이 없다.
6. **연락 대상의 동의와 최신성을 서버가 확인하지 않는다.**
   - `consentOrContractRef`와 `lastConfirmedAt`은 클라이언트 값이다(`incidents.py:174-178`). 도메인은 형식과 "미래가 아님"만 본다(`src/domain/services/incident_contact.py:41-44`, `:91-92`). 연락처 정본과 동의 정본에 대조하지 않는다.
   - 채널은 `kakao`, `sms`, `automated_call`이다(`:21-24`). 사람이 응답했는지 별도 증거로 남기는 구조가 없다. 작업표의 "사람의 실제 판정과 회신을 별도 증거로 보존"에 해당하는 테이블이 없다.
7. **책임자 지정이 자기 자신으로 고정된다.**
   - 확인한 사람이 `owner_ref`가 되고(`incident.py:431`), 인수한 사람도 자기 자신이다(`:492`). 인계 대상을 고르는 필드는 계약에 없다(`web/lib/incident-closure.ts:232-235`). 케이스 투영의 담당은 항상 미지정이다(`incident_case_projection.py:80-81`).
   - 확인하지 않은 `reported` 상태의 책임자는 없고, 확인이 늦어지는 것을 올리는 에스컬레이션이 없다.
8. **DB 불변식에 INSERT 쪽 트리거가 없어 다른 작성자가 우회할 수 있다.**
   - 제약 트리거는 BEFORE UPDATE뿐이다(`0058...sql:255-257`). 앱 역할은 incidents에 INSERT 권한이 있다(`:305`). 직접 INSERT하면 상태 `resolved`를 닫음 증명 없이 넣을 수 있고, 심각도와 유형 정합성, 초기 version 1, 초기 state `reported`를 DB가 강제하지 않는다. 심각도는 유형과의 관계 제약이 없다(`:40`).
   - 증거 배열의 원소 형식도 DB에 없다 (공백 4).
9. **화면 능력과 백엔드 권한이 어긋난다.**
   - 백엔드에는 있는데 화면이 없는 것: runbook 단계 기록(409로 막혀 있어 의도적), 연락 미리보기, 수동 신호 증명(`/v1/incidents/manual-signal-attestations`). 반대로 직원은 접수만 할 수 있고(`_REPORT_ROLES`, `incidents.py:73`) 목록과 상세는 403이다(`test_incident_pg.py:103-108`). 직원이 접수 뒤 자기 신고의 처리 결과를 볼 수 없다.
   - 수동 신호 경로는 `humanConfirmed`를 본문으로 받는다(`incidents.py:118`, `:651-652`). 관리 역할이 확인했다고 진술하면 단일 신호로 사건이 열린다(`incident_signal.py:104-110`, `:219-220`). 이는 설계된 사람 증명이지만, 신호 원본이 서버 보관 근거와 결속되지 않는다는 같은 약점을 가진다.

### 3.3 이미 충족된 항목 (회귀 방지 대상)

- 직원, 감사, 타 테넌트는 사실 추가와 인수가 403이다(`test_incident_pg.py:398-415`). 관리 역할 집합은 웹과 일치 시험이 있다(`test/harness/test_incident_manage_role_parity.py`).
- 사실 `known`의 검증자는 본문이 아니라 호출자 신원으로 채워진다(`incidents.py:730-732`, `test_incident_pg.py:374-375`). 접수 본문은 `known`을 받지 않는다(`incidents.py:91`).
- 신호 경로에서 런타임 커넥터 위조를 거절한다(`incidents.py:649-650`, `test_incident_pg.py:233-256`).
- 낡은 버전 재전송은 409이고 상태가 변하지 않는다(`test_incident_pg.py:379-390`, `:443-446`).

## 4. 질문별 확인 결과

### 4.1 클라이언트가 심각도, 종결, 복구 완료를 직접 정하는 필드가 있는가

- 심각도 필드: 없다. `severity`와 `confidence`는 요청 본문에 없고 서버가 계산한다(`incidents.py:95-106`, `use_cases/incidents.py:53-57`). 다만 입력이 되는 `currentDanger`, `majorOperationalImpact`, `incidentType`은 클라이언트 진술이고, 이후 사실이 늘어도 재계산되지 않는다 (공백 1).
- 종결 필드: 있다. `resolutionCode`(restored, contained, false_alarm, human_handoff)를 관리 역할이 직접 고른다(`incidents.py:154`). 이것은 "사람의 종결 증명"이라는 설계상의 의도이며 응답에 `determinationScope=operational_human_attestation_only`가 붙는다(`:223-225`). 문제는 이 선택을 뒷받침하는 서버 보관 근거를 요구하지 않는다는 점이다 (공백 4).
- 복구 완료 필드: 별도 필드는 없다. `resolutionCode=restored`와 증거 참조 문자열이 복구 완료의 유일한 표현이다.
- 시각 필드: `startedAt`, `nextCheckAt`, `occurredAt`가 클라이언트 값이다 (공백 2).
- 사실 신뢰도: `FactBody.confidence`(`incidents.py:136`)를 관리 역할이 임의 0~1로 넣는다. 웹은 상태별 고정값을 보낸다(`web/lib/incident-closure.ts:197-202`).

### 4.2 복구 증거가 서버 보관 증거에 결속되는가

아니다. 증거는 `evidence:...` 형태의 불투명 문자열이며 조회 대상 테이블이 없다. `redacted_summaries`처럼 서버가 보관하는 본문이 있는 저장소가 있는데도 incident 쪽 참조는 FK 없이 형식만 맞는다. 시험 이름과 근거는 3.2의 공백 4에 있다.

### 4.3 긴급 연결 경로가 승인 대기를 거치는가

현재 긴급 연결 경로가 없다. 안내 문자열은 승인 없이 즉시 응답에 실리므로 지연은 없다. 그러나 외부 사람에게 실제로 연락하는 유일한 계약은 R3, A1 승인이며(`incident_contact.py:56-58`), 승인 생성과 발송 소비자가 연결되어 있지 않다. 긴급 연결을 구현하는 순간 이 계약을 그대로 재사용하면 승인 대기 지연이 생기므로, 승인 없이 허용할 연결의 범위를 먼저 정해야 한다 (6절 질문).

## 5. 첫 반례 시험 후보

1. `test_closure_rejects_evidence_ref_not_held_by_server` (통합, PG)
   - 실패해야 하는 이유: 지금은 존재하지 않는 `evidence:*` 참조로 종결이 200이다(`test_incident_pg.py:154-171`). 서버 보관 증거에 없는 참조는 422 또는 409여야 한다.
   - 필요한 픽스처: `_seed`(`test_incident_pg.py:24-43`), 접수와 확인을 끝낸 incident, 같은 매장의 정상 증거 행 1건과 없는 참조 1건. 정상 증거 저장소가 먼저 필요하므로 증거 행은 신규 테이블이나 기존 `redacted_summaries`(purpose 추가 필요) 중 선택해야 한다.
2. `test_later_verified_danger_raises_severity_and_human_first` (통합, PG)
   - 실패해야 하는 이유: `facility_issue_reported`, `currentDanger=false`로 접수하면 S1이다(`use_cases/incidents.py:31-33`). 이후 관리 역할이 `known` 사실 `current_danger`를 더하면 심각도가 S3로 올라가고 `humanFirstCta`가 나와야 하나, 심각도는 트리거가 고정한다(`0058...sql:188-205`).
   - 필요한 픽스처: `_open_incident`를 유형과 불리언 인자로 일반화한 헬퍼, 확인 단계까지 진행한 incident.
3. `test_emergency_contact_is_delivered_without_a1_approval_wait` (통합, PG)
   - 실패해야 하는 이유: S3 사건에서 사전 등록된 내부 책임자에게 연결하는 경로가 승인 행 없이 기록되고 수신 증거가 남아야 한다. 지금은 `approvalCreated=false`인 미리보기만 있고 연결 기록 테이블이 없다(`incidents.py:299-316`).
   - 필요한 픽스처: 연락처 정본(사전 등록 책임자와 동의), 시험용 알림 adapter(외부 효과 차단), 승인 행 수 0 단언.

추가 후보(단위): `test_runbook_registry_has_a_writer`(운영 경로로 runbook 등록 후 새 incident가 `reviewed_frozen`이 되는지), `test_s3_closure_requires_completed_runbook_steps`(`incident.py:498-524`에 조건이 없어 실패), `test_incident_insert_rejects_resolved_without_attestation`(INSERT 우회, `0058...sql:255-257`), `test_next_check_at_has_a_maximum`(수년 뒤 기한 거절).

## 6. 구현 크기와 사용자 결정

- 구현 크기: L. 이유는 다음과 같다. (a) runbook 등록과 검토 서명 경로, (b) 증거 저장소와 종결 결속, (c) 심각도 재평가와 이를 허용하는 마이그레이션 변경(트리거 `188-205` 수정), (d) 긴급 연결 실행, 연락처 정본, 회신 증거 테이블, (e) 책임자 지정과 기한 경과 에스컬레이션이 각각 M이고 서로 마이그레이션을 공유한다. (a)와 (c)는 각각 반나절에서 1일(S에서 M)이고 (b), (d)가 가장 크다.
- 사용자 결정이 필요한가: 예. 질문: 긴급 상황에서 승인 없이 즉시 실행해도 되는 연결 범위는 어디까지인가(점주 앱 내 알림과 사전 등록된 내부 책임자 호출만 허용하고, 외부 SMS와 자동 전화는 A1 승인을 유지하는가)?
- 두 번째 결정 후보: runbook의 검토 서명을 누가 어떤 경로로 하는가(운영자 전용 내부 API인지, 마이그레이션 시드인지).

## 7. 권장 구현 순서와 충돌 지점

권장 순서:
1. 심각도 재평가 (공백 1). 다른 항목과 독립이며 위험 과소평가를 가장 직접 줄인다. 트리거 변경 마이그레이션 1개와 도메인 함수 1개다.
2. 시각 상한과 INSERT 불변식 (공백 2, 8). 같은 마이그레이션에서 처리한다.
3. 복구 증거 저장소와 종결 결속 (공백 4). 시험 후보 1이다. 종결 조건(사실, 단계, 확인자)도 함께 정한다.
4. runbook 등록 경로 (공백 3). 증거 결속이 먼저 있어야 단계 증거를 같은 방식으로 묶을 수 있다.
5. 책임자 지정과 에스컬레이션 (공백 7). 기한 경과 워커는 `src/infrastructure/runtime/incident_signals.py`와 `src/infrastructure/composition/runtime.py:2285-2294`, `:2727-2735`에 붙는다.
6. 긴급 연결 (공백 5, 6). 사용자 결정이 선행되어야 하므로 마지막에 둔다.

같은 파일을 건드리는 충돌 지점:
- `src/infrastructure/persistence/migrations/0058_f09_incident_lifecycle.sql`의 `app.restrict_incident_update`와 INSERT 트리거: 공백 1, 2, 4, 8이 모두 닿는다. 기존 마이그레이션을 고치지 말고 새 번호로 `CREATE OR REPLACE FUNCTION`을 해야 한다(적용 이력 보존).
- `src/infrastructure/api/incidents.py`: 본문 모델(`:95-188`)과 서비스 메서드가 모든 공백에 걸린다. 한 번에 하나씩 병합하지 않으면 충돌한다.
- `src/domain/entities/incident.py`: `close_incident`(`:498-524`), `_advance`(`:296-334`)가 공백 1, 2, 4, 7에서 겹친다.
- `src/domain/services/incident_case_projection.py`: 공백 1(주의 등급 재계산), 7(담당자 투영)이 겹친다.
- `test/integration/test_incident_pg.py`: 기존 시험이 약한 종결(`:154-171`, `:475-488`)과 `blocked_unreviewed`(`:99-100`)를 정상으로 고정하므로, 공백 3, 4를 구현하면 이 시험들을 의도적으로 고쳐야 한다. 그 수정은 "시험으로 앱 버그를 가리지 않는다" 원칙에 따라 근거와 함께 기록한다.
- 다른 기능과의 접점: `redacted_summaries`(F08 고객 사례와 공유, `0078...sql:14`), 연락 승인 계약(F03 결원 연락, F019 영역의 `A1` 계약)과 연락처 정본.
