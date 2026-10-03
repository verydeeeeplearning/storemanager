# PLAN68 의존·외부 보류·인수 경계 — C01/Q01 기준선

2026-10-03. 실제 기존 6파일 국소 검증과 읽기 전용 조사 기준이다. PLAN66이나 PLAN68의 완료/출시 상태를 이 문서로 승격하지 않는다.

| 의존 영역 | 현재 확인한 자산/상태 | PLAN68가 구현해야 할 연결 | 다음 인수/소유 |
|---|---|---|---|
| SPEC·포트 계약 | 기존 ManagerCase/runtime contract 국소 시험 통과 | 질문/대화/위임/지속 책임·next-action·새 scope 계약 | C02/K01/U01, 통합 담당의 SPEC·TESTING 동기화 |
| 새 대화 저장 | 공유 트리의 새 test_manager_conversation_contracts.py가 수집 당시 대상 모듈을 찾지 못함 | domain 계약 GREEN, 뒤이어 repository/API·RLS·멱등 접수 | K01~K04, Q01 재수집/Q02 |
| 실제 PG | conftest 기본 5433/storeos, 해당 포트 닫힘. 컨테이너 정지 | 소유가 분리된 local 환경 준비; 기존 migration/checkpointer 설치 및 실제 role 확인 | 통합 담당 환경 준비 이후 Q02; 이번 작업에서는 reset 금지 |
| 자동화/재개 | cron→event 기존 scheduler와 진입점 존재; 현재 goal trigger 거부 | 기존 due 소유자를 조사하고 commitment→claim→run 결속·복구 연결 | K05~K08/Q03 |
| 사람 승인·효과 | 기존 Case control/approval/outbox 자산 | 새 책임과 preview의 결속, 부모 stop barrier, 최신 인가 | K09/K10/Q04. M2 통과가 외부 효과 인수를 대체하지 않음 |
| 첫 마진 자료 | 인간 menu-costs/sales-entries API 존재 | 성공 commit에서 K07 event 생산; 부분 실패와 다른 영업일을 구별 | K07/U09/Q03-Q04. 인간 전용 observation 쓰기 사칭 금지 |
| 제품 UI | 기존 화면·단발 패널 유지 | opt-in durable 대화, 실제 모바일 텍스트 접수·재진입·ACK | U02~U10/Q02-Q04 |
| 보존/반환 | PLAN66 기존 반환·파기와 근거 문서 존재 | 새 대화·기억·음성 객체의 실제 포함·권한 철회·삭제 후 재인입 차단 | K15/Q06, 음성 Q07, 최종 설정 Q09 |
| 실제 모델 | 현 프레임워크/gateway·budget 재사용 | 실제 pinned model이 허용 도구·새 자료로 다음 행동 변경 | Q05 L2. 고정 응답 91개 회귀로 증명하지 않음 |
| 실제 음성 | provider/동의·보존/처리 범위 결정 필요 | adapter·실 기기/실 provider·오류 복구 | K16/Q07. 텍스트 부분 범위와 전체 완료 구별 |
| 클라우드·시크릿 | GCP 실제 작업/회전 기존 보류 | 로컬 선언·복구 검증과 실제 환경 rollout 분리 | 기존 운영 소유자/K18/Q09. 로컬 구현 차단 사유로 과대 해석하지 않음 |
| 카카오·외부 전달 | 기존 카카오 외부 알림 보류 | 승인된 범위의 보고 상태·도달 부재를 정직하게 표시 | K13/Q06; fake receipt로 채널 완료 금지 |
| LAB-01 | 독립 전문가 사인오프와 canonical readiness 조건 유지 | 새 UI에서 기존 검수 범위를 우회하지 않음 | 기존 담당자; 정식 제품/manifest 범위 변경 없이 숨김 면제 불가 |
| 현장 효과 | 이번 작업에 고객 관찰 없음 | 점주+직원+본사+지원의 전체 부담·복구·비용 baseline | Q10/L3. 테스트 수를 고객 효과로 전환하지 않음 |

## 판정의 독립성

G68-LOCAL은 명시된 local 통합 범위의 결과이고 현재 수행한 91개 기존 센서보다 넓다. G68-PILOT은 canonical readiness의 현재 제품 범위와 실 사용 모델/채널/운영 조건을 추가로 요구한다. G68-EXPAND는 실제 현장 관찰을 요구한다. 현재 세 gate 중 어느 것도 이 기준선으로 통과한 것이 아니다.

PLAN66의 2026-09-11 local-continuation 문서는 과거 사설 로컬 통합 결과다. 그 문서의 pass 수·실 DB 준비·provider 상태를 현재 컴퓨터 상태나 PLAN68 성과로 복사하지 않는다. 이번에 확인한 로컬 컨테이너 정지는 과거 구현 부재를 의미하지 않으며 현재 검증 준비가 필요하다는 뜻이다.

진행 중인 다른 에이전트의 새 RED import 오류는 기존 외부 gate와 다른 사건이다. 먼저 K01 구현 상태와 재수집을 대조하고, hosted 연결이나 임의 DB reset으로 해결하려 하지 않는다.

## 후속 환경 관측

root의 별도 조치로 생성된 PLAN68 전용 PostgreSQL을 QA가 읽기 전용으로 확인했다. 새 container ID 일치, PG 16.15, 127.0.0.1:55468, storeos_plan68_test 접속은 확인됐고 schema migration ledger·tenants·checkpoints는 아직 없었다. 따라서 'PG 서버 준비'는 진전됐지만 '실 schema/RLS/checkpointer 인수'는 여전히 남았다. [후속 증거](evidence/qa-baseline-isolated-pg-followup.json)는 최초 snapshot과 분리한다. 기존 DB를 기동·초기화한 증거가 아니다.
