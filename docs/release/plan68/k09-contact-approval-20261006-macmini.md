# K09 실제 점주 검토·원자 승인·정상 재개 — 2026-10-06T04:14:34.846024+00:00

기본 제품 승인 서비스가 실제 current selected mgr01/F03 source와 불변 준비/run 연결을 확인해 정확한 공개 문의안을 점주에게 표시한다. 정상 승인 API는 같은 트랜잭션에서 approval 승인·outbox/4개 불변 자식 저장·run 재개 상태를 원자화하고, 기존 nonce owner의 실제 재개를 통해 completed로 간다. 이것은 문의 전달·직원 확인이나 업무 완료 판정이 아니다. 제품 준비 HTTP의 runtime unavailable 표시와 일반 contact dispatch 차단은 유지한다.

Case를 approval/run/outbox보다 먼저 잠그고, 현재 리뷰어와 원 발신 caller의 멤버십/매장·selected head/정책/기한·직원 자격/응답·근무 버전/watermark와 전체 불변 준비 binding을 재검증한다. 실제 다른 현재 점주는 승인할 수 있지만 원 발신자와 준비 payload는 바꾸지 않는다. 실제 concrete source owner와 verified ProductIdentity가 필요하며 arbitrary callback이나 public preview 형태만으로 실행 권한을 만들 수 없다. 알려진 parent/child가 public scope를 누락해 일반 승인으로 빠지는 것도 막았다.

실제 멤버십/퇴사와 미커밋 직원 writer, DB step INSERT trigger 실패는 승인/outbox/재개 부분 저장0이었다. 실제 승인-first 잠금은 `pg_blocking_pids`로 원 Case stop이 기다리는 것을 관측하고, 승인 commit 뒤 stop이 자기 linked saga와 재개를 취소함을 확인했다. stop-first는 같은 승인 요청을 거부한다. 기존 직원 응답은 cycle-first이므로 source Case를 가진 채 cycle을 기다리지 않도록 NOWAIT를 추가했다. held actual cycle RED는 API가 기다리다가 writer rollback 뒤 승인200으로 진행했으며, 수정 뒤409/pending/효과0으로 거부한다. source를 새로 쓰거나 lock timeout/clock으로 증거를 꾸미지 않았다.

관련 결과는 [정확한 qualification](evidence/contact-approval-20261006/qualification.json), 실패/실행 원문·동결 SHA·최종 소스는 [무손실 보존 지도](evidence/contact-approval-20261006/retention-map.json)를 따른다. native36/관련237/후속63은 중첩되며 단위·대역도 일부 포함하므로 합산하지 않는다. 정적 최종1980 files/mypy752, 전체 harness와 같은 최종 소스의 관련 재검증은 qualification의 실측을 따른다. 센서·assertion·역할·예산·기존 schedule schema 완화0, no new DB schema/human grant다. Python3.14 종료 pool deallocator는 raw exit0와 구분한다.

등록한 artifact/model pins는 합성 fixture다. 실제 APP 게시 시각/본인 reader/최초1·후속1 불변 카운터/부모 책임 중지·완료/K07 직원 source 재판단/legacy 호환/current clean literal full/전체49·21/M3+·LOCAL/PILOT/EXPAND·실제 모델 품질은 아직 미완료다. 전체 구현을 계속하며 push/PR/배포/운영·외부 발송·음성 egress·실고객/기기 파일럿은 기존 별도 승인 대상으로 유지한다.
