# 구현계획 제안 — Brainstorm S-1~S-7 (팀 합의용)

> **상태**: **Proposed — 팀 합의 전. `PLAN_00 §1.1 Active Plan Registry`에 미등재(비활성).** 본 문서는 main 구현계획이 아니다.
> **선행**: [`../research/DESIGN_brainstorm_architecture.md`](../research/DESIGN_brainstorm_architecture.md)(설계) ← [`../research/RESEARCH_cowork_kskill_storeos_brainstorm.md`](../research/RESEARCH_cowork_kskill_storeos_brainstorm.md)(brainstorm)
> **목적**: 설계문서를 **Agent가 보고 RED부터 구현 가능한 해상도**(RED 테스트 경로 → GREEN 파일 → 정확한 시그니처 → 포트 동기화 → Phase 분할 → 품질게이트)로 끌어올린다. 팀(민수·태환·동건)과 **scope/segment 합의 후** 채택분만 `PLAN_00 §1.1`에 행으로 승격해 착수한다.
> **위계**: advisory. 충돌 시 Store OS wins(HARNESS_PROTOCOL §0). 본 문서는 계약을 확정하지 않는다 — 포트/DTO는 §A 단일 PR 동기화(HARNESS_PROTOCOL §5)로만 확정.
> **검증 불변식**: 외부 API host/path/method는 **추측 금지** — 각 솔루션 Phase 0 spike에서 라이브 확정 후 박는다(기존 `bizinfo.py` facet 라이브 확정 관례).

---

## 0. 합의가 필요한 결정 (착수 전 게이트)

> 아래는 *엔지니어링이 아니라 팀/founder 결정*이다. 미합의 항목은 해당 솔루션 착수를 막는다.

| # | 결정 | 누구 | 막는 솔루션 | 기본 권고 |
|---|---|---|---|---|
| D-A | **MVP scope 확장 여부** — 신규 capability(S-2·S-1)를 Phase 1에 넣을지 | 동건(product) | S-2, S-1 | S-2만 Phase 1-now, S-1은 segment 결정 후 |
| D-B | **사용자 segment** — Phase 1을 *운영 중* 점주로 한정할지, *예비창업/이전 판단*까지 포함할지 | 동건 | S-1 | 점포 *확장/이전*(운영자)만 우선, 신규창업은 Phase 2 |
| D-C | **외부 게이트 작업 대비 우선순위** — 카카오/POS/배포 사인오프(현 포인터) 대비 본 작업을 *병렬 fill*로 둘지 | 민수·태환 | 전체 | 사인오프 대기 중 병렬 backend fill(포인터 비대체) |
| D-D | **법무 경계** — 세무 캘린더(S-3) MON-01 인접, 위생 citation(S-6) 표현 | 동건+법무 | S-3(세무축), S-6 | 노무(LAB-01)는 게이트 해제됨; 세무 캘린더는 "안내·근거"만 |

**전 솔루션 불변 경계**(합의 불요·고정): 신고·제출·자격확정·급여확정·세무사/노무사 대체·징계자동화·예산자동변경·가짜리뷰 = **영구 코드 부재**(T3/R4). 본 계획의 어떤 Phase도 이 경계를 넘지 않는다.

---

## A. 공유 계약 델타 (단일 PR 동기화 — HARNESS_PROTOCOL §5)

> 아래 포트/DTO 추가는 **하나의 PR**에서 `ports.py` + `test/unit/domain/test_runtime_contracts.py`(exact-field sentinel) + `TESTING.md`(RED 인벤토리)를 함께 갱신한다. 이 PR이 머지되기 전에는 어떤 솔루션 Phase도 GREEN이 될 수 없다. **이것이 전체의 선행 작업(W0)이다.**

### A.1 신규 도메인 VO (외부 무의존 — `src/domain/value_objects/`)

```python
# fact_sheet.py  (S-2·S-1 공유 — biz-health-check 사상: 사실+출처+조회시각, 점수 금지)
@dataclass(frozen=True)
class FactItem:
    label: str
    value: str | None                 # None = 미조회
    source_url: str | None
    fetched_at: str                   # ISO8601 — 신선도 정직성
    status: Literal["ok", "unavailable"]
    unavailable_reason: str | None = None

@dataclass(frozen=True)
class FactSheet:
    subject_ref: str                  # 사업자번호 등(redaction 대상은 ref만)
    items: tuple[FactItem, ...]
    # 불변식: score/grade/risk 필드 부재 — "판정 금지"를 타입으로 강제

# rate_table.py  (S-3 — 단, labor_rate_set_2026.sql seed가 이미 존재 → 정형화/세무축 확장만)
@dataclass(frozen=True)
class RateEntry:
    rate_key: str
    rate: Decimal
    effective_from: date
    effective_to: date | None
    legal_basis_ref: str              # OKF RuleReference concept_id

@dataclass(frozen=True)
class RateTable:
    entries: tuple[RateEntry, ...]
    def resolve(self, rate_key: str, on: date) -> RateEntry: ...  # 결정적 구간 선택

# advisory.py  (S-5·S-3 절세·발주 — 🟢🟡🔴 강도별 옵션)
@dataclass(frozen=True)
class AdvisoryOption:
    intensity: Literal["conservative", "moderate", "aggressive"]
    action_summary: str
    upside: str
    downside: str                     # 양면해석 의무
    evidence_refs: tuple[str, ...]

@dataclass(frozen=True)
class AdvisoryBundle:
    options: tuple[AdvisoryOption, ...]   # ≥2
    decision_owner: Literal["store_owner"]

# market_brief.py  (S-1 — 상권 4축 점수, 결정적 룰엔진 산출)
@dataclass(frozen=True)
class FeasibilityScore:
    growth: int        # 상권 성장성 0~30
    competition: int   # 경쟁 적합도 0~25
    demand: int        # 수요 매칭도 0~25
    finance: int       # 재무 타당성 0~20
    total: int         # 합(0~100)
    verdict: Literal["fit", "conditional", "review"]   # 80/60 경계(룰)
```

### A.2 신규 포트 (`src/domain/interfaces/ports.py`)

```python
@runtime_checkable
class NarrativePolishPort(Protocol):
    """서술 본문 톤 정규화(AI-tell 제거). 표·수치 dict에는 호출 금지(호출지점 분기).
    구현은 infra: ModelGateway 경유(egress-0). 톤 룰은 OKF curated SSOT."""
    def polish(self, *, identity: RuntimeIdentity, text: str, tone_ref: str) -> str: ...

# 세무사 핸드오프 — LaborerOutsourcingPort(보유)와 동형 (S-3 세무축, D-D 합의 시)
@runtime_checkable
class TaxAdvisorOutsourcingPort(Protocol):
    """세무 자격 필요 행위(신고 제출·세무조사 대응)의 위임 경계. AI는 계산/초안/캘린더만."""
    def handoff(self, request: Any) -> Any: ...
```

### A.3 신규 드라이버 DTO (`src/domain/value_objects/driver_data.py`)

`BusinessStatus`(S-2, b_stt/tax_type)·`JobPosting`(S-7, 공개 채용공고)·`MarketRawFields`(S-1, PDF 추출 원시필드) frozen dataclass 추가. 각 driver의 normalizer 산출형.

### A.4 마이그레이션 (State Plane, `src/infrastructure/persistence/migrations/`)

| 번호(예시) | 솔루션 | 테이블 | RLS |
|---|---|---|---|
| 0011 | S-2 | `business_fact_sheets`(tenant 소유, 조회 캐시) | tenant RLS |
| 0012 | S-4 | `grant_deadline_notices`(멱등 알림 ledger) | tenant RLS |
| 0013 | S-1 | `market_briefs`(보고서 산출 저장) | tenant RLS |
| (기존) | S-3 | `labor_rate_set`(seed 존재) + `tax_calendar`(신규 행) | 전역(global) |

> ⚠ 마이그레이션 번호는 현재 HEAD(0010 staff/shifts) 이후 실제 다음 번호로 착수 시 확정. 충돌 방지 위해 PR에서 `ls migrations/` 확인 필수.

---

## B. 솔루션별 구현계획

> 각 솔루션 형식: **상태(신규/잔여) · 레이어 파일맵 · Phase 분할(RED→GREEN) · 품질게이트 · 리스크**.
> 마커: 신규 RED 스텁은 `@pytest.mark.awaiting_impl("PROPOSAL S-N Phase X")`. GREEN 전환 시 제거(HARNESS_PROTOCOL §2).

---

### S-2. 실사/프로필 검증 — BusinessStatusDriver  ★신규 capability (D-A·D-B 합의 시 Phase 1-now)

**본질**: 사업자번호 → 국세청 상태(계속/휴업/폐업)·체납·제재 등 사실 교차조회 → `FactSheet`. 온보딩 프로필 보정(§4.1) + 거래처 실사 카드(§5.5) 동시 충족. **R1 read-only, commit 경로 부재.**

#### 레이어 파일맵
| 레이어 | 파일 | 신규/재사용 |
|---|---|---|
| Domain VO | `value_objects/fact_sheet.py`(§A.1), `value_objects/identifiers.py`에 `BusinessNumber` 추가 | 신규 |
| Domain svc | `services/business_number.py`(정규화·체크섬 검증) | 신규 |
| Driver DTO | `value_objects/driver_data.py`: `BusinessStatus` | 신규 |
| Driver | `infrastructure/drivers/business_status.py` | 신규(bizinfo 패턴) |
| Use case | `application/use_cases/verify_business.py` | 신규 |
| 배선 | `infrastructure/composition.py`: `build_business_status_driver()` | 신규(datagokr 키 재사용) |
| Migration | 0011 `business_fact_sheets` | 신규 |

#### Phase 분할
**Phase 0 — API spike (차단 게이트, 코드 전)**
- 국세청 사업자등록 상태조회 API의 **host/path/method/요청형식** 라이브 확정. `api.odcloud.kr/api/nts-businessman/v1/status` 추정은 **검증 전 미사용**.
- 산출: 확정된 요청형식 + `DATA_GO_KR_API_KEY` 권한 가능 여부.
- **결정 게이트**: POST + JSON body(`b_no` 배열)면 `BaseDriver`/`HttpxTransport`가 현재 **GET 전용** → Phase 1에 POST seam 추가 필요(PLAN_02 보강). spike 결과로 분기.

**Phase 1 — BusinessNumber VO + 검증 (RED→GREEN)**
- RED: `test/unit/domain/test_business_number.py` — 10자리 정규화·체크섬·잘못된 입력 `InvalidValue`.
- GREEN: `services/business_number.py`, `identifiers.py` 추가.

**Phase 2 — Driver (RED→GREEN)**
- RED: `test/integration/test_business_status_driver.py` — `httpx.MockTransport`로 정상/휴업/폐업/미등록 + 5xx degrade(stale 캐시) + `assert_no_raw_secret`.
- GREEN: `business_status.py`(`map_status_item`·`_normalize`·`BusinessStatusDriver.lookup`), 필요 시 BaseDriver POST seam.
- 시그니처:
```python
def lookup(self, *, credential_ref: str, biz_no: str, policy: PolicySnapshot | None = None,
           trace_id: str = "", span_id: str = "") -> list[FactItem]: ...
```

**Phase 3 — verify_business use case (RED→GREEN)**
- RED: `test/unit/application/test_verify_business.py` — FactSheet 조립 + **score 필드 부재 회귀**(판정금지) + 섹션 실패 시 `status='unavailable'` graceful degrade + R1 commit 경로 부재.
- GREEN:
```python
def verify_business(*, biz_no: str, driver: Any, scope: TenantScope,
                    repo: StateRepository, now: str) -> FactSheet: ...
```

**Phase 4 — 배선 + egress allowlist (REFACTOR/통합)**
- `build_business_status_driver()`(CredentialInjectingTransport, `arg_key`/`param_name`은 spike 확정값), egress allowlist에 host 추가, `_HOST` 상수.

#### 품질게이트
RED→GREEN 순서 · ruff/mypy · `pytest -m security`(cross-tenant·raw secret) · Clean Arch(domain 무의존·use case 포트만) · FactSheet 판정금지 타입 회귀 GREEN.

#### 리스크
| 리스크 | 완화 |
|---|---|
| nts API POST/형식 미확정 | Phase 0 spike 차단 게이트 |
| GET 전용 BaseDriver | POST seam은 PLAN_02 보강으로 격리 |
| MVP scope 확장 | D-A 합의 + PLAN_00 §1.1 행 추가 후 착수 |

---

### S-4. 지원금 패키지 — MON-03 보강  (잔여 — PLAN_04, driver 0 신규)

**본질**: 매칭된 공고에 **마감알림(D-7/D-3)·제출서류 체크리스트·문서 초안**. 자율성 **L1 고정**, 제출경로 영구 부재(SPEC §9.4 MUST). 기존 `match_and_draft`·`ingest_grants`·`NotifyPort`·`Automation` 재사용.

#### 레이어 파일맵
| 레이어 | 파일 | 신규/재사용 |
|---|---|---|
| Use case | `application/use_cases/notify_grant_deadline.py` | 신규 |
| Domain | `services/grant_checklist.py`(field→서류 정적 매핑) + `GrantChecklist` VO | 신규 |
| Use case | `match_and_draft.py`의 `DraftRenderer` seam 확장(본문 dict → 문서 렌더) | 재사용 확장 |
| 배선 | composition: 공고 cron 적재(PLAN_04 잔여 `ingest_bizinfo_grants` 주기화) | 재사용 |
| Migration | 0012 `grant_deadline_notices`(멱등 ledger) | 신규 |

#### Phase 분할
**Phase 1 — 마감알림 (RED→GREEN)**
- RED: `test/unit/application/test_notify_grant_deadline.py` — D-7/D-3 경계 정확성 + **중복알림 멱등**(같은 공고·같은 D-day 1회) + 마감경과 제외.
- GREEN:
```python
def notify_grant_deadline(*, applications: Sequence[Row], today: date,
                          inbox: AutomationInbox, notify: NotifyPort,
                          scope: TenantScope) -> tuple[Row, ...]: ...
```
- `Automation(TriggerKind.SCHEDULE)` + `AutomationInbox.enqueue` → 사장 검토 큐(자동제출 아님).

**Phase 2 — 체크리스트 (RED→GREEN)**
- RED: `test/unit/domain/test_grant_checklist.py` — 공고 `field`별 제출서류 매핑·미지정 field graceful.
- GREEN: `services/grant_checklist.py`.

**Phase 3 — 문서 초안 seam (RED→GREEN)**
- RED: `test/unit/application/test_grant_doc_render.py` — DraftRenderer가 status='draft' 유지·제출상태 부재.
- GREEN: render seam 확장(HWP/PDF 생성은 infra first-party seam, **외부 moai-office 직결 금지** — D 리스크).

**Phase 4 — e2e 풀루프**
- RED: `test/e2e/test_grant_loop.py` 확장 — 매칭→초안→마감알림 + 제출경로 부재 회귀.

#### 품질게이트
L1 고정·T3 제출경로 부재 보안 회귀 · 멱등 · Clean Arch.

#### 리스크
HWP 렌더 수단(egress-0 내 first-party) 미정 → Phase 3는 "초안 dict까지"로 좁히고 렌더는 별도 spike.

---

### S-3. 세무·노무 — 요율 SSOT + 캘린더  (대부분 잔여 — PLAN_36, seed 존재)

**본질**: 계산=룰엔진+요율테이블, 근거=OKF RuleReference. **발견: `labor_rate_set_2026.sql` seed + `labor_constraints.py` + `labor_payroll.py` 이미 존재** → 노무축은 거의 완성. 잔여 = (a) `RateTable` VO 정형화(effective_from 재현), (b) **세무 캘린더 룰**(D-D 합의 시), (c) 알림 배선.

#### 레이어 파일맵
| 레이어 | 파일 | 신규/재사용 |
|---|---|---|
| Domain VO | `value_objects/rate_table.py`(§A.1) | 신규(seed를 VO로 로드) |
| Domain svc | `labor_payroll.py`(보유) → RateTable.resolve로 리팩터 | 재사용 |
| Domain svc | `services/tax_calendar.py`(신고 마감 룰, D-D 합의 시) | 신규 |
| 근거 | `ingest_corpus`(보유) 법제처 조문 OKF 적재 | 재사용 |
| 위임 | `LaborerOutsourcingPort`(보유) + `TaxAdvisorOutsourcingPort`(§A.2) | 재사용+신규 |
| 알림 | S-4 `notify_deadline` 공유(세무 캘린더 날짜) | 재사용 |

#### Phase 분할
**Phase 1 — RateTable VO + seed 로더 (RED→GREEN)**
- RED: `test/unit/domain/test_rate_table.py` — `effective_from` 구간 선택·과거 귀속일 재현·미존재 키.
- GREEN: `rate_table.py` + seed(`labor_rate_set_2026.sql`) 로드 어댑터. `labor_payroll.py`를 RateTable.resolve 경유로 정형화(기존 계산 결과 불변 회귀).

**Phase 2 — 세무 캘린더 (RED→GREEN, D-D 합의 시만)**
- RED: `test/unit/domain/test_tax_calendar.py` — 부가세 1/2기·종소세 5월·3.3% 일정 결정성 + 근거 ref.
- GREEN: `services/tax_calendar.py`(룰 테이블, `legal_basis_ref`).

**Phase 3 — 제출금지 보안 회귀**
- RED: `test/security/test_labor_no_filing.py` — R4 제출경로 부재·고위험은 `*OutsourcingPort.handoff` 강제.

#### 품질게이트
계산 결정성(요율 결박) · 제출금지 · 근거≠계산 분리(SPEC §6.3) · 기존 payroll 회귀 불변.

#### 리스크
세무축(MON-01)은 Phase 2 법무 게이트 → S-3은 **노무 완성 + 세무 "안내·캘린더"까지만**, 세무 계산 깊이는 D-D.

---

### S-6. 위생·폐기 — EXE-01 §4.4 + OKF Tier2  (잔여 — PLAN_03/32B, 인입 GREEN)

**본질**: MFDS 식품위생·폐기 기준 = OKF Tier2 코퍼스. EXE-01 점검항목에 `requires_photo` + `basis_ref`(citation). **위생 "적합 판정" 금지** — citation+사진 사실기록만.

#### 레이어 파일맵
| 레이어 | 파일 | 신규/재사용 |
|---|---|---|
| 코퍼스 | `infrastructure/okf/mfds_corpus.py`(`law_corpus.py` 패턴 복제) | 신규 |
| 배선 | `ingest_corpus`(보유) MFDS/폐기 manifest 추가 | 재사용 |
| Domain | `manual.py`(보유) 점검항목에 `requires_photo: bool`·`basis_ref: str` | 재사용 확장 |
| 인입 | `KnowledgeIngestionPort`·`AgeOKFAdapter`·vision docker(보유 GREEN) | 재사용 |

#### Phase 분할
**Phase 1 — 코퍼스 로더 (RED→GREEN)**
- RED: `test/integration/test_mfds_corpus_load.py` — idempotent 적재·citation(`source_type='law_ref'` 또는 official)·부분실패 격리.
- GREEN: `mfds_corpus.py`(공개 API/공시 문서, 무인증 우선; 출처·라이선스는 D-D/PLAN_32B Tier 분류).

**Phase 2 — manual 항목 확장 (RED→GREEN)**
- RED: `test/unit/domain/test_manual_requires_photo.py` — 항목별 requires_photo·basis_ref + 위생 "합격 판정" 필드 부재.
- GREEN: `manual.py` 확장(기존 EXE-01 흐름 회귀 불변). VisionJudgment는 사진품질 pass/fail이지 위생합격 아님(타입 분리 유지).

#### 품질게이트
citation만(판정 부재) · idempotent · EXE-01 기존 루프 회귀 · Clean Arch.

#### 리스크
MFDS 출처·라이선스·갱신주기 미확정 → Phase 1 전 PLAN_32B Tier 분류 확정.

---

### S-1. 상권분석 — INT-03 헤드리스 슬라이스  ★신규 (D-A·D-B 합의 시)

**본질**: 소상공인365 PDF/공공데이터 → 구조필드 추출 → **결정적 4축 점수 룰엔진** → 보고서. **PDF 파싱 substrate(OKF MinerU) GREEN** → 신규 = 필드추출 + 점수룰 + 보고서 DTO. write-path/HITL/카카오 미결합(read+compute+render). R1.

#### 레이어 파일맵
| 레이어 | 파일 | 신규/재사용 |
|---|---|---|
| PDF 파싱 | OKF 인입(`raganything_ingest.py`·MinerU) | 재사용 GREEN |
| Domain VO | `value_objects/market_brief.py`(`FeasibilityScore`§A.1, `MarketBrief`) | 신규 |
| Driver DTO | `driver_data.py`: `MarketRawFields` | 신규 |
| Domain svc | `services/feasibility_score.py`(4축, 80/60 경계 — 결정적) | 신규 |
| Use case | `application/use_cases/build_market_brief.py` | 신규 |
| Driver(2차) | `drivers/region.py`(보유) + 실거래/공시지가 driver | 재사용+신규(Phase 2) |
| Migration | 0013 `market_briefs` | 신규 |

#### Phase 분할
**Phase 0 — 입력형식 spike**: 소상공인365 PDF 구조(간단/상세) 필드 위치 확정. PDF 외 공공데이터(real-estate/공시지가) host는 라이브 확정.

**Phase 1 — FeasibilityScore 룰엔진 (RED→GREEN, 외부 무의존이라 먼저)**
- RED: `test/unit/domain/test_feasibility_score.py` — 4축 점수·80/60 verdict 경계·결정성(같은 입력 같은 출력)·데이터누락 시 축 강등.
- GREEN: `feasibility_score.py`.
```python
def score_feasibility(fields: MarketRawFields) -> FeasibilityScore: ...
```

**Phase 2 — 필드추출 (RED→GREEN)**
- RED: `test/integration/test_market_field_extract.py` — 파싱결과→`MarketRawFields`(유동인구·매출·경쟁·창폐업률) + 누락 "데이터 없음" 표기.
- GREEN: 추출 어댑터(파싱은 OKF 재사용).

**Phase 3 — build_market_brief use case (RED→GREEN)**
- RED: `test/unit/application/test_build_market_brief.py` — 점수+서술 분리(점수=룰, 서술=초안) + "예상매출=추정치"·"시세=과거신고가" 라벨 의무 + R1.
- GREEN:
```python
def build_market_brief(*, fields: MarketRawFields, profile: Any, scope: TenantScope,
                       repo: StateRepository, render: Any) -> MarketBrief: ...
```

**Phase 4 — 보고서 톤(§A.2 NarrativePolishPort, 서술만)** + 저장(0013).

#### 품질게이트
점수 결정성 · 점수/서술 분리(LLM은 서술만) · 추정치 라벨 · Clean Arch.

#### 리스크
segment 결정(D-B) — 신규창업 포함 여부. 헤드리스 슬라이스는 표면 독립이라 **결정만 떨어지면 Phase 1(점수룰)부터 즉시 RED 가능**.

---

### S-5. 마케팅 — 콘텐츠 초안 + 🟢🟡🔴 광고옵션  (헤드리스 착수가능, publish=seam)

**본질**: 콘텐츠=L1 초안(ModelGateway 경유), 광고진단=`AdvisoryBundle`(§A.1 — 단정금지·양면해석). 게시=R3 승인(표면 대기). 예산자동변경·가짜리뷰 영구금지.
**Scope 주의**: 마케팅(GRO)은 `PLAN_25`에서 **명시적 Phase 2** 결정. → **헤드리스 슬라이스(룰엔진+초안 seam)는 지금 작성 가능**하나, 착수 자체는 **D-A(GRO를 Phase 1로 당길지) 합의 후**. publish/표면(F2)은 Phase 2 seam으로 둔다.

#### 레이어 파일맵
| 레이어 | 파일 | 신규/재사용 |
|---|---|---|
| Domain VO | `value_objects/advisory.py`(§A.1 `AdvisoryBundle`/`AdvisoryOption`), `ContentDraft` | 신규 |
| Domain svc | `services/advise_options.py`(옵션 생성 룰 — 결정적) | 신규 |
| 포트 | `NarrativePolishPort`(§A.2) | 신규 |
| Use case | `application/use_cases/draft_content.py`, `advise_ad_options.py` | 신규 |
| 후처리 | NarrativePolish(서술 본문만, 표·수치 dict 우회) | 신규 |
| 게시(seam) | R3 `ApprovalGate`(보유) + 채널 connector(카카오/SNS, 외부·Phase 2) | 재사용+대기 |

#### Phase 분할
**Phase 1 — AdvisoryBundle 룰엔진 (RED→GREEN, 외부 무의존이라 먼저)**
- RED: `test/unit/domain/test_advisory_bundle.py` — ① 옵션 **≥2**(보수·적극 최소) ② 각 옵션 `upside`·`downside` **둘 다 비어있지 않음**(양면해석 강제) ③ `evidence_refs` 비어있으면 거부(**추정 금지** — 사실 결박) ④ `decision_owner='store_owner'` 고정.
- GREEN:
```python
def advise_options(*, signal: Mapping[str, Any], evidence_refs: Sequence[str]) -> AdvisoryBundle: ...
```

**Phase 2 — ContentDraft (RED→GREEN)**
- RED: `test/unit/application/test_draft_content.py` — ① 산출 `autonomy_level=L1`(게시 아님) ② ModelGateway 경유(egress-0, provider 직접호출 부재) ③ NarrativePolish는 **서술 본문에만** 적용(제목/해시태그 등 정형 필드 우회).
- GREEN:
```python
def draft_content(*, identity: RuntimeIdentity, brief: Mapping[str, Any],
                  gateway: ModelGatewayPort, polish: NarrativePolishPort,
                  policy: PolicySnapshot, budget: TokenBudget) -> ContentDraft: ...
```

**Phase 3 — 광고 진단 use case (RED→GREEN)**
- RED: `test/unit/application/test_advise_ad_options.py` — 광고 실적(사장 업로드 xlsx/dict, **외부 fetch 아님**) → `AdvisoryBundle`(🟢🟡🔴). 단정 표현 부재·예산 write 부재.
- GREEN: `advise_ad_options.py`(advise_options 룰 재사용).

**Phase 4 — 게시 seam (Phase 2 대기, 보안 RED만 선작성)**
- RED: `test/security/test_no_autopublish.py` — **자동게시 경로 부재**(R3 ApprovalGate 통과 없이 connector 호출 불가) · **예산변경 경로 영구부재** · 가짜리뷰/평점유도 부재. (connector 미구현이라 GREEN은 Phase 2, 보안 회귀는 지금 고정)

#### 품질게이트
AdvisoryBundle ≥2·양면해석·추정금지(evidence_refs) · 콘텐츠 L1 · NarrativePolish 서술 한정 · **자동게시/예산변경 영구부재 보안회귀** · Clean Arch.

#### 리스크
| 리스크 | 완화 |
|---|---|
| GRO=명시적 Phase 2(PLAN_25) | D-A 합의 전 미착수. 합의 시 헤드리스부터 |
| 정답없는 영역 단정 | AdvisoryBundle 양면해석 타입강제 |
| 게시 connector 외부의존 | Phase 4는 보안 RED만, GREEN은 카카오/SNS connector(Phase 2) |

---

### S-7. 채용 — 미충족 슬롯 watcher  (헤드리스 착수가능, 발동=seam)

**본질**: PEO-01 `detect_repeat_miss`(보유 GREEN) 트리거 → 공개 채용공고 watcher → shortlist+handoff. **유료열람·연락·제안 금지.** R0/R1 read-only.
**Scope 주의**: §5.2 조건부(미충족 반복 시에만). **driver+use case 헤드리스는 지금 작성 가능**(S-2와 동일 의존도), 트리거 *실발동*은 Automation EVENT 실배선(PLAN_07) 대기 → 그 부분만 seam.

#### 레이어 파일맵
| 레이어 | 파일 | 신규/재사용 |
|---|---|---|
| 트리거 | `detect_repeat_miss.py`(보유) → `Automation(EVENT)` 발동 | 재사용(발동은 seam) |
| Driver DTO | `value_objects/driver_data.py`: `JobPosting` | 신규 |
| Driver | `infrastructure/drivers/job_market.py`(공개 채용공고) | 신규(bizinfo 패턴) |
| Use case | `application/use_cases/watch_unfilled.py` | 신규 |
| 배선 | composition: `build_job_market_driver()` | 신규 |

#### Phase 분할
**Phase 0 — endpoint discovery (차단 게이트)**: 공개 채용공고 endpoint를 **site-agnostic discovery**(공개입구·RSS/sitemap·정적 JSON·모바일)로 확정, ToS·크롤링 경계 확인. 무인증 공개 우선, 키 필요 시 좁은 proxy route. 추측 금지.

**Phase 1 — JobMarketDriver (RED→GREEN)**
- RED: `test/integration/test_job_market_driver.py` — `httpx.MockTransport`로 공고목록 정규화(`JobPosting`: 직무·시급·근무조건·지역·source_url) + 5xx degrade(stale) + `assert_no_raw_secret`.
- GREEN: `job_market.py`(`map_posting`·`_normalize`·`JobMarketDriver.search`).
```python
def search(self, *, credential_ref: str, region: str, role: str,
           policy: PolicySnapshot | None = None, trace_id: str = "", span_id: str = "") -> list[JobPosting]: ...
```

**Phase 2 — watch_unfilled use case (RED→GREEN)**
- RED: `test/unit/application/test_watch_unfilled.py` — ① 미충족 슬롯 **반복 임계** 이상일 때만 활성(threshold, detect_repeat_miss 패턴 정렬) ② **shortlist까지만** 산출(연락처/지원 경로 부재) ③ R0/R1.
- GREEN:
```python
def watch_unfilled(*, unfilled_slots: Sequence[Any], postings: Sequence[JobPosting],
                   threshold: int = 3) -> tuple[JobPosting, ...]: ...  # shortlist
```

**Phase 3 — 트리거 결합 (RED, 발동 실배선은 PLAN_07 대기)**
- RED: `test/unit/application/test_recruit_trigger.py` — `detect_repeat_miss` 훅 → `AutomationInbox.enqueue`(사장 검토 큐, 자동실행 아님). EVENT *실발동*(스케줄러)은 PLAN_07 seam.

**Phase 4 — 보안 회귀**
- RED: `test/security/test_recruit_boundary.py` — **유료열람·자동연락·자동제안 경로 영구부재** · 공개공고 read-only.

#### 품질게이트
shortlist까지(연락/제안/유료 부재 보안회귀) · 미충족 반복 트리거 정렬 · 공개 endpoint·discovery · Clean Arch.

#### 리스크
| 리스크 | 완화 |
|---|---|
| 공개공고 ToS/크롤링 | Phase 0 discovery 게이트·무인증 공개 우선 |
| EVENT 실발동 미배선 | Phase 3는 inbox enqueue까지, 발동은 PLAN_07 seam |
| §5.2 조건부 우선순위 | 헤드리스 완성 후 발동만 연결(저비용) |

---

## C. 통합 — 순서 · 합의 체크리스트 · 승격 경로

### C.1 착수 순서 (현 포인터 비대체, 사인오프 대기 중 병렬 fill)
```
W0  §A 공유 계약 PR (ports.py+test_runtime_contracts+TESTING) ── 전체 선행, 단일 PR
 │
 ├─ 지금(잔여 — 합의 불요): S-3(노무 정형화)  ·  S-6(MFDS 코퍼스)  ·  S-4(MON-03 보강)
 ├─ D-A·D-B 합의 후(신규):  S-2(실사, Phase0 spike 선행)  ·  S-1(상권 헤드리스, 점수룰부터)
 └─ 헤드리스 착수가능(전달=seam): S-5(GRO, D-A 합의 후 룰엔진부터)  ·  S-7(§5.2, driver+watch부터)
       → publish connector(S-5)·EVENT 실발동(S-7)만 Phase 2 seam 대기
```

### C.2 합의 체크리스트 (착수 전 ✅ 필요)
- [ ] **D-A** MVP scope 확장(S-2·S-1) — 동건
- [ ] **D-B** segment(예비창업 포함?) — 동건
- [ ] **D-C** 현 포인터(카카오/배포) 대비 병렬 fill 합의 — 민수·태환
- [ ] **D-D** 세무 캘린더·위생 citation 법무 경계 — 동건+법무
- [ ] §A 공유 계약 PR 리뷰 — 민수+태환 페어(포트 freeze 관례)
- [ ] 각 신규 driver host의 egress allowlist 등재 + 라이브 확정

### C.3 PLAN_00 §1.1 승격 경로 (합의 후)
1. 채택 솔루션을 **`PLAN_00 §1.1 Active Plan Registry`에 행 추가**(또는 잔여는 기존 PLAN_36/03/04에 흡수) — `implementation_status`·`gate_status`·`blocking_gate`·`next_action`.
2. §A 공유 계약 PR 머지(W0).
3. 각 Phase RED 스텁 `@pytest.mark.awaiting_impl("PROPOSAL S-N …")` 추가 → RED→GREEN→REFACTOR.
4. 외부 host 라이브 확정 + allowlist 등재.
5. 자가검증(HARNESS_PROTOCOL §7): `ruff check src test` · `mypy src` · `pytest -m "not awaiting_impl"` · `pytest -m security`.

### C.4 산출물 요약 (구현 시 신규 파일 인벤토리)
| 솔루션 | 신규 VO | 신규 svc/uc | 신규 driver | 신규 test | migration |
|---|---:|---:|---:|---:|---:|
| S-2 | 1(fact_sheet) | 2 | 1 | 3 | 0011 |
| S-4 | 1(checklist) | 2 | 0 | 4 | 0012 |
| S-3 | 1(rate_table) | 1(+tax) | 0 | 3 | seed+tax |
| S-6 | 0 | 1(corpus) | 0 | 2 | — |
| S-1 | 2(brief) | 2 | 1(2차) | 4 | 0013 |
| S-5 | 2(advisory) | 2 | 0 | 3 | — |
| S-7 | 1(posting) | 1 | 1 | 2 | — |

---

### 부록: 근거 코드 (정독 — 시그니처/패턴 출처)
- 드라이버: `src/infrastructure/drivers/{base,bizinfo}.py`(GET-only·CredentialInjectingTransport·daily_quota·stale degrade)
- use case: `match_and_draft.py`(L1·T3·DraftRenderer seam), `detect_repeat_miss.py`(propose 트리거)
- 배선: `composition.py`(`build_*_driver`·`ingest_corpus`·`ingest_bizinfo_grants`)
- 계약: `ports.py`(ActionRiskTier·ApprovalGate·Automation·AutomationInbox·NotifyPort·LaborerOutsourcingPort), `enums.py`(AutonomyLevel L0~L4·MutabilityTier)
- 기존 자산: `labor_rate_set_2026.sql` seed·`labor_payroll.py`·`labor_constraints.py`(S-3 substrate), `manual.py`(S-6), OKF `raganything_ingest.py`·`law_corpus.py`(S-1·S-6)
