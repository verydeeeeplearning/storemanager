# PLAN_32B — OKF 공식 문서 코퍼스 (기능 구동 · golden셋 도출)

> **상태**: Tier 1 핵심 적재 GREEN (D-B1~B4 확정·LawDriver/golden/pgcrypto/코퍼스 manifest 구현·근로기준법145+최저임금법40+기간제법32=217조문 실적재·별표 vision docker 검증, 2026-06-26). 잔여=전14법령 대량적재·공고 cron(§5.3)
> **작성**: 2026-06-26
> **목적**: "이 제품이 알아야 하는 **공식 문서**가 무엇인가"를 기능 전체에서 역산해 OKF(지식 플레인)
> 코퍼스를 정의하고, 거기서 PLAN_32A의 다형태 golden셋을 **실제 코퍼스 기반**으로 도출한다.
> **상위 근거**: `docs/specs/내가게매니저_데이터소스_리서치_v1.0.md`(§0.1·§10.3), 제품SPEC §8~9, PLAN_00 §1.1.

---

## 0. 원칙 — 무엇이 "OKF 공식 문서"인가 (경계 정의)

데이터소스 리서치 §0.1이 소스를 구분한다. **혼동 금지**:

| 소스 종류 | 정체 | 본 코퍼스 포함? |
|---|---|---|
| **OKF** | 큐레이션 지식(법령 근거·매뉴얼·톤·해석) | ✅ 본 문서 대상 |
| **RULE-DATA** | 요율·최저임금·산식 = **코드+테이블**(버전관리) | ❌ 코드(법령 본문 아님) |
| **OFFICIAL-API** | 지원금·날씨·상권 = **라이브 API** | △ 공고 본문만 OKF 인입 |
| **USER-INPUT / SELF** | 테넌트 매뉴얼·사진·원가 | ❌ 테넌트 private(공식 문서 아님) |

**§10.3 결정적 원칙 (가장 중요)**: 법령은 **계산을 주지 않는다 — "근거 텍스트"를 줄 뿐.**
→ OKF에 적재하는 법령은 `RuleReference` concept으로 **(a) 면책·설명의 인용 (b) "어느 조문 근거인지"
추적 (c) 사용자에게 "관련 조항" 링크** 에만 쓴다. **계산은 코드+요율테이블(RULE-DATA)이 SoT.**
법령 본문을 LLM이 파싱해 산식을 유도하면 재현성이 깨진다(금지).

**따라서 "OKF 공식 문서" = 두 부류뿐**:
1. **준정적 — 법령/고시 본문**(근거·인용용, 개정 시 갱신). global `law_common` workspace.
2. **동적 — 지원사업 공고문**(MON-03, 라이브 인입·LLM 추출). global 또는 분류별 workspace.

(테넌트 매뉴얼·SOP·브랜드 톤은 OKF지만 **테넌트 private workspace** — "공식 문서"가 아니라 본 문서 범위 밖.)

---

## 1. 기능 → 필요 공식 문서 매핑 (capability-driven 역산)

> Phase 1 활성 capability와 파일럿 업종(외식/카페 — 청춘로 커피)을 총체적으로 고려.

| Capability | 상태 | 필요 공식 문서(근거) | 용도(OKF에서) |
|---|---|---|---|
| **PEO-01 스케줄러** | 활성 | 근로기준법(근로시간·휴게·주휴·주52h) | 스케줄 제약 **근거 링크**·설명 |
| **PEO-02 출퇴근·근태** | 활성(PLAN_35) | 근로기준법(연장·야간·휴게·지각/결근 해석) | 근태 분류 룰의 **법적 근거** |
| **LAB-01 노무** ✅W0.5해제 | 활성(PLAN_36) | 근로기준법·최저임금법·4대보험 4법·근로자퇴직급여보장법·기간제법 | 수당/보험/퇴직금 계산의 **인용·면책·노무사 핸드오프 근거** |
| **MON-03 지원금** | 활성 | 지원사업 **공고문**(기업마당·K-Startup) | 매칭·자격요건 추출·신청서 초안 **근거**(동적 인입) |
| **EXE-01 매뉴얼/사진** | 활성 | (없음 — 테넌트 매뉴얼=private) | — |
| **MON-02 순마진** | 활성 | (없음 — 계산만) | — |
| **MON-01 세무** | Phase 2(세무사법 게이트) | 부가가치세법·소득세법(+국세청 고시) | 세금 추정 **인용**·세무사 핸드오프(코퍼스 선적재 가능, 노출은 P2) |
| **GRO-01/02 리뷰·SNS** | P1 생성만 | (없음 — 브랜드 톤=테넌트 OKF) | — |
| **INT-03 상권** | 활성 | (상권 데이터=API, 해석=테넌트 OKF) | — |

**업종 횡단(외식/카페 파일럿 — 모든 매장 공통 관심):**
| 영역 | 공식 문서 | 왜 |
|---|---|---|
| 식품위생 | **식품위생법 + 시행규칙**(영업신고·위생교육·별표) | 카페/외식 인허가·위생 핵심 |
| 임대차 | **상가건물 임대차보호법** | 자영업 최대 관심사(보증금·갱신·권리금) |
| 사업장 안전 | **산업안전보건법 + 시행규칙** | 직원 있는 사업장 의무(이미 인입 테스트 보유) |

---

## 2. OKF 공식 문서 코퍼스 (제안 — Tier 우선순위)

> 출처는 전부 **법제처 국가법령정보 OPEN API**(`lawService.do`, 조문단위, OC키 — 데이터소스 §10.3·§11
> 실존검증 완료) = **공개·무료·합법**. PII 0(공개 법령) → **국외이전 게이트 무관**(임베딩 자유).

### Tier 1 — Phase 1 활성 capability 직접 근거 (즉시 적재)
1. **근로기준법** (+ 시행령) — PEO-01·PEO-02·LAB-01
2. **최저임금법** (+ 고용노동부 최저임금 고시) — LAB-01
3. **국민연금법 · 국민건강보험법 · 고용보험법 · 산업재해보상보험법** (4대보험 4법) — LAB-01·PEO-02
4. **근로자퇴직급여 보장법** — LAB-01(퇴직금)
5. **기간제 및 단시간근로자 보호법** — 아르바이트 비중 高

### Tier 2 — 업종(외식/카페 파일럿) 횡단
6. **식품위생법** (+ 시행규칙·별표) — 영업·위생
7. **상가건물 임대차보호법** — 임대차
8. **산업안전보건법** (+ 시행규칙) — 사업장 안전 (이미 인입 검증 보유)

### Tier 3 — 동적(라이브 인입, 정적 코퍼스 아님)
9. **지원사업 공고문** — 기업마당 `bizinfoApi.do` + K-Startup, cron 인입·LLM 추출 → OKF(`source_url`·공고ID·추출일·confidence). **MON-03 전용, 별 파이프라인**(E3).

### Tier 4 — Phase 2(세무사법 게이트 후 노출, 코퍼스는 선적재 가능)
10. **부가가치세법 · 소득세법** — MON-01

> **개인정보보호법**도 횡단 후보(직원·고객 데이터 처리 근거)이나, 이는 *우리 제품의 컴플라이언스 근거*라
> 코퍼스보다 D7 동의 overlay에 가깝다 — Tier 2.5로 보류(사용자 판단).

---

## 3. 형태 분류 → PLAN_32A golden셋 도출 (agnostic 검증을 실제 코퍼스로)

> golden셋은 임의 문서가 아니라 **위 코퍼스에 실제 존재하는 형태**를 대표해야 한다(현실 정합 + agnostic).

| golden 형태 | 코퍼스 실례 | 출처 | 특성 |
|---|---|---|---|
| ① 법령 조문(native text) | 근로기준법 본문 | 법제처 `target=law` | 조/항/호 구조, 텍스트 |
| ② 별표·요율표(표 중심) | 최저임금 고시표·4대보험 요율표·식품위생법 별표 | 법제처/고시 | 표·서식 |
| ③ 지원사업 공고(혼합) | 기업마당 공고 PDF/HWP | 기업마당 | 표+자격요건+본문 혼합 |
| ④ 신고 서식(office 양식) | 영업신고서·각종 서식 | 정부 공개 양식 | hwp/docx 폼 |
| ⑤ 스캔/이미지(OCR) | 옛 고시 스캔본 | 합성/공개 | image-heavy (L1c·held-out) |
| ⑥ **영구 held-out 1종** | 위 중 1형태 고정 비노출 | — | overfitting 방어(L5) |

→ PLAN_32A §5 P0의 "다형태 3종"을 이 **6종**으로 확장·구체화. 전부 **공개/합성 → PII·저작권 안전**.

---

## 4. 인입 경로·거버넌스

| 항목 | 정책 |
|---|---|
| workspace | Tier 1·2·4 법령 = global `law_common`(전 테넌트 read). Tier 3 공고 = `law_common` 또는 분류별 |
| trust_level | 법령=공식 출처라 `tenant_admin`/`official` 수준(단 추출 엔티티는 `agent_generated`·자동승급 0, D10) |
| 국외이전 | 공개 법령=PII 0 → OpenAI 임베딩 **자유**(게이트 무관). 공고문도 공개. ✅ 결정2(동의서)와 무관하게 진행 가능 |
| 갱신 | 법령 개정 시 재인입(`effective_from` 추적). 고시(요율)는 RULE-DATA(코드) 별도 |
| 인입 도구 | PLAN_32A 파이프라인(L1a 필터·L2 vision·D12·D10) — 별표/서식의 표·이미지는 L2 vision으로 검색가능화 |

---

## 5. 우선순위·실행 (제안)

```
P0(즉시): Tier 1(근로기준법·최저임금법·4대보험4법·퇴직급여·기간제) 법제처 인입
          → LAB-01·PEO-02 근거 링크 즉시 활용 + golden셋 ①②③ 확보
P1: Tier 2(식품위생·상가임대차·산안법) → 파일럿 업종 횡단 + golden셋 ④⑤
P2: Tier 3 공고 cron(E3, MON-03) — 동적 파이프라인
P3: Tier 4(부가세·소득세) 선적재 — MON-01 Phase 2 노출 대기
```

법제처 `lawService.do` 인입 어댑터(OC키, 조문단위)는 신규 **드라이버**(데이터소스 §10.3 파이프라인) —
기존 BizinfoDriver(공고)와 형제. 이건 자율 구현 가능(공개 API·키만 env).

### 5.1 진행 — LawDriver 구현 + 라이브 검증 (2026-06-26)
- ✅ **D-B1 확정**: Tier 1·2 + **Tier 2.5 개인정보보호법 포함**(사용자 결정).
- ✅ **D-B3 OC키**: 발급·`LAW_OC` env(.env.local, gitignore) 주입 완료. **라이브 검증 OK**.
- ✅ **D-B4**: 세법(Tier 4) **선적재 진행**(코퍼스만, MON-01 노출은 P2).
- ✅ **D-B2 golden 형태**: 개발자 판단으로 §3의 6형태 채택(목표=agnostic 검증).
- ✅ **LawDriver 구현**: `src/infrastructure/drivers/law.py`(BizinfoDriver 형제, BaseDriver 조립).
  `lawService.do`(target=law, OC=credential_ref) → `LawText[]`(조문단위 정규화·#text/단건 방어).
  9 테스트 GREEN(mapper 단위 5 + fetch 통합 4: egress allowlist·raw OC 거부). ruff/mypy 클린.
- ✅ **라이브 실측**(근로기준법 MST=265959): UTF-8 응답, `법령`→`기본정보`/`조문`/`별표`,
  **145 조문** 추출, 조문단위 키(조문번호·조문제목·조문내용) normalizer와 정합 확인.
### 5.2 진행 — 전 경로 실적재 (RALPH, 2026-06-26)
- ✅ **lawSearch 헬퍼**(법령명→MST) + **composition build_law_driver**(CredentialInjectingTransport, OC).
- ✅ **LawText→OKF concept**(`okf/law_concept.py`, source_type=law_ref·trust=official·결정론 cid) +
  **composition ingest_law**(fetch→map→AgeOKFAdapter.upsert law_common).
- ✅ **라이브 e2e 적재**(`test_law_ingest_live.py`): 실 법제처→실 OpenAI 임베딩→kp-db law_common→검색
  회수, **근로기준법 8조문 실적재 PASS**(richness-first). skip-if-no-key.
- ✅ **golden 러너**(`golden_runner.py`+`golden_loader.py`+`test/data/golden/` 6형태 JSON): 형태별 (2026-10-07 PLAN_70 B5: `golden_loader.py` 는 `test/support/` 로 옮겼다)
  결정론 baseline + **영구 held-out 분리**(L5). PLAN_32A P0 충족.
- ✅ **pgcrypto at-rest**(`okf/at_rest.py`, A10): pgp_sym 암복호·`okf_source_audit` 암호화 컬럼·
  잘못된 키 실패·멱등. **경계: 검색 chunk=평문(LightRAG·DB-level 암호화 영역), 비검색 민감 원본=
  pgcrypto 컬럼 암호화**(키=`AT_REST_KEY` env).
### 5.3 진행 — 코퍼스 일괄 적재 + egress + vision 배선 (RALPH, 2026-06-26)
- ✅ **코퍼스 manifest**(`okf/law_corpus.py`): Tier 1·2·**2.5 개인정보보호법**·4 법령 14종(D-B1).
- ✅ **ingest_corpus**(composition): manifest 순회·법령별 카운트·부분 실패 격리·driver 1회 재사용.
  **build_law_egress_policy**(provider_allowlist=`www.law.go.kr`)로 egress allowlist 강제.
- ✅ **vision 워커 배선**(`build_okf_ingest_vision`): ModelGateway 경유 vision_model_func 조립
  (egress-0·purpose=okf_ingest) → `build_rag_anything(vision_model_func=…)` 주입용(별표 vision 연결).
- ✅ **실 선적재**: Tier1 핵심 노무법령 라이브 적재 — **근로기준법 145·최저임금법 40·기간제법 32 =
  217 조문**이 kp-db law_common에 실 OpenAI 임베딩으로 적재(distinct 217, 데이터 유실 0).
- ✅ **cid 충돌 버그 수정**: 가지조문(제50조의2)·편장절 row가 조문번호를 공유해 cid 충돌→유실되던
  문제를 **조문키(article_key) 디스크리미네이터**로 해결(217 upsert=217 distinct 확인).
- ✅ **별표 vision docker 실검증(2026-06-26)**: vision-aware OpenAI provider(`make_openai_vision_provider`)
  + composition `build_okf_openai_vision`(ModelGateway 경유 vision_model_func, egress-0) →
  `build_rag_anything(vision_model_func=…)` 배선. `smoke_vision.py`로 실 법령 PDF(law.pdf) 인입:
  **multimodal 249개(image/table/equation) 검출, vision(gpt-4o)으로 48/249 처리 확인, role_llm_funcs
  에러 0**(R1 버그 해소 입증). 표/별표가 vision 캡션으로 검색가능화. 비용 제한 위해 일부 처리 후 중단
  (smoke 기본 end_page=5로 반복 저렴). host 단위 5테스트 GREEN(provider 변환·키없음 None).
- ⏳ **잔여(후속)**: Tier 1·2·2.5·4 전 14법령 대량 적재(현재 핵심 3법령)·운영 cron 적재(배포 묶음 G).

---

## 6. 사용자 결정 필요 (이 분석의 확정 포인트)

- **D-B1**: Tier 1·2 법령 목록 **확정**(위 10종) — 추가/제외할 법령? (예: 개인정보보호법 Tier 2.5 포함 여부)
- **D-B2**: golden셋 6형태·공개+합성 출처 **확정** (PLAN_32A P0 입력)
- **D-B3**: 법제처 OC키 발급(공개 API·무료, 이메일 ID 기반) — env 주입(키 값만 사람, 발급은 즉시)
- **D-B4**: Tier 4(세법) 선적재 시점 — 지금 코퍼스만 넣을지, MON-01 P2까지 보류할지

> **비결정 사항(자율 진행)**: 법제처 인입 드라이버 구현·golden셋 수집/러너·PLAN_32A 파이프라인 적용은
> 위 목록 확정 후 코드로 바로 진행. PII 0(공개 법령)이라 국외이전 게이트 무관.

---

## 변경 로그
- 2026-06-26: 최초 분석. 데이터소스 리서치 §10.3(법령=근거)·기능 전체 매핑 기반 코퍼스 Tier 1–4 +
  golden 6형태 도출. 사용자 결정 D-B1~B4 제시.
