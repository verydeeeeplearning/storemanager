# PLAN68 실제 계획의 사용자 확정·검토 수명 — 2026-10-04

실제 게시된 mgr01 계획을 사용자가 확정하면 기존 receipt/snapshot/Case/선택된 판단으로 원자 접수하도록 연결했다. 처리 lease와 검토 유효 기간을 분리하고, 성공적인 계획 종료의 정상 version advance 이후에도 검토할 수 있다. **실제 기본 worker/실행 admission/업무 dispatch·완료/새 UI는 아직 미연결**이다.

## 구현과 계약

- `PostgresManagerMessageInputSource`에 명시적 bounded `input_ttl_seconds`를 요구한다. composition은 기존 `MANAGER_SOURCE_FRESHNESS_SECONDS`를 사용하며 누락을 무제한이나 임의 기본값으로 채우지 않는다. 입력의 만료는 실제 대화/본문 만료와 메시지 작성시각+TTL 중 가장 이른 값이다. 처리 lease를 이 만료로 복사하지 않는다.
- 모든 입력 load/validate/model-turn/write는 여전히 현재 processor owner/generation/live lease를 요구한다. domain snapshot에서도 현재 claim 검사를 유지했다. forward0150은 분류의 보존 만료 상한에서 p.lease_until만 제거하며 실제 message/run lease·actor/privacy/hash/target/retention 검사는 유지한다. 기존0148을 수정하지 않았다.
- `PostgresManagerIntentAcceptanceRepository`는 동일 실제 work source를 명시적으로 주입받는다. manager reader가 없으면 거절하고, 기존 non-manager acceptance는 유지한다. manager의 실제 private evidence scope/owner/conversation/message/item/generation/input hash/version/source hash/latest version을 확인한다.
- 같은 confirm cursor에서 현재 staffing/margin/grants 자료를 다시 읽고 정본 `work_evidence_digest`/projection을 비교한다. 전체 message/event/work evidence basis, 현재 정책·도구·아티팩트와 기존 인간 review hash/대상/버전을 통과한 항목만 접수한다. 변경된 자료는 새 검토가 필요하며 새 Case/outbox를 쓰지 않는다.
- 선택된 manager 판단 head는 업무 접수의 metadata다. mgr01은 `require_capability`로 이 metadata를 검증하고 실제 실행은 기존 factory/dispatch owner의 admission 경계를 유지한다. outer catalog·readiness·active traffic/default tick caller를 열지 않았다.
- 성공적인 completed mgr01은 no stop/closed lease/성공 종료/current version>=원 producer version일 때 원 계획의 검토 provenance를 유지한다. live manager producer는 정확한 version과 실제 live lease를 계속 요구한다. forward0151의 accepted handoff SQL도 같은 좁은 조건으로 원 snapshot/initial Decision/subject/policy/audit 결속을 유지한다. non-manager의 exact version 계약은 그대로다.

## 검증

- 실제 mgr 계획의 confirm이 `needs_review`였고 draft expiry가 처리 lease와 같던 두 문제를 [PG RED](evidence/manager-plan-acceptance-red.xml)로 재현했다. live 게시 뒤 정상 terminal version advance로 confirm이 실패하는 문제도 [별도 RED](evidence/manager-plan-completed-version-red.xml)로 재현했다.
- 초기 source digest 비교가 정본 범위(scope/date/projection)를 놓친 것을 실제 PG가 검출해 새 hash 알고리즘 대신 기존 `work_evidence_digest`로 고쳤다.
- [최종 synthetic PG81](evidence/manager-plan-acceptance-pg-final.xml), session29311 terminal0. 실제 mgr confirm/동일 receipt·Case 재사용, 정상 terminal version advance, 원 자료 변경/누락 reader/실패 사유/남은 lease owner/미래 version/개인 자료 만료 거절을 확인했다. terminal stop audit 변경은 DB의 immutable trigger가 거절한다.
- 실제 input source TTL12초로 전체 source/preview/plan/publication을 준비하고 Case를 접수한 뒤 검토 만료까지 기다렸다. private draft 조회가 None인 시점에도 accepted receipt와 현재 Case selected head를 복원했다. 이것은 실제 만료 시험이며 immutable draft를 UPDATE하거나 trigger를 끄지 않았다. 물리적 private purge 연결은 K15 후속이다.
- retained input이 processing lease 이후까지 유효하더라도 source validate는 lease가 지난 시각에 거절한다. 과거 시각/잘못된 actor·generation·권한·자료 변화와 invalid TTL0/-1/bool/범위 초과도 거절한다. 정상 source/producer와 기존 acceptance/decision 회귀가 PG81에 포함된다.
- [단위·포트·privacy·아티팩트·selector·아키텍처123](evidence/manager-plan-acceptance-unit-final.xml) 통과. 이후 source instance 동일 주입을 추가 확인한 [composition12](evidence/manager-plan-acceptance-composition-final.xml)도 통과했다. 숫자는 겹치므로 합산하지 않는다. Ruff/format639, `mypy src`635, 루트 OpenAPI current.
- 독립 architecture CLEAR / security APPROVE, issue0. [리뷰](evidence/manager-plan-acceptance-independent-review.md). 초기 LOW SQL 문자열 길이를 수정했고 독립 재검토에서 scoped Ruff/mypy를 통과했다. 리뷰 Agent는 PG/pytest를 실행하지 않았다.
- [넓은 harness](evidence/manager-plan-acceptance-harness.xml)는685 passed/7 failed/2 skipped, session90057 terminal1이다. 기존 삭제 문서 citation5/scan1/PLAN66 source1이며 [전체 gate](evidence/manager-plan-acceptance-full-gate.log)는 기존 docs/tmp lint182에서 중단하여 후속 full backend/web/build/security는 실행하지 못했다. 삭제 문서/실패 센서/사용자 변경은 보존한다. 모든 시험 handle은 terminal이다. 최종 source hash는 [snapshot](evidence/manager-plan-acceptance-candidate.json)을 따른다.

초기 negative fixture의 불법 processing/terminal stop/immutable draft UPDATE와 content CHECK 위반은 DB가 거절했다. 테스트를 실제 시간·유효한 contents expiry·trigger rejection·원 생성된 짧은 TTL로 수정했고 DB 경계를 우회하지 않았다. 새 reader 누락은 권한 거절이며 단순 needs_review로 숨기지 않는다.

모든 PG를 전용 synthetic `127.0.0.1:55468/storeos_plan68_intake`에서 직렬로 실행했다. 실제 고객/외부 모델/발신/배포를 호출하지 않았다. synthetic frozen run/manifest·controlled candidates는 actual admission/production runtime의 증거가 아니다.

## 다음

실제 message worker를 기존 runtime/queue에 연결한다. 입력/현재 권한 준비→해석 run→항목별 실제 planning run→정확한 답변/검토 게시, lost-response·hard-exit/reclaim·heartbeat·retry를 함께 인수한다. 질문/미지원/책임/change/stop/partial item lifecycle도 실제 owner와 연결하고 기본 API/tick caller·active source sensor를 공급한 뒤 mgr01 admission을 판단한다. 별도 무한 실행 loop나 fake mon03 producer로 우회하지 않는다.

전체48/SMB12/PLUS5/Seamless·책임/재개/새 사실/승인/중지/완료/보고/개선·Muse UI/3D MyPAISO/voice·LOCAL/PILOT/EXPAND와 기존 GCP/시크릿/Kakao/LAB 보류를 유지한다. task2complete/6in_progress/1verification/39pending, native goal ACTIVE다. K04·전체 출시 완료를 주장하지 않는다.
