# Phase 1 WBS & 주차별 To-Do — PLAN_25

**2026-10-16 현재 포인터:** 사용자 지시로 [기존 R0~R5 계획](../release/plan71/AUTONOMOUS_REDESIGN_EXECUTION_20261015.md)의 구현을 계속합니다. R2 계약·변이와 R3-A 회신 조회·선정 저장의 원자성을 보완했습니다. 현재 후보·실제 trace·검사·미결은 [최신 공통 인계](../release/plan71/HANDOFF_next_agent_20261016.md)를 따릅니다. 아래 중지·진행 문구는 당시 이력입니다.

**2026-10-13 현재 포인터:** [공통 인계](../release/plan71/HANDOFF_next_agent_20261013.md)를 따릅니다. UI/UX 보완 후보 c6의 전체 검증 뒤 사용자가 PLAN71 전체 구현 완료 goal을 시작했습니다. 현재는 C04 native 도구 추적과 dossier 실제 생산·워커·원장 경계를 보완하고 비동기 추적·준비실 연결을 이어갑니다. 전체 71개 범위의 인수는 미결입니다.


**2026-10-11 최신 인계:** [공통 인계](../release/plan71/HANDOFF_next_agent_20261011.md)가 현재 기준입니다. 사용자가 2026-10-10 중지 뒤 재개를 지시했고, 병렬 흐름으로 PLAN70 Phase 8과 PLAN71 일부 과제·기능을 진행했습니다. 전체 제품 기능 64개와 기반 7개를 유지하고, 실제 완료 근거 없이 범위를 줄이거나 목표를 완료 처리하지 않습니다. 이전 중지·구현·Claude 인계 안내는 이력입니다.

**My Shop Manager · Phase 1(MVP) 실행 분할구조(WBS) + 13주 일정**

| 항목 | 내용 |
|---|---|
| 문서 | Phase 1 WBS + current live pointer; §3 weekly checklist is historical baseline, not live status |
| 상태 | Active WBS — local kernel GREEN, production rollout pending |
| 작성일 | 2026-06-17 |
| 범위 | PLAN_01·02·03·04·05·05B·06·27·28·29·34 plus Phase 1 overlays PLAN_35·36·37·38; current live status is the "다음 실행 작업" section and PLAN_00 §1.1 |
| 회의 반영 | [PLAN_24](./PLAN_24_meeting_20260617.md) (가중치/L1·파킹통장·API primary+월 보조 크롤링·동의·테스트베드) |
| 가정 | **개발 2 FTE(민수+태환)** + **비즈 1(동건, 비개발)**. 노력=이상 dev-day. 각 작업은 RED→GREEN→REFACTOR+품질게이트 포함. |

> **MVP 4개** = EXE-01(매뉴얼인증) · PEO-01(스케줄러) · MON-02(순마진) · MON-03(지원금). 세무(MON-01)·마케팅(GRO)은 Phase 2.
> 캘린더 재스케일: `주수 ≈ 총 critical-path / 개발 FTE`. 개발 1 FTE로 줄면 ~20주, 3으로 늘면 ~9주.

> **2026-10-03 설계 후속 계획:** [PLAN_68 자율형 운영 매니저](PLAN_68_agent_first_manager.md)와 68A/B/C에 M0~M6·48개 상세 작업을 작성했다. 계획 작성 이후 사용자 요청으로 구현을 시작했다. 현재 포인터와 실행 대장이 최신 상태이며 PLAN66/67의 실제 진척·출시 게이트는 별도로 유지한다.

## ▶ 다음 실행 작업 (현재 포인터 · Next Action)
> 구현 착수 agent가 "지금 무엇을 할지" 결정하는 **단일 라이브 포인터**. 작업 완료 시 이 섹션을 갱신한다. (절차·라우팅은 `AGENTS.md` "구현 실행: 상태 & 다음 작업".)

### ▶▶ 2026-10-03 — PLAN_68 자율형 운영 매니저 구현

사용자 구현 요청으로 전체 48개 기반 작업과 SMB/PLUS 확장 목표를 진행한다. [실행 대장](../release/plan68/implementation-status.json)이 상태·증거·미충족 gate를 소유한다. 개인 대화/처리·사건·책임 초안·판단/private publication·confirm/API에 이어 bounded ToolStrategy·private 정책·실 자료·해석/계획 producer/consumer를 부분 구현했다. 최신 범위는 [전체 TASK 계획의 답변·원자 게시](../release/plan68/manager-message-settlement-20261004.md)이다. 실제 frozen source/current policy로 input·preview를 재구성하고 개인 후보를 한 번 저장하며 새 소비자/reclaim에서 재사용한다. mgr01 artifact metadata에 결속한 최초 INTENT_DRAFT Decision/audit와 atomic draft/answer/message-DONE까지 연결했다. 실제 work-evidence/current projection의 human confirm과 Case/snapshot/metadata head, 처리 lease와 별도 검토 TTL·정상 terminal version advance까지 인수했다. worker의 claim/renew·원 request window/hash·canonical allocation/link crash 복구 첫 패스를 추가했다. 완료 해석→항목별 실제 work preparation/canonical plan 요청을 연결하고 mixed pending 항목을 명시했다. 전체 TASK의 completed result→정제 검토 답변/content·draft/Decision·message-DONE atomic publication과 commit 후 응답 손실 복구를 연결했다. 다음은 질문/미지원/책임/change/stop 및 다중/혼합 item 결과·실패 응답·전체 heartbeat/복구/default caller/sensor/admission이다. 이후 책임/wakeup/source/dispatch/완료/보고/개선·Muse UI/3D MyPAISO·voice 및 전체 [확장 인수](../release/plan68/expanded-acceptance-matrix.json)를 진행한다. PLAN66/67 및 GCP·Kakao·LAB·시크릿 보류, intake/전체 출시 gate는 유지한다.

### ▶▶ 공개 데모 작업 (2026-10-01) — PLAN_67

사용자 요청으로 설계·구현 계획과 독립 데모 앱은 저장소 밖의 `바탕화면/마이파이소 데모`에서 관리한다. [PLAN_67 외부 작업 안내](PLAN_67_public_demo.md)에서 정본으로 이동한다. **24/26 완료**: 대표·추가 체험과 기술 배포를 마쳤고, 단위 10·공개 E2E 9·타입·lint·build를 확인했다. 다음은 실제 수신처·승인 문안 확정 뒤 상담 인수(P5.4)와 최종 출시 게이트(P7.3)다. 기존 PLAN_66의 상용화 순서와 증거는 아래 포인터와 실행 대장에서 계속 관리한다.

### ▶▶ 갱신 (2026-09-11) — PLAN66 로컬 후속 구현

HQ 문서 재검토·후속 발행·두 매장 수행, GOV 승인 목록/바이트 검증 반환과 삭제 범위 보호,
기존 수기 판매량 API를 재사용하는 CSV 도구를 추가했다. 현재 묶음의 검증은
[후속 구현·증거](../release/plan66/local-continuation-20260911.md)를 따른다.
남은 실제 업체 형식·운영 환경·권리/상업/지원 결정은 그 문서의 작업별 목록과
[PLAN66 대장](../release/plan66/implementation-status.json)에 연결돼 있다.
아래 2026-09-09 포인터는 당시 출발점이며 구현된 caller를 다시 만들지 않는다.

### ▶▶ 갱신 (2026-09-09) — PLAN_66 프랜차이즈 B2B 상용화 보강 구현

**2026-09-10 정정:** 아래 진행 기록 이후 완료 판정 17개를 철회했다. 다음 작업의 우선순위는 [완료 주장 감사](../release/plan66/completion-claim-audit.md)의 실제 제품 경로 미연결·파기 효과·청구 caller 공백 보강이다. 국소 테스트 통과만으로 작업 완료를 선언하지 않는다.

[PLAN_66](PLAN_66_franchise_b2b_commercial_readiness.md)의 사용자 승인된 구현을 진행한다. 전체 45개 작업과 8개 출시 게이트의 현재 상태는 [실행 대장](../release/plan66/implementation-status.json)이 기록한다. QA/RUN/POS/IAM에 이어 BIL-03·BUD-02·POS-04의 local production path와 실 PostgreSQL 경계를 통합했다. 다음은 BIL-04·BUD-03·OBS-01/02·DEP 증거를 PLAN_66 §5.4 의존성에 따라 진행한다. 국소 GREEN을 실 PG·프로세스 재시작·인가·외부 운영 증거로 확대하되 외부 GCP 작업·시크릿 회전·LAB 사인오프의 기존 보류는 유지한다. 아래 과거 계획 완료 기록을 취소하지 않는다.

### ▶▶ 갱신 (2026-09-01) — **PLAN_61 워크플로 엔진: 엔진이 제품에서 실제로 돈다**

> 🔴 **이 포인터가 또 낡아 있었다.** 아래 2026-08-17 블록이 그대로였고, 그 사이 PLAN_54·57·
> 60·61 이 진행됐다. 바로 아래 블록이 *"이 포인터는 오래 2026-07-17 에 머물러 있었다"* 고
> 스스로 경고했던 것과 **같은 일이 다시 일어났다.** 4단계 절차를 그대로 따른 사람은 또
> 한 달 전 작업을 집게 된다. ⚠️ 아래 항목은 **내가 직접 한 PLAN_61 만** 적는다 — 나머지는
> 각 PLAN 의 §8 과 `PLAN_00 §1.1` 이 정본이다.

**✅ `PLAN_61` Phase 0~7·9 완료 · Phase 8 은 `8.5` 만 D-1 대기.** 운영 문서를 실행 가능한
선언으로 바꾸는 엔진이 섰고, `/tick` 이 결속 있는 run 을 그 엔진으로 보낸다. 기준 성숙도
**M0~M3** 가 1급 개념이라 **기준이 0인 매장도 M1 로 돈다**(단정은 M2 부터).

**✅ 그리고 제품이 그 run 을 실제로 만든다 (2026-09-01).** Phase 9 직후에는 *"부르면 간다"*
만 있고 *"부른다"* 가 없었다 — 결속을 실은 run 을 만드는 production 코드가 **0건**이라
엔진이 한 번도 안 돌았고, 그 상태는 화면상 *"에이전트가 볼 것이 없었다"* 와 같다.
`4.6` 이 만들어 둔 `automation_registry` 의 두 칸(`workflow_template_id`·`workflow_version`)
을 `run_factory._binding_from_cursor` 가 읽는다. 라이브 실측:
`authority=automation · pattern=P1 · needs_confirmation · model.turn=1`.

**🔴 사람 대기 (내가 정할 자리가 아니다)**

| 무엇 | 누구 | 무엇을 막나 |
|---|---|---|
| **D-1** 저작 화면 정보구조 | 기획(황동건) | `PLAN_61` 8.1·8.5 |
| **D-2** 법정 게이트 값(숙려·통지·유예 일수) | 가맹거래사 | 게이트 평가기 — 단 **지금은 게이트 자체가 0건**이라 비차단 |
| **D-3** 업종 기본값 카탈로그의 값 | 도메인 | 구조는 Phase 6 이 만들었다(빈 카탈로그면 M0 시작) |

**⚠️ 남은 공백 둘은 센서로 등재돼 있다** (`test/harness/test_work_engine_context_gaps.py`):
게이트 위반 평가기(**양끝이 다 없다** — 쓰는 쪽도 없고 행도 0건이라 오늘은 `violated=()`
가 참이다. 짝 센서가 어느 쪽이 먼저 와도 빨개지게 한다) · 승인 행 생산자(**안전한 방향** —
사람의 결정 없이 행을 만들지 않는 것이 이 레포의 가장 굵은 경계다).

**⚠️ 안 만든 것**: 어느 매장이 어떤 주기로 워크플로 자동화 행을 갖는가 — 업종별 기본
자동화 카탈로그는 `D-3` 과 같은 결의 **제품 판단**이다.

---

### ▶▶ 현재 포인터 (2026-08-17) — **막고 있는 것은 화면 앞이 아니라 그 아래 한 겹이다**

> 🔴 이 포인터는 오래 아래 2026-07-17 블록에 머물러 있었고, 그 사이 진행된 **PLAN_47·48·49
> (온보딩·D10·마이파이소 프론트)가 여기에도 `PLAN_00 §1.1` 에도 없었다.** 4단계를 그대로
> 따른 사람은 한 달 전 작업을 집게 돼 있었다 — 2026-08-17 진단에서 드러나 함께 고쳤다.

**✅ 방금 닫힌 것(2026-08-17)**: `PLAN_49 M6` 전량 — 플래그 배포 배선(M6.1) · 저하 경로
3신호(M6.2) · brand-sprite 오탐(M6.3) · catch-all 허용목록(M6.4, **실 경로 주입 1건 차단**).
배포하면 라우트 32개가 조용히 잠기던 문제가 해소됐다.

**✅ 방금 닫힌 것 2 (2026-08-17)**: `PLAN_49 M3 설정군` — W-SET·W-STORES·W-CONSENT·
W-POLICY·W-BILLING 5화면 구현(실 PG·실 FastAPI 로 철회 왕복까지 확인). W-MEMBERS 는
백엔드 명부 부재로 **사유·해제조건을 말하는 화면**으로 뒀다. 그 과정에서 기존 결함 2건
발견·수정(점주에게 영원히 빈 목록 · 100% 실패하는 철회 버튼).

**✅ 방금 닫힌 것 3 (2026-08-17)**: `PLAN_49 M4 기능 5+ 화면` — F05~F10 상세 6화면 +
`/store` 진입 링크. **M2 Exit *"마진 열람 완주"* 가 도달 가능해졌다**(D-2 해소, 실 PG 관통).
결함 원장 **D-1~D-7 전량 해소**. 점주 웹 화면 **19/23**.

**✅ 방금 닫힌 것 4 (2026-08-17)**: **착수 가능한 화면 전량.** 직원 3장(`F3a`·`F3b`·`F3c`)
+ `B0` 진입 분기 · `E0` 매장 스위처 · `G2` 오류 바운더리 · `B1a` 동의 · `C7a` 업장 상세 ·
`E5f` 계정. `C3` 은 **짓지 않는 것이 결론**이다(선택지가 하나뿐인 선택 화면 — `SPEC` §7.8).
화면 인벤토리 **✅34 · 🟡5 · ⬜9**.
~~그중 🟢(지금 착수 가능) 0장~~ → 🔴 **정정(같은 날 오후 진단)**: `G3` 은 백엔드가 이미
있으므로 **🟢 1장**이다. 그리고 ✅ 34장 중 `F1`·`F2`·`F3a`·`F3b`·`F3c` 는 **코드가 옳다**는
뜻이지 **직원이 쓸 수 있다**는 뜻이 아니었다 — 아래 #0 참조.

**그 과정에서 나온 결함 6건** — 전부 렌더 성공·테스트 통과 상태로 살아 있었다:

| 결함 | 증상 |
|---|---|
| 🔴 **가입자에게 멤버십을 주는 코드가 없었다** | `src/` 가 `tenant_memberships` 를 16곳에서 읽고 **0곳에서 쓴다.** 유일한 writer 가 배포 이미지에 없는 시드 스크립트 → 신규 가입자는 설정·동의·근태·브리핑이 **전부 403** |
| 403 에 *"잠시 후 다시 시도"* | `unavailable` 한 덩어리. 기능 5+ **여섯 화면 전부** |
| `stores[0]` 하드코딩 5곳 | 다점포 점주가 2호점을 영원히 못 본다 |
| 보드가 `STORE_FAILED_RETRYABLE` 을 지도 상태로 위장 | 확정 실패가 "위치 확정"으로 보인다 |
| 동의 목적 라벨 누락 | `E5c` 가 `service_terms` 코드를 그대로 노출 |
| 후보 `origin` 미표시 | 확정은 사용자 액션인데 판단 근거가 화면에 없었다 |

**🔴 2026-08-17 오후 — 잔여 전수 진단(subagent 6갈래)이 이 목록을 갈아치웠다.**
전수 근거: **`docs/audits/AUDIT_remaining_plan_20260817.md`**. Langfuse(`PLAN_51`·`PLAN_29`
잔여)는 병렬 세션 소유라 진단에서 제외했다.

**지금 할 것**: 아래 5가지가 아니라 **그보다 한 겹 아래에 있는 것**이 먼저다.

> ✅ **막고 있던 결정 6건은 2026-08-17 전부 확정됐다**(태환). 정본 =
> `AUDIT_remaining_plan_20260817.md` **§0.5 결정 기록**. 요약:
> **Owner = 테넌트 전 매장 · 매장 지정은 매니저/직원용 · Group 층 보류(3단으로 간다) ·
> 사고접수 켠다 · 초대는 수락만 · 직원에겐 "근무표 구성 중" 표시 후 확정 시 알림 ·
> 가게 양도 보류.** 이제 #0 은 결정 대기가 아니라 **구현**이다.

| # | 무엇 | 여는 것 |
|---|---|---|
| ~~0~~ | ✅ **매장 범위 멤버십 writer** — 점주(`19dd58d`) + **직원 초대**(F0). RED 는 둘 다 소비자 쪽 | ✅ F그룹 전체 + 점주 매장 화면 |
| ~~1~~ | ✅ `G3` 화면 배선 (`/support` · `/work/support`) — 백엔드는 이미 GREEN 이었다 | ✅ `G3` |
| ~~5~~ | ✅ 초대 백엔드 + 화면 + **로그인 갈래** — [R3] 은 수락만으로 확정(D-D) | ✅ `F0` |
| ~~3~~ | ✅ `PLAN_50` Phase 2·4 완료 · Phase 3 접수 경로 완료 | ✅ `F4` |
| ~~4~~ | ✅ `GET /v1/schedules/me` 신설 + 화면 | ✅ `F3` |
| ~~7~~ | ✅ 알림 수신 저장소 **5겹** | ✅ `E5e` |
| **2** | §9 release 게이트 재라벨 or 실검증 교체 (소유자 확인 선행) | 배포 안전성에 대한 정확한 신뢰 |
| **6** | OKF 적재 경로 원상복구 — **3겹 중 2겹 해소**(아래), 남은 1겹은 A10 설계 결정 | 지식플레인 회귀 |
| ~~9~~ | ✅ **카카오 알림 채널 정책 계층**(감사 §5) — 사람 대기 뒤에 숨어 있던 코드 대기 | 심사 통과 시 `send()` 본문만 |

**✅ 2026-08-18 — #9 종료.** `PLAN_37 §3` 의 파일럿 범위(*근무·출퇴근·업무지시만 카카오*)를
코드로 표현한 곳이 `src/` 에 0건이었다. 무해해 보였던 이유는 **막고 있던 것이 정책이 아니라
미구현**이었기 때문이다 — 심사가 끝나 `send()` 가 채워지는 날이 곧 결함 노출일이 된다.
`src/domain/services/notification_channel_policy.py`(순수 도메인) 신설, 게이트를
`NotImplementedError` **앞**에 뒀다(순서가 요점이라 뮤테이션 3종으로 확인).
🔴 규칙을 실제 어휘에 대보니 **`incident_opened`(사고)가 파일럿 밖**인데 저장 `CHECK` 와
`E5e` 화면은 사고 알림의 카카오 토글을 허용하고 있었다. ⚠️ 배선은 여전히 0건이며 그 공백을
AST 센서로 등재했다 — 배선하는 사람에게 *발신 지점이 `message["topic"]` 을 실어야 한다*고
말한다(안 실으면 fail-closed 라 전량 거부).

**✅ 2026-08-18 — #6 의 2/3.** 적재 경로가 죽은 이유는 감사가 적은 *"run context 공급자
부재"* 하나가 아니라 **세 겹**이었다. ① 공급자 0건 → `build_okf_ingest_run_context` 신설 +
`build_okf_ingest_adapter` 기본 경로가 그것을 부르게(뮤테이션으로 확인). ② **전역 코퍼스는
임베딩 자체가 불가능했다** — `embedding_tenant_id` 가 truthy 여야 하는데 전역 쓰기는
`tenant=''` 라 `_embed_vec` 가 `ValueError`. 한 필드가 *누가 내는가*와 *누구 것인가*에 함께
답하고 있었고, **쓰기 경로에서만** 갈랐다(검색은 안 연다 — 거기서 `''` 는 "테넌트 미상"이다).
③ 남은 한 겹은 배선이 아니라 **개념**이다: 정책 스냅샷은 capability 로 위임 정책을
컴파일하는데 플랫폼 인입은 테넌트 기능이 아니라 카탈로그에 넣을 `feature_ids`·`sensor_key`
가 없다. 🔴 **게다가 카탈로그 한 줄로도 끝나지 않는다**(실측) — 예산 원장이 `graph_runs`
행을 `FOR UPDATE` 로 잡고 **살아 있는 리스**를 요구해서, 다 갖춘 `RunContext` 로도
`run budget ledger unavailable` 이 난다. **인입은 어댑터를 조립하는 일이 아니라 run 이 되는
일이다.** ⚠️ 그래서 ① 도 성격을 정정한다 — `build_okf_ingest_run_context` 는 **A10 을 향한
발판이지 완성된 조각이 아니다.** 공백은 센서 둘로 등재했다
(`test/unit/okf/test_ingest_run_context.py`).
진입점 `scripts/workers/run_law_ingest.py` 는 만들어 뒀다(0조문=실패로 센다 — 법령은 정적이라
0 을 성공으로 세면 잡이 자기 실패를 숨긴다). 🔴 **전14법령 적재는 ③ 이후다.**

**🔴 2026-08-19 — #6 은 종료가 아니다. 내가 몇 시간 전 여기에 "종료(3/3)" 라고 적었고 틀렸다.**

로컬에서 `scripts/workers/run_law_ingest.py` 를 실제로 돌려 보고서야 드러났다:

    코퍼스 인입 capability 'okf_ingest' 가 canonical 카탈로그에 없습니다.
    정책 스냅샷은 capability 로 위임 정책을 컴파일하므로 다른 capability 를 빌려 쓸 수 없습니다.

**결정 ⓑ 는 예산(`graph_runs`)을, (c) 는 회계 주체를 풀었다. 그런데 ③ 의 벽은 그 둘이
아니라 *정책 스냅샷* 이다** — `build_okf_ingest_run_context` 가 위임 정책 컴파일을 위해
카탈로그 capability 를 요구한다. 그 요구는 손대지 않았으므로 그대로 서 있다.

⚠️ **같은 벽이 내가 만든 인입 워커에도 걸린다**(실측): `build_okf_ingest_callbacks` 가
`None` 을 돌려주고 진입점은 *"인입 콜백 미조립"* 으로 exit 2 한다.

🔴 **왜 못 봤나 — 임베딩을 부르지 않는 조각들만 검증했다.** 업로드·큐·drain 루프·handler 는
전부 실제로 돈다(실 PG·실 kp-db·실 워커 이미지). 그런데 그것들은 **모델을 부르지 않는다.**
handler 테스트는 파서를 대역으로 갈고, 컨테이너 검증은 결정적 가짜 임베더를 썼다 — 비용을
안 쓰려고 그렇게 한 것인데, 그 선택이 **정확히 그 벽만 비켜 갔다.**
`test_the_worker_callbacks_fail_closed_without_a_run_context` 는 run context 를 monkeypatch
하므로 실 빌더를 한 번도 타지 않았다([[self-reported-progress-slips-one-step]]).

**⬜ 남은 것 = ③ 그대로.** 카탈로그에 비-기능 인입 종을 넣을지는 여전히 **설계 결정**이며,
`test_the_worker_is_blocked_by_accounting_not_by_gcp` 가 지키는 전제와 정면으로 맞물린다
(그 센서는 *"(c) 는 capability 를 만들지 않는 선택"* 이라고 적혀 있다). 즉 이것을 열려면
그 센서와 결정 (c) 의 해석을 함께 다시 봐야 한다 — 조용히 카탈로그에 한 줄 더하는 일이 아니다.

**아래는 그때 함께 만든 것들이며 그 자체로는 유효하다:**

③ 이 요구하던 것은 *"인입이 run 이 되는 일"* 이었다. 그것을 만들지 않고 **회계 주체를 바꿔**
풀었다 — 결정 ⓑ(플랫폼 원장: `graph_runs` 를 요구하지 않는다) + 사용자 결정 (c)(가공비는
회사가 부담하고 남용은 **매장별 보유량 상한**이 막는다). 즉 카탈로그에 인입 종을 만들지
**않는** 선택이며, 그 전제를 센서가 지킨다
(`test_the_worker_is_blocked_by_accounting_not_by_gcp` — 카탈로그에 인입 종이 생기면 발화).

그 위에 **업로드→인입→파기 전 구간**을 이었다:

| 조각 | 상태 |
|---|---|
| 업로드 표면(`POST /v1/knowledge/documents`) | ✅ 플래그 `KNOWLEDGE_CORPUS_UPLOAD` 뒤 · 운영 자세 ON |
| 검증 | ✅ MIME/크기/매직바이트/중복 + **매크로 스캔** · 보유량 상한 · **흐름 상한(429)** |
| enqueue → drain 루프 | ✅ 실패 2갈래(재시도/종단), 실 PG 검증 |
| handler(LightRAG) | ✅ 실 워커 이미지 + 실 kp-db 왕복 확인 |
| 파기 왕복 | ✅ 인덱스 소멸까지 실증(모델 호출 0회) |

🔴 그 과정에서 **인가 결함 1건**을 만들고 고쳤다 — `storeId` 를 **생략하면** 매장 범위 검사에
도달조차 하지 않아 store_mgr 가 테넌트 전역 문서를 올릴 수 있었다. 없는 값은 검사를 부르지
않는다.

⬜ **전14법령 대량적재는 이제 코드가 아니라 자격증명 대기다** — `scripts/workers/run_law_ingest.py`
는 `LAW_OC`(법제처 Open API 식별자)를 요구하고 그것은 아직 없다. ⚠️ *"③ 이후"* 라는
위 문장은 이제 **틀렸다**: 막는 것은 설계가 아니라 키 하나다.

⬜ **MinerU 실 PDF 파싱만 미검증** — HF 모델 다운로드가 런타임에 필요하고, 그것은 우리
코드가 아니라 서드파티 동작이다. *"검증 불가"* 가 아니라 **"안 했다"** 로 적는다.

**✅ 2026-08-17 저녁 — #0·#1·#5 종료.** 화면 인벤토리 **✅36 · 🟡5 · ⬜7**.
🔴 **이 수치는 낡았다 — 정본은 `docs/specs/SPEC_화면_배선.md` §4 다**(2026-08-19 확인).
하루 뒤 SPEC 이 갱신되며 **48장 = ✅40 · 🟡압축4 · ⏸️보류2 · ❌삭제2** 가 됐고, 거기 명시된
결론은 ***"아직 안 만든 것은 0장"*** 이다. 🟡 4장(`C3`·`C6`·`C6b`·`C8`)은 미완이 아니라
설계상 `/onboarding` 안에 압축된 것이다.
⚠️ **같은 것을 두 문서가 세면 한쪽만 갱신된다.** 여기 수치는 그때의 기록으로 남기되,
"남은 화면" 을 판단할 때는 **SPEC 을 열어라** — 이 줄을 근거로 이미 한 번 잘못 답했다.
그 과정에서 **인접 결함 1건**을 함께 열었다: `staff.hire_date` 가 **컬럼도 리더도 없었다.**
도메인(`StaffRegistration.hire_date`)은 들고 있는데 `register_staff` 의 행 dict 이 버리고,
DB 에서 `StaffProfile` 을 만드는 **세 곳 전부**가 그 값을 싣지 않아 항상 `None` 이었다 →
`run_labor_eligibility` 가 *"입사일 미상"* 으로 **전원 언제나** fail-closed. 안전한 실패라
오류로 보이지 않아 아무도 못 봤다. 컬럼·리더·수집(D-G)을 함께 열고 AST 센서로 고정했다
(`test/unit/api/test_staff_profile_completeness.py`).

**#0 이 맨 앞인 이유 — 2026-08-17 오전 수정의 나머지 절반이다.**
그때 `tenant_memberships` writer 0건을 고치고 "제품이 열린다" 고 적었다. 그 RED 는
`GET /v1/control/consents` 403→200 이었는데 그것은 **테넌트** 범위만 탄다. 제품 화면
대부분이 요구하는 것은 **매장** 범위이고, 유일한 writer 는 `store_id = NULL` 을 넣는다
(`onboarding.py:867`). `authz.active_membership_store_ids` 가 NULL 행을 목록에서 **제외**하고
`owner` 는 기본 tenant-wide role 이 아니므로, `require_store_in_scope` 6곳 중 5곳과
`_require_active_store_member` 11곳이 **점주에게도 거부**된다. `staff` 는 행 자체가 없다
(`_PROVISIONED_ROLE = "owner"` 하드코딩). 그래서 ✅ 로 센 `F1`·`F2`·`F3a`·`F3b`·`F3c` 를
**실사용자는 아직 못 쓴다.**
못 본 이유: `test/` 가 이 행을 **141곳에서 손으로 심는데 대부분 `store_id` 를 실어서** 심는다
(`test_margin_api_pg.py:50-53`). 생산자엔 없고 소비자엔 항상 있으니 **이음매만 무검증**이다.

**진단이 뒤집은 사실 3건** (계획서가 틀렸던 것):
- `G3` 문의 백엔드를 "없음" 으로 적었으나 **2026-07-13 부터 실재**(`/v1/inquiries`). 화면
  배선만 남았다 — 🟠 이 아니라 🟢.
- EXE-01 사진을 "도메인 지원, 잔여=UX" 로 적었으나 `requires_photo` 가 `src/`·`test/` 통틀어
  **0건**. 도메인부터 전부 신규다.
- BFF 무검증 "26개" 는 **과대추정**(안전 방향). 전수 57개 확인 결과 catch-all 10개는 전부
  안전 패턴이고 실질 잔여는 **4개**(`actions`·`inquiries`·`approvals`·`consents`), 확인된
  SSRF·경로주입은 **0건**이다.

**그 뒤 후속**: `production` environment 변수 실주입(PLAN_34) · OKF 업로드 API·워커 배포 정의
(HTTP 에 양방향 모두 미배선) · 카카오 정책 계층(심사와 **병행** 착수 가능).

**마이파이소 실측 진척**(2026-08-17, subagent 5종 독립 진단): 백엔드 claim 17/17 사실 ·
화면 9/23 · 셸 이관 10/37 · 배선 실관통 검증 1/53. 🔒 **이 네 숫자를 평균 내지 마라** —
사용자는 화면으로만 제품을 만난다.

---

**현재 상태(2026-07-17)**: **Phase 1 backend kernel + PLAN_39 M0.1~M6 production code path 구현 완료, PLAN_40 WP0~WP3 local GREEN** — canonical capability catalog, server-only proactive frozen run, ManagerCase domain/PG CAS·RLS에 이어 `/v1/manager` briefing API/RBAC·delegation versioned policy/CAS/replay·F01/F02 live projection이 GREEN으로 닫혔다. 기존 frozen runtime artifact/identity, NVIDIA ModelGateway·durable budget, policy-bound real tool/HITL/outbox, active trajectory/golden canary, bounded LangChain inner agent, soft memory, MON-03 Deep Agents, reviewed MCP와 approved-outbox remote sandbox 배선은 유지한다.

**측정 근거(2026-08-29 clean full run · 당일 5차)**: 백엔드 `pytest` **5579 passed / 67 skipped / 0 failed** (18m36s, `storeos` 테스트 Postgres 기동). 🔴 **직전 실행(5538 passed / 2 failed)은 clean 이 아니다** — 스위트가 도는 중에 `src/` 를 고쳤고, `current_executable_digest()` 가 `lru_cache` 라 **부모가 캐시한 digest 와 조립 탐침 자식이 새로 계산한 digest** 가 갈렸다(`readiness/test_prod_assembly.py` 2건). 트리를 고정하고 다시 돌린 것이 위 숫자다([[edits-during-a-running-suite]]). `ruff check` · `ruff format --check` (src·test·scripts **1,283파일**) · `mypy src` (**469파일**) 전부 clean. 웹: `pnpm typecheck` 0 errors · `pnpm --dir web test:unit` **2096 passed / 5 skipped** · `node --test web/lib/e2e-mock.test.mjs` **7 passed**. 웹 E2E `pnpm run e2e:test` **227 passed** (1.4m) — ⚠️ 첫 시도는 `E2E_TEST_SECRET`·`E2E_USER_EMAIL` 미설정으로 `auth.setup` 이 죽어 **225건이 실행조차 되지 않았다**([[red-gate-hides-defects]]); 그 실행은 세지 않는다. 웹 실 백엔드 E2E `pnpm run e2e:live` **41 passed** (1.9m, 실 Postgres `storeos_live`). 🔴 그 41 중 마지막 1건(`12-briefing`)은 **이번에 새로 만든 것**이다 — 그전에는 브리핑이 296번 500 을 내는 동안 스위트가 40 passed 였다([[graceful-degradation-hides-a-500]]). ⚠️ 이 수치는 **로컬 게이트**이며 hosted rollout 완료를 뜻하지 않는다(§ 사람 개입 필요 참조).

> 🔒 **직전 기록(2026-07-17)은 2290 passed 였다.** 한 줄로 갱신하는 대신 남겨 적는 이유는, 그 수치가 13개월치가 아니라 **6주치** 차이라는 것이 스위트 성장 속도의 근거이기 때문이다.
> ⚠️ 그리고 그 사이 이 줄이 갱신되지 않았다 — 측정 근거가 낡으면 *"전부 통과했다"* 가 **언제의 전부인지** 알 수 없어진다.

**다음 순서**:
1. *(완료)* ~~Sprint 0 Tier 0.5 계약~~ · ~~P0 게이트 PLAN_27 Tasks 1–5~~ · ~~W1 Foundation PLAN_01~~ · ~~W2 드라이버 PLAN_02~~ · ~~MVP capability 4종(03·04·05·05B) seam GREEN~~.
2. *(완료)* ~~포트 freeze 사인오프(민수+태환) → `ports.py` ↔ SPEC 코드블록 동기화([PLAN_31 §5.3·§8]).~~
3. *(완료)* **PLAN_06/28/29 크로스커팅 활성 RED GREEN 전환** — readiness manifest/runbook seam, PLAN_29 observability entries, eval sampling/retention, agent trace spans, connector credential, tenant trace isolation, privacy/quality gates 모두 active tests GREEN(2026-06-25). `pytest -m awaiting_impl --collect-only`는 활성 수집 0개.
4. *(완료)* **PLAN_34 로컬 배포 readiness materialization** — `/healthz`·`/readyz`·graceful drain·`/tick` claim 멱등·checkpoint rollback 호환·시크릿 비-bake·service_role 경로 분리 active tests GREEN(2026-06-25).
5. *(완료)* **실 어댑터/composition-root walking skeleton** — State Plane 실어댑터, `/tick` DB-as-queue, 실 LangGraph GraphDriver, durable HITL(PostgresSaver), OKF AGE+pgvector, OTel/LangSmith env-gated exporter, MON-02·MON-03·EXE-01·PEO-01 실 PG end-to-end, PEO-02/LAB-01 backend loop GREEN.
6. *(완료)* **PLAN_39 M0.1/PR-01** — RuntimeIdentity + full PolicySnapshot 원자 저장·복원, live policy fallback 0.
7. *(완료)* **PLAN_39 M0.1~M6 implementation** — 각 단계 active composition·migration·security/integration/E2E 센서 materialize.
8. **현재 구현 트랙** — *(완료)* PLAN_40 WP0 보수적 G0/G1, WP1 canonical catalog, WP2 proactive frozen run, WP3-A ManagerCase domain/PG, **WP3-B** manager briefing API/RBAC·delegation versioned policy/CAS·replay·F01/F02 live projection. **현재는 WP4** — F02/F04/F06 제품화 lane.
   - ✅ **WP3-B 잔여 증거 해소(2026-07-17)**: PLAN_40C §173·PLAN_40F §266 대표 RED `e2e/tests/owner-briefing.spec.ts` 작성 완료(계획서 `e2e/specs/owner-briefing.md`, F01-P1 수용 기준 4종 + `/hq` smoke). E2E 배선 공백 2건(테스트 세션 accessToken·서버측 briefing fixture 훅) 동반 해소, WP3-B 표면 전환에 맞춘 기존 spec 3종 단언 갱신. 웹 E2E 전체 **17 passed**.
   - WP4 실제 진척(2026-07-17, 코드 확인): **WP4-A F02**는 version-frozen operation session domain/API/migration 0062/테스트 4종 + daily status read model(`GET /v1/operations/daily-status`, freshness 라벨) GREEN. **WP4-C F06**은 grant dossier domain/API + migration 0060 + question room(`grant_dossier_questions/answers`)·manual submission attestation GREEN. **WP4-B F04**는 백엔드 GREEN(2026-07-17 재실사 — correction append-only 생성/조회/decision/dispute/withdraw + exceptions inbox + payroll close projection + Ed25519 fail-closed가 `operations.py`에 구현, `test_employee_operations_api_pg.py`·`test_plan40_local_feature_loops.py::test_f04`·`test_employee_labor_subject_scope.py` 커버; `/labor`는 live 표면). web Playwright correction review flow도 완료(2026-07-18 — `/labor`에 `LaborCorrectionSection`(예외 inbox·A2 결정) 신설 + `e2e/tests/labor-correction.spec.ts` 3시나리오, 웹 E2E 20 passed). F04 잔여=F04-P5 알림(카카오 게이트, 👤)뿐.
9. **병렬 사람/rollout 트랙** — fresh readiness manifest가 차단한 LAB-01 독립 노무 검수 2건과 protected GitHub `production` environment의 GCP WIF/Cloud Run/Scheduler/Supabase/secret/MCP/sandbox endpoint·실 tenant baseline을 입력해 `backend-deploy.yml` 증거를 확보한다. 구현 트랙이 이 gate를 임의 해제하지 않는다.
10. **병렬/후속 잔여** — ~~PLAN_38 F-J rollback/orphan evidence closeout~~(✅ 2026-07-17), OKF A7/A10·전14법령 적재, 카카오/POS/Google/supplier 외부 계약·credential. **PLAN_42 customer case·PLAN_43 incident는 domain/use case/API/repository와 unit·integration·security 테스트가 이미 GREEN이며 `main.py`에 mount됐다**(레지스터 갱신 2026-07-17) — 잔여는 외부 write 해제에 필요한 credential/vendor/legal과 PLAN_43 reviewed runbook·forbidden-action 사람 검토다.
11. **코드 위생 잔여(2026-07-17 발견 → 2026-08-15 재실사)** — 4건 중 **3건은 이미 해소**됐다. 재실사 없이 착수하면 없는 결함을 쫓게 되므로 결과를 남긴다.
   - ✅ ① *(해소)* 주입 clock 혼용 — `internal_operations.py`에 남은 `datetime.now(UTC)`는 **한 곳**이고 그것은 주입 clock의 **기본값**(`clock or (lambda: datetime.now(UTC))`)이다. 보고된 1009·1177·1249는 현재 코드에 없다.
   - ✅ ② *(무효)* `prepared_decision_resolver` fail-open — 해당 심볼이 `src/` 전체에 **0건**이다. PLAN_44의 에이전트 층 제거와 함께 사라졌다.
   - ✅ ③ *(해소)* env-parity 센서 사각지대 — `test/harness/test_env_key_parity.py`가 env를 읽는 **래퍼 함수를 인식**해 호출부의 키를 해석한다(파일 docstring에 `_bounded_int_env` 예시가 명시). `DEEPSEEK_TIMEOUT_S`·`GOLDEN_EVAL_MAX_CASES` 모두 `.env.example`에 등재돼 있고 센서 GREEN.
   - ✅ ④ *(무효 — 2026-08-15 정정)* outbox `outcome_unknown` 라벨. 처음엔 "두 상태를 뭉개고 재시도하면 중복 발송"이라고 적었으나 **코드와 계약을 확인하니 틀렸다**. 정정 근거 셋:
     - **의미가 이미 정의돼 있다.** `0070_outbox_result_evidence.sql`: *"`outcome_unknown` means exactly one thing: we have **no evidence** of the provider outcome."* `receipt_ref`가 빈 값이면 **증거 참조가 없는 것**이므로 이 정의상 정확히 `outcome_unknown`이다 — 뭉갠 것이 아니다.
     - **`completed`로 부를 수 없다.** `aggregate_saga.finish_step`이 `completed`에 `receipt_ref`를 강제한다(`raise ValueError`). 증거 없는 성공을 만들지 못하게 막는 장치다.
     - **재시도되지 않는다.** `0057`의 트리거가 `outcome_unknown`을 **terminal·immutable**로 강제하고(전이 시 예외), claim은 `pending`/`failed`만 집는다. 따라서 **중복 발송 시나리오는 존재하지 않는다.**

     남는 것은 관측 뉘앙스뿐이고("한 번도 몰랐다" vs "돌아왔는데 영수증이 없다"), 그것도 위 정의상 같은 부류다. **착수할 결함이 아니다.**

**완료 기준(M1)**: ✅ 충족(2026-06-25) — 포트 계약 동결 + `pytest -m "not awaiting_impl"` green + `ports.py` ↔ SPEC 코드블록 동기화([PLAN_31 §5.3·§8]).

### 사람 개입 필요 (2026-06-25)

아래 항목은 구현자가 임의로 확정하지 않는다. 구현은 fake/contract seam까지 진행하되, 실제 운영값·법무값·배포값은 사람 확인 후 반영한다.

| 항목 | 연결 작업 | 필요한 확인 | 구현 처리 |
|---|---|---|---|
| 가격 숫자 최종 승인 | C4, W7.5 | founder sign-off | cost model은 공식/구조만 유지, 숫자는 승인 후 고정 |
| 개인정보보호법 입력 | W0.4, W7.1 | 직원 동의, 목적 제한, retention/redaction 정책 | PII matrix skeleton과 테스트는 선작성, 정책값은 승인 후 반영 |
| 노무/세무 검토 | W0.5, Phase 2 MON-01 | ✅ 노무사법 검토 완료(2026-06-25) — LAB-01(PLAN_36) 게이트 해제. 세무(MON-01)는 Phase 2 착수 전 법무 확인(비차단) | 노무 파일럿 노출 가능, 세무는 Phase 2 gate 유지 |
| 인프라/시크릿 결정 | W0.6, W7.2, W12, PLAN_34 | Supabase region, **트레이스 싱크(2026-08-15 확정: self-host Langfuse 단일 — LangSmith 제거)**, API key/RBAC/naming | env/adapter seam까지만 구현, 실 credential은 문서에 하드코딩 금지 |
| OKF Knowledge Plane 결정 | PLAN_32 P0 | ✅ AGE GO·OpenAI 임베딩 1차·D3/D12 결정 완료. 잔여=A7 임베딩 dim A/B 동결·A10 인입측 자동승급 e2e·전14법령 대량적재·운영 GCE 배포 | AGE adapter + ingest core는 GREEN. 잔여 품질/운영 tail만 별도 진행 |
| 배포 사인오프 | PLAN_34, W7.6, W12 | Cloud Run/Scheduler/Supabase **Tokyo(W0.6-a 국외이전 결정)**/env/secrets, Discord notify-only, prod/preview/auto-deploy 정책 | 로컬 계약은 GREEN, 실제 rollout은 사인오프 후 진행 |
| 파일럿 현장 확인 | W8, W13 | 3개 매장 + 청춘로 커피 피드백, 출시 판단 (⚫ 2026-09-14 종료 고객 프로젝트 종료. '청춘로 커피' 는 같은 W8 파일럿을 적은 W8.1 행의 '종료 고객 커피' 와 같은 대상으로 판단했다) | 배포/피드백 루프는 운영자 확인 후 진행 |

## P0 실행 게이트 — PLAN_27/28/29 선행 보정

Phase 1 capability 병렬 착수(W3/W4/W5/W6)는 **PLAN_27 Tasks 0-5 acceptance gates green** 및 **PLAN_28 authority/readiness contract 반영** 이후에만 OPEN한다.

- Task 0: canonical runtime contract parity(`RuntimeIdentity`·`PolicySnapshot`·`ToolDecision`·OKF/RAG context).
- Task 1: durable run state machine + HITL resume nonce/CAS.
- Task 2: all-tool `ToolPolicyGateway` syscall boundary.
- Task 3: approval/outbox atomicity.
- Task 4: `ModelGatewayPort` privacy decision + `PolicySnapshot`.
- Task 5: C5 backend-mediated GUC/JWT boundary consistency.
- Task 6: async identity handoff, outbox/review/eval/cron replay refs, `PolicySnapshotRef`.
- Task 7: subagent/VFS/memory/budget/failure contracts.
- PLAN_28: static registry vocabulary, readiness manifest schema, data-classification path, eval refs, OKF/RAG metadata vocabulary, Phase 1/Phase 2 control-plane boundary.
- PLAN_29: LangSmith/OTel sink topology, `ObservabilityEnvelope`, redaction-before-export, retention/purge, eval dataset privacy, cost/SLO/readiness observability entries.

Gate split:
- **Capability-start gate**: capability implementation may start after PLAN_27 Tasks 0-5 are contract-green and PLAN_28 authority/readiness contract text is reflected.
- **Agentic/async capability-start gate**: any capability path using subagents, VFS/memory promotion, async review/eval jobs, outbox dispatch, or budget sharing must additionally wait for PLAN_27 Tasks 6-7 contracts to be present in SPEC/PLAN/ports/tests.
- **Release gate**: Phase 1 kernel + local deployment readiness is green when PLAN_27 Tasks 0-7 are green and the PLAN_28 readiness manifest marks all active blocking entries collected, non-`awaiting_impl`, non-skipped, passing, and `release_claim_allowed=true`. Production rollout still requires human sign-offs below and real Cloud Run/Scheduler/Supabase/secret wiring.

### capability별 실행 표면 매핑 [PLAN_31 T6-F8]

> Lethal Trifecta(①민감데이터+②저신뢰입력+③외부통신) 기준 sandbox 역할 분류. Phase 1 실행 시 아래 표를 `PolicySnapshot` seed 및 egress allowlist 설계 근거로 사용한다.

| Capability | 실행 표면 유형 | Trifecta ③ 외부통신 | Phase 1 sandbox 역할 | Phase 2 검토 |
|---|---|---|---|---|
| **MON-02** 순마진 계산기 | pure tool loop (외부 I/O 없음) | 해당 없음 | 격리 불필요 — 결정적 계산 전용, 외부 egress 0 | - |
| **PEO-01** AI 스케줄러 | tool loop (법제처 OKF 조회, notify_send) | 제한적 (OKF read-only + 인앱 알림) | egress: `OKFPort`(read)·`NotifyPort`(인앱 R2만). 카카오 알림톡(R3)은 HITL L2 확정 후에만 | Phase 2: 카카오 외부발송 경로 allowlist 재검토 |
| **EXE-01** 매뉴얼 인증 | tool loop + Vision LLM | Vision API 호출 (`ModelGatewayPort`) | `provider_allowlist` 적용, `ToolPolicyGateway` egress DENY-by-default. Phase 1 = network-egress 제한 sandbox 역할 | Phase 2: microVM 격리 검토 (Lethal Trifecta ①③ 동시 보유) |
| **MON-03** 지원금 헌터 | tool loop + LLM 초안 + 외부 API 수집 | 외부 fetch (기업마당·K-Startup·소진공 등) | `provider_allowlist` = `["bizinfo.go.kr","k-startup.or.kr",…]` 명시, 허용 외 DENY 테스트 필수. Phase 1 = network-egress 제한 sandbox 역할 | Phase 2: microVM 격리 검토 (Lethal Trifecta ①②③ 전부 보유) |

> ⚠️ EXE-01·MON-03은 Phase 1에서 `ToolPolicyGateway` + `provider_allowlist`로 egress를 코드 레벨에서 강제한다(HTTP_PROXY 의존 금지). Phase 2 microVM 전환 여부는 Phase 1 파일럿 결과 및 PLAN_28 control-plane 성숙도에 따라 결정한다.

`PLAN_27`은 선택 overlay가 아니라 `PLAN_01/06/25`의 P0 correction gate다. `PLAN_28`은 full control plane 구현이 아니라 control-plane-ready kernel overlay다. W1.1 포트 계약과 W7.6 readiness gate는 이 보정이 반영되지 않으면 통과할 수 없다.

### P0 Gate Ledger

| Gate | Evidence | Owner | Status |
|---|---|---|---|
| Task 0 canonical contract parity | SPEC/PLAN/ports/test fields match | 민수+태환 | ✅ **Contract-frozen (2026-06-25)** — 5종(RuntimeIdentity·PolicySnapshot·ToolDecision·RunTransition·KnowledgeContext) ports.py+parity 테스트 green (이 중 `RunTransition`, `KnowledgeContext` 는 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원). 페어 동결 사인오프 및 SPEC 코드블록 동기화 완료 |
| Task 1 durable state | runtime state machine RED/GREEN | 민수 | ✅ **GREEN (2026-06-19, 로컬 Postgres)** — `run_state.py`(도메인 전이) + `PostgresRunStateStore`(CAS·terminal immutable·checkpoint·resume nonce). `test_runtime_state_machine.py`·`test_run_state.py` green |
| Task 2 all-tool gateway | `test/security/test_tool_gateway_policy.py` | 태환 | ✅ **GREEN** — `StaticToolPolicyGateway`(envelope authorize·우회 DENY·record_result). 18 테스트 green |
| Task 3 approval/outbox atomicity | `test/integration/test_approval_outbox_atomicity.py` | 민수 | ✅ **GREEN** — `OutboxService`(approve CAS+outbox 원자성, approved-only enqueue, UNIQUE 멱등, retry/dead-letter). 7 테스트 green (architect 검증 통과) |
| Task 4 ModelGateway/PolicySnapshot | `test/security/test_model_gateway_privacy.py` + runtime contract tests | 태환 | ✅ **PLAN_39 hardened path implemented** — tenant/version/privacy/DCM·provider/model binding, profile-aware selective redaction, input/output/cost admission, durable reservation/settlement, exact claim/logical-call replay, active `cost_ref` trajectory, run-backed OKF builder를 강제한다. |
| Task 5 C5 boundary | Phase 1 direct path disabled/fail-closed + PLAN_08 future JWT direct path split | 민수 | ✅ **GREEN (Phase 2)** — backend-mediated GUC + RLS fail-closed, 로컬 Postgres 검증 완료 |
| Task 6 async identity/policy refs | outbox/review/eval/cron dispatch surfaces carry `PolicySnapshotRef` | 민수+태환 | ✅ **GREEN (2026-06-25)** — `test/integration/test_async_identity_handoff.py` 3개 green. `SideEffectJob`/`ReviewJob`가 원 `RuntimeIdentity` + `PolicySnapshotRef`를 carry하고, replay version freeze가 `version_unavailable`로 fail-closed (`build_review_job` 시험은 PLAN_70 Phase 2에서 제거되어 이 파일은 현재 2개) |
| Task 7 subagent/budget/failure | subagent manifest, budget ledger, VFS promotion boundary, failure envelope | 태환 | ✅ **GREEN (verified 2026-06-25)** — `test/unit/kernel/test_subagent_runtime_manifest.py` 3개 green. leaf R1 cap/write-tool 승인, parent `BudgetLedger` debit, VFS→OKF/State propose boundary 강제 (2026-10-07 PLAN_70: leaf R1 cap과 `BudgetLedger` debit 두 시험과 그 코드는 호출처가 없어 삭제했고 propose boundary 1개만 남았다. PLAN_27 Task 7 개정 문단 참조) |
| PLAN_28 control-plane-ready overlay | `PLAN_28`, `ReadinessManifest`, `docs/specs/data-classification.md`, W5/M2 gate split | 민수+태환 | ⚠️ **local tests GREEN / release claim BLOCKED** — 33 readiness tests와 PLAN_34 entries는 collected·passing; `lab01_calc_accuracy`·`lab01_eligibility_exposure`만 독립 검수 전 `release_claim_allowed=false` |
| PLAN_29 observability overlay | `PLAN_29`, LangSmith/OTel sink contract, observability manifest entries, W7.2/W7.6/W12 evidence | 민수+태환 | ✅ **GREEN (active readiness + env-gated adapters)** — trace schema/redaction, metric/cost/SLO, eval sampling/retention, agent trace spans, credential no-trace, tenant isolation, OTel/LangSmith exporter adapters all active GREEN. Operational OTLP collector/LangSmith project/secret setup remains rollout work |

---

## 0. 팀 역할 & 트랙 (RACI)

| 인물 | 역할 | 담당 트랙 | Phase 1 핵심 책임 |
|---|---|---|---|
| **김민수** | Main SW Engineer | **P** (Platform/앱) | 기반 인프라(RLS·Identity·RBAC·Outbox), 드라이버 전체, 캡 앱레이어/repo, 결정적 도메인(순마진·제약룰 계산), 마이그레이션·trace/cost 인프라 |
| **김태환(나)** | AI 시스템 설계 | **A** (AI/Agent) | Agent Kernel(LangGraph·HITL resume), OKF 지식레이어, LLM 판정(Vision)·지원금 매칭/초안, 룰엔진 *설계*, 스케줄 생성 알고리즘·가중치, autonomy/guardrails, prompt injection 방어, eval→promotion. *민수와 도메인/아키텍처 일부 겹침* |
| **황동건** | 비즈/GTM | **B** (Biz, 비개발) | 법률 검토 소통(세무사법·삼쩜삼·개인정보), 세무 인력/외부업체 섭외, 마케팅 재정의, **고객사(서리단·종료 고객) 소통·파일럿 온보딩**(종료 고객 프로젝트 2026-09-14 종료), 피드백 수렴 |

> **분업 원칙**: 민수=플랫폼/결정적 코드, 태환=에이전트/LLM/지식/룰설계. **겹치는 도메인·아키텍처 결정은 둘이 페어**(특히 W1.1 포트 계약, W5.1 제약룰 코드↔설계 경계). 동건은 개발 비차단 병렬 트랙.

---

## 1. WBS (Work Breakdown Structure)

> ID 규약: `Wx.y` = 워크패키지 x의 y번째 작업(각 PLAN의 Phase에 1:1 대응). E=이상 개발일.

### W0. 법률·비즈 트랙 (비개발, 병렬 — 회의 §8 액션아이템) · 👤 주로 동건(B), 태환(기술 리서치)
| ID | 작업 | 담당 | 기한 | 산출물 |
|---|---|---|---|---|
| W0.1 | 삼쩜삼 위임구조 벤치마크 | 동건(+태환 AI경계) | 1주 | PLAN_20·24 반영 |
| W0.2 | 정부 지원금 API 리서치 | **태환**(기술) | 1주 | PLAN_04 수집 설계 확정 |
| W0.3 | 마케팅 기능 재정의 | 동건 | 익일 | PLAN_07 §8 / PLAN_24 갱신 |
| W0.4 | 개인정보보호법 컨설팅(직원 동의·목적제한) | 동건(법무 소통) | 2주 | PLAN_06 PII 정책 입력 |
| W0.5 | 세무사법 검토 + 세무 인력 섭외 | 동건(섭외/소통)+태환(AI 보조경계) | 2-3주 | **Phase 2(MON-01) 착수 게이트** |
| W0.6 | ✅ 결정(2026-06-25): Supabase region=Seoul(ap-northeast-2) → **⚠️ 2026-08-15 변경: 실제 프로젝트는 Tokyo(ap-northeast-1)** (아래 W0.6-a), LangSmith=**hosted**, project naming=`retired-project`/`store-os-dev`, RBAC=팀 3인(태환·민수·동건) **전원 Admin**, trace-off=`LANGSMITH_TRACING` 토글. env 변수는 `.env.example` 참조. API 키 값은 env 전용(문서·커밋 금지). 잔여=콘솔 실제 셋업 + service key 발급 | 민수 | 1주 | 개발 환경 |
| W0.6-a | 🔴 **국외이전 결정(2026-08-15, 태환)**: Supabase 프로젝트를 **Tokyo(ap-northeast-1)** 로 진행. 서울 재생성 권고를 듣고 내린 명시적 판단이다 | 태환(결정)·동건(법무) | — | **W0.4 입력 · PLAN_34 배포 사인오프 입력** |

> W0.4는 **W7(PII 매트릭스) 입력**, W0.5는 Phase 2 전제(이번 Phase 비차단), W0.2는 **W4(MON-03 기업마당 API/보조 크롤링) 입력**.

### W0.6-a — 상태 평면 국외이전 (2026-08-15)

**사실**: 실제 Supabase 프로젝트 pooler 호스트가 `aws-0-ap-northeast-1.pooler.supabase.com`
(도쿄)이다. W0.6의 Seoul 결정과 다르다. 빈 프로젝트 상태에서 서울 재생성을 권고했고,
사용자가 **도쿄로 진행**을 선택했다.

**무엇이 달라지나.** 이 레포는 국외이전을 개별 경로마다 게이트해 왔다 —
OKF 임베딩(OpenAI)은 "실 PII 인입 전 invpc 전환 또는 W0.4 동의", Langfuse는
"싱크가 둘이 되면 국외이전 표면이 두 배"라 Phase 8.0 판정 전 차단. 그 게이트들은
**상태 평면이 국내에 있다**는 전제 위에 서 있었다. 이제 그 전제가 깨졌다:
매장 정합정보·직원 개인정보·출퇴근 기록·급여 계산이 전부 도쿄에 상주한다.

**그래서 열리는 후속 작업** (개발이 임의로 닫을 수 없다):

| # | 항목 | 소유 |
|---|---|---|
| a-1 | 개인정보 **국외이전 동의** 문구·고지 항목(이전국·수탁자·항목·보유기간)을 동의서에 반영 | 동건(W0.4) |
| a-2 | 개인정보처리방침에 국외이전 사실 기재 | 동건 |
| a-3 | PLAN_34 배포 사인오프에 이 결정을 명시 기록 | 민수 |
| a-4 | prod를 서울로 분리할지 재검토(파일럿 전) | 태환 |

⚠️ **이 항목이 닫히기 전에는 실 매장·실 직원 데이터를 넣지 않는다.** dev 실험 데이터는
무관하다. 이 구분이 무너지면 a-1이 소급 동의가 되어 되돌릴 수 없다.

### W1. 기반 Foundation (PLAN_01) — critical path, 선행 단독 · 👤 주로 민수(P), 태환(A): W1.4·W1.7
| ID | 작업(Phase) | 담당 | E |
|---|---|---|---|
| W1.1 | 도메인 코어 + **포트 계약 확정**(`ModelGatewayPort`·`ToolPolicyGateway`·`ActionRiskTier`·`RuntimeControlKnobs`) | 민수+태환(페어) | 3 |
| W1.2 | State Plane — 멀티테넌시·RLS·복합FK 스키마 (C5 GUC) | 민수 | 4 |
| W1.3 | Runtime Identity — actor/tenant 주입·권한상승 차단 | 민수 | 2 |
| W1.4 | Agent Kernel 스켈레톤 — LangGraph graph·Postgres checkpointer·HITL resume | **태환** | 5 |
| W1.5 | Write-path + Approval + RBAC 매트릭스 | 민수(+태환 autonomy 게이트) | 4 |
| W1.6 | Durable Execution / Outbox / Idempotency | 민수 | 3 |
| W1.7 | OKF thin adapter (search/view/propose·validate·RuleReference) | **태환** | 3 |
| | **소계** | | **24** |

### W2. 드라이버 Drivers (PLAN_02) — 계약 후 병렬 · 👤 주로 민수(P), 태환(A): Vision·법제처→OKF
| ID | 작업(Phase) | 담당 | E |
|---|---|---|---|
| W2.1 | 드라이버 공통 베이스 (DriverError·캐시·rate-limit·raw/normalized·idempotency·per_tool_timeout·trace hook) | 민수 | 2 |
| W2.2 | 모바일웹 업로드 + Vision (`ModelGatewayPort` 경유, sha256·서버 captured_at·signed URL) → EXE-01 | 민수(업로드)+**태환**(Vision) | 4 |
| W2.3 | 기업마당 지원사업 API (일배치/TTL + 월 1회 보조 크롤링 설계) → MON-03 | 민수 | 3 |
| W2.4 | 소진공 상권 + 기상청 + 법제처(→OKF RuleReference) | 민수(+**태환** 법제처→OKF) | 3 |
| W2.5 | notify_send(인앱/매직링크) + 카카오·POS Phase 2 stub | 민수 | 2 |
| | **소계** | | **14** |

### W3. EXE-01 매뉴얼 디지털화 + 사진 인증 (PLAN_03) · 👤 민수(앱)+태환(판정/Learn)
| ID | 작업(Phase) | 담당 | E |
|---|---|---|---|
| W3.1 | 매뉴얼 정의 도메인 + OKF Manual | 태환(OKF)+민수(도메인) | 2 |
| W3.2 | 사진 업로드 수신 + 무결성(append-only) | 민수 | 3 |
| W3.3 | 이행 판정 (Vision, L3 게이트) | **태환** | 3 |
| W3.4 | 미완료 알림 + 매뉴얼 배포(L2) | 민수 | 3 |
| W3.5 | Learn 루프 + E2E (반복 미이행 → skill 개선 propose) | **태환** | 3 |
| | **소계** | | **14** |

### W4. MON-03 지원금 헌터 (PLAN_04) — 회의 D8(API primary·월 보조 크롤링·차별화) · 👤 민수(수집/앱)+태환(매칭/초안/Learn)
| ID | 작업(Phase) | 담당 | E |
|---|---|---|---|
| W4.1 | 지원금 도메인 + 매칭 규칙(업종·지역·매출·마감임박) | 태환(+민수 도메인) | 2 |
| W4.2 | 기업마당 수집·정규화·적재 (**Bizinfo daily primary/K-Startup secondary** + 소진공/지자체 월 보조 크롤링) | 민수 | 3 |
| W4.3 | 매칭 + 신청서 초안 (L1 고정) | **태환** | 3 |
| W4.4 | 마감 알림(D-7/D-3) + **T3 자동제출 차단 침투** | 민수(알림)+**태환**(T3) | 2 |
| W4.5 | Learn 루프 + E2E (업종별 매칭 개선 propose) | **태환** | 2 |
| | **소계** | | **12** |

### W5. PEO-01 AI 스케줄러 (PLAN_05) — 회의 D5·D6(가중치/L1·동의) · 👤 태환(룰설계/생성)+민수(룰코드/앱)
| ID | 작업(Phase) | 담당 | E |
|---|---|---|---|
| W5.1 | 스케줄 도메인 + **근로기준법 제약 룰(결정적, 위반 0)** | **태환**(설계)+민수(코드) 페어 | 4 |
| W5.2 | 입력 수집 (가용시간 + **가중치·선호도** + **본인 동의·제3자 차단**) | 민수 | 3 |
| W5.3 | 스케줄 생성 (**기본 L1 의견제공**, 가중치 동적조정) | **태환** | 4 |
| W5.4 | 확정(L2) + 직원 모바일웹 공유 | 민수 | 2 |
| W5.5 | Learn 루프 + E2E (작성시간 절감 telemetry) | **태환** | 2 |
| | **소계** | | **15** |

### W6. MON-02 순마진 계산기 (PLAN_05B) — 회의 D7(파킹통장) · 👤 민수(결정적 계산, 외부의존 0)
| ID | 작업(Phase) | 담당 | E |
|---|---|---|---|
| W6.1 | 마진 도메인 (결정적 계산 VO) | 민수 | 2 |
| W6.2 | 원가/판매량 입력 (레시피 BOM, POS 옵션) | 민수 | 2 |
| W6.3 | 실시간 순마진 + 로스 경보 + **파킹통장 적립액 리포트** | 민수 | 3 |
| W6.4 | 연계 신호(§7.6) + E2E | 민수(+태환 신호→인텔리전스) | 2 |
| | **소계** | | **9** |

### W7. 크로스커팅 (PLAN_06) — 상시 병행 + 출시 게이트 · 👤 태환(AI안전/eval)+민수(인프라/cost)
| ID | 작업(Phase) | 담당 | E |
|---|---|---|---|
| W7.1 | Data Classification & Privacy Matrix (**동의·목적제한** — W0.4 입력) | 민수(게이트)+동건(정책/약관) | 3 |
| W7.2 | LLM Safety & Trace Redaction + prompt injection 회귀 + 필수 span catalog + PLAN_29 sink/exporter/redaction/purge contract | **태환**(injection)+민수(trace 인프라) | 3 |
| W7.3 | Autonomy Guardrails (kill switch·금액cap·야간발송·shadow) | **태환** | 2 |
| W7.4 | Eval→Promotion 루프 (Phase 1=scaffolding, quality readiness·version registry hook) | **태환** | 2 |
| W7.5 | Cost Model (산식↔가격표 정합) | 민수(+동건 GTM 가격) | 2 |
| W7.6 | **Production Readiness Tests (출시 게이트: run identity·Model/Tool Gateway·R3/R4·trace·LangSmith observability·quality/SLO/cost·runbook)** | 민수+태환(공동) | 3 |
| | **소계** | | **15** |

### W8A. Phase 1 Presentation 최소 표면 (PLAN_23 Phase 1 subsection) · 👤 민수(웹)+태환(HITL/AgentOps DTO)
| ID | 작업(Phase) | 담당 | E |
|---|---|---|---|
| W8A.1 | login/auth landing + 테스트 세션 endpoint 계약 표시 | 민수 | 1 |
| W8A.2 | approval queue/HITL action UI(approve/edit/reject) + resume DTO | 민수+태환 | 2 |
| W8A.3 | MVP 4개 대시보드 카드(EXE-01/MON-02/MON-03/PEO-01) + capability DTO 매퍼 | 민수 | 3 |
| W8A.4 | 최소 run status 패널(`run_id`·`trace_id`·`termination_reason`·cost/quality summary) | 태환+민수 | 2 |
| | **소계** | | **8** |

Phase 1 포함 범위는 위 네 항목으로 고정한다. **RN 앱, full AgentOps registry/quota/control-plane, canary UI, tenant onboarding UI, connector credential UI**는 Phase 2/PLAN_23 full scope로 보류한다.

### W8. 테스트베드 파일럿 (회의 §7) · 👤 동건(고객사 소통/온보딩)+민수·태환(배포/대응)
| ID | 작업 | 담당 | E |
|---|---|---|---|
| W8.1 | 서리단 3호점 오픈 배포 + 종료 고객 커피 파일럿 (⚫ 2026-09-14 종료 고객 프로젝트 종료) | 동건(온보딩)+민수·태환(배포) | 3 |
| W8.2 | 김태환 본인 점포 MVP 테스트 + 피드백 수렴 | 태환+동건(피드백) | 2 |
| | **소계** | | **5** |

**총 노력 ≈ 116 dev-day** (W1~W8 + W8A). critical path = W1(24) + PLAN_27/28/29 P0/P1 gate → W2 일부 → 캡(W3~W6 병렬) + W8A 최소 Presentation → W7.6 게이트 → W8.

---

## 2. 종속 그래프 (요약)

```
W1.1 포트계약 + PLAN_27 Tasks 1-5 + PLAN_28 contract gate ──┬────────┐
   │           ▼                              ▼
   ▼      W2 드라이버(베이스→업로드/기업마당/…)   (계약 후 병렬 시작)
W1.2 RLS                                       │
W1.3 Identity                                  │
W1.4 Kernel/HITL ─── 기반 핵심 완료 ───────────┤
W1.5 RBAC                                       │
W1.6 Outbox/Approval atomicity                  │
W1.7 OKF ──────────────────────────────────────┘
PLAN_27/28/29 P0/P1 gate PASS ─────────────────┘
        │  (기반 + 각 드라이버 준비 후)
        ▼
   ┌────────┬────────┬────────┬────────┐
   ▼        ▼        ▼        ▼
 W3 EXE-01  W6 MON-02  W4 MON-03  W5 PEO-01   ← MVP 4개 병렬(capability gate OPEN; async/subagent paths wait for Tasks 6-7 contracts)
   └────────┴────────┴────────┴────────┘
        │
        ▼
  W8A Phase 1 Presentation 최소 표면(승인 UI·대시보드 카드·run status)
        │
        ▼
  W7 크로스커팅(상시) → W7.6 출시 게이트(전 캡 머지 전 필수)
        │
        ▼
  W8 테스트베드 파일럿(서리단/종료 고객, 종료 고객 2026-09-14 종료)
```

종속 핵심:
- **W2.2 업로드/Vision → W3(EXE-01)**, **W2.3 기업마당 → W4(MON-03)**.
- **W6 MON-02**는 외부의존 0 → 기반만 끝나면 가장 먼저 착수 가능(빠른 win).
- **W5.1 제약룰**은 법제처 근거(W2.4) + 한도 테이블 필요.
- **W7.1 PII**는 W0.4(개인정보 컨설팅) + W5.2(직원 동의) 정합.
- **PLAN_33(EDD×Loop 합성 오버레이)**: 평가 계약·배치규칙·정지/환류 센서는 GREEN(별도 완료, 신규 워크스트림 아님). 위임된 런타임은 기존 워크에 흡수 — 무진전 CAS·HITL gateway=**W1.4 Kernel/HITL·PLAN_27**, eval/promotion·flywheel=**W7 크로스커팅·PLAN_11**, Automations 인박스=**PLAN_07(Phase 2)**.

---

## 3. 주차별 To-Do-List (13주)
> **Historical baseline checklist.** Do not treat unchecked boxes in this section as live backlog; use the current pointer above and `PLAN_00 §1.1`.

> 담당: **[민수]**=Platform/앱 · **[태환]**=AI/Agent · **[동건]**=Biz/GTM(비개발). 민수·태환은 매주 병렬 진행.
> 초반(W1~W5) 태환은 기반 기여(커널·OKF)가 적은 주에 **AI 설계 선작업**(agent graph·eval 프레임·프롬프트·룰/guardrail 설계)을 당겨 밸런싱.

### W1 (06/18~) — 킥오프 + 포트 계약
- [x] [민수+태환] W1.1 도메인 코어 + **포트 계약 확정**(`ModelGatewayPort`·`ToolPolicyGateway`·`ActionRiskTier`·`RuntimeControlKnobs`, 전원 unblock, 페어) — ✅ 도메인 코어 구현 완료(엔티티 8·VO 5·write-path, 42 green/99%, PLAN_01 Phase 1). 포트 계약은 `ports.py`+parity 테스트 green, 페어 동결 사인오프 및 SPEC 코드블록 동기화 완료(2026-06-25)
- [~] [민수] W0.6 결정 완료(2026-06-25): Supabase Seoul(ap-northeast-2)·LangSmith hosted·project `retired-project`/`store-os-dev`·RBAC 전원 Admin·trace-off=`LANGSMITH_TRACING`·env=`.env.example`. 잔여=콘솔 실셋업+service key 발급
- [ ] [태환] AI 설계 선작업: agent graph/노드·eval 데이터셋 골격·Vision 체크리스트 프롬프트 초안
- [ ] [동건] W0.3 마케팅 재정의(익일) / W0.1 삼쩜삼 / W0.2는 태환과 협업
- 게이트: 도메인 외부 import 0, 포트 mypy 0, provider 직접 호출 0, tool gateway 우회 0

### W2 — State Plane + 드라이버 베이스
- [ ] [민수] W1.2 RLS·복합FK 스키마(C5 GUC)
- [ ] [태환] W2.1 드라이버 공통 베이스(또는 민수와 분담) + OKF 스키마/RuleReference 설계
- [ ] [태환] W0.2 지원금 API 리서치 → PLAN_04 수집설계 확정
- [ ] [동건] W0.4 개인정보 컨설팅 착수 — **직원 동의문서는 사용자(현장)가 전달 → 시스템에 반영하는 형태로 개발**(2026-06-26 결정, 동의 문구·범위는 개발측 결정사항 아님). 개발측 = 목적 제한·retention/redaction 메커니즘.
- 게이트: cross-tenant 0(RLS), GUC 풀링 누수 0, driver `per_tool_timeout`/degraded-mode 테스트 통과

### W3 — Identity + Kernel 착수 + 업로드/Vision
- [ ] [민수] W1.3 Identity(권한상승 차단) + W2.2 업로드(무결성)
- [ ] [태환] W1.4 Kernel 착수(LangGraph graph) + W2.2 Vision 판정
- 게이트: 권한상승 침투 통과, 업로드 해시·서버시각·tenant 격리

### W4 — Kernel/HITL 완료 + RBAC + 기업마당
- [ ] [태환] W1.4 HITL resume 완료(+민수 autonomy 게이트 협업)
- [ ] [민수] W1.5 Write-path/RBAC + W2.3 기업마당(API 일배치/TTL + 월 보조 크롤링 설계)
- [ ] [민수] W7.1 PII 매트릭스 착수(W0.4 입력) / [동건] 정책·약관 초안
- 게이트: HITL 재시작 resume, RBAC 매트릭스(agent=propose만)

### W5 — Outbox + OKF + 나머지 드라이버 → 기반 완료
- [ ] [민수] W1.6 Outbox/idempotency + approval/outbox atomicity + W2.5 notify+stub
- [ ] [태환] W1.7 OKF adapter + W2.4 법제처→OKF (민수: 소진공/기상청)
- 게이트: idempotency 중복 0, OKF 포트 격리, **PLAN_27 Tasks 0-5 acceptance gates green + PLAN_28 authority/readiness contract reflected** → **capability 병렬 gate OPEN**. Subagent/VFS/async eval/outbox/budget-sharing path는 PLAN_27 Tasks 6-7 contracts가 SPEC/PLAN/ports/tests에 present일 때만 OPEN.

### W6 — 캡 착수: MON-02(외부의존 0) + EXE-01
- [ ] [민수] W6.1 마진 도메인 / W6.2 입력 + W3.2 캡처·무결성
- [ ] [태환] W3.1 매뉴얼 도메인+OKF + W7.2 prompt injection 회귀
- 게이트: 마진 결정적 계산 ≥90%, 사진 append-only

### W7 — EXE-01 판정 + MON-02 계산/파킹 + MON-03 착수
- [ ] [민수] W6.3 순마진+로스+**파킹통장 적립 리포트**
- [ ] [태환] W3.3 이행 판정(Vision L3) + W4.1 지원금 도메인/매칭
- 게이트: 판정 audit·롤백, 파킹 산식 MON-01과 단일 소스

### W8 — EXE-01 알림/배포 + MON-02 완료 + MON-03 수집 + PEO-01 착수
- [ ] [민수] W3.4 미완료 알림/배포 + W6.4 연계신호+E2E → **MON-02 완료** + W4.2 수집(API 일배치/TTL+월 보조 크롤링)
- [ ] [태환] W5.1 근로기준법 제약룰(설계, 위반 0) + W7.3 Autonomy Guardrails
- 게이트: 연계신호 발행, 제약룰 케이스표 위반 0

### W9 — PEO-01 핵심 + MON-03 매칭
- [ ] [민수] W5.2 입력(가중치+**동의/제3자 차단**)
- [ ] [태환] W5.3 생성(**L1 의견제공**, 가중치 동적조정) + W4.3 매칭+초안(L1)
- 게이트: 미동의/제3자 등록 거부, 가중치 반영 확인

### W10 — 캡 마무리 1
- [ ] [민수] W5.4 확정/공유 + W7.5 Cost Model(+동건 GTM 가격)
- [ ] [태환] W3.5 EXE-01 Learn/E2E → **EXE-01 완료** + W4.4 T3 자동제출 차단 침투
- [ ] [민수+태환] W8A.1~2 login/auth landing + approval queue/HITL action UI 착수
- 게이트: 자동제출 0건(침투), EXE-01 루프 닫힘

### W11 — 캡 마무리 2 + promotion scaffolding
- [ ] [태환] W5.5 PEO-01 Learn/E2E → **PEO-01 완료** + W4.5 MON-03 Learn/E2E → **MON-03 완료** + W7.4 Eval→Promotion scaffolding
- [ ] [민수+태환] W8A.3~4 MVP 대시보드 카드 + 최소 run status 패널 완료
- [ ] [민수] 캡 앱레이어 정리·리팩터·통합 테스트 보강
- 게이트: 4개 캡 운영 루프 전부 닫힘

### W12 — 출시 게이트 (Production Readiness)
- [x] [민수+태환] W7.6 Kernel Readiness 통합 테스트 — cross-tenant 0·자동제출 0·권한상승 0·idempotency·PII 미유출·HITL resume·ModelGateway·ToolPolicyGateway·ActionRiskTier·필수 span·quality readiness·SLO readiness·cost evidence·PLAN_29 observability entries·minimal runbook **전부 그린**(2026-06-25 active set)
- [x] 보안 회귀(injection)·`pytest -m security` 그린. Readiness는 `pytest -m readiness` exit 0만으로 통과하지 않는다. PLAN_28 manifest self-check와 `pytest -m "readiness and not awaiting_impl"`가 active W12 blocking evidence set을 수집하고 zero active skip/pass해야 한다.
- [x] PLAN_34 local deployment readiness — `/healthz`·`/readyz`·graceful drain·`/tick` 멱등·checkpoint 롤백 호환·시크릿 이미지 비-bake·service_role 경로 분리 active tests GREEN.
- [ ] Production rollout — Cloud Run/Scheduler/Supabase **Tokyo(W0.6-a)**/env/secrets, Discord notify-only, prod/preview/auto-deploy 정책은 사람 사인오프 후 실제 배선한다.
- [ ] **[PLAN_31 T11-F6] Agent Kernel 배포 파이프라인** — `backend-tests.yml` CI의 마지막 step으로 `langgraph deploy` 실행을 추가한다. 배포 트리거 조건: `pytest -m "readiness and not awaiting_impl"` zero-skip 통과 + PLAN_28 readiness manifest self-check green(blocking entries 전부 collected·non-`awaiting_impl`·non-skipped·passing·`release_claim_allowed=true`). 배포 후 헬스체크(kernel liveness endpoint 200 확인) 필수. ⚠️ `langgraph deploy`의 실제 명령 인자·secret 키 이름은 공식 LangSmith/LangGraph Cloud docs 캐싱(discovery-only)이 필요하다 — 이 문서에 하드코딩하지 않는다.
- 게이트: **출시 게이트 통과 = 머지 허용**

### W13 — 테스트베드 파일럿 + 버퍼
- [ ] [동건] W8.1 서리단 3호점·종료 고객 온보딩 / [민수·태환] 파일럿 배포·대응 (⚫ 2026-09-14 종료 고객 프로젝트 종료)
- [ ] [태환+동건] W8.2 김태환 본인 점포 MVP 테스트, 피드백 수렴
- [ ] 버그 수정·버퍼, Phase 2 전환 트리거(종료 고객 40개점) 점검 (⚫ 종료 고객 프로젝트 2026-09-14 종료로 트리거 미정)

---

## 4. 마일스톤

| MS | 시점 | 정의 |
|---|---|---|
| M1 포트 계약 확정 | W1말 | capability·드라이버 의존 표면 동결 |
| M2 기반 완료 | W5말 | RLS·Kernel·RBAC·Outbox·OKF + PLAN_27 Tasks 0-5 + PLAN_28 contract reflection, capability gate OPEN. Agentic/async capability path는 PLAN_27 Tasks 6-7 contract presence 필요 |
| M3 첫 캡 완료(MON-02) | W8말 | 외부의존 0 빠른 win |
| M4 MVP 4개 완료 | W11말 | EXE-01·MON-02·MON-03·PEO-01 루프 닫힘 |
| M5 출시 게이트 통과 | W12말 | Readiness 전 항목 그린. Blocking manifest entries are collected, non-`awaiting_impl`, non-skipped, passing, and release-claim allowed |
| M6 파일럿 라이브 | W13말 | 서리단·종료 고객 실사용 (⚫ 2026-09-14 종료 고객 프로젝트 종료) |

### 4.1 2026-06-25 현장 피드백 반영 — 범위 확장 (일정 영향)
> 본사 운영총괄 + 현장 F&B 슈퍼바이저 피드백으로 Phase 1 범위가 확장됨(PLAN_35·36·37). **M4(MVP 루프)·M6(파일럿) 일정이 늘어난다** — 아래를 반영해 재산정 필요.

| 추가 작업 | 문서 | 마일스톤 영향 |
|---|---|---|
| **PEO-02 출퇴근·근태**(신규 capability) | PLAN_35 | M4에 5번째 capability 추가 |
| **LAB-01 노무**(신규) | PLAN_36 | 도메인·영속 GREEN. ✅ W0.5 노무사법 검토 완료(2026-06-25) → 파일럿 노출 게이트 해제 |
| **EXE-01 사진 재설계**(항목별·다중·점주선택) | PLAN_37 §1 | EXE-01 재작업 |
| **문의하기**(👍👎 대체, 역할 escalation) | PLAN_37 §2 | cross-cutting, web 표면 |
| **카카오 부분 개방**(근무·출퇴근·업무지시) | PLAN_37 §3 | 외부 게이트(알림톡 템플릿) |
| **온보딩 동의 빠른 흐름** | PLAN_37 §4 | web/auth + W0.4 |

**신규 사람 게이트**: ✅ LAB-01 노무사법 검토 **완료(2026-06-25)** — 파일럿 노출 게이트 해제. 잔여=카카오 비즈니스 채널/템플릿 심사, 직원 근무시간·사진·위치 동의(W0.4), labor_rate_set 법정값 적재.

---

## 5. 리스크 (일정 관점)

| Risk | 영향 | 완화 |
|---|---|---|
| 기반(W1) 지연 → 전 캡 지연 (민수 critical path) | 높음 | 포트 계약(W1.1) 최우선 동결, 캡은 계약에만 의존 |
| **Kernel/HITL(W1.4)이 critical path인데 태환 단독** | 높음 | 5d 버퍼, deepagents 버전 핀·thin wrapper, W1.1 페어로 조기 정렬, 민수 백업 가능하게 설계공유 |
| **AI 트랙(판정·매칭·룰·guardrail·eval)이 태환에 집중** = 단일 병목 | 높음 | 태환이 W1~W5 AI 설계 선작업으로 분산, 결정적 부분(룰 코드·도메인)은 민수로 위임, LLM 판단부만 태환 |
| 태환이 AI 설계+일부 비즈(삼쩜삼·세무경계) 겸임 | 중 | 비즈 소프트워크는 동건 주도, 태환은 기술 경계만 검토 |
| 개인정보 컨설팅(W0.4) 지연 → W7.1 | 중 | PII 매트릭스 골격 민수 선작성, 정책 값만 동건 통해 후반영 |
| Vision 판정 품질 | 중 | confidence 임계·invalid 재요청·L3 사람검토 |

---

## 6. Notes
- 각 `Wx.y`는 해당 PLAN의 Phase와 1:1 — 상세 RED/GREEN/게이트는 원 PLAN 참조(단일 진실원).
- 회의 반영 항목(가중치/L1·파킹통장·API primary+월 보조 크롤링·동의·테스트베드)은 [PLAN_24](./PLAN_24_meeting_20260617.md)에서 추적.
- PLAN_26/27/28/29 AgentOps/runtime/observability 항목은 기존 W1/W2/W7/W12의 계약·게이트와 W8A 최소 Presentation 표면으로 흡수했다. Full AgentOps registry/quota/control-plane UI/API는 Phase 2 유지다.
- 캘린더는 추정치 — 실제 속도(velocity) 2주 측정 후 W2 말에 재보정 권장.

---

*내 가게 매니저 · PLAN_25 Phase 1 WBS & 일정 · 2026-06-17*
