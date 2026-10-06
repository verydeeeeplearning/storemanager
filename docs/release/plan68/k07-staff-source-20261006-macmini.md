# 직원 응답 원천과 기존 맡긴 업무 재확인 연결 — 2026-10-06T10:40:21.168158+00:00

실제 직원 응답·철회·검토 요청을 저장할 때 최소 원천 receipt를 같은 트랜잭션으로 보존한다. 저장 실패나 마지막 권한·Case 검사 실패는 원 응답과receipt를 함께 rollback한다. 같은 요청 replay는 원 artifact를 반환하고receipt를 늘리지 않는다. 실제 원본의 직원·매장·행·해시를 대조한 기존 inbox가 해당 직원의 불변 문의 준비에 연결된 동일 주차의 기존 수락 F03 Case에만 전달한다. 기존 Case CAS·wakeup·default tick을 사용하며 F03 work read model에는 비공개 사유·직원 식별 대신 집계 count/hash/시각만 싣는다. UTC23 근무의 날짜는 기존 shared KST 규칙을 사용한다.

실제 합성 PG owning20건은 producer10/consumer10으로 실제 INSERT 실패·원자 rollback·정확 replay·부분 가능 시간·UTC/KST 날짜 경계·다른 주차·미검토 수신자·행/매장/actor/hash 변조·normal default tick 재확인·중복 무변경을 확인했다. 이전 관련367pass0skip·harness736pass2skip·정적1985/mypy753은 이전 K07 freeze의 증거다. 현재 원천 시계 보강은 실제 RED6→GREEN53(포트47포함)이며 현재 관련/하네스/정적과 literal full의 정확한 수치는 qualification에 기록된 새 freeze의 증거다. 현재 정적1987/mypy753은 통과했고 같은 digest `dd699263b13e55020c8508f8aecf7da8ae1627a6c522696586aef4dcfd3407e9`에서 통과했다. 수치는 서로 중첩되므로 합산하지 않는다. 전체 literal verify:full의 정확한 종료·node 수는 [qualification](evidence/staff-source-20261006/qualification.json)의 literal_full을 따른다. 전체 로컬 gate는 전체 제품 인수가 아니다.

실제 cold 브라우저에서 직원의 시간 확인 필요201·정확한 동일 요청 replay→pending receipt1을 관측했다. 첫 서버 종료 뒤 별도 default builder 프로세스가 실제 원천만 소비해receipt/event1, 기존Case monitoring CAS1, active wakeup1을 저장하고 repeat0을 확인했다. 두 번째 cold 서버에서 직원 질문 상태와 본인 과거 검토 결과, 다른 직원403, 점주 실제 BFF/API/상세를 확인했다. 점주의 원장은overdue이고 화면 소비자는disconnected로 정직하게 표시한다. 이 브라우저 cohort는 새 recheck run0/model0/egress0이며 default recheck 실행은 별도 native 시험의 증거다. 기존v8/명시ACK/근무/승인APP 본문·receipt/이전90graph는 불변이다. [원 실행·실패·화면·소스 보존 지도](evidence/staff-source-20261006/retention-map.json)를 함께 따른다.

모델 호출 전 초기 해석/계획 검증기는 현재 권한·private source·producer lease·정책과 실제 frozen input을 대조한 DB 시각을 반환한다. guard는 그 시각으로 만료/미래 근거를 검사하며 유예나 immutable input/preview hash 재결합을 하지 않는다. 호스트 시각±1일에도 실제 intake→plan→확정은 통과하고, 만료·미래 근거·문자열/naive 시각은 모델 호출 전에 차단된다. 재판단 모델의 별도 host guard는 이 수정 범위가 아니다.

이전 literal full의 11 failed/4796 passed/39 skipped 및 직접 소유한 실패 실행의 SIGINT를 그대로 보존했다. 동일 소스 diagnostic backend11276 pass/40 skip는 observer가 있어 최종 literal gate를 대체하지 않는다. 그 11건의 원인은 미확인이고 새 Q03 수정이 그 원인을 해결했다고 주장하지 않는다. 새 clean literal full의 별도 완료 증거를 따른다.

모든 실패를 보존했다. stale registry/fake cursor는 실제 receipt 계약과 rollback snapshot을 구현해 수정했고, timezone harness 실패는 허용 목록 확장 대신 제품 KST 구현을 고쳤다. 초기 fixture UTC 날짜와 docstyle 실패도 실제 제품 RED와 구별했다. PG finalization warning이 남은 로그를 오류 없는 로그라고 표시하지 않는다.

K07 모든 provider/source·비용/창 측정, K09 준비 단계의 잘못된 주차 차단, 접수 결과 reload, 부모 책임 활성화/중지/완료, K15 전체 및 M3+/49작업·21요구는 미완료다. 추가 외부 승인 범위는 그대로 유지하고 다음 접수 복원과 지속 책임 연결 구현을 계속한다.
