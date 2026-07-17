# PLAN_43 — Store Incident Lifecycle (`inc01`)

| 항목 | 내용 |
|---|---|
| `doc_status` | Accepted |
| `implementation_status` | Not Started |
| `gate_status` | Blocking |
| owner | 김민수(domain/API), 김태환(runbook/eval), 황동건(운영 검토) |
| depends_on | PLAN_23/27, PLAN_40 WP1~WP3 |
| blocking_gate | 최소 reviewed runbook와 forbidden-action registry의 안전·운영 검토 |
| first_RED | `test/unit/incident/test_incident_state.py` |

## 범위

수동 incident 생성, known/reported/disputed fact, severity, 담당자, reviewed runbook version, timeline,
takeover, 사람 closure/reopen을 소유한다. 의료·법률·기관신고·기사호출·폐점·물리조작을 agent가 판단하거나
직접 실행하지 않는다. 외부 연락은 별도 connector/pilot 전까지 차단한다. 상세 계약은 PLAN_40E F09다.

