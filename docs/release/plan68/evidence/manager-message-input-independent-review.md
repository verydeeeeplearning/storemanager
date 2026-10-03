# 메시지 입력/source guard 독립 검토

2026-10-04, 기존 architecture/security agent를 읽기 전용으로 재사용했다. 두 lane은 코드 수정·PG·pytest를 실행하지 않았다. root의 실제 검증과 별도다.

- Architecture: scoped **CLEAR**. canonical private source/hash/claim/expiry/aliases를 읽고 model call 전과 framework turn 사이에 재검증한다. 긴 모델 transaction을 만들지 않는다.
- Security: scoped **APPROVE**, reviewed12files, issues0. private owner/current access·generation/lease·source hash·canonical target mapping·본문 repr 제외·private payload refs 제외·mandatory production validator 및 provider0/1 fence를 확인했다.
- Whole readiness는 **WATCH**. 실제 runtime profile/producer/consumer/graph selector/게시·worker·UI/API admission은 아직 닫혀 있다.
- 후속 producer/worker는 실제 source validator를 공급해야 하며 no-op default를 만들지 않는다. publication에 accepted input digest를 결속하고 multi-store alias 변경도 current check로 유지한다.

판정은 [source snapshot](manager-message-input-candidate.json)의 message-source/model guard 증분 범위이며 actual run·live model·효과·출시 인수가 아니다.
