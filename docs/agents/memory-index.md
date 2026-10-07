# 레포 밖 근거 인용 색인 (`[[슬러그]]`)

> `docs/` 와 `src/` 의 주석·계획서가 `[[슬러그]]` 로 인용하는 실측 기록의 **한 줄 색인**이다.
> 실측 2026-09-15: 고유 슬러그 **75종**, 인용 **870건**. 🔒 이 숫자와 아래 표의 인용 수는
> `test/harness/test_memory_citations_resolve.py` 가 실물과 대조한다 — 손으로 세지 않는다.

🔴 **이 파일은 색인이지 본문이 아니다.** 인용된 기록의 전문은 이 기계의 에이전트 메모리
저장소에만 있고 레포에 없다. 그래서 다른 사람과 다른 에이전트는 슬러그만 보고는 그것이
무엇을 주장하는지 알 수 없었다(`AUDIT_agent_ready_20260904` MISS-1). 이 표는 그 공백 중
**무엇을 주장하는가**만 메운다.

⚠️ **전문을 옮기지 않은 이유를 적어 둔다.** 메모리 저장소는 계속 바뀌는 살아 있는 자산이라,
전문을 복사하면 같은 사실을 말하는 자리가 둘이 되고 둘은 갈라진다. 이 감사가 닫고 있는
결함이 정확히 그 부류다(계획 DOC-1·CFG-1). 따라서 레포는 **색인만** 소유한다.

🔒 **인용을 새로 쓰면 이 표에 행을 더한다.** `test/harness/test_memory_citations_resolve.py`
가 강제한다. 메모리 저장소가 없는 기계에서도 그 센서는 돌아간다 - 레포 안에서만 대조하기
때문이다. 반대로 이 색인이 전문과 어긋나는지는 **아무도 재지 못한다.** 그것이 색인을
고른 대가다.

| 슬러그 | 인용 | 무엇을 주장하는가 |
|---|---|---|
| **작업 규칙 · 협업 경계** |  | 무엇을 내가 정하고 무엇을 사용자에게 물어야 하는지 판단할 때. |
| `plan-says-it-before-you-call-it-a-decision` | 2 | '이건 사용자 결정이다'라고 적기 전에 계획서를 열어라 - 이미 명세돼 있으면 결정이 아니라 구현이 남은 것이다 |
| `focused-tests-not-full-suite` | 3 | Phase마다 전체 pytest 스위트를 돌리지 말 것 - 영향 반경만 돌리고, 전체는 계약 변경/묶음 마감에만 |
| `missing-dependency-is-not-a-blocker` | 5 | '테스트 Postgres 없음'을 두 번 차단으로 보고했는데 실제로는 docker run 한 줄이었다 |
| `demo-data-is-mine-to-author` | 4 | 시연 데이터는 사용자에게 물어보지 말고 내가 만들어서 넣는다 - 운영 정책처럼 보이는 문장(점검 기준 등)도 포함 |
| `whose-limit-is-this` | 8 | 상한을 볼 때 출처를 물어라 - API가 건 것인가 우리가 고른 것인가. API에게 직접 말하게 하는 방법은 과대값을 보내고 거절 메시지를 읽는 것이다 |
| `working-tree-is-not-mine-alone` | 5 | 다른 Claude 세션이 같은 작업 트리를 동시에 편집한다 - `git show HEAD:` 는 before 가 아니고, write/restore 하는 내 스크립트는 남의 미커밋 편집을 덮어쓴다 |
| `checkout-head-destroys-session-work` | 2 | git checkout HEAD -- <path> 로 스타일을 되돌리면 그 파일의 미커밋 세션 작업이 함께 사라진다. 유일한 흔적은 스위트 수. 회수처는 트랜스크립트 jsonl |
| **도구가 조용히 틀리는 자리** |  | Edit·grep·일괄 치환·파이프·heredoc·파일 쓰기를 쓰기 전에. |
| `grep-shaped-conclusions` | 58 | 열거 방식이 틀리면 결론이 통째로 틀린다 - '0건'과 '내 패턴이 못 찾음'을 구분하라 |
| `blind-bulk-replace` | 2 | 일괄 치환의 검색어·플레이스홀더는 본문에 이미 존재한다고 가정하라 - 한 세션에 같은 사고를 두 번 냈다 |
| `pipe-eats-the-exit-code` | 3 | `pytest · tail` 은 실패를 exit 0 으로 보고하고 진단까지 버린다 - 파이프라인의 상태값은 마지막 명령의 것이다 |
| `heredoc-eats-backslashes` | 2 | Bash 도구의 heredoc은 인용 구분자(<<'EOF')에서도 백슬래시를 한 겹 먹는다 - 문자열 안의 \\n 하나면 파이썬이 SyntaxError로 죽는다. 패치는 Write 도구로 쓰거나 chr(10)으로 조립하라. |
| `open-w-truncates-before-write` | 1 | open(p,'w') 는 write 가 실패해도 이미 파일을 비운다 - 추적 안 되는 파일이면 복구 경로가 git 이 아니라 트랜스크립트뿐이다 |
| `crlf-breaks-byte-level-anchors` | 1 | 파이썬 IO 가 양방향으로 개행을 바꾼다 - read_text 는 LF 로 정규화하고 write_text 는 Windows 에서 CRLF 로 되돌린다. 둘 다 git diff 에 안 보이고 바이트를 읽는 곳에서만 터진다 |
| `assembled-paths-erase-the-caller` | 5 | URL 을 변수 조각으로 조립하면 전체 경로 문자열이 소스 어디에도 없어, grep 도 AST 센서도 그 화면을 '호출자 아님' 으로 본다 |
| `mutation-instrument-lies` | 13 | 측정 도구가 네 가지 방식으로 조용히 틀린다(형태·경계·허용vs실재·고친 뒤 무력화) - 파서도 도구다 |
| `list-agreement-is-not-correctness` | 13 | 시크릿 목록 넷이 서로 완벽히 일치했는데 넷 다 같은 값으로 틀렸다 - 소비자에서 역추적해야 안다 |
| **초록이 거짓인 자리 · 센서 설계** |  | 테스트가 통과했는데 확신이 서지 않을 때, 그리고 새 센서를 쓸 때. |
| `red-gate-hides-defects` | 55 | 이미 실패 중인 게이트 뒤에는 아무도 못 본 두 번째 결함이 쌓인다 - 앞 단계가 막히면 뒷 단계는 검증된 적이 없다 |
| `refactor-blinds-the-sensor` | 24 | 코드를 옮기면 그 코드를 열거하던 센서가 조용히 좁아진다 - 실패 0건, 통과 0건 감소, 테스트 **개수**만 줄어든다. 이동은 삭제처럼 보이지 않는다 |
| `sensor-cannot-reach-across-the-boundary` | 14 | 주석이 이름을 댄 센서가 없었고, 있었어도 못 했다 - 목록은 TypeScript 인데 검사 대상은 Python 이었다. 센서는 양쪽에 닿는 언어에 세워라 |
| `sensor-fires-boundary-may-be-wrong` | 3 | 센서가 빨개지면 코드보다 먼저 '내가 그은 경계'를 의심하라 - 금지 목록은 손으로 적지 말고 도메인에서 파생시킨다 |
| `sync-list-cannot-count-itself` | 66 | '함께 고쳐야 할 곳' 을 열거한 주석은 스스로가 불완전하다 - 셋인데 둘만 적혀 있었고, 그 둘을 다 고치고도 깨졌다. 목록을 믿지 말고 소비자에서 역추적하라 |
| `prose-rule-is-not-a-guard` | 5 | conftest 머리말의 '동시 실행 금지'를 나도 알고 있었는데 겹쳤다 - 규칙을 아는 것은 규칙을 어길 수 있는 쪽이 내가 아닐 때 아무 소용이 없다 |
| `register-gaps-as-sensors` | 77 | 공백·의도된 부재·허용 목록을 문서가 아니라 센서로 등재하라 - 상태가 바뀔 때 문서 갱신이 강제된다 |
| `register-is-not-falsifiable` | 7 | 등재 대장의 산문 사유는 아무도 돌려 보지 않으므로 작문으로도 통과한다 - 네 묶음을 '못 돈다'고 등재했는데 넷 다 맨 체크아웃에서 초록이었다 |
| `control-must-call-the-real-predicate` | 3 | 대조가 판정을 손으로 다시 적으면 정본과 갈라진다 - env 파리티 센서가 `{"get","getenv"}` 를 손으로 적어 자기 파일이 선언한 헬퍼 셋을 못 봤다 |
| `empty-criteria-reads-as-pass` | 8 | 기준이 비면 부분집합 검사가 항상 True라 '판정 불가'가 '전부 통과'로 나온다 - 그리고 그 반대 극단(근거 없으면 거부)도 판단이 아니다 |
| `existence-check-is-not-correctness` | 26 | 링크·참조 검증이 '대상이 존재하는가'만 물으면 엉뚱한 대상을 가리켜도 통과한다 - 목적지가 맞는지까지 물어야 한다 |
| `assertion-shape-is-not-firing` | 1 | 단언의 모양으로 센 '공허 통과 방지 없는 센서 12개' 중 실제로 조용히 통과한 것은 셋뿐이었다 - 물어야 할 것은 모양이 아니라 열거를 비웠을 때 빨개지는가이고, 그것은 뮤테이션으로만 답한다 |
| `clipped-layout-passes-every-sensor` | 1 | 화면 밖으로 잘린 요소는 build·tsc·유닛·E2E 를 전부 통과한다 - Playwright 가 잘린 요소도 조작하기 때문이다. 좁은 폭 검증은 눈이 아니라 자손들의 right 좌표로 한다 |
| `empty-table-hides-a-false-green` | 8 | 비어 있는 표는 결함을 숨긴다 - 채우는 순간 파서와 화면이 다른 어휘로 말하고 있던 것이 드러났고, 그 테스트는 픽스처를 손으로 적어 초록이었다 |
| `fixture-guarantees-what-the-test-asserts` | 2 | cross-tenant 격리 테스트가 통과했는데, 격리한 것은 코드가 아니라 헬퍼가 만든 id 였다 - 픽스처가 보장하는 성질은 테스트가 아니다 |
| `graceful-degradation-hides-a-500` | 14 | e2e:live 가 40 passed 인데 서버가 296번 500 이었다 - 정문(/today)을 여는 spec 이 없었고, 화면은 조용히 저하 문구를 그렸다 |
| `zero-firings-looks-like-idle` | 33 | 주기 Job 이 '0건 처리' 를 보고할 때, 일이 없는 것과 입력을 만드는 코드가 없는 것이 같은 얼굴이다 |
| **검증이 증명하지 못하는 것** |  | 작업 완료를 선언하기 전에. 무엇을 재야 그 주장이 성립하는가. |
| `wiring-exists-vs-wiring-runs` | 39 | 웹 BFF 60경로가 백엔드에 전부 실재하고 E2E 31개가 그린인데, 그 배선은 한 번도 실행된 적이 없었다 - 전부 mock 분기로 단락하거나 API_URL 미설정 503에 걸려 저하 경로만 봤다. '테스트 수'가 아니라 '그 코드가 몇 번 실행됐나'를 세라 |
| `true-return-value-is-not-delivery` | 8 | 성공 반환값이 배달 증거가 아니다 - 비동기 큐 뒤의 실패는 True 뒤에서 일어난다. 계측은 실제 I/O를 하는 층 안쪽에 |
| `fakes-cannot-say-it-runs` | 14 | 대역만으로 초록인 컴포넌트는 '만들었다'까지고 '돈다'가 아니다 - 실 경로를 태우면 그 자리에서 벽 넷이 나왔고 하나는 내 단언이 틀린 것이었다 |
| `rendered-output-needs-human-eyes` | 4 | 산출물(캡처·차트·범례)을 눈으로 열어야만 보이는 결함이 있다 - 파일 사실·DOM 사실 센서는 '그림이 말하는 내용'을 검사하지 않는다 |
| `enumerating-state-cannot-see-the-door` | 1 | '추적 중인 것 전수'는 '들어올 수 있는 것'을 못 본다 - git ls-files 가 0건이라 안전해 보였고, git check-ignore 를 묻자 79MB+JWT 가 열려 있었다 |
| `same-terminal-value-two-paths` | 1 | 라이브 테스트가 통과했는데 사유가 틀렸다 - 근거 0건(모델 미호출)과 근거 1건(모델 호출)이 같은 종료 사유를 낸다 |
| `seam-verification-both-sides` | 11 | 접합부(seam)는 계약의 **양쪽**에 붙여봐야 검증된다 - fake·실 게이트웨이를 다 통과하고도 실제 소비자에 못 꽂히는 일이 PLAN_45에서 3층에 걸쳐 반복됐다 |
| `narrow-test-runs-hide-broken-doubles` | 19 | 호출 지점의 메서드 이름을 바꾸면 다른 디렉터리의 대역(fake)이 깨진다 - 기능별 좁은 실행은 그것을 못 본다 |
| `green-without-its-scope-is-not-evidence` | 1 | '전체 게이트'라 이름 붙은 실행이 실제로 무엇을 돌렸는지 말하지 않으면, 통과는 증거가 아니다 - `pnpm run verify` 가 test/harness 와 test/unit/deploy 만 돌아 test/security 의 빨강을 두 번 지나쳤고, 추적 전 파일은 `git ls-files` 기반 센서에 아예 보이지 않는다 |
| `service-role-fixture-skips-rls` | 2 | 실 DB 를 쓰는 통합테스트도 admin_conn_factory 면 RLS 층이 미실행이다 - 제품은 app 역할로 열리고 GUC 는 트랜잭션 로컬이라, 어댑터가 새 연결을 열면 0행이 오고 그 화면은 정상 상태와 글자 하나 다르지 않다 |
| `self-reported-progress-slips-one-step` | 13 | 자기신고 진척표는 인접한 사실로 한 칸 미끄러진다 - '게이트 해제'를 '기능 열람'으로, '셸 교체'를 '표면 이관'으로. 앞 절은 참이라 쓰는 사람도 못 느낀다 |
| **테스트 환경 · 주변 상태** |  | 테스트가 대량으로 실패하거나 같은 커밋이 기계마다 다른 결과를 낼 때. |
| `reused-dev-server-bypasses-the-guard` | 1 | 남겨 둔 dev 서버를 Playwright가 재사용해 72건이 제품 결함처럼 실패했다 - 설정의 방어는 'Playwright가 띄운 서버'만 지킨다 |
| `edits-during-a-running-suite` | 3 | 18분짜리 pytest 가 도는 동안 src/ 를 고쳤더니 readiness 2건이 실패했다 - 결함이 아니라 부모 프로세스의 lru_cache 된 digest 와 자식이 새로 계산한 digest 가 갈린 것. 증상이 내가 방금 고친 파일을 정확히 가리켜서 진짜처럼 보였다 |
| `executable-digest-pin-breaks-local` | 5 | 로컬에서 소스를 한 줄만 고쳐도 run 을 만드는 제품 동작이 전부 막힌다 - `model_versions` 의 `executable_digest` 는 시드 시점 해시인데 manifest 는 현재 트리에서 계산되고, 다시 시드해도 안 낫는다. 두 dev DB 다 리셋이 갱신하도록 고쳤다(2026-08-25) |
| `side-db-migrations-go-unapplied` | 1 | storeos_dev/live/qa 가 마이그레이션 9개 뒤처져 있었다 - 밀린 개수가 곧 '그 스위트를 며칠째 안 돌렸나'의 눈금이다 |
| `suite-writes-block-its-own-rerun` | 4 | 스위트가 자기 실행 중에 만든 상태가 다음 실행을 막는데, 그 증상이 전부 제품 결함처럼 생긴다 - 리허설 4자리 실측(2026-08-25). 처방은 시작 시 리셋이고, 지울 것과 남길 것은 시드가 쓰는 것과 같은 함수로 가른다 |
| `redesign-goes-stale-in-three-suites` | 6 | 공용 UI를 바꾸면 그 DOM을 이름으로 붙잡는 스위트가 전부 낡는다 - 손으로만 부르는 스위트는 영원히 조용하다. 실패 27건은 세 갈래(앱이 사실을 잃음 / 역할이 옮겨감 / spec이 틀림)이고 갈래마다 고칠 곳이 다르다 |
| `upsert-tests-half-the-code` | 15 | 한 값을 만드는 코드가 둘인데 테스트가 하나만 탄다 - upsert의 UPDATE 절, 목록/단건 질의 쌍. 필드명이 같아서 '검증했다'는 느낌은 똑같이 든다. 둘 다 뮤테이션이 살아남아서야 알았다 |
| `ambient-state-makes-local-green-lie` | 11 | 로컬 full run 초록 + CI 7건 실패 - 테스트 전제를 내가 예전에 수동으로 만들어 뒀었다(라이브러리가 런타임에 만드는 테이블) |
| `windows-loopback-splitbrain-20260718` | 3 | test_b 플레이크 최종 결론 - 주원인=uuid4가 PII 전화 휴리스틱에 ~0.3% 오탐(sense 무음 실패, hex 마스킹으로 수정). 로컬 추가 교란=같은 docker DB를 만지는 동시 pytest 세션 간섭(split-brain 아님) |
| **설계 결함의 모양** |  | 포트·라우트·상태 전이·인가 경계를 새로 설계하거나 고칠 때. |
| `readers-without-a-writer` | 60 | 인가 근거 행을 읽는 곳만 있고 만드는 곳이 없었다 - 고친 뒤에도 readers 가 요구하는 행의 '모양'이 달라 절반만 열렸다 |
| `one-field-two-questions` | 16 | 한 필드가 두 축에 함께 답하면, 두 축이 정당하게 갈리는 경로 하나만 통과 불가가 된다 - 검사 둘 다 개별로는 옳아 보인다 |
| `two-guards-cancel-each-other` | 12 | 승인 경계가 둘이면 앞의 것이 뒤의 것을 실행 못 하게 막아 교착이 된다 - 양쪽 다 자기 관점에서 참을 보고해 화면으로는 진단 불가 |
| `permanent-block-vs-transient-failure` | 10 | 영구 차단(기능 플래그 꺼짐·권한 없음)을 일시 장애로 접으면 '잠시 후 다시' 라는 거짓말이 나간다 - 로드 결과는 2상태가 아니라 3상태다 |
| `ui-capability-vs-backend-authority` | 14 | 화면이 표현한 능력과 백엔드 권한 계약이 어긋나면 렌더·타입체크·유닛이 전부 통과하고 **클릭할 때만** 실패한다. 안 쓰이던 라우트의 첫 소비자가 그 결함을 다 떠안는다 |
| `auto-provisioning-door-conflict` | 1 | 로그인 콜백이 자동으로 무언가를 만들면, 다른 결과를 원하는 모든 흐름과 싸운다 - 그리고 그 손상은 되돌릴 수 없을 수 있다 |
| `import-order-decides-the-cycle` | 3 | 순환 import 는 어느 모듈을 먼저 import 하느냐로 터지거나 안 터진다 - 유닛·mypy 둘 다 못 본다. 서브프로세스로 각 진입점을 '첫 import' 로 세워라 |
| `package-split-misses-the-patch-target` | 1 | 모듈을 패키지로 가르면 monkeypatch.setattr(모듈, '이름', ...) 이 조용히 빗나간다 - 정의가 하위 조각으로 옮겨 갔기 때문이고, 일부는 빨개지지만 일부는 초록인 채로 아무것도 검증하지 않는다 |
| `parser-discards-what-backend-sends` | 8 | 화면이 얇으면 백엔드를 의심하기 전에 파서를 봐라 - 배정 상세를 다 받아 놓고 length 하나만 남기고 버리고 있었다 |
| `hard-fail-default-needs-a-supplier` | 48 | 옵션 인자의 기본값이 '불건강/무해한 대역'이면 production이 그걸 조용히 채택한다 - 짝(선언↔공급)을 코드로 강제해야 한다 |
| `dotenv-two-sources` | 1 | Store OS의 .env는 파서가 셋이고 서로 다르게 읽는다 - Settings만 파일을 보고, 빈 값+꼬리주석은 절반이 주석을 값으로 읽는다 |
| `timezone-boundary-defects` | 32 | 서버 UTC × 매장 서울 - 하루 중 9시간만 틀리는 결함을 이 레포에서 여덟 번 찾았다. 낮에 확인하면 영원히 정상이다 |
| `clock-dependent-defects` | 3 | 시드는 UTC 날짜, 화면은 서울 날짜 - 하루 중 9시간만 어긋나는 결함. 그리고 verify()가 세는 대상이 화면이 읽는 대상과 달라 ✅가 무의미했다 |
| **모델 · 게이트웨이** |  | ModelGateway·프롬프트·구조화 출력을 만질 때. |
| `max-tokens-is-not-answer-length` | 6 | 분류용으로 정한 출력 상한 512가 문장 생성에도 걸려 1/3을 죽였다 - max_tokens는 답변 길이가 아니라 추론 토큰까지 합친 상한이라, 모델이 본문을 한 글자도 내기 전에 잘리고 결과는 오류가 아니라 빈 문자열이다 |
| `capability-mismatch-answers-confidently` | 4 | 모델이 못 하는 입력을 주면 오류가 아니라 자신 있는 오답이 온다 - 필드가 조용히 버려지기 때문 |
| **웹 표면 · 눈에 안 보이는 결함** |  | `web/` 을 고칠 때. 렌더링은 되는데 사람 눈에만 잘못 보이는 자리들이다. |
| `svg-title-is-an-invisible-user-surface` | 1 | SVG 스프라이트의 `<title>`은 스크린리더가 읽는 사용자 표면인데 눈에 안 보여 어휘 검토를 통째로 빠져나간다. 게다가 셸에 먼저 주입되므로 `getByText(...).first()`가 항상 그 hidden 노드를 집는다 |
| `overflow-hidden-eats-the-grid-track` | 1 | 스크롤 컨테이너(overflow:hidden)는 그리드/플렉스 트랙 계산에 내용을 못 실어, 트랙이 작게 잡히고 넘친 만큼을 스크롤바 없이 조용히 잘라 버린다. 모든 센서를 통과하고 화면에만 없다 |
| `static-route-shadows-dynamic` | 1 | 새 정적 라우트가 기존 동적 catch-all 표면을 조용히 가린다 - 빌드·타입·유닛 전부 통과하고 E2E만 잡는다 |
| `import-pulls-the-whole-file` | 7 | 상수 하나를 가져와도 그 파일의 서버 전용 의존이 통째로 클라이언트 번들에 끌려온다 - tsc·유닛·린트 전부 통과, 잡는 것은 production build뿐 |
| `stale-design-artifact-trap` | 1 | 디자인 산출물이 정책 결정보다 오래됐으면 그대로 구현하는 순간 폐기한 흐름이 되살아난다. 문구는 렌더에 성공하므로 렌더 테스트로 못 잡는다 - 문구 자체를 센서로 고정하라 |
| **인프라 · 배포** |  | GCP·Supabase·CI 시크릿을 다룰 때. |
| `github-free-tier-silent-walls` | 3 | 빈 값 시크릿은 조용히 저장된다 - 그리고 나는 그 원인을 구조 차이(environment 선언)로 두 번 오진했다. 대조군을 같은 것으로 재라 |
| `gcp-project-id-is-burned-on-delete` | 1 | GCP 프로젝트를 지우면 그 ID 는 30일 복구 기간이 지나도 재사용할 수 없다. 이름이 코드에 고정돼 있으면 삭제가 곧 파일 수정을 강제한다. |

합계 75종 · 인용 878건.
