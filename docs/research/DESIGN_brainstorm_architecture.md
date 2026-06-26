# Brainstorm 솔루션 × 현 아키텍처 — 설계 분석 (S-1 ~ S-7)

> **작성**: 2026-06-27 · **선행**: [`RESEARCH_cowork_kskill_storeos_brainstorm.md`](RESEARCH_cowork_kskill_storeos_brainstorm.md) (S-1~S-7 brainstorm)
> **목적**: brainstorm 7솔루션을 **현 Store OS 백엔드 아키텍처(Clean Arch · `ports.py` contract-first · Driver/OKF/Capability seam · egress-0)** 위에 *어떻게 설계할지* 레이어·포트·DTO·드라이버·use case·위험등급·TDD 단위로 구체화한다.
> **권한/위계**: 본 문서는 **advisory 설계노트**다. 정본은 `PLAN_00_index.md §1.1`(상태)·`ports.py`(계약)·SPEC(행동). 충돌 시 Store OS wins(HARNESS_PROTOCOL §0). 여기서 제안하는 포트/DTO는 **착수 시 단일 PR 동기화**(`ports.py`+`test_runtime_contracts.py`+`TESTING.md`, HARNESS_PROTOCOL §5)로만 확정된다 — 본 문서가 계약을 확정하지 않는다.
> **검증 원칙**: 외부 API endpoint·스키마는 **추측 금지**. 아래 드라이버 스켈레톤의 host/path는 모두 `라이브 확정 필요` 표기이며 data.go.kr/odcloud 콘솔·실호출로 확정 후 박는다(기존 `bizinfo.py`의 facet 키 라이브 확정 관례와 동일).

---

## 0. 한눈에 — 설계 결론

| 솔루션 | 본질 | 신규 구조물 | 재사용(이미 보유) | 위험상한 | Phase |
|---|---|---|---|---|---|
| **S-2 실사/프로필** | 사업자번호 → 사실 교차조회 | `BusinessStatusDriver`(nts) + `BizFactSheet` DTO + `verify_business` use case | BaseDriver·CredentialInjectingTransport·datagokr 패턴 | **R1**(read-only) | **1-now** |
| **S-4 지원금 패키지** | MON-03에 마감알림·체크리스트·HWP 초안 | `GrantPackage` DTO + `notify_grant_deadline`·`render_grant_docs` use case | BizinfoDriver·match_and_draft·NotifyPort·match 흐름 | R1(초안 L1) | 1.5 |
| **S-3 세무·노무** | 계산=룰엔진+요율SSOT, 근거=OKF | `RateTable`(effective_from) + `tax_calendar` 룰 + LAB-01 잔여 | LAB-01(PLAN_36)·LawDriver·OKF RuleReference·LaborerOutsourcingPort | R2 제안 / R4 제출금지 | LAB-01 진행 |
| **S-6 위생/폐기** | MFDS/폐기 = OKF Tier2 코퍼스 | `mfds`/`waste` 코퍼스 로더 + EXE-01 `requires_photo` | KnowledgeIngestionPort·AgeOKFAdapter·ingest_corpus·EXE-01 | R1(citation만) | EXE-01 §4.4 |
| **S-1 상권** | PDF/공공데이터 → 결정적 4축 점수 | `MarketBriefDriver` + PDF 인입 + `score_feasibility` 룰 | OKF 인입 substrate·region.py | R1 | 2 |
| **S-5 마케팅** | 콘텐츠 초안 + 🟢🟡🔴 광고옵션 | `ContentDraft`·`AdvisoryOptions` DTO + GRO use case | AutonomyLevel·ModelGateway·품질게이트 | R2 초안 / R3 게시 | 2 |
| **S-7 채용** | 미충족 슬롯 → 시장 watcher | `JobMarketDriver` + `watch_unfilled` use case | PEO-01 detect_repeat_miss·Automation | R0/R1 | 2 |

**관통 설계명제**: brainstorm의 외부 패턴은 전부 *프롬프트가 아니라 코드/계약*으로 흡수한다(SPEC §5.1). 외부 helper는 **normalize 로직만 참고**, 실행은 first-party Driver(egress-0). 모든 솔루션은 **"근거 제공·초안·HITL handoff"까지만** — 제출/확정/판정은 영구 코드 부재(T3/R4).

---

## 1. 설계 원칙 — 외부 패턴을 현 아키텍처로 흡수하는 5규칙

1. **차용=패턴, 실행=Driver**. 외부 SKILL/helper의 site-discovery·필드검증·normalize만 참고해 `infrastructure/drivers/`에 first-party로 재구현. MCP/WebFetch 직결·외부 코드 실행 금지(egress-0, D7). 모든 외부콜은 `BaseDriver.call` → `assert_egress_allowed` + `assert_no_raw_secret` 통과.
2. **계산은 룰엔진, 근거는 OKF**(§10.3). 외부 스킬의 "점수·등급·판정"은 *결정적 룰 코드*(domain/services)로, "법령·기준 인용"은 *OKF RuleReference*(`source_type='law_ref'`, `trust_level='official'`)로 분리. LLM은 서술 초안에만, 표·수치 산출물에는 후처리 금지.
3. **사실+출처+조회시각, 점수 금지**(biz-health-check 사상). 실사/조회 계열 출력 DTO는 판정 라벨을 담지 않는다 — 사실값 + `source_url` + `fetched_at` + 섹션별 `unavailable+사유`(graceful degrade)만. 판단은 사장 몫.
4. **자율도 ∝ 결정론**(PLAN_33). 정답 있는 영역(세무 계산·자격 매칭)=룰엔진 L1, 정답 없는 영역(마케팅·발주)=🟢🟡🔴 강도별 옵션 제시 후 사장 결정(AutonomyLevel propose). 비가역·고위험 side-effect만 HITL(ApprovalGate).
5. **단일 포트 표면**(contract-first). 새 capability/driver는 `ports.py` 포트에만 의존. 신규 포트는 §5 PR 동기화로만 추가. composition root(`composition.py`)에서만 driver↔use case 결합.

---

## 2. 공통 메커니즘 설계 (cross-cutting — 여러 솔루션이 공유)

### 2.1 신규 Driver 추가 레시피 (검증된 템플릿 = `bizinfo.py`)

모든 데이터-인입 솔루션(S-1·S-2·S-7)은 동일 4단 구조를 따른다:

```
1) DTO            src/domain/value_objects/driver_data.py 에 frozen dataclass 추가(stdlib only)
2) mapper         map_X_item(raw: Mapping) -> XDTO         # raw/normalized 분리(외부 스키마 변동 흡수)
3) normalizer     _normalize_page(body) -> (list[XDTO], int)
4) Driver         @dataclass class XDriver: base: BaseDriver; daily_quota; calls_today
                    fetch_page(*, credential_ref, ..., policy, trace_id, span_id) -> ...
                      → DriverRequest(target_host, path, params, arguments={key: credential_ref})
                      → self.base.call(request, cache_key=, idempotency_key=, normalizer=, policy=)
5) 배선           composition.py: build_X_driver() — CredentialInjectingTransport(HttpxTransport(),
                    resolver=lambda ref: os.environ[KEY] if ref==CRED_REF else None, arg_key=, param_name=)
```

**불변식**: credential은 `cred://...` ref로만 전달(raw secret은 `assert_no_raw_secret`가 거부), 일 한도 초과 시 `DriverError` 차단, 재시도 소진 시 stale 캐시 degrade(graph 비중단). 테스트는 `httpx.MockTransport`로 네트워크 없이.

### 2.2 references rate SSOT → 룰엔진 요율 테이블 (S-3 핵심)

cowork `tax-helper`의 `references/2026-rates.md`(4대보험 요율 단일 파일, "변경 시 이 파일만") = 우리 **룰엔진 2-레이어의 요율-데이터 레이어**. 설계:

```python
# src/domain/value_objects/rate_table.py  (frozen, 외부 무의존)
@dataclass(frozen=True)
class RateEntry:
    rate_key: str          # "health_insurance" | "national_pension" | "vat" ...
    rate: Decimal          # 요율(예: 0.0709)
    effective_from: date   # 적용 시작(버전관리 — 과거 신고 재현 가능)
    effective_to: date | None
    legal_basis_ref: str   # OKF RuleReference concept_id(근거 결박)

@dataclass(frozen=True)
class RateTable:
    entries: tuple[RateEntry, ...]
    def resolve(self, rate_key: str, on: date) -> RateEntry: ...   # effective 구간 선택(결정적)
```

- **계산 코드**(domain/services)는 `RateTable.resolve(key, on=귀속일)`로 요율을 얻어 *결정적*으로 계산. LLM 미개입.
- **요율 적재**는 `effective_from` 버전 행으로만 추가(기존 행 불변) — 연도 개정 시 신규 행 INSERT.
- **근거**는 `legal_basis_ref` → OKF `OKFSearchResult(source_type='law_ref')`. 계산값 ≠ 법령 인용(SPEC §6.3: LawText는 근거 전용·계산 미사용).
- **세무 캘린더**(홈택스 신고 마감)는 동일하게 `TaxCalendarEntry(filing_key, due_date_rule, basis_ref)` 룰 테이블 → S-4 마감알림(§2.6)과 공유.

### 2.3 품질게이트 (ai-slop → humanize-korean) = 결정적 산출물 후처리 (S-5·전 서술산출물)

외부의 "모든 텍스트 산출물 → ai-slop-reviewer → humanize-korean" 전역 불변식을 우리는 **ModelGateway 경유 후처리 단계 + 적용범위 코드 강제**로 흡수:

```python
# 새 포트(착수 시 PR 동기화) — 산출물 톤 정규화 경계
@runtime_checkable
class NarrativePolishPort(Protocol):
    """서술 본문 전용 톤 정규화(AI-tell 제거). 표·수치 산출물에는 호출 금지(코드가 분기).
    구현은 infra: ModelGateway.complete(purpose='support_reply' 류) 경유(egress-0).
    AI-tell 패턴은 프롬프트가 아니라 OKF 톤 룰 SSOT(curated)로 주입."""
    def polish(self, *, identity: RuntimeIdentity, text: str, tone_ref: str) -> str: ...
```

**불변식**(cowork와 동일): ① 서술(narrative) 본문에만 적용, **점수표·요율·계산결과 dict는 우회**(호출 지점에서 타입 분기) ② 결과는 여전히 *초안*(자동 게시 금지) ③ 톤 룰은 OKF `trust_level='curated'` 코퍼스로 관리. → 외부의 `humanize-korean` 40+패턴을 프롬프트 복붙이 아니라 *룰 테이블*로 코드화.

### 2.4 🟢🟡🔴 강도별 옵션 출력 DTO (S-5 광고·S-3 절세·발주 — 정답 없는 영역)

`meta-ads-analyzer`의 "단정 금지·보수/중도/적극 3옵션·양면해석"을 **AutonomyLevel(propose)와 결합한 출력 DTO**로:

```python
@dataclass(frozen=True)
class AdvisoryOption:
    intensity: Literal["conservative", "moderate", "aggressive"]   # 🟢🟡🔴
    action_summary: str
    upside: str
    downside: str            # 양면해석 의무(한쪽만 금지)
    evidence_refs: tuple[str, ...]   # 근거 OKFRef/관측(추정 금지 — 사실 결박)

@dataclass(frozen=True)
class AdvisoryBundle:
    options: tuple[AdvisoryOption, ...]   # ≥2(보수·적극 최소)
    decision_owner: Literal["store_owner"]  # 결정은 항상 사장(자동 적용 부재)
```

룰엔진이 옵션 *집합*을 생성, 선택·실행은 사장(승인 후에만 R3 commit). 마케팅 예산 자동변경·평점유도는 영구 금지(제안서 §8).

### 2.5 사실시트 DTO (biz-health-check 사상 — S-2·S-1 공유)

```python
@dataclass(frozen=True)
class FactItem:
    label: str
    value: str | None             # None = 미조회
    source_url: str | None
    fetched_at: str               # 조회시각(ISO) — 신선도 정직성
    status: Literal["ok", "unavailable"]
    unavailable_reason: str | None = None   # 섹션별 graceful degrade

@dataclass(frozen=True)
class FactSheet:
    subject_ref: str              # 사업자번호 등(redaction 대상은 ref만)
    items: tuple[FactItem, ...]
    # 점수·등급·"위험" 라벨 필드 부재 — 판단은 사장 몫(설계 불변식)
```

**핵심**: `FactSheet`에는 score/grade/risk 필드를 *구조적으로* 두지 않는다 → "판정 금지"를 타입으로 강제. 한 항목 driver 실패는 `status='unavailable'`로 정직 강등, 전체 시트는 반환.

### 2.6 마감 알림 (S-3 세무캘린더·S-4 지원금마감 공유) = Automation + NotifyPort

이미 보유한 `Automation`(TriggerKind.SCHEDULE/EVENT) + `AutomationInbox` + `NotifyPort` + `notify_deadline` use case로 D-7/D-3 알림을 구성. 신규 driver 불요 — 룰 테이블(요율/캘린더/공고 apply_end)의 날짜를 트리거로 인박스 enqueue → 사장 검토 큐(자동 제출 아님, T3).

---

## 3. 솔루션별 상세 설계

### S-2. 사업자번호 실사/프로필 검증 ★ 즉시 (Phase 1-now)

**문제**: 온보딩 프로필 오류 → 전 capability false positive / 거래처 사고(폐업·체납·제재) 사후 인지.

#### 레이어 매핑
| 레이어 | 구성물 | 신규/재사용 |
|---|---|---|
| Domain | `FactSheet`/`FactItem` DTO(§2.5), `BusinessNumber` VO(검증·정규화 10자리) | 신규 |
| Application | `verify_business(*, biz_no, driver, scope) -> FactSheet` use case | 신규 |
| Infrastructure | `BusinessStatusDriver`(국세청 사업자상태, data.go.kr/odcloud route) | 신규 |
| Composition | `build_business_status_driver()` (serviceKey = `DATA_GO_KR_API_KEY` 재사용) | 신규(datagokr 패턴 복제) |

#### 드라이버 스켈레톤 (host/path 라이브 확정 필요)
```python
# src/infrastructure/drivers/business_status.py
_HOST = "api.odcloud.kr"           # ⚠ 라이브 확정 필요(국세청 사업자등록 상태조회 — data.go.kr 등재)
_PATH = "/api/nts-businessman/v1/status"   # ⚠ 라이브 확정 필요(POST 여부·요청형식 포함)

def map_status_item(raw: Mapping[str, Any]) -> FactItem: ...   # b_stt(계속/휴업/폐업)·tax_type 등 → FactItem
def _normalize(body: Mapping[str, Any]) -> list[FactItem]: ...

@dataclass
class BusinessStatusDriver:
    base: BaseDriver
    daily_quota: int = 10_000
    calls_today: int = 0
    def lookup(self, *, credential_ref: str, biz_no: str, policy=None, trace_id="", span_id="") -> list[FactItem]:
        # DriverRequest(target_host=_HOST, path=_PATH, params/arguments={serviceKey: credential_ref, b_no:[biz_no]})
        # → self.base.call(... normalizer=_normalize ...)  → FactItem 목록
```
> ⚠ **검증 게이트**: 이 API는 POST + JSON body(`b_no` 배열)일 수 있어 현 `HttpxTransport`(GET 전용)·`DriverRequest`(params만) 확장이 필요할 수 있다. 착수 1순위 작업 = **실호출로 메서드/요청형식 확정** 후 BaseDriver POST seam 필요시 추가(PLAN_02 보강). 추측 금지.

#### use case·위험·승인
- `verify_business`는 포트(`StateRepository`/driver 추상)만 의존, **R1 read-only**(commit 경로 부재). 결과 `FactSheet`는 점주 화면 표시 + 온보딩 프로필 보정 *제안*(자동 덮어쓰기 금지 — propose).
- 거래처 실사 카드(§5.5)도 동일 use case 재사용, subject만 거래처 사업자번호.

#### TDD RED
- `test/unit/domain/test_business_number.py` — 정규화/검증(10자리·체크섬), `test/integration/test_business_status_driver.py` — MockTransport로 휴업/폐업/정상/미등록 4케이스 + `unavailable` degrade. `test/unit/application/test_verify_business.py` — FactSheet에 score 필드 부재(판정금지) 회귀.

#### Clean Arch 체크
domain DTO 외부의존 0 · use case는 driver 추상에만 · 키 주입은 composition root · egress allowlist에 `_HOST` 추가.

---

### S-4. 지원금 패키지 (MON-03 보강, Phase 1.5)

**문제**: 공고는 매칭되나 마감 추적·제출서류·서식 작성이 사장 부담.

#### 설계 — 신규 driver 0개, MON-03 흐름에 3노드 추가
| 추가물 | 레이어 | 설계 |
|---|---|---|
| `notify_grant_deadline` use case | Application | `grant_applications`(draft) + `apply_end` → D-7/D-3 `Automation`(SCHEDULE) → `AutomationInbox.enqueue` → `NotifyPort.send`(인앱). 자동제출 아님 |
| `GrantChecklist` DTO + `build_checklist` | Domain/App | 공고 `field`별 제출서류 체크리스트(룰 테이블, 정적 매핑) |
| `render_grant_docs`(HWP/문서 초안) | Application | `match_and_draft`의 `DraftRenderer` seam 확장 — 본문 dict → 문서 렌더 seam(infra가 HWP/PDF 생성, status='draft' 유지) |

- 전부 **기존 `match_and_draft`/`ingest_grants`/`NotifyPort` 재사용**. 자율성 **L1 고정**(제출·자격확정 경로 영구 부재, SPEC §9.4 MUST). coordinator 체이닝(sbiz진단→매칭→브리프)은 우리 식 **그래프 노드 시퀀스**(`okf_view`→`match`→`draft`→`notify`)로 — 외부 agent.md를 그래프로 번역.
- 차용: business-grant-coordinator의 "자격·마감·요건 사실보존·추정금지" 게이트 = `can_generate_draft`(신선·신뢰 미달 시 초안 차단·추천만)에 이미 구현됨.

#### TDD RED
`test/unit/application/test_notify_grant_deadline.py`(D-7 경계·중복알림 멱등), `test/unit/domain/test_grant_checklist.py`(field→서류 매핑), `test/e2e/test_grant_loop.py` 확장(매칭→초안→마감알림 풀루프, 제출경로 부재 회귀).

---

### S-3. 세무·노무 (LAB-01 진행 + 요율 SSOT)

**문제**: 신고 일정·금액 불확실 → 가산세·과태료 리스크.

#### 설계 — LAB-01(PLAN_36) 골격에 §2.2 요율 SSOT 적재
- **계산**: `RateTable`(4대보험·주휴·퇴직금·3.3%·부가세) + 계산 코드(domain/services). 이미 LAB-01이 룰엔진 2-레이어로 설계됨 → **잔여 = 요율 실값 적재**(`effective_from` 버전 행) + 세무 캘린더 룰.
- **근거**: `LawDriver`(보유) → `ingest_corpus`로 법제처 조문 OKF 적재(`workspace='law_common'`, `RuleReference`). 계산은 OKF를 *읽지 않음* — `legal_basis_ref`로 표시만(SPEC §6.3).
- **위험/경계**: 계산·초안 = R2 propose. **신고/제출 = R4 금지**. 고위험(근로자성 판단·분쟁·신고 제출)은 `LaborerOutsourcingPort.handoff`(보유)로 위임 — 세무는 동형 포트(세무사 handoff) 신설 후보.
- **체인**: PEO-02 출퇴근 기록부(PLAN_35, GREEN) → LAB-01 수당계산 이미 설계됨. tax 캘린더 마감알림은 §2.6 공유.

#### TDD RED
`test/unit/domain/test_rate_table.py`(effective_from 구간 선택·과거귀속일 재현), `test/unit/domain/test_labor_calc.py`(요율 결박 계산 결정성), `test/security/test_labor_no_filing.py`(R4 제출경로 부재·handoff 강제).

---

### S-6. 위생·폐기 매뉴얼 (EXE-01 §4.4, OKF Tier 2 코퍼스)

**문제**: EXE-01 사진인증의 "무엇을 인증?"이 불명확, F&B 위생기준 산재.

#### 설계 — 신규 driver 최소, OKF 인입 substrate 재사용
- **코퍼스**: MFDS 식품위생·생활폐기 기준 → OKF Tier 2(`PLAN_32B`). `LAW_CORPUS`/`ingest_corpus` 패턴 복제로 `mfds`/`waste` 코퍼스 로더 추가(driver는 공개 API/공시 문서, 무인증 우선). 인입 파이프라인(`KnowledgeIngestionPort`·`AgeOKFAdapter`·vision docker)은 GREEN — **로더·코퍼스 정의만 신규**.
- **EXE-01 연결**: 점검 항목별 `requires_photo` 플래그 + 항목의 `basis_ref`(OKF citation). 위생 **"적합 판정" 금지** — citation + 사진 사실기록만(VisionJudgment는 pass/fail 사진품질 판정이지 위생 합격 판정 아님).
- **위험**: R1(인용·기록). 판정·행정처분 예측 부재.

#### TDD RED
`test/integration/test_mfds_corpus_load.py`(코퍼스 idempotent 적재·citation 결박), `test/unit/domain/test_checklist_requires_photo.py`(항목→requires_photo·basis_ref).

---

### S-1 / S-5 / S-7 — Phase 2 설계 스케치 (웹 표면 선행)

> F1/F2/F3 웹 표면 미구현이라 Phase 2. 설계 방향만 고정(상세는 PLAN_17/12·13/§5.2 승격 시).

- **S-1 상권**(INT-03): `MarketBriefDriver`(소상공인365 PDF 인입 + real-estate/공시지가/density 공공데이터) → OKF 인입 substrate 재사용 → **결정적 4축 점수 룰엔진**(sbiz365의 feasibility-scoring을 코드로) → "조건부 적합+보완전략" 보고서. "예상매출=추정치"·"시세=과거신고가" 라벨 의무(§2.5 FactSheet + 점수는 별도 룰). region.py 드라이버 패턴 재사용.
- **S-5 마케팅**(GRO-01/02): 콘텐츠 = `ContentDraft`(L1/R2 초안) ModelGateway 경유 → §2.3 NarrativePolish 후처리. 광고 = §2.4 `AdvisoryBundle`(🟢🟡🔴). 게시=R3 승인. 예산자동변경·가짜리뷰 영구금지.
- **S-7 채용**(§5.2): `JobMarketDriver`(공개 채용공고 watcher) + `watch_unfilled` use case. **트리거 = PEO-01 `detect_repeat_miss`**(미충족 슬롯 반복) → `Automation(EVENT)` 발동. R0/R1, shortlist+handoff까지(유료열람·연락·제안 금지).

---

## 4. 통합 로드맵 & PLAN 승격 경로

```
Phase 1-now ── S-2 BusinessStatusDriver(검증게이트 통과 후) ──┐
                 └ 온보딩 프로필검증 + 거래처 실사카드(§4.1·§5.5)
Phase 1.5  ── S-4 MON-03 보강(마감알림·체크리스트·문서초안)  ──┤  driver 0 신규
            ── S-3 LAB-01 요율 SSOT 적재 + 세무캘린더         ──┤  (LAB-01 진행 중)
            ── S-6 MFDS/폐기 OKF Tier2 코퍼스(EXE-01 §4.4)    ──┘  인입 GREEN 재사용
Phase 2    ── S-1 INT-03 상권 / S-5 GRO 마케팅 / S-7 §5.2 채용   (웹 표면 선행)
```

**PLAN 승격 규율**: 본 설계노트는 advisory. 실제 착수 시 →
1. `PLAN_00 §1.1 Active Plan Registry`에 행 추가(또는 기존 PLAN_04/36/03 보강으로 흡수) + `gate_status`.
2. 신규 포트/DTO(`FactSheet`·`RateTable`·`NarrativePolishPort`·`AdvisoryBundle`)는 **§5 단일 PR 동기화**(`ports.py`+`test_runtime_contracts.py`+`TESTING.md`).
3. capability별 RED 테스트(`@pytest.mark.awaiting_impl("S-N ...")`) 추가 → RED→GREEN→REFACTOR.
4. 외부 API host는 egress allowlist 등재 + 라이브 확정 후 박기.

---

## 5. 리스크 & 미결 (사람 결정/검증 필요)

| 항목 | 종류 | 차단 대상 |
|---|---|---|
| 국세청 사업자상태 API 메서드/요청형식(POST·b_no 배열?) | **API 검증** | S-2 드라이버 — 실호출 확정 전 미착수. `HttpxTransport` GET-only → POST seam 필요 가능성 |
| data.go.kr 사업자상태 endpoint 등재·키 권한 | 검증 | S-2 — `DATA_GO_KR_API_KEY` 재사용 가능 확인 |
| MFDS/폐기 코퍼스 출처·라이선스·갱신주기 | 코퍼스 결정 | S-6 — PLAN_32B Tier 분류 |
| 4대보험/세율 2026 실값·세무 캘린더 근거 | 법무/노무 | S-3 — LAB-01 W0.5 게이트는 해제됨, 세무(MON-01)는 Phase 2 법무 확인 |
| HWP 서식 생성 수단(egress-0 내 first-party 렌더) | 설계 | S-4 문서초안 — 외부 moai-office 직결 금지, 자체 렌더 seam |
| NarrativePolish 톤 룰 SSOT 코퍼스 | 콘텐츠 | S-5 — OKF curated |

**불변 경계(전 솔루션)**: 신고·제출·자격확정·급여확정·세무사/노무사 대체·징계자동화·예산자동변경·가짜리뷰 = **영구 금지**(T3/R4). 본 설계의 어떤 것도 이 경계를 넘지 않는다.

---

### 부록: 본 설계가 근거한 현 코드 (정독)
- 드라이버: `src/infrastructure/drivers/{base,bizinfo,law,region}.py`, `credential_transport.py`
- use case: `src/application/use_cases/match_and_draft.py`(L1·T3 패턴)
- 배선: `src/infrastructure/composition.py`(`build_*_driver`·`ingest_corpus`·`ingest_law`)
- 계약: `src/domain/interfaces/ports.py`(OKFSearchResult·ActionRiskTier·ApprovalGate·Automation·AutomationInbox·LaborerOutsourcingPort·InquiryPort), `src/domain/value_objects/driver_data.py`(GrantCatalog·LawText·VisionJudgment)
- OKF: `src/infrastructure/okf/{age_adapter,law_concept,law_corpus,ingest_queue}.py`
