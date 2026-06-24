# 구현 계획 — PLAN_07 Phase 2 (Operator OS)

**My Shop Manager · Phase 2 프로그램 계획 (멀티테넌트·카카오·POS·L3·확장)**

**Status**: Planned (Phase 1 완료 후 착수) · **Started**: 2026-06-14 · **Last Updated**: 2026-06-14
**상위**: [PLAN_00_index.md](./PLAN_00_index.md) · **종속**: PLAN_01~06 (Phase 1 전체)
**SPEC**: §19 Phase 2 · 기획 §14.2 · 진단/리서치 전반

> **성격**: 본 문서는 **프로그램 레벨 계획**이다. Phase 2는 범위가 넓어 워크스트림(WS)으로 나누고, 각 capability 상세는 착수 시 자식 문서(PLAN_08+)로 스폰한다. 각 WS는 Phase 1과 동일한 TDD·품질게이트·Clean Arch 규약을 상속한다.

---

## 0. 개요

### 0.1 전환 트리거 (사전 정의 — 진단/기획 §14.2)
- **청솔로 40개점 유료 전환 시점** = Phase 2 착수 신호.
- Phase 1에서 PMF·case study·"없으면 불편" 고객 확보 후. 멀티테넌시 비용을 여기서 치른다.
- **테스트베드(회의 2026-06-17 §7)**: **서리단 3호점 오픈 + 청솔로 커피**. B2B 고객 2개로 Phase 1 검증 → 청솔로 40개점 전환이 Phase 2 신호.

### 0.2 Success Criteria (Operator OS 성숙)
- [ ] 멀티테넌트 본격 운영(다테넌트 온보딩), cross-tenant 0 유지(전 표면)
- [ ] 카카오 채널 도입(챗봇 Skill + 알림톡/친구톡 심사 + 사진저장 ToS 확정)
- [ ] POS 연동(토스플레이스, 가맹점 권한동의) → 예측·발주 데이터 품질 활성화
- [ ] LangSmith 자동 eval → 검증된 capability L3 승급(통계 하한·테넌트별)
- [ ] 잔여 capability(GRO·INT·EXE-02/03·PEO-02·PEO-03·MON-01) 출시
- [ ] C5(격리방식)·C4(비용)·C6(PII) 최종 확정 반영
- [ ] Automations(스케줄/이벤트/goal 트리거) + 트리아지 인박스 런타임 — 자동제출금지(R3/R4), 인박스 테넌트 격리 (PLAN_33 P3 위임)

---

## 1. Architecture Decisions (Phase 1 대비 변경점)
| 영역 | Phase 1 | Phase 2 |
|---|---|---|
| 테넌시 격리(C5) | backend-mediated `TenantScope` + transaction-local GUC, direct path 비활성 | **JWT direct path 강화** + canonical tenant helper 병행 (backend GUC path 유지) |
| 채널 | 웹+모바일웹 | **+ 카카오 챗봇/알림톡**(notify_send에 kakao 어댑터 추가) |
| POS | USER-INPUT | **토스플레이스 PARTNER-API**(웹훅) + adapter |
| 자율성 | L1~L2 수동 | **L3 자동 승급**(eval→propose→approve) |
| Presentation | 최소 | **앱+웹 대시보드 본격화** |

핵심: Phase 1의 포트·계약 덕분에 격리방식·채널·POS는 **어댑터 교체/추가**로 흡수(ADR 효과 검증).

---

## 2. Dependencies
- **PLAN_01~06 전부 완료 + 출시 게이트(PLAN_06 Phase 6) 통과**
- 카카오 비즈채널·알림톡 템플릿 심사 승인, 사진저장 ToS 법무 확인
- 토스플레이스 파트너 등록·수수료 합의(리서치 §10.2 잔여 해소)
- C4(비용)·C5(격리)·C6(PII) 결정 완료

---

## 3. 워크스트림 (WS)

### WS-1: 멀티테넌트 본격화 & RBAC (C5 확정)
**Goal**: JWT 기반 격리 확정, 다테넌트 온보딩, 전 표면 격리 강화.
- C5 확장: backend worker/API path는 transaction-local GUC를 유지하고, 사용자 direct path가 필요한 표면에 Supabase Auth JWT `tenant_id` 클레임 + canonical tenant helper를 추가한다.
- 테넌트 온보딩 플로우(생성·플랜·관리자 초대), 매장 이동·브랜드 통합 운영 이벤트 처리.
- RLS 밖 격리 강화: 체크포인터·OKF repo(테넌트별)·검색 인덱스·store 모두(진단 §D-4).
- service-role break-glass + audit, RBAC 매트릭스 본격(Platform/Tenant/Store/Staff/Agent).
- **Acceptance**: 다테넌트 cross-tenant 침투 0(전 표면), GUC backend path와 JWT direct path가 동일한 tenant semantics를 갖고 capability 무영향.
- **Spawns**: (필요 시) PLAN_08_multitenant_ops.

### WS-2: 카카오 채널 도입
**Goal**: 보류했던 카카오를 정식 도입.
- 챗봇 Skill(request-response): 직원 사진·조회 카카오 경로(모바일웹과 병행).
- **알림톡/친구톡 템플릿 심사** → proactive 직원 push(마감 알림)·단골 캠페인(GRO-03) 활성화.
- 사진 media 외부저장 ToS·개인정보 고지 확정 → kakao_photo_fetch.
- `notify_send`에 kakao 어댑터 추가(채널 추상화 검증).
- **Acceptance**: 알림톡 심사 통과·발송 성공률·실패 fallback, 채널 종속 회피(데이터 자체 서버).
- **Spawns**: PLAN_09_kakao_channel.

### WS-3: POS 연동
**Goal**: 토스플레이스 우선 매출 신호 수급.
- 토스플레이스 OpenAPI(앱 등록 → Access Key/Secret → 가맹점 권한동의·앱설치 → 웹훅).
- vendor adapter(`raw_payload`+`normalized_payload`+`source`+`idempotency_key`), 품질 score.
- POS 데이터 → INT-02 예측·EXE-02 발주·PEO-01 피크·MON-02 판매량 활성화(품질 게이트).
- **Acceptance**: 가맹점 권한동의 흐름, 매출 수급 정확도, 품질 score ≥ 임계 시 예측 on.
- **Spawns**: PLAN_10_pos_integration.

### WS-4: LangSmith 자동 eval & L3 승급
**Goal**: 개선 루프 자동화, 검증분 L3.
- capability별 eval dataset(도메인별), 자동 계측(채택률·승인률·롤백·무수정률).
- `propose_autonomy_upgrade` 자동 생성 → admin 승인 → `autonomy_set`(MutabilityTier T0 L4 거부).
- 통계 하한(Wilson)·테넌트별·게이밍 방지(진단 §E-5).
- **Acceptance**: eval→승급 루프 동작, L3 capability(매뉴얼 push·단골 메시지 등) 검증 승급.
- **Spawns**: PLAN_11_eval_promotion (PLAN_06 Phase 4 확장).

### WS-5: 잔여 capability 확장
**Goal**: MVP 외 capability 출시. 각 capability = 자식 문서(수직 슬라이스, TDD).
| capability | SPEC | 핵심 소스 | Spawns |
|---|---|---|---|
| GRO-01 리뷰 | §10.2 | 구글 GBP API(공식 자동), 네이버/카카오/배민=초안만 | PLAN_12 |
| GRO-02 SNS | §10.3 | Instagram Graph API(앱심사) | PLAN_13 |
| GRO-03 단골 | §10.4 | 친구톡(WS-2 후), 고객동의 | PLAN_14 |
| INT-01 모니터링 | §11.2 | 내부집계+기상청 | PLAN_15 |
| INT-02 예측 | §11.3 | POS(WS-3 후) | PLAN_16 |
| INT-03 상권 | §11.4 | 소진공+MOLIT+OKF | PLAN_17 |
| EXE-02 발주 | §12.3 | 재고입력+POS, L4(정형) | PLAN_18 |
| EXE-03 로드맵 | §12.4 | OKF+상권 | PLAN_19 |
| MON-01 세무 | §9.2 | 룰 2-레이어/SaaS 연동(C1) | PLAN_20 |
| PEO-02 노무계산 | §8.3 | 룰엔진 2-레이어(요율테이블) | PLAN_21 |
| PEO-03 직원앱 본격 | §8.4 | 자체 | PLAN_22 |
- **Acceptance**: 각 capability 운영 루프 닫힘 + 출시 게이트(PLAN_06) 통과.

### WS-6: 앱 + 웹 대시보드 본격화
**Goal**: Presentation 레이어 — 본사 웹 전체 조망, 점주 앱.
- 지점 모니터링 대시보드(히트맵·비교·클레임), 승인 UI(HITL), 점주 모바일앱(RN).
- **Acceptance**: 본사 전 지점 조망·승인 흐름, 모바일 우선.
- **Spawns**: PLAN_23_presentation.

### WS-7: Automations 트리거 & 트리아지 인박스 (PLAN_33 P3 위임)
**Goal**: 스케줄/이벤트/goal 트리거로 capability run을 자동 발동하고, 결과를 트리아지 인박스로 라우팅(자동 제출 금지).
- **계약·배치규칙은 이미 GREEN(PLAN_33)**: `ports.py`(`TriggerKind`·`TriggerSpec`·`Automation`·`AutomationInbox`), `src/domain/services/automation.py`(`validate_automation`·`decide_triage_route` fail-closed). 본 WS는 그 **런타임**을 구현 — 스케줄러 cron 실행·이벤트 버스·`AutomationInbox` 영속(StateRepository backing)·인박스 UI.
- LangSmith Run Rule(REST/Terraform — PLAN_29)과 연계해 online eval 부착 트리거(sampling_rate·filter·annotation queue). MVP=schedule/event, **goal 트리거는 fail-closed**(PLAN_33 Q7).
- **RED → GREEN 책임**: `test/security/test_triage_routing.py`(자동제출금지·테넌트 격리, 현재 awaiting_impl).
- **Acceptance**: R3/R4 자동 commit 0(트리아지 await_approval), cron identity=`platform_service_account`, 인박스 cross-tenant 0.
- **Spawns**: (필요 시) 자식 문서.

---

## 4. 빌드 순서 (Phase 2 내부)
```
WS-1 멀티테넌트/RBAC(C5)  ── 선행(다테넌트 안전)
WS-2 카카오 ∥ WS-3 POS    ── 채널·신호원 (서로 독립)
        │            │
        ▼            ▼
WS-5 capability 확장 (POS→INT/EXE, 카카오→GRO-03)
WS-4 eval/L3 (capability 데이터 누적 후 상시)
WS-7 Automations/트리아지 인박스 (PLAN_33 P3 런타임; eval/online 부착은 WS-4 연계) ── 병행
WS-6 대시보드 (전 WS 표면 통합; 트리아지 인박스 UI 포함) ── 병행
```

## 5. Risk Assessment
| Risk | P | I | Mitigation |
|---|---|---|---|
| 멀티테넌트 전환 비용 폭증 | 중 | 높음 | Phase 1 day-1 설계로 완화, WS-1 우선 |
| 알림톡 심사 지연 | 중 | 중 | 모바일웹 알림 유지, 심사 병행 |
| POS 파트너 협상 난항 | 중 | 중 | USER-INPUT fallback 유지, 다vendor |
| L3 자동 승급 오작동 | 중 | 높음 | 통계 하한·롤백·kill switch·테넌트별 |
| 카카오 종속 | 중 | 중 | 데이터 자체 서버·독립앱 병행 |

## 6. Rollback Strategy
- WS-1: JWT direct path 실패 시 direct access를 닫고 Phase 1 `TenantScope` GUC backend path로 복귀(포트 덕분).
- WS-2: 카카오 장애 시 모바일웹 채널로 degrade.
- WS-3: POS 장애 시 USER-INPUT, 예측/발주 자동 비활성.
- WS-4: 승급 강등(L3→L2).

## 7. Progress Tracking
- WS-1:0% WS-2:0% WS-3:0% WS-4:0% WS-5(11 caps):0% WS-6:0% WS-7:0%(계약·배치규칙 GREEN/런타임 0) · **Overall 0% (Phase 1 완료 후 착수)**

## 8. Notes & Learnings
- Phase 1 "계약 우선"이 Phase 2의 격리/채널/POS를 어댑터 교체로 흡수하는지 = ADR 검증 포인트.
- WS-5의 각 capability는 착수 시 PLAN_08~23으로 스폰(본 문서는 인덱스 역할).
- Phase 3(Autopilot OS·L4·데이터 자산화)는 별도 PLAN_30+ later.
- **마케팅 GTM 쐐기 후보(회의 2026-06-17 §5.2)**: B2B 2개(서리단·청솔로) 대상 **리뷰 자동화 + SNS 초안(L2)** 최소기능. **결정: Phase 2 유지**(GRO-01=WS-5/PLAN_12, GRO-02=PLAN_13) — Phase 1 MVP는 확정 4개에 집중(회의 §7). 상권·유동인구 분석(INT-03/GRO 고도화)도 Phase 2 이후. 마케팅 재정의 액션아이템(담당: 마케팅, 기한 익일) 도착 시 본 노트·PLAN_24 갱신. 추적: [PLAN_24](./PLAN_24_meeting_20260617.md) §1·§3.

---
*내 가게 매니저 · PLAN_07 Phase 2 · 2026-06-14*
