# 구현 계획 — PLAN_02 드라이버 (Drivers)

**My Shop Manager · External Drivers (계약 우선)**

**Status**: ✅ Complete (전 Phase 어댑터 GREEN, seam 검증; 실 Supabase/라이브 키 배선은 composition root) · **Started**: 2026-06-14 · **Last Updated**: 2026-06-19
**상위**: [PLAN_00_index.md](./PLAN_00_index.md) · **기반**: [PLAN_01_foundation.md](./PLAN_01_foundation.md)
**SPEC**: §4.6·§13·§14 + 데이터소스 리서치 v2.0 §10 + 진단 §C

> **ADR 적용**: 드라이버는 PLAN_01의 포트(`NotifyPort` 등)를 구현하는 **어댑터**다. capability는 어댑터 구현이 아니라 포트에만 의존한다. 모든 드라이버는 `DriverError`로 외부 장애를 격리(SPEC §14)하고 `raw_payload`+`normalized_payload`를 분리 저장한다.
> **PLAN_26/27 적용**: LLM/Vision 성격의 드라이버는 provider SDK를 직접 호출하지 않고 `ModelGatewayPort`를 경유한다. tool/action 성격의 driver call은 provider adapter를 직접 호출하지 않는다. Application use case는 `ToolCallEnvelope(category="driver")`를 만들고, `ToolPolicyGateway.authorize()`가 `EXECUTE_SYNC` 또는 `DEGRADE`를 반환한 경우에만 adapter를 호출한다.

---

## 0. 개요

### 0.1 Feature Description
capability가 외부 세계와 통신하는 어댑터 집합: ① 모바일웹 업로드+Vision ② 기업마당 지원사업 ③ 소진공 상권 ④ 기상청 ⑤ 법제처 ⑥ notify. **공개 정부 API는 자체 키로 직접 호출(제3자 프록시 비경유, 진단 §C-2).** 카카오·POS는 Phase 2(포트 stub만).

### 0.2 Success Criteria
- [ ] 모든 드라이버가 PLAN_01 포트 구현, capability는 어댑터 직접 import 0
- [ ] 외부 장애가 graph를 멈추지 않음(`DriverError` 격리 + stale 캐시) — SPEC §14·§17
- [ ] data.go.kr 인증키·트래픽 한도 운영(운영계정 전환), 호출 idempotency·캐시
- [ ] 업로드 사진: tenant prefix·signed URL·`sha256`·서버 `captured_at`(진단 §D-3)
- [ ] LLM 추출/Vision 결과에 `source_url·confidence·model_version·prompt_version·token_cost·trace_id·span_id` 메타 저장
- [ ] Vision/LLM 호출은 모두 `ModelGatewayPort` 경유, provider 직접 호출 0건
- [ ] 모든 driver call은 `ToolCallEnvelope(category="driver")` + `ToolPolicyGateway`를 경유하고 `per_tool_timeout`, retry/degraded-mode, raw/normalized 저장, tenant allowlist를 가진다

---

## 1. Architecture Decisions

### 1.1 Layer Mapping
| Layer | Components |
|---|---|
| Domain | 드라이버 포트(PLAN_01에 정의됨), `DriverError`, `RegionData·WeatherData·GrantCatalog·LawText·StoredFile` DTO (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| Application | 드라이버 호출 유스케이스(캐시·degrade·idempotency 정책) |
| Infrastructure | HTTP 클라이언트 어댑터(기업마당·소진공·기상청·법제처), Supabase Storage, Vision adapter(`ModelGatewayPort` 경유), notify 구현 |

### 1.2 Key Decisions
| Decision | Rationale |
|---|---|
| 공개 API 자체 키 직접 호출 | K-skill 프록시는 개인용·제3자 데이터 통과 위험(진단 §C-2/C-3) |
| 드라이버 = 얇은 어댑터, 정책은 application | 교체·테스트 용이 |
| raw+normalized 분리 저장 | 외부 스키마 변동 대응(진단 §4.2) |
| Vision/LLM = ModelGatewayPort 경유 | token/cost·prompt/model version·eval sampling·fallback을 단일 통제점에서 계측 |
| tenant allowlist + degraded mode | 테넌트별 외부 API 허용 범위와 장애 시 fallback을 명시 |
| 카카오·POS = Phase 2 stub | 채널 결정·파트너 절차(리서치 §10.2) |
| **Store OS는 Sandbox-as-Tool(Pattern 2)를 채택한다** | DCM-007 credential 외부화 + `ToolPolicyGateway`가 모든 tool call을 감싸는 구조와 정합 — 새 결정이 아니라 implicit 선택의 명문화 `[PLAN_31 T6-F3]` |

---

## 2. Dependencies
- PLAN_01 포트(`NotifyPort·StateRepository·Outbox·TenantScope`) 확정
- data.go.kr 계정·인증키(기업마당 `crtfcKey`/`serviceKey`, 소진공 15012005, 기상청 15084084, 국세청 사업자등록 15081808), 법제처 `OC`
  - **실존검증 2026-06-19 (리서치 §11)**: 위 ID/엔드포인트 전부 라이브 확인. 법제처 본문 조회 스펙 확정 — `law_ref_fetch`는 `lawService.do?target=law`(전문) 또는 `target=lawjosub&JO=000200`(조문단위), `OC`/`ID`\|`MST`/`type=JSON`(가이드 `lsNwJoListGuide`). K-skill `korean-law-search`와 동일 흐름(직접 호출, proxy 비경유).
- Supabase Storage 버킷(tenant prefix 정책)
- PLAN_01 `ModelGatewayPort` 및 Vision 가능 provider allowlist
- **미해결**: POS 파트너 수수료·절차(리서치 §10.2 잔여), 기업마당 약관 원문

---

## 3. Test Strategy
| Type | 대상 |
|---|---|
| Unit | 정규화 매퍼(외부 응답→DTO), 캐시·degrade 정책 (HTTP 목) |
| Integration | 실제 API 스모크(플래그), Storage 업로드·signed URL, `ModelGatewayPort` 기반 Vision 판정 |
| Resilience | timeout·5xx·rate-limit 시 DriverError 격리·stale 캐시·재시도 |
| Observability | driver/model span에 `trace_id/span_id`, latency, retry, token/cost, degraded-mode 기록 |

---

## 4. Implementation Phases

### Phase 1: 드라이버 공통 베이스 — ✅ 단위 GREEN (2026-06-19)
**Goal**: DriverError 격리·캐시(stale 허용)·rate-limit·raw/normalized·idempotency·timeout·trace hook 공통화.
#### RED
- [x] `test/unit/drivers/test_base_resilience.py`: timeout/5xx → DriverError, graph 비중단, stale 캐시 반환, 재시도 백오프
- [x] `test/unit/drivers/test_driver_observability.py`: `per_tool_timeout`, retry/degraded-mode, raw/normalized ref, `trace_id/span_id` 기록
#### GREEN
- [x] `src/infrastructure/drivers/base.py`: `BaseDriver`(transport seam, 캐시, 재시도 백오프, raw/normalized, timeout, trace hook) + `HttpxTransport`(httpx.MockTransport로 검증) + domain `DriverError`·DTO·`driver_policy`
#### REFACTOR
- [x] transport seam 주입(테스트/실제 교체), 정책 인자(타임아웃·재시도·sleeper) 외부화. *(TTL/fallback ladder/tenant allowlist 정책 config는 후속)*
#### Quality Gate
- [x] `pytest test/unit/drivers/test_base_resilience.py test/unit/drivers/test_driver_observability.py` 통과 · ruff/mypy 0
- [x] **PLAN_31 반영 — egress allowlist 강제** `[PLAN_31 T6-F5]`: `assert_egress_allowed`가 `PolicySnapshot.provider_allowlist` 외 목적지를 DENY→`DriverError`. `test/security/test_egress_allowlist.py` 검증(MON-03 allowlist 예시 포함). HTTP_PROXY 비의존 — 정책 레이어 코드로 강제. *(ToolPolicyGateway 통합 배선은 capability use-case 시점)*
- [x] **PLAN_31 반영 — credential_ref 불변식** `[PLAN_31 T6-F2]`: `BaseDriver`가 `assert_no_raw_secret`로 인자 내 raw secret을 거부(`cred://` 핸들만). `test/security/test_credential_ref.py` 검증(DCM-007 정합).

### Phase 2: 모바일웹 업로드 + Vision (EXE-01 의존) — ✅ GREEN (2026-06-19, seam 검증)
#### RED
- [x] `test/integration/test_upload_driver.py`: 매직링크 토큰 검증 → Storage 저장(tenant prefix), signed URL, `sha256`·서버 `captured_at`, append-only
- [x] `test/integration/test_vision_eval.py`: 사진+체크리스트 → 판정 + confidence, 흐림/누락/낮은 confidence → invalid
- [x] `test/integration/test_vision_gateway.py`: Vision 판정이 `ModelGatewayPort` 경유 + `model_name·prompt_version·token_cost·trace_id` 저장
#### GREEN
- [x] `src/infrastructure/drivers/web_upload.py`: `UploadDriver` + `StoragePort`(seam) — 매직링크 검증·tenant prefix·sha256 content-address·서버 captured_at·append-only
- [x] `src/infrastructure/drivers/vision.py`: `VisionDriver`(`ModelGatewayPort` 경유, provider 직접 호출 0, invalid 강등) (PLAN_70 Phase 3에서 제거, 필요하면 git 이력에서 복원)
#### Quality Gate
- [x] 업로드 무결성(해시·서버시각·tenant 격리·append-only) 테스트 통과 — 진단 §D-3 *(실 Supabase Storage 어댑터는 composition root 주입)*
- [x] Vision provider 직접 호출 0건(gateway 경유 강제), BLOCK/저confidence → invalid 강등 확인

### Phase 3: 기업마당 지원사업 API (MON-03 의존) — ✅ 매퍼 GREEN (2026-06-19)
#### RED
- [x] `test/unit/drivers/test_bizinfo_mapper.py`: `bizinfoApi.do` 응답(분야·사업명·신청시작/종료·소관/수행/접수기관·등록일·상세URL) → `GrantCatalog` 정규화
- [x] `test/integration/test_bizinfo_fetch.py`: crtfcKey(credential_ref) 호출, JSON, 페이지네이션, 일 한도 (httpx.MockTransport)
#### GREEN
- [x] `src/infrastructure/drivers/bizinfo.py`: `map_bizinfo_item`(정규화) + `BizinfoDriver`(BaseDriver+HttpxTransport 조립, fetch_page/fetch_all, daily quota). *(K-Startup 15125364 2차 소스는 후속)*
#### Quality Gate
- [ ] 매퍼 단위·스모크 통과, 운영계정 한도(10만/일) 내 배치 설계 확인

### Phase 4: 소진공 상권 + 기상청 + 법제처 — ✅ 매퍼 GREEN (2026-06-19, 법제처 어댑터 연기)
#### RED
- [x] `test/unit/drivers/test_region_mapper.py`: 소진공 15012005 → `RegionData`(업종 대/중/소·좌표) (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- [x] `test/unit/drivers/test_weather_mapper.py`: 기상청 15084084 → `WeatherData` (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- [x] `test/integration/test_law_ref.py`: 법제처 `lawService.do`(OC=credential_ref) 조문 → `LawText` → OKF RuleReference 적재(계산 미사용) (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
#### GREEN
- [x] `src/infrastructure/drivers/region.py`·`weather.py`(매퍼) + `law_ref.py`(`LawRefDriver`: 조문 → LawText → OKF RuleReference, 모델/계산 의존 0) (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
#### Quality Gate
- [ ] 매퍼·통합 통과, 법제처 결과가 OKF 근거로만 적재(계산 경로 차단 확인) — 리서치 §10.3

### Phase 5: notify_send (인앱) + Phase 2 stub — ✅ GREEN (2026-06-19)
#### RED
- [x] `test/unit/drivers/test_notify.py`: 모바일웹/대시보드 인앱 알림 전달, 실패 시 fallback queue, opt-out 존중
#### GREEN
- [x] `src/infrastructure/drivers/notify.py`: `InAppNotifyDriver`(`NotifyPort`, channel=web/app/magiclink)
- [x] `kakao_alimtalk_send`·`pos_fetch` = Phase 2 stub(NotImplementedError, 계약 경계 + 주석)
#### Quality Gate
- [x] notify 단위 통과, Phase 2 stub가 NotImplementedError로 포트 경계 유지

#### PLAN_37 피드백 반영 — 카카오 부분 개방 (2026-06-25)
> 출처: [PLAN_37](./PLAN_37_phase1_feedback_amendments.md) §3·결정(§2-5 B안). 카카오를 Phase 2 전면 → **파일럿에서 일부 개방**.
- 개방 범위(확정): **근무 알림 · 출퇴근 알림 · 업무 지시 알림**만 카카오. 나머지(판정·문의 등)는 인앱.
- `NotifyPort.send(channel=...)` 채널 선택을 **알림 종류별 정책**으로: 위 3종 → `kakao`(R3, HITL/정책 게이트), 그 외 → `app/web`(R2).
- ⚠️ 외부 게이트: 카카오 비즈니스 채널 + 알림톡 템플릿 심사 + 비용. **템플릿 확정 전 인앱 fallback**으로 동작(코드는 채널 선택 정책만 준비). [ ] 미구현 — 파일럿 착수 시 GREEN.

---

## 5. Risk Assessment
| Risk | P | I | Mitigation |
|---|---|---|---|
| 공공 API 스키마/정책 변경(HTTPS 전환 등) | 중 | 중 | raw 저장 + 매퍼 격리 + 스모크 |
| data.go.kr 한도 초과 | 중 | 중 | 운영계정 전환, 캐시, 배치 |
| Vision 판정 오류 | 중 | 중 | confidence 임계, invalid 재요청, 사람 검토(L3) |
| POS/카카오 미확정 | 중 | 저 | 포트 stub, Phase 2 |

## 6. Rollback Strategy
| Phase | 실패 시 |
|---|---|
| 3 기업마당 | 캐시·수동 공고 입력 fallback |
| 2 Vision | 사람 수동 판정으로 강등(L1) |
| 5 notify | 대시보드 표시만(푸시 없이) |

## 7. Progress Tracking
- Phase 1 베이스: **✅ GREEN** (BaseDriver 회복탄력성·관측·HttpxTransport + egress/credential 보안 게이트) · Phase 2 업로드/Vision: **✅ GREEN** (UploadDriver+StoragePort, VisionDriver via ModelGatewayPort. `VisionDriver` 는 PLAN_70 Phase 3에서 제거, 필요하면 git 이력에서 복원) · Phase 3 기업마당: **✅ GREEN** (매퍼 + BizinfoDriver fetch/pagination/quota) · Phase 4 소진공/기상청/법제처: **✅ GREEN** (region/weather 매퍼 + LawRefDriver→OKF RuleReference) · Phase 5 notify: **✅ GREEN** (인앱 + Phase 2 stub) · **Overall: ✅ 전 Phase 어댑터 GREEN** (26 드라이버 테스트, 161 passed). 잔여=실 어댑터 배선(Supabase Storage·라이브 data.go.kr/법제처 키·K-Startup 2차 소스)은 composition root + 운영계정 작업.

## 8. Notes & Learnings
- 드라이버는 포트 뒤에만 노출 → capability 무영향 교체 가능.
- 법제처는 "근거", 계산 아님(PLAN_05/룰엔진과 경계).
- POS 수수료·기업마당 약관은 리서치 잔여 → 확정 시 본 문서 갱신.
- **PLAN_31 반영 (2026-06-19)**:
  - `[T6-F5]` egress allowlist: `ToolPolicyGateway`가 driver HTTP 호출 이전에 `PolicySnapshot.provider_allowlist`를 검사해 DENY → `DriverError`. 환경변수(HTTP_PROXY)에 의존하지 않고 정책 레이어에서 코드로 강제. capability별 시드값(MON-03=`["bizinfo.go.kr","k-startup.or.kr"]` 등)을 `PolicySnapshot` 초기값으로 정의.
  - `[T6-F2]` credential_ref: `BaseDriver`는 `credential_ref` 핸들만 수신하고 내부 resolver가 resolve — `ToolCallEnvelope.arguments`에 raw secret 유입 시 즉시 거부. DCM-007 'credential refs, never raw secrets' 계약과 정합.
  - `[T6-F3]` Sandbox-as-Tool(Pattern 2) 채택 명문화: 별도 sandbox 인프라 불필요, ToolPolicyGateway seam이 경계를 담당.
- **[2026-06-19] 단위 계층 구현 완료(PLAN_02 마무리 1차).** 16 신규 테스트 GREEN(151 passed), ruff/mypy(47 files) 0·도메인 외부 import 0·application→infra import 0.
  - 구현: domain `DriverError`+`value_objects/driver_data.py`(DTO 7종)+`services/driver_policy.py`(egress/credential), infra `drivers/{base.py(BaseDriver+HttpxTransport),bizinfo.py,region.py,weather.py,notify.py}`.
  - **결정 — transport seam**: `BaseDriver`는 `transport: Callable` 주입(테스트는 fake로 timeout/5xx 주입, 프로덕션은 `HttpxTransport`). httpx는 `HttpxTransport`에만 의존 → 회복탄력성 로직은 프레임워크 독립. httpx 경로는 `httpx.MockTransport`로 네트워크 없이 검증(실코드 테스트, 미사용 코드 아님).
  - **결정 — 매퍼 우선**: 외부 응답→DTO 정규화(raw/normalized 분리)는 순수 함수로 단위 GREEN. live fetch(crtfcKey 호출·페이지네이션·일배치)는 `BaseDriver`+`HttpxTransport`로 조립하는 통합 단계로 연기.
  - **연기(비-blocking)**: Phase 2(모바일웹 업로드 Supabase Storage + Vision/ModelGateway — EXE-01 의존), live API fetch(bizinfo/law_ref), `law_ref.py` 어댑터+OKF 적재 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원), 카카오/POS(Phase 2 stub). 통합 테스트 `test/integration/test_{bizinfo_fetch,law_ref,upload_driver,vision_eval,vision_gateway,manual_notify}.py`는 awaiting_impl 유지.
- **[2026-06-19] 통합 어댑터 구현 완료(PLAN_02 마무리 2차).** 10 신규 테스트 GREEN(151→161), ruff/mypy(50 files) 0·도메인 외부 import 0·application→infra 0·httpx는 `base.py`에만 격리.
  - 구현: `BizinfoDriver`(fetch_page/fetch_all·페이지네이션·일 한도), `LawRefDriver`(→LawText→OKF RuleReference, 계산 미사용) (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원), `UploadDriver`+`StoragePort`+`StoredFile`(매직링크·tenant prefix·sha256·서버 captured_at·append-only), `VisionDriver`+`VisionJudgment`(ModelGatewayPort 경유, invalid 강등).
  - **결정 — seam 검증**: 모든 통합 어댑터를 외부 의존(HTTP/Storage/Model)을 seam으로 주입해 결정론적으로 검증(httpx.MockTransport·fake Storage·StaticModelGateway/blocking fake). 라이브 키·Supabase·K-Startup 2차 소스 배선은 composition root + 운영계정 작업으로 분리(코드는 준비 완료).
  - **결정 — 법제처는 근거 전용**: `LawRefDriver`는 ModelGateway/계산 의존이 전혀 없고 OKF RuleReference로만 적재 — 룰엔진(PLAN_05) 계산 경로와 코드 수준에서 분리. (이 어댑터는 PLAN_70 Phase 2에서 제거했다. 운영 법령 수집은 `composition/parts.py` 의 `build_law_driver` 가 조립하는 `drivers/law.py` 의 `LawDriver` 가 맡는다. 필요하면 git 이력에서 복원)
  - **manual_notify(PLAN_03)·grant_ingest(PLAN_04)** 등 capability 통합은 본 PLAN 범위 밖(드라이버 포트는 준비됨).

---
*내 가게 매니저 · PLAN_02 드라이버 · 2026-06-14*
