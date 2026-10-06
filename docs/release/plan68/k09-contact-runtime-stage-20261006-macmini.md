# K09 실행 연결·승인 대기·효과 전 Case 중지 — 2026-10-06T03:53:55.998977+00:00

로컬 WIP다. 실제 selected mgr01/F03 source의 불변 문의 준비본을 정상 frozen peo01 factory→정확한 불변 link→실제 큐→기본 policy gateway/stager로 이어 승인 대기에 올렸다. 원 업무의 효과 전 중지는 새 연결의 pending approval/run을 실제 취소한다. 승인·nonce resume·APP 게시·본인 inbox·부모 책임·업무 완료·legacy 호환·현재 clean literal full 및 전체49/21/M3+·외부 gate는 미완료다.

0165는 준비본·매장·run·aggregate hash·public semantic hash·원 Case·발신 caller의 frozen authority를 DB trigger로 묶고 app 수정/삭제를 차단한다. 링크 생성은 정상 run factory 앞뒤로 현재 source를 다시 확인한다. 이 둘은 별도 트랜잭션이며 하나의 원자적 저장이라고 주장하지 않는다. 실제 간격 중지 시험은 생성된 orphan 1행이 link/승인/outbox 없이 claim0임을 확인했다. 재시작/같은 준비본은 run/link 하나로 복구된다. 큐는 알려진 준비 종류만 인정하고 중지/기한/원 Case version을 확인한다.

문의 parent는 peo01·R3 전용 `schedule_vacancy_inquire`와 정확한 필수 인자 두 개다. 기존 근무표 확정 스키마 해시는 변경하지 않았다. 기본 composition은 같은 registry·quota·audit·HMAC 정책 게이트를 사용한다. 현재 source owner는 Case를 approval row 전에 잠그고 같은 트랜잭션에서 source/caller/직원 권한·자격·응답·시간과 전체 자식 payload를 재검증한다. arbitrary callback의 generic approve/dispatch 차단은 유지한다.

원 Case 중지 조정기와 중지 projection은 불변 준비 연결에서 자기 run/approval/outbox를 찾는다. Case의 raw refs를 다시 쓰거나 lifecycle을 준비 과정에서 승격하지 않는다. native staging-first 시험은 `pg_blocking_pids`로 실제 중지가 저장 트랜잭션에 막히는 것을 관측하고, 저장 뒤 중지가 그 승인과 run을 cancelled로 바꿈을 확인했다. 직원 권한 writer-first는 NOWAIT로 승인 저장을 거부한다. 승인 뒤 실제 효과/저널이 생긴 상태와 부모 책임 stop은 다음 범위다.

관련151pass0skip161.23s는 단위/대역 시험을 포함한다. 마지막 동일 소스 재검증의 정확한 시간/결과는 qualification 원문을 따른다. 별도 native/Case API/generic fence/isolation44pass0skip58.24s, owning+기존 resume17pass에는 정책 unit1개가 포함된다. 중첩 수를 합산하지 않는다. harness 첫3fail/732pass2skip는 보존했고 기존 인용을 AST 동일하게 복원했다. exact scanner214files/846functions 실측으로 하한만201/769에서 강화했으며 assertion 함수/10% 허용폭은 유지했다. 최종 static1977files/mypy751와 fresh 전체 harness 결과는 [정확한 qualification](evidence/contact-runtime-stage-20261006/qualification.json)을 따른다. 첫 fixture/schema 등록 오류와 실제 driver/중지 RED, 정돈 전/후 source 및 실행 원문·freeze SHA는 [보존 지도](evidence/contact-runtime-stage-20261006/retention-map.json)에 있다. Python3.14 pool 종료 deallocator 출력은 실제 exit0와 구분한다. 센서·assertion·budget 완화0.

artifact/model pins는 등록한 합성 fixture다. 이전 준비본 문서의 “설치 artifact” 표현을 실제 배포 artifact가 확인된 것으로 해석하지 않는다. 제품 HTTP는 실행 연결 없음으로 계속 표시한다. 다음은 신뢰된 current-source reviewer와 Case-first 승인→기존 nonce 재개→실제 APP publication/self inbox/bounded followup이며, 모든 단계가 확인된 뒤 제품 기본 연결과 브라우저 인수를 진행한다. 전체 작업을 계속한다.
