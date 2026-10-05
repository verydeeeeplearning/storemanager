# U08 최신 직원 응답 → 조정 초안 → 승인 집행의 결속

기준 `2029bb94` + [source manifest](evidence/reply-binding-20261005/source-manifest.json). 기존 같은 매장/근무 주기의 candidate_response·withdrawal 원장 최신 사실을 근무 input watermark에 결속한다. 응답이 없는 기존 weekly-only hash는 유지한다. 직원의 현재 일부 가능 시간보다 넓은 배정과 철회/거절/질문 뒤 배정은 직원 제출 근거로 승인 가능하다고 표시하지 않는다. 옛 주간 가능 입력과 점주 attestation도 현재 요청 응답을 넓히지 못한다. 일반 missing 근거를 정확한 최신 직원 receipt로 정규화한다. 현재 겹치는 여러 요청은 각각 만족해야 하는 보수적 제약이며, 종결 요청 해소·복수 요청 간 별도 정책의 최종 인수는 아직 아니다.

신규 응답/철회는 replay 읽기 뒤에 같은 cycle writer 잠금을 공통 Case 잠금보다 먼저 얻어 receipt commit까지 유지한다. 승인 commit과 공유 step도 그 cycle을 잠그므로 검사 뒤 source가 갈아 끼워지지 않는다. 기존 final authority NOWAIT는 그대로다. 먼저 시작했으나 뒤늦게 접수된 트랜잭션의 DEFAULT now()가 receipt 순서를 역전시키던 actual RED도 확인했다. 원장 insert의 created_at을 DB clock_timestamp()로 기록하여 실제 접수 순서를 읽는다. 새 스키마/마이그레이션/역할·권한 grant는 추가하지 않았다.

새 notification receipt를 만들기 전에 현재 draft/confirmed version·watermark를 확인하여 변한 입력의 미발송 신규 공유를 차단한다. **이미 queued로 기록된 알림은 이 변경으로 취소하지 않는다.** 기존 immutable effect의 exact replay는 과거 receipt를 반환한다. 후속 실제 delivery 소비자의 최신 입력 확인·취소는 남아 있다. 승인 전/후 입력 변경에 대한 즉시 approval 상태 취소도 이 구현의 범위가 아니며 새 집행을 거절한다.

점주 화면에서 draft_ready/approval_required 주기도 현재 CAS 버전으로 새 초안을 작성할 수 있다. 확정된 주기의 재확정은 여전히 별도 미완료다. constraint 설명은 한국어로 표시하고 내부 source UUID를 설명문에 노출하지 않는다.

[retention map](evidence/reply-binding-20261005/retention-map.json)에 각 원 경로/byte/SHA를 보존했다. 실제 source-binding RED6failed/1pass → 최초 GREEN78pass/8failure: 신규7건은 통과했지만 6 unit cursor fixture가 새 cycle SQL을 몰랐고, 2 source-wait 시험은 이제 cycle prefix로 직렬화된 interleaving을 예전처럼 요구했다. 정확한 scoped cycle fixture와 pg_blocking_pids로 실제 writer→writer fence를 관찰하는 시험으로 고쳤다. old source/로그는 이전 checkpoint와 첫 실행 기록에 보존되어 있다. 관련8파일180pass 이후 receipt clock RED1failed를 추가했고, 최신9파일 **181passed/0skip/63.02s/source unchanged**다. 서로 다른 실행 숫자는 합산하지 않는다.

추가 [실제 마지막 검사→commit 두 순서](evidence/reply-binding-20261005/reply-commit-order.txt)는 관련16pass/17.60s다. 먼저 reply를 commit하면 대기한 옛 approved commit이 inputs changed로 롤백하고, approved commit이 먼저면 reply가 그 실제 commit까지 cycle에서 대기한다. 두 경우 잠금 보유 중 다른 접속에서는 receipt/effect가 보이지 않음을 확인했다. 이 2건은 이미 적용한 fence를 확대 검증한 GREEN 회귀이며 새로운 RED라고 주장하지 않는다.

웹 초안 재작성 RED2failed/11pass → 관련4파일74pass. source 설명 RED1failed/29pass → 관련3파일61pass. 전체 typecheck/lint exit0(기존32 warnings), 최종 Python static 결과는 보존된 로그를 따른다. prettier executable 부재는 별도 파일에 남겼고 formatter 성공이라고 주장하지 않는다.

[실제 브라우저 최종2pass/retry0/15.8s](evidence/reply-binding-20261005/binding-browser-v2.txt): 직원 일부 가능→점주 최소 조회→정확한 receipt를 근거로 초안 작성→미확정 초안 재작성→철회 반영, 기존 검토 요청→점주 원자적 검토→직원 결과 확인. 같은 기존 합성 DB에서 이전 테스트의 의도적 철회와 섞지 않도록 실제 현재 주의 이틀 뒤 시프트/가능 입력을 product service로 생성했다. 기존 행 삭제·운영 DB 접근은 없다. 최초 browser1fail/1pass는 성공 직후 실제 reload로 Chromium response body를 잃은 시험 관찰 오류다. POST status/request idempotency와 원 DB의 exact receipt를 읽고 실제 재작성 UI를 검증하도록 수정했다. route mocking 없음. [v2→v3 초안 근거](evidence/reply-binding-20261005/browser-adjusted-draft.json), [화면](evidence/reply-binding-20261005/browser-adjusted-draft.png). 일부 응답/철회/초안은 approval/outbox/shift 운영 effect delta0다.

실제 모델·provider login·단일 점주 승인·outer graph 자동 resume·확정 주기 변경·당사자 ACK·queued 알림 취소는 미검증/미완료다. source binding과 후속 근무표 조정은 M3 부분 진척이다. 공식49 complete2/in_progress20/pending26/verification1, 21요구/whole M3/LOCAL/PILOT/EXPAND 승격 없음. 이번 묶음 freeze로 literal verify:full을 다시 실행하고 다음 실제 근무 확정→당사자 확인을 계속한다. 기존 외부 holds, 원본 clone와 타 프로젝트를 유지했고 push/PR/merge/deploy하지 않았다.
