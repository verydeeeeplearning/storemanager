# PLAN68 개인 업무 초안·초기 판단 게시 — 2026-10-03

전체 48개 기반 작업과 SMB/PLUS·Seamless 목표를 유지한다. K04의 이번 증분은 **개인 대화의 실제 처리 claim에서 초안·초기 판단·답변·처리 완료를 원자적으로 게시하는 경계**다. 업무 확정/접수, Case 생성, 실제 모델 worker와 새 UI 인수는 아직 아니다.

## 구현

- `ManagerIntentKind`와 immutable `ManagerIntentPayload`/`ManagerIntentDraft`를 추가했다. 질문·일회 업무·지속 책임·변경·중지를 구분하며 scope/feature/capability, prepared private objective ref, typed target IDs, due/basis/ambiguity/policy/compiled authorization과 source message/generation/item/version을 보존한다. 초안 원문을 audit/trace에 복제하지 않는다.
- preview hash가 전체 typed snapshot과 개인 owner/source/item/generation/version/기간을 포함한다. review guard는 현재 접근 scope, 원래 owner, version/hash/targets, ambiguity, 질문과 freshness를 검사한다. 이 guard의 성공은 canonical current target/policy 검증이나 실제 업무 생성·접수 증거가 아니다.
- migration0144에 개인 draft owner, immutable revision, publication, item 링크를 만들었다. composite conversation/message/owner FK와 source generation, private owner/full conversation scope RLS를 사용한다. 새 표는 테스트 격리 inventory에 포함했다.
- `PostgresManagerIntentRepository.publish`는 1~20개 item의 안정적 ID를 source message에 결속한다. 같은 conversation/job lock 아래 live claim owner/generation을 확인하고 실제 private source content/sequence/time/expiry, 현재 membership을 확인한다. draft/revision→초기 Decision→assistant result→processing DONE→publication/items를 동일 transaction으로 저장한다. 외부 모델 호출을 transaction 안에 넣지 않는다.
- 기존 `complete`, metadata access, Decision append를 transaction helper로 추출했다. 기존 독립 호출은 같은 boundary를 재사용하며 새로운 publication은 이미 소유한 transaction을 유지한다. 두 worker 경합과 ACK 유실 replay는 같은 원 ID를 반환한다. changed payload/generation, 잘못된 result, revocation은 부분 결과 없이 거절된다.
- Decision의 `intent_draft` subject에 실제 revision FK와 private restrictive RLS를 연결했다. actual graph run의 actor/subject/version뿐 아니라 frozen `manager_draft_preview_hash`를 실제 revision hash에 결속한다. scope/capability/policy/basis도 실제 private draft와 비교한다. **dispatch head의 intent 허용은 열지 않았다.** 다른 tenant-wide owner도 개인 초안과 초기 Decision을 읽지 못한다.
- `MANAGER_INTENTS_ENABLED` opt-in assembly는 실제 processing/Decision 부품을 인자로 받는다. builder가 모델 worker를 시작하거나 intake readiness를 만들지 않는다. 실제 mgr01/분류·계획 모델 adapter와 consumer는 후속 구현이다.

## 리뷰에서 발견한 버그

draft 쪽만 deferred atomicity를 검사하면 raw app가 publication marker만 넣고 source를 선점할 수 있었다. 실제 PG에서 완료 전/후 두 RED로 재현했다. publication과 item 쪽에도 deferred integrity를 추가해 source=user/result=assistant·동일 conversation·DONE generation/result·1~20 연속 item·전체 draft/revision/initial Decision의 source/index/owner/generation/subject/version 결속을 확인한다. 거절 후 정상 publish가 계속 가능함을 확인했다.

독립 보안 리뷰는 이 HIGH 해소 후 **APPROVE, blocker0**, architect는 **CLEAR**로 판정했다. 두 판정은 publication 경계에 한정하며 accepted work/Case handoff/mgr01/model worker/API/UI readiness를 승인하지 않는다. [리뷰 기록](evidence/intent-publication-independent-review.md)을 따른다.

## 만료·복구의 현재 한계

이 draft는 검토 자료다. private conversation/content/draft expiry와 현재 owner/full scope에 종속된다. 만료된 draft는 일반 get/for_message에서 보이지 않으며 같은 publication replay가 빈 성공으로 변하지 않고 fresh review conflict를 반환한다. 아직 accepted work를 만들지 않았으므로 accepted 업무 복구를 이 표에 의존해서는 안 된다.

후속 confirm은 private 초안 만료와 독립한 **immutable accepted snapshot/message tombstone/command receipt/실 work link**를 원자적으로 만들어야 한다. 정책·target versions/current basis는 그 transaction의 실제 canonical readers로 다시 검사한다. 새 Case의 producer가 이전 draft run을 참조하려면 typed accepted handoff ref와 exact draft/version/item/review/run/Case 결속을 검증해야 하며 ordinary graph subject matching을 일괄 완화하지 않는다.

## 검증과 이어서 할 작업

최신 source hash, 결과와 제한은 [candidate](evidence/intent-publication-candidate.json)와 [최종 XML](evidence/intent-publication-final.xml)을 따른다. 중간 63건 회귀, domain/composition45건, publication integrity12건은 서로 겹치므로 최종 숫자에 합산하지 않는다. 최종 테스트 실행 중 변경은 테스트 SQL 문자열의 줄바꿈뿐이며 production source/SQL 의미는 바뀌지 않았다.

최종 session24352는 **374 passed, 0 skipped, failures/errors 0**이며 신규 private publication PG 인수는 13건이다. actual expiry 뒤 get 비노출과 replay fresh-review conflict도 포함했다.

전체 mypy658 source files, 영향14 Python Ruff/format, 포트 reachability12건은 통과했다. `pnpm run verify:full`은 기존 docs/tmp generator lint182건에서 중단되어 이후 전체 backend/web/build/security를 검증하지 못했다. [전체 명령 로그](evidence/intent-publication-full-gate.log)를 따른다.

다음 구현은 **K04 confirm의 canonical acceptance owner**다. accepted snapshot/tombstone·인간 command receipt·Case를 `create_in_transaction`으로 연결하고, typed producer handoff와 Case-subject 새 Decision·head/audit를 같은 transaction으로 저장한다. multi-intent는 item별 접수 상태와 공유 receipt를 유지한다. 지속 책임 ACTIVE/다음 확인은 실제 K05 wakeup 성공 전까지 주장하지 않는다. 이어 실제 mgr01/capability/graph/instruction/tools/artifact/sensor와 message consumer·재시작 복구, K07 source owners, lifecycle/dispatch/UI와 전체 확장을 구현한다.

K01/K02/K04와 전체 LOCAL/PILOT/EXPAND는 미완이다. 기존 GCP·Kakao·LAB·시크릿 보류와 사용자 변경을 보존하며 intake는 계속 닫혀 있다.
