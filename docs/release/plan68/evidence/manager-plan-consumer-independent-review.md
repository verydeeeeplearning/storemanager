# PLAN68 계획 복원·개인 후보 checkpoint 독립 리뷰

2026-10-04. 리뷰 범위는 completed manager 참조 복원, actual frozen plan source 재구성, typed plan consumer, private candidate repository/0149, opt-in DI/plan tick selector와 관련 시험이다.

| Lane | 최초 결과 | 수리 후 결과 |
|---|---|---|
| `/root/manager_event_architecture_review` | scoped CLEAR, 전체 mgr01 readiness WATCH | scoped CLEAR |
| `/root/manager_event_security_review` | REQUEST CHANGES: MEDIUM1/LOW1 | APPROVE: CRITICAL0/HIGH0/MEDIUM0/LOW0 |

MEDIUM: raw app-role INSERT가 필수 필드·missing_inputs·wait_condition·next_check_at·명시적인 non-tool null 검사를 우회해 decode 불가능한 cache를 저장할 수 있었다. 필수 tool_name 누락 INSERT를 실제 PG RED로 재현했고, migration0149에 정확한 필드 집합과 typed/action별 불변식·unique refs·null-safe 근거·고정 도구 위험을 추가했다. raw 반례18개와 정상 비도구 후보3종 왕복을 추가했다.

LOW: 모델 호출 중 권한 철회 테스트의 local import order를 Ruff로 정렬했다.

추가 실측: 강화된 SQL의 `ref` 변수/컬럼 이름 중복으로17개가 실패했다. `refs.value`/`inputs.value` qualified alias와 actual evidence.observed_at column으로 수정 후38개 PG가 통과했다. 이후 새 소비자/실행 reclaim 회귀를 추가하여 최종 실행 XML에 기록한다. 이 SQL 수리는 허용 범위를 넓히지 않는다.

Reviewer는 소스 읽기와 독립 Ruff/mypy만 수행했으며 PG/pytest를 실행하거나 파일을 수정하지 않았다. 실제 PG·단위·전체 gate 결과의 출처는 root와 해당 XML/로그다. scoped approval을 전체 실행 허용·출시 완료·현장 인수로 해석하지 않는다.

전체 WATCH: actual artifact/admission/default caller, initial Decision·private publication, accepted work/dispatch, message settlement, 새 UI/3D/voice와 LOCAL/PILOT/EXPAND. 아키텍처 권고인 missing_inputs의 행동별 표시 의미는 후속 publication/UI에서 domain 계약과 함께 확인하며 현재의 bounded 후보 허용값을 임의로 바꾸지 않았다.
