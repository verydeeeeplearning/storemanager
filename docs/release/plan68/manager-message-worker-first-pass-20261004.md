# PLAN68 메시지 worker 첫 패스·복구 가능한 실행 전달 — 2026-10-04

worker가 개인 메시지의 현재 처리 소유권을 claim/renew하고, 원 입력 시각·해시·만료를 고정한 뒤 기존 run producer에 해석 실행을 요청하는 첫 패스를 구현했다. **이 패스는 해석 실행 참조를 요청할 뿐 모델을 직접 돌리거나 메시지를 DONE으로 바꾸지 않는다.** 실제 기본 worker/caller/admission과 계획·답변·혼합 항목 후속 연결은 남아 있다.

## 구현

- `ManagerMessageProcessingPort.renew`와 domain `renew_message_processing`은 정확한 owner/generation/live lease를 요구한다. 같은 attempt/generation을 유지하며 lease_until만 연장한다. 최대300초 제한을 유지하고 만료된 claim을 되살리지 않는다.
- processing adapter는 기존 conversation-before-message lock 순서와 현재 개인 접근 검사를 재사용한다. forward0152는 현재 processing lease가 살아 있고 lease_until 외 모든 필드가 동일한 갱신만 허용한다. 기존 claim/reclaim/complete/fail/retirement 규약은 그대로다.
- `ManagerMessageRunHandoffPort`와 forward0153의 private request는 메시지 generation별 원 입력 window/hash와 실행 ID만 저장한다. raw prompt/본문/private URI/model payload를 복사하지 않는다. 현재 message claim·actor/role/source/retention/RLS를 요구한다.
- `PostgresManagerMessageRunHandoff.prepare`는 현재 실제 source로 입력을 만든 뒤 원 prepared_at/expiry를 고정한다. 재시작 때 같은 window로 입력을 재구성하고 digest를 비교한다. 새로운 현재 시각을 stable key의 다른 요청으로 보내지 않는다. alias/현재 권한/generation/원 자료 변화는 allocator 전에 거절한다.
- 전달은 prepare transaction→기존 canonical producer/factory의 독립 allocation transaction→current source/claim 검증 후 immutable run link transaction이다. 생성과 link 사이에서 죽으면 동일 generation/key/window를 canonical producer에 다시 보낸다. 이미 link가 있으면 allocator를 재호출하지 않는다. atomic transaction 하나라고 주장하지 않는다.
- link의 DB guard는 실제 frozen mgr01 record의 actor/caller/auth/role/session/store/interpret instruction/message/generation/processor/input hash/time·private data/metrics-only/no-delegation/no-A0/empty tools를 검증한다. 임의 run relink와 request 변경은 app 역할에서도 거절한다.
- port-only `ProcessManagerMessage.execute`는 기존 terminal receipt를 반환하거나 bounded claim/renew 후 해석 run ref를 요청한다. 반환 상태는 `interpretation_requested`이며 업무 접수나 처리 완료가 아니다. opt-in builders를 추가했지만 기본 API/worker/기존 `/tick`에 아직 조립하지 않았다.

## 검증

- [heartbeat RED](evidence/manager-message-heartbeat-red.xml), [handoff RED](evidence/manager-message-handoff-red.xml), [application RED](evidence/manager-message-worker-red.xml)에서 실제 기능 부재를 확인한 뒤 구현했다.
- [최종 synthetic PG38](evidence/manager-message-worker-pg-final.xml), session40303 terminal0. allocation 뒤 link 전 중단을 controlled allocator+실 frozen DB record로 재현했고, 새 adapter/worker 객체가 정확히 같은 요청을 재사용해 한 link를 복원했다. linked 재호출은 allocator0이다. 이것은 actual factory admission 성공 증거가 아니다.
- raw app의 request hash/owner/generation/expiry UPDATE 및 run-id relink를 거절한다. source alias/현재 membership/generation 변화는 allocator 전에 거절한다. 실제 `PostgresAgentRunFactory`는 mgr01 staged rejection을 유지하여 graph0/run-link NULL이며 worker 성공을 주장하지 않는다.
- lease renewal이 attempts/generation을 올리지 않으며 다른 worker는 claim하지 못한다. 다른 owner/generation/권한 철회/실제 lease 만료는 renewal을 거절한다. 기존 message processing/retry/retirement/run producer 회귀를 포함한다.
- 강해진 link guard가 controlled fixture의 기본 delegation policy를 거절했다. 해당 fixture를 실제 private interpretation 모양(no delegation/no A0/empty tools)으로 고쳤으며 production guard를 약화하지 않았다.
- [unit/ports/composition/clean architecture63](evidence/manager-message-worker-unit-final.xml) 통과. Root/source Ruff 통과, format642, `mypy src`638, 루트 OpenAPI current. 웹은 바꾸지 않았다.
- 독립 architecture CLEAR / security APPROVE, issue0. [리뷰](evidence/manager-message-worker-independent-review.md). 두 lane은 소스·Ruff/mypy만 확인했으며 실제 PG/pytest는 root 실행 증거다.
- [넓은 harness](evidence/manager-message-worker-harness.xml)는 session87445 terminal1, 685passed/7failed/2skipped다. 실패는 기존 삭제 문서 citation5·tracked scan1·PLAN66 source1이다. 모든 이번 검증 handle은 종료됐다. 이 결과와 [전체 gate](evidence/manager-message-worker-full-gate.log)는 별도다. fullverify는 기존 docs/tmp lint182에서 중단하여 이후 full backend/web/build/security를 실행하지 못했다. 기존 삭제 문서/실패 센서/사용자 변경을 보존한다. 최종 handle/수치/source hash는 [snapshot](evidence/manager-message-worker-candidate.json)을 따른다.

PG fixture의 schema DROP/TRUNCATE 때문에 세션을 전용 synthetic `127.0.0.1:55468/storeos_plan68_intake`에서 직렬 실행했다. 실제 고객/외부 모델/발신/배포는 호출하지 않았다.

## 다음 실제 단계

완료된 해석 실행의 원 입력과 private classification을 복원해 항목별 실제 work evidence/preparation/planning run을 연결한다. 모든 child 상태/실패·현재 claim/source를 확인한 뒤 정확한 답변·검토 결과를 기존 atomic publication으로 전달한다. 질문/미지원/책임/change/stop/mixed item을 누락한 채 DONE으로 숨기지 않는다.

allocation/link gap의 미연결 run은 실행 admission을 열 때도 settling authority가 아니다. 실제 selector/consumer가 동일 current claim/source와 link를 검증해야 한다. source-stale run을 먼저 끝냈다는 이유로 결과를 게시하지 않는다. worker의 terminal/재시도/권한 철회·자료 만료·heartbeat·hard-exit/reclaim과 default caller/active sensor/artifact 조립을 인수한 뒤 mgr01 admission을 판단한다.

전체48/SMB12/PLUS5/Seamless·책임/재개/새 사실/승인/중지/완료/보고/개선·Muse UI/3D MyPAISO/voice·LOCAL/PILOT/EXPAND와 기존 GCP/시크릿/Kakao/LAB 보류를 유지한다. task2complete/6in_progress/1verification/39pending, native goal ACTIVE다. K04·전체 worker/실행/출시 완료를 주장하지 않는다.
