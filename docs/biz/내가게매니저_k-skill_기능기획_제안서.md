# 내 가게 매니저 x k-skill 기능 기획 제안서

분석 시점: 2026-06-26  
대상 제품 문서:

- `C:\Users\aquap\Desktop\내 가게 매니저\docs\specs\내가게매니저_제품SPEC_v1.0.md`
- `C:\Users\aquap\Desktop\내 가게 매니저\docs\specs\내가게매니저_제품기획서_v1.0.md`

참조 분석:

- `C:\Users\aquap\Documents\주요 plugin 분석\k-skill_국내_자영업자_SKILL_분석.md`

분석 방식:

- subagent 1: 기존 PEO/MON/GRO/INT/EXE capability와 k-skill 매핑 검토
- subagent 2: Phase 1/2/3 로드맵과 MVP 최소 추가 기능 검토
- subagent 3: B2B 멀티테넌트 Store OS 아키텍처 변환 방식 검토
- subagent 4: 성장·마케팅·콘텐츠·상권 인텔리전스 기능 검토
- subagent 5: 법률·노무·세무·개인정보·공공데이터 리스크 검토
- verifier subagent: 최종 산출물의 SPEC 충돌, 누락, 과한 범위 점검

## 0. 현행화 노트 (2026-06-26 — 구현 상태 대비 검토 반영)

본 제안서를 현재 구현/기획 상태에 맞춰 trued-up 한 결과:

- **이미 구현 완료(제안→완료로 정정)**:
  - §7.3 `law_search`/`law_article_fetch` = **LawDriver 구현됨**(`src/infrastructure/drivers/law.py`, lawSearch.do→MST, lawService.do→LawText, PLAN_32B).
  - §4.3 지원금 driver = **BizinfoDriver GREEN+라이브 + data.go.kr 2차 라우트(`BizinfoDataGoKrDriver`) GREEN+라이브(total=1588)**.
  - §4.4 매뉴얼 인입 substrate = **OKF 인입 파이프라인(PLAN_32A/B RAG-Anything) 이미 구동**(MinerU→임베딩→4스토어, 법령 217조문 실적재). 4.4 신규분 = EXE-01 항목별 `requires_photo` + MFDS/폐기 seed 코퍼스(PLAN_32B Tier 2)뿐.
- **사실 정정**: 지원금 **2차 source = K-Startup → data.go.kr `1421000/bizinfo`**(K-Startup 데이터셋 승인 거부 403로 피벗, 라이브 검증 완료).
- **§9 명칭 충돌 = 해소됨(2026-06-26)**: SPEC/데이터소스 문서에서 `PEO-02`=출퇴근·근태(PLAN_35), `LAB-01`=노무 계산기(PLAN_36)로 정정 완료.
- **신규 driver는 사실상 `nts-business-registration`(§4.1) 하나** — 어제 만든 data.go.kr 패턴 재사용 → 저비용.
- **Phase 1 편입 주의**: 웹 표면(F1/F2/F3) 전부 미구현이라 4.1~4.4는 새 driver/표면을 요구 → "thin" 아님. Phase-1-now 정당 후보 = **4.1 프로필 검증**(PLAN_37 D7 온보딩 동의와 묶음), 4.2/4.3/4.4 → **Phase 1.5**.
- **contract-first**: §7.3 시그니처는 자유함수가 아니라 `src/domain/interfaces/ports.py` 포트로 선언 + `test_runtime_contracts.py` 단일 PR 동기화(HARNESS_PROTOCOL §5).

---

## 1. 결론

`NomaDamas/k-skill`은 `내 가게 매니저`의 production 런타임에 그대로 붙일 실행 의존성이 아니다. 제품 문서도 이미 k-skill을 "한국 도메인 패턴·엔드포인트 발견용 참고자료"로 한정하고, 핵심 driver는 자체 구현해야 한다고 정의한다.

따라서 기획 방향은 다음이 맞다.

| 방식 | 의미 | 적용 |
|---|---|---|
| 직접 활용 | SKILL.md의 업무 절차, 안전 경계, 실패 모드, 응답 구조를 제품 설계에 차용 | 대부분의 k-skill |
| 벤치마크 후 자체 구현 | 공식 API endpoint, normalize 방식, read-only 경계만 참고하고 Store OS driver로 재구현 | 지원금, 법령, 사업자 검증, 상권, 리뷰/콘텐츠 |
| 제외 | 로그인, 결제, 제출, 신고, 유료 열람, 계정 조작, 대량 크롤링 등 side-effect 또는 ToS/법적 위험이 큰 영역 | 홈택스 제출, 입찰, 자동 발주 결제, 리뷰 조작 |

가장 작고 실용적인 추가 기획은 Phase 1에 기능을 많이 늘리는 것이 아니라, MVP 4개(EXE-01, MON-03, PEO-01, MON-02)와 PLAN_37 overlay의 PEO-02 출퇴근·근태, LAB-01 노무를 안전하게 받쳐 주는 입력 품질과 산출물 완성도를 올리는 것이다.

1. `사업장 프로필 검증/자동완성`
2. `장부·원가 파일 인입 Lite`
3. `지원금 신청 패키지`
4. `매뉴얼 문서 인입 + 위생/폐기 기준 seed`

Phase 2에서는 돈을 낼 만한 확장 모듈로 `지역 마케팅 운영 루프`, `채용/알바 시장 watcher`, `상권·입지 브리핑 v2`, `구매·발주 가격 인텔리전스`, `거래처·공급사 실사`를 붙이는 것이 좋다. 카카오는 고객향 친구톡/단골 캠페인은 Phase 2+로 두되, 최신 SPEC처럼 Phase 1 파일럿의 근무·출퇴근·업무지시 알림 3종은 R3 부분 개방 후보로 별도 관리한다.

## 2. 제품 컨셉에 맞는 해석

`내 가게 매니저`는 단일 챗봇이 아니라 Store OS다. 기능을 추가할 때도 "스킬 하나 더 붙이기"가 아니라 운영 루프에 들어가야 한다.

```
Sense → Orient → Decide → Act → Learn
```

k-skill에서 가져올 것은 이 루프의 각 단계에 맞는 패턴이다.

| 루프 단계 | k-skill에서 배울 점 | Store OS 적용 방식 |
|---|---|---|
| Sense | 공식/공개 API 조회, 공개 웹 read-only 조회, 실패 시 unavailable 처리 | first-party Driver가 raw/normalized state 저장 |
| Orient | 출처 라벨 분리, 공식 출처 우선, 단정 금지 | OKF `RuleReference`, `SkillReference`, source confidence |
| Decide | 점수/위험등급 남발 없이 후보·초안·근거 생성 | AutonomyLevel에 따라 draft/propose/degrade |
| Act | 로그인·결제·제출·주문·게시 자동화 금지 | ToolPolicyGateway + ActionRiskTier + approval |
| Learn | 실패 모드, 사용자 수정, stale source를 명시 | telemetry → eval → OKF/skill 개선안 propose |

## 3. 기존 Capability별 k-skill 매핑

| Capability | 우선순위 | k-skill 벤치마크 | 제품화 포인트 | 자체 구현 필수 |
|---|---:|---|---|---|
| MON-03 지원금 헌터 | P0 | `kstartup-search`, `hwp`, `rhwp-edit`, `g2b-order-plan-search` | 공고 매칭, 마감 알림, 신청서/HWP 초안, 첨부 누락 체크 | 기업마당 Bizinfo primary driver, 자격 확정/자동 제출 금지 |
| MON-02 순마진 계산기 | P0 | `korean-jangbu-for`, `danawa-price-search`, `naver-shopping-search`, `coupang-product-search` | 원가·거래 파일 인입, 가격 근거, 누락 체크 | 순마진 산식, POS/state 기반 리포트 |
| PEO-01 스케줄러 | P0 | `daangn-jobs-search`, `jobkorea-talent-search`, `saramin-talent-search`, `korean-law-search` | 알바 시장 시급/근무조건 watcher, 노동법 근거 표시 | 스케줄 최적화, 근로기준법 deterministic 룰엔진 |
| EXE-01 매뉴얼/사진 인증 | P0 | `hwp`, `rhwp-edit`, `mfds-food-safety`, `household-waste-info` | 기존 HWP 매뉴얼 인입, 위생/폐기 규정 참고 | 사진 업로드, 타임스탬프, audit trail, 직원 동의 |
| GRO-01 리뷰 자동화 | P1 | `korean-humanizer`, `korean-spell-check`, `korean-character-count` | 답글 초안 QA, 부정 리뷰 응대 플레이북 | 리뷰 플랫폼 연동, 게시 승인 |
| GRO-02 SNS 콘텐츠 | P1 | `naver-blog-research`, `naver-news-search`, `korean-slang-writing`, `kakao-map` | 지역 키워드 콘텐츠 팩, 캡션/해시태그 초안 | 광고계정 자동 조작 금지, 브랜드 OKF |
| GRO-03 단골 캠페인 | P2 | `korean-humanizer`, `korean-character-count` | 수신동의 고객 메시지 초안 | 카카오 친구톡/알림톡 심사, opt-in, quiet hour |
| INT-01 지점 모니터링 | P1 | `localdata-business-status`, `kakao-map`, `naver-news-search` | 지점별 마케팅/운영 건강도, 주변 경쟁점 변화 | 내부 매출·이행률·클레임 결합 |
| INT-03 상권 분석 | P1 | `kosis-stats`, `kakao-map`, `localdata-business-status`, `parking-lot-search`, `real-estate-search`, `daangn-realty-search`, `gongsijiga-search` | 상권·입지 브리핑, 출처별 라벨링 | 예상 매출 모델, 소진공 driver |
| EXE-02 발주 추천 | P1/P2 | `danawa-price-search`, `naver-shopping-search`, `daiso-product-search`, `olive-young-search`, `market-kurly-search` | 가격·재고·대체상품 인텔리전스 | 재고 모델, POS 판매속도, 발주 승인/결제 분리 |
| EXE-03 프랜차이즈 로드맵 | P1 | `kakao-map`, `localdata-business-status`, `kosis-stats`, `hwp` | 2호점 체크리스트, 오픈 D-30 운영/마케팅 로드맵 | 내부 운영 표준, OKF brand/manual/location |
| MON-01 세무 / LAB-01 노무 | P1 | `korean-law-search`, `korean-jangbu-for`, `hwp`, `rhwp-edit` | 검수 패키지, 근거 citation, 초안 | 계산은 자체 T0 룰엔진, 전문가 HITL |

## 4. Phase 1에 최소로 추가할 기능

이 절의 "추가"는 MVP 범위를 새로 부풀리는 뜻이 아니다. 기존 MVP 4개와 PLAN_37 overlay(PEO-02 출퇴근·근태, LAB-01 노무)를 더 잘 작동하게 만드는 얇은 보강 기능이다.

### 4.1 사업장 프로필 검증/자동완성

**기능 요약**  
사업자번호, 상호, 지역, 업종을 입력하면 사업자등록 상태, 인허가 업종 후보, 주소/지역코드, 업종 분류를 자동 보강한다.

**벤치마크 k-skill**

- `nts-business-registration`
- `localdata-business-status`
- `biz-health-check`의 섹션형 리포트 패턴

**왜 Phase 1인가**

MON-03 지원금 매칭과 MON-02 순마진 계산은 업종·지역·사업자 상태가 틀리면 바로 품질이 무너진다. 온보딩에서 한 번만 잘 받아도 이후 기능 전체의 false positive가 줄어든다.

**루프**

| 단계 | 동작 |
|---|---|
| Sense | 사업자번호/상호/주소 입력, 국세청/LOCALDATA 조회 |
| Orient | 사업자 상태, 인허가 후보, 지역코드, 업종코드 정규화 |
| Decide | 불일치/동명상호/폐업 가능성 경고 |
| Act | 프로필 자동완성 제안. 사용자가 확정 |
| Learn | 사용자가 수정한 업종/지역 매핑을 tenant profile 개선안으로 저장 |

**ActionRiskTier**

- 사업자 상태 조회: R1
- 프로필 자동완성 제안: R2
- tenant profile 확정: R3, tenant admin approval

**성공지표**

- 온보딩 완료 시간
- 필수 프로필 자동채움률
- 지원금 후보 false positive 감소
- 프로필 수정률

### 4.2 장부·원가 파일 인입 Lite

**기능 요약**  
카드/은행/POS CSV, 엑셀 원가표, 매입 증빙 파일을 업로드하면 컬럼을 매핑하고 메뉴별 원가·판매량·누락 항목을 MON-02 순마진 계산기에 넣는다.

**벤치마크 k-skill**

- `korean-jangbu-for`
- `korean-character-count`의 deterministic processing 태도

**왜 Phase 1인가**

순마진 계산기의 가장 큰 병목은 계산이 아니라 사용자가 자료를 넣는 일이다. CODEF/금융 자동수집까지 가지 않아도 CSV/XLSX 업로드와 컬럼 매핑만으로 MVP 체감 가치가 커진다.

**범위**

| 포함 | 제외 |
|---|---|
| CSV/XLSX 업로드, 컬럼 매핑, 누락 체크, 메뉴별 원가 후보 | CODEF 자동 수집, 홈택스, 세금계산서 자동 조회, 세무 신고 |

**성공지표**

- 순마진 입력 완료율
- 수기 입력 시간 감소
- 파일 import 사용 비중
- 사용자 correction rate

### 4.3 지원금 신청 패키지

**기능 요약**  
MON-03이 공고 추천에서 끝나지 않고, 신청 가능성 근거, 마감 D-7/D-3 알림, 제출서류 체크리스트, HWP/문항 초안, 누락 항목을 한 패키지로 만든다.

**벤치마크 k-skill**

- `kstartup-search`
- `hwp`
- `rhwp-edit`
- `korean-law-search`의 근거 citation 태도

**자체 구현** (✅ 1·2차 driver 구현 완료)

- 1차 source: 기업마당 Bizinfo driver (`BizinfoDriver`, GREEN+라이브)
- 2차 source: **data.go.kr `1421000/bizinfo`** (`BizinfoDataGoKrDriver`, 증분 registDe·분야 searchLclasId, 라이브 total=1588) — *K-Startup은 데이터셋 승인 거부(403)로 제외*
- 보조 source: 지자체/소진공 공고, 낮은 confidence

**금지**

- 지원 자격 확정
- 자동 신청/제출
- 사용자 credential 대리 입력
- 공고 원문보다 강한 법적 판단

**성공지표**

- 후보 저장/클릭률
- 후보→초안 전환율
- 초안→사람 제출 handoff율
- D-7/D-3 알림 반응률
- 누락 서류 감소

### 4.4 매뉴얼 문서 인입 + 위생/폐기 기준 seed

**기능 요약**  
기존 HWP/PDF/문서 매뉴얼을 OKF 체크리스트로 바꾸고, F&B 업종의 위생·폐기·청소 기준을 참고 자료로 붙인다.

**벤치마크 k-skill**

- `hwp`
- `rhwp-edit`
- `mfds-food-safety`
- `household-waste-info`

**왜 Phase 1인가**

EXE-01은 사진 인증 자체보다 "무엇을 인증해야 하는가"가 중요하다. 기존 매뉴얼 인입과 항목별 `requires_photo` 설정이 있어야 현장 적용이 빨라진다.

**주의**

MFDS/폐기 규정은 citation/참고 자료다. 위생 적합 판정이나 행정법적 확정으로 표현하지 않는다.

### 4.5 PEO-02 출퇴근·근태 / LAB-01 노무 overlay 정리

**기능 요약**  
PEO-02는 직원의 실제 출퇴근 기록과 확정 Shift를 비교해 지각, 조기퇴근, 미출근, 휴게 미준수 후보를 관리자 인박스에 올린다. LAB-01은 그 기록을 바탕으로 노무사 검수 패키지와 수당/4대보험 계산 근거를 구성한다.

**k-skill 벤치마크**

- `korean-law-search`: 근로기준법 조문 citation
- `hwp`, `rhwp-edit`: 노무사 검수/계약/확인서 양식 초안 보조

**반드시 지킬 경계**

- 직원 고지와 동의가 먼저다.
- 동의 철회 또는 미동의 직원에게 degraded/manual flow를 제공한다.
- 사진 인증과 근태 데이터는 징계·평가 자동화 근거로 쓰지 않는다.
- 관리자 조회와 수정은 audit log를 남긴다.
- 급여 확정, 임금 지급, 위법 판단은 LAB-01/전문가 HITL 뒤로 넘긴다.

**ActionRiskTier**

- 출퇴근 사실 기록: R1/R2
- 근태 이상 후보 인박스: R2
- 직원 알림: R3, quiet hour + store manager approval
- 임금/노무 확정: R4, 자동화 금지

## 5. Phase 2 기능 후보

### 5.1 지역 마케팅 운영 루프

**기능 요약**  
지점별 지역 신호를 수집해 주간 콘텐츠, 리뷰 답글, 단골 캠페인 초안을 만들고, 본사 승인 후 실행 결과를 POS/리뷰 변화로 측정한다.

```
지역 신호 수집
→ 지점별 기회/위험 랭킹
→ 콘텐츠·리뷰답글·단골캠페인 초안
→ 본사 승인
→ 지점 실행
→ POS/쿠폰/리뷰 변화 측정
```

**벤치마크 k-skill**

- `naver-blog-research`
- `naver-news-search`
- `korean-humanizer`
- `korean-spell-check`
- `korean-character-count`
- `korean-slang-writing`
- `kakao-map`

**제품 구성**

| 하위 기능 | 설명 |
|---|---|
| 주간 콘텐츠 브리핑 | 지역 키워드, 블로그 소재, 뉴스 이슈, 계절/날씨 이벤트 |
| 리뷰 답글 초안 | 브랜드 톤 OKF + 부정 리뷰 대응 플레이북 |
| SNS 캡션/해시태그 | 지점별 메뉴/이벤트 기반 초안 |
| 지점별 실행 대시보드 | 게시/답글/캠페인 실행률과 POS/리뷰 변화 |

**금지**

- 가짜 리뷰 생성
- 평점 유도/대가성 후기
- 경쟁점 비방
- 광고 계정 예산/입찰 자동 변경
- 대량 크롤링 또는 차단 우회

**성공지표**

- 답글 초안 채택률
- 콘텐츠 초안 승인률
- 브랜드 톤 위반/롤백 0건
- 외부 마케팅 대행 비용 대체 체감
- 지점별 실행률

### 5.2 채용·알바 시장 watcher

**기능 요약**  
주변 알바 공고, 시급, 근무 조건을 주기적으로 읽어 PEO-01의 미충족 스케줄 슬롯과 연결한다.

**벤치마크 k-skill**

- `daangn-jobs-search`
- `jobkorea-talent-search`
- `saramin-talent-search`

**제품화 포인트**

- Phase 1 스케줄러에서 미충족 슬롯이 반복될 때만 활성화
- 공개 공고 기반 시급/근무조건 watcher는 R0/R1
- 유료 인재 열람, 연락처 확인, 제안 발송은 자동화하지 않는다. 제품은 shortlist와 handoff까지만 제공하고, 실제 열람/연락/제안은 사용자가 직접 수행한다.

**성공지표**

- 미충족 슬롯 감소
- 채용 리드타임
- 후보 shortlist 사용률
- 유료 열람/지원 자동화 0건

### 5.3 상권·입지 브리핑 v2

**기능 요약**  
소진공 상권 데이터, KOSIS, Kakao 장소, LOCALDATA 영업/폐업, 주차, 유동인구, 부동산 실거래/호가/공시지가를 출처별로 분리해 출점 브리핑을 만든다.

**벤치마크 k-skill**

- `kosis-stats`
- `kakao-map`
- `localdata-business-status`
- `parking-lot-search`
- `seoul-density`
- `real-estate-search`
- `daangn-realty-search`
- `gongsijiga-search`

**중요한 라벨링**

| 데이터 | 의미 | 금지 표현 |
|---|---|---|
| 국토부 실거래가 | 신고된 과거 거래 | 현재 시세 확정 |
| 당근 매물 | 공개 호가 | 실거래가 |
| 공시지가 | 세금 기준 공시 단가 | 시장 가격 |
| LOCALDATA | 인허가/영업상태 후보 | 사업자 동일성 확정 |
| KOSIS | 공식 통계 | 매출 보장 |

**성공지표**

- 브리핑 생성→검토율
- 출점 체크리스트 완료율
- source coverage
- 예측/실제 편차

### 5.4 구매·발주 가격 인텔리전스

**기능 요약**  
POS/재고 기반 발주 추천 전에, 비품·소모품·장비 가격과 재고를 조회해 `EXE-02`의 추천 근거를 만든다.

**벤치마크 k-skill**

- `danawa-price-search`
- `naver-shopping-search`
- `coupang-product-search`
- `daiso-product-search`
- `olive-young-search`
- `market-kurly-search`
- `ohou-today-deal`

**왜 Phase 2인가**

EXE-02는 POS/재고 계약 없이 닫힌 루프가 되기 어렵다. Phase 1 EXE-01에 섞으면 범위가 번진다.

**ActionRiskTier**

- 가격 조회: R0
- 발주 추천 생성: R2
- 발주 확정/알림: R3
- 결제/주문: R4 또는 제외

**성공지표**

- 발주 추천 채택률
- 품절률
- 폐기/과잉재고
- 단가 절감액

### 5.5 거래처·공급사 실사 카드

**기능 요약**  
본사/점주가 공급사, 외주업체, 마케팅 대행사, 공사업체를 등록하면 사업자 상태, 인허가, 조달 제재, 체납 공개명단, 동명상호 경고를 한 장으로 보여준다.

**벤치마크 k-skill**

- `biz-health-check`
- `nts-business-registration`
- `localdata-business-status`
- `g2b-sanctioned-supplier`
- `nts-tax-delinquency`

**중요한 설계**

점수나 위험등급을 만들지 않는다. 출처별 사실과 unavailable 사유만 보여준다.

**성공지표**

- 실사 리포트 생성 수
- unavailable source율
- 사전 보류된 vendor 수
- 사후 거래 이슈 감소

## 6. Phase 3에서만 고려할 기능

| 기능 | 왜 Phase 3인가 | 필수 조건 |
|---|---|---|
| 정형 소모품 발주 L4 | 결제·재고·공급사 영향이 있어 blast radius가 큼 | 특정 SKU, 금액 cap, 취소 가능, 높은 사후 무수정률 |
| 단골 캠페인 Autopilot | 개인정보, 수신동의, 카카오 친구톡, 브랜드 평판이 얽힘 | opt-in, 템플릿 심사, quiet hour, 신고율/opt-out 모니터링 |
| 익명 벤치마크·시즌 플레이북 | cross-tenant 데이터 자산화라 표본·동의·익명화가 선행되어야 함 | DPA, 익명화, 최소 표본, privacy incident 0 |

## 7. Store OS 아키텍처로 변환하는 방법

### 7.1 SKILL.md는 실행물이 아니라 계약 문서로 흡수

k-skill의 `SKILL.md`는 다음 필드를 Store OS `SkillReference` 또는 `Runbook`으로 변환한다.

| k-skill 요소 | Store OS 변환 |
|---|---|
| 트리거 | capability trigger / cron / event |
| 입력 | tool args schema |
| 워크플로우 | LangGraph node / subagent task |
| 금지 행위 | ActionRiskTier / guardrail |
| 실패 모드 | DriverError / degraded result |
| 응답 형식 | output DTO / UI section |
| 완료 기준 | eval rubric / acceptance |

### 7.2 helper script는 first-party Driver adapter로 재작성

그대로 실행하지 않는다. 필요한 것은 parser/normalize 관점이다.

| k-skill 패턴 | 자체 구현 방식 |
|---|---|
| API helper | typed Python driver |
| public HTML parser | critical path 제외, 저빈도 optional source |
| hosted proxy | 내부 Driver adapter + Vault/Gateway secret injection |
| CLI output | DTO + schema validation |
| unavailable section | partial result + source status |

### 7.3 제안 driver 시그니처

```python
# ✅ 1·2차 구현 완료 — BizinfoDriver + BizinfoDataGoKrDriver(src/infrastructure/drivers/bizinfo.py, PLAN_04)
def grant_bizinfo_search(filter: GrantFilter, cache_policy: CachePolicy = "stale_ok") -> list[GrantNotice]: ...
def grant_datagokr_bizinfo_search(filter: GrantFilter, cache_policy: CachePolicy = "stale_ok") -> list[GrantNotice]: ...  # 2차(증분/분야). K-Startup은 승인거부로 제외

def business_registration_status(biz_no: str) -> BusinessStatus: ...
def business_registration_validate(
    biz_no: str,
    representative_name: str,
    opened_on: date,
) -> BusinessValidationResult: ...

# ✅ 구현 완료 — LawDriver(src/infrastructure/drivers/law.py, PLAN_32B)
def law_search(query: str, target: LawTarget, filters: LawFilter | None = None) -> list[LawRef]: ...
def law_article_fetch(law_id: str, article_no: str | None = None) -> LawText: ...

def local_business_status_search(
    name: str,
    region_code: str,
    industry_code: str | None = None,
) -> list[BusinessLicenseCandidate]: ...

def commercial_area_fetch(
    region_code: str,
    industry_code: str | None = None,
    radius_m: int | None = None,
) -> RegionData: ...

def product_price_search(
    query: str,
    channels: list[ShoppingChannel],
    options: ProductSearchOptions,
) -> PriceQuoteSet: ...
```

### 7.4 ActionRiskTier 초안

| 기능 | Risk | 승인 |
|---|---:|---|
| 공공 공고 조회 | R0 | 없음 |
| 사업자 상태 조회 | R1 | audit |
| 사업자 진위 확인 | R1 | audit + 개인정보 처리 근거 |
| 지원금 초안 생성 | R2 | 사용자 검토 |
| tenant profile 확정 | R3 | tenant admin |
| 리뷰 답글 게시 | R3 | store manager 또는 tenant admin |
| 직원 인앱 알림 발송 | R2/R3 | store manager, quiet hour |
| Phase 1 파일럿 카카오 근무·출퇴근·업무지시 알림 | R3 | 템플릿/fallback/quiet hour/store manager |
| 고객향 카카오 친구톡/단골 캠페인 | R3/R4 | Phase 2+, opt-in, 템플릿 심사, cap |
| 발주 추천 생성 | R2 | 사용자 검토 |
| 발주 확정/결제 | R4 | Phase 1/2 제외 또는 dual approval |
| 세무/노무 신고·확정 | R4 | 자동화 금지 |

## 8. 안전·법무·문구 경계

### 8.1 영구 금지

- 홈택스/정부24 신고·제출·대리
- 지원금/입찰 자동 제출
- 세금/급여/환급/지원 자격 확정 표현
- 임금 지급 확정 자동화
- LLM 기반 노무/세무 계산
- 징계·평가 자동화
- 직원 사진·근태 데이터를 자동 징계/평가 근거로 사용하는 행위
- 로그인, OTP, 전자서명, 결제 대행
- 유료 채용 열람, 연락처 확인, 제안 발송 자동화
- 리뷰 조작, 평점 유도, 대가성 후기, 경쟁점 비방
- 광고 계정 예산/입찰/타겟 자동 변경
- 대량 크롤링, CAPTCHA/차단 우회

### 8.2 유지해야 할 문구

- "검토용"
- "초안"
- "가능성"
- "추천"
- "최종 확인 필요"
- "AI 결과는 참고용이며 최종 판단은 전문가와 확인하세요"

### 8.3 금지 문구

- "세금 확정"
- "급여 확정"
- "위법/합법 확정"
- "지원 자격 확정"
- "자동 신고"
- "세무사/노무사 대체"
- "검증 완료된 안전한 거래처"
- "징계 사유 확정"

## 9. SPEC 정리 필요 사항

~~현재 SPEC에는 명칭 충돌이 있다.~~ ✅ **2026-06-26 해소** — 아래 권고대로 `제품SPEC_v1.0.md`·`데이터소스_리서치_v1.0.md`를 정정 완료(`PEO-02`=출퇴근·근태, `LAB-01`=노무).

| 위치 | (정정 전) 의미 |
|---|---|
| PLAN_37 overlay | `PEO-02` = 출퇴근·근태, `LAB-01` = 노무 |
| 기존 본문 §8.3 | `PEO-02` = 노무 계산기 |

권고는 다음이다.

| 코드 | 권고 의미 |
|---|---|
| `PEO-02` | 출퇴근·근태: 계획 Shift 대비 실제 출퇴근, 지각/조기퇴근/누락 후보 |
| `LAB-01` | 노무 계산/검수 패키지: 수당, 4대보험, 최저임금, 노무사 HITL |

~~이 정리를 먼저 해야 k-skill 기반 법령/노무/근태 기능이 엉키지 않는다.~~ → 정리 완료, 차단 해소.

## 10. 우선순위 백로그

### P0. 기존 MVP 강화

| 백로그 | 연결 모듈 | 산출물 |
|---|---|---|
| 사업장 프로필 검증/자동완성 | MON-03, MON-02, onboarding | `BusinessProfileConfidence`, source별 status |
| 장부·원가 파일 인입 Lite | MON-02 | `CostImportSession`, column mapping, correction log |
| 지원금 신청 패키지 | MON-03 | `GrantApplicationDraft`, checklist, HWP/template export |
| 매뉴얼 문서 인입 | EXE-01 | HWP/PDF → OKF checklist draft |

### P1. Phase 2 유료 확장

| 백로그 | 연결 모듈 | 산출물 |
|---|---|---|
| 지역 마케팅 운영 루프 | GRO-01/02, INT-01 | 주간 브리핑, 답글/콘텐츠 초안, 실행 대시보드 |
| 채용·알바 시장 watcher | PEO-01 | 미충족 슬롯 원인, 주변 시급/근무조건 |
| 상권·입지 브리핑 v2 | INT-03, EXE-03 | 출처 라벨 분리형 location brief |
| 거래처·공급사 실사 카드 | INT-01, 본사 운영 | source별 fact sheet |
| 구매·발주 가격 인텔리전스 | EXE-02 | `PriceQuoteSet`, 발주 근거 |

### P2. Phase 3 Autopilot

| 백로그 | 조건 |
|---|---|
| 제한 SKU 자동 발주 | EXE-02 L3 검증, 취소 가능, 금액 cap |
| 단골 캠페인 자동화 | opt-in, 템플릿 심사, complaint/opt-out 모니터링 |
| 익명 벤치마크 | 충분한 tenant 수, DPA, 익명화 검증 |

## 11. 한 줄 제품 전략

Phase 1은 k-skill을 기능 확장보다 `입력 품질 개선`과 `초안 완성도 강화`에 써야 한다. 특히 MVP 4개와 PLAN_37 overlay(PEO-02/LAB-01)를 안전하게 닫는 보조 기능에 집중한다. Phase 2부터는 `지역 마케팅 운영 루프`, `상권/채용/구매 인텔리전스`, `거래처 실사`로 확장하면 Store OS 컨셉과 매출화가 같이 선다.

가장 먼저 넣을 기능은 `사업장 프로필 검증/자동완성`과 `지원금 신청 패키지`다. 작고, 기존 MVP와 직결되고, 제품 문서의 안전 경계를 거의 건드리지 않는다.
