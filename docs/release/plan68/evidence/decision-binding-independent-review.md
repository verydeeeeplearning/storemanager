# 판단 결속 독립 리뷰 — 2026-10-03

[oh-my-codex:code-review SKILL.md](C:/Users/aquap/.codex/plugins/cache/oh-my-codex-local/oh-my-codex/0.18.6/skills/code-review/SKILL.md)의 기존 두 독립 lane을 재사용했다. code-reviewer는 code/spec/security, architect는 경계·실 구현 readiness를 담당했다. 두 lane 모두 파일을 수정하거나 PG 시험을 실행하지 않았다.

최종 verdict는 **COMMENT / WATCH**다. 코드 lane의 잔여 finding은 0이나, 실제 Decision 저장소·graph_runs provenance·current subject/source/policy·head CAS가 없는 상태를 production-bound selection으로 승인하지 않는다.

코드 lane의 HIGH: old decision이 `(old,new)`의 current relevant basis에서 old만 검사하고 통과했다. 실제 RED로 재현했으며 complete relevant reference-set equality를 추가했다. old decision은 거절되고 두 근거를 갖는 revised decision은 순서 변경과 무관하게 통과한다. 최종 delta review는 잔여 finding 0이다.

Architecture lane의 권고: 기존 graph_runs의 runtime_identity/policy_snapshot/schema v4가 frozen provenance의 정본이다. 실제 생산자 run ID/version과 scope/capability를 Decision에 결속하고, 같은 transaction에서 subject·관련 전체 source facts·current compiled policy·runtime reader와 head CAS를 읽어야 한다. intent draft는 실제 owner table/lifecycle이 먼저다. 결과를 기존 ToolPolicyGateway/approval/outbox에 전달하며 새 효과 엔진을 만들지 않는다.

최신 [299건 회귀](decision-binding-final.xml)는 local component 근거다. 전체 gate는 [기존 lint182건](decision-binding-full-gate.log)으로 미통과다. 리뷰와 국소 검증을 K02·worker·UI·PLAN68 전체 완료로 확장하지 않는다.
