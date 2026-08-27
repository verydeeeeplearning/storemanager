# 기획 대비 구현 실측 (2026-08-27)

STATUS: 완료

## 0. 측정 방법과 한계

### 정독한 문서
- `docs/specs/SPEC_화면_배선.md` — 전체 848줄 정독(화면 인벤토리 정본, 2026-08-17/18 작성).
- `docs/specs/SPEC_에이전트_대화표면_v2.md` — 앞 160줄(§0~§4) 정독 + 나머지 목차 확인. v1(`SPEC_에이전트_대화표면_v1.md`)은 v2가 "REVISE 판정 후 대체"라고 명시(`v2.md:4`)하므로 v1 본문은 목차만 확인.
- `docs/specs/내가게매니저_제품SPEC_v1.0.md` — §8~§13(서브시스템 명세, 1002~1223줄) + §20 부록(1571~1594줄) 정독.
- `docs/specs/내가게매니저_제품기획서_v1.0.md` — §7(Capability 서브시스템 명세, 248~317줄) 정독.
- `docs/specs/TECH_SPEC.md` — §4.2(Capability 카탈로그, 141~215줄) + §14(현재 구현상태, 487~516줄) 정독.
- `docs/specs/SSOT_제품정의.md` — §6(화면 인벤토리, 87~108줄) 정독, 나머지는 목차만.
- `docs/specs/project_description_internal_20260628.md` — §7(전체 기능/제품화 항목 리스트, 242~331줄) 정독.
- `docs/specs/user_persona_flows_internal_20260628.md` — §2(기능 인벤토리, 28~87줄) 정독.

### 목차만 훑은 문서 (전수 정독 아님)
- `docs/specs/내가게매니저_Agentic_기능_사용자경험_상세기획_v1.0.md` — **7,678줄** 거대 문서. 전체 헤더 목차 확인 + §4 "10개 기능 포트폴리오" 표(429~446줄) + §5 F01 서두(446~470줄 부근)만 정독. **F02~F10 개별 절 본문(각 수백~1000줄, 전체의 90% 이상)은 읽지 않았다.**
- `docs/specs/SSOT_화면브레인스토밍.md`, `SPEC_에이전트_대화표면_v1.md`, `data-classification.md`, `내가게매니저_데이터소스_리서치_v1.0.md` — 헤더 목차만 확인.
- `project_description_internal`/`user_persona_flows_internal`의 §3 이후(페르소나별 상세 flow, 각 문서 300~500줄)는 읽지 않음 — §2/§7 요약표만 근거로 삼았다.

### 코드 대조
- `src/domain/services/capability_catalog.py` 전체 열람 — capability_id 12개 실측 확인(146,180,217,238,253,272,283,294,305,316,327,338줄).
- `web/app/**/page.tsx` 전수 글로브 — **47개** 파일 확인(사용자가 제시한 47과 일치).
- 각 항목마다 backend/BFF/화면 소비 여부를 grep으로 교차 검증(아래 §2 증거 참조).

### 방법론적 한계 — 중요: 도구 결함 발견
🔴 **이 환경의 `Grep` 도구(ripgrep 래퍼)가 한글 문자가 섞인 정규식 alternation에서 신뢰할 수 없는 결과를 냈다.** 두 방향 다 재현했다:
- **위음성(false negative)**: `Grep(pattern="int03|location_brief|상권", path=src/)` → "No files found". 그러나 `src/infrastructure/drivers/region.py:1`은 `"""소진공 상가(상권)정보 어댑터 매퍼...` 로 "상권"을 **직접 포함**하고(bash `grep -n "상권" region.py` → 매치), ASCII 부분 `location_brief`만으로도 `src/domain/entities/phase2_growth.py:479` 등 다수가 매치된다(bash 재확인). 즉 한글이 낀 alternation 전체가 조용히 0건을 반환했다.
- **위양성(false positive)**: `Grep(pattern="exe03|프랜차이즈|franchise", path=src/)` → `region.py` 매치 보고. 그러나 bash `grep -n "프랜차이즈|franchise" -i region.py` → "No matches found". 그 파일은 실제로 이 단어를 포함하지 않는다.

→ **대응**: 한글이 포함된 모든 검색을 Bash `grep`으로 재실행해 교차검증했다(§2 증거의 "bash grep" 표기가 그것). 다만 세션 전체에서 재검증하지 못한 한글 포함 Grep-호출이 남아있을 수 있다(§5).

### 지시 준수 사항
- `docs/plans/*.md`는 근거로 인용하지 않았다. `AGENTS.md`/`CLAUDE.md` 프로젝트 지침에 담긴 상태 서술은 "단서"로만 쓰고, 실제 판정은 전부 코드 확인으로 재검증했다.
- "미구현" 판정 전에는 반드시 코드 식별자(파일명·함수명·테이블명·API 경로)로 교차검색해 어휘 불일치를 걸러냈다(§2에 실제로 이 방식으로 뒤집힌 사례 다수).

---

## 1. 기획된 기능 전체 목록 (출처 포함)

### 1.1 Capability 목록 — 문서마다 다른 3개의 분류체계가 공존한다

**(A) 구(舊) SPEC 체계 — 5개 서브시스템, 16개 모듈** (2026-06~07 작성)
출처: `내가게매니저_제품SPEC_v1.0.md:1002-1223`(§8~§12 본문), `:1573-1581`(§20.1 모듈 인덱스) / `내가게매니저_제품기획서_v1.0.md:248-317`(§7, "기능 9개(전략문서 4-1~4-9)"를 5개 서브시스템으로 재편했다고 명시, 250줄)

| 서브시스템 | 모듈 |
|---|---|
| 인력 People | PEO-01(스케줄러) · PEO-02(출퇴근·근태, 舊 노무) · PEO-03(직원관리앱) · LAB-01(노무계산, PEO-02에서 분리) |
| 자금 Money | MON-01(세무보조) · MON-02(직접원가 마진) · MON-03(지원금헌터) |
| 성장 Growth | GRO-01(리뷰자동화) · GRO-02(SNS콘텐츠) · GRO-03(단골캠페인) |
| 인텔리전스 Intelligence | INT-01(지점모니터링) · INT-02(POS수요예측) · INT-03(상권분석+로드맵) |
| 실행·표준 Execution | EXE-01(매뉴얼·사진인증) · EXE-02(발주추천) · EXE-03(프랜차이즈로드맵) |

⚠️ 이 표 자체가 **자기모순**이다: §20.1(1577줄)은 "PEO-01/02/03 = 스케줄러/노무/직원앱"이라 옛 이름을 쓰는데, 같은 문서 §8.1 박스(1013줄)는 "명칭 정정(2026-06-26): 구 SPEC은 PEO-02=노무 계산기였으나 PEO-02=출퇴근·근태로 재배정되고 노무계산기는 LAB-01로 분리"라고 스스로 정정한다. **부록이 본문 정정을 반영하지 못했다.**

**(B) 신(新) Agentic 기획 체계 — 10개 사용자-facing 기능 F01~F10** (2026-08-24 작성, 최신)
출처: `내가게매니저_Agentic_기능_사용자경험_상세기획_v1.0.md:429-446`(§4 표)

| ID | 기능명 | 연결 capability(원문 그대로) |
|---|---|---|
| F01 | 통합 예외 브리핑·위임 정책 | 공통 runtime·dashboard·approval |
| F02 | 오픈·마감 운영관제 | EXE-01·PEO-02 |
| F03 | 근무표·결원 코디네이터 | PEO-01·PEO-02 |
| F04 | 출퇴근·급여 준비 클로저 | PEO-01·PEO-02·LAB-01 |
| F05 | 일일 정산·마진 가드 | MON-02·향후 POS |
| F06 | 지원사업·행정 dossier 매니저 | MON-03·Deep Agent |
| F07 | 재고·발주 코디네이터 | EXE-02·INT-02 |
| F08 | 고객 문의·불만 회복 매니저 | GRO-01·문의하기 |
| F09 | 매장 Incident Commander | 공통 runtime·향후 sensor |
| F10 | 한산 시간 매출·캠페인 운영자 | GRO-02/03·INT-01/02 |

**(A)의 16개 중 (B) F01~F10에서 단 한 번도 언급되지 않는 것: PEO-03, MON-01, INT-03, EXE-03 (4개).** GRO-02는 F10에서 언급되므로 제외(§3 Q-1 참조).

**(C) 코드 capability_catalog — 실측 12개**
출처: `src/domain/services/capability_catalog.py`(146,180,217,238,253,272,283,294,305,316,327,338줄) / `TECH_SPEC.md:160-173`(F0X 매핑 포함)

`mon03(F06) · exe01(F02) · peo01(F03) · peo02(F02,F03,F04) · lab01(F04) · mon02(F05,F10) · exe02(F07) · int01(F01,F10) · int02(F03,F07,F10) · inc01(F09) · gro01(F08) · gro03(F10)`

**inc01은 (A)의 16개 목록에 아예 없던 축이다** — "매장 Incident Commander/사고"는 (B)·(C)에서 처음 코드 축으로 등장한다.

### 1.2 화면 목록 — 문서마다 다른 인벤토리가 공존한다

**SSOT_제품정의.md §6** (2026-06-28 PM 잠금, `SSOT_제품정의.md:87-108`) — **S1~S16, 16장**. 1차 필수 9(S1~S9) + 우선 2차 6(S10~S15) + 내부용 1(S16).

**SPEC_화면_배선.md §2~§3** (2026-08-17/18, `SPEC_화면_배선.md:57-278`) — **48장** (스토리보드 65장 − A0 전체플로우맵 1장 − D10 결정으로 소멸한 16장). B(진입·가입,6) · C(온보딩,9) · D(명의자동의,0—전부소멸) · E(점주,21) · F(직원,9) · G(공통,3).

이 두 인벤토리는 **ID 체계가 다르고(S-번호 vs B/C/D/E/F/G-그룹) 서로를 인용하지 않는다** — §4 문서 간 불일치에서 상술.

### 1.3 에이전트 대화 표면 — capability도 화면도 아닌 제3의 축
출처: `SPEC_에이전트_대화표면_v2.md:1-9,30-56` — 기존 화면 안에 내장되는 "질의 패널"이며, 독자적인 성숙도 사다리 T1(조회)~T4(집행)를 가진다. 별도 capability ID나 screen ID가 없다.

---

## 2. 판정 매트릭스

### 2.1 Capability 단위 (구 SPEC 16개 + 신규 inc01 = 17개)

| # | Capability | 판정 | 도메인 | API/BFF | 웹 화면 | 없는 층 / 증거 |
|---|---|---|---|---|---|---|
| 1 | **EXE-01** 매뉴얼·사진인증(F02) | **구현됨** | ✅ | ✅ | ✅ `ops/checklist-status`,`ops/sessions/[id]`,`work` 내 | 증거: `capability_catalog.py:180` exe01 정의, PLAN_58 주석(2026-08-26)이 "실 run 이 이미 ReAct 로 돌았다"고 실측 기록. 최근(PLAN_57/59) 사진 제출·판정·자동배정까지 확장(git log). |
| 2 | **EXE-02** 발주추천(F07) | **구현됨** | ✅ | ✅ | ✅ `store/inventory`,`store/orders/[proposalId]` | 증거: `capability_catalog.py:283` exe02, max_risk_tier=R4(카탈로그 최고위험). 화면 파일 실재 확인(Glob). |
| 3 | **EXE-03** 프랜차이즈로드맵 | **부분** | ✅ `build_franchise_roadmap`(`phase2_operations.py:223`) | ✅ `POST/GET /v1/ops/franchise-roadmaps`(`internal_operations.py:1485,1539,2073,2093`) + BFF(`web/app/api/ops/franchise-roadmaps/route.ts`) | **❌ 없음** | 증거: `grep -rln "franchise-roadmaps\|franchiseRoadmap" web/app` → 0건(bash 재확인). capability_catalog에 없음(exe03 미등록). |
| 4 | **PEO-01** 근무표(F03) | **구현됨** | ✅ | ✅ | ✅ `ops/schedule`,`work/schedule` | 증거: `capability_catalog.py:217`. `SPEC_화면_배선.md:174-184` — F3 직원용은 권한 완화 대신 `GET /v1/schedules/me` 신설로 해결(2026-08-17). |
| 5 | **PEO-02** 출퇴근·근태(F02,F03,F04) | **구현됨** | ✅ | ✅ | ✅ `ops/attendance`,`work/attendance`,`work`(clock-in) | 증거: `capability_catalog.py:238`. |
| 6 | **PEO-03** 직원관리앱 | **미확인(추정: 재편·흡수)** | ❌ | ❌ | 부분(F그룹 화면들이 기능적으로 대체 추정) | 증거: `grep "peo03|PEO-03" src/` → 0건(ASCII, 신뢰 가능). capability_catalog에 없음. **다만 이것이 "결정"인지 "누락"인지 알려주는 문서를 못 찾았다 — D10처럼 명시적 폐기 근거가 없다(§5 한계).** |
| 7 | **LAB-01** 노무계산(F04) | **부분** | ✅ `labor_payroll.py`,`payroll.py`(엔티티) | ✅ `POST /api/labor/close`(BFF) | **❌ 없음**(SSOT S11 "인건비 요약" 화면 없음) | 증거: `capability_catalog.py:253`. `grep -rln "인건비\|노무사\|labor" web/app --include=*.tsx`(bash) → `[surface]`(구 프로토타입) 1건뿐, 현행 라우트 0건. |
| 8 | **MON-01** 세무보조 | **부분/의도적 보류** | 부분 — `suggest_parking_reserve.py`가 핵심 산식("파킹통장 적립액")만 MON-02 리포트에 재사용 | ❌ 세무 전용 엔드포인트 없음 | ❌ 없음 | 증거: `grep -rln "세무\|tax" web/app --include=*.tsx`(bash) → 0건. `TECH_SPEC.md:509` — **"법무: 세무(MON-01)는 Phase 2 착수 전 확인 필요"**(외부 게이트, §3 Q-3). capability_catalog에 없음. |
| 9 | **MON-02** 직접원가 마진(F05,F10) | **구현됨** | ✅ `margin_calc.py` | ✅ `/v1/finance/margins` | ✅ `store/margin` | 증거: `capability_catalog.py:272`, decision_mode=deterministic. |
| 10 | **MON-03** 지원금헌터(F06) | **구현됨** (가장 성숙) | ✅ | ✅ | ✅ `store/grants`,`store/grants/dossiers/[caseId]` | 증거: `capability_catalog.py:145-179` — `bounded_inner_agent`·`async_deep_agent` 둘 다 가진 **유일한** capability(`TECH_SPEC.md:183`). |
| 11 | **GRO-01** 리뷰자동화 | **원 스펙 기준 미구현 / 코드상 재정의된 좁은 의미로 부분** | 부분 | 부분 | 부분(`store/inquiries` E4d에 흡수 추정) | 증거: SPEC 원문(`제품SPEC_v1.0.md:1133-1141`)은 "네이버/카카오맵/구글/배달앱 리뷰 webhook + `review_draft`/`review_publish`" 명시하나, `grep -rln "review_webhook\|review_platform" src/` → 0건. 실제 `gro01`은 `capability_catalog.py:327-336`에서 purpose=`review_reply`, feature=F08 로 등록돼 있고 `customer_case.py:1`의 docstring이 "Bounded **F08 customer inquiry/review lifecycle**"라 명시 — `CustomerCaseType.REVIEW_ISSUE`(customer_case.py:19)라는 **F08 고객문의 파이프라인의 하위 타입**으로만 존재한다. 외부 플랫폼 연동은 0건. 🔒 readiness_requirements에 `"gro01_runtime_sensor_pending"`(335줄) — 코드 스스로 미완료 표시. |
| 12 | **GRO-02** SNS콘텐츠 | **부분** | ✅ `draft_sns_content`/`SnsDraft`/`social_posts` 테이블(`growth.py:27,42,807-905`) | ✅ `GET /v1/growth/social-posts` + BFF(`web/app/api/growth/social-posts/route.ts`) | **❌ 없음** | 증거: `grep -rlin social web/app --include=*.tsx`(bash) → `[surface]`(구) 1건뿐, `store/campaigns/page.tsx`(현행 F10 화면)엔 "sns"/"social" 0건. capability_catalog에 없음(gro02 미등록 — 12개 중 없음, 재확인 완료). |
| 13 | **GRO-03** 단골캠페인(F10) | **구현됨**(설계대로 preview까지만) | ✅ | ✅ `dispatch-preview` | ✅ `store/campaigns` | 증거: `capability_catalog.py:337-347`, `campaigns/page.tsx:1-16` 주석 — "발송안까지 만들 수 있다(PLAN_54 C7 Phase7) 다만 status:'preview'…실제 발송은 outbox로만". 단 readiness_requirements에 `"gro03_runtime_sensor_pending"`(346줄) — 런타임 센서는 미완료로 코드가 자인. |
| 14 | **INT-01** 지점모니터링(F01,F10) | **구현됨**(화면 통합형) | ✅ | ✅ | ✅ `today`/`notifications` 브리핑에 흡수 | 증거: `capability_catalog.py:294`. |
| 15 | **INT-02** POS수요·인력예측(F03,F07,F10) | **부분/미확인** | ✅ | 미확인 | **화면 없음**(다른 화면에 신호로만 흡수됐을 가능성, 확인 못함) | 증거: `capability_catalog.py:305` 존재 확인. `grep -rln "forecast" web/app --include=*.tsx`(bash) → `[surface]`(구) 1건뿐. **독립 화면은 없다고 판단하나, 근무표·재고 화면 내부에 비가시적으로 흡수됐을 가능성은 배제 못함(§5).** |
| 16 | **INT-03** 상권분석+로드맵 | **부분** | ✅ `make_location_brief`(`phase2_growth.py:479`) | ✅ `POST/GET /v1/growth/location-briefs`(`growth.py:2003-2031`) + BFF | **❌ 없음** | 증거: `grep -rln "location-briefs\|locationBrief" web/app`(bash) → 0건. capability_catalog에 없음. SPEC 원문 스스로 "Phase 1 현재 조사형 작업은 기존 kernel/tool 경로로 처리, deepagents subagent 위임은 harness wiring 이후 활성화"(`제품SPEC_v1.0.md:1183`)라 애초에 agent 런타임 밖으로 설계됨. |
| 17 | **INC01** 매장 Incident Commander(F09, 원 SPEC엔 없던 축) | **부분** | 부분 — `redacted_summaries.py:242,250`(POST/GET) 저장소는 생겼으나, **에이전트가 만드는 사고는 여전히 문자열 조립 ref**: `incidents.py:616` `redacted_summary_ref=f"redacted:{correlation.dedupe_key}"` (실재 FK 아님) | ✅ | ✅ `store/incidents`,`store/incidents/[incidentId]`,`work/incident` | 증거: `SPEC_화면_배선.md:689-719`(F4 🟠, PLAN_50 Phase3 소유)와 코드 재확인 결과 **에이전트 경로의 dangling-ref 패턴은 아직 남아있다**(2026-08-27 시점 재확인). 직원 자가접수 경로(F4)는 저장소 신설로 이론상 열렸으나, 사람 검토 게이트(PLAN_43 reviewed runbook, `TECH_SPEC.md:505`)가 별도로 남음. |

### 2.2 화면 단위 — SPEC_화면_배선의 48장 인벤토리를 검증

`SPEC_화면_배선.md:271-278`의 자체 집계: **48장 = 40 구현(✅) + 4 압축(🟡, 다른 화면에 흡수) + 2 보류(⏸️) + 2 삭제(❌)**.

**독립 검증**: `web/app/**/page.tsx` Glob → **정확히 47개 파일**(사용자 제시 수치와 일치). E0(매장스위처)·G1(권한배너)·G2(오류바운더리)는 별도 page.tsx가 아니라 앱 셸/전역 요소라 파일 수와 48-ID 수 사이 차이가 자연스럽게 생긴다 — 47개 파일이 40 ✅ 스크린 + 셸 3종(E0/G1/G2, page.tsx 아님) 조합과 대체로 정합적이다(정확한 1:1 대조표는 재구성하지 않았고, 표본 점검으로 정합성 확인 — 아래).

**표본 점검으로 확인한 것**: B그룹(`login`,`consent-terms`,`onboarding/intro`,`today`,`onboarding/dday`) · E그룹(`today`,`cases/[caseId]`,`ops`,`ops/schedule`,`ops/attendance`,`ops/checklist-status`,`store`,`store/margin`,`store/inventory`,`store/grants`,`store/inquiries`,`store/campaigns`,`settings/*`) · F그룹(`invite/[token]`,`work`,`work/schedule`,`work/more`,`work/attendance`,`work/account`,`work/incident`) · G그룹(`support`,`work/support`,`notifications/approvals`) — **전부 실재**(Glob 결과 대조).

**내가 추가로 발견한 것 — SPEC_화면_배선에 없는 것들**:

1. **`ops/tasks`·`ops/sessions/[sessionId]`가 48-화면 인벤토리에 ID가 없다.** 코드 자체가 이를 인지: `ops/tasks/page.tsx:11` 주석 "🔴 상류 3라우트가 다 있었는데 웹 소비자가 0건이었다"(PLAN_54 C5 Phase6), `ops/sessions/[sessionId]/page.tsx:13` "🔴 이 화면이 없어서 생긴 일"(PLAN_54 C5 Phase3). `SPEC_화면_배선.md §8` 규칙("새 화면은 스토리보드에 ID를 먼저 받는다")이 지켜지지 않은 것으로 보이나, 이후 실제로 스토리보드가 갱신됐는지는 미확인.
2. **SSOT_제품정의의 S11(인건비 요약)·S15(파일럿 리포트)·S16(내부 rollout 관리) — 3개 화면이 48-화면 인벤토리에도, 실제 47페이지에도 대응하는 것이 없다.** 증거: `grep -rln "파일럿|리포트|rollout|pilot" web/app --include=*.tsx`(bash) → 0건. `grep "인건비|노무사|labor" web/app`(bash) → `[surface]`(구) 1건뿐. 폐기를 명시한 결정 문서를 찾지 못했다 — §4 불일치로 등재.

### 2.3 에이전트 대화 표면 (T1~T4 사다리)

출처: `SPEC_에이전트_대화표면_v2.md:30-56`

| 티어 | 내용 | 상태 |
|---|---|---|
| T1 조회 | "마진 얼마예요?" | **구현됨**(2026-08-25) |
| T2 분석 | "왜 낮아요?" 12개 매장 비교 | **구현됨**(2026-08-25) |
| T3 제안 | "뭘 해야 해요?" (효과 0, draft 재사용) | **구현됨**(2026-08-25) |
| T4 집행 | "그거 보내줘" (승인 행 생성) | **미구현 — 코드 갭 4건**: ① `agent_execute` 도구 실물 없음 ② `capability_catalog.tool_names` 선언 없음 ③ `caller_actor_id` 컬럼 없음(A+C 승인사슬) ④ 대상 데이터(`manual_checks`·`attendance_records`·`staff`) 0행(시드 필요) |

증거: `AssistantPanel.tsx`,`AssistantPanel.test.tsx`(`web/components/assistant/`), `assistant-transport.ts`,`assistant-suggestions.ts`,`assistant-surfaces.test.ts`(`web/lib/`), `web/app/api/assistant/conversation/route.ts` 전부 실재 확인(Glob/Grep).

---

## 3. Q-1 ~ Q-4 답

### Q-1. 기획된 capability는 총 몇 개이고, 코드 카탈로그 12종에 없는 것은?

**답이 문서에 따라 다르다 — 이것 자체가 핵심 발견이다.**
- 가장 오래된 SPEC(§8~13/§20.1)은 **16개**(5개 서브시스템: PEO-01/02/03·LAB-01, MON-01/02/03, GRO-01/02/03, INT-01/02/03, EXE-01/02/03).
- 가장 최신 Agentic 문서(2026-08-24, §4)는 "10개 사용자-facing 기능(F01~F10)"으로 **재편**하며, 그 10개는 16개 모듈 중 **12개**(GRO-02 포함, PEO-03/MON-01/INT-03/EXE-03 제외)만 참조한다.
- 코드 `capability_catalog.py`는 **정확히 12개**: `mon03 exe01 peo01 peo02 lab01 mon02 exe02 int01 int02 inc01 gro01 gro03`.

**16개 중 코드 카탈로그에 없는 5개**: `PEO-03`(직원관리앱) · `MON-01`(세무보조) · `GRO-02`(SNS콘텐츠) · `INT-03`(상권분석+로드맵) · `EXE-03`(프랜차이즈로드맵). — `AGENTS.md`가 사전에 지목한 5개(mon01·gro02·peo03·exe03·int03)와 **정확히 일치**(교차검증 완료).

**추가 발견**: 이 5개 중 **GRO-02·INT-03·EXE-03 셋은 "미구현"이 아니라 "백엔드+BFF는 있는데 capability로 등록되지 않았고 화면도 없는" 상태**다(§2.1 참조 — `draft_sns_content`/`make_location_brief`/`build_franchise_roadmap`가 전부 실코드로 존재). 반면 `PEO-03`·`MON-01`은 그런 흔적조차 없다(MON-01의 핵심 산식만 MON-02에 재사용됨).

**코드에는 있는데 원 16개 목록에 없던 것**: `inc01`(매장 Incident Commander, F09) — 원 SPEC의 5-서브시스템 분류에는 "사고/인시던트" 축 자체가 없었다.

### Q-2. 기획서의 화면 목록은 몇 장이고, `web/app/**/page.tsx` 47장과 대조하면 무엇이 빠졌나?

- `docs/specs/` 안에서만도 화면 수가 **둘**이다: `SSOT_제품정의.md`(2026-06-28) = **16장**(S1~S16), `SPEC_화면_배선.md`(2026-08-17/18) = **48장**. 이 둘은 서로를 인용하지 않는 **병렬 인벤토리**다(§4).
- 실제 코드: `web/app/**/page.tsx` = **정확히 47개**(Glob 재확인, 사용자 제시 수와 일치). 48-화면 인벤토리와는 E0/G1/G2(셸·전역 요소, 별도 page.tsx 아님)만큼의 자연스러운 차이가 있고, 표본 점검 결과 40개 ✅ 화면 전부 실재를 확인했다.
- **빠진 것(SSOT 16장 기준)**: S11(인건비 요약) · S15(파일럿 리포트) · S16(내부 rollout 관리) — 이 3개는 48-화면 인벤토리에도, 실제 47페이지에도 대응 화면이 없다. 폐기를 설명하는 명시적 결정 문서를 찾지 못했다(D10처럼 근거가 있는 게 아니라 조용히 사라진 것으로 보인다 — §4).
- **48-화면 인벤토리에서 빠진 것(코드 기준 역방향)**: `ops/tasks`·`ops/sessions/[sessionId]` 2개 화면이 실제로 존재하는데 48-인벤토리엔 ID가 없다(PLAN_54 이후 추가분으로 보임, §2.2).

### Q-3. "production level 구현"을 막는 것이 코드 부재인 항목과 외부 게이트인 항목을 갈라라

**코드 부재 — 개발로 풀 수 있음**:
- EXE-03·INT-03·GRO-02 — 화면 배선(백엔드·BFF는 이미 있다)
- LAB-01 — 화면(인건비 요약) 부재
- 에이전트 대화 표면 T4 집행 — 4개 구체적 코드 갭(§2.3)
- INC01 — 에이전트 경로의 dangling ref(`incidents.py:616`)를 실제 저장소 참조로 교체
- GRO-01 — 원 스펙대로 하려면 외부 리뷰 플랫폼(네이버/카카오맵/구글/배달앱) 웹훅 연동 자체를 신규 개발해야 함(현재는 0건)

**외부 게이트 — 개발로 못 풂**:
- **LAB-01** 최종 확정 — 독립 노무 전문가의 **Ed25519 서명** 필요(`AGENTS.md`, `TECH_SPEC.md:504`). "코딩 에이전트가 이 사인오프를 대신하거나 readiness 값을 임의로 바꾸면 안 된다"고 명시.
- **MON-01** — "법무: 세무(MON-01)는 Phase 2 착수 전 확인 필요"(`TECH_SPEC.md:509`). 법무 확인이 선행되지 않으면 Phase 2 자체가 시작되지 않는 구조.
- **카카오 알림톡** — 비즈니스 채널·템플릿 심사(벤더), 파일럿은 근무·출퇴근·업무지시 알림만 개방 방침.
- **POS 실배선** — 파트너사 연동 필요.
- **GCP 인프라** — WIF·Secret Manager·protected `production` environment·실 tenant baseline(운영 자원 확보).
- **INC01** — PLAN_43의 reviewed runbook·forbidden-action 안전 검토는 "사람 검토" 게이트로 남아있음(`TECH_SPEC.md:505`).

### Q-4. 문서끼리 어긋나는 지점

→ §4에서 전부 나열.

---

## 4. 문서 간 불일치 (전부 나열 — 어느 것도 조용히 한쪽을 택하지 않았다)

1. **PEO-02 재정의가 문서 내부에서도 완전히 반영되지 않았다.** `내가게매니저_제품SPEC_v1.0.md` 본문(§8.1, 1013줄)은 "PEO-02=출퇴근·근태, 노무계산은 LAB-01로 분리"라고 스스로 정정했는데, 같은 문서의 부록 §20.1(1577줄)은 여전히 "PEO-01/02/03 = 스케줄러/**노무**/직원앱"이라는 옛 이름을 쓴다. **한 문서 안에서 본문과 부록이 어긋난다.**

2. **F01~F10(2026-08-24, 최신) vs 16-모듈 목록(2026-06~07, 구): 4개 모듈이 최신 기획에서 완전히 자취를 감췄다.** MON-01(세무)·PEO-03(직원관리앱)·INT-03(상권분석)·EXE-03(프랜차이즈로드맵)은 F01~F10 어디에도 연결되지 않는다. 이것이 "의도적 스코프 축소"인지 "누락"인지 설명하는 문서를 찾지 못했다 — SPEC_화면_배선의 D10처럼 명시적 결정 기록이 없다.

3. **inc01(사고 지휘)은 구 SPEC의 5-서브시스템 분류에 자리가 없다.** F09/Agentic 문서와 코드 카탈로그에서만 존재한다. `SPEC_화면_배선.md:162-164`도 자인한다: "`/store/incidents`(사고—점주)는 스토리보드에 독립 ID가 없다... 다음 스토리보드 개정에서 ID를 받아야 한다."

4. **GRO-01의 의미가 코드에서 조용히 재정의됐다.** SPEC 원문(`제품SPEC_v1.0.md:1133-1141`)은 "네이버/카카오맵/구글/배달앱 리뷰 자동응답(webhook 기반)"을 명시하는데, 코드의 `gro01`은 F08 고객문의 파이프라인의 `REVIEW_ISSUE` 하위 타입일 뿐이다(`customer_case.py:1,19`). 같은 ID, 다른 기능.

5. **화면 인벤토리가 3중으로 어긋난다.** 스토리보드(65장, docs/specs 밖) vs `SSOT_제품정의.md`(16장, S1~S16) vs `SPEC_화면_배선.md`(48장, B~G그룹) — 셋의 ID 체계가 전부 다르고, 후자 둘은 서로를 인용하지 않는다.

6. **`SPEC_화면_배선.md`의 "정본 위계"(§1, 42-50줄)가 `docs/specs/`를 아예 경유하지 않는다.** 원문 인용:
   ```
   prototypes/스토리보드/README.md   ← 화면 인벤토리
     > docs/application/30_온보딩_인증/31
     > docs/application/40_기능_화면/41·42
     > 이 문서(SPEC_화면_배선)
     > docs/plans/PLAN_49
   ```
   **`docs/specs/SSOT_제품정의.md`도 `SSOT_화면브레인스토밍.md`도 이 위계에 등장하지 않는다.** 이번 조사는 지시에 따라 `docs/specs/`에 한정했지만, 화면 설계의 실제 정본은 `docs/application/`과 `prototypes/스토리보드/`일 가능성이 높다 — 이 조사 범위 밖이다(§5).

7. **`SPEC_화면_배선.md` 자신이 스스로 두 번 진단을 뒤집은 기록을 남기고 있다**(문서 내부 불일치가 아니라, "한때 이렇게 적혀 있었다"는 자기 정정 사례들): G3(고객지원) 화면을 한때 "백엔드 없음"으로 잘못 기록했다가 실제로는 2026-07-13부터 있었음을 발견해 정정(298-322줄), F3(직원 근무표)을 착수가능(🟢)에서 착수불가(🟠)로 다시 내림(347-353줄). 문서 자체가 "화면 배선 문서도 코드와 어긋날 수 있다"는 것을 실증한다.

8. **`내가게매니저_제품기획서_v1.0.md:250`이 인용하는 "전략문서 4-1~4-9"(기능 9개의 원출처)를 이번 조사에서 찾지 못했다** — `docs/specs/` 안에 그런 이름의 문서가 없다(범위 밖 문서일 가능성, §5).

---

## 5. 내가 틀렸을 수 있는 자리

1. **Grep 도구의 한글 정규식 버그(§0)를 이번 세션에서 발견 후 즉시 재검증 루틴을 도입했지만, 세션 초반에 실행한 한글 포함 Grep 호출 전부를 재검증하지는 못했다.** 특히 "labor|payroll|인건비|노무"(web, 최초 호출) 결과 6개 파일은 이후 더 좁은 한글 키워드로만 재검증했다 — 원 4-term 패턴 그대로의 완전 재검증은 하지 않았다.

2. **`내가게매니저_Agentic_기능_사용자경험_상세기획_v1.0.md`의 F02~F10 개별 절 본문(전체 7,678줄 중 약 90%)을 읽지 않았다.** 그 안에 MON-01·PEO-03·INT-03·EXE-03에 대한 명시적 언급이나, 내가 놓친 세부 화면·기능 요구사항이 있을 수 있다.

3. **`project_description_internal`·`user_persona_flows_internal`의 페르소나별 상세 flow(§3 이후, 각 문서 300~500줄)를 읽지 않았다.** §2/§7 요약표만 근거로 삼았으므로, 그 표에 없는 세부 요구사항을 놓쳤을 수 있다.

4. **INT-02(POS 수요·인력예측)의 화면 상태 판정("부분/미확인")은 약한 증거에 기반한다.** "forecast" 리터럴 부재만 확인했고, 근무표·재고 화면 내부에 비가시적 신호로 흡수됐을 가능성을 배제하지 못했다.

5. **INC01의 완료도 판정은 2026-08-27 시점 코드 스냅샷 1회 확인에 근거한다.** `PLAN_50` Phase 3/4의 실제 진행 상황(문서로 확인 금지 지시에 따라 PLAN 문서를 열어보지 않았다)을 코드로만 재구성했으므로, 내가 못 본 최근 커밋에서 이미 해소됐을 가능성이 있다.

6. **PEO-03·MON-01을 "재편/흡수 추정"·"부분"으로 판정한 것은 내 해석이다.** D10처럼 명시적 폐기·재편 결정 문서를 찾지 못한 채 "아마도 다른 기능으로 흡수됐을 것"이라고 추정했다 — 실제로는 단순 누락이거나, 내가 못 찾은 문서(`docs/application/` 등, 조사 범위 밖)에 결정이 있을 수 있다.

7. **`web/app/[surface]/page.tsx`를 "구 프로토타입, 도달 불가"로 취급한 판단은 `AGENTS.md` 서술("정적 라우트가 동적 라우트를 가린다")에 의존했고, 이번 세션에서 그 셰도잉을 직접 재현·검증하지는 않았다.** 이 가정이 틀리면 §2.1의 여러 "화면 없음" 판정이 바뀔 수 있다.

8. **GRO-01의 화면 위치(`store/inquiries`에 흡수)는 직접 관찰이 아니라 추론이다.** `REVIEW_ISSUE` 타입이 `web/lib/api/generated.ts`·`web/lib/customer-intake.ts`·`web/lib/feature-views.ts`·`web/lib/manager-bff.ts`까지 배선된 것은 확인했지만, `store/inquiries/page.tsx` 자체에서 리터럴 매치는 없었다(공유 컴포넌트 경유로 추정).

9. **48-화면과 47-page.tsx의 완전한 1:1 대조표를 만들지 않았다.** 그룹 단위(B~G) 표본 점검으로 정합성을 확인했을 뿐, 낱장 전수 대조는 하지 않았다 — 그 사이에 내가 못 본 불일치가 더 있을 수 있다.

10. **테스트 커버리지는 판정 기준에 포함하지 않았다("도메인+API+화면" 3층만 확인).** 과제 지시의 판정표가 그렇게 정의했으므로 따랐지만, 실제 "production level" 여부를 논하려면 `test/` 커버리지도 함께 봐야 한다 — 이번 조사에서는 하지 않았다.

11. **`docs/specs/` 한정 지시를 지켰으나, 화면 설계의 실질적 정본은 `docs/application/`·`prototypes/스토리보드/`일 가능성이 높다(§4-6).** 그쪽을 열어보지 않았으므로, 이 보고서의 화면 관련 판정 중 상당수가 그 문서들을 보면 다르게 나올 수 있다.
