# PLAN68 실제 계획 사용자 확정·검토 수명 독립 리뷰

2026-10-04. `/root/manager_event_architecture_review`: scoped CLEAR. `/root/manager_event_security_review`: 최초 LOW1/COMMENT, 길이 수정 후 APPROVE/issue0. CRITICAL/HIGH/MEDIUM0.

검토8파일: canonical message source/domain retention, mandatory input TTL/DI, current work evidence acceptance, completed producer provenance/metadata head selection, forward0150/0151 및 실제 confirm/retention integration tests. 두 Agent는 읽기 전용 소스/diff/Ruff/mypy를 확인했고 PG/pytest를 실행하거나 파일을 수정하지 않았다.

공통 근거: TTL이 남아 있어도 매 read/model/write의 current claim은 필수다. manager confirm은 current reader 없으면 fail-close하고 같은 cursor에서 actual evidence/현재 projection·정책을 검증한다. completed는 successful/no stop/closed lease/monotonic version만 읽는 provenance이며 live exact lease/version과 non-manager exact version을 유지한다. metadata head selection을 실행 허용으로 바꾸지 않는다.

실제 DB 시험은 root의 PG81이다. 초기 negative fixture가 DB의 immutable audit/claim/content CHECK를 위반하던 부분은 시험 방식을 고쳤고 guard를 끄지 않았다. 권한 거절과 재검토 결과를 구분했다.

Architect WATCH 권고는 actual mgr01 accepted Case selected-head와 private TTL 만료를 함께 시험하라는 것이었다. source TTL12로 actual chain을 만든 뒤 실제 expiry를 기다리고 draft=None/accepted receipt/selected Case head를 복원하는 최종 PG81 사례로 보강했다. composition도 실제 source instance를 전달하는 unit12를 통과했다.

전체 WATCH: default caller/worker/admission, multi/mixed item/정확한 답변/복구, 실제 dispatch·wakeup·완료, physical private purge, 새 UI·3D·voice·전체 출시/현장 인수. optional manager_sources=None을 실제 production 완성 조립으로 사용하지 않는다. 이전 release/외부 보류를 scoped 승인으로 해소하지 않는다.
