# U08 확정 근무 수정·당사자 내용 확인·직원 달력

기준 HEAD `075dc6e8535702856789818d17ca37acaac26d78` + 현재 정본 변경이다. 이 문서의 인수는 로컬 합성 데이터의 흐름이며 전체 PLAN68/M3, 공식49작업, 21요구, LOCAL/PILOT/EXPAND를 완료로 승격하지 않는다. 당시 caller full(backend11005/web3251/security subset1278)의 exit0는 이번 변경 이전의 증거다. 아래 새 계약 묶음의 첫 literal full은 실제 센서3실패로 diagnostic 중단했고, 수정한 fresh complete full을 준비한다.

## 확정 후 새 승인과 원자적 재발행

기존 확정 근무표의 전체 배정을 읽어 새 초안을 만든다. 새 초안이나 직원 응답이 있어도 기존 확정 근무는 새 승인이 실제 실행될 때까지 유지한다. v2 frozen execution은 정확한 기존 confirmation/version/hash, 최신 draft/source/caller/approval 권한을 검사한다. 기존 publication이 소유한 physical shift만 정확한 provenance·내용 검사 뒤 superseded 처리하고, 새 confirmation·새 physical shifts·cycle CAS를 같은 트랜잭션으로 commit한다. 변경된 수기 행이나 키 충돌은 전체 rollback한다. 기존 confirmation/receipt와 exact replay는 보존하며 과거 재시도가 현재 게시 버전을 되돌리지 않는다. 새 staging의 step key는 preparation ID를 포함해 두 승인 요청 사이 충돌을 막는다. migration0160은 이 소유 관계를 강제하며 기존 NULL provenance와 frozen keys를 덮어쓰지 않는다.

현재 사이클의 초안·availability·response·withdrawal 변경은 정확한 approval/outbox/preparation join으로 옛 queued notice만 cancelled 처리한다. sent/delivered 이력은 바꾸지 않는다. 실제 contact consumer의 fresh source/parent-stop 검사와 후속 문의 producer 전체 인수는 아직 별도다.

Actual PG RED 11fail/2pass → GREEN3 **14pass/17.81s**. 첫 두 GREEN 실패의 read-only receipt lock 권한 문제와 preparation step 충돌을 제품에서 수정했고 원문을 보존한다. 기존 related 실패의 registry-v2 allowlist 및 실행 전으로 이동한 hook의 옛 rollback fixture를 수정했다. 마지막 affected slice **32pass/24.93s**이며 prior234pass/1fail과 중복되므로 합산하지 않는다. 실제 쓰기 이후 rollback 센서는 production SQL을 그대로 통과시킨 뒤 commit 직전 실패를 주입한다. BFF의 nullable role 계약 RED1fail/21pass 후 웹 related **130pass/8files**를 통과했다. static1952/mypy743, 타입 검사는 통과했다. [무손실 이력·SHA](evidence/confirmed-revision-20261006/retention-map.json).

[실제 browser4 1pass/retry0](evidence/confirmed-revision-20261006/browser/browser4.txt): **23:51:23→23:51:40 UTC**, v6→v8, UI draft201→prepare201→normal default driver waiting approval→owner inbox 승인200→nonce ACK/resume/settle completed→aggregate 원자적 교체→직원 본인 API200. 10월9일 **09:30–13:00/휴게30분**, confirmation `aa26b2a5-e19a-595b-8b43-6de8cd502641`이다. 기존확정[6,8]을 보존했고 실패한 v7 초안·runtime unavailable preparation도 삭제하지 않았다. [실제 DB 결과](evidence/confirmed-revision-20261006/browser/revision.json), [직원 화면](evidence/confirmed-revision-20261006/browser/staff-revised.png). browser1은 oracle UUID/date JSON boundary, browser2는 실제 BFF role:null, browser3은 소스 변경 뒤 합성 peo01 digest pin stale였다. 각 실패 trace·결과를 archive에 보존한다. digest는 named synthetic row의 executable_digest만 CAS 갱신하고 다른 bundle fields/rows는 보존했다. 모델/provider 호출·외부 발송은 없다.

## 직원의 명시적 내용 확인과 응답 유실 복구

새 좁은 `GET /schedules/confirmations/me`는 현재 본인 확정 내용과 immutable receipt만 읽는다. GET/페이지 노출은 쓰지 않는다. 별도 버튼을 누를 때만 최소 version/hash/idempotency body를 POST한다. DB actor·시각은 서버가 결정하며 forged fields를 거절한다. current membership/employment와 exact own physical content를 검사하며 cycle·shift 및 최종 membership/staff lock을 commit까지 유지한다. 권한 변경이 먼저 commit하면403, 변경 transaction이 lock을 유지하면409/SQL55P03, receipt의 최종 lock이 먼저면 receipt commit 뒤 revoke가 진행한다. old-key exact retry는 과거 receipt만 반환하며 새 version을 확인 처리하지 않는다. migration0161은 self RLS·append-only ledger·uniqueness·scope FK를 강제하고 기존 human roles/credentials를 만들지 않는다. application/persistence port, real composition, DTO/BFF/generated OpenAPI를 함께 연결했다.

Canonical actual PG RED26fail/46pass → GREEN2 **80pass/0skip/36.35s** → affected **253pass/0skip/95.94s**. 253은 ACK80·revision14와 중복되므로 더하지 않는다. 실제 revoked/employment×3 commit-order6, cross scope, forged fields7, immutable history, own RLS, pending old→real revision publication→new explicit receipt를 포함한다. 첫 GREEN의 missing fixture import1은 수정하고 원문을 보존했다. Web **63pass/6files**, static1957/mypy746, generated API check/type/lint exit0. [무손실 증거](evidence/participant-ack-20261006/retention-map.json).

[실제 browser1 1pass/retry0/3.5s](evidence/participant-ack-20261006/browser/browser1.txt): **23:59:25→23:59:34 UTC**, prior 정상 driver의 실제 v8 publication에 GET→explicit UI POST upstream200/PGcommit→첫 browser response만 abort→same body/key 재시도200/same receipt→reload GET/no new POST를 검증했다. [실제 receipt와 요청 body](evidence/participant-ack-20261006/browser/participant-ack.json), [당시 화면](evidence/participant-ack-20261006/browser/staff-explicit-ack.png). 모델 품질·live auth·실기기는 시험하지 않았다.

## 사용자 요청: 직원 근무표를 월별 달력으로

긴 전체 공석 목록을 월별 달력과 선택 날짜의 상세로 바꿨다. 현재 월의 정확한01~말일만 self API로 읽고, 그리드의 앞뒤 빈칸은 별도 날짜나 근무 없음으로 표시하지 않는다. 근무 instant는 서울 날짜로 묶고 오늘·선택일·근무/공석 건수를 구분한다. 이전/다음 달·오늘 이동에서 old rows를 즉시 감추며 늦은 응답은 무시한다. 읽기 실패는 빈 근무와 구별하고 명시 재시도를 제공한다. 날짜별 공석을 처음3건 보여 주며 모두 보기에서 해당 날짜의 모든 고유 요청 주소를 보존한다. 본인 근무·개별 공석 응답·선택 주의 명시 확인·근무 가능 입력을 유지한다. 조회/날짜 선택은 확인 POST를 만들지 않는다.

Calendar RED **5fail** → affected **76pass/8files**(앞선29와 중복), lint **exit0/35warnings/0errors**, web/mobile/E2E types exit0. 첫 lint37warnings는 새 ref-render/effect-state2를 이벤트 처리로 수정했다. 검사나 cap35를 끄지 않았다. [최종 actual browser2 1pass/retry0/2.7s](evidence/staff-calendar-20261006/browser/browser2.txt), **00:12:59→00:13:06 UTC**: real BFF/API monthly GET200, KST09:30–13:00, Oct5공석10건 중3→전체10 고유 link, 다음 달→오늘 복귀/키보드 Enter를 확인했다. **320/375/390/768px**에서 document/calendar/day 가로 넘침0, date target 최소24px폭/48px높이, all publication/receipt snapshot unchanged/POST0이다. 최종 소스/외부 fixture hash unchanged. [실제 결과](evidence/staff-calendar-20261006/browser/calendar.json), [375px 화면](evidence/staff-calendar-20261006/browser/staff-calendar-375.png), [날짜별 공석](evidence/staff-calendar-20261006/browser/staff-calendar-requests.png), [원문·첫 실행·SHA](evidence/staff-calendar-20261006/retention-map.json). 기존 폰트/색/StaffShell을 유지한다.

## 후속 범위와 제한

이 흐름은 합성 loopback55468과 existing KP55469를 사용하며 기존 DB/컨테이너를 reset하거나 복제하지 않았다. 운영/live data·메일·voice egress·push/PR/merge/deploy·paid services·new human auth 권한은 보류를 유지한다. canonical web slice runner의 source hashes는 시험 파일만 포함하는 한계가 있고 실제 browser runner가 product/CSS와 external fixtures까지 검증한다. Python3.14 pool-finalizer 메시지를 숨기지 않았으며 실제 exit0와 분리한다.

다음은 이 묶음의 literal `pnpm run verify:full`, U08 실제 최초 문의 producer/후속1회·불가 제외·마감·parent-stop·최초 Case 생성 경합·점주17–18시 직접 결정, U07 HQ conflict/privacy, M3/M4 보고/개선, M5 voice, M6 관측/전환 및 최종 인수다. 고정 로컬 배선은 실제 모델 품질의 증거가 아니다. 공식49 **complete2/verification1/in_progress20/pending26**를 유지한다.

## 첫 전체 검증의 실제 실패와 수정 — 2026-10-06T00:19:54 UTC

첫 literal full은 frozen4227/digest238c055b8d385beebb989149b6f9174943d0099b108a3664f6644c03fcbff2d8에서 actual harness3실패를 즉시 관측했다. 이 실행의 pytest 소유 ancestry를 확인하고 해당 PID만 graceful SIGINT했다. 결과 **exit2/1199pass/3fail/31skip/212.12s**, source변경0/누락0이며 전체 gate 성공이 아니다. [원문·freeze·immediate failures·partial metadata](evidence/published-full-diagnostic-20261006/retention-map.json)를 무손실 보존했다. web/build/security를 실행하지 않은 범위도 구별한다.

ACK fixture의 DSN은 같은 conftest 기본값을 재사용한다. 경로 센서는 literal confirmations/me 분기와 실제 `${resource}` 선언을 구별하도록 수정했고 phantom resource는 계속 누락 경로로 판정하는 검사를 추가했다. 실제 기능 경로·인가 검사는 바꾸지 않았다. 이전 single-owner 실패의 trace4개(2고유 ZIP)의 중복 추적본은 현재 asset25MB 상한을 초과했다. [SHA·이동 위치·075dc6 복구 checkpoint](evidence/single-owner-20261005/large-trace-relocation-20261006.json)를 기록하고 원 바이트를 승인된 현재 로컬 작업 폴더에 보존했으며 기존 product/design assets나25MB/4MB 상한을 변경하지 않았다. 원 retention receipt는 당시 checkpoint의 기록이다. 신규 증거까지 실제 index에 stage해 구조 센서가 최종 파일 집합을 검사하게 했다. evidence157개 staging blob은 원 바이트와 대조했다.

수리한 세 센서 전체와 실제 ACK publication/DB 흐름 묶음 **163pass/0skip/40.49s/source unchanged**, [원 로그](evidence/published-full-diagnostic-20261006/gate-repaired1.txt), [qualification](evidence/published-full-diagnostic-20261006/repair-qualification.json)을 확인했다. 앞선253/80과 중복되므로 더하지 않는다. 새 complete literal full은 최종 결과가 나올 때까지 pending이다. 공식49·whole M3/PLAN68·외부 holds는 그대로다.

## 격리 센서 수리 — 2026-10-06T00:37 UTC

다음 동결 실행(fd7c84740e57ee8c37c6928b908fda0c43e328678d9e1a8146b2374bac2b4822)은 실제 DB 카탈로그 센서2곳에서 새 `schedule_participant_acknowledgements` 표가 공통 정리 목록에 없음을 발견했다. 소유 ancestry9단계로 확인한 pytest 하나만 SIGINT했고 **exit2/1827pass/2fail/35skip/697.34s/source변경0**이다. [전체 원문·freeze·실제 실패·중단 ancestry](evidence/published-isolation-diagnostic-20261006/retention-map.json)를 보존했다. 다른 프로세스는 종료하지 않았다. 처음 ancestry8단계 제한 검사는 root에 도달하지 못해 signal/쓰기 전에 멈췄고, 실제9단계 확인 뒤 중단했다.

새 append-only 표를 기존 `test/conftest.py:_DB_TABLES`에 추가해 admin의 실제 dirty-probe/정리 대상에 포함했다. 카탈로그 양방향 검사는 유지했다. actual 격리 센서 전체와 정상 승인/재개/게시 후 명시 확인 및 권한 경합/재발행 회귀 **29pass/0skip/36.67s/source unchanged**, [원문](evidence/published-isolation-diagnostic-20261006/repair.txt)을 확인했다. 이전26/253과 중복되므로 합산하지 않는다. 수정 source의 fresh literal full은 `/Users/second_brain/Documents/Codex/2026-10-06/task/plan68-published-receipt-isolated-full`에서 단독 실행하며 종료 전 성공을 주장하지 않는다.

## 오늘 이동·연락 source prerequisite — 2026-10-06T01:05 UTC

같은 달에서 오늘을 선택하면 month가 변하지 않는데 loading으로만 바뀌는 실제 UI RED1fail을 확인하고, 이미 읽은 달에서는 날짜만 선택하도록 고쳤다. canonical 회귀와 관련40pass/6files, actual browser3 1pass/retry0/3.1s(전체7.6s), 320/375/390/768px, 같은 달 오늘2회·월 이동·정확한 공석 링크·v8 근무와 기존 명시적 receipt 유지, 탐색POST0/DB변경0을 확인했다. [정확한 원문과 화면](evidence/staff-calendar-today-20261006/retention-map.json)을 보존했다. TypeScript0, ESLint0errors35warnings(기존35 limit 유지)이다. 실행 당시 live auth/실기기/외부배달/모델 품질 인수는 아니다.

이 독립 RED를 적용하기 전에 당시 full의 소유 pytest만 중단했다. **exit2/2293pass36skip/0 backend failure/802.16s**, freeze e6ddbb89a223971eacb72f44081306b5c03abbb6e38d4aec10425cdf271361ce의4227파일 변경0이다. [완전한 원문·동결·중단 ancestry](evidence/published-today-diagnostic-20261006/retention-map.json)를 보존했고 whole full 성공으로 표시하지 않는다.

K09의 선행조건인 caller 소유 transaction 안의 current selected head 검증을 추가했다. 실제 mgr01 F03 접수→tick→점주 확인→selected head를 출처로 삼고, current actor 재확인/정본 digest/policy/runtime/basis/Case/correlation locks를 기존 검증과 동일하게 적용한다. 새 승인/연락 권위나 parent responsibility 활성화는 없다. 실제 stop 시험은 기존 접수 확인을 provider receipt로 분류해 detected Case stop을422로 막는 결함을 발견했다. 새 acceptance는 해당 `intent-command`를 evidence에 기록해 미실행 상태와 stop 가능을 유지한다. 기존 영수증/과거 Case 행은 변경하지 않았다. 과거 accepted Case의 rollout 호환 보정은 별도 검토가 남는다.

RED1은 도구명 fixture 오류6개라 제품 RED로 세지 않는다. actual RED2 sixfail→source helper, GREEN1 37pass2fail→실제 stop/receipt 결함, RED3 4pass3fail→producer 수정, 최종 owning+관련 **96pass0skip56.59s**다. source/stop 양쪽 선착순은 실제 `pg_blocking_pids`로 확인했다. 원문 [retention-map](evidence/contact-source-prerequisite-20261006/retention-map.json). 이전 시험과 합산하지 않는다. local selector12pass는 DB/API/actual contact/parent stop 증거가 아니다. static1958files/mypy746exit0.

이 최종 source의 fresh literal full은 `/Users/second_brain/Documents/Codex/2026-10-06/task/plan68-calendar-source-full`에서 단독 실행하며 결과 종료 전 성공을 주장하지 않는다. 공식49 상태와21요구, M3/M4/M5/M6/전체 PLAN68 및 외부 holds는 승격하지 않았다.

## 달력 전체 웹 센서 수리·명시적 검증 후속 — 2026-10-06T02:04:32.966300+00:00

`plan68-calendar-source-full`의 literal full은 exit1이다. 실제 backend11055pass/40skip/2329.80s 뒤 웹3280pass/4fail/6skip에서 종료했고 후단은 미실행이다. 실패는 달력 raw font/spacing 예산2·unused class1·확인 기록 loading busy1이며 [원문과 당시 source](evidence/calendar-web-sensors-failed-20261006/retention-map.json)를 손실 없이 보존했다. 기존 토큰 적용·unused class 제거·actual aria-busy로 제품을 수리했다. 예산·센서·assertion은 완화하지 않았다.

정확히 `.gitattributes`와 웹3파일만 바뀐 별도 freeze4228/digest `9db7eae52ada535618cf9618c2b0251f6cedeb5abc55fb42d4c87cb5f428e956`에서 owning92pass, harness735pass/2skip, static1958/mypy746, 웹3284pass/6skip·type/lint0errors35warnings/mock7/mobile61/OpenAPI, build, security를 순서대로 실제 실행했고 각 명령 exit0이다. backend source는 앞 full과 동일하다. 정확 보안 수/명령/원문은 [후속 기록](evidence/calendar-continuation-20261006/qualification.json)을 따른다. 이 명시적 후속을 literal full exit0이라고 바꾸지 않는다. 계약 묶음 완료 시 fresh literal full이 남는다. build generated next-env를 freeze의 정확한 바이트로 복원했다.

actual browser4는320/375/390/768px에서 같은 달 오늘2회·월 이동·키보드·날짜별근무·공석3건/전체링크·기존v8와확인receipt를 검증했다. actual BFF/API GET200, retry0, 탐색POST0/DB변경0이며 새토큰 source를 사용했다. 이전 browser3 source/log/screenshots는 외부 history 및 앞 canonical archive에 그대로 보존했다. 미사용 CSS class 대신 같은 labelled calendar region을 측정하며 모든 geometry/no-write assertions를 유지했다. [실제 화면과 원문](evidence/calendar-continuation-20261006/retention-map.json).

로컬 WIP checkpoint이며 공식49/21·M3이후·전체PLAN68·LOCAL/PILOT/EXPAND·실모델품질·외부holds를 승격하지 않는다. 다음 실제 구현은 명시적 approved-step 시작시각 owningPG RED/GREEN 및 recognized contact producer/default approval/APP delivery, 실제 parent stop과 legacy accepted Case 호환이다.
