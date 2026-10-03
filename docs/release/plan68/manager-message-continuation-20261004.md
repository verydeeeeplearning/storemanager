# PLAN68 메시지 worker의 완료 해석→항목 계획 연결 — 2026-10-04

이전 [worker 첫 패스](manager-message-worker-first-pass-20261004.md)에 이어, worker가 현재 개인 메시지의 고정된 요청과 해석 실행 연결을 읽고 정상 완료된 해석에서 항목별 계획 실행을 요청하도록 구현했다. 실제 실행 허용·계획 결과 소비·답변 게시·메시지 DONE은 아직 인수하지 않았다.

## 구현된 동작

- `PostgresManagerWorkEvidence.prepare`가 `for_planning`으로 정상 완료된 해석의 첫 업무 자료를 준비한다. 자료 읽기 전과 저장 직전에 현재 개인 입력·처리권·실행 identity/policy·정상 종료·중지 여부를 검사한다. 반환된 실제 현재 run version으로 classification을 다시 읽는다. 기존 `get`/`save`의 live 실행 조건은 유지한다.
- `ManagerMessageRunHandoffPort.advance`와 실제 adapter는 현재 frozen request와 committed run link를 요구한다. 미완료 해석은 waiting, 실패·중지 해석은 failed로 반환하며 업무 자료·계획을 만들지 않는다.
- 정상 완료는 실제 `RunContextResolver.resolve_reference`와 `PostgresManagerRunProducer.restore_interpretation`으로 원 입력을 복원하고 저장된 request와 완전히 비교한다. resolver·preparer가 조립되지 않았거나 classification이 없으면 진행을 거절한다.
- 지원 TASK는 실제 work evidence→현재 delegation을 반영한 preview→기존 canonical `create_plan`으로 연결한다. item index별 기존 멱등 키를 사용하며 생성마다 현재 자료·원 목표·preview를 재검증한다. 여러 생성은 하나의 원자 transaction이 아니다.
- 질문·미지원·책임/change/stop, 구체적 대상을 확정하지 못한 TASK는 `pending_items`로 남는다. 하나를 처리했다는 이유로 나머지를 버리거나 사용자에게 처리 완료를 반환하지 않는다.
- application의 한 pass는 claim/renew→ensure→advance를 호출한다. `plans_requested`/`items_pending`과 항목별 run reference를 반환한다. 새 반복 agent loop·모델 직접 호출·outbox·승인 우회는 없다. 마지막 allocation 뒤에도 현재 classification/개인 claim을 다시 검사한다.
- immutable `ManagerMessageContinuation`은 최대20개·index0~19·중복/겹침 없는 항목과 서로 다른 run UUID를 요구한다. 완료 메시지 상태를 표현하지 않는다. opt-in builder는 resolver와 preparer를 명시적으로 받는다.

## 실행 증거

- [첫 자료 준비 RED](evidence/manager-completed-evidence-red.xml): 종료된 해석에서 처음 evidence를 만들 때 실제 `PermissionDenied`가 발생했다. [continuation RED](evidence/manager-message-continuation-red.xml): 신규 continuation 의존/행동이 없는 실패를 확인했다. 앞선 fixture 오류를 기능 RED로 세지 않았다.
- [최종 synthetic PG44](evidence/manager-message-continuation-pg-final.xml), session68376 terminal0: continuation12 + work evidence23 + 기존 handoff9. 지원 TASK2개와 pending item1개를 연결하고 재시작 때 같은 두 요청·두 evidence를 재사용한다. 첫 계획 생성 직후 응답 손실에서 같은 item key/run을 복원한다. 마지막 생성 중 권한 철회는 성공 batch 반환을 차단한다.
- 실패 terminal·현재 membership/매장 이름/잘못된 generation/미연결 request·누락 dependency는 계획 생성을 거절한다. 완료 해석의 첫 evidence 준비와 저장 직전 권한 철회, 기존 source/version/restart 경계를 포함한다.
- 실제 `PostgresAgentRunFactory`로 계획을 요청하면 mgr01 staged rejection이 유지된다. graph run 수가 증가하지 않으며 admission 성공을 주장하지 않는다. 성공 복구 시험의 allocator는 명시적 controlled allocator이고 실제 frozen DB record·policy를 저장한다. 실제 고객/모델/발신/배포를 호출하지 않았다.
- [관련 unit/ports/composition/clean architecture65](evidence/manager-message-continuation-unit-final.xml) 통과. scoped source/tests Ruff, format644, `mypy src`638, 루트 OpenAPI current 통과. 웹은 변경하지 않았다.
- [독립 리뷰](evidence/manager-message-continuation-independent-review.md): architecture CLEAR, security 최종 APPROVE, issue0. 새 시험 E501 LOW를 format으로 수정하고 재검토했다. 두 lane은 read-only 소스·정적 검사만 수행했고 PG/pytest는 root 증거다.
- [전체 gate](evidence/manager-message-continuation-full-gate.log)는 기존 docs/tmp lint182에서 중단해 이후 full backend/web/build/security를 실행하지 못했다. [넓은 harness](evidence/manager-message-continuation-harness.xml)는 session31483 terminal1, 685passed/7failed/2skipped다. 실패는 기존 삭제 문서 citation5·tracked scan1·PLAN66 source1이다. 모든 이번 검증 handle은 종료됐다. 전체 hash snapshot은 [후보 기록](evidence/manager-message-continuation-candidate.json)을 따른다. 기존 사용자 삭제·실패 센서를 보존한다.

PG fixture의 DROP/TRUNCATE 때문에 synthetic `127.0.0.1:55468/storeos_plan68_intake`에서 PG 세션을 직렬 실행했다. 75054/7339의 실패는 신규 stop fixture의 terminal audit/shape 위반이었다. 중지를 종료 전에 필요한 audit fields와 함께 요청하도록 시험을 수정했고 production guard는 유지했다. 14416의 잘못된 stores.alias/raw generation UPDATE fixture도 실제 매장 name/잘못된 caller generation으로 수정했다. 최종44는 그 후 실행 결과다.

## 다음 구현

각 계획 run의 실제 terminal/result를 현재 private source·frozen preview·item ownership에 결속해서 복원한다. 혼합 항목 전체의 답변과 검토 결과를 모아 기존 atomic publication으로 전달하고, 부분 실패·자료 변경·권한 철회에서 답변/DONE을 남기지 않는 복구를 인수한다. 질문·미지원·책임/change/stop의 실제 owner를 연결한다.

default API/tick/message worker caller·heartbeat·hard-exit/reclaim·active sensor/artifact를 완성한 뒤 mgr01 실행 허용을 판단한다. 독립 allocation으로 남은 run은 source가 철회된 뒤 settling authority가 아니며 consumer가 다시 현재 조건을 확인해야 한다.

Muse 이미지 기반 UI/UX와 마이파이소 3D 아바타는 [PLAN68B §7](../../plans/PLAN_68B_agent_manager_experience.md#7-muse-이미지-기반-uiux-보완--draft)에 반영돼 있으며 이번 서버 변경을 UI/3D 구현 완료로 세지 않는다. 전체48/SMB12/PLUS5/Seamless·책임/재개/새 사실/승인/중지/완료/보고/개선·voice·LOCAL/PILOT/EXPAND를 유지한다. task2complete/6in_progress/1verification/39pending, native goal ACTIVE다. GCP/시크릿/Kakao/LAB 보류를 유지한다.
