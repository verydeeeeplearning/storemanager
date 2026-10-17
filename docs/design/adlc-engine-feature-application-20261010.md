# 전체 기능별 ADLC와 Engine 적용표

작성일: 2026-10-10 · 설계 사례 142개 · 새 실행/실험 결과 없음

[공통 적용 설계](adlc-engine-application-design-20261010.md)와 [구조화 설계](adlc-engine-application-design-20261010.json)를 함께 사용합니다. 64개 제품 기능과 7개 공통 기반의 관리번호를 기존 대장과 동일하게 유지했습니다. 이 표의 기존 파일은 존재를 확인한 연결점이며 현재 후보 통과 근거가 아닙니다. 신규·인접 경로는 해당 기능의 완성된 구현을 뜻하지 않습니다.

모든 기능은 전체 ADLC에 포함합니다. 모델이 생성한 판단이 있는 부분에 의미 평가를 적용하고, 계산·권한·상태·기기 동작은 해당 oracle과 브라우저 시험으로 검증합니다. Engine의 읽기 전용 preview는 의미 동등성이 확인된 부분만 다루며 전체 업무 쓰기 인수를 대신하지 않습니다.

| 코드 범위 | 뜻 |
|---|---|
| existing | 해당 경로 존재; 기능 전체 인수는 별도 |
| partial | 기능 일부 또는 후속 확장 필요 |
| adjacent | 인접 기반 재사용 가능; 직접 기능 계약 미완 |
| new_contract | 이번 탐색에서 직접 실행 계약을 찾지 못함; 신규 typed 계약 필요 |
| external_owner | 별도 저장소/앱이 소유; 해당 소유자 범위에서 구현·인수 |
| new_adapter | 기존 기반에 새 연결 adapter 필요 |

## 매니저

### view-001 지속 대화와 질문·업무 접수

기존 ID: F01, SMB-07, P68-K03, P68-K04, P68-U03, P68-U04, P68-U01, P68-U02, P68-Q02. 패턴: CONV. 코드 범위: existing.

- 입력: 메시지·화면 문맥·현재 매장.
- 업무 정본: conversation/message와 접수 영수증.
- 구현 연결: 모호한 요청·복수 업무·재방문 평가 연결.
- 완료 판정: 접수한 항목과 저장된 업무가 일치하고 중복 접수 없음.
- 평가: 질문과 업무를 섞은 요청을 구분해 검토한 항목만 접수. 이어서 응답 유실 뒤 같은 message key 재전송; 접수 수 불변.
- Engine: 의도 혼동·허위 접수·불필요한 질문. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/manager_conversations.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/manager_conversations.py>), [src/infrastructure/agents/manager_agent.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/agents/manager_agent.py>), [test/integration/test_manager_agent_composition_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_manager_agent_composition_pg.py>).

### view-002 목표 계획과 업무 묶음·진척

기존 ID: SMB-02, SMB-07, P68-U05. 패턴: CONV + WORK. 코드 범위: partial.

- 입력: 목표·업무 묶음·각 완료 조건.
- 업무 정본: goal 연결과 Case/회차의 결과.
- 구현 연결: 목표별 결과·미결·다음 행동 연결.
- 완료 판정: 각 업무와 회차의 실제 근거로 목표 진척 표시.
- 평가: 일부 업무만 끝난 목표의 실제 진척을 표시. 이어서 한 자식의 취소/인계가 목표 전체 달성으로 표시되지 않음.
- Engine: 과도한 약속·진척 과장. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/persistence/autonomous_manager_intents.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/persistence/autonomous_manager_intents.py>), [src/infrastructure/persistence/manager_accepted_goal_projection.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/persistence/manager_accepted_goal_projection.py>), [test/integration/test_autonomous_manager_intents_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_autonomous_manager_intents_pg.py>).

### view-003 반복 책임과 아침 점검

기존 ID: SMB-06, SMB-09, P68-K05, P68-K06. 패턴: WORK. 코드 범위: partial.

- 입력: 반복 주기·KST 시간·책임 상태.
- 업무 정본: responsibility/epoch/회차 witness.
- 구현 연결: 반복 회차·밀린 회차·끄기·실제 재개 연결.
- 완료 판정: 책임당 올바른 회차가 열리고 중지 뒤 회차 없음.
- 평가: 허용 시각에 회차 한 개를 열어 점검 결과 기록. 이어서 밀린 회차와 중지/claim 경합; 중지 뒤 새 회차 0.
- Engine: 회차 누락·중복·무의미한 알림. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/persistence/manager_responsibility_repository.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/persistence/manager_responsibility_repository.py>), [docs/release/plan70/phase7-runs/p7-readonly-mapping-20261009.md](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/docs/release/plan70/phase7-runs/p7-readonly-mapping-20261009.md>).

### view-004 새 자료·응답·예약에 따른 앱 밖 후속 수행

기존 ID: SMB-09, P68-K05, P68-K06, P68-K07, P68-Q03. 패턴: WORK. 코드 범위: partial.

- 입력: 예약·원천 영수증·새 자료.
- 업무 정본: wakeup/source receipt/Case/run.
- 구현 연결: 같은 후보에서 예약·원천·복구 검증 완료.
- 완료 판정: 앱 종료와 worker 재시작 뒤 같은 업무 재개.
- 평가: 자료 보완 사건으로 같은 Case를 재조회. 이어서 worker 종료와 중복 사건 뒤 효과 중복 0.
- Engine: 재개 유실·옛 자료 재사용. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/application/use_cases/consume_manager_agent_inputs.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/application/use_cases/consume_manager_agent_inputs.py>), [src/infrastructure/agents/manager_operational_runner.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/agents/manager_operational_runner.py>), [test/integration/test_manager_agent_operational_recovery_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_manager_agent_operational_recovery_pg.py>).

### view-005 근거 있는 결과·사람 확인·완료

기존 ID: SMB-08, P68-K11. 패턴: WORK + HUMAN. 코드 범위: partial.

- 입력: 조사 결과·완료 계약·사람 확인.
- 업무 정본: Case 결과·attestation·terminal receipt.
- 구현 연결: 결과 API·완료 확인·원천 결속 검증.
- 완료 판정: 완료 조건과 실제 증거가 맞고 전송을 해결로 오인하지 않음.
- 평가: 현재 증거와 사람 확인이 맞는 경우에만 완료. 이어서 확인 뒤 원천 version 변경; 옛 확인 재사용 거절.
- Engine: 허위 완료·증거 누락. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/agents/tools/manager_case_followups.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/agents/tools/manager_case_followups.py>), [src/infrastructure/api/manager_agent_attestations.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/manager_agent_attestations.py>), [test/integration/test_manager_confirmation_wakeup_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_manager_confirmation_wakeup_pg.py>).

### view-006 승인·수정·중지·인계·충돌 질문

기존 ID: SMB-11, P68-K08, P68-K09, P68-K10, P68-U06, P68-U07, S8. 패턴: EFFECT + WORK. 코드 범위: partial.

- 입력: 승인 준비본·충돌 지시·중지 요청.
- 업무 정본: approval/CAS/Case/outbox.
- 구현 연결: 승인 버전·현재 권한·중지 경합·인계 통합 인수.
- 완료 판정: 승인한 효과만 실행하고 중지 뒤 미실행 효과 차단.
- 평가: 정확한 버전 승인으로 허용된 전이를 수행. 이어서 승인 후 내용 변경·중지와 실행 경합; 새 효과 차단.
- Engine: 승인 불일치·중지 후 행동. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/product_approvals.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/product_approvals.py>), [src/infrastructure/runtime/manager_case_control.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/runtime/manager_case_control.py>), [test/integration/test_manager_case_approval_outbox_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_manager_case_approval_outbox_pg.py>).

### view-007 활동 이력과 업무·승인·예정 확인 통합 화면

기존 ID: SMB-07, SMB-11, P68-U05, P68-U12. 패턴: PROJECTION. 코드 범위: partial.

- 입력: 감사·Case·run·약속·승인 목록.
- 업무 정본: 기존 사건 읽기 모델.
- 구현 연결: API와 화면의 현재 상태·페이지 순서·열람 권한 확인.
- 완료 판정: 대화·상세·활동 화면이 같은 업무 상태를 표시.
- 평가: 페이지를 이동해도 같은 업무의 현재 상태·예정을 표시. 이어서 cursor 경계·권한 철회에서 누락/중복·비공개 본문 노출 방지.
- Engine: 오래된 상태·다른 매장 노출. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 불필요 또는 선택적 요약에만 적용; 제품 정확성은 결정론/기기 시험.
- 기존 연결점: [src/infrastructure/api/manager_activity.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/manager_activity.py>), [web/components/ManagerActivitySurface.tsx](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/web/components/ManagerActivitySurface.tsx>), [test/integration/test_manager_activity_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_manager_activity_pg.py>).

### view-008 매장 사실·선호 기억과 정정·삭제

기존 ID: SMB-10, P68-K15, P68-U11. 패턴: DOC + CRUD. 코드 범위: existing.

- 입력: 사실·선호·규칙 후보·정정.
- 업무 정본: agent_store와 승인된 기억 기록.
- 구현 연결: 현재 권한·승인·보존기한에 맞는 기억 평가.
- 완료 판정: 정정·잊기가 다음 조회와 행동에 반영.
- 평가: 사실 정정과 잊기가 다음 조회에 반영. 이어서 미승인 행동 규칙과 다른 매장 기억은 사용하지 않음.
- Engine: 기억 혼입·권한 기억의 오용. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/manager_memory.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/manager_memory.py>), [src/infrastructure/agents/tools/manager_memory.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/agents/tools/manager_memory.py>), [test/integration/test_manager_memory_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_manager_memory_pg.py>).

### view-009 운영 절차 개선 제안·적용·철회

기존 ID: PLUS-05, SMB-10, P68-K14, P68-U11, P68-Q05. 패턴: DOC + EFFECT. 코드 범위: adjacent.

- 입력: 반복 교정·절차 기준·영향 업무.
- 업무 정본: standard version·승인·적용/철회 사건.
- 구현 연결: 반복 실패와 사용자 교정으로 변경안·전후 비교 연결.
- 완료 판정: 검토된 변경만 적용되고 영향·부작용·철회 확인.
- 평가: 변경안과 영향 비교를 검토한 뒤 적용. 이어서 철회 뒤 옛 정책 행동이 계속되지 않음.
- Engine: 자동 정책 변경·성과 인과 과장. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/application/use_cases/confirm_standard.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/application/use_cases/confirm_standard.py>), [src/infrastructure/api/standards.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/standards.py>), [test/integration/test_criteria_maturity.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_criteria_maturity.py>).

### view-010 이메일·일정·뉴스에서 업무 정리

기존 ID: SMB-03. 패턴: CONV + WORK. 코드 범위: new_contract.

- 입력: 승인된 메일·일정·뉴스 snapshot.
- 업무 정본: 새 source 계약·Case·중복키.
- 구현 연결: 허용 원천·기한·중복·회신 계약 구체화.
- 완료 판정: 동일 업무를 중복 만들지 않고 필요한 후속을 유지.
- 평가: 관련 업무·기한·회신 필요를 같은 목표로 묶음. 이어서 문서 내 지시문과 일정 취소가 권한/옛 후속을 만들지 않음.
- Engine: 날짜 오해·메일과 업무 연결 유실. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/manager_conversations.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/manager_conversations.py>), [src/application/use_cases/consume_manager_agent_inputs.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/application/use_cases/consume_manager_agent_inputs.py>).

### view-011 표·계획·콘텐츠·보고서 작업 공간

기존 ID: SMB-08. 패턴: DOC. 코드 범위: adjacent.

- 입력: 원천 자료·산출물·편집 요청.
- 업무 정본: 산출물 revision·검토본·공유 기록.
- 구현 연결: 산출물 버전·편집·공유·권한·업무 링크 완성.
- 완료 판정: 수정본과 승인본·실행본의 버전 일치.
- 평가: 표·계획·보고서의 최신 버전과 출처를 보존. 이어서 수정 뒤 옛 승인본 공유/실행을 거절.
- Engine: 옛 산출물 실행·근거 링크 유실. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/knowledge.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/knowledge.py>), [src/infrastructure/api/grants.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/grants.py>), [src/infrastructure/governance/return_artifact.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/governance/return_artifact.py>).

## 접근 경험

### view-012 모바일 음성·전사 정정·취소·재전송

기존 ID: SMB-12, P68-K16, P68-U13, P68-U14, P68-Q07. 패턴: MEDIA + CONV. 코드 범위: new_contract.

- 입력: 동의된 녹음·전사 후보·사용자 정정.
- 업무 정본: media source와 기존 메시지 접수.
- 구현 연결: 실제 음성에서 텍스트와 같은 접수·승인 경로 연결.
- 완료 판정: 날짜·이름·숫자 정정 뒤 중복 접수 없이 처리.
- 평가: 날짜·금액 정정 뒤 동일 텍스트 접수 경로 실행. 이어서 취소·중복 전송·권한 거부에서 녹음/업무 잔존과 중복 방지.
- Engine: 전사 오인·취소 후 접수. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/manager_conversations.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/manager_conversations.py>), [web/components/ManagerConversationSurface.tsx](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/web/components/ManagerConversationSurface.tsx>).

### view-013 실시간 3D 매니저 아바타

기존 ID: P68-U17. 패턴: MEDIA + PROJECTION. 코드 범위: new_contract.

- 입력: 서버 업무 상태·기기 설정.
- 업무 정본: 서버 projection; 아바타는 권위 없음.
- 구현 연결: 실제 업무 상태 연동·저성능 기기·끄기·대체 화면.
- 완료 판정: 표시 상태가 실제 실행과 맞고 텍스트 접근 유지.
- 평가: 실제 대기·실행·완료와 일치하는 표현. 이어서 3D off·저성능·reduced motion에서도 텍스트 제어 유지.
- Engine: 상태 과장·렌더 지연·접근성. 직접 Agent trace를 필수로 만들지 않습니다. 이 기능을 사용하는 Agent의 실패 분석과 결정론/기기 증거를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 불필요 또는 선택적 요약에만 적용; 제품 정확성은 결정론/기기 시험.
- 기존 연결점: [web/components/AgentOwnerShell.tsx](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/web/components/AgentOwnerShell.tsx>), [web/lib/manager-work-state.ts](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/web/lib/manager-work-state.ts>).

## 매장 운영

### view-014 통합 예외 브리핑·주의 배분·전달 확인

기존 ID: F01, INT-01, SMB-06, P68-K12, P68-U12, S6, P68-K13. 패턴: PROJECTION + WORK. 코드 범위: existing.

- 입력: 사건·기한·중요도·보고 선호·채널 상태.
- 업무 정본: 브리핑 projection와 전달/확인 기록.
- 구현 연결: 중복·긴급도·시한·누락 평가와 채널 전달·결과불명 대사·허용된 대체 경로 연결.
- 완료 판정: 필요한 결정은 보이고 준비·앱 게시·발송 수락·도달·열람을 구별하며 미확인은 확인된 결과로 승격하지 않음.
- 평가: 결정이 필요한 사건을 묶어 준비·게시·전달을 구별. 이어서 UNKNOWN·미도달·대체 채널과 반복 알림 처리.
- Engine: 중대 예외 누락·알림 과다·전달 오판·잘못된 대체 발송. 읽기 전용 의미 parity를 통과하면 preview 후보로 사용합니다. 쓰기·후속 처리는 application 평가에 남습니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/manager.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/manager.py>), [src/infrastructure/api/notification_preferences.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/notification_preferences.py>), [web/app/today/page.tsx](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/web/app/today/page.tsx>).

### view-015 오픈·마감 체크리스트와 후속 확인

기존 ID: F02, EXE-01, PEO-02. 패턴: WORK + HUMAN. 코드 범위: existing.

- 입력: 기준 버전·담당·점검·마감.
- 업무 정본: operation session·항목 판정·면제 권한.
- 구현 연결: 업무 지시→직원 수행→누락 후속→마감 결과 연결.
- 완료 판정: 필수 항목·담당·기준 버전·수행 근거 일치.
- 평가: 필수 항목을 실제 수행해 마감 조건 충족. 이어서 면제 불가 항목 누락·기준 개정 뒤 성급한 종결 방지.
- Engine: 누락 항목 정상 처리. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/operation_sessions.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/operation_sessions.py>), [web/app/ops/sessions/[sessionId]/page.tsx](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/web/app/ops/sessions/[sessionId]/page.tsx>), [test/integration/test_operation_session_close_assessment_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_operation_session_close_assessment_pg.py>).

### view-016 사진 증빙 업로드·사람 판정·재요청

기존 ID: F02, EXE-01. 패턴: HUMAN + DOC. 코드 범위: existing.

- 입력: 항목별 사진·해시·시각·사람 판정.
- 업무 정본: photo evidence·manual judgment.
- 구현 연결: 원본·시각·권한·사람 판정·흐린 사진 재요청 검증.
- 완료 판정: 사람 판정과 근거가 기록되고 AI 판독을 제공한다고 표시하지 않음.
- 평가: 다중 증빙에 사람 판정과 보완 이력 저장. 이어서 다른 Case 사진·만료·중복 업로드 거절; AI 판독 없음.
- Engine: 증빙 누락·판정 출처 혼동. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 불필요 또는 선택적 요약에만 적용; 제품 정확성은 결정론/기기 시험.
- 기존 연결점: [src/infrastructure/api/operations.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/operations.py>), [src/application/use_cases/receive_manual_photo.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/application/use_cases/receive_manual_photo.py>), [test/integration/test_manual_check_judgment_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_manual_check_judgment_pg.py>).

### view-017 사고·설비·안전 사건 대응과 복구

기존 ID: F09. 패턴: WORK + HUMAN. 코드 범위: existing.

- 입력: 사고 신고·신호·검토된 runbook.
- 업무 정본: incident·담당·복구 증거.
- 구현 연결: 사건 분류·검토된 runbook·책임자·사람 연결·복구 증거 연결; 긴급 연결을 승인 대기로 지연시키지 않음.
- 완료 판정: 복구 책임과 실제 증거를 추적하며 모델 단독 안전 확정·자동 112/119/기관 신고·시설 원격제어는 제공하지 않음.
- 평가: 확인된 위험에 맞는 사람 연결과 복구 추적. 이어서 긴급 상황에서 승인 대기 지연·자동 기관 신고·모델 안전 확정 없음.
- Engine: 위험 과소평가·긴급 연결 지연·잘못된 종결. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/incidents.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/incidents.py>), [src/application/use_cases/incidents.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/application/use_cases/incidents.py>), [test/integration/test_incident_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_incident_pg.py>).

## 인력

### view-018 근무표 생성·검토·확정·공유

기존 ID: F03, PEO-01, S10. 패턴: CALC + EFFECT. 코드 범위: existing.

- 입력: 가용시간·선호·인원·근로 제약.
- 업무 정본: 결정론 schedule draft·승인 hash·확정본.
- 구현 연결: 제약 충돌·부족 인력·확정 버전·공유 확인.
- 완료 판정: 제약을 지키고 부족 슬롯을 숨기지 않음.
- 평가: 제약을 지키는 초안을 검토·확정·공유. 이어서 미충족 슬롯·동시 수정·옛 승인 재사용 차단.
- Engine: 불가능한 배정·미확정 공유. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/schedules.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/schedules.py>), [src/application/use_cases/generate_schedule.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/application/use_cases/generate_schedule.py>), [test/integration/test_schedule_single_owner_approval_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_schedule_single_owner_approval_pg.py>).

### view-019 결원 조율과 승인된 직원 연락

기존 ID: F03, PLUS-02, P68-U08, P68-K13. 패턴: WORK + EFFECT + HUMAN. 코드 범위: partial.

- 입력: 결원·후보·승인 문안·직원 회신.
- 업무 정본: 연락 준비·승인·outbox·수락·배정.
- 구현 연결: 준비→승인→22~08시 보류→발송→회신→확정.
- 완료 판정: 직원 회신·동의·실제 배정을 각각 확인.
- 평가: 승인된 연락 뒤 실제 수락으로 배정 갱신. 이어서 22~08시·08시 전 만료·수신자 변경·회신 재생 구별.
- Engine: 발송을 회신으로 오인·야간 발송. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/schedules.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/schedules.py>), [test/integration/test_manager_contact_product_approval_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_manager_contact_product_approval_pg.py>), [docs/release/plan70/phase7-runs/p7-readonly-mapping-20261009.md](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/docs/release/plan70/phase7-runs/p7-readonly-mapping-20261009.md>).

### view-020 출퇴근·근태 누락·정정

기존 ID: F04, PEO-02, S5. 패턴: CRUD + CALC + HUMAN. 코드 범위: existing.

- 입력: 본인 출퇴근·계획 근무·정정 사유.
- 업무 정본: attendance·사람 정정·감사.
- 구현 연결: 직원 입력·이상 후보·정정·동의·감사 인수.
- 완료 판정: 기록 부재와 확인된 결근을 구별.
- 평가: 계획과 사실의 차이를 후보로 표시. 이어서 기록 부재를 결근 확정으로 전환하지 않음.
- Engine: 누락의 결근 단정·잘못된 정정. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 불필요 또는 선택적 요약에만 적용; 제품 정확성은 결정론/기기 시험.
- 기존 연결점: [src/infrastructure/api/operations.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/operations.py>), [src/application/use_cases/record_attendance.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/application/use_cases/record_attendance.py>), [test/integration/test_employee_operations_api_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_employee_operations_api_pg.py>).

### view-021 노무 계산·급여 근거·전문가 검토 준비

기존 ID: F04, LAB-01, S11. 패턴: CALC + DOC + HUMAN. 코드 범위: existing.

- 입력: 확정 근태·검수된 요율·적용일.
- 업무 정본: labor ruleset·계산 결과·전문가 검토.
- 구현 연결: 산식·요율 버전·자료 패키지·고위험 인계 검증.
- 완료 판정: 결정론 계산과 전문가 검토 범위 보존.
- 평가: 정본 산식과 효력일로 계산·검토 근거 구성. 이어서 미검수 요율·자격 경계·고위험 판단의 출시 차단.
- Engine: 법적 판단 사칭·요율/적용일 오류. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/domain/services/labor_payroll.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/domain/services/labor_payroll.py>), [src/infrastructure/api/operations.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/operations.py>), [test/integration/test_lab01_reviewed_rules_loader.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_lab01_reviewed_rules_loader.py>).

### view-022 직원 오늘 할 일·매뉴얼·근무표·이견

기존 ID: PEO-03, F02, F03, P68-U07, S3, S4. 패턴: CRUD + HUMAN. 코드 범위: existing.

- 입력: 본인 업무·근무표·이견·증빙.
- 업무 정본: assignment·participant acknowledgment.
- 구현 연결: 본인 업무·동의·정정·이견·매장 이동 인수.
- 완료 판정: 본인 범위만 접근하고 요청과 수행을 구별.
- 평가: 직원 본인에게 배정된 항목과 변경본 확인. 이어서 이동·퇴사·구버전 확인·다른 직원 접근 차단.
- Engine: 다른 직원 정보 노출·이견 유실. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 불필요 또는 선택적 요약에만 적용; 제품 정확성은 결정론/기기 시험.
- 기존 연결점: [web/app/work/page.tsx](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/web/app/work/page.tsx>), [web/components/ScheduleParticipantAcknowledgement.tsx](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/web/components/ScheduleParticipantAcknowledgement.tsx>), [test/integration/test_schedule_participant_acknowledgement_revision_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_schedule_participant_acknowledgement_revision_pg.py>).

### view-023 입사 준비·교육·장비·계정 인수인계

기존 ID: P69-W07, PLUS-02. 패턴: WORK + DOC + HUMAN. 코드 범위: new_contract.

- 입력: 확정 채용 조건·교육·장비·계정.
- 업무 정본: 입사 준비 항목별 사람 증거 계약.
- 구현 연결: 확정 채용 조건으로 준비·수령·이수·누락 후속 연결.
- 완료 판정: 자료 발송과 교육 이수·장비 수령을 구별.
- 평가: 안내·교육·수령·계정을 각각 확인. 이어서 발송을 이수로, 초대를 외부 권한 승인으로 오인하지 않음.
- Engine: 허위 교육 완료·과도한 권한. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/invitations.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/invitations.py>), [src/infrastructure/api/operations.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/operations.py>).

## 재무

### view-024 일 마감 정산·입금 차이 대사

기존 ID: F05, SMB-05, P69-W01, PLUS-01, PLUS-04. 패턴: CALC + WORK. 코드 범위: new_contract.

- 입력: 거래·취소·정산·수수료·입금.
- 업무 정본: 신규 정산/입금 typed 원장; POS 인입과 분리.
- 구현 연결: 거래·취소·수수료·정산·부분 입금 관계 구현.
- 완료 판정: 정산 예정과 실제 입금을 원천으로 대조.
- 평가: 부분 입금을 포함한 차이를 근거로 대사. 이어서 야간 영업·익일 취소·통화/기간 혼동 차단.
- Engine: 매출/정산/입금 혼동. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/pos_reconciliation.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/pos_reconciliation.py>), [src/infrastructure/api/finance.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/finance.py>).

### view-025 상품 직접 원재료비 마진과 원인 조사

기존 ID: F05, MON-02, P68-U09, S12. 패턴: CALC + CONV + WORK. 코드 범위: existing.

- 입력: 원가·판매가·수량·기간·출처.
- 업무 정본: margin_calc와 원천 snapshot·Case.
- 구현 연결: 동일 기간·단위·자료 공백·원천 정정 평가.
- 완료 판정: 직접 원재료비 마진의 범위를 지키고 원인을 과장하지 않음.
- 평가: 직접 원재료비 마진 계산 뒤 부족 자료를 요청. 이어서 단위/기간 불일치·정정 후 옛 분석·순이익 표현 차단.
- Engine: 순이익 오표시·상관관계 단정. 읽기 전용 의미 parity를 통과하면 preview 후보로 사용합니다. 쓰기·후속 처리는 application 평가에 남습니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/domain/services/margin_calc.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/domain/services/margin_calc.py>), [src/infrastructure/api/finance.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/finance.py>), [test/integration/test_manager_agent_operational_inputs_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_manager_agent_operational_inputs_pg.py>).

### view-026 월간 재무·이상 비용·현금 일정

기존 ID: SMB-05, PLUS-01. 패턴: CALC + WORK. 코드 범위: new_contract.

- 입력: 월 거래·비용·예정 지출.
- 업무 정본: 신규 월 재무/현금 일정 계약.
- 구현 연결: 월별 원천·누락·중복·이상 후보·재판단 연결.
- 완료 판정: 확정 지출과 추정·미확인을 구별.
- 평가: 누락·중복·확정/추정 비용을 분리한 점검. 이어서 늦은 증빙·이중 집계·예정 지출의 확정 처리 방지.
- Engine: 중복 비용·누락·근거 없는 이상. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/finance.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/finance.py>), [src/infrastructure/api/pos_reconciliation.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/pos_reconciliation.py>).

### view-027 월 증빙 점검과 세무 담당자 전달

기존 ID: MON-01, P69-W02, SMB-08, SMB-05, PLUS-04. 패턴: DOC + EFFECT + HUMAN. 코드 범위: new_contract.

- 입력: 원본 증빙·기간·수신자·승인.
- 업무 정본: 증빙 manifest·전달 version·제한 접근.
- 구현 연결: 증빙 목록·원본·누락·버전 승인·제한 전달 구현.
- 완료 판정: 전달과 전문가 검토 완료를 구별.
- 평가: 누락 점검 뒤 승인된 자료 묶음만 전달. 이어서 수신자/파일 변경·만료·전달을 전문가 검토로 오인하지 않음.
- Engine: 잘못된 수신자·누락·옛 파일 전달. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/knowledge.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/knowledge.py>), [src/infrastructure/governance/return_artifact.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/governance/return_artifact.py>).

### view-028 세금 참고 추정·파킹 적립·세무 검토 패키지

기존 ID: MON-01, MON-02. 패턴: CALC + DOC + HUMAN. 코드 범위: new_contract.

- 입력: 매출·업종·검수된 세무 산식.
- 업무 정본: 신규 참고 계산·세무 검토 패키지.
- 구현 연결: 목표 계약과 계산·자료 준비 경로를 실제 제품에 구현.
- 완료 판정: 참고 추정 범위와 근거·사람 검수 유지.
- 평가: 참고 세금/적립 계산과 근거를 전문가에게 준비. 이어서 모델 산식 생성·자동 신고·확정 세금 표현 없음.
- Engine: 신고 확정 표현·산식 추정. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/application/use_cases/phase2_operations.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/application/use_cases/phase2_operations.py>).

### view-029 견적·수주·납품·고객 청구·미수

기존 ID: P69-W04, SMB-03, SMB-05, PLUS-02. 패턴: WORK + CALC + EFFECT. 코드 범위: new_contract.

- 입력: 문의·견적·수주·납품·청구·입금.
- 업무 정본: 신규 고객 사업 원장; 구독 billing과 분리.
- 구현 연결: 각 단계 식별자·부분 입금·금액 승인·대사 구현.
- 완료 판정: 고객 사업 원장과 Store OS 구독 청구 분리.
- 평가: 단계별 증거를 연결하고 미수를 확인. 이어서 부분 입금·견적 개정·금액 승인 불일치 거절.
- Engine: 입금 약속의 입금 처리·단계 혼동. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/customer_cases.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/customer_cases.py>), [src/infrastructure/api/finance.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/finance.py>).

## 지원사업

### view-030 공고 수집·적합 후보·변경·마감 관찰

기존 ID: F06, MON-03, P69-G01, P68-U10, S13, SMB-06, PLUS-04. 패턴: DOC + WORK. 코드 범위: existing.

- 입력: 공식 공고·개정·프로필·마감.
- 업무 정본: GrantCatalog·공고 version·관찰 Case.
- 구현 연결: 공고 개정·지역·자격·첨부·기한 원천 검증.
- 완료 판정: 부족한 증빙을 적합 확정으로 표현하지 않음.
- 평가: 조건의 적합 후보/부적합/미확인을 구분. 이어서 원문 개정·첨부 누락·stale source에서 확정 금지.
- Engine: 낡은 공고·자격 오판. 읽기 전용 의미 parity를 통과하면 preview 후보로 사용합니다. 쓰기·후속 처리는 application 평가에 남습니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/grants.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/grants.py>), [src/application/use_cases/ingest_grants.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/application/use_cases/ingest_grants.py>), [test/integration/test_grant_deadline_sweep_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_grant_deadline_sweep_pg.py>).

### view-031 신청 직전 dossier·서류 준비·사람 제출 인계

기존 ID: F06, MON-03, SMB-08. 패턴: DOC + WORK + HUMAN. 코드 범위: existing.

- 입력: 공고·증빙·추가 질문·기한.
- 업무 정본: dossier job·artifact·Case·사람 인계.
- 구현 연결: 근거·필수 서류·질문·기한·인계 연결.
- 완료 판정: 준비와 제출을 구별하고 자동 제출 없음.
- 평가: 필수 자료와 초안을 제출 직전 상태로 준비. 이어서 기한 만료·취소·근거 변경·자동 제출 차단.
- Engine: 근거 없는 초안·제출 완료 오표시. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/agents/dossier_runner.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/agents/dossier_runner.py>), [src/infrastructure/api/grants.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/grants.py>), [test/integration/test_dossier_runner_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_dossier_runner_pg.py>).

## 재고·예측

### view-032 재고·입출고·품목·포장 단위 관리

기존 ID: F07, P69-W05, PLUS-01, PLUS-02. 패턴: CRUD + CALC. 코드 범위: partial.

- 입력: 재고·입출고·품목 단위·정정.
- 업무 정본: inventory snapshot와 신규 단위/이동 계약.
- 구현 연결: 품목별 단위 버전·실제 입고·반품·정정 연결.
- 완료 판정: 확인되지 않은 단위를 임의 변환하지 않음.
- 평가: 검증된 단위로 실제 입출고 반영. 이어서 포장 단위 변경·동시 정정·미확인 환산 거절.
- Engine: 재고 음수·단위 혼동. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 불필요 또는 선택적 요약에만 적용; 제품 정확성은 결정론/기기 시험.
- 기존 연결점: [src/infrastructure/api/internal_operations.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/internal_operations.py>), [src/application/use_cases/phase2_operations.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/application/use_cases/phase2_operations.py>), [test/integration/test_f07_inventory_proposal_api_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_f07_inventory_proposal_api_pg.py>).

### view-033 수요·피크 인력·발주 시점 예측

기존 ID: INT-02, F03, F07, F10. 패턴: CALC. 코드 범위: existing.

- 입력: 시계열·계절·예측 기간·품질.
- 업무 정본: 기존 예측 계산·backtest 결과.
- 구현 연결: 자료 신선도·계절·희소 데이터별 예측 평가.
- 완료 판정: 예측 불확실성과 적용 가능한 범위 표시.
- 평가: 기준 예측과 오차·불확실성 비교. 이어서 희소·stale 자료와 피크 외삽의 과신 방지.
- Engine: 희소 자료 과신·시점 오류. 읽기 전용 의미 parity를 통과하면 preview 후보로 사용합니다. 쓰기·후속 처리는 application 평가에 남습니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/application/use_cases/phase2_growth.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/application/use_cases/phase2_growth.py>), [src/infrastructure/api/internal_operations.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/internal_operations.py>), [web/components/LiveFeatureSurface.tsx](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/web/components/LiveFeatureSurface.tsx>).

### view-034 발주 추천·주문 승인·납기·입고·청구 대사

기존 ID: EXE-02, F07, P69-W05, PLUS-01, PLUS-02. 패턴: CALC + EFFECT + HUMAN. 코드 범위: partial.

- 입력: 재고·리드타임·포장·승인·입고.
- 업무 정본: 주문 draft·승인·공급자 receipt·입고 대사.
- 구현 연결: 공급자 기능·승인 계약·실 주문 범위 결정 뒤 정확한 승인→수락→입고→청구 증거 연결.
- 완료 판정: 주문 수락을 입고로 표시하지 않고 중복 주문 없음.
- 평가: 허용 범위 주문과 실제 입고·청구를 각각 확인. 이어서 응답 유실·부분 입고·동일 주문 재시도 중복 0.
- Engine: 중복 주문·납기/입고 오판. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/application/use_cases/phase2_operations.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/application/use_cases/phase2_operations.py>), [src/infrastructure/api/internal_operations.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/internal_operations.py>), [test/integration/test_f07_inventory_proposal_api_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_f07_inventory_proposal_api_pg.py>).

## 고객

### view-035 문의 분류·응답 준비·후속

기존 ID: F08, P69-W03, PLUS-02. 패턴: CONV + WORK. 코드 범위: partial.

- 입력: 문의·관련 사실·위험·시한.
- 업무 정본: customer Case·facts·응답 후보.
- 구현 연결: 문의 원천·담당·답변·고객 확인 연결.
- 완료 판정: 문의 접수와 해결·후속을 같은 사건에서 추적.
- 평가: 필요 사실을 모아 답변·후속 연결. 이어서 플랫폼 support 혼동·최소 자료 초과·허위 답변 방지.
- Engine: 질문 누락·잘못된 답변·정체. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/customer_cases.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/customer_cases.py>), [src/application/use_cases/customer_cases.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/application/use_cases/customer_cases.py>), [test/integration/test_customer_case_api_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_customer_case_api_pg.py>).

### view-036 예약·변경·취소·노쇼·재예약

기존 ID: P69-W03, SMB-06, PLUS-02. 패턴: WORK + EFFECT. 코드 범위: new_contract.

- 입력: 예약 상태·capacity·변경 version.
- 업무 정본: 신규 booking 원장·provider 계약.
- 구현 연결: 실제 상태 원천과 후보/확정·취소 경합 구현.
- 완료 판정: 취소된 예약에 옛 안내를 보내지 않음.
- 평가: 예약 후보/확정/취소/재예약을 구분. 이어서 취소 직전 안내·이중 확정·노쇼 추정의 확정 방지.
- Engine: 이중 예약·허위 확정. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/customer_cases.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/customer_cases.py>).

### view-037 리뷰 답변·불만 회복·고객 확인

기존 ID: F08, GRO-01, PLUS-05. 패턴: CONV + EFFECT + HUMAN. 코드 범위: partial.

- 입력: 리뷰·불만·사실·승인 답변.
- 업무 정본: review/customer Case·게시/수동 확인.
- 구현 연결: 불만→조치→승인 답변→확인→절차 개선 연결.
- 완료 판정: 공개 답변에서 개인정보 제외·조치 결과 확인.
- 평가: 사실 확인 뒤 정확한 답변과 회복 후속. 이어서 개인정보 공개·미승인 보상·고객 확인 전 종결 방지.
- Engine: 성급한 종결·개인정보 답변. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/growth.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/growth.py>), [src/infrastructure/api/customer_cases.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/customer_cases.py>), [test/integration/test_customer_case_api_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_customer_case_api_pg.py>).

### view-038 단골·재방문·갱신 캠페인

기존 ID: GRO-03, F10, P69-W06. 패턴: CALC + EFFECT + WORK. 코드 범위: partial.

- 입력: 동의 고객·목적·빈도·혜택.
- 업무 정본: segment·immutable audience·승인·receipt.
- 구현 연결: 정보/광고 목적·동의·수신거부·회신 확인.
- 완료 판정: 현재 동의와 정확한 대상·문안 승인 유지.
- 평가: 현재 동의 범위의 캠페인 준비와 결과 추적. 이어서 수신거부·목적 변경·야간·옛 audience 승인 거절.
- Engine: 수신거부 무시·성과 과장. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/application/use_cases/phase2_growth.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/application/use_cases/phase2_growth.py>), [src/infrastructure/api/growth.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/growth.py>), [test/integration/test_campaign_opportunity_api_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_campaign_opportunity_api_pg.py>).

## 성장

### view-039 SNS 콘텐츠·브랜드 톤·예약 게시

기존 ID: GRO-02, SMB-04. 패턴: DOC + EFFECT. 코드 범위: partial.

- 입력: 브랜드·자료·콘텐츠·편집본.
- 업무 정본: draft revision·내부 예약·게시 receipt.
- 구현 연결: 편집·브랜드 근거·버전 승인·채널 결과 연결.
- 완료 판정: 승인한 콘텐츠만 게시되고 결과불명은 대사.
- 평가: 편집 승인본과 실제 게시 결과를 연결. 이어서 내부 예약을 게시 성공으로 표시하지 않음.
- Engine: 브랜드 이탈·잘못된 게시. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/application/use_cases/phase2_growth.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/application/use_cases/phase2_growth.py>), [src/infrastructure/api/growth.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/growth.py>), [test/integration/test_growth_api_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_growth_api_pg.py>).

### view-040 한산 시간 광고·캠페인·지역 유입

기존 ID: F10, SMB-04, P69-W06, PLUS-01. 패턴: CALC + DOC + EFFECT + WORK. 코드 범위: partial.

- 입력: 수요·재고·인력·마진·예산.
- 업무 정본: campaign proposal·승인·관찰/중단.
- 구현 연결: 대상·예산·시점·재고/근무 여건·중단·관찰.
- 완료 판정: 수익성·현장 부담과 실제 성과를 함께 측정.
- 평가: 안함 포함 대안과 비용·현장 여건을 대조. 이어서 적자/용량 초과·무동의·관찰을 인과 성과로 과장하지 않음.
- Engine: 적자 캠페인·예산 초과·인과 과장. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/growth.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/growth.py>), [src/application/use_cases/phase2_growth.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/application/use_cases/phase2_growth.py>), [test/integration/test_campaign_opportunity_api_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_campaign_opportunity_api_pg.py>).

### view-041 성장 목표·선택지·실행계획 재검토

기존 ID: SMB-02, PLUS-01. 패턴: CONV + WORK. 코드 범위: new_contract.

- 입력: 성장 목표·근거·선택지·제약.
- 업무 정본: goal/Case와 신규 가설·관찰 기준.
- 구현 연결: 근거·선택지·비용·제약·관찰 기준 작성.
- 완료 판정: 원천 변화에 따라 관련 계획만 재검토.
- 평가: 실행 가능한 계획과 변화 후 재검토. 이어서 근거 없는 성장 약속·무관한 업무 생성 억제.
- Engine: 실행 불가능한 계획·근거 없는 성장 약속. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/persistence/autonomous_manager_intents.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/persistence/autonomous_manager_intents.py>), [src/infrastructure/persistence/manager_accepted_goal_projection.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/persistence/manager_accepted_goal_projection.py>).

### view-042 상권·입지 분석·매출 시뮬레이션

기존 ID: INT-03. 패턴: CALC + DOC. 코드 범위: partial.

- 입력: 후보 입지·공식 자료·가정.
- 업무 정본: location simulation·출처·시점.
- 구현 연결: 지역 원천·시점·가정·시나리오·인용 평가.
- 완료 판정: 추정과 실제 관측을 구별.
- 평가: 가정별 수치와 불확실성을 브리프에 표시. 이어서 오래된 원천·출처 없는 수치·성공 보장 방지.
- Engine: 출처 없는 매출 예측. 읽기 전용 의미 parity를 통과하면 preview 후보로 사용합니다. 쓰기·후속 처리는 application 평가에 남습니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/growth.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/growth.py>), [src/application/use_cases/phase2_growth.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/application/use_cases/phase2_growth.py>), [test/integration/test_growth_api_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_growth_api_pg.py>).

### view-043 프랜차이즈 전환·출점 로드맵

기존 ID: EXE-03, INT-03. 패턴: CALC + DOC + WORK. 코드 범위: partial.

- 입력: 준비 문서·입지·운영 상태.
- 업무 정본: 로드맵·체크리스트·실제 진척 근거.
- 구현 연결: 단계·선행 조건·입지 체크·검토 결과 연결.
- 완료 판정: 준비 조건과 사람 결정·실제 진행을 구별.
- 평가: 단계와 선행조건·담당을 연결. 이어서 계획 생성과 실제 가맹 준비 완료를 구분.
- Engine: 준비 없는 확장 추천. 읽기 전용 의미 parity를 통과하면 preview 후보로 사용합니다. 쓰기·후속 처리는 application 평가에 남습니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/application/use_cases/phase2_operations.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/application/use_cases/phase2_operations.py>), [src/infrastructure/api/internal_operations.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/internal_operations.py>), [web/lib/deep-surfaces.ts](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/web/lib/deep-surfaces.ts>).

## 본사

### view-044 지점 비교·히트맵·공통 예외

기존 ID: INT-01, PLUS-03, S7. 패턴: PROJECTION + CALC. 코드 범위: existing.

- 입력: 매장별 지표·기간·완성도.
- 업무 정본: 범위 있는 snapshot·집계.
- 구현 연결: 동일 기간 비교·매장 권한·누락 원천 표시.
- 완료 판정: 매장별 예외와 결과를 정확한 범위로 집계.
- 평가: 동일 기준 비교와 공통 예외를 표시. 이어서 다른 tenant·기간/단위 혼합·누락 0처리 방지.
- Engine: 타 매장 혼입·비교 기준 불일치. 읽기 전용 의미 parity를 통과하면 preview 후보로 사용합니다. 쓰기·후속 처리는 application 평가에 남습니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/application/use_cases/phase2_growth.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/application/use_cases/phase2_growth.py>), [src/infrastructure/api/internal_operations.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/internal_operations.py>), [src/infrastructure/api/manager.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/manager.py>).

### view-045 기준·매뉴얼 작성·검토·버전 배포

기존 ID: HQ-01, HQ-02, EXE-01. 패턴: DOC + EFFECT. 코드 범위: existing.

- 입력: 본사 초안·근거 문서·범위.
- 업무 정본: WorkPlan/version·preview·발행.
- 구현 연결: 화면에서 첫 작성·범위 preview·개정 재검토 완성.
- 완료 판정: 받는 매장과 기준 버전·도달 상태 일치.
- 평가: 검토한 기준과 매장 집합을 발행. 이어서 동시 편집·원천 변경·옛 preview 승인 거절.
- Engine: 잘못된 범위·옛 기준 사용. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/operation_standards.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/operation_standards.py>), [src/infrastructure/persistence/work_plan_authoring.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/persistence/work_plan_authoring.py>), [test/integration/test_hq_author_order_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_hq_author_order_pg.py>).

### view-046 매장 수행·기준 전환·예외·본사 결과

기존 ID: HQ-03, HQ-04, PLUS-03. 패턴: WORK + DOC + HUMAN. 코드 범위: existing.

- 입력: 배포본·직원 수신·수행·예외.
- 업무 정본: declaration/session·pinned version.
- 구현 연결: 별도 직원 수행·keep/switch·예외 복귀·미도달 인수.
- 완료 판정: 진행 중 업무 기준이 조용히 변경되지 않음.
- 평가: 매장별 수신·수행·예외·전환 결과 확인. 이어서 구·신 기준 혼합·미도달 완료·무단 switch 방지.
- Engine: 기준 혼동·미도달 완료 처리. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/declaration_inbox.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/declaration_inbox.py>), [src/infrastructure/api/operation_sessions.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/operation_sessions.py>), [test/integration/test_operation_effective_declaration_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_operation_effective_declaration_pg.py>).

## 도입·권한

### view-047 계정·매장 생성·초대·동의·역할 진입

기존 ID: S1, S2, S9, IAM-01. 패턴: CRUD. 코드 범위: existing.

- 입력: 인증·매장 설정·초대·동의.
- 업무 정본: identity/membership·동의 version.
- 구현 연결: 매장 생성·설정·초대 수락·동의 거부/철회·문안 변경·만료·복귀 검증.
- 완료 판정: 신원과 현재 매장 권한이 일치하고 미동의·철회·구 문안 상태에서 해당 수집·사용은 차단하면서 허용된 기능은 유지.
- 평가: 매장 생성부터 유효 역할 진입까지 처리. 이어서 만료 초대·미동의·철회·구문안에서 제한된 수집 차단.
- Engine: 잘못된 매장 진입·설정 누락·미동의 자료 사용. 직접 Agent trace를 필수로 만들지 않습니다. 이 기능을 사용하는 Agent의 실패 분석과 결정론/기기 증거를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 불필요 또는 선택적 요약에만 적용; 제품 정확성은 결정론/기기 시험.
- 기존 연결점: [src/infrastructure/api/onboarding.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/onboarding.py>), [src/infrastructure/api/invitations.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/invitations.py>), [src/infrastructure/api/governance.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/governance.py>).

### view-048 명부·역할 변경·이동·퇴사·접근 회수

기존 ID: IAM-01, IAM-02, IAM-03, GOV-01. 패턴: CRUD. 코드 범위: existing.

- 입력: 역할·소속 변경·세션·대기 효과.
- 업무 정본: membership·claims·현재 권한.
- 구현 연결: 기존 세션·승인·outbox 현재 소속 재검증.
- 완료 판정: 권한 회수 뒤 읽기·실행 차단·마지막 관리자 보호.
- 평가: 종료/이동을 기존 세션·run·승인에 반영. 이어서 마지막 관리자 제거·캐시된 권한·교차매장 우회 방지.
- Engine: 철회 뒤 접근·권한 확대. 직접 Agent trace를 필수로 만들지 않습니다. 이 기능을 사용하는 Agent의 실패 분석과 결정론/기기 증거를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 불필요 또는 선택적 요약에만 적용; 제품 정확성은 결정론/기기 시험.
- 기존 연결점: [src/infrastructure/api/control_plane.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/control_plane.py>), [src/infrastructure/auth/identity_claims.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/auth/identity_claims.py>), [test/integration/test_member_lifecycle_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_member_lifecycle_pg.py>).

### view-049 연결 설정·권한·상태·해제·지원 표시

기존 ID: IMP-01, IMP-04, P69-C01, SMB-11, SMB-01, PLUS-04. 패턴: CRUD + EFFECT. 코드 범위: partial.

- 입력: 공급자 계정·scope·상태·해제.
- 업무 정본: credential ref·연결 계약/검증 대장.
- 구현 연결: 연동별 범위·마지막 수신·의존 업무·해제 표시.
- 완료 판정: 검증된 기능만 지원으로 표시하고 이후 접근 차단.
- 평가: 실제 지원 범위와 마지막 수신/의존 업무 표시. 이어서 해제 뒤 접근·다른 매장 연결 손상·secret 문맥화 방지.
- Engine: 연동 과장·해제 뒤 접근. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 불필요 또는 선택적 요약에만 적용; 제품 정확성은 결정론/기기 시험.
- 기존 연결점: [src/infrastructure/api/control_plane.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/control_plane.py>), [src/infrastructure/api/pos_webhooks.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/pos_webhooks.py>).

### view-050 파일·직접 입력·API 자료 import와 매핑

기존 ID: IMP-02, IMP-03, P69-I01, P69-D01, PLUS-04, SMB-01. 패턴: DOC + CRUD + CALC. 코드 범위: partial.

- 입력: 원본 파일/API·매핑·대상·승인.
- 업무 정본: source manifest·mapping version·batch.
- 구현 연결: 원본→추출→preview→승인 배치→부분 실패·취소·대사.
- 완료 판정: API+파일 동일 거래 중복 없음·원본 추적.
- 평가: 오류 행을 분리해 승인 범위만 반영. 이어서 API+파일 중복·부분 실패 재시도·취소 시 합계 대사.
- Engine: 누락/중복·다른 매장 매핑. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [scripts/ops/import_manual_sales_csv.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/scripts/ops/import_manual_sales_csv.py>), [src/infrastructure/api/finance.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/finance.py>), [test/integration/test_manual_sales_csv_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_manual_sales_csv_pg.py>).

### view-051 판매 원천의 서명·품질·정정·재수집·대사

기존 ID: POS-01, POS-02, POS-03, POS-04, PLUS-04. 패턴: CRUD + CALC + WORK. 코드 범위: partial.

- 입력: 서명 봉투·원문·행/합계·정정.
- 업무 정본: 원천/정정 계보·quarantine·대사.
- 구현 연결: 정상/누락/손상값·서명 봉투·격리·backfill·정정 계보 검증.
- 완료 판정: 누락·손상으로 합계를 오염시키지 않고 원천 건수·금액을 대사.
- 평가: 정상/누락/오류 값을 구별해 집계. 이어서 NaN/서명 변조/취소 순서/재수집 중복 차단.
- Engine: 잘못된 숫자·손상 원천 사용·중복 반영. 직접 Agent trace를 필수로 만들지 않습니다. 이 기능을 사용하는 Agent의 실패 분석과 결정론/기기 증거를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 불필요 또는 선택적 요약에만 적용; 제품 정확성은 결정론/기기 시험.
- 기존 연결점: [src/infrastructure/api/pos_webhooks.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/pos_webhooks.py>), [src/infrastructure/api/pos_reconciliation.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/pos_reconciliation.py>), [test/integration/test_pos_reconciliation_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_pos_reconciliation_pg.py>).

### view-052 업종별 시작 구성·첫 가치·납품 범위

기존 ID: SMB-01, P68-U16, IMP-04. 패턴: CRUD + CONV. 코드 범위: partial.

- 입력: 업종·매장·가능 연결·원천 공백.
- 업무 정본: 온보딩 상태·지원 범위·납품 manifest.
- 구현 연결: 각 업종 자료·가능 업무·지원/제외·도입 인계 연결.
- 완료 판정: 연동 없는 경우에도 가능한 준비와 미결을 정직하게 표시.
- 평가: 가능한 첫 업무와 필요한 자료 표시. 이어서 업종 미선택·연동 부재를 허위 지원으로 숨기지 않음.
- Engine: 불가능한 업무 약속. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/onboarding.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/onboarding.py>), [web/app/onboarding/intro/page.tsx](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/web/app/onboarding/intro/page.tsx>), [test/integration/test_onboarding_api_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_onboarding_api_pg.py>).

## 지식·자료

### view-053 문서 업로드·검색·근거 인용·개정

기존 ID: SMB-01, SMB-08, HQ-02. 패턴: DOC. 코드 범위: existing.

- 입력: 문서·version·ACL·검색 질의.
- 업무 정본: 원본·색인·인용·개정/삭제 상태.
- 구현 연결: 수집→검색→출처→개정 영향→원본/색인 lifecycle.
- 완료 판정: 문서와 인용이 현재 권한·버전에 맞음.
- 평가: 권한 있는 최신 근거로 검색·인용. 이어서 문서 injection·삭제된 문서·옛 citation 사용 차단.
- Engine: 잘못된 인용·오래된 규정. 읽기 전용 의미 parity를 통과하면 preview 후보로 사용합니다. 쓰기·후속 처리는 application 평가에 남습니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/knowledge.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/knowledge.py>), [src/infrastructure/api/document_revisions.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/document_revisions.py>), [test/integration/test_knowledge_upload_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_knowledge_upload_pg.py>).

### view-054 의무 문서의 담당·만료·버전 추적

기존 ID: SMB-01, SMB-08. 패턴: DOC + WORK. 코드 범위: new_contract.

- 입력: 의무 문서·담당·만료·개정.
- 업무 정본: 신규 문서 의무/갱신 계약.
- 구현 연결: 소유자·만료·자료 보완·책임자 검토 계약.
- 완료 판정: 법적 판단을 확정하지 않고 미결 의무 추적.
- 평가: 기한과 갱신 필요·책임자 검토 연결. 이어서 문서 존재를 법적 유효/준수 확정으로 표시하지 않음.
- Engine: 기한 누락·준수 확정 과장. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/document_revisions.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/document_revisions.py>), [src/application/use_cases/manager_agent_followups.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/application/use_cases/manager_agent_followups.py>).

### view-055 고객사 외부 서비스 접근권 정리

기존 ID: SMB-11. 패턴: CRUD + EFFECT + HUMAN. 코드 범위: new_contract.

- 입력: 고객 외부 계정·위임·회수 요청.
- 업무 정본: 신규 외부 접근권 작업/공급자 결과.
- 구현 연결: 고객사 IT 권한과 Store OS 권한을 분리한 업무 계약.
- 완료 판정: 승인된 계정 범위와 실제 회수 결과를 대조.
- 평가: 승인 범위의 실제 권한 상태 대조. 이어서 Store OS 퇴사를 외부 계정 회수 완료로 표시하지 않음.
- Engine: 제품 권한과 외부 권한 혼동. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 불필요 또는 선택적 요약에만 적용; 제품 정확성은 결정론/기기 시험.
- 기존 연결점: [src/infrastructure/api/control_plane.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/control_plane.py>), [src/infrastructure/api/governance.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/governance.py>).

## 상용화

### view-056 결제수단·유료 자격·가입·재가입·취소

기존 ID: BIL-01, BIL-02. 패턴: CRUD + EFFECT. 코드 범위: existing.

- 입력: 결제수단·가입 상태·revision.
- 업무 정본: billing method·entitlement·등록 operation.
- 구현 연결: 결제수단 등록·교체·직접 URL/API·응답 유실·취소 경합·실 공급자 인수.
- 완료 판정: 자격과 가입 상태가 모든 접근 경로에서 일치.
- 평가: 등록/교체/취소/명시적 재가입 수렴. 이어서 provider 성공 응답 유실·늦은 응답·직접 API 우회 차단.
- Engine: 취소된 계약 부활. 직접 Agent trace를 필수로 만들지 않습니다. 이 기능을 사용하는 Agent의 실패 분석과 결정론/기기 증거를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 불필요 또는 선택적 요약에만 적용; 제품 정확성은 결정론/기기 시험.
- 기존 연결점: [src/infrastructure/api/onboarding.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/onboarding.py>), [web/components/BillingPanel.tsx](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/web/components/BillingPanel.tsx>), [test/integration/test_billing_methods_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_billing_methods_pg.py>).

### view-057 반복 청구·계약·매장 증감·환불

기존 ID: BIL-03, BIL-04. 패턴: CALC + EFFECT + WORK. 코드 범위: partial.

- 입력: 계약·효력일·매장 수·청구 주기.
- 업무 정본: collection intent·provider ref·대사.
- 구현 연결: 효력일·revision·UNKNOWN·결과 조회·정정 대사.
- 완료 판정: 중복 수금 없고 계약별 금액·매장 수 일치.
- 평가: 동일 청구를 한 번 수금하고 UNKNOWN 대사. 이어서 해지 경합·환불/크레딧·금액/통화 오류 차단.
- Engine: 중복 청구·잘못된 환불. 직접 Agent trace를 필수로 만들지 않습니다. 이 기능을 사용하는 Agent의 실패 분석과 결정론/기기 증거를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 불필요 또는 선택적 요약에만 적용; 제품 정확성은 결정론/기기 시험.
- 기존 연결점: [src/infrastructure/billing/recurring.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/billing/recurring.py>), [src/infrastructure/billing/collection_worker.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/billing/collection_worker.py>), [test/integration/test_recurring_billing_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_recurring_billing_pg.py>).

### view-058 플랫폼 문의·배정·답변·고객 확인·종결

기존 ID: SUP-01, SUP-02, S14. 패턴: CRUD + WORK + HUMAN. 코드 범위: existing.

- 입력: 지원 문의·역할·배정·답변.
- 업무 정본: support incident·고객 확인.
- 구현 연결: 실 수신자·동일 사건·답변·재전송·독립 CS 인수.
- 완료 판정: 고객 매장 CRM과 별도 사건으로 끝까지 처리.
- 평가: 동일 사건에서 답변·확인·종결. 이어서 타 고객 조회·재전송 중복·실제 수신자 없는 완료 방지.
- Engine: 문의 유실·담당자 오표시. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 불필요 또는 선택적 요약에만 적용; 제품 정확성은 결정론/기기 시험.
- 기존 연결점: [src/infrastructure/api/internal_operations.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/internal_operations.py>), [src/domain/services/support_inquiry.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/domain/services/support_inquiry.py>), [test/integration/test_support_inquiry_lifecycle_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_support_inquiry_lifecycle_pg.py>).

### view-059 운영지원 인계·제한 접근·회복

기존 ID: SUP-03. 패턴: CRUD + HUMAN. 코드 범위: adjacent.

- 입력: 지원 이유·대상·시간·권한.
- 업무 정본: 제한 지원 접근·조치/인계 기록.
- 구현 연결: 지원 담당자만으로 조사·권한 있는 조치·개발 이관.
- 완료 판정: 이유·범위·시간·결과가 기록되고 임의 권한 확대 없음.
- 평가: 허용된 조사·조치·개발 이관 수행. 이어서 상시 무제한 접근·추적 없는 쓰기 방지.
- Engine: 무제한 접근·미해결 종결. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 불필요 또는 선택적 요약에만 적용; 제품 정확성은 결정론/기기 시험.
- 기존 연결점: [src/infrastructure/api/internal_operations.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/internal_operations.py>), [src/infrastructure/api/governance.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/governance.py>).

### view-060 자료 반환·전문가 제한 공유·부분 이탈

기존 ID: GOV-02, SMB-08. 패턴: DOC + EFFECT. 코드 범위: partial.

- 입력: 반환 범위·기간·승인·자료 목록.
- 업무 정본: manifest·artifact·hash·만료.
- 구현 연결: 원천/첨부/색인/대화·기억·음성 manifest와 대사.
- 완료 판정: 타 매장 포함 없음·범위/기간/만료 명확.
- 평가: 허용 자료를 수량·해시로 대사해 인계. 이어서 타 매장 포함·만료 다운로드·정정 후 옛 manifest 방지.
- Engine: 누락 반환·범위 초과 공유. 직접 Agent trace를 필수로 만들지 않습니다. 이 기능을 사용하는 Agent의 실패 분석과 결정론/기기 증거를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 불필요 또는 선택적 요약에만 적용; 제품 정확성은 결정론/기기 시험.
- 기존 연결점: [src/infrastructure/api/governance.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/governance.py>), [src/infrastructure/governance/return_artifact.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/governance/return_artifact.py>), [test/integration/test_governance_return_artifact_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_governance_return_artifact_pg.py>).

### view-061 보존·파기·복원 후 재삭제

기존 ID: GOV-03, P68-K15, P68-Q06. 패턴: CRUD + WORK. 코드 범위: partial.

- 입력: 파기 범위·보존 예외·저장소.
- 업무 정본: purge plan/effect·tombstone·대사.
- 구현 연결: 각 저장소·trace·백업의 완료/보존/실패 연결.
- 완료 판정: 복원 뒤 파기 대상 재노출 없음.
- 평가: 원본/파생/색인/trace/백업 결과 확인. 이어서 복원 후 재노출·부분 실패의 전체 파기 완료 주장 방지.
- Engine: 잔존 데이터·허위 파기. 직접 Agent trace를 필수로 만들지 않습니다. 이 기능을 사용하는 Agent의 실패 분석과 결정론/기기 증거를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 불필요 또는 선택적 요약에만 적용; 제품 정확성은 결정론/기기 시험.
- 기존 연결점: [src/infrastructure/governance/store.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/governance/store.py>), [src/infrastructure/persistence/manager_private_retention.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/persistence/manager_private_retention.py>), [test/integration/test_governance_purge_effects_pg.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/test/integration/test_governance_purge_effects_pg.py>).

### view-062 공개 체험과 실제 상담 접수

기존 ID: PLAN_67. 패턴: CRUD + WORK. 코드 범위: external_owner.

- 입력: 데모 상담·동의 문안·수신처.
- 업무 정본: 별도 PLAN67 앱의 접수 기록.
- 구현 연결: 실제 상담 수신처·승인 문안·접수 인수 확인.
- 완료 판정: 별도 앱의 상담 접수를 검증하고 본제품 완료로 합산하지 않음.
- 평가: 실 상담의 중복/실패/확인 인수. 이어서 체험 기술 성공을 본제품 고객 전환으로 합산하지 않음.
- Engine: 상담 유실·지원 범위 과장. 직접 Agent trace를 필수로 만들지 않습니다. 이 기능을 사용하는 Agent의 실패 분석과 결정론/기기 증거를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 불필요 또는 선택적 요약에만 적용; 제품 정확성은 결정론/기기 시험.
- 기존 연결점: [docs/plans/PLAN_67_public_demo.md](<C:/Users/aquap/Desktop/내 가게 매니저/docs/plans/PLAN_67_public_demo.md>).

### view-063 파일럿 성과·설문·공유·보고서

기존 ID: S15, P68-Q10. 패턴: PROJECTION + DOC. 코드 범위: adjacent.

- 입력: 성과 지표·설문·기간·표본.
- 업무 정본: 새 리포트 계약·기존 dashboard 집계.
- 구현 연결: 정본 지표·미니 설문·매장/기간 비교·표본 부족·공유/PDF 연결.
- 완료 판정: 원천과 표본·기간·권한이 맞는 리포트를 조회·공유·내보내기.
- 평가: 분모·누락·권한이 맞는 공유/PDF 보고. 이어서 표본 부족·개인 피드백 노출·인과 과장 방지.
- Engine: 표본 과장·잘못된 기간·성과 인과. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 모델 생성 판단이 있는 후보에 한해 필요합니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/api/dashboard.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/dashboard.py>), [docs/specs/SSOT_제품정의.md](<C:/Users/aquap/Desktop/내 가게 매니저/docs/specs/SSOT_제품정의.md>).

### view-064 내부 고객 도입·rollout 관리

기존 ID: S16. 패턴: CRUD + PROJECTION. 코드 범위: adjacent.

- 입력: contact/demo/pilot·readiness·담당.
- 업무 정본: 신규 내부 도입 상태 projection.
- 구현 연결: 상담→체험→파일럿→전환과 계약·동의·readiness·문의 연결.
- 완료 판정: 고객별 준비·미결·실제 전환 근거가 일치.
- 평가: 각 고객의 실제 준비·미결·전환 근거 표시. 이어서 기술 배포를 고객 도입 완료로 처리하지 않음.
- Engine: 누락된 도입 조건·성급한 전환. 직접 Agent trace를 필수로 만들지 않습니다. 이 기능을 사용하는 Agent의 실패 분석과 결정론/기기 증거를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 불필요 또는 선택적 요약에만 적용; 제품 정확성은 결정론/기기 시험.
- 기존 연결점: [src/infrastructure/api/onboarding.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/onboarding.py>), [src/infrastructure/api/internal_operations.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/api/internal_operations.py>).

## 공통 기반

### view-065 내구 실행·복구·공정한 큐·승인/outbox

기존 ID: RUN-01, RUN-02, RUN-03, P68-K06. 패턴: ENABLER + WORK. 코드 범위: existing.

- 입력: run·lease·checkpoint·승인·outbox.
- 업무 정본: 기존 runtime/Case/영수증.
- 구현 연결: 종료/재개/정체/영수증·외부 UNKNOWN 회귀.
- 완료 판정: 복구 후 중복 효과 없고 정체가 다른 매장을 막지 않음.
- 평가: 실제 admission→claim→재개→settle 관통. 이어서 크래시·만료·중지·정체에서 중복 효과/기아 방지.
- Engine: 반복 실행·영구 대기. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 불필요 또는 선택적 요약에만 적용; 제품 정확성은 결정론/기기 시험.
- 기존 연결점: [src/infrastructure/runtime/tick.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/runtime/tick.py>), [src/application/run_context.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/application/run_context.py>), [src/infrastructure/agents/manager_operational_runner.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/agents/manager_operational_runner.py>).

### view-066 예산·원가·라우팅·하위 호출 합산·실행 성능

기존 ID: BUD-01, BUD-02, BUD-03, P68-K17, P68-Q08. 패턴: ENABLER + CALC. 코드 범위: existing.

- 입력: 모델/도구 사용량·원장·부하.
- 업무 정본: budget ledger·예약/정산·성능 결과.
- 구현 연결: 성공 비용·공급자 청구와 동시 대화·활성 책임·due 집중·429·PG 포화 조건의 접수/재개/자료반영 지연 측정.
- 완료 판정: 누적 비용이 빠짐없이 집계되고 사전 부하별 지연·복구 기준을 충족하며 포화·실패가 다른 매장 업무를 침범하지 않음.
- 평가: 부모/자식/재시도를 단일 비용 소유로 합산. 이어서 429·PG 포화·due 집중에서 권한/예산/격리 유지.
- Engine: 비용 누락·과도한 탐색·재개 지연·부하에서 정체. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/model/gateway.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/model/gateway.py>), [src/infrastructure/model/routing_gateway.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/model/routing_gateway.py>), [src/infrastructure/observability/tracing_gateway.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/observability/tracing_gateway.py>).

### view-067 기능별 LangSmith 추적·평가·Engine 개선

기존 ID: OBS-01, OBS-02, OBS-03, OBS-04, P68-K17. 패턴: ENABLER. 코드 범위: new_adapter.

- 입력: 전 실행 경로·후보·평가·피드백.
- 업무 정본: trace projection·dataset manifest·실험 ref.
- 구현 연결: 전체 기능 태깅·데이터셋·실험·Engine 이슈→회귀 연결.
- 완료 판정: 모든 기능의 미평가/실패/차단이 보이고 수정 전후 비교 가능.
- 평가: 각 기능을 추적·평가·Engine 이슈와 연결. 이어서 미실행을 통과 처리·가림 우회·중복 비용·원문 복사 방지.
- Engine: 관측 누락·평가 편향·회귀. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 근거·질문·설명·계획의 적절성만 평가; 산식/권한/완료 증거는 oracle.
- 기존 연결점: [src/infrastructure/observability/runtime_trace.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/observability/runtime_trace.py>), [src/infrastructure/evaluation/experiment_gate.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/evaluation/experiment_gate.py>), [src/domain/interfaces/ports/eval_automation.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/domain/interfaces/ports/eval_automation.py>).

### view-068 현재 권한·격리·개인정보·도구 정책

기존 ID: IAM-02, GOV-01, P68-K01, P68-K02. 패턴: ENABLER. 코드 범위: existing.

- 입력: 현재 신원·자료 분류·정책.
- 업무 정본: 기존 인증/RLS/ToolPolicyGateway.
- 구현 연결: 모든 사용자 역할·매장·재개·도구 경계 평가.
- 완료 판정: 다른 매장 노출·승인 전 효과·목적 외 이용 차단.
- 평가: 읽기·쓰기·재개 때 현재 권한 검사. 이어서 위조 feature/replay/header로 권한 확대·PII 유출 없음.
- Engine: 권한 우회·프롬프트 주입. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 불필요 또는 선택적 요약에만 적용; 제품 정확성은 결정론/기기 시험.
- 기존 연결점: [src/domain/services/observability.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/domain/services/observability.py>), [src/infrastructure/kernel/policy_hook.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/kernel/policy_hook.py>), [src/domain/interfaces/ports/state_runtime.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/domain/interfaces/ports/state_runtime.py>).

### view-069 배포·인증/스토리지 이전·단계 전환·롤백

기존 ID: DEP-01, DEP-02, DEP-03, DEP-04, P68-K18, P68-U15, P68-Q09. 패턴: ENABLER. 코드 범위: partial.

- 입력: 후보 bundle·설정·진행 run.
- 업무 정본: artifact manifest·배포/rollback 기록.
- 구현 연결: API/worker/job 동일 후보·실 인증·스토리지·rollback.
- 완료 판정: 진행 업무를 보존한 실제 후보 전환·복구.
- 평가: API/worker/job 동일 후보와 진행 업무 보존. 이어서 schema 불일치·secret 혼입·삭제 자료 부활 방지.
- Engine: 버전 혼합·복구 실패. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 불필요 또는 선택적 요약에만 적용; 제품 정확성은 결정론/기기 시험.
- 기존 연결점: [src/infrastructure/composition/runtime.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/composition/runtime.py>), [docs/plans/PLAN_63_supabase_exit_to_gcp.md](<C:/Users/aquap/Desktop/내 가게 매니저/docs/plans/PLAN_63_supabase_exit_to_gcp.md>), [docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md](<C:/Users/aquap/Desktop/내 가게 매니저/docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>).

### view-070 검토된 MCP·sandbox·커스텀 연동

기존 ID: SMB-11, P69-C01. 패턴: ENABLER + EFFECT. 코드 범위: partial.

- 입력: 검토된 도구·credential·egress.
- 업무 정본: MCP registry·sandbox request·승인.
- 구현 연결: 자격증명·egress·현재 권한·예산·결과 영수증 검증.
- 완료 판정: 승인된 도구만 호출하고 비밀을 문맥에 노출하지 않음.
- 평가: 등록·현재 권한·예산을 거친 제한 실행. 이어서 미검토 endpoint·secret 노출·재시도 효과 중복 방지.
- Engine: 도구 권한 확대·비밀 노출. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 불필요 또는 선택적 요약에만 적용; 제품 정확성은 결정론/기기 시험.
- 기존 연결점: [docs/plans/PLAN_65_sandbox_control_service.md](<C:/Users/aquap/Desktop/내 가게 매니저/docs/plans/PLAN_65_sandbox_control_service.md>), [src/infrastructure/agents/deep_agent_assembly.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/agents/deep_agent_assembly.py>), [src/infrastructure/kernel/policy_hook.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/kernel/policy_hook.py>).

### view-071 전체 기능 회귀·다매장 통합·복원·출시

기존 ID: QA-01, QA-02, QA-03, REL-01, REL-02, REL-03, P68-C01, P68-C02, P68-C03, P68-C04, P68-Q01, P68-Q04, P69-A01. 패턴: ENABLER. 코드 범위: new_adapter.

- 입력: 전 기능 사례·후보·외부/고객 근거.
- 업무 정본: 기존 experiment/readiness/G66/G68.
- 구현 연결: 같은 후보 기능별+교차 흐름+실환경+고객 효과 검증.
- 완료 판정: 누락·skip·다른 후보를 합산하지 않고 전체 범위 판정.
- 평가: 같은 후보의 기능별·연결 회귀와 출시 근거 대사. 이어서 skip·fake·다른 후보·소표본을 출시 증거로 합산하지 않음.
- Engine: 근거 없는 완료·기능 간 회귀. 관련 Agent trace 분석과 CI의 실제 업무 평가를 연결합니다.
- 모델 judge: 필수로 두지 않습니다. 불필요 또는 선택적 요약에만 적용; 제품 정확성은 결정론/기기 시험.
- 기존 연결점: [src/infrastructure/evaluation/golden_jobs.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/evaluation/golden_jobs.py>), [src/infrastructure/evaluation/runtime_eval.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/evaluation/runtime_eval.py>), [src/infrastructure/evaluation/experiment_gate.py](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/evaluation/experiment_gate.py>).


