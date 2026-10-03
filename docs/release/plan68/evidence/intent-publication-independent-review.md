# K04 intent publication independent review — 2026-10-03

대상: domain/port intent, migration0144, publication repository와 기존 private processing/metadata/decision transaction helpers, 실제 PG 회귀. accepted confirm/Case handoff 및 실제 mgr01/model worker/API/UI는 별도 인수다. 두 lane은 공유 파일 변경·PG 실행을 하지 않았다.

- architect의 설계 WATCH는 typed draft owner, accepted snapshot TTL 독립성과 좁은 producer handoff를 요구했다. 이번 구현은 draft owner/private initial decision publication을 추가했고 accepted/confirm은 다음 증분으로 유지한다.
- 두 code-review lane은 **HIGH/BLOCK**를 찾았다. raw app가 publication marker만 commit할 수 있어 정상 publication replay가 영구 충돌하는 경로였다. `intent-marker-poison-red.xml`의 실제 PG 2개 반례가 이를 재현한다.
- 수정: draft 쪽 guard를 유지하고 publication 및 item 양쪽 deferred integrity를 추가했다. source/user와 result/assistant, 동일 conversation, DONE generation/result, 1~20 연속 items, exact draft/revision/decision/source/owner/index/version/generation을 모두 검증한다. raw marker는 commit 실패/rollback이며 미완 source는 정상 publish를 이어갈 수 있다.
- 보안 lane 최종 **APPROVE**, CRITICAL/HIGH/blocker0. 최신 scope/atomicity delta를 읽고 Ruff/mypy를 확인했다.
- architect 최종 **CLEAR**. raw publication poisoning의 BLOCK 해소를 확인했고 accepted recovery는 expiring private drafts 대신 별도 accepted snapshot/tombstone을 사용하라고 유지했다.

이 판정은 전체 PLAN68 완료나 운영 배포·업무 접수/실행 승인이 아니다. root의 최종 source hash와 PG 결과는 `intent-publication-candidate.json` 및 `intent-publication-final.xml`을 따른다.
