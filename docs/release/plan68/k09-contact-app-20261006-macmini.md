# K09 실제 APP 게시·직원 본인 확인 — 2026-10-06T05:55:57.660555+00:00

점주가 실제 문의 범위를 검토·승인하면 기본 런타임의 정상 nonce 재개와 기본 aggregate worker가 직원 앱에 본문을 게시한다. 직원은 근무 달력에서 해당 공석을 열어 점주 요청을 확인하고 응답한다. 브라우저5는 05:53:38→05:53:55 UTC, 1pass/retries0/16.5s이며 점주 원 요청·동일 키 확인 재생·정확한 준비본·승인·APP 게시·직원 달력/본인 조회·가능 응답201/재조회, 타 직원403, 기존 확정 v8/본인 확인 기록 불변을 검증했다. 320/375/390 화면 증거를 보존했다. 등록한 고정 합성 모델은 배선 증거이며 실제 모델 품질 인수가 아니다.

불변 receipt와 실제 app_available 본문 저장은 한 트랜잭션이다. 게시 INSERT 시각을 commit 시각으로 오인하지 않도록 별도 후속 트랜잭션에서 이미 commit된 receipt를 관측한다. DB의 publication_xid/pg_visible_in_snapshot 검증으로 같은 트랜잭션·하위 트랜잭션 관측은 거부하며 이 보수적 관측 시각을 후속 문의 판단에 사용한다. 직원 GET은 본인에게 허용된 7필드만 읽으며 사람의 읽음·응답·확정 근무 확인을 자동 기록하지 않는다.

승인 당시 범위를 실행 직전에 다시 검증하고 공석/직원/phase별 최초1·후속1 카운터를 새 준비본으로 초기화할 수 없다. 실제 가능·질문·철회 응답은 후속 문의에서 제외한다. 실제 DB 시계·13초 precommit 지연·권한 변경·후속 관측 저장 실패·Case stop 경합을 검증했다. 효과가 commit된 뒤 장애는 outcome_unknown으로 보존한다. 실제 중지 요청은 이미 게시된 문의를 취소됐다고 표시하지 않고 NeedsTakeover로 전이하며, 실제 Case 잠금 경합과 두 정상 CAS 중 두 번째 실패의 전체 rollback을 확인했다. 부모 책임의 활성화·자동 재개·stop_epoch·완료까지 닫은 것은 아니다.

최종 동일 source 동결4265 digest `7c16b8267fcd457dcb22cece46c6dd5aefb1783434c847ea6dd7265fa2970a77`에 정적1982/mypy753, 관련280pass0skip, harness736pass2skip, whole web3319pass6skip/type0/lint0errors35knownwarn/mock7/mobile61/OpenAPI0, build0를 확인했다. 관련 native26은 부분집합이며 합산하지 않는다. 현재 literal verify:full 통과는 아직 없다. [정확한 인수](evidence/contact-app-20261006/qualification.json)와 [원문·실패·실행·소스 보존 지도](evidence/contact-app-20261006/retention-map.json)를 따른다.

브라우저1의 NULL guard fixture 실패, browser2 legacy 승인 라우트 착오, browser3 준비 수정 실패 뒤 시험을 시작한 실행 실수와 올바른 changed-body409, browser4 새로고침 뒤 접수 표시를 잘못 가정한 시험 실패도 보존했다. browser5는 저장된 원문·시각·키·준비본·run을 그대로 재사용하고 정상 확인 API200으로 같은 Case에 수렴함을 확인했다. 접수 결과를 새로고침 후 즉시 복원하는 UI 개선은 별도 미완료다. 미완료와 실제 접근 차단을 혼동하지 않으며 현재 파일·DB 접근 차단은 없다.

다음은 부모 책임/K07 직원 원천 재판단, 기존0063 직원 artifact payload DB privacy, legacy 접수 호환과 전체 M4/M5/M6이다. 전체49작업·21요구·M3+·LOCAL/PILOT/EXPAND 승격은 없으며 구현을 계속한다. push/PR/merge/배포·운영/실고객·실기기·외부 발송·음성 egress·새 실제 보안 권한·유료 서비스는 별도 승인 범위다.
