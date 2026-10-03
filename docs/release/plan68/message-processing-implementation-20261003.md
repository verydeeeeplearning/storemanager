# PLAN68 메시지 처리 저장 구현 — 2026-10-03

이후의 최신 상태는 [현재 권한·사건 저장 후속](event-storage-implementation-20261003.md)과 실행 대장을 따른다. 아래 수치는 해당 단계의 검증 기록이다.

2026-10-03 09:03 UTC 기준. 전체 목표는 구현 계획·설계 전체이며, 기반 48개 작업·20개 요구와 SMB 12개·추가 가치 5개 및 기능 간 연결 인수를 포함한다. 이번 기록은 그중 메시지 처리 저장 기반의 실제 진행이다.

[실행 대장](implementation-status.json)이 최신 작업 상태를, [확장 인수 대장](expanded-acceptance-matrix.json)이 SMB/PLUS와 Seamless의 미검증 요구를 소유한다. [이전 체크포인트](implementation-checkpoint-20261003.md)의 기존 변경·증거·외부 보류를 유지한다.

## 구현한 경로

- [메시지 처리 저장소](../../../src/infrastructure/persistence/manager_message_processing.py): private owner의 현재 app-role 접근 검사, conversation→processing 잠금, 단일 claim, 만료 lease의 세대 증가, stale worker 결과 차단.
- 같은 transaction에 assistant result·대화 sequence/version·processing 완료를 저장한다. 결과의 역할·대화·본문 준비 참조·hash·보존 정책·시점을 검증한다. assistant 결과에 새 user processing을 만들지 않는다.
- 실패는 정제된 코드와 유한 시도로 저장한다. DB 왕복 중 짧은 retry 시각이 지나도 DB statement 시각을 기준으로 정상 적재하고 실제 저장된 available_at을 반환한다. 종료된 receipt는 재개하지 않는다.
- [migration 0140](../../../src/infrastructure/persistence/migrations/0140_manager_message_retirement.sql): DB가 실제 membership/store scope 또는 보존 만료를 확인한 경우에만 metadata receipt를 종료한다. 현재 인가가 남은 owner→HQ 변경을 임의 종료하지 않는다.
- metadata maintenance는 별도 NOLOGIN·NOBYPASSRLS 역할이며 개인 본문/table 읽기, app/PUBLIC 함수 실행, 로그인·암호·역할 회원권을 부여하지 않는다. membership→conversation→job 잠금을 사용한다.
- [composition](../../../src/infrastructure/composition/parts.py)의 `build_manager_message_processing_repository`와 공개 package export. maintenance는 `SET LOCAL ROLE`과 transaction context로 구성해 pooled connection에 역할을 남기지 않는다.

## 검증

| 검사 | 실제 결과 | 근거 |
|---|---|---|
| 최종 processing·private intake·API·RLS·composition·pool·architecture 묶음 | 70 passed, 0 skipped | [최종 XML](evidence/message-processing-final.xml) |
| domain·port·application·API 회귀 | 226 passed, 0 skipped | [회귀 XML](evidence/message-processing-contract-regression.xml) |
| 변경한 Python 파일 ruff/check·format | 통과 | 6개 영향 파일에 실행 |
| 전체 mypy | 650 source files 통과 | 최종 저장 구현과 composition 기준 |
| 포트 도달 센서 | 1 failed: 미연결 포트 3개 | [XML](evidence/message-processing-port-reachability.xml) |
| `pnpm run verify:full` | exit1, 기존 lint 182건에서 종료 | [전체 명령 로그](evidence/message-processing-full-gate.log) |

실 PG 시험은 전용 `127.0.0.1:55468/storeos_plan68_intake`와 app role을 사용했다. `STOREOS_REQUIRE_PG=1`, 세 test DSN을 같은 전용 DB에 지정하고 기존 conftest의 advisory lock으로 직렬 실행했다. 새 역할은 이 로컬 migration 시험에 생성됐으며 hosted DB 적용은 아니다.

API 시험은 실제 HTTP→서비스→PG 접수와 저장소의 controlled result commit 뒤 새 API에서 결과가 조회되는 것을 확인한다. **실 모델·의도/Case 소비자·자율 업무 완료의 증거는 아니다.** 새 Python 시험은 두 소비자 경합·재조립·만료 lease·잘못된 본문 결속·재시도 상한·권한 철회·보존 만료·maintenance 접근 거절·현재 scope 변경·역할 반환을 포함한다.

전체 verify는 문서 생성·tmp 스크립트의 기존 오류에서 멈춰 후속 full backend/web/build/security 단계까지 실행되지 않았다. 이번 변경으로 그 파일을 지우거나 게이트의 대상을 축소하지 않았다. reachability 센서의 나머지 Responsibility/Decision/Event 포트도 면제 등재로 가리지 않았다.

## 아직 연결하지 않은 것

- Responsibility/Decision/Event 실제 저장 어댑터와 mgr01 capability/graph/tool/artifact/sensor admission.
- 실제 모델 의도 분류·초기 계획·intent 검토·확정·command와 Case 연결.
- 메시지 queue를 소비하는 실제 worker·hard-exit/restart 복구와 production readiness.
- 대화 목록·새 manager UI 및 M2~M6의 실제 재개·승인·결과·선제 보고·개선·음성·운영 인수.
- SMB/PLUS 기능별 자료·connector·산출물·실 실행·성과 및 기능 간 전체 인수.

`MANAGER_MESSAGE_PROCESSING_ENABLED`의 기본은 off다. 이 adapter를 구성할 때 state app DSN과 별도 `MANAGER_MESSAGE_MAINTENANCE_DSN`이 필요하며, worker login에 대한 maintenance role 부여는 실제 배포의 명시적 작업이다. 저장 adapter 구성이 worker의 가동을 뜻하지 않는다. 기존 `processing_ready=None`과 실제 소비자 준비 전 intake gate를 유지한다.

## 다음 작업

먼저 나머지 세 저장 어댑터와 mgr01 실행 조립을 연결하고, 복구 가능한 메시지·의도 처리 소비자로 이어간다. 그 뒤 같은 목표의 텍스트 검토/확정→업무→앱 종료 후 재개→결과와 매니저 화면을 인수한다. 확장 요구는 별도 대장에 유지하며 후속 feature별 구현 작업을 구체화한다.

현재 작업 상태는 **완료 2 / 진행 6 / 검증 중 1 / 미착수 39**다. PLAN68 큰 작업의 완료·전체 요구·LOCAL/PILOT/EXPAND는 이번 국소 구현으로 올리지 않았다. 시험 session87941·63732·96123은 모두 terminal이며 이어받을 running test는 없다. 기존 PG container는 재사용한다. GCP·Kakao·LAB·시크릿 관련 보류와 다른 사용자 변경을 유지한다.
