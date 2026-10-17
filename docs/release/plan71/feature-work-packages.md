# PLAN71 기능별 구현 작업표

작성일: 2026-10-10 · 후속 구현자: Claude · 전체 기능의 구현·인수 작업표. 현재 단계와 부분 구현은 실행 대장·공통 인계를 따릅니다.

[PLAN71 정본](../../plans/PLAN_71_adlc_engine_product_completion.md)의 순서와 검증 규칙을 적용합니다. 현재 기능의 상세 설계는 [71개 적용표](../../design/adlc-engine-feature-application-20261010.md), 변경되는 실행 상태는 [실행 대장](implementation-status.json)이 소유합니다. 이 문서의 카드에는 고정된 작업·인수 기준을 기록하며 완료 체크를 중복 관리하지 않습니다.

64개 기능을 하나씩 현재 경로 대조→차이 구현→같은 후보 검증→연결/외부 인수로 진행합니다. 이미 동작하는 기능은 재작성하지 않습니다. 아래 정상/실패 사례는 설계이며 아직 작성·실행된 시험이 아닙니다. 보안·금전·경합·복구 등 위험에 필요한 추가 사례는 구현 때 확정합니다.

## 1. 작업표 읽는 법

- F001~F064는 view-001~064의 구현 작업 번호입니다. 기존 F01~F10 제품 ID와 구분하려고 항상 P71-F 접두사를 사용합니다.
- 숫자로 표시한 다른 기능의 선행 조건은 view 번호입니다. 예를 들어 “053 artifact ACL”은 문서 기능 전체 완료가 아니라 그 기능의 파일 버전·권한 계약을 뜻합니다.
- M은 기본 폴더, W는 최신 P6 작업 트리입니다. 전체 경로는 PLAN71 §2와 설계 JSON에 있습니다. 아래 경로는 존재 확인 당시의 탐색 시작점입니다. 그 파일만 수정하면 된다는 뜻이나 실행 통과 증거가 아닙니다.
- 신규 계약이면 domain/port부터 정의하고 application/use case→infrastructure adapter→API/BFF/UI를 연결합니다. 기존 계약이면 현재 서비스를 재사용하고 없는 부분만 보강합니다.
- 매 기능은 참조된 기존 test부터 확장합니다. 아직 test가 없으면 실제 API/PG/브라우저 경계를 검증하는 fixture·oracle를 만듭니다. 미구현 기능을 fake 결과로 채워 통과시키지 않습니다.
- 전 기능은 C00 기준선과 C02 식별 계약을 사용합니다. 새 모델 호출은 예산 예약/정산,새 자료 접근은 현재 권한/동의,새 외부 효과는 정확한 승인/outbox/receipt가 선행입니다. 공통 플랫폼 전체 완료까지 기다릴 필요는 없습니다.
- C단계는 같은 후보의 실제 결과, D단계는 필요한 연결/실provider/사람 조건입니다. local_verified와 accepted를 구분합니다. 미래 파일 경로·함수 이름은 구현 전에 현재 위치와 대조합니다.

## 2. 제품 기능64개

### P71-F001 · 지속 대화와 질문·업무 접수

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-001 · 원문 F01, SMB-07, P68-K03, P68-K04, P68-U03, P68-U04, P68-U01, P68-U02, P68-Q02 |
| 현재 코드 단서 | existing · W: `src/infrastructure/api/manager_conversations.py`<br>W: `src/infrastructure/agents/manager_agent.py`<br>W: `test/integration/test_manager_agent_composition_pg.py` |
| 필요한 하위 계약 | 기존 대화·멱등 접수·현재 권한 |
| 구현할 차이 | 모호한 요청·복수 업무·재방문 평가 연결 |
| 입력 → 정본 → 결과 | 메시지·화면 문맥·현재 매장 → conversation/message와 접수 영수증 → 접수한 항목과 저장된 업무가 일치하고 중복 접수 없음 |
| 정상 인수 | view-001.normal: 질문과 업무를 섞은 요청을 구분해 검토한 항목만 접수 |
| 실패·회복 인수 | view-001.edge: 응답 유실 뒤 같은 message key 재전송; 접수 수 불변 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 실제 의도 구분과 검토/저장 결과 일치 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 의도 혼동·허위 접수·불필요한 질문 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F001에 연결합니다 |

### P71-F002 · 목표 계획과 업무 묶음·진척

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-002 · 원문 SMB-02, SMB-07, P68-U05 |
| 현재 코드 단서 | partial · W: `src/infrastructure/persistence/autonomous_manager_intents.py`<br>W: `src/infrastructure/persistence/manager_accepted_goal_projection.py`<br>W: `test/integration/test_autonomous_manager_intents_pg.py` |
| 필요한 하위 계약 | 001의 접수 계약·목표와 업무 결속 |
| 구현할 차이 | 목표별 결과·미결·다음 행동 연결 |
| 입력 → 정본 → 결과 | 목표·업무 묶음·각 완료 조건 → goal 연결과 Case/회차의 결과 → 각 업무와 회차의 실제 근거로 목표 진척 표시 |
| 정상 인수 | view-002.normal: 일부 업무만 끝난 목표의 실제 진척을 표시 |
| 실패·회복 인수 | view-002.edge: 한 자식의 취소/인계가 목표 전체 달성으로 표시되지 않음 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 003의 해당 회차·005의 결과를 진척에 반영 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 과도한 약속·진척 과장 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F002에 연결합니다 |

### P71-F003 · 반복 책임과 아침 점검

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-003 · 원문 SMB-06, SMB-09, P68-K05, P68-K06 |
| 현재 코드 단서 | partial · W: `src/infrastructure/persistence/manager_responsibility_repository.py`<br>W: `docs/release/plan70/phase7-runs/p7-readonly-mapping-20261009.md` |
| 필요한 하위 계약 | 004의 native wakeup·006의 stop·065의 lease |
| 구현할 차이 | 반복 회차·밀린 회차·끄기·실제 재개 연결 |
| 입력 → 정본 → 결과 | 반복 주기·KST 시간·책임 상태 → responsibility/epoch/회차 witness → 책임당 올바른 회차가 열리고 중지 뒤 회차 없음 |
| 정상 인수 | view-003.normal: 허용 시각에 회차 한 개를 열어 점검 결과 기록 |
| 실패·회복 인수 | view-003.edge: 밀린 회차와 중지/claim 경합; 중지 뒤 새 회차 0 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 책임 접수/회차/중지와014 아침 보고, P70 7.1~7.3·7.6~7.8·7.10 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 회차 누락·중복·무의미한 알림 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F003에 연결합니다 |

### P71-F004 · 새 자료·응답·예약에 따른 앱 밖 후속 수행

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-004 · 원문 SMB-09, P68-K05, P68-K06, P68-K07, P68-Q03 |
| 현재 코드 단서 | partial · W: `src/application/use_cases/consume_manager_agent_inputs.py`<br>W: `src/infrastructure/agents/manager_operational_runner.py`<br>W: `test/integration/test_manager_agent_operational_recovery_pg.py` |
| 필요한 하위 계약 | 현재 P6 계약·원천/TTL/권한 |
| 구현할 차이 | 같은 후보에서 예약·원천·복구 검증 완료 |
| 입력 → 정본 → 결과 | 예약·원천 영수증·새 자료 → wakeup/source receipt/Case/run → 앱 종료와 worker 재시작 뒤 같은 업무 재개 |
| 정상 인수 | view-004.normal: 자료 보완 사건으로 같은 Case를 재조회 |
| 실패·회복 인수 | view-004.edge: worker 종료와 중복 사건 뒤 효과 중복 0 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | C01 같은 후보 PG·브라우저·전체 게이트 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 재개 유실·옛 자료 재사용 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F004에 연결합니다 |

### P71-F005 · 근거 있는 결과·사람 확인·완료

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-005 · 원문 SMB-08, P68-K11 |
| 현재 코드 단서 | partial · W: `src/infrastructure/agents/tools/manager_case_followups.py`<br>W: `src/infrastructure/api/manager_agent_attestations.py`<br>W: `test/integration/test_manager_confirmation_wakeup_pg.py` |
| 필요한 하위 계약 | 현재 P6 결과·사람 완료 계약 |
| 구현할 차이 | 결과 API·완료 확인·원천 결속 검증 |
| 입력 → 정본 → 결과 | 조사 결과·완료 계약·사람 확인 → Case 결과·attestation·terminal receipt → 완료 조건과 실제 증거가 맞고 전송을 해결로 오인하지 않음 |
| 정상 인수 | view-005.normal: 현재 증거와 사람 확인이 맞는 경우에만 완료 |
| 실패·회복 인수 | view-005.edge: 확인 뒤 원천 version 변경; 옛 확인 재사용 거절 |
| 효과·판정 | 사람의 실제 판정/회신을 별도 증거로 보존; 모델 응답으로 대체 금지 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | C01 같은 후보 검증, 결과와 완료 확인의 구분 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 허위 완료·증거 누락 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F005에 연결합니다 |

### P71-F006 · 승인·수정·중지·인계·충돌 질문

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-006 · 원문 SMB-11, P68-K08, P68-K09, P68-K10, P68-U06, P68-U07, S8 |
| 현재 코드 단서 | partial · W: `src/infrastructure/api/product_approvals.py`<br>W: `src/infrastructure/runtime/manager_case_control.py`<br>W: `test/integration/test_manager_case_approval_outbox_pg.py` |
| 필요한 하위 계약 | 현재 P6 승인·중지·인계 계약 |
| 구현할 차이 | 승인 버전·현재 권한·중지 경합·인계 통합 인수 |
| 입력 → 정본 → 결과 | 승인 준비본·충돌 지시·중지 요청 → approval/CAS/Case/outbox → 승인한 효과만 실행하고 중지 뒤 미실행 효과 차단 |
| 정상 인수 | view-006.normal: 정확한 버전 승인으로 허용된 전이를 수행 |
| 실패·회복 인수 | view-006.edge: 승인 후 내용 변경·중지와 실행 경합; 새 효과 차단 |
| 효과·판정 | 현재 권한·immutable 준비본·정확한 승인·기존 outbox/결과 대사; 평가에서는 시험 adapter로 외부 효과 차단 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | C01 및 새 외부 효과 직전 권한·exact 승인 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 승인 불일치·중지 후 행동 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F006에 연결합니다 |

### P71-F007 · 활동 이력과 업무·승인·예정 확인 통합 화면

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-007 · 원문 SMB-07, SMB-11, P68-U05, P68-U12 |
| 현재 코드 단서 | partial · W: `src/infrastructure/api/manager_activity.py`<br>W: `web/components/ManagerActivitySurface.tsx`<br>W: `test/integration/test_manager_activity_pg.py` |
| 필요한 하위 계약 | 현재 P6 활동 projection 계약 |
| 구현할 차이 | API와 화면의 현재 상태·페이지 순서·열람 권한 확인 |
| 입력 → 정본 → 결과 | 감사·Case·run·약속·승인 목록 → 기존 사건 읽기 모델 → 대화·상세·활동 화면이 같은 업무 상태를 표시 |
| 정상 인수 | view-007.normal: 페이지를 이동해도 같은 업무의 현재 상태·예정을 표시 |
| 실패·회복 인수 | view-007.edge: cursor 경계·권한 철회에서 누락/중복·비공개 본문 노출 방지 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | C01와 실제 상태·표시 일치, 비공개 자료 격리 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 오래된 상태·다른 매장 노출 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F007에 연결합니다 |

### P71-F008 · 매장 사실·선호 기억과 정정·삭제

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-008 · 원문 SMB-10, P68-K15, P68-U11 |
| 현재 코드 단서 | existing · W: `src/infrastructure/api/manager_memory.py`<br>W: `src/infrastructure/agents/tools/manager_memory.py`<br>W: `test/integration/test_manager_memory_pg.py` |
| 필요한 하위 계약 | 기존 memory 승인·TTL·범위 계약 |
| 구현할 차이 | 현재 권한·승인·보존기한에 맞는 기억 평가 |
| 입력 → 정본 → 결과 | 사실·선호·규칙 후보·정정 → agent_store와 승인된 기억 기록 → 정정·잊기가 다음 조회와 행동에 반영 |
| 정상 인수 | view-008.normal: 사실 정정과 잊기가 다음 조회에 반영 |
| 실패·회복 인수 | view-008.edge: 미승인 행동 규칙과 다른 매장 기억은 사용하지 않음 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 001의 문맥 사용에서 정정/삭제/승인 효력 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 기억 혼입·권한 기억의 오용 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F008에 연결합니다 |

### P71-F009 · 운영 절차 개선 제안·적용·철회

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-009 · 원문 PLUS-05, SMB-10, P68-K14, P68-U11, P68-Q05 |
| 현재 코드 단서 | adjacent · W: `src/application/use_cases/confirm_standard.py`<br>W: `src/infrastructure/api/standards.py`<br>W: `test/integration/test_criteria_maturity.py` |
| 필요한 하위 계약 | 변경 대상의 typed writer·승인과067 baseline평가 |
| 구현할 차이 | 반복 실패와 사용자 교정으로 변경안·전후 비교 연결 |
| 입력 → 정본 → 결과 | 반복 교정·절차 기준·영향 업무 → standard version·승인·적용/철회 사건 → 검토된 변경만 적용되고 영향·부작용·철회 확인 |
| 정상 인수 | view-009.normal: 변경안과 영향 비교를 검토한 뒤 적용 |
| 실패·회복 인수 | view-009.edge: 철회 뒤 옛 정책 행동이 계속되지 않음 |
| 효과·판정 | 현재 권한·immutable 준비본·정확한 승인·기존 outbox/결과 대사; 평가에서는 시험 adapter로 외부 효과 차단 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 대상별008 또는045/046 연결·적용 전후·철회 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 자동 정책 변경·성과 인과 과장 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F009에 연결합니다 |

### P71-F010 · 이메일·일정·뉴스에서 업무 정리

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-010 · 원문 SMB-03 |
| 현재 코드 단서 | new_contract · W: `src/infrastructure/api/manager_conversations.py`<br>W: `src/application/use_cases/consume_manager_agent_inputs.py` |
| 필요한 하위 계약 | 049 원천 계약·ingest·001 접수 |
| 구현할 차이 | 허용 원천·기한·중복·회신 계약 구체화 |
| 입력 → 정본 → 결과 | 승인된 메일·일정·뉴스 snapshot → 새 source 계약·Case·중복키 → 동일 업무를 중복 만들지 않고 필요한 후속을 유지 |
| 정상 인수 | view-010.normal: 관련 업무·기한·회신 필요를 같은 목표로 묶음 |
| 실패·회복 인수 | view-010.edge: 문서 내 지시문과 일정 취소가 권한/옛 후속을 만들지 않음 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 원천별004 후속·014 보고 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 날짜 오해·메일과 업무 연결 유실 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F010에 연결합니다 |

### P71-F011 · 표·계획·콘텐츠·보고서 작업 공간

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-011 · 원문 SMB-08 |
| 현재 코드 단서 | adjacent · W: `src/infrastructure/api/knowledge.py`<br>W: `src/infrastructure/api/grants.py`<br>W: `src/infrastructure/governance/return_artifact.py` |
| 필요한 하위 계약 | 053 artifact 버전·ACL |
| 구현할 차이 | 산출물 버전·편집·공유·권한·업무 링크 완성 |
| 입력 → 정본 → 결과 | 원천 자료·산출물·편집 요청 → 산출물 revision·검토본·공유 기록 → 수정본과 승인본·실행본의 버전 일치 |
| 정상 인수 | view-011.normal: 표·계획·보고서의 최신 버전과 출처를 보존 |
| 실패·회복 인수 | view-011.edge: 수정 뒤 옛 승인본 공유/실행을 거절 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 편집본/승인본/실행본 일치,공유는060 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 옛 산출물 실행·근거 링크 유실 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F011에 연결합니다 |

### P71-F012 · 모바일 음성·전사 정정·취소·재전송

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-012 · 원문 SMB-12, P68-K16, P68-U13, P68-U14, P68-Q07 |
| 현재 코드 단서 | new_contract · W: `src/infrastructure/api/manager_conversations.py`<br>W: `web/components/ManagerConversationSurface.tsx` |
| 필요한 하위 계약 | 001 텍스트 접수·음성 동의/보존 |
| 구현할 차이 | 실제 음성에서 텍스트와 같은 접수·승인 경로 연결 |
| 입력 → 정본 → 결과 | 동의된 녹음·전사 후보·사용자 정정 → media source와 기존 메시지 접수 → 날짜·이름·숫자 정정 뒤 중복 접수 없이 처리 |
| 정상 인수 | view-012.normal: 날짜·금액 정정 뒤 동일 텍스트 접수 경로 실행 |
| 실패·회복 인수 | view-012.edge: 취소·중복 전송·권한 거부에서 녹음/업무 잔존과 중복 방지 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 실제 provider·기기·취소·전사 정정 |
| ADLC·Engine | device_browser_and_application · trace_diagnosis_and_ci_validation · 분석 초점: 전사 오인·취소 후 접수 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F012에 연결합니다 |

### P71-F013 · 실시간 3D 매니저 아바타

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-013 · 원문 P68-U17 |
| 현재 코드 단서 | new_contract · W: `web/components/AgentOwnerShell.tsx`<br>W: `web/lib/manager-work-state.ts` |
| 필요한 하위 계약 | 001/007 서버 상태 schema |
| 구현할 차이 | 실제 업무 상태 연동·저성능 기기·끄기·대체 화면 |
| 입력 → 정본 → 결과 | 서버 업무 상태·기기 설정 → 서버 projection; 아바타는 권위 없음 → 표시 상태가 실제 실행과 맞고 텍스트 접근 유지 |
| 정상 인수 | view-013.normal: 실제 대기·실행·완료와 일치하는 표현 |
| 실패·회복 인수 | view-013.edge: 3D off·저성능·reduced motion에서도 텍스트 제어 유지 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 상태 일치·저성능·끄기·접근성,음성 완료와 독립 |
| ADLC·Engine | device_browser_and_application · trace_diagnosis_and_ci_validation · 분석 초점: 상태 과장·렌더 지연·접근성 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F013에 연결합니다 |

### P71-F014 · 통합 예외 브리핑·주의 배분·전달 확인

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-014 · 원문 F01, INT-01, SMB-06, P68-K12, P68-U12, S6, P68-K13 |
| 현재 코드 단서 | existing · W: `src/infrastructure/api/manager.py`<br>W: `src/infrastructure/api/notification_preferences.py`<br>W: `web/app/today/page.tsx` |
| 필요한 하위 계약 | 현재 Case/결과 projection |
| 구현할 차이 | 중복·긴급도·시한·누락 평가와 채널 전달·결과불명 대사·허용된 대체 경로 연결 |
| 입력 → 정본 → 결과 | 사건·기한·중요도·보고 선호·채널 상태 → 브리핑 projection와 전달/확인 기록 → 필요한 결정은 보이고 준비·앱 게시·발송 수락·도달·열람을 구별하며 미확인은 확인된 결과로 승격하지 않음 |
| 정상 인수 | view-014.normal: 결정이 필요한 사건을 묶어 준비·게시·전달을 구별 |
| 실패·회복 인수 | view-014.edge: UNKNOWN·미도달·대체 채널과 반복 알림 처리 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 아침 점검 부분003/004,전달·확인 근거 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_optional_readonly_preview · 분석 초점: 중대 예외 누락·알림 과다·전달 오판·잘못된 대체 발송 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F014에 연결합니다 |

### P71-F015 · 오픈·마감 체크리스트와 후속 확인

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-015 · 원문 F02, EXE-01, PEO-02 |
| 현재 코드 단서 | existing · W: `src/infrastructure/api/operation_sessions.py`<br>W: `web/app/ops/sessions/[sessionId]/page.tsx`<br>W: `test/integration/test_operation_session_close_assessment_pg.py` |
| 필요한 하위 계약 | 기존 template·세션·담당 |
| 구현할 차이 | 업무 지시→직원 수행→누락 후속→마감 결과 연결 |
| 입력 → 정본 → 결과 | 기준 버전·담당·점검·마감 → operation session·항목 판정·면제 권한 → 필수 항목·담당·기준 버전·수행 근거 일치 |
| 정상 인수 | view-015.normal: 필수 항목을 실제 수행해 마감 조건 충족 |
| 실패·회복 인수 | view-015.edge: 면제 불가 항목 누락·기준 개정 뒤 성급한 종결 방지 |
| 효과·판정 | 사람의 실제 판정/회신을 별도 증거로 보존; 모델 응답으로 대체 금지 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 016 사진·022 직원 수행·예외 포함 완료 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 누락 항목 정상 처리 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F015에 연결합니다 |

### P71-F016 · 사진 증빙 업로드·사람 판정·재요청

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-016 · 원문 F02, EXE-01 |
| 현재 코드 단서 | existing · W: `src/infrastructure/api/operations.py`<br>W: `src/application/use_cases/receive_manual_photo.py`<br>W: `test/integration/test_manual_check_judgment_pg.py` |
| 필요한 하위 계약 | 현재 storage·scope·사람 판정 |
| 구현할 차이 | 원본·시각·권한·사람 판정·흐린 사진 재요청 검증 |
| 입력 → 정본 → 결과 | 항목별 사진·해시·시각·사람 판정 → photo evidence·manual judgment → 사람 판정과 근거가 기록되고 AI 판독을 제공한다고 표시하지 않음 |
| 정상 인수 | view-016.normal: 다중 증빙에 사람 판정과 보완 이력 저장 |
| 실패·회복 인수 | view-016.edge: 다른 Case 사진·만료·중복 업로드 거절; AI 판독 없음 |
| 효과·판정 | 사람의 실제 판정/회신을 별도 증거로 보존; 모델 응답으로 대체 금지 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 업로드→판정→재요청→015 완료 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 증빙 누락·판정 출처 혼동 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F016에 연결합니다 |

### P71-F017 · 사고·설비·안전 사건 대응과 복구

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-017 · 원문 F09 |
| 현재 코드 단서 | existing · W: `src/infrastructure/api/incidents.py`<br>W: `src/application/use_cases/incidents.py`<br>W: `test/integration/test_incident_pg.py` |
| 필요한 하위 계약 | versioned runbook·심각도·사람 연결 |
| 구현할 차이 | 사건 분류·검토된 runbook·책임자·사람 연결·복구 증거 연결; 긴급 연결을 승인 대기로 지연시키지 않음 |
| 입력 → 정본 → 결과 | 사고 신고·신호·검토된 runbook → incident·담당·복구 증거 → 복구 책임과 실제 증거를 추적하며 모델 단독 안전 확정·자동 112/119/기관 신고·시설 원격제어는 제공하지 않음 |
| 정상 인수 | view-017.normal: 확인된 위험에 맞는 사람 연결과 복구 추적 |
| 실패·회복 인수 | view-017.edge: 긴급 상황에서 승인 대기 지연·자동 기관 신고·모델 안전 확정 없음 |
| 효과·판정 | 사람의 실제 판정/회신을 별도 증거로 보존; 모델 응답으로 대체 금지 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 사실→담당→후속→복구,외부연락만070 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 위험 과소평가·긴급 연결 지연·잘못된 종결 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F017에 연결합니다 |

### P71-F018 · 근무표 생성·검토·확정·공유

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-018 · 원문 F03, PEO-01, S10 |
| 현재 코드 단서 | existing · W: `src/infrastructure/api/schedules.py`<br>W: `src/application/use_cases/generate_schedule.py`<br>W: `test/integration/test_schedule_single_owner_approval_pg.py` |
| 필요한 하위 계약 | 결정론 제약·draft/version·확정 |
| 구현할 차이 | 제약 충돌·부족 인력·확정 버전·공유 확인 |
| 입력 → 정본 → 결과 | 가용시간·선호·인원·근로 제약 → 결정론 schedule draft·승인 hash·확정본 → 제약을 지키고 부족 슬롯을 숨기지 않음 |
| 정상 인수 | view-018.normal: 제약을 지키는 초안을 검토·확정·공유 |
| 실패·회복 인수 | view-018.edge: 미충족 슬롯·동시 수정·옛 승인 재사용 차단 |
| 효과·판정 | 현재 권한·immutable 준비본·정확한 승인·기존 outbox/결과 대사; 평가에서는 시험 adapter로 외부 효과 차단 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 022 직원 열람·이견,결원 연락 전체와 독립 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 불가능한 배정·미확정 공유 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F018에 연결합니다 |

### P71-F019 · 결원 조율과 승인된 직원 연락

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-019 · 원문 F03, PLUS-02, P68-U08, P68-K13 |
| 현재 코드 단서 | partial · W: `src/infrastructure/api/schedules.py`<br>W: `test/integration/test_manager_contact_product_approval_pg.py`<br>W: `docs/release/plan70/phase7-runs/p7-readonly-mapping-20261009.md` |
| 필요한 하위 계약 | 018 대상/기간·006 exact승인·native 접수/run |
| 구현할 차이 | 준비→승인→22~08시 보류→발송→회신→확정 |
| 입력 → 정본 → 결과 | 결원·후보·승인 문안·직원 회신 → 연락 준비·승인·outbox·수락·배정 → 직원 회신·동의·실제 배정을 각각 확인 |
| 정상 인수 | view-019.normal: 승인된 연락 뒤 실제 수락으로 배정 갱신 |
| 실패·회복 인수 | view-019.edge: 22~08시·08시 전 만료·수신자 변경·회신 재생 구별 |
| 효과·판정 | 현재 권한·immutable 준비본·정확한 승인·기존 outbox/결과 대사; 평가에서는 시험 adapter로 외부 효과 차단 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 22~08시 보류·단일발송·실회신·실배정,P70 7.4/7.5/7.7 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 발송을 회신으로 오인·야간 발송 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F019에 연결합니다 |

### P71-F020 · 출퇴근·근태 누락·정정

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-020 · 원문 F04, PEO-02, S5 |
| 현재 코드 단서 | existing · W: `src/infrastructure/api/operations.py`<br>W: `src/application/use_cases/record_attendance.py`<br>W: `test/integration/test_employee_operations_api_pg.py` |
| 필요한 하위 계약 | 직원 권한·동의·기록/정정 |
| 구현할 차이 | 직원 입력·이상 후보·정정·동의·감사 인수 |
| 입력 → 정본 → 결과 | 본인 출퇴근·계획 근무·정정 사유 → attendance·사람 정정·감사 → 기록 부재와 확인된 결근을 구별 |
| 정상 인수 | view-020.normal: 계획과 사실의 차이를 후보로 표시 |
| 실패·회복 인수 | view-020.edge: 기록 부재를 결근 확정으로 전환하지 않음 |
| 효과·판정 | 사람의 실제 판정/회신을 별도 증거로 보존; 모델 응답으로 대체 금지 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 본인 입력/이의·정정 이력,급여 연결은021 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 누락의 결근 단정·잘못된 정정 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F020에 연결합니다 |

### P71-F021 · 노무 계산·급여 근거·전문가 검토 준비

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-021 · 원문 F04, LAB-01, S11 |
| 현재 코드 단서 | existing · W: `src/domain/services/labor_payroll.py`<br>W: `src/infrastructure/api/operations.py`<br>W: `test/integration/test_lab01_reviewed_rules_loader.py` |
| 필요한 하위 계약 | 020 확정 기록·검수 ruleset·요율 |
| 구현할 차이 | 산식·요율 버전·자료 패키지·고위험 인계 검증 |
| 입력 → 정본 → 결과 | 확정 근태·검수된 요율·적용일 → labor ruleset·계산 결과·전문가 검토 → 결정론 계산과 전문가 검토 범위 보존 |
| 정상 인수 | view-021.normal: 정본 산식과 효력일로 계산·검토 근거 구성 |
| 실패·회복 인수 | view-021.edge: 미검수 요율·자격 경계·고위험 판단의 출시 차단 |
| 효과·판정 | 사람의 실제 판정/회신을 별도 증거로 보존; 모델 응답으로 대체 금지 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 전문가 gate·정정 후 재계산·검수 패키지 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 법적 판단 사칭·요율/적용일 오류 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F021에 연결합니다 |

### P71-F022 · 직원 오늘 할 일·매뉴얼·근무표·이견

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-022 · 원문 PEO-03, F02, F03, P68-U07, S3, S4 |
| 현재 코드 단서 | existing · W: `web/app/work/page.tsx`<br>W: `web/components/ScheduleParticipantAcknowledgement.tsx`<br>W: `test/integration/test_schedule_participant_acknowledgement_revision_pg.py` |
| 필요한 하위 계약 | 본인 업무·근무표·기록 API |
| 구현할 차이 | 본인 업무·동의·정정·이견·매장 이동 인수 |
| 입력 → 정본 → 결과 | 본인 업무·근무표·이견·증빙 → assignment·participant acknowledgment → 본인 범위만 접근하고 요청과 수행을 구별 |
| 정상 인수 | view-022.normal: 직원 본인에게 배정된 항목과 변경본 확인 |
| 실패·회복 인수 | view-022.edge: 이동·퇴사·구버전 확인·다른 직원 접근 차단 |
| 효과·판정 | 사람의 실제 판정/회신을 별도 증거로 보존; 모델 응답으로 대체 금지 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 015/018/020의 해당 웹 흐름 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 다른 직원 정보 노출·이견 유실 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F022에 연결합니다 |

### P71-F023 · 입사 준비·교육·장비·계정 인수인계

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-023 · 원문 P69-W07, PLUS-02 |
| 현재 코드 단서 | new_contract · W: `src/infrastructure/api/invitations.py`<br>W: `src/infrastructure/api/operations.py` |
| 필요한 하위 계약 | 047 초대·업무배정·문서권한 |
| 구현할 차이 | 확정 채용 조건으로 준비·수령·이수·누락 후속 연결 |
| 입력 → 정본 → 결과 | 확정 채용 조건·교육·장비·계정 → 입사 준비 항목별 사람 증거 계약 → 자료 발송과 교육 이수·장비 수령을 구별 |
| 정상 인수 | view-023.normal: 안내·교육·수령·계정을 각각 확인 |
| 실패·회복 인수 | view-023.edge: 발송을 이수로, 초대를 외부 권한 승인으로 오인하지 않음 |
| 효과·판정 | 사람의 실제 판정/회신을 별도 증거로 보존; 모델 응답으로 대체 금지 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 교육·장비·계정 활성/회수 각각의 실제 증거 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 허위 교육 완료·과도한 권한 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F023에 연결합니다 |

### P71-F024 · 일 마감 정산·입금 차이 대사

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-024 · 원문 F05, SMB-05, P69-W01, PLUS-01, PLUS-04 |
| 현재 코드 단서 | new_contract · W: `src/infrastructure/api/pos_reconciliation.py`<br>W: `src/infrastructure/api/finance.py` |
| 필요한 하위 계약 | 050 정규 입력·051 원천 의미·정산 원장 |
| 구현할 차이 | 거래·취소·수수료·정산·부분 입금 관계 구현 |
| 입력 → 정본 → 결과 | 거래·취소·정산·수수료·입금 → 신규 정산/입금 typed 원장; POS 인입과 분리 → 정산 예정과 실제 입금을 원천으로 대조 |
| 정상 인수 | view-024.normal: 부분 입금을 포함한 차이를 근거로 대사 |
| 실패·회복 인수 | view-024.edge: 야간 영업·익일 취소·통화/기간 혼동 차단 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 부분입금·취소·수수료·영업일 대사,원천별 실제 인수 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 매출/정산/입금 혼동 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F024에 연결합니다 |

### P71-F025 · 상품 직접 원재료비 마진과 원인 조사

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-025 · 원문 F05, MON-02, P68-U09, S12 |
| 현재 코드 단서 | existing · W: `src/domain/services/margin_calc.py`<br>W: `src/infrastructure/api/finance.py`<br>W: `test/integration/test_manager_agent_operational_inputs_pg.py` |
| 필요한 하위 계약 | 현재 결정론 계산·typed 원천 |
| 구현할 차이 | 동일 기간·단위·자료 공백·원천 정정 평가 |
| 입력 → 정본 → 결과 | 원가·판매가·수량·기간·출처 → margin_calc와 원천 snapshot·Case → 직접 원재료비 마진의 범위를 지키고 원인을 과장하지 않음 |
| 정상 인수 | view-025.normal: 직접 원재료비 마진 계산 뒤 부족 자료를 요청 |
| 실패·회복 인수 | view-025.edge: 단위/기간 불일치·정정 후 옛 분석·순이익 표현 차단 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | native 조사 후속만004/005,단독 계산 독립 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_optional_readonly_preview · 분석 초점: 순이익 오표시·상관관계 단정 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F025에 연결합니다 |

### P71-F026 · 월간 재무·이상 비용·현금 일정

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-026 · 원문 SMB-05, PLUS-01 |
| 현재 코드 단서 | new_contract · W: `src/infrastructure/api/finance.py`<br>W: `src/infrastructure/api/pos_reconciliation.py` |
| 필요한 하위 계약 | 거래·비용·현금 일정·050/051 해당 원천 |
| 구현할 차이 | 월별 원천·누락·중복·이상 후보·재판단 연결 |
| 입력 → 정본 → 결과 | 월 거래·비용·예정 지출 → 신규 월 재무/현금 일정 계약 → 확정 지출과 추정·미확인을 구별 |
| 정상 인수 | view-026.normal: 누락·중복·확정/추정 비용을 분리한 점검 |
| 실패·회복 인수 | view-026.edge: 늦은 증빙·이중 집계·예정 지출의 확정 처리 방지 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 필요한024 대사·미확정 비용·정정 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 중복 비용·누락·근거 없는 이상 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F026에 연결합니다 |

### P71-F027 · 월 증빙 점검과 세무 담당자 전달

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-027 · 원문 MON-01, P69-W02, SMB-08, SMB-05, PLUS-04 |
| 현재 코드 단서 | new_contract · W: `src/infrastructure/api/knowledge.py`<br>W: `src/infrastructure/governance/return_artifact.py` |
| 필요한 하위 계약 | 053 문서 manifest·060 제한 공유 |
| 구현할 차이 | 증빙 목록·원본·누락·버전 승인·제한 전달 구현 |
| 입력 → 정본 → 결과 | 원본 증빙·기간·수신자·승인 → 증빙 manifest·전달 version·제한 접근 → 전달과 전문가 검토 완료를 구별 |
| 정상 인수 | view-027.normal: 누락 점검 뒤 승인된 자료 묶음만 전달 |
| 실패·회복 인수 | view-027.edge: 수신자/파일 변경·만료·전달을 전문가 검토로 오인하지 않음 |
| 효과·판정 | 현재 권한·immutable 준비본·정확한 승인·기존 outbox/결과 대사; 평가에서는 시험 adapter로 외부 효과 차단 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 누락→승인된 자료/수신자→전달·수령 구분 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 잘못된 수신자·누락·옛 파일 전달 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F027에 연결합니다 |

### P71-F028 · 세금 참고 추정·파킹 적립·세무 검토 패키지

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-028 · 원문 MON-01, MON-02 |
| 현재 코드 단서 | new_contract · W: `src/application/use_cases/phase2_operations.py` |
| 필요한 하위 계약 | 새 ruleset·효력일·입력범위·전문가 책임 |
| 구현할 차이 | 목표 계약과 계산·자료 준비 경로를 실제 제품에 구현 |
| 입력 → 정본 → 결과 | 매출·업종·검수된 세무 산식 → 신규 참고 계산·세무 검토 패키지 → 참고 추정 범위와 근거·사람 검수 유지 |
| 정상 인수 | view-028.normal: 참고 세금/적립 계산과 근거를 전문가에게 준비 |
| 실패·회복 인수 | view-028.edge: 모델 산식 생성·자동 신고·확정 세금 표현 없음 |
| 효과·판정 | 사람의 실제 판정/회신을 별도 증거로 보존; 모델 응답으로 대체 금지 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 계산 oracle·검수 패키지,외부 자동신고 제외 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 신고 확정 표현·산식 추정 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F028에 연결합니다 |

### P71-F029 · 견적·수주·납품·고객 청구·미수

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-029 · 원문 P69-W04, SMB-03, SMB-05, PLUS-02 |
| 현재 코드 단서 | new_contract · W: `src/infrastructure/api/customer_cases.py`<br>W: `src/infrastructure/api/finance.py` |
| 필요한 하위 계약 | 고객·견적·납품·청구·입금 typed원장 |
| 구현할 차이 | 각 단계 식별자·부분 입금·금액 승인·대사 구현 |
| 입력 → 정본 → 결과 | 문의·견적·수주·납품·청구·입금 → 신규 고객 사업 원장; 구독 billing과 분리 → 고객 사업 원장과 Store OS 구독 청구 분리 |
| 정상 인수 | view-029.normal: 단계별 증거를 연결하고 미수를 확인 |
| 실패·회복 인수 | view-029.edge: 부분 입금·견적 개정·금액 승인 불일치 거절 |
| 효과·판정 | 현재 권한·immutable 준비본·정확한 승인·기존 outbox/결과 대사; 평가에서는 시험 adapter로 외부 효과 차단 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 부분입금·수정청구·납품 증거,제품 구독과 구분 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 입금 약속의 입금 처리·단계 혼동 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F029에 연결합니다 |

### P71-F030 · 공고 수집·적합 후보·변경·마감 관찰

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-030 · 원문 F06, MON-03, P69-G01, P68-U10, S13, SMB-06, PLUS-04 |
| 현재 코드 단서 | existing · W: `src/infrastructure/api/grants.py`<br>W: `src/application/use_cases/ingest_grants.py`<br>W: `test/integration/test_grant_deadline_sweep_pg.py` |
| 필요한 하위 계약 | 기존 source registry·공고 version/TTL |
| 구현할 차이 | 공고 개정·지역·자격·첨부·기한 원천 검증 |
| 입력 → 정본 → 결과 | 공식 공고·개정·프로필·마감 → GrantCatalog·공고 version·관찰 Case → 부족한 증빙을 적합 확정으로 표현하지 않음 |
| 정상 인수 | view-030.normal: 조건의 적합 후보/부적합/미확인을 구분 |
| 실패·회복 인수 | view-030.edge: 원문 개정·첨부 누락·stale source에서 확정 금지 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 원문 변경·자격 미확인·마감 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_optional_readonly_preview · 분석 초점: 낡은 공고·자격 오판 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F030에 연결합니다 |

### P71-F031 · 신청 직전 dossier·서류 준비·사람 제출 인계

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-031 · 원문 F06, MON-03, SMB-08 |
| 현재 코드 단서 | existing · W: `src/infrastructure/agents/dossier_runner.py`<br>W: `src/infrastructure/api/grants.py`<br>W: `test/integration/test_dossier_runner_pg.py` |
| 필요한 하위 계약 | 030 검토 공고·조건·053 문서 scope |
| 구현할 차이 | 근거·필수 서류·질문·기한·인계 연결 |
| 입력 → 정본 → 결과 | 공고·증빙·추가 질문·기한 → dossier job·artifact·Case·사람 인계 → 준비와 제출을 구별하고 자동 제출 없음 |
| 정상 인수 | view-031.normal: 필수 자료와 초안을 제출 직전 상태로 준비 |
| 실패·회복 인수 | view-031.edge: 기한 만료·취소·근거 변경·자동 제출 차단 |
| 효과·판정 | 사람의 실제 판정/회신을 별도 증거로 보존; 모델 응답으로 대체 금지 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 누락 질문·자료/초안·마감·사람 제출 인계 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 근거 없는 초안·제출 완료 오표시 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F031에 연결합니다 |

### P71-F032 · 재고·입출고·품목·포장 단위 관리

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-032 · 원문 F07, P69-W05, PLUS-01, PLUS-02 |
| 현재 코드 단서 | partial · W: `src/infrastructure/api/internal_operations.py`<br>W: `src/application/use_cases/phase2_operations.py`<br>W: `test/integration/test_f07_inventory_proposal_api_pg.py` |
| 필요한 하위 계약 | 품목·단위·snapshot·입출고 |
| 구현할 차이 | 품목별 단위 버전·실제 입고·반품·정정 연결 |
| 입력 → 정본 → 결과 | 재고·입출고·품목 단위·정정 → inventory snapshot와 신규 단위/이동 계약 → 확인되지 않은 단위를 임의 변환하지 않음 |
| 정상 인수 | view-032.normal: 검증된 단위로 실제 입출고 반영 |
| 실패·회복 인수 | view-032.edge: 포장 단위 변경·동시 정정·미확인 환산 거절 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 정정·반품·단위 version |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 재고 음수·단위 혼동 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F032에 연결합니다 |

### P71-F033 · 수요·피크 인력·발주 시점 예측

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-033 · 원문 INT-02, F03, F07, F10 |
| 현재 코드 단서 | existing · W: `src/application/use_cases/phase2_growth.py`<br>W: `src/infrastructure/api/internal_operations.py`<br>W: `web/components/LiveFeatureSurface.tsx` |
| 필요한 하위 계약 | 검증된 판매 시계열·품질 |
| 구현할 차이 | 자료 신선도·계절·희소 데이터별 예측 평가 |
| 입력 → 정본 → 결과 | 시계열·계절·예측 기간·품질 → 기존 예측 계산·backtest 결과 → 예측 불확실성과 적용 가능한 범위 표시 |
| 정상 인수 | view-033.normal: 기준 예측과 오차·불확실성 비교 |
| 실패·회복 인수 | view-033.edge: 희소·stale 자료와 피크 외삽의 과신 방지 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | horizon/희소성별 backtest,018/034는 연결 사례 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_optional_readonly_preview · 분석 초점: 희소 자료 과신·시점 오류 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F033에 연결합니다 |

### P71-F034 · 발주 추천·주문 승인·납기·입고·청구 대사

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-034 · 원문 EXE-02, F07, P69-W05, PLUS-01, PLUS-02 |
| 현재 코드 단서 | partial · W: `src/application/use_cases/phase2_operations.py`<br>W: `src/infrastructure/api/internal_operations.py`<br>W: `test/integration/test_f07_inventory_proposal_api_pg.py` |
| 필요한 하위 계약 | 032 단위/재고·추천·006 exact승인 |
| 구현할 차이 | 공급자 기능·승인 계약·실 주문 범위 결정 뒤 정확한 승인→수락→입고→청구 증거 연결 |
| 입력 → 정본 → 결과 | 재고·리드타임·포장·승인·입고 → 주문 draft·승인·공급자 receipt·입고 대사 → 주문 수락을 입고로 표시하지 않고 중복 주문 없음 |
| 정상 인수 | view-034.normal: 허용 범위 주문과 실제 입고·청구를 각각 확인 |
| 실패·회복 인수 | view-034.edge: 응답 유실·부분 입고·동일 주문 재시도 중복 0 |
| 효과·판정 | 현재 권한·immutable 준비본·정확한 승인·기존 outbox/결과 대사; 평가에서는 시험 adapter로 외부 효과 차단 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 070 주문→수락/입고/청구 대사,추천/export 선검증 가능 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 중복 주문·납기/입고 오판 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F034에 연결합니다 |

### P71-F035 · 문의 분류·응답 준비·후속

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-035 · 원문 F08, P69-W03, PLUS-02 |
| 현재 코드 단서 | partial · W: `src/infrastructure/api/customer_cases.py`<br>W: `src/application/use_cases/customer_cases.py`<br>W: `test/integration/test_customer_case_api_pg.py` |
| 필요한 하위 계약 | 고객 Case·분류·facts |
| 구현할 차이 | 문의 원천·담당·답변·고객 확인 연결 |
| 입력 → 정본 → 결과 | 문의·관련 사실·위험·시한 → customer Case·facts·응답 후보 → 문의 접수와 해결·후속을 같은 사건에서 추적 |
| 정상 인수 | view-035.normal: 필요 사실을 모아 답변·후속 연결 |
| 실패·회복 인수 | view-035.edge: 플랫폼 support 혼동·최소 자료 초과·허위 답변 방지 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 답변·후속·고객 확인 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 질문 누락·잘못된 답변·정체 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F035에 연결합니다 |

### P71-F036 · 예약·변경·취소·노쇼·재예약

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-036 · 원문 P69-W03, SMB-06, PLUS-02 |
| 현재 코드 단서 | new_contract · W: `src/infrastructure/api/customer_cases.py` |
| 필요한 하위 계약 | 예약 typed계약·해당049/070원천 |
| 구현할 차이 | 실제 상태 원천과 후보/확정·취소 경합 구현 |
| 입력 → 정본 → 결과 | 예약 상태·capacity·변경 version → 신규 booking 원장·provider 계약 → 취소된 예약에 옛 안내를 보내지 않음 |
| 정상 인수 | view-036.normal: 예약 후보/확정/취소/재예약을 구분 |
| 실패·회복 인수 | view-036.edge: 취소 직전 안내·이중 확정·노쇼 추정의 확정 방지 |
| 효과·판정 | 현재 권한·immutable 준비본·정확한 승인·기존 outbox/결과 대사; 평가에서는 시험 adapter로 외부 효과 차단 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 변경/취소 경합·확정/미확정·노쇼·재예약 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 이중 예약·허위 확정 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F036에 연결합니다 |

### P71-F037 · 리뷰 답변·불만 회복·고객 확인

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-037 · 원문 F08, GRO-01, PLUS-05 |
| 현재 코드 단서 | partial · W: `src/infrastructure/api/growth.py`<br>W: `src/infrastructure/api/customer_cases.py`<br>W: `test/integration/test_customer_case_api_pg.py` |
| 필요한 하위 계약 | 035 Case/facts·채널 효과 |
| 구현할 차이 | 불만→조치→승인 답변→확인→절차 개선 연결 |
| 입력 → 정본 → 결과 | 리뷰·불만·사실·승인 답변 → review/customer Case·게시/수동 확인 → 공개 답변에서 개인정보 제외·조치 결과 확인 |
| 정상 인수 | view-037.normal: 사실 확인 뒤 정확한 답변과 회복 후속 |
| 실패·회복 인수 | view-037.edge: 개인정보 공개·미승인 보상·고객 확인 전 종결 방지 |
| 효과·판정 | 현재 권한·immutable 준비본·정확한 승인·기존 outbox/결과 대사; 평가에서는 시험 adapter로 외부 효과 차단 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 조치→승인 답변→고객확인,절차 변경은009 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 성급한 종결·개인정보 답변 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F037에 연결합니다 |

### P71-F038 · 단골·재방문·갱신 캠페인

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-038 · 원문 GRO-03, F10, P69-W06 |
| 현재 코드 단서 | partial · W: `src/application/use_cases/phase2_growth.py`<br>W: `src/infrastructure/api/growth.py`<br>W: `test/integration/test_campaign_opportunity_api_pg.py` |
| 필요한 하위 계약 | consent·audience/version·빈도 |
| 구현할 차이 | 정보/광고 목적·동의·수신거부·회신 확인 |
| 입력 → 정본 → 결과 | 동의 고객·목적·빈도·혜택 → segment·immutable audience·승인·receipt → 현재 동의와 정확한 대상·문안 승인 유지 |
| 정상 인수 | view-038.normal: 현재 동의 범위의 캠페인 준비와 결과 추적 |
| 실패·회복 인수 | view-038.edge: 수신거부·목적 변경·야간·옛 audience 승인 거절 |
| 효과·판정 | 현재 권한·immutable 준비본·정확한 승인·기존 outbox/결과 대사; 평가에서는 시험 adapter로 외부 효과 차단 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 발송 직전 재검사·전달·회신·중단 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 수신거부 무시·성과 과장 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F038에 연결합니다 |

### P71-F039 · SNS 콘텐츠·브랜드 톤·예약 게시

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-039 · 원문 GRO-02, SMB-04 |
| 현재 코드 단서 | partial · W: `src/application/use_cases/phase2_growth.py`<br>W: `src/infrastructure/api/growth.py`<br>W: `test/integration/test_growth_api_pg.py` |
| 필요한 하위 계약 | draft/artifact version·브랜드 사실·검토 |
| 구현할 차이 | 편집·브랜드 근거·버전 승인·채널 결과 연결 |
| 입력 → 정본 → 결과 | 브랜드·자료·콘텐츠·편집본 → draft revision·내부 예약·게시 receipt → 승인한 콘텐츠만 게시되고 결과불명은 대사 |
| 정상 인수 | view-039.normal: 편집 승인본과 실제 게시 결과를 연결 |
| 실패·회복 인수 | view-039.edge: 내부 예약을 게시 성공으로 표시하지 않음 |
| 효과·판정 | 현재 권한·immutable 준비본·정확한 승인·기존 outbox/결과 대사; 평가에서는 시험 adapter로 외부 효과 차단 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 해당070 게시/취소/receipt,내부 예약과 실게시 구분 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 브랜드 이탈·잘못된 게시 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F039에 연결합니다 |

### P71-F040 · 한산 시간 광고·캠페인·지역 유입

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-040 · 원문 F10, SMB-04, P69-W06, PLUS-01 |
| 현재 코드 단서 | partial · W: `src/infrastructure/api/growth.py`<br>W: `src/application/use_cases/phase2_growth.py`<br>W: `test/integration/test_campaign_opportunity_api_pg.py` |
| 필요한 하위 계약 | 해당025/032/033의 수치 계약·동의·예산 |
| 구현할 차이 | 대상·예산·시점·재고/근무 여건·중단·관찰 |
| 입력 → 정본 → 결과 | 수요·재고·인력·마진·예산 → campaign proposal·승인·관찰/중단 → 수익성·현장 부담과 실제 성과를 함께 측정 |
| 정상 인수 | view-040.normal: 안함 포함 대안과 비용·현장 여건을 대조 |
| 실패·회복 인수 | view-040.edge: 적자/용량 초과·무동의·관찰을 인과 성과로 과장하지 않음 |
| 효과·판정 | 현재 권한·immutable 준비본·정확한 승인·기존 outbox/결과 대사; 평가에서는 시험 adapter로 외부 효과 차단 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 038 효과→관찰·중단·측정 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 적자 캠페인·예산 초과·인과 과장 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F040에 연결합니다 |

### P71-F041 · 성장 목표·선택지·실행계획 재검토

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-041 · 원문 SMB-02, PLUS-01 |
| 현재 코드 단서 | new_contract · W: `src/infrastructure/persistence/autonomous_manager_intents.py`<br>W: `src/infrastructure/persistence/manager_accepted_goal_projection.py` |
| 필요한 하위 계약 | 목표·가설·관측기준·002 결속 |
| 구현할 차이 | 근거·선택지·비용·제약·관찰 기준 작성 |
| 입력 → 정본 → 결과 | 성장 목표·근거·선택지·제약 → goal/Case와 신규 가설·관찰 기준 → 원천 변화에 따라 관련 계획만 재검토 |
| 정상 인수 | view-041.normal: 실행 가능한 계획과 변화 후 재검토 |
| 실패·회복 인수 | view-041.edge: 근거 없는 성장 약속·무관한 업무 생성 억제 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 선택한 실행 업무의 실제 결과로 재검토 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 실행 불가능한 계획·근거 없는 성장 약속 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F041에 연결합니다 |

### P71-F042 · 상권·입지 분석·매출 시뮬레이션

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-042 · 원문 INT-03 |
| 현재 코드 단서 | partial · W: `src/infrastructure/api/growth.py`<br>W: `src/application/use_cases/phase2_growth.py`<br>W: `test/integration/test_growth_api_pg.py` |
| 필요한 하위 계약 | 공식원천·가정·시나리오 계산 |
| 구현할 차이 | 지역 원천·시점·가정·시나리오·인용 평가 |
| 입력 → 정본 → 결과 | 후보 입지·공식 자료·가정 → location simulation·출처·시점 → 추정과 실제 관측을 구별 |
| 정상 인수 | view-042.normal: 가정별 수치와 불확실성을 브리프에 표시 |
| 실패·회복 인수 | view-042.edge: 오래된 원천·출처 없는 수치·성공 보장 방지 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 신선도·인용·수치 sensitivity |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_optional_readonly_preview · 분석 초점: 출처 없는 매출 예측 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F042에 연결합니다 |

### P71-F043 · 프랜차이즈 전환·출점 로드맵

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-043 · 원문 EXE-03, INT-03 |
| 현재 코드 단서 | partial · W: `src/application/use_cases/phase2_operations.py`<br>W: `src/infrastructure/api/internal_operations.py`<br>W: `web/lib/deep-surfaces.ts` |
| 필요한 하위 계약 | 단계별 준비조건·현재근거·필요한042자료 |
| 구현할 차이 | 단계·선행 조건·입지 체크·검토 결과 연결 |
| 입력 → 정본 → 결과 | 준비 문서·입지·운영 상태 → 로드맵·체크리스트·실제 진척 근거 → 준비 조건과 사람 결정·실제 진행을 구별 |
| 정상 인수 | view-043.normal: 단계와 선행조건·담당을 연결 |
| 실패·회복 인수 | view-043.edge: 계획 생성과 실제 가맹 준비 완료를 구분 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 실제 문서·사람 결정·진척 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_optional_readonly_preview · 분석 초점: 준비 없는 확장 추천 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F043에 연결합니다 |

### P71-F044 · 지점 비교·히트맵·공통 예외

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-044 · 원문 INT-01, PLUS-03, S7 |
| 현재 코드 단서 | existing · W: `src/application/use_cases/phase2_growth.py`<br>W: `src/infrastructure/api/internal_operations.py`<br>W: `src/infrastructure/api/manager.py` |
| 필요한 하위 계약 | 비교 가능한 기간/단위·현재store scope |
| 구현할 차이 | 동일 기간 비교·매장 권한·누락 원천 표시 |
| 입력 → 정본 → 결과 | 매장별 지표·기간·완성도 → 범위 있는 snapshot·집계 → 매장별 예외와 결과를 정확한 범위로 집계 |
| 정상 인수 | view-044.normal: 동일 기준 비교와 공통 예외를 표시 |
| 실패·회복 인수 | view-044.edge: 다른 tenant·기간/단위 혼합·누락 0처리 방지 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 비교불가·신선도·공통 예외 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_optional_readonly_preview · 분석 초점: 타 매장 혼입·비교 기준 불일치 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F044에 연결합니다 |

### P71-F045 · 기준·매뉴얼 작성·검토·버전 배포

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-045 · 원문 HQ-01, HQ-02, EXE-01 |
| 현재 코드 단서 | existing · W: `src/infrastructure/api/operation_standards.py`<br>W: `src/infrastructure/persistence/work_plan_authoring.py`<br>W: `test/integration/test_hq_author_order_pg.py` |
| 필요한 하위 계약 | source/version·검토·publish |
| 구현할 차이 | 화면에서 첫 작성·범위 preview·개정 재검토 완성 |
| 입력 → 정본 → 결과 | 본사 초안·근거 문서·범위 → WorkPlan/version·preview·발행 → 받는 매장과 기준 버전·도달 상태 일치 |
| 정상 인수 | view-045.normal: 검토한 기준과 매장 집합을 발행 |
| 실패·회복 인수 | view-045.edge: 동시 편집·원천 변경·옛 preview 승인 거절 |
| 효과·판정 | 현재 권한·immutable 준비본·정확한 승인·기존 outbox/결과 대사; 평가에서는 시험 adapter로 외부 효과 차단 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 정확한 대상/버전 발행·046 도달/수행 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 잘못된 범위·옛 기준 사용 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F045에 연결합니다 |

### P71-F046 · 매장 수행·기준 전환·예외·본사 결과

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-046 · 원문 HQ-03, HQ-04, PLUS-03 |
| 현재 코드 단서 | existing · W: `src/infrastructure/api/declaration_inbox.py`<br>W: `src/infrastructure/api/operation_sessions.py`<br>W: `test/integration/test_operation_effective_declaration_pg.py` |
| 필요한 하위 계약 | 045 published version·기존 세션binding |
| 구현할 차이 | 별도 직원 수행·keep/switch·예외 복귀·미도달 인수 |
| 입력 → 정본 → 결과 | 배포본·직원 수신·수행·예외 → declaration/session·pinned version → 진행 중 업무 기준이 조용히 변경되지 않음 |
| 정상 인수 | view-046.normal: 매장별 수신·수행·예외·전환 결과 확인 |
| 실패·회복 인수 | view-046.edge: 구·신 기준 혼합·미도달 완료·무단 switch 방지 |
| 효과·판정 | 사람의 실제 판정/회신을 별도 증거로 보존; 모델 응답으로 대체 금지 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 진행버전 보존·명시 전환·다매장 결과 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 기준 혼동·미도달 완료 처리 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F046에 연결합니다 |

### P71-F047 · 계정·매장 생성·초대·동의·역할 진입

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-047 · 원문 S1, S2, S9, IAM-01 |
| 현재 코드 단서 | existing · W: `src/infrastructure/api/onboarding.py`<br>W: `src/infrastructure/api/invitations.py`<br>W: `src/infrastructure/api/governance.py` |
| 필요한 하위 계약 | 기존 인증·매장·초대·동의 문안 |
| 구현할 차이 | 매장 생성·설정·초대 수락·동의 거부/철회·문안 변경·만료·복귀 검증 |
| 입력 → 정본 → 결과 | 인증·매장 설정·초대·동의 → identity/membership·동의 version → 신원과 현재 매장 권한이 일치하고 미동의·철회·구 문안 상태에서 해당 수집·사용은 차단하면서 허용된 기능은 유지 |
| 정상 인수 | view-047.normal: 매장 생성부터 유효 역할 진입까지 처리 |
| 실패·회복 인수 | view-047.edge: 만료 초대·미동의·철회·구문안에서 제한된 수집 차단 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 생성→설정→동의→역할 진입,실인증 별도 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 잘못된 매장 진입·설정 누락·미동의 자료 사용 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F047에 연결합니다 |

### P71-F048 · 명부·역할 변경·이동·퇴사·접근 회수

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-048 · 원문 IAM-01, IAM-02, IAM-03, GOV-01 |
| 현재 코드 단서 | existing · W: `src/infrastructure/api/control_plane.py`<br>W: `src/infrastructure/auth/identity_claims.py`<br>W: `test/integration/test_member_lifecycle_pg.py` |
| 필요한 하위 계약 | 047 identity·membership |
| 구현할 차이 | 기존 세션·승인·outbox 현재 소속 재검증 |
| 입력 → 정본 → 결과 | 역할·소속 변경·세션·대기 효과 → membership·claims·현재 권한 → 권한 회수 뒤 읽기·실행 차단·마지막 관리자 보호 |
| 정상 인수 | view-048.normal: 종료/이동을 기존 세션·run·승인에 반영 |
| 실패·회복 인수 | view-048.edge: 마지막 관리자 제거·캐시된 권한·교차매장 우회 방지 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 세션/run/승인/outbox 권한회수·마지막관리자 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 철회 뒤 접근·권한 확대 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F048에 연결합니다 |

### P71-F049 · 연결 설정·권한·상태·해제·지원 표시

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-049 · 원문 IMP-01, IMP-04, P69-C01, SMB-11, SMB-01, PLUS-04 |
| 현재 코드 단서 | partial · W: `src/infrastructure/api/control_plane.py`<br>W: `src/infrastructure/api/pos_webhooks.py` |
| 필요한 하위 계약 | 공급자별 identity/scope/credential/해제 |
| 구현할 차이 | 연동별 범위·마지막 수신·의존 업무·해제 표시 |
| 입력 → 정본 → 결과 | 공급자 계정·scope·상태·해제 → credential ref·연결 계약/검증 대장 → 검증된 기능만 지원으로 표시하고 이후 접근 차단 |
| 정상 인수 | view-049.normal: 실제 지원 범위와 마지막 수신/의존 업무 표시 |
| 실패·회복 인수 | view-049.edge: 해제 뒤 접근·다른 매장 연결 손상·secret 문맥화 방지 |
| 효과·판정 | 현재 권한·immutable 준비본·정확한 승인·기존 outbox/결과 대사; 평가에서는 시험 adapter로 외부 효과 차단 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 공식조사→계정→제품검증→지원표시 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 연동 과장·해제 뒤 접근 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F049에 연결합니다 |

### P71-F050 · 파일·직접 입력·API 자료 import와 매핑

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-050 · 원문 IMP-02, IMP-03, P69-I01, P69-D01, PLUS-04, SMB-01 |
| 현재 코드 단서 | partial · W: `scripts/ops/import_manual_sales_csv.py`<br>W: `src/infrastructure/api/finance.py`<br>W: `test/integration/test_manual_sales_csv_pg.py` |
| 필요한 하위 계약 | 원본·형식·매핑·중복키·배치 |
| 구현할 차이 | 원본→추출→preview→승인 배치→부분 실패·취소·대사 |
| 입력 → 정본 → 결과 | 원본 파일/API·매핑·대상·승인 → source manifest·mapping version·batch → API+파일 동일 거래 중복 없음·원본 추적 |
| 정상 인수 | view-050.normal: 오류 행을 분리해 승인 범위만 반영 |
| 실패·회복 인수 | view-050.edge: API+파일 중복·부분 실패 재시도·취소 시 합계 대사 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 승인import·부분실패/취소·행/금액 대사 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 누락/중복·다른 매장 매핑 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F050에 연결합니다 |

### P71-F051 · 판매 원천의 서명·품질·정정·재수집·대사

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-051 · 원문 POS-01, POS-02, POS-03, POS-04, PLUS-04 |
| 현재 코드 단서 | partial · W: `src/infrastructure/api/pos_webhooks.py`<br>W: `src/infrastructure/api/pos_reconciliation.py`<br>W: `test/integration/test_pos_reconciliation_pg.py` |
| 필요한 하위 계약 | 공급자별 서명·식별자·취소 의미 |
| 구현할 차이 | 정상/누락/손상값·서명 봉투·격리·backfill·정정 계보 검증 |
| 입력 → 정본 → 결과 | 서명 봉투·원문·행/합계·정정 → 원천/정정 계보·quarantine·대사 → 누락·손상으로 합계를 오염시키지 않고 원천 건수·금액을 대사 |
| 정상 인수 | view-051.normal: 정상/누락/오류 값을 구별해 집계 |
| 실패·회복 인수 | view-051.edge: NaN/서명 변조/취소 순서/재수집 중복 차단 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 실수신·정정·누락/중복·재수집 대사 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 잘못된 숫자·손상 원천 사용·중복 반영 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F051에 연결합니다 |

### P71-F052 · 업종별 시작 구성·첫 가치·납품 범위

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-052 · 원문 SMB-01, P68-U16, IMP-04 |
| 현재 코드 단서 | partial · W: `src/infrastructure/api/onboarding.py`<br>W: `web/app/onboarding/intro/page.tsx`<br>W: `test/integration/test_onboarding_api_pg.py` |
| 필요한 하위 계약 | 047 매장상태·선택업종·가능 업무 |
| 구현할 차이 | 각 업종 자료·가능 업무·지원/제외·도입 인계 연결 |
| 입력 → 정본 → 결과 | 업종·매장·가능 연결·원천 공백 → 온보딩 상태·지원 범위·납품 manifest → 연동 없는 경우에도 가능한 준비와 미결을 정직하게 표시 |
| 정상 인수 | view-052.normal: 가능한 첫 업무와 필요한 자료 표시 |
| 실패·회복 인수 | view-052.edge: 업종 미선택·연동 부재를 허위 지원으로 숨기지 않음 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 선택 업종의 첫 업무 실제 결과 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 불가능한 업무 약속 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F052에 연결합니다 |

### P71-F053 · 문서 업로드·검색·근거 인용·개정

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-053 · 원문 SMB-01, SMB-08, HQ-02 |
| 현재 코드 단서 | existing · W: `src/infrastructure/api/knowledge.py`<br>W: `src/infrastructure/api/document_revisions.py`<br>W: `test/integration/test_knowledge_upload_pg.py` |
| 필요한 하위 계약 | 원본/version/ACL·ingest·검색 |
| 구현할 차이 | 수집→검색→출처→개정 영향→원본/색인 lifecycle |
| 입력 → 정본 → 결과 | 문서·version·ACL·검색 질의 → 원본·색인·인용·개정/삭제 상태 → 문서와 인용이 현재 권한·버전에 맞음 |
| 정상 인수 | view-053.normal: 권한 있는 최신 근거로 검색·인용 |
| 실패·회복 인수 | view-053.edge: 문서 injection·삭제된 문서·옛 citation 사용 차단 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 업로드→검색/인용→개정/삭제 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_optional_readonly_preview · 분석 초점: 잘못된 인용·오래된 규정 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F053에 연결합니다 |

### P71-F054 · 의무 문서의 담당·만료·버전 추적

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-054 · 원문 SMB-01, SMB-08 |
| 현재 코드 단서 | new_contract · W: `src/infrastructure/api/document_revisions.py`<br>W: `src/application/use_cases/manager_agent_followups.py` |
| 필요한 하위 계약 | 053 원본/버전·의무종류·담당·기한 |
| 구현할 차이 | 소유자·만료·자료 보완·책임자 검토 계약 |
| 입력 → 정본 → 결과 | 의무 문서·담당·만료·개정 → 신규 문서 의무/갱신 계약 → 법적 판단을 확정하지 않고 미결 의무 추적 |
| 정상 인수 | view-054.normal: 기한과 갱신 필요·책임자 검토 연결 |
| 실패·회복 인수 | view-054.edge: 문서 존재를 법적 유효/준수 확정으로 표시하지 않음 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 기한/갱신/미확인 후속,법적 판정 별도 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 기한 누락·준수 확정 과장 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F054에 연결합니다 |

### P71-F055 · 고객사 외부 서비스 접근권 정리

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-055 · 원문 SMB-11 |
| 현재 코드 단서 | new_contract · W: `src/infrastructure/api/control_plane.py`<br>W: `src/infrastructure/api/governance.py` |
| 필요한 하위 계약 | 공급자별 계정·위임·회수 |
| 구현할 차이 | 고객사 IT 권한과 Store OS 권한을 분리한 업무 계약 |
| 입력 → 정본 → 결과 | 고객 외부 계정·위임·회수 요청 → 신규 외부 접근권 작업/공급자 결과 → 승인된 계정 범위와 실제 회수 결과를 대조 |
| 정상 인수 | view-055.normal: 승인 범위의 실제 권한 상태 대조 |
| 실패·회복 인수 | view-055.edge: Store OS 퇴사를 외부 계정 회수 완료로 표시하지 않음 |
| 효과·판정 | 현재 권한·immutable 준비본·정확한 승인·기존 outbox/결과 대사; 평가에서는 시험 adapter로 외부 효과 차단 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 실제 회수 결과,제품 membership와 구분 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 제품 권한과 외부 권한 혼동 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F055에 연결합니다 |

### P71-F056 · 결제수단·유료 자격·가입·재가입·취소

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-056 · 원문 BIL-01, BIL-02 |
| 현재 코드 단서 | existing · W: `src/infrastructure/api/onboarding.py`<br>W: `web/components/BillingPanel.tsx`<br>W: `test/integration/test_billing_methods_pg.py` |
| 필요한 하위 계약 | 결제수단·구독상태·정확한provider요청 |
| 구현할 차이 | 결제수단 등록·교체·직접 URL/API·응답 유실·취소 경합·실 공급자 인수 |
| 입력 → 정본 → 결과 | 결제수단·가입 상태·revision → billing method·entitlement·등록 operation → 자격과 가입 상태가 모든 접근 경로에서 일치 |
| 정상 인수 | view-056.normal: 등록/교체/취소/명시적 재가입 수렴 |
| 실패·회복 인수 | view-056.edge: provider 성공 응답 유실·늦은 응답·직접 API 우회 차단 |
| 효과·판정 | 현재 권한·immutable 준비본·정확한 승인·기존 outbox/결과 대사; 평가에서는 시험 adapter로 외부 효과 차단 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 실등록/가입/취소·응답유실·우회 경로 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 취소된 계약 부활 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F056에 연결합니다 |

### P71-F057 · 반복 청구·계약·매장 증감·환불

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-057 · 원문 BIL-03, BIL-04 |
| 현재 코드 단서 | partial · W: `src/infrastructure/billing/recurring.py`<br>W: `src/infrastructure/billing/collection_worker.py`<br>W: `test/integration/test_recurring_billing_pg.py` |
| 필요한 하위 계약 | 056 구독identity·계약revision·금액 산식 |
| 구현할 차이 | 효력일·revision·UNKNOWN·결과 조회·정정 대사 |
| 입력 → 정본 → 결과 | 계약·효력일·매장 수·청구 주기 → collection intent·provider ref·대사 → 중복 수금 없고 계약별 금액·매장 수 일치 |
| 정상 인수 | view-057.normal: 동일 청구를 한 번 수금하고 UNKNOWN 대사 |
| 실패·회복 인수 | view-057.edge: 해지 경합·환불/크레딧·금액/통화 오류 차단 |
| 효과·판정 | 현재 권한·immutable 준비본·정확한 승인·기존 outbox/결과 대사; 평가에서는 시험 adapter로 외부 효과 차단 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | claim→청구→UNKNOWN대사→정정/환불 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 중복 청구·잘못된 환불 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F057에 연결합니다 |

### P71-F058 · 플랫폼 문의·배정·답변·고객 확인·종결

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-058 · 원문 SUP-01, SUP-02, S14 |
| 현재 코드 단서 | existing · W: `src/infrastructure/api/internal_operations.py`<br>W: `src/domain/services/support_inquiry.py`<br>W: `test/integration/test_support_inquiry_lifecycle_pg.py` |
| 필요한 하위 계약 | 현재 역할 계층·Inquiry |
| 구현할 차이 | 실 수신자·동일 사건·답변·재전송·독립 CS 인수 |
| 입력 → 정본 → 결과 | 지원 문의·역할·배정·답변 → support incident·고객 확인 → 고객 매장 CRM과 별도 사건으로 끝까지 처리 |
| 정상 인수 | view-058.normal: 동일 사건에서 답변·확인·종결 |
| 실패·회복 인수 | view-058.edge: 타 고객 조회·재전송 중복·실제 수신자 없는 완료 방지 |
| 효과·판정 | 사람의 실제 판정/회신을 별도 증거로 보존; 모델 응답으로 대체 금지 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 실배정·답변·고객확인·종결 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 문의 유실·담당자 오표시 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F058에 연결합니다 |

### P71-F059 · 운영지원 인계·제한 접근·회복

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-059 · 원문 SUP-03 |
| 현재 코드 단서 | adjacent · W: `src/infrastructure/api/internal_operations.py`<br>W: `src/infrastructure/api/governance.py` |
| 필요한 하위 계약 | 058 사건·지원담당identity·제한접근 |
| 구현할 차이 | 지원 담당자만으로 조사·권한 있는 조치·개발 이관 |
| 입력 → 정본 → 결과 | 지원 이유·대상·시간·권한 → 제한 지원 접근·조치/인계 기록 → 이유·범위·시간·결과가 기록되고 임의 권한 확대 없음 |
| 정상 인수 | view-059.normal: 허용된 조사·조치·개발 이관 수행 |
| 실패·회복 인수 | view-059.edge: 상시 무제한 접근·추적 없는 쓰기 방지 |
| 효과·판정 | 사람의 실제 판정/회신을 별도 증거로 보존; 모델 응답으로 대체 금지 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 수락·조치·회복·기간종료 접근해제 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 무제한 접근·미해결 종결 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F059에 연결합니다 |

### P71-F060 · 자료 반환·전문가 제한 공유·부분 이탈

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-060 · 원문 GOV-02, SMB-08 |
| 현재 코드 단서 | partial · W: `src/infrastructure/api/governance.py`<br>W: `src/infrastructure/governance/return_artifact.py`<br>W: `test/integration/test_governance_return_artifact_pg.py` |
| 필요한 하위 계약 | 원천manifest·현재범위·정확한승인 |
| 구현할 차이 | 원천/첨부/색인/대화·기억·음성 manifest와 대사 |
| 입력 → 정본 → 결과 | 반환 범위·기간·승인·자료 목록 → manifest·artifact·hash·만료 → 타 매장 포함 없음·범위/기간/만료 명확 |
| 정상 인수 | view-060.normal: 허용 자료를 수량·해시로 대사해 인계 |
| 실패·회복 인수 | view-060.edge: 타 매장 포함·만료 다운로드·정정 후 옛 manifest 방지 |
| 효과·판정 | 현재 권한·immutable 준비본·정확한 승인·기존 outbox/결과 대사; 평가에서는 시험 adapter로 외부 효과 차단 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | artifact검증/다운로드·부분이탈·기한/권한회수 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 누락 반환·범위 초과 공유 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F060에 연결합니다 |

### P71-F061 · 보존·파기·복원 후 재삭제

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-061 · 원문 GOV-03, P68-K15, P68-Q06 |
| 현재 코드 단서 | partial · W: `src/infrastructure/governance/store.py`<br>W: `src/infrastructure/persistence/manager_private_retention.py`<br>W: `test/integration/test_governance_purge_effects_pg.py` |
| 필요한 하위 계약 | 범위manifest·retention·삭제adapter |
| 구현할 차이 | 각 저장소·trace·백업의 완료/보존/실패 연결 |
| 입력 → 정본 → 결과 | 파기 범위·보존 예외·저장소 → purge plan/effect·tombstone·대사 → 복원 뒤 파기 대상 재노출 없음 |
| 정상 인수 | view-061.normal: 원본/파생/색인/trace/백업 결과 확인 |
| 실패·회복 인수 | view-061.edge: 복원 후 재노출·부분 실패의 전체 파기 완료 주장 방지 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 실effect 대사·재시도·복원 후 재삭제 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 잔존 데이터·허위 파기 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F061에 연결합니다 |

### P71-F062 · 공개 체험과 실제 상담 접수

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-062 · 원문 PLAN_67 |
| 현재 코드 단서 | external_owner · M: `docs/plans/PLAN_67_public_demo.md` |
| 필요한 하위 계약 | 외부 앱 기존 계약·실상담 수신처 |
| 구현할 차이 | 실제 상담 수신처·승인 문안·접수 인수 확인 |
| 입력 → 정본 → 결과 | 데모 상담·동의 문안·수신처 → 별도 PLAN67 앱의 접수 기록 → 별도 앱의 상담 접수를 검증하고 본제품 완료로 합산하지 않음 |
| 정상 인수 | view-062.normal: 실 상담의 중복/실패/확인 인수 |
| 실패·회복 인수 | view-062.edge: 체험 기술 성공을 본제품 고객 전환으로 합산하지 않음 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 실제 상담 접수 인수 |
| ADLC·Engine | owner_repository_browser_and_receiver · trace_diagnosis_and_ci_validation · 분석 초점: 상담 유실·지원 범위 과장 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F062에 연결합니다 |

### P71-F063 · 파일럿 성과·설문·공유·보고서

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-063 · 원문 S15, P68-Q10 |
| 현재 코드 단서 | adjacent · W: `src/infrastructure/api/dashboard.py`<br>M: `docs/specs/SSOT_제품정의.md` |
| 필요한 하위 계약 | 지표정의·실원천·표본·권한·기간 |
| 구현할 차이 | 정본 지표·미니 설문·매장/기간 비교·표본 부족·공유/PDF 연결 |
| 입력 → 정본 → 결과 | 성과 지표·설문·기간·표본 → 새 리포트 계약·기존 dashboard 집계 → 원천과 표본·기간·권한이 맞는 리포트를 조회·공유·내보내기 |
| 정상 인수 | view-063.normal: 분모·누락·권한이 맞는 공유/PDF 보고 |
| 실패·회복 인수 | view-063.edge: 표본 부족·개인 피드백 노출·인과 과장 방지 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 조회/공유/export·설문·표본부족·성과해석 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 표본 과장·잘못된 기간·성과 인과 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F063에 연결합니다 |

### P71-F064 · 내부 고객 도입·rollout 관리

| 항목 | 구현·인수 내용 |
|---|---|
| 연결 | view-064 · 원문 S16 |
| 현재 코드 단서 | adjacent · W: `src/infrastructure/api/onboarding.py`<br>W: `src/infrastructure/api/internal_operations.py` |
| 필요한 하위 계약 | 고객단계·담당·047/058/063 해당projection |
| 구현할 차이 | 상담→체험→파일럿→전환과 계약·동의·readiness·문의 연결 |
| 입력 → 정본 → 결과 | contact/demo/pilot·readiness·담당 → 신규 내부 도입 상태 projection → 고객별 준비·미결·실제 전환 근거가 일치 |
| 정상 인수 | view-064.normal: 각 고객의 실제 준비·미결·전환 근거 표시 |
| 실패·회복 인수 | view-064.edge: 기술 배포를 고객 도입 완료로 처리하지 않음 |
| 효과·판정 | 기존 API/서비스 권한 유지; 읽기/계산만으로 완료 상태를 쓰지 않음 · 현재 DB/API·원본/영수증과 해당 기능의 정본 규칙을 대조 |
| 전체 완료 전 연결 | 준비/미결/실제전환의 근거 |
| ADLC·Engine | isolated_application_scenario · trace_diagnosis_and_ci_validation · 분석 초점: 누락된 도입 조건·성급한 전환 |
| 후속 기록 | A 경로 대조 → B 차이 구현 → C 같은 후보 기능 검증 → D 연결/외부 인수. 현재 상태와 증거는 실행 대장의 P71-F064에 연결합니다 |

## 3. 공통 기반7개

기반은 아래 공통 작업이 공급하며 모든 기능에 필요한 부분을 연결합니다. 기존 기반 코드가 있으므로 전체 재구축으로 해석하지 않습니다. 각 기반의 정상/실패 시나리오14개도 설계 JSON과 실행 대장에 포함돼 있습니다.

| 검토 단위 | 공통 작업 | 필요한 보완 | 인수 결과 |
|---|---|---|---|
| view-065 내구 실행·복구·공정한 큐·승인/outbox | P71-C01, P71-C02, P71-C06, P71-C10 | 종료/재개/정체/영수증·외부 UNKNOWN 회귀 | 복구 후 중복 효과 없고 정체가 다른 매장을 막지 않음 |
| view-066 예산·원가·라우팅·하위 호출 합산·실행 성능 | P71-C04, P71-C05, P71-C10 | 성공 비용·공급자 청구와 동시 대화·활성 책임·due 집중·429·PG 포화 조건의 접수/재개/자료반영 지연 측정 | 누적 비용이 빠짐없이 집계되고 사전 부하별 지연·복구 기준을 충족하며 포화·실패가 다른 매장 업무를 침범하지 않음 |
| view-067 기능별 LangSmith 추적·평가·Engine 개선 | P71-C02, P71-C03, P71-C04, P71-C05, P71-C06, P71-C07, P71-C08 | 전체 기능 태깅·데이터셋·실험·Engine 이슈→회귀 연결 | 모든 기능의 미평가/실패/차단이 보이고 수정 전후 비교 가능 |
| view-068 현재 권한·격리·개인정보·도구 정책 | P71-C02, P71-C03, P71-C06, P71-C07, P71-C08, P71-C10 | 모든 사용자 역할·매장·재개·도구 경계 평가 | 다른 매장 노출·승인 전 효과·목적 외 이용 차단 |
| view-069 배포·인증/스토리지 이전·단계 전환·롤백 | P71-C08, P71-C09, P71-C10, P71-C11 | API/worker/job 동일 후보·실 인증·스토리지·rollback | 진행 업무를 보존한 실제 후보 전환·복구 |
| view-070 검토된 MCP·sandbox·커스텀 연동 | P71-C02, P71-C06, P71-C10, P71-C11 | 자격증명·egress·현재 권한·예산·결과 영수증 검증 | 승인된 도구만 호출하고 비밀을 문맥에 노출하지 않음 |
| view-071 전체 기능 회귀·다매장 통합·복원·출시 | P71-C01, P71-C02, P71-C05, P71-C06, P71-C09, P71-C10 | 같은 후보 기능별+교차 흐름+실환경+고객 효과 검증 | 누락·skip·다른 후보를 합산하지 않고 전체 범위 판정 |

## 4. 공급자·원천 후보37개

아래 목록은 기존 기획의 범위를 보존합니다. 표에 있다는 이유로 지원을 약속하지 않습니다. C11이 조사와 조건을 관리하고, 실제 source/adapter/UI 구현은 P71-F049/F051 및 해당 업무 작업이 맡습니다. “연구 완료”, “인증 가능”, “로컬 계약 통과”, “실제 제품 인수”를 각각 기록합니다. API가 없거나 권한을 얻지 못하면 공식 제휴·승인된 파일 import·수동 입력 등 실제 가능한 방법과 제한을 해당 기능에 명시합니다.

| 후보 ID | 공급자·원천 | 확인할 범위 | 기존 보류 |
|---|---|---|---|
| global-1 | Asana | 원문에 열거된 검증 후보. 현재 제품 범위·API·계정·효과 계약 재확인 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| global-2 | Box | 원문에 열거된 검증 후보. 현재 제품 범위·API·계정·효과 계약 재확인 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| global-3 | Canva | 원문에 열거된 검증 후보. 현재 제품 범위·API·계정·효과 계약 재확인 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| global-4 | Dropbox | 원문에 열거된 검증 후보. 현재 제품 범위·API·계정·효과 계약 재확인 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| global-5 | Figma | 원문에 열거된 검증 후보. 현재 제품 범위·API·계정·효과 계약 재확인 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| global-6 | Granola | 원문에 열거된 검증 후보. 현재 제품 범위·API·계정·효과 계약 재확인 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| global-7 | HighLevel | 원문에 열거된 검증 후보. 현재 제품 범위·API·계정·효과 계약 재확인 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| global-8 | Intuit QuickBooks | 원문에 열거된 검증 후보. 현재 제품 범위·API·계정·효과 계약 재확인 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| global-9 | Klaviyo | 원문에 열거된 검증 후보. 현재 제품 범위·API·계정·효과 계약 재확인 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| global-10 | Lovable | 원문에 열거된 검증 후보. 현재 제품 범위·API·계정·효과 계약 재확인 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| global-11 | Notion | 원문에 열거된 검증 후보. 현재 제품 범위·API·계정·효과 계약 재확인 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| global-12 | Shopify | 원문에 열거된 검증 후보. 현재 제품 범위·API·계정·효과 계약 재확인 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| global-13 | Slack | 원문에 열거된 검증 후보. 현재 제품 범위·API·계정·효과 계약 재확인 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| global-14 | Stripe | 원문에 열거된 검증 후보. 현재 제품 범위·API·계정·효과 계약 재확인 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| global-15 | Zoom | 원문에 열거된 검증 후보. 현재 제품 범위·API·계정·효과 계약 재확인 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| global-16 | Facebook 사업 계정 | 원문에 열거된 검증 후보. 현재 제품 범위·API·계정·효과 계약 재확인 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| global-17 | Instagram 사업 계정 | 원문에 열거된 검증 후보. 현재 제품 범위·API·계정·효과 계약 재확인 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| CONN-KR-01 | 네이버 스마트스토어 | 커머스 API: 인증, 문의, 상품, 주문, 정산 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| CONN-KR-02 | 네이버 스마트플레이스 | 솔루션 제휴 안내(예약·리뷰·업체 정보 권한은 미확인) | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| CONN-KR-03 | 토스플레이스 | 앱 설치 매장의 주문·결제·카탈로그 조회, 지원 이벤트, 제한된 쓰기 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| CONN-KR-04 | 카페24 | OAuth 기반 상품·주문·회원 관리자 기능 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| CONN-KR-05 | 쿠팡 | 판매자용 상품·주문·물류·반품 Open API | gcp_deploy_hold_ip_allowlist |
| CONN-KR-06 | 카카오 알림톡 | 정보성 메시지, 승인 템플릿, 공식 딜러 경로 | kakao_external_hold |
| CONN-KR-07 | 카카오 상담톡 | 사업용 상담 서비스 | kakao_external_hold |
| CONN-KR-08 | 카카오 브랜드 메시지 | 광고 메시지용 대상·채널·딜러 요건 | kakao_external_hold |
| CONN-KR-09 | 팝빌 | 전자문서, 홈택스수집, 계좌조회 등 개별 API 상품 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| CONN-KR-10 | 이카운트 | 거래처·품목·영업·구매·생산·재고의 방향별 API | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| CONN-KR-11 | 기업마당 | 지원사업·행사정보 API와 신청 안내 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| CONN-KR-12 | 배달앱·다른 POS·예약툴·구인 서비스 | 제품별 권한과 범용 API 계약 미확인 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| data-1 | K-Startup | 기존 SPEC 원천·현재 기능별 연결 검증 필요 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| data-2 | 소진공 상권 정보 | 기존 SPEC 원천·현재 기능별 연결 검증 필요 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| data-3 | 기상청 날씨 | 기존 SPEC 원천·현재 기능별 연결 검증 필요 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| data-4 | 법제처 법령 근거 | 기존 SPEC 원천·현재 기능별 연결 검증 필요 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| data-5 | 국세청 사업자등록 진위·상태 | 기존 SPEC 원천·현재 기능별 연결 검증 필요 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| data-6 | 국토교통부 실거래가 | 기존 SPEC 원천·현재 기능별 연결 검증 필요 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| data-7 | CODEF | 기존 SPEC 원천·현재 기능별 연결 검증 필요 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |
| data-8 | Google Business Profile 리뷰 | 기존 SPEC 원천·현재 기능별 연결 검증 필요 | 원문에서 별도 지정 없음. 실환경 조건 확인 필요 |

후보마다 담당 기능,공식 출처·확인 날짜,계정/앱 권한,토큰 보관/회수,읽기·쓰기 범위,금액/시각/취소 의미,callback 서명,rate limit,retry/UNKNOWN/중복 처리,실제 결과 조회,비용,테스트 계정,제품 지원 표시 조건을 기록합니다. 이는 검토 항목이며37개 모두 동일한 API를 제공한다는 뜻이 아닙니다. 비밀 값은 기록하지 않습니다.

## 5. 기능 간 연결과 인수

- SEAM-01 기능 간 전환: 원문 범위 대응표의 연결 사례와 관련 기능 ID를 실행 fixture에 고정합니다. 같은 후보의 실제 상태와 사용자 결과를 검사하고 결과는 실행 대장의 integration_suites에 남깁니다.
- SEAM-02 새 요청과 동시 업무: 원문 범위 대응표의 연결 사례와 관련 기능 ID를 실행 fixture에 고정합니다. 같은 후보의 실제 상태와 사용자 결과를 검사하고 결과는 실행 대장의 integration_suites에 남깁니다.
- SEAM-03 계획→콘텐츠→실행: 원문 범위 대응표의 연결 사례와 관련 기능 ID를 실행 fixture에 고정합니다. 같은 후보의 실제 상태와 사용자 결과를 검사하고 결과는 실행 대장의 integration_suites에 남깁니다.
- SEAM-04 자료 정정: 원문 범위 대응표의 연결 사례와 관련 기능 ID를 실행 fixture에 고정합니다. 같은 후보의 실제 상태와 사용자 결과를 검사하고 결과는 실행 대장의 integration_suites에 남깁니다.
- SEAM-05 앱 종료 뒤 자료·응답 도착: 원문 범위 대응표의 연결 사례와 관련 기능 ID를 실행 fixture에 고정합니다. 같은 후보의 실제 상태와 사용자 결과를 검사하고 결과는 실행 대장의 integration_suites에 남깁니다.
- SEAM-06 일시정지·중지: 원문 범위 대응표의 연결 사례와 관련 기능 ID를 실행 fixture에 고정합니다. 같은 후보의 실제 상태와 사용자 결과를 검사하고 결과는 실행 대장의 integration_suites에 남깁니다.
- SEAM-07 연동 장애·복구: 원문 범위 대응표의 연결 사례와 관련 기능 ID를 실행 fixture에 고정합니다. 같은 후보의 실제 상태와 사용자 결과를 검사하고 결과는 실행 대장의 integration_suites에 남깁니다.
- SEAM-08 사업 성과: 원문 범위 대응표의 연결 사례와 관련 기능 ID를 실행 fixture에 고정합니다. 같은 후보의 실제 상태와 사용자 결과를 검사하고 결과는 실행 대장의 integration_suites에 남깁니다.

점주·직원·본사,6개 업종,국내 업무 사례10개와 연결 흐름5개는 [범위 대응표](../../design/adlc-engine-scope-map-20261010.md)의 원문을 사용합니다. 모든 기능을 모든 업종에 기계적으로 적용하지 않고 적용 여부와 근거를 기록합니다. 단일 업무 평균점수로 기능 간 전환·자료 정정·중지·회복·성과 인수를 대신하지 않습니다.
