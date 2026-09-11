# PLAN_66 완료 판정 정정 — 2026-09-10

## 판정

이전의 `complete` 22개 집계는 PLAN_66 전체 수용 조건 충족을 나타내지 않았다. 모듈·가짜 외부 서비스·일부 PostgreSQL 테스트가 통과한 결과를 제품 기능 완료로 확대했다. 이를 철회한다. 외부 운영 검증만 남은 상태도 아니다. 실제 제품 경로와 연결되지 않은 코드와 구현 결함이 남아 있다.

이번 확인은 현재 소스와 기존 실행 증거를 대조한 완료 주장 감사다. 새 기능 구현, 전체 코드 리뷰, 새 테스트 실행 또는 출시 승인이 아니다. 과거 테스트 통과 기록은 보존하되 그 의미를 해당 시험 범위로 제한한다.

## 직접 확인한 제품 공백

| 영역 | 현재 소스에서 확인한 사실 | 완료라고 할 수 없는 이유 |
|---|---|---|
| GOV-01 동의 | [웹 BFF](../../../web/app/api/consents/route.ts)는 `/v1/control/consents`를 호출한다. [기존 서비스](../../../src/infrastructure/api/control_plane.py)의 `record_consent`는 같은 version 행을 UPDATE하고 `revoke_consent`도 기존 행을 수정한다 | 새 `consent_event_history`가 있어도 실제 동의 화면의 grant/revoke/regrant 이력을 보존하지 못한다. 기존 제품 경로 연결과 회귀가 필요하다 |
| GOV-02 반환·이탈 | [governance 저장소](../../../src/infrastructure/governance/store.py)의 manifest는 행 수를 세며 `return_cutoff_at`으로 원본 자료를 필터링하지 않는다. exported 처리는 전달받은 artifact ref를 기록한다 | 실제 자료 생성·기준시점 대사·기존 실행/승인/outbox의 종료와 늦은 결과 정산까지 입증되지 않았다 |
| GOV-03 파기 | 같은 저장소의 `record_purge_outcome`은 호출자가 보낸 status로 원장과 tombstone을 쓴다. 물리 삭제 실행 또는 삭제 영수증을 검증하지 않는다 | 원본이 남아 있어도 원장상 completed가 가능하다. [통합 시험](../../../test/integration/test_governance_lifecycle_pg.py)의 넓은 `pytest.raises(psycopg.Error)`는 실제 tombstone 차단과 중복 PK 오류를 구별하지 못한다 |
| BIL-03 반복 청구 | [recurring 원장](../../../src/infrastructure/billing/recurring.py)과 [transport 인터페이스](../../../src/infrastructure/drivers/recurring_billing.py)는 존재한다. composition/API/worker 스크립트에서 새 원장 서비스를 사용하는 호출을 확인하지 못했다 | 테스트에서 생성한 원장을 실제 청구 스케줄·공급자 charge/query와 연결하고 취소 경합까지 검증해야 한다 |
| BUD-03 원가 정정 | [도메인 집계](../../../src/domain/services/cost_evidence.py)는 allocation_ref별 최신 version만 선택하지만 [저장소](../../../src/infrastructure/billing/cost_evidence.py)는 배부 상한 계산에 해당 source의 과거 version 전체를 합한다 | 같은 원천 100에서 배부 v1=60을 v2=80으로 정정하면 저장소는 140으로 간주해 거절할 수 있다. 저장·집계의 버전 의미를 맞춘 회귀가 필요하다. 소스 대조에서 발견한 문제이며 이번에 실행 재현한 것은 아니다 |
| SUP 본사 문의 | [지원 서비스](../../../src/infrastructure/api/internal_operations.py)는 본사 문의를 platform으로 보내지만 platform 배정은 `not configured`로 거절한다 | 직원→매장 담당자 경로 시험으로 본사→제품 운영지원 종결까지 완료했다고 할 수 없다. 독립 CS 인수도 미실행이다 |
| OBS 관측 | [합성 probe](../../../scripts/checks/smoke_langfuse_delivery.py)와 fake HTTP 시험·운영 런북은 존재한다 | 배포 workflow에서 해당 probe를 호출하는 연결과 실제 자체 호스팅 프로젝트 수신/조회·회전·복원 증거가 없다 |

## 완료 상태 철회 항목

아래 17개는 `complete`에서 `in_progress`로 되돌린다. 이미 작성한 코드와 과거 실행 증거를 삭제하거나 실패한 것으로 재분류하지 않는다. 철회 사유는 PLAN_66의 수용 조건 미충족이다.

| 작업 | 아직 필요한 것 |
|---|---|
| BUD-02 | 미정산 목록/운영 알림의 실제 연결과 복구 시나리오 인수 |
| BUD-03 | 저장소와 도메인의 배부 version 의미 일치 및 독립 검토 |
| DEP-02 | API·worker뿐 아니라 필수 Job까지 동일 bundle/manifest·복구 범위 확인, 실제 후보 증거 |
| DEP-03 | 실제 후보/승격 실패·취소 복원 및 staging 복원 시간. 가짜 jq 응답은 실제 jq 의미를 입증하지 않음 |
| OBS-01 | 미설정/틀린 키/정상 키의 실제 프로젝트 인증 구분 |
| OBS-02 | 운영 digest·스토리지·네트워크와 재기동 후 프로젝트/자료 보존 |
| OBS-03 | 배포 후보에 probe 연결, 실제 OTLP→정확한 프로젝트 조회 검증 |
| OBS-04 | 실제 키 폐기·보존 삭제·백업 복원·업그레이드 인수 |
| POS-04 | 계획이 요구한 장애 후 원천 총액/행 수 대사 시나리오와 지원 원천 계약 |
| BIL-03 | production caller·공급자 호출/조회·스케줄과 취소 경합 연결 |
| BIL-04 | 합의된 과금/취소/세금/유예/환불 정책과 실제 청구 결과 연결 |
| SUP-01 | 본사 문의의 실제 담당자·수신 목적지 및 접근 경계 |
| SUP-02 | 본사 문의를 포함한 고객 확인/종결, 두 매장 분리와 브라우저 관통 |
| SUP-03 | 구현에 참여하지 않은 CS 담당자의 문서·도구만으로 수행한 인수 |
| GOV-01 | 기존 동의 화면/차단 로직과 새 불변 이력의 단일 쓰기 경로 |
| GOV-02 | 기준시점 자료 반출·집행 직전 차단·진행/미확정 결과 대사·제한 접근 회수 |
| GOV-03 | 검증 가능한 삭제 효과·영수증·보존 사유·복원 후 재삭제 및 노출 차단 |

QA-01·QA-02·IAM-03·POS-01·BUD-01의 기존 완료 표시는 이번 감사에서 변경하지 않았다. 이는 이번에 해당 5개의 전체 정확성을 새로 승인했다는 의미가 아니다. 나머지 작업도 원래 상태를 보존한다. 45개 전체 최신 인수 판정과 출시 게이트 8개는 완료되지 않았다.

## 이후 완료 판정 원칙

1. 해당 작업의 PLAN_66 수용 조건을 그대로 사용한다. 구현이 어렵다는 이유로 조건을 모듈 시험 수준으로 바꾸지 않는다.
2. 제품 기능은 실제 caller와 UI/API→저장→worker/외부 효과→조회 경로를 확인한다. helper나 테이블 존재만으로 닫지 않는다.
3. 테스트가 상태·성공 영수증을 스스로 제공하는 범위와 실제 결과를 검증하는 범위를 명시한다. 넓은 예외 단언으로 실패 원인을 대신하지 않는다.
4. 현재 코드에 대한 영향 회귀와 필요한 독립 인수가 끝나야 완료로 변경한다. 과거 전체 suite 수치를 최신 변경의 통과 증거로 쓰지 않는다.
5. 최신 상태는 [실행 대장](implementation-status.json), 이전 판정과 정정 사건은 [누적 로그](execution-log.jsonl)에 보존한다.
