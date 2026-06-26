# cowork-plugins × k-skill × Store OS — 자영업자 문제해결 분석·brainstorming

> **작성**: 2026-06-26 · **목적**: 두 외부 repo(`modu-ai/cowork-plugins`, `NomaDamas/k-skill`)를 정밀 분석하고, 우리 Store OS(내 가게 매니저) 컨셉에 그 기능을 조합해 자영업자 당면문제를 어떻게 풀 수 있는지 brainstorming.
> **권한**: 참고/벤치마크 전용(advisory). 외부 코드는 실행 의존이 아니다. 충돌 시 SPEC/`ports.py`/PLAN이 우선(HARNESS_PROTOCOL §0). egress-0·Clean Arch·"법령=근거, 룰=코드"(§10.3) 정합 하에서만 차용.
> **분석 방식**: 두 repo `git clone --depth 1` 후 매니페스트·SKILL.md·agent·helper 직접 정독(클론 위치=세션 scratchpad, 프로젝트 트리 밖).

---

## 0. 한눈에 (TL;DR)

- **두 repo는 한 스택의 두 계층**이다. `cowork-plugins`(MoAI, 21 플러그인·108 스킬)는 **도메인 워크플로우 계층**, `k-skill`(약 101개 활성 스킬)은 그 아래 **데이터 접근 primitive 계층**이다. cowork-plugins가 k-skill을 **MIT 상류로 명시 크레딧**하고, 일부 스킬(real-estate-search·mfds-safety·court-auction·korean-stock)은 **동일한 NomaDamas hosted proxy**로 라우팅한다.
- **우리 Store OS 매핑**: k-skill ≈ 우리 **Driver 계층**(PLAN_02, BaseDriver+CredentialInjectingTransport), cowork-plugins ≈ 우리 **Capability/OKF 워크플로우 계층**(PLAN_03~06·35·36). 즉 *k-skill은 "어떻게 가져오나", cowork-plugins는 "그걸로 무엇을 만드나"*.
- **철학이 거의 동일**하다. k-skill `biz-health-check`의 설계원칙 — *"점수·등급·위험 판정을 산출하지 않는다. 사실+출처+조회시각만 병렬, 판단은 사용자 몫"* — 은 우리 데이터소스 §10.3(법령=근거·룰=코드)·SPEC §5.1(판정은 결정적 룰엔진, RAG는 근거)과 **글자 그대로 일치**한다. cowork-plugins의 면책·"사용하지 말아야 할 때"·"추정 금지"는 우리 ActionRiskTier·자동제출 금지(T3/R4)와 같은 자세다.
- **차용 가치 핵심 3가지**: ① **워크플로우 SSOT 패턴**(SKILL.md = interview→extract→analyze→generate→AI-slop chain + references/ rate table) ② **coordinator(agent) 오케스트레이션**(스킬을 순차 체이닝) ③ **품질 게이트**(모든 텍스트 산출물 → ai-slop-reviewer → humanize-korean). 우리는 이걸 **프롬프트가 아니라 코드/계약**으로 흡수해야 한다(SPEC §5.1).

---

## 1. 두 repo의 관계 (layering)

```
┌─────────────────────────────────────────────────────────────┐
│  cowork-plugins (MoAI)  — 도메인 워크플로우 / 산출물 계층      │
│  21 plugins · 108 skills · agent(coordinator) · 품질게이트     │
│  "상권 PDF → 타당성 보고서", "광고 xlsx → 진단 리포트"          │
│        │ 일부 스킬이 k-skill을 port/credit (MIT)               │
│        ▼                                                       │
│  k-skill (NomaDamas) — 데이터 접근 primitive 계층             │
│  ~101 active skills = SKILL.md + scripts/*.py (typed CLI)      │
│  "사업자상태 조회", "공시지가 조회", "법령 검색"               │
│        │ 공공/공개 API·웹 read-only                           │
│        ▼                                                       │
│  k-skill-proxy (Cloud Run, asia-northeast1) — 운영키 보관      │
│  키 필요 upstream만 proxy 경유, 공개 endpoint는 직접 호출      │
└─────────────────────────────────────────────────────────────┘
```

**우리 Store OS와의 대응**:

| 외부 계층 | 외부 구현 | Store OS 대응 | 정합 포인트 |
|---|---|---|---|
| k-skill primitive | `scripts/*.py` typed CLI + proxy | **Driver**(PLAN_02 `BaseDriver`·`CredentialInjectingTransport`) | egress-0(우리는 ModelGateway/allowlist), `cred://` 주입 = proxy 운영키 보관과 동형 |
| cowork-plugins skill | `SKILL.md` 워크플로우 | **Capability use case + OKF `SkillReference`/`Runbook`** | interview→rule→draft→HITL = 우리 capability 루프(SOODA) |
| cowork-plugins agent | coordinator `.md` | **LangGraph 그래프 / subagent task** | 스킬 순차 체이닝 = 우리 그래프 노드 시퀀스 |
| 품질 게이트 | ai-slop-reviewer→humanize-korean | **eval→promotion(PLAN_11)·OKF 톤** | 산출물 후처리 결정성 |

---

## 2. cowork-plugins 정밀 분석

### 2.1 아키텍처

- **구성**: 21개 독립 플러그인(`moai-*`) + 108 도메인 스킬. 한국 B2B 특화(K-IFRS·국세청 표준양식·근로기준법·MFDS·MOLIT·KRX·IROS). MIT. v2.2.0(2026-05-09).
- **설치 모델**: `moai-core` **먼저 설치**(오케스트레이터/라우터 제공) → 플러그인 개별 설치.
- **플러그인 = `.claude-plugin/plugin.json`(매니페스트) + `skills/` + `agents/`**.
- **스킬 = 자기완결 `SKILL.md` + (옵션) `references/`**. 프론트매터: `name`·`description`(트리거 발화 예시 다수)·`user-invocable`·`version`.
- **agent = coordinator `.md`**: 프론트매터(`name`·`description`·`tools`·`model`·`effort`) + "언제 사용하나" + "워크플로우"(특정 스킬 순차 호출) + "환경 제약"(허용 tool 한정) + "품질 게이트".
- **번들 MCP 서버 8종**: dart(DART 공시)·korean-law(법령/판례)·wordpress·post-bridge(멀티채널 SNS)·typefully(X/Threads)·fal-ai(이미지/영상)·elevenlabs(TTS)·higgsfield(시네마틱).
- **NomaDamas proxy 재사용**: 공공데이터 스킬(real-estate·mfds·court-auction·korean-stock)은 NomaDamas hosted proxy 경유 → 사용자 API 키 불요.
- **전역 품질 게이트(불변식)**: *모든 텍스트 산출물* → `moai-core:ai-slop-reviewer`(AI 패턴 탐지·교정) → 한국어 산출물은 추가로 `moai-content:humanize-korean`(10범주×40+ AI-tell 패턴 SSOT). HTML은 `html-report` 체이닝.
- **문서 출력**: `moai-office`(HWPX·DOCX·XLSX·PPTX·PDF).

### 2.2 SKILL/Agent 구조 해부 (anatomy)

**SKILL.md 표준 골격** (sbiz365-analyst·tax-helper·meta-ads-analyzer 공통):

```
---
name / description(트리거 발화 예시) / user-invocable / version
---
# 제목
## 분석 철학            ← "숫자 나열 아니라 의미를 소상공인 언어로"
## 트리거 키워드
## 워크플로우 (Step 0..N)
  Step 0  선행조건 확인(예: PDF 첨부)
  Step 1  인터뷰(한 번에 N개 질문 — 관점·논조 결정)
  Step 2  데이터 추출(체크리스트 + 누락은 "데이터 없음" 명시)
  Step 3  분석(N대 분석 + 점수 산정, 세부는 references/)
  Step 4  산출물 생성(moai-office 위임, 기본 생성 금지)
  Step 5  AI 슬롭 검수 → humanize-korean (서술 본문만, 표·수치 제외)
## 책임 경계            ← 인접 스킬로 위임("이건 X 스킬")
## 주의·면책            ← "참고자료", "전문가 상담", "추정치 주석"
## 관련 스킬 / 후처리 체인
## 이 스킬을 사용하지 말아야 할 때   ← 명시적 negative boundary
references/             ← rate/scoring SSOT("변경 시 이 파일만 갱신")
```

**핵심 설계 특징**:
1. **인터뷰 우선** — 분석 전에 업종·예산·목적을 한 번에 수집해 *관점*을 고정(우리 PEO-01 입력/동의 게이트와 동형).
2. **references/ = RULE-DATA SSOT** — tax-helper의 `references/2026-rates.md`(4대보험 요율), sbiz365의 `feasibility-scoring.md`(4축 점수). *"변경 시 해당 파일만 갱신"* = 우리 룰엔진 2-레이어의 요율 테이블(effective_from 버전관리)과 **정확히 같은 패턴**.
3. **AI-slop 체인은 서술 본문에만, 표·수치는 제외** — 결정적 산출물 보호(우리도 룰엔진 출력은 LLM 후처리 금지).
4. **negative boundary 명시** — "사용하지 말아야 할 때" + 책임 경계 위임. 범위 번짐 방지.

**Agent(coordinator) 예 — `business-grant-coordinator`**:
```
sbiz365-analyst(현황·자격 진단)
  → kr-gov-grant(적합 지원사업 매칭·신청서 초안, WebSearch로 공고 확인)
  → consulting-brief(신청 전략·보완 포인트)
  → ai-slop-reviewer → humanize-korean
품질게이트: "지원 자격·마감일·제출 요건은 사실 그대로 보존, 추정 금지"
```
→ 우리 식으로는 **MON-03 그래프**: `okf_view`(자격 근거) → `grant_match`(BizinfoDriver) → `draft_generate`(L1/R2) → 사람 제출 handoff(자동제출 금지 T3).

### 2.3 도메인별 구성 (사용자 요청 4영역)

#### (A) 비즈니스 전략 — `moai-business`(10) + `moai-bi`·`moai-sales`·`moai-operations`·`moai-pm`

| 스킬 | 하는 일 | 구조 특징 | 우리 매핑 |
|---|---|---|---|
| `sbiz365-analyst` | 소상공인365 상권 PDF → 5대 분석 + 창업 타당성 점수(4축 80/60) → Word 보고서 | PDF 인입→인터뷰→추출→점수→docx→slop. references 3종(data-fields/analysis-guide/feasibility-scoring) | **INT-03 상권브리핑** + OKF 인입(PLAN_32A) |
| `kr-gov-grant` | 정부·지자체 지원사업 매칭 + 신청서 초안(K-Startup/BIZINFO) | WebSearch 공고확인, 자격 추정 금지 | **MON-03 지원금**(이미 BizinfoDriver+data.go.kr GREEN) |
| `market-analyst` | 산업 단위 시장조사 | sbiz365(오프라인 상권)와 책임분리 | INT-02/03 |
| `real-estate-search` | MOLIT 실거래가 | k-skill port | INT-03 입지(§5.3) |
| `consulting-brief`·`strategy-planner`·`startup-launchpad` | 컨설팅 브리프·전략·창업 로드맵 | 텍스트 산출물+slop 체인 | EXE-03 프랜차이즈 로드맵 |
| `ai-diagnostic`·`daily-briefing` | 사업 진단·일일 브리핑 | — | (대시보드) |
| (bi) `executive-summary` | 경영진 1-pager(KPI+의사결정 옵션, K-IFRS·KOSIS·DART) | moai-content/office 체이닝 | 본사 대시보드 |
| (operations) `vendor-manager`·`process-manager`·`status-reporter` | 벤더관리·결재프로세스·상태보고 | — | **INT-01 거래처 실사**, 본사 운영 |

#### (B) 법률 · 재무 · 세무 — `moai-legal`(5) + `moai-finance`(6) + `moai-hr`(5, 노무)

| 스킬 | 하는 일 | 구조 특징 | 우리 매핑 |
|---|---|---|---|
| (legal) `contract-review` | 계약서 검토(민법/상법) | 위험조항 식별, 판정 아님 | OKF 근거 + EXE/거래처 |
| (legal) `compliance-check` | PIPA/ESG 컴플라이언스 | 체크리스트형 | **PLAN_37 D7 동의·개인정보** |
| (legal) `nda-triage`·`legal-risk`·`iros-registry-automation` | NDA·법적위험·등기부 자동화 | iros=k-skill port(수동결제 handoff) | INT-01 실사 보조 |
| (finance) `tax-helper` | 3.3% 원천징수·종소세·부가세·홈택스 캘린더 | **계산 + references/2026-rates.md SSOT**, 신고대행 금지·세무사 면책 | **LAB-01/MON-01 룰엔진 2-레이어와 동형** |
| (finance) `financial-statements`·`close-management`·`variance-analysis` | K-IFRS 재무제표·월말결산·예실분석 | — | MON-02 순마진 확장 |
| (finance) `court-auction-search`·`korean-stock-search` | 법원경매·KRX 시세 | k-skill port(proxy) | (참고) |
| (hr/노무) `draft-offer` | 근로계약서 초안 | 표준양식 | **PLAN_36 LAB-01** + EXE 직원 |
| (hr/노무) `employment-manager` | 4대보험·연차·퇴직금 | rate 기반 계산 | **LAB-01**(4대보험 요율=RULE-DATA) |
| (hr/노무) `resume-screener`·`draft-offer`·`people-operations`·`performance-review` | 채용·평가 | — | PEO-01/03, §5.2 채용 watcher |

> **핵심**: `tax-helper`·`employment-manager`는 **계산 코드 + references rate SSOT + 면책 + 신고/확정 금지** 구조다. 이는 우리가 LAB-01(PLAN_36)·MON-01에서 채택한 **룰엔진 2-레이어(계산=코드+요율테이블 / 근거=법제처 OKF RuleReference)**, 자동제출 금지(R4), 노무사/세무사 HITL과 **완전히 같은 설계**. → 우리 설계가 검증된 패턴임을 교차확인.

#### (C) 콘텐츠 — `moai-content`(11~17) + `moai-media`(7)

| 스킬 | 하는 일 | 우리 매핑 |
|---|---|---|
| `card-news` | 카드뉴스(13KB 워크플로우, 슬라이드 구성) | **GRO-02 SNS 콘텐츠** |
| `product-detail`·`detail-page-planner`·`landing-page` | 상세페이지·랜딩 | (커머스) EXE/GRO |
| `blog`·`social-media`·`newsletter`·`content-calendar`·`copywriting` | 블로그·SNS·뉴스레터·캘린더·카피 | **GRO-01/02** 콘텐츠 팩 |
| **`humanize-korean`** | 한국어 AI-tell 정밀 윤문(10범주×40+ 패턴 SSOT, 번역학 근거) | **전역 품질게이트**(모든 산출물 톤) |
| `korean-spell-check`(바른한글) | 맞춤법 | 산출물 QA |
| (media) `higgsfield-image/video`·`audio-gen` | 이미지/영상/음성 생성(MCP) | (Phase 2+ 콘텐츠) |

> **차용 1순위 = `humanize-korean`의 철학**: AI-tell 패턴을 SSOT로 코드화해 *결정적으로* 윤문. 우리 OKF 톤/브랜드 보이스에 동일 적용 가능(프롬프트가 아니라 룰 테이블).

#### (D) 마케팅 · 광고 — `moai-marketing`(8~12) + `mcp/moai-ads-audit`

| 스킬 | 하는 일 | 구조 특징 |
|---|---|---|
| `meta-ads-analyzer` | 메타 광고 xlsx → 9 분석모듈·노출지면×연령×성별 4D 교차 → 🟢🟡🔴 강도별 액션 → HTML/DOCX/PPTX/MD | **사용자그룹(인하우스/대행사/소규모) 명시선택**, 7-Level 계층출력, references 매트릭스, 단정 금지·양면해석. (agricidaniel/claude-ads MIT 50-check 차용) |
| `campaign-planner` | 캠페인+광고 심리학 | references 기반 |
| `seo-audit`(네이버/카카오 GEO)·`sns-content`·`email-sequence`·`brand-identity`·`personal-branding` | SEO·SNS·이메일·브랜드 | — |
| `landing-page-conversion-audit`·`pixel-audit`·`performance-report`·`meta-ads-manager`·`target-script` | 랜딩진단·픽셀검증·성과보고 | 책임경계 명확(사후분석 vs 인프라진단) |

> **차용 핵심 = 🟢🟡🔴 강도별 액션 옵션**: "광고비 줄여라"라고 *단정하지 않고* 보수/중도/적극 3옵션 + 양면해석 제시. 이는 우리 **AutonomyLevel(draft/propose) + 결정은 점주**와 동형 — 마케팅처럼 정답 없는 영역에 적합한 출력 형식.

---

## 3. k-skill 정밀 분석

### 3.1 아키텍처

- **~101개 활성 스킬 = `SKILL.md`(프론트매터+워크플로우) + `scripts/*.py`(typed CLI helper)** (108 SKILL.md 중 legacy 2·test fixtures 5 제외). 프론트매터: `name`·`description`·`license`·`metadata{category,locale,phase}`.
- **proxy 아키텍처**: `k-skill-proxy`(Cloud Run, asia-northeast1, `k-skill-proxy.nomadamas.org`)가 **운영자 API 키 보관**. helper는 `KSKILL_PROXY_BASE_URL` env override → hosted default. **편입 규칙: upstream이 API 키를 요구할 때만 proxy 경유, 공개 endpoint는 skill이 직접 호출**.
- **BYOK-optional**: 사용자 로그인 "불필요"(proxy hosted) / "선택사항"(자기 키 있으면 풍부한 경로) / "필요"(본인 로그인·결제 핸드오프).
- **설계 원칙(CLAUDE.md)**: 크롤링 스킬은 *site-agnostic discovery 먼저*(공개입구·RSS/sitemap/정적 JSON/모바일·실패모드) → 그 다음 site-dependent 접근을 SKILL.md+helper에 *명시 패키징*. fallback 순서·실패모드 기록. 새 dependency는 기본 추가 금지(기존/공개 endpoint/좁은 proxy route 우선).
- **helper 구조**(`nts_business_registration.py`): argparse CLI, `resolve_proxy_base_url`(env→default), `normalize_business_number`(검증), `ApiError(status_code,url)`, 필드 길이 검증. 순수·결정적·typed.

### 3.2 자영업자 활용 SKILL 추출 (카테고리별)

| 카테고리 | k-skill | 비고(우리 활용) |
|---|---|---|
| **사업자·실사** | `nts-business-registration`(상태/진위), **`biz-health-check`(6종 교차 실사)**, `national-pension-workplace`(직원수/고지액), `nts-tax-delinquency`(체납명단), `fsc-corporate-info`(법인개요), `g2b-sanctioned-supplier`(부정당제재), `localdata-business-status`(208업종 영업상태), `corporate-registration-consulting`, `iros-registry-automation` | **§4.1 프로필 검증 + §5.5 거래처 실사**의 driver 원천 |
| **지원금·조달** | `kstartup-search`(15125364), `g2b-order-plan-search`(발주계획), `lh-notice-search`·`sh-notice-search` | MON-03. ⚠ kstartup 15125364 = **우리가 403 받은 그 데이터셋** → 우리는 data.go.kr 1421000/bizinfo로 피벗(검증 완료) |
| **상권·입지** | `real-estate-search`(MOLIT 실거래), `gongsijiga-search`(공시지가), `kakao-map`, `seoul-density`(혼잡도), `kosis-stats`, `parking-lot-search`, `daangn-realty-search` | INT-03(§5.3) |
| **세무·장부·법무** | `korean-jangbu-for`(장부 자동화, CODEF BYOK), `korean-law-search`(법령/판례), `korean-privacy-terms`(처리방침 생성), `k-dart` | MON-01·LAB-01 근거, §4.2 장부 인입, D7 동의 |
| **채용·노무** | `daangn-jobs-search`·`jobkorea-talent-search`·`saramin-talent-search`·`job-posting-match`, `national-pension-workplace` | §5.2 채용 watcher, PEO-01 |
| **가격·구매 인텔리전스** | `danawa-price-search`·`naver-shopping-search`·`coupang-product-search`·`daiso-product-search`·`olive-young-search`·`market-kurly-search`·`ohou-today-deal` | EXE-02 발주(§5.4) |
| **콘텐츠·마케팅** | `naver-blog-research`·`naver-news-search`·`korean-humanizer`·`korean-spell-check`·`korean-character-count`·`korean-slang-writing` | GRO-01/02 |
| **F&B 위생/폐기** | `mfds-food-safety`·`mfds-drug-safety`·`household-waste-info` | **EXE-01 §4.4 위생/폐기 seed** |
| **고객·예약(외식)** | `catchtable-sniper`(캐치테이블), `kakao-bar-nearby` | (참고) 예약/고객 |
| **문서(HWP)** | `hwp`·`rhwp-edit`·`rhwp-advanced` | 지원금/노무 양식 |

### 3.3 동작·설계 구조 — `biz-health-check` 사례 (자영업자 최고 레버리지)

```
입력: 사업자번호(+상호/지역/업종)
 → 6종 공공데이터 병렬 교차조회
    · 국세청 상태 / 국민연금 / 금융위 (proxy 경유, 운영 DATA_GO_KR_API_KEY)
    · 체납명단 / 인허가 영업상태 (무인증, 사용자 머신 직접)
 → 단품 스킬 helper 재사용(단일 진실원천)
 → 섹션별 결과 또는 unavailable+사유 (graceful degradation)
 → 사실 + 출처 + 조회시각만 병렬 (점수·등급·판정 없음)
```
**설계원칙(원문)**: *"점수·등급·'위험' 라벨을 산출하지 않는다. 사실+출처+조회시각만 병렬. 판단은 사용자 몫. 한 항목 실패해도 전체 막지 않고 그 항목만 정직하게 강등(unavailable+사유)."*

→ 이건 우리 **데이터소스 §10.3 + SPEC §5.1(RAG=근거, 판정=룰엔진)** 과 **동일 사상**. composite가 단품 helper를 재사용하는 패턴 = 우리 **capability가 공유 Driver/포트를 재사용**(contract-first)과 동형.

---

## 4. Store OS 정합성 매핑 (무엇이 이미 있고, 무엇을 차용하나)

| 외부 요소 | Store OS 현재 | 정합/차용 판단 |
|---|---|---|
| k-skill `nts-business-registration`/`biz-health-check` | **미보유**(drivers/에 nts 없음) | ✅ **차용 1순위** — §4.1 프로필 검증·§5.5 실사. data.go.kr 패턴(어제 E3) 재사용, 공개 API·R1 |
| k-skill `korean-law-search` | ✅ **LawDriver 구현됨**(law.py) | 완료 — 추가 불요 |
| k-skill `kstartup-search`(15125364) | ✅ data.go.kr 1421000/bizinfo로 피벗(403 회피) | 완료 — kstartup 제외 정당 |
| k-skill `localdata-business-status` | 미보유 | ✅ 차용 후보(§4.1 인허가 후보·R1, 무인증) |
| k-skill `mfds-food-safety`/`household-waste-info` | 미보유 | ✅ **EXE-01 §4.4 위생/폐기 seed** = OKF Tier 2 코퍼스(PLAN_32B) |
| k-skill `korean-jangbu-for` | 미보유 | △ §4.2 장부 인입(CODEF BYOK는 제외, CSV/XLSX만) |
| cowork `tax-helper`/`employment-manager` | ✅ LAB-01(PLAN_36)·MON-01 룰엔진 2-레이어로 설계됨 | 패턴 교차검증 완료 — references rate SSOT 차용 |
| cowork `sbiz365-analyst` | OKF 인입(PLAN_32A) substrate 보유 | ✅ INT-03 상권 + PDF 인입 워크플로우 차용 |
| cowork `humanize-korean` | 미보유 | ✅ **전역 품질게이트** 차용(OKF 톤 룰 SSOT) |
| cowork `meta-ads-analyzer` 🟢🟡🔴 | AutonomyLevel(draft/propose) 보유 | ✅ 출력형식 차용(강도별 옵션=정답없는 영역) |
| cowork agent coordinator | LangGraph 그래프 | ✅ 체이닝 패턴 = 그래프 노드 시퀀스 |
| 품질게이트 ai-slop→humanize | eval/promotion(PLAN_11) | ✅ 후처리 결정성 차용 |
| proxy(운영키 보관) | `cred://`+CredentialInjectingTransport | ✅ 동형 — 이미 보유 |

> **egress-0 주의**: cowork-plugins는 MCP/WebSearch/WebFetch를 직접 쓴다. 우리는 **모든 외부콜이 Driver/ModelGateway allowlist 경유**여야 한다(D7). 따라서 외부 helper를 *그대로 실행하지 않고* normalize 로직만 참고해 first-party Driver로 재구현(제안서 §7.2 원칙과 동일).

---

## 5. Brainstorming — 자영업자 당면문제 × skill 조합 솔루션

> 각 솔루션은 **우리 capability 루프(Sense→Orient→Decide→Act→Learn)** 위에 외부 skill 기능을 *벤치마크*로 얹은 형태. 모두 "근거 제공·초안·HITL handoff"까지만(자동 제출/확정 금지).

### S-1. "이 자리, 이 업종 — 들어가도 돼?" (창업/이전 타당성)
- **문제**: 자영업자의 가장 비싼 의사결정(입지·업종)이 직관에 의존.
- **조합**: sbiz365-analyst(상권 PDF 5대분석+타당성점수) + real-estate-search/gongsijiga(임대료·시세) + localdata-business-status(주변 동종 영업/폐업) + kosis/seoul-density(유동인구).
- **Store OS**: **INT-03 상권브리핑 v2**. PDF/공공데이터를 Driver로 인입 → OKF 근거 + 결정적 점수(4축) → "조건부 적합 + 보완전략" 보고서. 점수는 룰엔진, 해석은 출처라벨 분리.
- **경계**: "예상 매출=추정치" 주석 필수, 시세=과거신고가(현재가 아님) 라벨.

### S-2. "사업자번호 하나로 거래처/내 가게 건강검진" (실사·온보딩)
- **문제**: 거래처 사고(폐업·체납·제재) 사후 인지, 온보딩 프로필 오류→전 기능 false positive.
- **조합**: biz-health-check(6종 교차) = nts-business-registration + national-pension + nts-tax-delinquency + fsc-corporate-info + g2b-sanctioned + localdata.
- **Store OS**: **§4.1 프로필 검증(온보딩, R1)** + **§5.5 거래처 실사 카드**. 점수·판정 없이 사실+출처+조회시각만(§10.3). 섹션별 graceful degradation.
- **레버리지**: 온보딩 1회 정확화로 MON-03/MON-02 false positive 감소(제안서 §4.1 논거). **신규 driver 단 1개(nts)** 로 두 기능 동시 충족.

### S-3. "세금·노무 — 언제 뭘 내야 하고 얼마인가" (불안 해소)
- **문제**: 세무/노무 일정·금액 불확실 → 가산세·과태료 리스크.
- **조합**: tax-helper(홈택스 캘린더·3.3%·부가세) + employment-manager(4대보험·주휴·퇴직금) + korean-law-search(근거).
- **Store OS**: **LAB-01(PLAN_36)·MON-01** 그대로. 계산=룰엔진+요율 SSOT, 근거=법제처 OKF RuleReference, 신고=금지(T3), 고위험=세무사/노무사 HITL 패키지. **PEO-02 출퇴근 기록부 → LAB-01 수당계산** 체인이 이미 설계됨.
- **차용**: tax-helper `references/2026-rates.md` 같은 **요율 SSOT 파일 구조** + 홈택스 신고 캘린더(D-7/D-3 알림).

### S-4. "지원금 — 나한테 맞는 거 찾고 신청서까지" (현금 확보)
- **문제**: 공고 산재·자격 불명·신청서 작성 부담.
- **조합**: business-grant-coordinator(sbiz365 진단→kr-gov-grant 매칭→consulting-brief→신청서 초안) + g2b-order-plan(조달) + hwp 양식.
- **Store OS**: **MON-03 지원금 패키지(§4.3)**. 1차 BizinfoDriver + 2차 data.go.kr(둘 다 GREEN) → 자격 근거·D-7/D-3 마감알림·제출서류 체크리스트·HWP 초안 → 사람 제출 handoff(자동제출 금지).
- **차용**: coordinator의 **순차 체이닝 = MON-03 그래프 노드 시퀀스**, "자격·마감·요건 사실보존·추정금지" 게이트.

### S-5. "동네 단골 만들기 — 콘텐츠·리뷰·광고를 대신" (매출 성장)
- **문제**: 1인 운영자가 마케팅 대행 비용 부담, 시간 없음.
- **조합**: card-news/sns-content/blog(콘텐츠 팩) + naver-blog-research/naver-news(지역 키워드) + meta-ads-analyzer(🟢🟡🔴 광고 진단) + humanize-korean(AI티 제거) + korean-spell-check.
- **Store OS**: **GRO-01/02(Phase 2)** + 전역 품질게이트. 콘텐츠는 *초안*(L1/R2), 게시는 승인(R3). 광고는 강도별 옵션 제시(단정 금지). 가짜리뷰·평점유도·예산자동변경 영구금지(제안서 §8).
- **차용**: meta-ads-analyzer의 **사용자그룹(소규모 1인) 톤 + 🟢🟡🔴 옵션 + 7-Level 점진공개** 출력형식.

### S-6. "위생·폐기·매뉴얼 — 뭘 점검하고 인증해야 하나" (운영 표준)
- **문제**: EXE-01 사진인증의 "무엇을 인증?"이 불명확, F&B 위생기준 산재.
- **조합**: mfds-food-safety/household-waste-info(위생·폐기 기준) + hwp(기존 매뉴얼 인입) + OKF 체크리스트.
- **Store OS**: **EXE-01 §4.4**. MFDS/폐기 = OKF Tier 2 코퍼스(PLAN_32B, 인입 파이프라인 GREEN). 항목별 `requires_photo` 설정 → 현장 인증. 위생 "적합 판정" 금지(citation만).

### S-7. "사람 구하기 — 미충족 슬롯을 시장과 연결" (인력)
- **문제**: PEO-01 스케줄러가 반복적으로 인력 부족 슬롯을 못 채움.
- **조합**: daangn-jobs/jobkorea/saramin(시급·근무조건 watcher) + job-posting-match.
- **Store OS**: **§5.2 채용 watcher(Phase 2)**. 미충족 슬롯 반복 시에만 활성, 공개공고 기반 R0/R1, 유료열람·연락·제안은 금지(shortlist+handoff까지).

### Brainstorming 종합 — 우선순위(우리 plan 정합)
| 솔루션 | 신규 비용 | Phase 정합 | 권고 |
|---|---|---:|---|
| **S-2 실사/프로필**(nts 1개 driver) | 낮음 | Phase 1-now(§4.1) | ★ **즉시** — 온보딩 D7과 묶기 |
| **S-4 지원금 패키지** | 낮음(driver 보유) | Phase 1.5 | ★ HWP 초안+알림만 추가 |
| **S-3 세무·노무** | 중(요율 SSOT) | LAB-01/MON-01 진행 | 설계 검증됨, 요율 적재 |
| **S-6 위생/폐기 seed** | 낮음(OKF 보유) | EXE-01 §4.4 | OKF Tier2 코퍼스 |
| **S-1 상권** | 중(PDF 인입) | INT-03(Ph2) | OKF substrate 재사용 |
| **S-5 마케팅** | 높음(웹+다수) | GRO(Ph2) | 출력형식 차용, Phase 2 |
| **S-7 채용** | 중 | §5.2(Ph2) | 미충족 트리거 시 |

---

## 6. 채택 권고 (무엇을 어떻게 차용)

1. **차용 = 패턴, 실행 = first-party Driver**(egress-0). 외부 helper의 normalize/필드검증/proxy-resolve 로직만 참고해 `ports.py` 포트 + Driver로 재구현. 외부 코드 직접 실행·MCP 직결 금지.
2. **즉시 차용(저위험·고레버리지)**:
   - **SKILL.md 워크플로우 골격** → OKF `SkillReference`/`Runbook` 스키마(제안서 §7.1).
   - **references rate SSOT** → LAB-01/MON-01 요율 테이블(effective_from)·tax 캘린더.
   - **품질게이트(ai-slop→humanize-korean)** → 산출물 후처리 결정성(OKF 톤 룰).
   - **biz-health-check 사상**(사실+출처+조회시각, 점수 없음, graceful degrade) → §4.1/§5.5 + 전 capability 출력 규율.
   - **🟢🟡🔴 강도별 옵션** → 정답없는 영역(마케팅·발주) 출력형식.
3. **신규 Driver 1순위 = `nts-business-registration`**(공개 API·R1, data.go.kr 패턴 재사용) → S-2가 두 기능(§4.1·§5.5) 동시 충족.
4. **Phase 규율**: 웹 표면(F1/F2/F3) 미구현이므로 S-1/S-5/S-7은 Phase 2, S-2(프로필)만 Phase 1-now(온보딩 D7과 묶음). 나머지(S-4/S-6)는 기존 capability 보강.
5. **법무 경계 불변**: 신고·제출·자격확정·급여확정·세무사/노무사 대체·징계자동화 = 영구금지(제안서 §8 = 우리 T3/R4와 일치).

---

## 부록: 분석 산출 메타
- 클론: `cowork-plugins`(modu-ai, MIT, 21 plugins/108 skills/780 md, v2.2.0), `k-skill`(NomaDamas, MIT, ~101 active skills [108 SKILL.md − legacy/fixtures], proxy=Cloud Run).
- 정독: cowork `llms.txt`·12개 plugin.json·SKILL.md(sbiz365·tax-helper·meta-ads-analyzer)·agent(business-grant-coordinator); k-skill README·CLAUDE.md·SKILL.md(biz-health-check)·helper(nts_business_registration.py).
- 외부 repo는 scratchpad에만 클론(프로젝트 트리 밖). 본 문서는 advisory(연구노트), 정본 plan/SPEC을 대체하지 않음.
