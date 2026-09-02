# Implementation Plan: 화면 정보밀도 · 분석 깊이 보강

**Status**: **Phase 1~8 Complete** (2026-08-25) · D1~D5 확정 · 잔여 1건 = 5.5(`preview_ref` 해소 백엔드 엔드포인트 대기 — 프론트 쪽은 준비돼 있다)
**Started**: 2026-08-25
**Last Updated**: 2026-08-25
**선행**: `PLAN_55` (셸·표·프리미티브 재설계) — Phase 6 까지 완료
**대상 브랜치**: `demo/cheongsolro9`

**CRITICAL INSTRUCTIONS**: 각 Phase 종료 시 ① 체크박스 갱신 ② 품질게이트 명령 실행
③ 전 항목 통과 확인 ④ Last Updated 갱신 ⑤ Notes 에 배운 것 기록 ⑥ 그 다음에만 진행.
게이트를 건너뛰거나 실패한 채로 진행하지 않는다.

---

## 0. 왜 하는가 — 사용자 피드백 7건과 실측

### 0.1 원문 (2026-08-25, 시연 캡처 8장을 보고)

| # | 피드백 | 대상 |
|---|---|---|
| P1 | *"정책 화면에서 표현되는 정책이 더 상세해야 할 것 같거든? 이 부분 우리가 시연에서 보여지는 영역이니까"* | `/settings/policy` |
| P2 | *"마진 등 기타 직원 등이 확인을 해야 하는 화면이 너무 Monotone 한데?"* | 전 화면(시각) |
| P3 | *"마진 분석은 원가나 추가적인 정보가 있어야 하는 거 아니야? 원가도 쪼갤 수 있잖아. 공헌이익 같은 거… 이런 게 나와야지 진짜 분석"* | `/store/margin` |
| P4 | *"알림함도 마찬가지야 화면에 정보가 너무 없어"* | `/notifications` |
| P5 | *"운영 허브도 시연 때 추가로 확인할 수 있는 정보를 넣어줘. 근무표는 MyPAISO처럼 캘린더를 넣는다든가"* | `/ops`, `/ops/schedule` |
| P6 | *"승인 검토함도 마찬가지야… 사용자가 정리된 정보를 보고 해석해서 의사결정을 해야 하는데 그 정보가 전혀 없어"* | `/notifications/approvals` |
| P7 | *"단순 금액이나 마진이 얼마 이렇게 찍혀 있는 것보다 다른 형태면 좋을 것 같은데 어떻게 표현하는 게 좋을까?"* | 표현 원칙(질문) |

### 0.2 🔴 실측 — 화면이 얇은 첫 번째 이유는 자료 부족이 아니다

**백엔드가 이미 보내고 있는데 화면이 그리지 않는 필드**를 계약(DTO)과 렌더 코드를
대조해 셌다. 단위는 *필드 수 / 계약이 싣는 총 필드 수*.

| 화면 | 그리는 것 | 계약이 싣는 것 | 버려지는 것 |
|---|---|---|---|
| `/notifications` 알림함 | **3** (`title`·`store.name`·`feature_id`) | `ManagerBriefingItem` **26** | `one_line_impact` · `agent_work_summary` · `confidence`(+`confidence_basis`) · `evidence_count` · `next_user_action` 전체 · `freshness` · `severity` · `execution_status` · `retry_state` · `updated_at` … **23** |
| `/store/margin` 줄 | **4** (`name`·`direct_cost_margin_krw`·`_rate`·`zone`) | `MarginLineDTO` **13** | `units_sold` · `sell_price_krw` · `direct_ingredient_cost_per_unit_krw` · `sales_krw` · `direct_ingredient_cost_krw` · `cost_basis_kind` · `cost_input_ref` · `sales_input_refs` **8** |
| `/settings/policy` | **10**, 그나마 **기능 1개분** | `DelegationPolicyVersion` 15 + `Effective…` 10, `effective` 는 **기능 10종 튜플** | `thresholds` · `a1_bundle_limits` · `digest_schedule` · `escalation_chain` · `retention_days` · `expires_at` · `scope_kind` **7**(파싱은 하고 렌더만 안 함) + **기능 9종 전체** |
| `/notifications/approvals` | **7** | 목록 질의 **15컬럼** | `created_at`(=대기 시간) · `required_role` · `requester_actor_id` · `source` · `preview_ref` · `status` · `target_id` **7** |
| `/ops` 운영 허브 | 영역당 **제목+매장+주의도** | 세 영역 각각 실 read model 보유(`loadChecklistStatus`·`loadScheduleBoard`·근태 정정) | 이행률 · 법정제약 위반 수 · 정정 대기 수 — **한 건도 안 부름** |

> 🔒 **이것은 이 레포에서 다섯 번째 같은 결함이다.** `[[parser-discards-what-backend-sends]]`
> 가 근무표에서(`assignments.length` 로 접음), `[[readers-without-a-writer]]` 의 거울상이
> 마진 파서에서(6필드 유실, PLAN_54 C2), `[[self-reported-progress-slips-one-step]]` 가
> 진척 판정에서 같은 모양으로 나왔다. **화면이 얇으면 백엔드를 의심하기 전에 DTO 를 연다.**

⚠️ **한 화면군이 같은 값을 다르게 다룬다.** `/today` 브리핑 표는 `evidence_count` 를
*근거 2건*, `updated_at` 을 *갱신 시각*으로 그리는데 `/notifications` 는 같은 항목에서
둘 다 버린다. 같은 사건이 화면마다 다른 두께로 보인다.

### 0.3 자료가 **정말** 없는 것 — 새 입력이 필요한 항목

| 요구 | 현 상태 | 필요한 것 |
|---|---|---|
| **공헌이익** (P3) | 변동비가 `_EXCLUDED_COSTS` **하드코딩 상수 5종**(`labor`·`rent`·`payment_fees`·`delivery_fees`·`tax`…). 값이 아니라 *이름표*만 있다 | 매장별 변동비율 입력(결제·배달·포장) |
| **원가 분해** (P3) | `menu_costs.unit_cost_krw` **단일 스칼라**. 재료/부자재/포장 구분 없음 | 원가 항목 분해 스키마 또는 비율 |
| **손익분기(BEP)** | 고정비 저장소 없음 | 매장 월 고정비 입력 |
| **예상 인건비** (P5, MyPAISO 이미지) | `staff` 표에 **시급 컬럼 없음**(`PayrollInput.hourly_wage` 는 요청 인자) | 직원 시급 저장 |
| **공석** (P5) | 필요 인원(coverage requirement) 개념 없음 | 근무 요구 정의 |
| 직원 **이름** (P5) | `staff.name` **실재**하나 근무표 DTO 가 조인하지 않아 화면에 `staff_id` 노출 | 백엔드 조인 1건 |

🔴 **`forbidden_claims` 가 `operating_profit` 을 명시적으로 금지한다**
(`finance.py:791`). 공헌이익까지는 이 금지에 걸리지 않지만, **손익분기는 영업이익 0
지점에 대한 주장**이므로 그대로 만들면 백엔드가 스스로 금지한 것을 화면이 말하게 된다.
→ **§0.5 결정 D3** 로 올린다. 코딩 에이전트가 임의로 넘지 않는다.

### 0.4 P7 에 대한 답 — 표현 원칙 4가지 (이 계획의 설계 규범)

> *"단순 금액이 찍혀 있는 것보다 다른 형태"* 의 정답은 차트를 더하는 것이 아니라
> **숫자를 결정 가능한 형태로 바꾸는 것**이다. 아래 넷이 이 계획 전체의 채점 기준이다.

**① 절대값 → 비교값.** 숫자 하나는 해석 불가다. 항상 *무엇 대비*를 붙인다.
```
지금  1,030,633원 (63.1%)
바꿈  63.1%  ·  표준 67.3% 대비 −4.2%p  ·  격차를 메우면 하루 +68,700원
```
표준은 이미 온다(`peer_baseline.delta_pp`) — 곱셈 한 번이면 금액이 된다.

**② 합계 → 구성.** 어디로 새는지는 분해해야 보인다. 100% 구성 막대 한 줄이 표
일곱 줄보다 빠르다. `매출 → −재료비 → =직접마진`(현재 가능) → `−변동비 → =공헌이익`(D1 이후).

**③ 목록 → 순위·구역.** 메뉴 7개를 나열하면 눈으로 훑어야 한다.
- **파레토**: 상위 몇 개가 마진의 80% 를 만드는가
- **사분면**(판매량 × 마진율): 스타 / 캐시카우 / 문제아 / 철수후보
- **구역 색**: `zone`(loss·thin·healthy)은 **이미 온다** — 지금은 글자로만 쓴다

**④ 상태 → 행동과 결과.** *"확인 필요"* 는 상태이고 결정이 아니다.
*"안 하면 무엇이 일어나는가"* 를 붙인다 — `next_user_action.inaction_behavior` 와
`expires_at` 이 그 값이며 **이미 계약에 있다.**

**시각 어휘 (이 제품에 맞는 7종)** — 외부 차트 라이브러리를 넣지 않는다.
CSS/인라인 SVG 로 만든다(`.margin-trend-bar` 가 이미 그 방식이다).

| 어휘 | 쓰는 곳 | 자료 |
|---|---|---|
| 구성 막대(stacked) | 마진 매출 분해, 메뉴별 원가비중 | ✅ 지금 옴 |
| 격차 막대(diverging, 0 중심) | 표준 대비 %p, 전주 대비 | ✅ 지금 옴 |
| 스파크라인 + 기준선 | 7일 추이에 표준선 | ✅ `MarginTrendPanel` 확장 |
| 사분면 산점 | 메뉴 판단 | ✅ `units_sold` × `_rate` |
| 히트맵 셀 | 근무표 요일×직원 | ✅ 배정/역할/위반 |
| 파레토 누적선 | 마진 기여 상위 | ✅ 지금 옴 |
| **도넛** | **메뉴 1잔의 원가 구성**(아래 §0.4.1) | ✅ `sell_price`·`unit_cost` |

#### 0.4.1 🔴 파이/도넛은 **한 자리에서만** 옳다 (사용자 질문 2026-08-25)

> *"메뉴별 마진은 클릭했을 때 파이그래프로 보여주는 건 어떠니?"*

**클릭 → 상세**라는 상호작용은 맞다. 정본 웹 26화면 중 8화면이 master-detail 이고
우리에겐 `DetailPane` 이 이미 있다(PLAN_55 C10). **그 자리에 무엇을 그리느냐**만 가른다.

| 질문 | 파이/도넛 | 왜 |
|---|---|---|
| **"이 메뉴 한 잔에서 원가가 얼마나 먹나"** | ✅ **맞다** | 전체(판매가)가 자명하게 100% 이고 조각이 **배타적**이다 — 파이의 전제가 성립하는 드문 경우다. 가운데 구멍에 마진율을 크게 적으면 숫자와 그림이 한 덩어리가 된다 |
| **"어느 메뉴가 마진을 많이 만드나"**(메뉴 7개 비교) | 🔴 **아니다** | 각도는 **근접값 비교에 약하다**. 지금 시드에서 카페라떼 62.5% 와 바닐라라떼 61.8% 는 각도 차이가 **2.5°** 다 — 사람 눈으로 구별 불가. 게다가 파이는 **순위와 누적**("상위 3개가 마진의 70%")을 못 읽는다. 그건 정렬 막대 + 파레토의 일이다 |

⚠️ **지금은 조각이 2개다** (재료비 · 마진). 2조각 파이는 막대 하나보다 나은 게 없다 —
**D1(변동비 입력)이 들어와 조각이 4개**(재료비 · 결제·배달 수수료 · 포장 · 마진)가 될 때
비로소 제 값을 한다. 그래서 **Phase 2 에서 자리를 만들고 2조각으로 시작**하되,
"진짜 분석" 이라는 이름값은 Phase 3 이후에 나온다.

🔒 **도넛만 두지 않는다.** 그림에서 값을 읽을 수 없으면(스크린리더·인쇄·색약) 그 화면은
숫자를 잃는다. 도넛 옆에 같은 값의 **정의 목록**을 항상 함께 둔다 —
`conic-gradient` 는 표현이고 정본은 텍스트다.

**P2(monotone)에 대한 답**은 색을 더하는 것이 아니라 **위계를 만드는 것**이다.
지금 모든 화면이 *같은 흰 카드 · 같은 글자 크기 · 같은 밀도*다. 처방 4가지:
1. **밀도 리듬** — 요약(큰 숫자 3개) → 시각(막대 한 줄) → 표(정밀) → 근거(작은 글자)
2. **의미색을 배지 밖으로** — `zone`·`severity` 를 표 행의 좌측 색띠로 (토큰 재사용, 새 색 금지)
3. **폭 리듬** — 전폭 표 vs 2열 카드를 번갈아
4. **한 화면에 앵커 하나** — 가장 큰 숫자는 화면당 하나(지금은 셋이 같은 크기로 경쟁)

🔒 **새 색을 만들지 않는다.** `--st-*` 6쌍 + 브랜드 2종이 정본이고
`web/lib/brand-tokens.test.ts` 가 강제한다. `--brand` 위에 흰 글자 금지 규칙도 그대로다.

### 0.5 사용자 결정 — **확정 (2026-08-25)**

| ID | 결정 | 선택지 | 내 추천 |
|---|---|---|---|
| **D1** | 공헌이익의 변동비를 **어디서 받나** | (a) 매장 설정에 **비율(%) 3칸**(결제·배달·포장) (b) 메뉴별 부자재/포장비 **금액** (c) 시연 시드에만 값 심기 | **(a)** — 입력 3칸이면 시연에서 즉시 계산되고, 메뉴별 정밀화는 나중에 (b) 로 덮을 수 있다. (c) 는 화면이 시드에 대한 진술이 되므로 반대 |
| **D2** | **원가 쪼개기** 범위 | (a) 재료비 단일 유지 + 변동비만 분해 (b) `menu_costs` 를 항목별로 분해(스키마 변경 + 마이그레이션) | **(a)** — (b) 는 `menu_costs` 를 읽는 경로 전부와 F05 계산·시드·테스트를 건드린다. 시연 가치 대비 위험이 크다 |
| **D3** | **손익분기(BEP)** 를 만들 것인가 | (a) 만들지 않음 — 공헌이익까지 (b) 만들되 *"입력한 고정비 기준 추정"* 으로 명시 + `forbidden_claims` 에 예외 문구 정식 추가 (c) 그냥 만듦 | **(b)** — 단, `operating_profit` 금지와 충돌하므로 백엔드 계약에 **명시적 허용 표현**을 넣고 테스트로 고정한다. (c) 는 백엔드가 금지한 주장을 화면이 하는 것이라 금지 |
| **D4** | **직원 시급** 저장 | (a) `staff` 에 `hourly_wage_krw` 추가 (b) 근무표 화면에 매장 평균 시급 1칸 (c) 예상 인건비 안 만듦 | **(b)** — (a) 는 개인 임금 정보라 보관·접근 통제 판단이 따라온다(개보법 W0.4 계열). 시연에는 매장 평균으로 충분 |
| **D5** | **공석(coverage)** | (a) 안 만듦 — 배정 0인 시간대만 표시 (b) 요일×시간대 필요 인원 정의 신설 | **(a)** — (b) 는 근무표 도메인 확장이라 별도 workstream |

#### 확정된 값

| ID | 결정 | 이 계획에 미치는 영향 |
|---|---|---|
| **D1** | **(b) 메뉴별 부자재·포장비 금액** | Phase 3 은 매장 비율이 아니라 **메뉴당 변동비 금액**을 받는다 |
| **D2** | **(a) 재료비 단일 유지** | `menu_costs.unit_cost_krw` 를 **쪼개지 않는다**. 변동비는 **옆에 더하는** 구조 |
| **D3** | **(b) 만들되 계약을 고쳐 적는다** | BEP 를 만들고 `forbidden_claims` 를 **명시적으로 개정** + 테스트 고정 |
| **D4** | **(a) `staff` 에 시급 컬럼 추가** | Phase 7 이 **직원별** 예상 인건비를 낸다 (+아래 개보 요구) |
| **D5** | (묻지 않음) **만들지 않는다** | 공석은 *배정 0 인 날* 표시까지. 필요 인원 정의는 별건 |

#### 0.5.1 🔴 D1(b) 의 구조적 공백 — 수수료는 금액이 아니다

**부자재·포장비는 메뉴당 금액이 자연스럽지만 결제·배달 수수료는 매출에 비례하는
요율**이다. 메뉴당 금액으로 받으면 요율을 금액으로 위장하는 것이고, **판매가를 바꿀 때
조용히 틀린 값이 된다**(입력한 사람은 입력한 적 없는 오류를 떠안는다).

⇒ **v1 의 공헌이익 = 매출 − 재료비 − (부자재 + 포장 + 기타)** 로 정의한다.
결제·배달 수수료는 **지금처럼 `excluded_costs` 에 남겨** 화면이 *"이건 뺀 값"* 이라고
계속 말하게 한다 — 이미 있는 규칙이다(`parseMarginView` 의 *"뺀 비용을 반드시 보여준다"*).

⚠️ 그러므로 **도넛 조각은 4개가 아니라 5개**다: 재료비 · 부자재 · 포장 · 기타 · **공헌이익**.
요율이 필요해지면 매장 설정에 나중에 더한다 — 지금 넣지 않는다.

#### 0.5.2 🔒 D4(a) 가 데리고 오는 요구 — 시급은 개인 임금 정보다

`staff.hourly_wage_krw` 를 두면 **개인정보보호법상 근로조건 정보**가 생긴다. 컬럼만 더하고
끝내지 않는다 — Phase 7 의 RED 에 아래 넷을 명시적으로 넣는다:

1. **읽기 경계** — 점주·본사만. 직원 본인은 자기 것만. 다른 직원의 시급은 **볼 수 없다**
2. **RLS** — 테넌트 경계 + 매장 멤버십 범위
3. **트레이스·로그 제외** — `prepare_trace_export` 의 redaction 대상에 포함
4. **파기** — 직원 삭제 경로가 이 값도 지우는가(`[[readers-without-a-writer]]` 의 삭제 쪽 교훈)

⚠️ 사용자가 (a) 를 고른 판단은 그대로 따른다. 위 넷은 그 결정을 되돌리자는 것이 아니라
**그 결정을 안전하게 집행하는 조건**이다.

---

✅ **모든 Phase 가 착수 가능하다.** 차단 없음.

---

## 1. Overview

### Feature Description
시연 동선 6화면이 *"백엔드가 이미 보낸 사실"* 을 전부 그리게 하고, 그 위에 **비교·구성·
순위·행동** 네 가지 해석 층을 얹는다. 새 입력이 필요한 분석(공헌이익·BEP)은 별도 Phase 로
격리해 D 결정 없이도 나머지가 굴러가게 한다.

### Success Criteria
- [ ] **SC1** 알림함 항목이 `one_line_impact`·`agent_work_summary`·`confidence`·`evidence_count`·다음 작업(+기한)을 그린다 — 3필드 → **9필드 이상**
- [ ] **SC2** 마진 표가 줄마다 판매량·판매가·단가·매출·재료비·마진·마진율·구역을 그린다 — 4 → **9열**, **행을 누르면** 그 메뉴의 원가 구성(도넛)·기여 비중·근거 3필드가 상세 패널에 뜬다
- [ ] **SC3** 정책 화면이 **기능 10종 매트릭스**와 미표시 7필드를 그린다
- [ ] **SC4** 승인 항목마다 *무엇을·어디에·누가 올렸고·얼마나 기다렸고·안 하면 어떻게 되는지* 가 한 카드에 있다
- [ ] **SC5** 운영 허브 세 영역이 **실 read model** 에서 온 지표를 각 1개 이상 보여준다(지어낸 값 0)
- [ ] **SC6** 근무표가 요일×직원 **히트맵**과 KPI 4종(배정 인원·법정 제약·주간 시간·초안 상태)을 보여준다
- [ ] **SC7** 표현 원칙 ①~④ 가 시연 6화면 전부에 적용된다(절대값 단독 노출 0)
- [ ] **SC8** 새 색 토큰 0, `--brand` 위 흰 글자 0, 대비 AA 미달 0
- [ ] **SC9** 시각 요소는 전부 CSS/인라인 SVG — **새 런타임 의존 0**
- [ ] **SC10** 메뉴별 변동비 입력으로 공헌이익·공헌이익률이 계산되고, 도넛이 **5조각**이 된다
- [ ] **SC11** 손익분기가 *"입력한 고정비 기준 추정"* 으로 명시되고, `operating_profit` 금지는 살아 있다

---

## 2. Architecture Decisions (Clean Architecture)

### 2.1 레이어 매핑

| 레이어 | 이 계획이 만드는 것 | 책임 |
|---|---|---|
| **Domain** (`src/domain/`) | (Phase 3 만) `ContributionMarginInput` 값객체 · 변동비율 검증 규칙 | 비율 0~1 · 합 ≤ 1 · 음수 금지 |
| **Application** | (Phase 3) 공헌이익 계산 use case — 포트에만 의존 | 재료비 위에 변동비를 얹는 순수 계산 |
| **Infrastructure** | (Phase 3) `MarginReadModelDTO` 확장 · 변동비율 저장 어댑터 · (Phase 7) 근무표 `staff.name` 조인 | 계약·I/O |
| **Presentation** (`web/`) | Phase 1·2·4·5·6·7 전부 | **파싱 → 뷰모델 → 렌더**. 계산 금지 |

🔒 **웹에서 새 사실을 계산하지 않는다.** 화면이 만드는 것은 *표현*뿐이다 — 격차 금액
(`delta_pp × 매출`)처럼 **주어진 두 값의 산술**까지가 경계이고, 그 이상(공헌이익)은
백엔드가 낸 값을 받는다. 웹이 계산하면 같은 지표가 화면마다 달라진다.

### 2.2 Key Decisions

| 결정 | 근거 | 대가 |
|---|---|---|
| 차트 라이브러리 없음 (CSS/SVG 자작) | 번들 증가 · CSP · 토큰 일관성. `.margin-trend-bar` 선례 있음. 도넛은 `conic-gradient` 한 줄이면 된다 | 복잡한 차트 불가 — 위 7종으로 제한 |
| 시각 프리미티브를 **`ui/primitives.tsx`** 에 모음 | 이미 9종이 거기 있고 `DataTable` 사고를 한 곳에서 고쳤다 | 파일이 커진다 → Phase 1 REFACTOR 에서 `ui/charts.tsx` 로 분리 |
| 알림함·승인함은 **표(DataTable)로 전환하지 않는다** | `/today` 가 이미 표다. 셋 다 표면 시연이 표 세 장이 된다 | 밀도는 카드 내부 구조로 올린다 |
| 근무표 캘린더는 **기존 `/ops/schedule` 매트릭스를 확장** | PLAN_55 C4 가 이미 `schedule-matrix.ts` 를 만들었다 | 새로 만들지 않는다 — `[[grep-shaped-conclusions]]` |
| 운영 허브 지표는 **실 read model 3회 호출** | *"지표를 지어내지 않는다"*(`ops/page.tsx` 주석) | 허브 렌더가 상류 3개에 묶인다 → 각각 독립 실패 허용(한 영역 실패가 나머지를 죽이지 않음) |

---

## 3. Dependencies

### Required Before Starting
- [ ] **D1~D5 사용자 결정** (Phase 3 · Phase 7 일부만 차단)
- [ ] 시연 DB 정상: `uv run python scripts/seed/seed_cheongsolro9_demo.py` → 전 검사 ✅
- [ ] `pnpm run e2e:demo` 68 passed 기준선 (2026-08-25 확인)

### External Dependencies
없음. **새 npm/pip 패키지를 넣지 않는다.**

---

## 4. Test Strategy

**TDD**: 테스트 먼저. 각 Phase 의 RED 는 *현재 화면이 그 사실을 말하지 않는다* 를 단언한다.

| 종류 | 위치 | 목표 |
|---|---|---|
| 단위(파서·뷰모델) | `web/lib/*.test.ts` | ≥90% — 계약 필드 유실 방지 |
| 컴포넌트 | `web/components/*.test.tsx` | 렌더 규칙·빈 상태·경계 |
| 백엔드 단위 | `test/unit/…` | Phase 3·7 계약 |
| E2E(픽스처) | `e2e/tests/*.spec.ts` | 상태 분기 |
| **E2E(실 데이터)** | `e2e/demo/tests/*.spec.ts` | **시연 대본** — 이 계획의 최종 센서 |
| 읽힘 | `e2e/tests/readable-surfaces.spec.ts` · `e2e/demo/tests/08-legibility.spec.ts` | 대비 · 잘림 · 짓눌림 |

🔒 **필드 유실 방지 센서를 하나 만든다**(Phase 1). 계약 DTO 의 필드 목록과 화면이
읽는 필드 목록을 대조해 **선언된 허용 목록 밖의 유실**을 실패로 만든다 —
`[[register-gaps-as-sensors]]`. 이것이 없으면 이 계획의 성과가 다음 리팩터에 조용히 되돌아간다.

⚠️ **양성 대조 필수.** 새 센서는 전부 뮤테이션으로 발화를 확인한다
(`[[mutation-instrument-lies]]` — 발화 개수의 *모양*까지 본다).

---

## 5. Implementation Phases

### Phase 1: 시각 어휘 프리미티브 + 유실 센서
**Goal**: 7종 시각 프리미티브와, 이 계획의 성과가 되돌아가지 않게 하는 센서.
**Status**: ✅ **Complete (2026-08-25)** · 선행 없음

#### RED
- [x] 1.1 `web/components/ui/charts.test.tsx` — 프리미티브 7종의 계약 (20건)
  - RED 확인: 모듈 미존재로 import 실패 → `Tests no tests`
- [x] 1.2 `web/lib/contract-coverage.test.ts` — **유실 센서** (9건)

#### GREEN
- [x] 1.3 `web/components/ui/charts.tsx` — 7종 (`CompositionBar`·`DeltaBar`·`Sparkline`·`Quadrant`·`HeatCell`·`ParetoList`·`Donut`)
- [x] 1.4 `web/app/globals.css` `.chart-*` — **색 리터럴 0 · 원시 px 0**
- [x] 1.5 `web/lib/contract-coverage.ts` — 계약 필드는 `generated.ts` 에서, 소비는 주석 제거 후 접근 모양으로

#### REFACTOR
- [x] 1.6 ~~`ProgressBar` 를 `charts.tsx` 로 이동~~ — **하지 않았다.** 진행바는 *차트*가 아니라
  *진행 상태*이고, 옮기면 소비자 갱신과 `style-classes` 대조가 흔들린다. 문제는 위치가
  아니라 **안 쓰이는 것**이었다(PLAN_55 §0.5 실측) — 그건 Phase 2~7 이 푼다.
- [x] 1.7 `readable-surfaces` 목록 갱신 → **Phase 2 로 미룬다.** 지금은 차트를 그리는
  화면이 **0장**이라 목록에 더할 대상이 없다(빈 목록에 대한 초록은 진술이 아니다).

#### Quality Gate
- [x] RED→GREEN→REFACTOR 순서 준수
- [x] `pnpm typecheck` 0 · `pnpm --dir web test:unit` **1663 passed**
- [x] `pnpm --dir web build` 성공 (🔴 `[[import-pulls-the-whole-file]]` — 이것만 잡는다)
- [x] `uv run pytest test/harness/` **379 passed**
- [x] 뮤테이션 2건 전부 CAUGHT (아래 Notes)
- [x] 대비 AA · `brand-tokens.test.ts` · `design-tokens.test.ts` 래칫 통과

#### 🔴 Phase 1 에서 배운 것

**① 첫 CSS 가 래칫에 걸렸다 — 그리고 그게 맞다.**
`gap: 6px` · `padding: 2px 6px` · `font-size: 18px` 같은 원시값을 **9개** 넣었더니
`design-tokens.test.ts` 가 세 축 전부에서 터졌다. 상한은 *목표가 아니라 현재 부채*라
올릴 수 없다 — 전부 스케일 토큰으로 바꿨다. 🔒 **시각화가 예외가 되면 래칫이 죽는다.**
같은 실행에서 `style-classes.test.ts` 가 정의 없는 클래스 4개(`.chart-composition` 등)도
잡았다. 둘 다 내가 만든 센서가 아니라 **먼저 있던 센서**다.

**② 커버리지 센서가 자기 대상을 자기가 만족시킬 뻔했다.**
소비자 목록에 `manager-types.ts`(타입 선언)를 넣었더니 알림함 미표시가 **26 → 19** 로
줄었다. 타입 선언은 필드 이름을 전부 적으므로 **아무것도 안 그려도 전부 읽음**이 된다.
🔒 소비자는 **렌더에 관여하는 파일만** 넣는다(`[[register-gaps-as-sensors]]` — 센서가
대상을 재구성하면 검사가 아니라 정의다).

**③ 이 센서가 못 보는 것을 문서에 적었다.**
정책 화면은 `thresholds` 를 *새 정책 payload 를 만들 때* 읽는다 — 화면에 안 보여도
센서는 통과한다. 즉 **얇아지는 것은 막지만 두꺼움을 증명하지 않는다.** 표시 쪽은
`e2e/demo/tests` 가 지킨다. ⚠️ 그래서 이 센서의 초록을 Phase 4~6 의 완료로 읽지 마라.

**④ 뮤테이션 2종 — 비교 경로와 추출 경로를 따로 죽였다.**
예산 −1(비교) · 소비자에서 `row.zone` 읽기 제거(추출) → **둘 다 CAUGHT**.
하나만 했으면 *"예산 비교는 사는데 추출은 죽어 있다"* 를 구별하지 못했다.

**⑤ heredoc 이 또 백슬래시를 먹었다.** 프로브 스크립트에 적은 정규식의 백슬래시가
한 겹 벗겨져 `Octal escape sequences are not allowed` 로 죽었다 —
`[[heredoc-eats-backslashes]]` 가 적어 둔 그대로다.
**패치·프로브는 Write 도구로 파일에 쓰고 실행한다.**

⚠️ **이 문장을 적는 파이썬 스크립트에서 같은 일이 또 났다.** 원문을 인용하려고 쓴
이스케이프가 f-string 에서 한 겹 벗겨져, 처음 저장된 문장은 *"A 가 A 가 되어"* 라는
아무 말도 아닌 문장이었다. 백슬래시를 **설명하는 글**은 백슬래시를 **쓰지 않고** 쓴다.

**⑥ 레지스트리 행 두 개가 표 밖에 있었다.** `test_plans_are_registered.py` 가 PLAN_56
누락을 잡아 줬는데, 행을 넣다 보니 **PLAN_55 행이 `### 1.1.1` 제목 *아래*** 에 놓여
있었다 — 헤더 없는 표 행이라 마크다운에서 **파이프 문자열로 렌더**된다. 센서는 문자열로
찾으므로 통과했다(`[[grep-shaped-conclusions]]`). 둘 다 표 안으로 옮겼다.

---

### Phase 2: 마진 분석 심화 ① — 이미 오는 자료
**Goal**: `MarginLineDTO` 13필드 중 4 → **11** 사용. 구성·순위·사분면.
**Status**: **Complete** (2026-08-25) · 선행 Phase 1 · D 결정 불필요

#### RED
- [x] 2.1 `web/lib/feature-views.test.ts` — `parseMarginView` 가 줄마다 `units_sold`·`sell_price_krw`·`direct_ingredient_cost_per_unit_krw`·`sales_krw`·`direct_ingredient_cost_krw` 를 보존한다
- [x] 2.2 `web/lib/margin-analysis.test.ts` (신설) — 해석 층
  - `gapAmount(peer_baseline, total_sales)` = 표준 격차의 **금액 환산**
  - `pareto(lines)` = 마진 기여 내림차순 + 누적 비율
  - `marginQuadrant(lines)` = 판매량 중앙값 × 마진율 중앙값 기준 4구역
  - 🔒 **중앙값이 정의되지 않는 경우**(줄 1개, 또는 한 축의 값이 전부 같음)는 사분면을 만들지 않는다
- [x] 2.3 `e2e/demo/tests/07-margin-drilldown.spec.ts` 확장 — 실 데이터로 **10열**과 구성 막대 존재 (`③-⑤`)

#### GREEN
- [x] 2.4 `web/lib/feature-views.ts` — `FeatureViewItem.metrics` 를 **7종**으로 확장 + `FeatureView.margin` 해석 맥락
- [x] 2.5 `web/lib/margin-analysis.ts` 신설
- [x] 2.6 `web/components/MarginBreakdown.tsx` 신설 — 매출/재료비/마진 구성 막대 + 표준 격차 막대 + 격차 금액 문장
- [x] 2.7 `web/components/MarginMenuBoard.tsx` (`'use client'`) — **10열** 표(메뉴·판매량·판매가·개당 재료비·매출·재료비·마진·마진율·구역·원가 구성) + `zone` **배지**(색+글자) + 파레토 + 사분면
- [x] 2.8 **메뉴 행 클릭 → 상세**(§0.4.1) — 도넛(1잔 원가 구성, 가운데 마진율) + 정의 목록 + 근거 3종
  - 🔴 **`DetailPane` 을 쓰지 않았다 — 의도한 이탈.** 그쪽은 셸 그리드와 결합돼 있고,
    이 화면은 바로 그 그리드에서 표가 통째로 잘리는 결함을 **막 고친 자리**다
    (`[[overflow-hidden-eats-the-grid-track]]`). 시연 직전에 같은 층의 위험을 새로 만들지
    않는다. 표 바로 아래 펼침이 같은 일을 하고 되돌리기도 쉽다.
  - ⚠️ 지금은 조각이 둘(재료비·마진)이라 `Donut` 이 **스스로 막대로 떨어진다**. 변동비
    입력(Phase 3)이 들어오면 조각이 늘고 그때 원이 된다 — 컴포넌트가 알아서 바꾼다.
- [x] 2.9 `/store/margin` 배치: **주석(요약 3타일 + 제외된 비용 등) → 구성 막대 → 격차 문장 → 표(+펼침 상세) → 파레토 → 사분면 → 추이 → 입력 → 근거**

#### REFACTOR
- [x] 2.10 원가 관련 라벨을 `feature-vocab.ts` 로 모음 — `costBasisLabel`·`evidenceRefLabel`
- [x] 2.11 표 열 폭: `08-legibility` 의 `margin` 2건이 잘림·짓눌림을 실 데이터로 잰다

#### Quality Gate
- [x] 위 전부 + `pnpm run e2e:demo` — **69 passed**
- [x] 🔴 `/store/margin` 낮은 뷰포트 잘림·접힘 0 (`08-legibility` margin 2건)
- [x] 뮤테이션 3종 전부 **CAUGHT**
  - 십자선 위치 고정(`--chart-mid-x: 50`) → `charts.test.tsx`
  - 근거 어휘 제거(`{line.costRef}`) → 데모 `③-⑤` (원시 UUID 노출)
  - 구역 색 변형 제거(`state-badge` 만) → 데모 `③-⑤`
- [x] `pnpm typecheck` · 웹 유닛 **1,697** · 목 E2E **133** · `test/harness` **401**

---

### Phase 3: 마진 분석 심화 ② — 공헌이익 · 손익분기
**Goal**: 메뉴별 변동비 입력 → 공헌이익·공헌이익률 → 손익분기(고정비 기준 추정).
**Status**: **Complete** (2026-08-25) · D1(b)·D2(a)·D3(b) 확정대로

> ⚠️ **이 Phase 만 백엔드를 건드린다.** 나머지 일곱은 프레젠테이션 전용이다.
> 🔒 **재료비를 쪼개지 않는다**(D2a). `menu_costs.unit_cost_krw` 는 그대로 두고
> 변동비를 **옆에 더한다** — 그 컬럼을 읽는 경로 전부와 F05 계산·시드·테스트를 안 건드린다.

#### RED
- [x] 3.1 `test/unit/domain/test_contribution_margin.py` (20 tests) — 값객체 불변식
  - 0 이상 정수 · **부자재만으로** 판매가를 넘으면 거부(자릿수 실수 가드)
  - 🔴 **음수 공헌이익은 허용한다** — 재료비까지 더해 적자인 메뉴는 실재하고, 그것을
    찾아 주는 것이 이 화면의 일이다. 위 거부와 **다른 질문**임을 테스트가 못박는다.
  - **미입력은 0 이 아니다** — `TotalsScope.UNAVAILABLE` 이고 합계가 `None` 이다
  - 🔒 `totals_scope` 어휘를 **글자까지 재사용**했다(`all_priced_sales`·`included_lines_only`·
    `unavailable`) — 같은 질문에 두 벌의 어휘를 두면 화면이 둘을 다른 뜻으로 그린다
- [x] 3.2 `test/unit/api/test_margin_contribution_contract.py` (13 tests)
  - 네 필드 + `MarginContributionDTO`·`BreakEvenDTO`. 입력 없으면 전부 `None`
  - 🔴 `payment_fees`·`delivery_fees` 는 `excluded_costs` 에 그대로 남는다
  - `test/integration/test_margin_contribution_pg.py` (6 tests) — **실 Postgres 관통**.
    🥇 증거는 grep 이 아니라 *제품이 쓰는 엔드포인트로 넣고 제품이 쓰는 엔드포인트로
    되읽는 것*이다(`[[wiring-exists-vs-wiring-runs]]`).
- [x] 3.3 `test/security/test_menu_variable_cost_authz.py` (9 tests)
  - 🥇 **대조를 단언 안에 뒀다** — 같은 몸통이 점주에게 201, 남에게 거부여야 한다.
    거부 집합은 `{401,403,404}` 로 좁혔다(가드를 죽이면 403 이 아니라 500 이 나온다).
  - 거부 ≠ 미기록 — 거부 뒤에 테이블을 되읽는다
- [x] 3.4 **claim 경계 개정 (D3b)** — `forbidden_claims` 는 그대로 두고
      **`allowed_claims`** 를 새로 실었다(`break_even_estimate_from_declared_fixed_costs`).
      두 목록이 겹치지 않는 것도 테스트가 지킨다.
  - [x] 화면 문구 센서 — `no-jargon.test.ts` 의 `BANNED` 에 규칙을 더했다.
    🔴 **뮤테이션이 두 결함을 잡아냈다**(2026-08-25):
    ① `jsxText()` 는 JSX 표현식이 섞인 조각을 통째로 버려 **손익분기 문장에 닿지
       못했다** — 씨앗을 심어도 25개가 전부 초록이었다. `scope: 'source'`(주석만 제거)를
       새로 만들고, **`jsxText` 로는 안 잡히는 모양**을 양성 대조로 고정했다.
    ② 예외 대조가 목록 전체를 봐서, 두 항목 중 하나에 오타를 내도 통과했다 —
       **항목마다** 세도록 고쳤다.
  - ⚠️ 전역 금지가 아니다: 입지 시나리오 브리프는 임대료를 가정으로 받아 계산하므로
    그쪽의 `영업이익` 은 정확한 이름이고, 어휘표의 *"영업이익이 아닙니다"* 는 면책문이다.
- [x] 3.5 손익분기 — **별도 파일을 만들지 않았다.** 같은 도메인 서비스
      (`contribution_calc.py`)가 소유하므로 `test_contribution_margin.py` 의
      `TestBreakEven` 이 그 자리다. 파일을 가르면 같은 모듈을 두 곳에서 import 하는
      스위트가 생기고, 리팩터 때 한쪽만 따라간다.
  - 공헌이익률 0 이하 → `None` · 고정비 미신고 → `None` · 영업일수 미신고 → 일 목표 없음
- [x] 3.6 `web/lib/feature-views.test.ts` +6 — `null` 인 줄은 열을 **비운다**.
      🔴 그리고 **그 줄이 살아남는지**를 따로 단언한다 — 새 네 필드를 기존 *"숫자가
      아니면 줄을 버린다"* 규칙에 넣었다면 변동비를 안 넣은 매장의 표가 통째로
      사라졌을 것이다(`[[parser-discards-what-backend-sends]]`).

#### GREEN
- [x] 3.7 `src/domain/entities/contribution.py` + `src/domain/services/contribution_calc.py`
      → `finance.py` 계약 확장 + 쓰기 2라우트(`menu-variable-costs`·`store-fixed-costs`)
      + BFF 2라우트·`FeatureMutationKind` 2종.
      🔒 `_read_inputs` 를 늘리지 않고 `_read_contribution_inputs` 를 따로 뒀다 —
      그 함수는 호출자가 셋이고 둘은 공헌이익을 쓰지 않는다.
- [x] 3.8 `0090_contribution_margin_inputs.sql` — `menu_variable_costs` · `store_fixed_costs`
  - 🔴 **`menu_costs` 에 컬럼을 붙이지 않았다.** 그 표는 이력이고 읽기가 메뉴당 **가장
    최근 한 행**만 집으므로, 같은 행에 두면 점주가 *재료비만* 새로 입력하는 순간 그
    행의 변동비가 `NULL` 인 채로 최신이 되어 **앞서 넣은 값이 조용히 사라진다.**
    화면은 계속 렌더되므로 아무도 못 알아챈다 — 통합 테스트가 그 시나리오를 지킨다.
  - 🔒 새 표는 전부 선택 — 롤백 때 드롭 없이 무시 가능(§7)
- [x] 3.9 `MarginEntryForm` 안에 **선택 묶음** 3칸(포장·부자재·기타)
  - 🔴 **셋 다 비면 아무것도 안 보낸다.** 0으로 채워 보내면 *"포장비가 안 드는 메뉴"*
    라는 없는 사실이 저장되고, 그 화면의 공헌이익은 실제보다 커진다.
  - ⚠️ 하나라도 적으면 **나머지도 요구한다** — 안 드는 항목에는 `0` 을 적게 하고,
    그 말을 막는 문구가 직접 한다(빈 칸을 조용히 0으로 약속하지 않는다).
- [x] 3.10 `FixedCostForm` — 월 고정비 1칸 + **영업일수(선택)**
  - 🔒 폼을 **따로** 뒀다. 고정비는 매장에 한 번 적는 값이라 메뉴 폼과 같은 `<form>` 에
    두면 메뉴를 적을 때마다 고정비가 새 이력으로 쌓인다.
  - 🔒 영업일수는 짐작하지 않는다 — 30일로 가정하면 주 5일 매장의 목표가 조용히 틀어지고,
    **틀린 목표는 맞는 목표와 똑같이 생겼다**.
- [x] 3.11 도넛 **5조각**(재료비·포장·부자재·기타·공헌이익) · 매출 구성 막대 3조각
  - 🔒 **조각 수는 입력이 정한다.** 변동비를 안 넣은 메뉴는 둘이라 `Donut` 이 스스로
    막대로 떨어지고, 넣으면 원이 된다 — 없는 조각을 0원으로 그리지 않는다.
  - 🔴 **적자 메뉴는 원으로 못 그린다** — 음수 조각이면 "전체가 100%" 라는 전제가 깨져
    `Donut` 이 `null` 을 낸다. 그 침묵은 *"문제 없음"* 으로 읽히므로 **말로 대신했다**:
    *"한 잔 팔 때마다 N원씩 손해입니다"*.
  - [x] BEP 별도 줄 — *"하루 965,941원을 팔면 고정비까지 채웁니다. 오늘은 넘었습니다."*
    + *"입력한 월 고정비 15,280,000원 기준 추정"* 명시. 넘었으면 남은 금액을 **음수로
    적지 않는다**(0 + `reached`).
  - [x] 표에 **공헌이익·공헌이익률** 두 열. `null` 인 줄은 `—` 로 비우고, 왜 비었는지를
    상세 격자의 `부자재·포장: 아직 입력 없음` 이 말한다.

#### REFACTOR
- [x] 3.12 시드 — 전 메뉴 변동비(테넌트 공통 7행) + 전 매장 월 고정비(12행)
  - 🔴 **금액을 손으로 박지 않았다.** 고정비는 매출의 몫(`FIXED_COST_SHARE`)으로 두어
    메뉴·판매량을 바꿔도 손익분기가 엉뚱한 자리로 가지 않는다 — `MARGIN_GAP_RATE` 가
    4.2%p 를 원가 관계로 적은 것과 같은 규칙이다.
  - 🔒 **칠곡점만 몫이 높다**(0.60). 12곳이 전부 손익분기를 넘으면 이 구획이 무엇을
    잡아 주는지가 시연에서 안 보인다. 실측: 수성점 **넘음**, 칠곡점 **97,074원 남음**.
  - ⚠️ 첫 판(0.55)은 칠곡점이 **47,566원 차로 넘어** 그 장면이 안 나왔다 — 실제로
    찔러 보고 고쳤다.
- [x] 3.13 `verify()` +2 — **상류와 같은 조건**으로 센다(`DISTINCT ON` · `effective_from<=오늘`
      · 수성점 범위). 접두사로만 세면 *"오늘 이 매장에서 그 행이 보이는가"* 에 답하지 못한다.
- [x] 3.14 **리허설 잔여가 시연 화면에 떠 있었다** (실측). R1 이 만드는
      `REHEARSAL-<타임스탬프>` 는 이름이 매번 달라 누적되고, 수성점 마진표 **12줄 중
      5줄이 `리허설 적자메뉴`** 였다. 시드 검사는 자기 접두사만 세므로 못 본다 —
      **센서를 조용하게 만드는 것과 데이터를 치우는 것은 다른 일이다**
      (`[[red-gate-hides-defects]]`). 데모 리셋에 `reset_rehearsal_menus` 를 더하고
      `_DEMO_RESET_DUTIES` 에 등재했다.

#### Quality Gate
- [x] **계약을 바꿨으므로 전체 `pytest`** (`[[focused-tests-not-full-suite]]` 의 예외 조항)
- [x] `ruff check src test scripts` · `ruff format --check` · `mypy src` (450 files)
- [x] Clean Arch 경계 테스트 통과 — 도메인은 stdlib 만 쓴다
- [x] 🔴 `operating_profit` 금지가 살아 있고 `allowed_claims` 가 BEP 를 명시한다 —
      유닛·통합 양쪽에서 단언
- [x] 뮤테이션 **8종**: 도메인 6 (입력 위생 가드 · 미입력 0 채움 · 공헌이익률 0 이하 ·
      영업일수 짐작 · 음수 변동비 · `metric_scope` 충돌) + 문구 센서 2. **8/8 CAUGHT**
      (문구 센서 둘은 첫 판에서 NO SIGNAL 이었고, 그 실패가 위 3.4 의 결함 둘을 드러냈다)

---

### Phase 4: 정책 화면 심화 (P1 — 시연 핵심)
**Goal**: 기능 1개 → **기능 10종 매트릭스**, 10필드 → **17필드**.
**Status**: **Complete** (2026-08-25) · 선행 Phase 1 · D 결정 불필요

#### RED
- [x] 4.1 `web/lib/delegation-policy-view.test.ts` (신설, 17건)
  - `policyMatrix(list)` = 기능 × {자동 실행 · 모두 승인 필요 · 아직 정해지지 않음}
  - 🔒 **`effective` 에 없는 기능은 "허용"이 아니라 "미설정"** — 빈칸을 통과로 읽으면 정반대다
  - `thresholds`/`a1_bundle_limits` 는 **키를 한국어로**(내부 키 노출 금지)
  - `policyChain` = 근거 사슬이 **어느 범위**에서 왔는지
- [x] 4.2 `web/components/DelegationPolicySurface.test.tsx` — 미표시 필드가 실제로 **렌더**된다
- [x] 4.3 `e2e/demo/tests/04-policies.spec.ts` 확장 — 실 데이터로 매트릭스 10줄(S4-⑤·⑥·⑦)

#### GREEN
- [x] 4.4 `web/lib/delegation-policy-view.ts` 신설
- [x] 4.4b 🔴 **`manager-types.ts` 가 일곱 필드를 버리고 있었다** — `EffectiveDelegationPolicy`
  타입이 10필드인데 백엔드는 17을 보낸다. 타입을 좁혀 둔 것이 파싱처럼 보였지만 실제로는
  **버리는 것**이었다(`[[parser-discards-what-backend-sends]]`). 화면을 고치기 전에 이것부터.
- [x] 4.5 `DelegationPolicySurface.tsx` 재구성
  - **상단: 기능 10종 매트릭스** — 기능 · 자동 처리(`HeatCell`) · 승인 없이 실행 허용 · 절대 금지 · 자세히
  - 중단: 선택 기능 상세 — 목표 · 근거 사슬(범위) · 자동 허용 · 절대 금지 · **한도** ·
    **묶음 상한** · **보고 주기** · **보고 순서** · **보관 기간** · 권한 회수 · 정책 지문
  - 하단: 변경 이력 — 범위 · **자기 결재 여부** · `vN 을 대체` · 만료
  - 🔴 **요청도 하나로 줄였다.** 기능마다 `/policies/{id}/versions` 를 다시 부르던 것을
    `/policies` 한 번으로 — 그전에는 화면이 **한 번에 한 기능**밖에 알지 못해 매트릭스를
    그릴 재료가 없었다.
- [x] 4.6 라벨 사전 4종을 `feature-vocab.ts` 에 추가 — `POLICY_LIMIT`(키+단위)·
  `DIGEST_SCHEDULE_LABEL`·`ESCALATION_ROLE_LABEL`·`DELEGATION_SCOPE_LABEL`
- [x] 4.6b 🔴 **시연 데이터를 실제로 상세하게 심었다**(사용자 지시). 화면을 두껍게 만들어도
  데이터가 얇으면 화면은 그대로 얇다 — 실측으로 시연 테넌트의 한도·묶음 상한·보고 주기·
  보관 기간이 **전부 비어 있었다**. `seed_cheongsolro9_demo.py` 가 이제 TENANT v1→v2 와
  **F02·F05·F07·F08·F10 전용 정책**을 심는다(발주 30만원·품목 5·마진 3%p·대상 200명·응답 4시간).

#### REFACTOR
- [x] 4.7 매트릭스 셀은 Phase 1 `HeatCell` 재사용 (`policy`/`wait`/`none` 톤)
- [x] 4.8 정책 지문은 이미 `digestLabel` 로 접혀 있다 — 원문은 `title` 로 남는다
- [x] 4.9 `위임 정책` 은 **은퇴한 내부 어휘**였는데 근거 사슬에 남아 있었다 → `자동 처리 권한`

#### Quality Gate
- [x] 위 공통 + `05-no-jargon` 통과 (내부 키 노출 0)
- [x] 뮤테이션 6종 전부 **CAUGHT**
  - 매트릭스 미렌더 / 한도 미렌더 / `미설정`→`모두 승인 필요` (컴포넌트)
  - 시드가 사전에 없는 한도 키·보고 주기 / 사전에서 항목 제거 (어휘 짝 센서)
  - 데모 DSN 이 라이브와 같아짐 (하네스 계약)
- [x] `pnpm run e2e:demo` **73 passed** · 목 E2E **133** · 웹 유닛 **1,718** ·
  `test/harness`+`test/unit/api` **585** · `pnpm --dir web build`

#### 이 Phase 가 새로 만든 센서
- `test/harness/test_policy_vocabulary_parity.py` — 시드(Python)가 쓰는 키가 화면
  어휘(TypeScript)에 전부 있는가. 🔒 **경계 양쪽에 닿는 언어**에 뒀다
  (`[[sensor-cannot-reach-across-the-boundary]]`), 그리고 선언 목록이 아니라
  **시드 본문을 AST 로** 훑는다(`[[sync-list-cannot-count-itself]]`).
- `e2e/demo/fixtures/reset.setup.ts` + `scripts/e2e/reset_demo_runs.py` — 시연 스위트의
  **출발 상태 리셋**. 🔴 그전에는 **두 번째 실행부터 브리핑 2건이 빨개졌다**.

---

### Phase 5: 승인 검토함 — 결정 카드 (P6)
**Goal**: 7필드 → **13필드** + *"안 하면 어떻게 되는가"*.
**Status**: **Complete** (2026-08-25) · 5.5 만 **백엔드 대기**(아래)

#### RED
- [x] 5.1 `web/lib/approval-queue.test.ts` +3 — `source`·`required_role`·`created_at`·`preview_ref` 보존
- [x] 5.2 `web/lib/approval-decision-context.test.ts` 신설 (15 tests)
  - `waitedFor` = 대기 시간. 🔒 **경과 시간은 달력을 지나지 않는다** — UTC 15:00 ±1ms
    세 지점으로 그 사실을 단언한다(양성 대조 포함). KST 결함 여덟 건이 전부 *날짜*였다.
  - `raisedByLabel(source)` = 사람 / 에이전트. 🔒 **`requester_actor_id`(UUID) 모양을
    추측하지 않는다** — 계약이 `source` 로 정확히 답한다.
  - `riskExplanation` 은 **새로 만들지 않았다** — `RISK_TIER_LABEL` 이 이미 행동의 말이다.
- [x] 5.3 `e2e/demo/tests/03-approvals.spec.ts` +3 — 근거 4요소 · *안 하면* · 제목/근거 분리

#### GREEN
- [x] 5.4 `ApprovalQueue.tsx` 행 안에 **근거 격자** — 올린 주체 · 결정 권한 · 접수(대기 시간) ·
      근거 지문 · 안 하면. 🔒 스타일은 알림함 격자와 **같은 규칙을 나눠 쓴다**(사본 금지).
- [ ] 5.5 근거 원문 **펼치기** — 🔴 **백엔드가 먼저 열려야 한다.** `preview_ref` 로 원문을
      가져오는 엔드포인트가 없다(실측: `/openapi.json` 176개 중 preview 8개 전부 다른 대상).
      🔒 그 공백을 **테스트로 등재**했다(`approval-decision-context.test.ts` 마지막 describe) —
      배선이 생기는 날 빨개지며 *"이제 화면을 만들어라"* 를 말한다.
      대신 지금 참인 것을 적었다: **근거 지문 8자리**가 "본 것과 같은 것을 승인한다" 를 만든다.
- [x] 5.6 대기 강조 — `--st-wait-fg`(4시간) · `--st-error-fg`(24시간).
      ⚠️ 임계값 출처를 명시했다: **API 한계가 아니라 화면 기본값**이고, 임자는 언젠가
      `tenant_policies.response_hours` 다(승인 목록 API 가 아직 안 싣는다).
- [x] 5.8 시연 데이터: 제안 2건에 **근거 문장**을 실었다(`제목 — 근거` 한 줄).
      🔴 `pending_writes.diff` 는 `action` 만 담아 **근거를 넣을 칸이 따로 없다.**

#### REFACTOR
- [x] 5.7 `DetailPane` **재사용하지 않기로** 했다 — 검토함은 *여러 건을 나란히 비교하고
      한 건씩 결정하는* 자리라 우측 패널이 "무엇을 승인하는지" 와 버튼 사이를 멀어지게 한다
      (그 거리를 줄이려고 PLAN_49 M4 에서 이미 패널을 버렸다). 대신 알림함 격자와 **CSS 를
      나눠 써서** 같은 성격의 정보가 두 화면에서 같은 모양이 되게 했다.

#### Quality Gate
- [x] 유닛 1,766 · 데모 80 · 웹 E2E 134 · harness 384
- [x] KST 경계 테스트 통과 (UTC 15:00 ±1ms · 양성 대조 포함)
- [x] 🔴 **결정 버튼 동작 불변** — `decidability`·`decisionLabels`·POST 경로를 손대지
      않았고 기존 `ApprovalQueue.test.tsx`·`03-approvals` ①②③ 이 그대로 통과한다
- [x] 라이브 캡처로 두 번 다듬었다 — 겹말(`대기 / …째 대기`) 제거 · 좁은 칸의 여섯 줄 접힘 해소

---

### Phase 6: 알림함 (P4)
**Goal**: 3필드 → **9필드 이상**. `/today` 와 같은 두께.
**Status**: **Complete** (2026-08-25) · 미표시 **26 → 5**

#### RED
- [x] 6.1 `web/lib/inbox-item.test.ts` (22 tests) — 매장·기능·분류·실행·근거·갱신·관측·판단·기한
- [x] 6.2 `e2e/demo/tests/06-no-contradiction.spec.ts` +4 — `/today` 와 `/notifications` 가
      **같은 항목에 대해 같은 사실**을 말한다(근거 건수·갱신 시각을 **머리글에서 찾은 열**로 대조)
- [x] 6.3 `confidence` 가 없으면 그 줄을 그리지 않는다 · 읽을 수 없는 기한은 `Invalid Date` 대신 없는 것으로

#### GREEN
- [x] 6.4 `web/components/InboxItemCard.tsx` + `web/lib/inbox-item.ts` 신설
- [x] 6.5 섹션 머리에 **기한 N건**(지남+임박) — 0이면 달지 않는다
- [x] 6.6 `정보` 칸에 **구성 막대** — `CompositionBar` 에 `unit` 을 열었다(금액이 아닌 구성에 `원` 이 붙던 것)
- [x] 6.8 계약이 보내던 여덟을 더 그린다 — 중요도 · 자료 출처 · 상태 근거 · 권한 범위 ·
      재시도 · 취소 · 다음 확인 · 최근 수신. `EFFECT_LABEL` 은 `case-labels.ts` 로 올려 **한 임자**로.
- [x] 6.9 시연 데이터: `due_at` 을 심었다(**`NOW` 기준 오프셋** −2h · +20h · +72h = 지남·임박·여유).
      시드가 자기 케이스를 **지우고 다시 만든다** — upsert 만으로는 새 필드가 영영 안 들어왔다.

#### REFACTOR
- [x] 6.7 라벨 사전 단일화 — `SEVERITY/DATA_SOURCE/RETRY/CANCEL/EFFECT` 를 `case-labels.ts` 로

#### Quality Gate
- [x] 유닛 1,748 · 데모 77 · 웹 E2E 134 · 리허설 11 · pytest(harness+unit) 3,288
- [x] 뮤테이션 6/7 CAUGHT + 소비 상한 3건 중 2 CAUGHT
  - ⚠️ **NO SIGNAL 둘이 센서의 맹점을 드러냈다** — `contract-coverage` 는
    ① *읽었는데 안 그린 것*을 못 보고 ② **뷰모델 이름이 계약 필드와 같으면**(`severity`)
    계약 쪽을 안 읽어도 읽음으로 센다. 둘 다 주석으로 적고 데모 E2E 에 넘겼다.
- [x] 라이브 화면 확인에서 **문장 결함 1건** 발견·수정 — `정상 매장 9곳를 접어 뒀습니다`
  (🥇 기존 단언이 `toContain(앞부분)` 이라 **문장 끝을 아무도 안 봤다**)

---

### Phase 7: 운영 허브 + 근무표 캘린더 (P5)
**Goal**: 허브에 **실 지표** 3종, 근무표에 히트맵 + KPI 5종.
**Status**: **Complete** (2026-08-25) · 선행 Phase 1 · **D4(a)·D5(만들지 않음) 확정**

#### RED
- [x] 7.1 `web/lib/ops-hub-metrics.test.ts` (신설)
  - 체크리스트 이행률 = `completedTasks / tasks` (분모 0 이면 **비율 없음**, 100% 아님)
  - 근무표 = 법정 제약 위반 수 · 검토 대기 초안 수
  - 근태 = 정정 대기 수 · 급여 영향 건수
  - 🔒 **한 영역의 상류 실패가 나머지를 죽이지 않는다** — 영역별 `OpsLoad` 3상태
- [x] 7.2 `web/lib/schedule-matrix.test.ts` 확장
  - 주간 시간 합계 · 연속근무 감지 · 야간(22시 이후) 판정 — **전부 KST 기준**(경계 테스트 필수)
  - 배정 0 인 날 = **휴무**와 **미배정**을 구분(같게 그리면 공석이 안 보인다)
- [x] 7.3 `test/unit/api/test_schedule_staff_name.py` — 배정에 `staff_name` 이 실린다(지금은 `staff_id` 가 화면에 뜬다)
- [x] 7.4 `e2e/demo/tests` 신규 — 운영 허브 3영역 지표 · 근무표 히트맵

#### GREEN
- [x] 7.5 백엔드: 근무표 배정에 `staff.name` 조인(+`role`·`is_minor`) — RLS 경로 유지
- [x] 7.5b **`staff.hourly_wage_krw` 추가 (D4a)** — 🔒 §0.5.2 의 넷을 **RED 로 먼저** 쓴다
  - 읽기 경계(점주·본사 / 본인 자기 것만 / 남의 시급 불가) · RLS · 트레이스 redaction · 파기
  - 🔴 *"컬럼을 더했다"* 로 끝내지 않는다. 이 넷이 없으면 개인 임금 정보가 경계 없이 눕는다
- [x] 7.6 `web/lib/ops-hub-metrics.ts` + `/ops` 영역 카드에 `StatGrid`
- [x] 7.7 `ScheduleApprovalBoard.tsx` 확장
  - 상단 KPI **5종**: 배정 인원 · 법정 제약(통과/N건) · 주간 총 시간 · 초안 상태 · **예상 인건비**(배정 시간 × 직원별 시급, D4a)
  - 매트릭스 셀을 `HeatCell` 로 — 주간/야간·마감/연속근무 주의/미배정/휴무
  - **범례** · 주차 전환
  - 🔒 CSV 내려받기는 **만들지 않는다** — 아티팩트 다운로드 경로가 이 셸에 없다(별건)
- [x] 7.8 `/ops` 근무표 카드에서 이번 주 히트맵 **요약**(7칸) → 클릭 시 전체

#### REFACTOR
- [x] 7.9 `ops-areas.ts` 의 영역 정의에 지표 로더를 선언적으로 결합

#### Quality Gate
- [x] 위 공통 + 전체 `pytest`(백엔드 계약 변경) + `pnpm run e2e:demo`
- [x] 🔴 KST 경계(UTC 15:00 ±1초) — 야간/연속근무 판정
- [x] 🔒 `pytest -m security` — 시급 읽기 경계 4종
- [x] 뮤테이션: 위반 1건을 심으면 허브 지표가 바뀌는가

#### Phase 7 에서 배운 것 (2026-08-25)

**① `staff` 가 0행이라는 사실이 세 화면을 동시에 막고 있었다.**
시드 주석은 *"근태는 여기서 못 채운다 — 경로가 없다"* 고 적었는데, 진단이 한 칸
미끄러진 것이었다(`[[self-reported-progress-slips-one-step]]`). 막고 있던 것은 **경로의
부재**가 아니라 **선행 데이터의 부재**였다 — 직원 5명을 심자 근무표 초안 생성과
`POST /v1/attendance/sessions` 가 **둘 다 그대로 열렸다**. 새로 만든 API 는 0개다.

**② 위반을 손으로 적지 않았더니 규칙 엔진이 답을 냈다.**
초안을 제품 API 로 만들면 `check_labor_constraints` 가 배정에서 위반을 직접 계산한다.
시연에 뜨는 *"연속근무 7일 > 6일 · 근로기준법 제55조"* 는 시드가 쓴 문장이 아니라
엔진의 판정이다. `schedule_draft_versions` 에 직접 INSERT 했다면 시연은 규칙 엔진이
아니라 **내가 쓴 문장**을 보여주게 됐을 것이다.

**③ 🔴 옆 열은 안 봤다 — 같은 표의 절반만 번역돼 있었다.**
PLAN_54 C6 이 `hard_violations` 를 우리말로 옮겼는데, **같은 표 같은 화면**의
`blocking_inputs` 는 그대로 영문이었다: `입력 대기 · uncovered_slots`. 게다가 세 사유가
전부 *"입력 대기"* 한 라벨이었다 — 위반은 입력이 아니고 공석도 입력이 아니다.
값이 문자열 리터럴이라 parity 센서가 **닿을 수 없었던** 것이 원인이다. `BlockingInputCode`
enum 으로 올려 `test_contract_enum_label_parity` 에 등재했다.

**④ 실 데이터의 id 는 UUID 다 — 그것이 화면 여러 곳으로 샌다.**
`staff_id` 를 그대로 그리던 자리가 **셋**이었다: 근무표 칸, 위반 목록의 `상세`,
그리고 행 정렬(“id 순”이 UUID 순이라 사람 이름이 무작위로 늘어섰다). 하나를 고치고
끝냈으면 나머지 둘은 시연에서 드러났을 것이다 — 셋 다 *"이름 조인이 없다"* 가 아니라
*"조인한 이름을 그 자리에서 안 쓴다"* 였다.

**⑤ 개인 임금은 응답에 싣지 않고 합계만 낸다 — 그리고 그 경계가 이미 새고 있었다.**
`_SENSITIVE_KEY_PARTS` 에 `wage`·`salary` 가 **없었다**. 컬럼을 더하기 전부터 열려 있던
구멍이다(`/v1/operations` 의 `hourlyWage` 가 이미 그 길을 지나고 있었다). 처음엔
*"허용 목록에 임금이 없음"* 을 확인하려 했는데 **그런 목록이 없었다** — 닿지 못하는
센서를 약속할 뻔했다(`[[sensor-cannot-reach-across-the-boundary]]`).

**⑥ 시드 검증이 틀린 매장을 세면서 빨개졌다.**
`store_uuid("수성점")` 을 썼는데 첫 매장만 기존 `DEV_STORE_ID` 를 재사용하므로 **다른
uuid** 였다. 검사 3개가 0행을 세며 빨개졌고 화면은 멀쩡했다 — 결함은 데이터가 아니라
**탐침**에 있었다(`[[grep-shaped-conclusions]]`). 그리고 `staff` 전체를 세자 리허설이
남긴 `리허설 직원` 이 섞여 6행이 됐다: 남의 행이 섞이는 검사는 **양쪽으로** 거짓말한다.

**⑦ 매퍼가 버리면 조인은 돌고 결과만 사라진다.**
`_attach_staff_facts` 가 행에 얹은 인건비를 `_draft_from_row` 가 통과시키지 않아,
질의는 정상이고 값만 없었다(`[[parser-discards-what-backend-sends]]`). 그 침묵은
*"인건비를 못 구했다"* 와 구별되지 않는다. 읽기 경로가 **넷**이라 한 곳만 배선하면
그 화면만 이름이 뜬다.

---

### Phase 8: 시연 문서 그림 재생성
**Goal**: 문서에 박힌 화면 29장을 현재 제품으로 되돌린다.
**Status**: **Complete** (2026-08-25) · 선행 Phase 2·4·5·6·7 (마지막)

> 🥇 **이 Phase 의 실제 산출은 그림이 아니라 결함 아홉이다.**
> 계획은 *"낡은 그림을 다시 찍는다"* 였는데, 다시 찍은 **그림을 눈으로 열어 보자**
> 제품 결함이 줄줄이 나왔다. 아홉 중 **어느 하나도** 기존 센서가 잡지 못했다 —
> 타입체크·유닛 1,842·웹 E2E 134·데모 E2E 106 이 전부 초록인 채였다.
>
> | # | 무엇이 | 왜 조용했나 | 고친 곳 / 새 센서 |
> |---|---|---|---|
> | 1 | 직원이 **다음 주 근무가능을 낼 수 없었다** | `week_start <= %s::timestamptz::date` 가 세션 TZ(UTC)로 잘려 **늘 하루 좁았다.** 이 파일의 모든 테스트가 *묻는 주와 같은 주*에 주기를 둬 경계에 닿지 않았다 | `schedules.py::_self_availability` 를 **날짜 산술**로 · `test_schedule_self_pg.py` +3 |
> | 2 | 캡처 26·27 이 **바이트까지 같았다** | 그 단계가 `if(isVisible().catch)`·`selectOption().catch`·무조건 `shot()` 로 **세 겹 침묵** | 엄격 선택 + `toHaveValue` · 캡처 **쌍둥이 센서** +2 |
> | 3 | 근무표 범례의 `휴무` 견본이 **안 보였다** → 옆 분홍이 휴무로 읽혔다 | `.heat--off` 가 `transparent`. `toBeVisible()` 은 참이다 | 셀과 같은 `·` 표시 · **계산된 스타일**로 견본 다섯의 구별 검사 |
> | 4 | `펼치기`(파이 입구)가 **320px**, 승인 `제안 채택`이 **116px** 스크롤 밖 | 잘림도 짓눌림도 아니다 — 표의 가로 스크롤은 **설계**라 두 센서가 옳게 통과 | `Column.sticky` · `.inbox--wide` · `unreachableActions` 센서 |
> | 5 | `최근 추이` 7칸 중 **6칸이 `자료 없음`** | 시드가 **하루치**만 심었다. 빈 날을 안 그리는 것이 그 패널의 설계라 정상과 구별 불가 | 시드 **7일치** · `verify()` 에 *영업일 수* Check |
> | 6 | 막대가 **값을 표현하지 못했다** (1.24배 차이 넷이 전부 96px) | 막대와 라벨이 한 상자라 `flex-shrink` 가 **높은 막대만** 깎았다 | `.margin-trend-track`·`.chart-spark-track` · **막대 비 = 값 비** 센서 |
> | 7 | **Next 개발 배지**가 캡처 30장 전부에 | Next 가 DOM 밖에 그린다 — `elementsFromPoint` 조차 못 본다 | `devIndicators` env 게이트 · 설정 **짝** 센서 |
> | 8 | 캡처 아래가 **잘렸다** (`08_본사_알림함`) | 높이를 **한 번만** 재고 늘린 뒤 무조건 찍었다 — 리사이즈가 레이아웃을 바꾼다 | `shot()` 안정화 루프 + **남은 넘침 단언** |
> | 9 | 근무가능 폼이 **어느 주인지 안 말했다** | ①을 고치기 전에는 늘 이번 주뿐이라 제목과 우연히 맞았다 | 제목에 주 표기 · `AvailabilityForm.test.tsx` +1 |
> | 10 | 점검 현황의 `담당` 에 **UUID 23줄**, `상태` 에 영문 `todo` | `/ops/checklist-status` 가 `ROUTES` 에 **없어서** 은어·가독성·도달성 검사를 한 번도 안 받았다. 캡처는 하면서 검사는 안 했다 | 라우트 등재 · `taskStatusLabel` 사용 · 서버에서 이름표 조인 · 보드 테스트 +3 |
> | 11 | 재고 화면이 `보는 기간 **7d**` | 상류 토큰을 그대로 찍었다. 이 화면도 `ROUTES` 밖이었다 | `horizonLabel` · 라우트 등재 · 유닛 +2 |
> | 12 | 시드 업무가 **76행**(제목마다 19개) | 시드가 멱등이 아니고, 리셋은 시드 제목을 **일부러 남긴다**. 아무도 안 치웠다 | 시드가 자기 것을 지우고 다시 넣는다 · `verify()` 에 개수 Check |
> | 13 | 업무 마감이 `지금+N시간` | 저녁에 시드하면 두 건이 KST 자정을 넘어 *다음 날* 것이 된다 — **하루 중 언제 심었는지에 따라 화면이 달라졌다** | 서울 영업일 안의 **고정 시각**으로 |
> | 14 | 이름표가 전부 비어 `확인 필요` | 봉투가 `data` 가 아니라 **`items`** 였다. 빈 결과는 **오류가 아니라 정상처럼** 보인다 | 응답에게 물어 고침 · 데모 E2E 센서 +1 |
> | 15 | 캡처 30장 중 **5장이 1280×720** | 내가 넣은 루프가 *자랄 때만* 리사이즈해서, 짧은 화면은 리사이즈를 **한 번도 안 거쳤다** | 폭을 먼저 못박는다 |
> | 16 | 브리핑이 `출처 신선도: 오래됨` · `자동 처리 중 1` | 지난 스위트가 남긴 `graph_runs` 한 줄. 열린 run 은 15분이면 상하고, **한 줄이 브리핑 전체를 `stale` 로 뒤집는다** | 시드에 `미종료 실행 = 0` Check + 처방 안내 |
> | 17 | 리셋의 열린-상태 목록이 손으로 적은 넷 | **`leased` 는 없는 값**이고 진짜 상태 다섯(`context_loading`·`planning`·`dispatching`·`resuming`·`cancelling`)이 빠졌다 — 서버가 죽는 순간 run 이 어디 있을지는 타이밍이 정한다 | 도메인 `TERMINAL_STATES` 의 여집합으로 파생 · 센서 +2 |
> | 18 | 점검 현황의 `체크 판정`·`정시 출퇴근` 이 늘 비었다 | `manual_checks` 를 만드는 시드가 **없었고**, 근태 시드는 전부 과거인데 운영 허브는 **오늘**만 읽는다 | 시드 +2(점검 5건·오늘 근태 2건) · `verify()` +2 · 데모 E2E +1 |
> | 19 | 그 표를 채우자 **판정이 전부 "확인 필요"·대기 색·잠김** | 파서가 `judgment` 에 **한글 라벨**을 넣는데 소비자 셋은 원본 코드를 기대했다. 컴포넌트 테스트는 픽스처에 `judgment: 'PASS'` 를 **손으로** 적어 초록이었다 | 중복 필드 삭제(한 벌) · **봉투에서 출발하는** 컴포넌트 테스트 +2 |
> | 20 | `제출` 열도 UUID 원문 | `담당` 과 **같은 결함**이 옆 열에 있었는데 표가 비어 있어 안 보였다 | `assigneeLabel` 재사용 · 단언 +1 |
>
> 🔒 **배운 것: 그림을 여는 것이 센서다.** 이 레포의 센서는 *파일에 대한 사실*(mtime·
> 해시)과 *DOM 에 대한 사실*을 잘 잡는다. 그런데 위 아홉은 **그림이 말하는 내용**이
> 틀린 것이고, 그것을 본 것은 사람 눈뿐이었다. 재생성 뒤 **열어 보는 단계**를 빼면
> 이 Phase 는 아무것도 검증하지 않는다.
>
> ⚠️ **그리고 ⑩이 그 이유를 한 번 더 말한다** — 그 화면은 시연 캡처에는 있는데
> `ROUTES` 에는 없었다. **찍히는 목록과 검사받는 목록이 달랐고**, 그 차집합에 결함이
> 살아 있었다. 캡처 대상에 넣을 때 검사 대상에도 넣어라
> ([[register-gaps-as-sensors]] · [[sync-list-cannot-count-itself]]).

> 🔴 **실측 2026-08-25 — `docs/biz/청솔로9_미팅_20260822/21_화면캡처/` 29장이 전부 낡았다.**
> `03_마진_칠곡점.png` 을 열어 보면 **어두운 좌측 레일 · 카드 목록 · 구 아이콘**이다 —
> PLAN_55 재설계 이전 화면이다. 지금 제품은 밝은 레일 + 표다. 시연 자료와 실물이
> 다른 제품처럼 보인다.
>
> ⚠️ **그림은 깨져도 초록이다.** 어떤 스위트도 PNG 를 보지 않으므로, 이 낡음은
> 사람이 열어 보기 전까지 어떤 신호도 내지 않는다(`[[red-gate-hides-defects]]` 계열).

#### RED
- [x] 8.1 `test/unit/test_demo_capture_freshness.py` — **캡처 신선도 센서**
  - `21_화면캡처/*.png` 의 mtime 이 `web/app/globals.css`·`web/components/AppShell.tsx`
    보다 오래됐으면 실패 + 재생성 명령을 실패 메시지에 적는다
  - 🔒 파일 내용이 아니라 **순서**를 검사한다 — 그림을 파싱하지 않는다
- [x] 8.2 양성 대조: 셸 파일을 만지면 발화하는가 (미래 시각 대조 + 경로 실재 확인)
- [x] 8.1b **쌍둥이 센서** — 두 캡처가 sha256 까지 같으면 실패
  - 🔴 실제로 걸렸다: `26_자동처리_권한_기본` == `27_자동처리_권한_체크리스트`

#### GREEN
- [x] 8.3 `e2e/demo/capture/screens.spec.ts` 의 `fullPage: false` 를 고친다
  - 🔴 이 셸은 `.pos-content` 가 **내부 스크롤러**라 `fullPage: true` 도 소용없다 —
    document 높이가 늘 뷰포트와 같다. **`.pos-content` 의 `scrollHeight` 를 재서
    뷰포트를 키운 뒤** 찍는다(2026-08-25 실측으로 확인한 방법)
  - ⚠️ **한 번만 재면 여전히 잘린다** — 뷰포트를 키우면 레이아웃이 다시 잡히며 높이가
    달라진다. 안정화 루프(최대 4회) + **남은 넘침 단언**을 넣었다
- [x] 8.4 30장 재생성 (`10b_근무표_주간` 추가) + 시연 문서 참조 확인
- [x] 8.5 **눈으로 연다** — 위 표의 결함 아홉이 여기서 나왔다
- [x] 8.6 `capture` 프로젝트 신설 (`pnpm run e2e:demo:capture`)
  - 🔴 그전에는 캡처 spec 을 **어떤 프로젝트도 집지 않았다** — 실행 경로가 없었다

#### Quality Gate
- [x] 신선도 센서 통과 · 뮤테이션 발화 확인 (쌍둥이 센서는 실물 결함으로 RED→GREEN)
- [x] 재생성된 그림에 **잘림 0** — `shot()` 이 이제 남은 넘침을 단언한다
- [x] `/store/margin` 표 7행 + **`원가 구성` 버튼까지** 화면 안 (sticky 열)
- [x] `pnpm run e2e:demo` 106 · `e2e:demo:capture` 15 · `e2e:rehearsal` 11 · `e2e:test` 134
- [x] 웹 유닛 1,843 · 타입체크 · `ruff`/`mypy` · 전체 `pytest`

---

## 6. Risk Assessment

| 위험 | 확률 | 영향 | 완화 |
|---|---|---|---|
| 정보를 늘리다 **읽히지 않게** 된다 (P2 를 악화) | 중 | 높음 | 밀도 리듬 규칙 + 화면당 앵커 1개 + `08-legibility` 를 Phase 마다 실행 |
| 표 열이 늘어 **다시 짓눌린다** | 높음 | 중 | `data-flex` 최소폭 + `table-geometry` 센서 + 1280×520 검사 |
| 시각요소가 **대비 미달** | 중 | 높음 | `--st-*` 토큰만 · `readable-surfaces` 32화면 대비 검사 |
| Phase 3 백엔드 확장이 F05 계산을 깨뜨림 | 중 | 높음 | 계약 변경 = 전체 pytest · 새 필드는 전부 `None` 허용 |
| **KST 경계 결함** 재발(대기 시간·야간 판정) | 높음 | 높음 | `[[timezone-boundary-defects]]` — UTC 15:00 ±1초를 RED 에 못박음 |
| 시연 직전 변경이 데모 대본을 깨뜨림 | 중 | 높음 | Phase 마다 `e2e:demo` 68건 + 캡처 재확인 |
| 새 화면이 `readable-surfaces` 목록에 안 들어감 | 중 | 중 | 목록 추가를 Quality Gate 항목으로 고정 |
| 성과가 다음 리팩터에 조용히 되돌아감 | 중 | 높음 | **Phase 1 유실 센서** — 이 계획의 보험 |

---

## 7. Rollback Strategy

| Phase | 되돌리는 법 |
|---|---|
| 1 | `charts.tsx`·`contract-coverage.*` 삭제, `ProgressBar` 이동 복구. 소비자 0이라 안전 |
| 2 | `MarginBreakdown`·`MarginMenuBoard` 제거하고 `FeatureScreenShell` 기본 렌더로 복귀 |
| 3 | 새 컬럼은 전부 nullable — 드롭 없이 무시 가능. 계약 필드도 `None` 허용이라 웹이 구획을 안 그린다 |
| 4 | `DelegationPolicySurface.tsx` 단일 파일 복구 |
| 5 | `ApprovalQueue.tsx` 행 확장만 제거 — **결정 경로는 안 건드리므로 위험 낮음** |
| 6 | `InboxItemCard` 제거, `<li>` 2줄 복구 |
| 7 | 프론트는 파일 복구. 백엔드 조인은 필드 추가라 소비자가 없으면 무해 |
| 8 | 그림은 재생성물이다 — 되돌릴 일이 없다(구 그림이 필요하면 git 이력) |

🔒 **각 Phase 는 독립 커밋**이다. 시연 전날이면 Phase 단위로 되돌린다.

---

## 8. Progress Tracking

- Phase 1 (시각 어휘 + 유실 센서): **100%**
- Phase 2 (마진 ① 이미 오는 자료): **100%**
- Phase 3 (마진 ② 공헌이익 · 손익분기): **100%**
- Phase 4 (정책 심화): **100%**
- Phase 5 (승인 결정 카드): **95%** (5.5 는 백엔드 대기)
- Phase 6 (알림함): **100%**
- Phase 7 (운영 허브 + 근무표): **100%**
- Phase 8 (시연 문서 그림 재생성): **100%**

**Overall: 99%** (8 Phase 전부 — 잔여는 Phase 5 의 5.5 하나뿐이고 그것은 `preview_ref` 를
해소할 **백엔드 엔드포인트 대기**다. 이 계획의 프론트·시드 범위는 끝났다.)

**권장 순서**: 1 → (2 · 4 · 5 · 6 병렬 가능) → 3 → 7 → 8(마지막)
시연이 임박하면 **1 → 4 → 6 → 5 → 2** 순이 시연 가치가 가장 크다
(정책·알림함·승인함이 *"제안만 하고 실행하지 않는다"* 를 설명하는 화면이다).

---

## 8.1 🔴 모든 Phase 의 공통 조건 — **시연 데이터도 같이 만든다**

> 사용자 지시 (2026-08-25): *"우리 시연에 필요한 데이터들은 너가 만들어서 넣어줘야해."*

🔴 **화면을 두껍게 만들어도 데이터가 얇으면 화면은 그대로 얇다.** Phase 4 에서 실제로
겪었다 — 17필드를 그리는 화면을 만들고 보니 시연 테넌트의 한도·묶음 상한·보고 주기·
보관 기간이 **전부 비어 있어서**, 새로 만든 일곱 자리에 "없음" 만 찍혔을 것이다.

🔒 그래서 각 Phase 의 GREEN 에는 **`scripts/seed/seed_cheongsolro9_demo.py` 갱신**이 포함된다:

| Phase | 화면이 요구하는 데이터 |
|---|---|
| 3 (공헌이익·BEP) | 메뉴별 부자재·포장비 금액 · 고정비 |
| 5 (승인 결정 카드) | ~~제안마다 근거·영향·대안~~ ✅ `제목 — 근거` 한 줄 (칸이 하나뿐) |
| 6 (알림함) | ~~알림 23필드가 실제로 채워진 카드~~ ✅ `due_at` 3상태 · 정책 8판 |
| 7 (운영 허브·근무표) | ~~주간 배정 · 법정 제약 · 공석 · `staff.hourly_wage_krw`~~ ✅ 직원 5명(시급·연소자 포함) · 배정 20건 · 위반 1건(엔진 산출) · 공석 1자리 · 근태 5건 |
| 8 (그림 재생성) | ~~매출 추이 7영업일~~ ✅ 12곳 × 7메뉴 × **7일** (오늘은 값 고정, 이전 6일에 0.78~1.15 리듬) |

🥇 그리고 **심은 데이터가 실제로 화면에 뜨는지**를 실 데이터 E2E(`e2e:demo`)로
확인한다. 시드가 성공했다는 것과 화면이 그것을 그린다는 것은 다른 사실이다.

🔴 **그리고 그것으로도 모자랐다** (Phase 8 실측). `최근 추이` 는 시드가 **하루치만**
심어 7칸 중 6칸이 `자료 없음` 이었는데, `e2e:demo` 106건이 전부 초록이었다 — 그 패널은
*없는 날을 0원 막대로 그리지 않는 것이 설계*라, **비어 있는 것과 정상 동작이 구별되지**
**않는다.** 화면이 그린다는 것과 그린 것이 **말을 한다**는 것 역시 다른 사실이다.
⇒ 시드 `verify()` 에 *영업일 수* 를 세는 Check 를 더했다. 행 수가 아니라 **날짜 수**다.

---

### Phase 3 에서 배운 것 (2026-08-25)

- 🥇 **센서를 약속하기 전에 *닿는가*를 물어라.** *"영업이익이라 말하면 실패"* 를 등재하고
  초록을 확인했는데, 씨앗을 심어 보니 **한 번도 그 문장을 본 적이 없었다** —
  `jsxText()` 가 JSX 표현식이 섞인 조각을 통째로 버린다. 뮤테이션 없이 넘어갔다면
  *"금지된 주장은 센서가 막는다"* 가 문서에만 참인 채로 남았을 것이다
  ([[sensor-cannot-reach-across-the-boundary]]).
- 🥇 **허용 목록은 항목마다 세라.** 두 항목 중 하나에 오타를 내도 나머지가 맞으면
  `matched.length > 0` 이 통과한다 — 오타 난 예외는 아무것도 안 가리는 채로 남고,
  규칙은 위반이 없어 조용하다. 둘 다 조용하면 아무도 못 알아챈다.
- 🔴 **같은 표에 두 사실을 두면 한쪽이 조용히 지워진다.** 변동비를 `menu_costs` 컬럼으로
  붙였다면, 점주가 재료비만 새로 입력하는 순간 그 행의 변동비가 `NULL` 인 채로 최신이
  되어 앞서 넣은 값이 사라진다 — 그리고 화면은 계속 렌더된다. 두 사실은 서로 다른 때에
  서로 다른 이유로 바뀐다(매입가 ↔ 용기 거래처). 그러면 이력도 따로 가야 한다.
- 🔴 **분모가 두 질문에 답하고 있었다.** 공헌이익 구획의 `total_menu_count` 를 *팔린*
  메뉴 수로 두자, 원가가 없어 빠진 메뉴까지 세어 *"변동비를 안 적어서"* 와 *"원가가
  없어서"* 가 한 숫자에 섞였다. *마진을 낸* 메뉴 수로 고쳤다([[one-field-two-questions]]).
- ⚠️ **시드 숫자는 찔러 보고 고쳐야 한다.** 칠곡점 고정비 몫을 0.55 로 두었더니 손익분기를
  **47,566원 차로 넘어** *"오늘은 넘었습니다"* 가 떴다 — 그러면 이 구획이 무엇을 잡아
  주는지가 시연에서 안 보인다. 계산이 맞는 것과 **장면이 나오는 것**은 다른 일이다.
- 🔴 **센서를 조용하게 만든 것이 데이터를 치운 것은 아니었다.** 리허설이 남긴
  `REHEARSAL-…` 메뉴 때문에 시드 검사가 빨개지자 접두사로 좁혀 세게 고쳤는데(옳다),
  그 사이 **시연 마진표 12줄 중 5줄이 `리허설 적자메뉴`** 였다. 좁힘은 센서의 일이고,
  치움은 리셋의 일이다.

### Phase 5 에서 배운 것 (2026-08-25)

- 🔴 **계획이 전제한 배선이 없었다.** 5.5 는 *"`preview_ref` 로 원문 펼치기"* 를 요구하는데
  그 참조로 원문을 가져오는 엔드포인트가 **하나도 없다.** 조용히 빼지 않고 **테스트로
  등재**했다 — 배선이 생기는 날 빨개진다([[register-gaps-as-sensors]]).
- 🥇 **계획이 시킨 것보다 계약이 더 정확할 때가 있다.** 5.2 는 `requesterKind(actor_id)`
  를 요구했는데, actor id 는 UUID 라 사람/에이전트를 가르려면 **모양을 추측**해야 한다.
  같은 응답의 `source` 가 정확히 그 답을 싣고 있었다 — 추측으로 만든 사실은 화면에서
  사실과 구별되지 않는다.
- 🔒 **경과 시간은 KST 결함의 대상이 아니다** — 두 순간의 차이라 달력을 지나지 않는다.
  다만 그 사실을 **단언으로 못박았다**(UTC 15:00 ±1ms + 양성 대조). 나중에 누가
  *"N일 전"* 을 날짜 차이로 다시 짜면 그때 빨개진다.
- ⚠️ **값을 더 그리면 칸이 좁아진다.** 근거를 붙이자 항목 열이 여섯 줄로 접혔다.
  고정 폭 넷을 줄이고, 긴 문장 하나를 **격자 한 줄**(`안 하면`)로 내렸다 —
  이름표가 질문을 말하면 본문이 짧아진다.
- ⚠️ **캡처 스크립트가 엉뚱한 화면을 정상으로 찍었다.** Git Bash 가 앞 슬래시를
  윈도우 경로로 바꾸는 것을 "마지막 조각만 남기기" 로 되받아쳤더니
  `/notifications/approvals` → `/approvals` 가 됐는데, **그것도 실재하는 화면**이라
  그림이 멀쩡했다([[existence-check-is-not-correctness]]). 지금은 **거절**한다.

### Phase 6 에서 배운 것 (2026-08-25)

- 🔴 **시드는 "만든다" 가 아니라 "처음 한 번만 만든다" 였다.** `due_at` 을 심고 재시드해도
  3건 전부 `None` 이었다 — upsert 가 이미 있는 행을 건드리지 않는다. 시드가 **자기 것도
  지우고 다시 만들게** 고쳤다. 덤으로 `오래된 자료 · 실행 전 재확인` 을 피하려고 DB 를 새로
  만들던 우회도 사라졌다.
- 🔴 **리허설을 두 번 돌릴 수 없었고, 막힌 자리 넷이 전부 제품 결함처럼 생겼다** —
  `고를 수 있는 주가 없습니다` · `이미 …에 기록한 근거입니다` ·
  `집행 연결이 열리지 않았습니다` · 브리핑 `자동 처리 중 1`. 셋째가 가장 위험했다:
  **백엔드 소스를 한 줄 고치면** `model_versions.executable_digest` 핀이 낡는데,
  갱신 코드가 라이브 리셋 안에만 있어 `storeos_dev` 는 **무방비**였다.
  → 임자를 `run_local_dev_api.refresh_runtime_routes` 하나로 올리고 두 리셋이 부른다.
- 🥇 **`toContain(앞부분)` 은 문장 끝을 안 본다.** 조사를 하나로 못박아 화면이
  `9곳를 접어 뒀습니다` 라고 말하고 있었는데, 기존 단언은 `덜 급한 결정 5건` 만 봤다.
  앞부분이 참이면 검증자도 넘어간다([[self-reported-progress-slips-one-step]] 의 문장판).
- ⚠️ **소비 센서의 맹점 둘을 실측했다.** 카드에서 `<dd>` 를 지워도 초록이고
  (읽음만 세지 그림은 안 본다), 뷰모델 속성 이름이 계약 필드와 같으면(`severity`)
  계약을 안 읽어도 읽음으로 센다. 이름이 다른 `data_source_mode` → `dataSource` 에서는
  제대로 빨개졌다. **초록을 "화면에 떴다" 로 읽지 마라.**
- 🔒 **값을 더 그리면 오히려 덜 읽힌다.** 열한 쌍을 `flex-wrap` 으로 흘렸더니 한 문단이
  됐다. 이름 칸 폭을 고정해 **라벨 기둥**을 세우자 표처럼 읽혔다. P4 는 *"정보가 적다"* 지
  *"글자가 적다"* 가 아니다.
- ⚠️ **주석에 hex 를 적어 래칫을 깼다.** `brand-tokens.test.ts` 는 주석 안의 색
  리터럴도 센다 — 설명이 대상 안에 사는 이 레포의 고질이다([[grep-shaped-conclusions]]).
- ⚠️ **`ECONNRESET` 는 `web/.next` 를 지운 직후 첫 실행에서 나온다.** 워커 11개가
  두드리는 동안 `/api/test/seed` 를 처음 컴파일하느라 끊긴다 — 매번 다른 테스트에서
  하나씩 터져 플레이크처럼 보인다. 두 번째 실행은 134 전부 통과했다.

---

## 9. Notes & Learnings

- (2026-08-25 착수 전) 이 계획의 절반 이상이 **새 기능이 아니라 이미 오는 사실을 그리는
  일**이다. 알림함 23필드 · 마진 8필드 · 정책 7필드+기능9종 · 승인 7필드가 계약에 실려
  화면 앞까지 와서 버려지고 있었다. 착수 시 *"백엔드가 없다"* 로 결론내기 전에 DTO 를 연다.
- `forbidden_claims: operating_profit` 은 우리가 스스로 건 벽이다. 손익분기를 만들려면
  **벽을 넘는 게 아니라 벽을 고쳐 적어야** 한다 — D3.

### Phase 2 에서 배운 것 (2026-08-25)

- 🔴 **본문을 갈아 끼우니 주석이 통째로 사라졌다.** `/store/margin` 에 `body` 를
  넘기면서 `FeatureViewPanel` 을 통째로 대체했는데, 그 안에 *"제외된 비용 — 인건비·
  임대료·…"* 가 들어 있었다. 인건비가 빠진 값을 **"마진" 이라고만 부르는 화면**이 된
  것이다. 데모 spec 2건이 잡았다. 🔒 그래서 그 구획을 `FeatureViewNotes` 로 떼어
  **본문을 바꾸는 화면도 같은 컴포넌트를 쓰게** 했다.
- 🔴 **캡처를 눈으로 보고서야 드러난 것이 넷이다.** `−4.1881%p`(표시 반올림 없음) ·
  사분면이 0 기준이라 점이 위쪽 절반에 몰림 · 파레토 문구가 관례값 80% 인데 관측은 87% ·
  십자선이 50% 에 고정. **넷 다 렌더에 성공했고** 유닛·타입체크·E2E 가 전부 초록이었다.
  🥇 그림은 *"안 그려짐"* 이 아니라 **"그려졌는데 거짓말"** 로 실패한다 — 입력 거부
  규칙(`Donut` 은 합이 안 맞으면 `null`)과 **사람 눈**을 둘 다 둔다.
- 🔴 **같은 제목이 두 번 떴다.** 백엔드 헤드라인이 `메뉴별 마진` 인데 새 표 제목도
  같았다. 위 카드는 합계인데 메뉴 목록인 줄 알고 읽게 된다. `FeatureViewNotes` 에
  `headline` 이탈구를 두고 화면이 `오늘 마진` 을 넘긴다.
- 🔴 **원시 UUID 가 화면에 떠 있었다** — `원가 근거 — menu_cost:c93d3fef-…`.
  🥇 규칙은 이 레포에 **이미 있었다**(`marginFieldLabel`: *"행 id 를 문장에 싣지
  않는다"*). 새 화면이 그것을 몰랐을 뿐이다. 어휘 유닛은 *함수*를 검사하고 데모 단언은
  *그 함수가 화면에 쓰였는지*를 검사한다 — 둘 다 있어야 배선까지 닫힌다.
- 🔒 **`not.toHaveText(/정규식/)` 은 공허하다.** `toHaveText` 는 전체 문자열이
  정규식과 맞는지 물으므로, 부분 문자열 금지에는 `not.toContainText` 를 쓴다.
  처음 쓴 형태가 전자였고 뮤테이션 없이는 영원히 초록이었을 것이다.
- ⚠️ **선택자를 표기 관습에 걸지 않는다.** 기존 spec 이 이름 칸을 `locator('b')` 로
  잡고 있었다 — 새 표가 굵기 관습만 빠뜨리자 *"파서가 이름 필드를 못 읽는다"* 는
  메시지로 빨개졌다(이름은 멀쩡했다). `nameCell()` 이 **위치**로 잡는다.
- ⚠️ **데모 스위트와 목 스위트를 잇달아 돌리면 Turbopack 캐시가 깨진다** — 포트가 달라도
  같은 `web/` 이다. `POST /api/test/seed` 의 `read ECONNRESET` 하나로만 보여 플래키처럼
  생겼다(AGENTS.md §B 가 이미 경고한 그 모양). `web/.next` 를 지우고 다시 돌리면 낫는다.

### Phase 4 에서 배운 것 (2026-08-25)

- 🔴 **타입을 좁혀 둔 것이 파싱이 아니라 버리는 것이었다.** `EffectiveDelegationPolicy`
  가 10필드인데 백엔드는 17을 보낸다. 화면은 손이 닿지 않아 못 그린 것이고, 그 사실은
  타입 선언을 열기 전까지 *"백엔드가 안 준다"* 처럼 보인다.
- 🔴 **`contract-coverage` 래칫이 이것을 못 봤다** — 화면이 `thresholds` 를 *저장
  payload 를 되돌려 보낼 때* 읽고 있어서 이미 "읽음" 이었다(`latest?.thresholds ?? {}`).
  🥇 **읽되 그리지 않는** 상태가 그 센서의 사각지대다. 표시 쪽은 실 데이터 E2E 가
  덮는다 — 두 센서가 서로의 눈이다.
- 🔴 **리팩터가 센서 둘을 동시에 실명시켰다.** 이력 렌더를 `lib/` 로 내리자
  ① `contract-coverage` 가 미표시 5→7 로 **늘었고**(화면이 얇아진 것이 아니라 눈이 감긴 것)
  ② `policy-identity` 배선 센서가 *"`canonical_hash` 가 화면에서 사라졌다"* 로 빨개졌다.
  🥇 배선 센서는 **한 파일이 아니라 한 화면**이 소유한다 — 그 화면을 이루는 파일을 모두 읽는다.
  그리고 DSN 정본을 harness 로 옮겼을 때는 세 번째 센서가 **자기 양성 대조로** 잡았다
  (*"DSN 추출이 죽었다 — 아래 대조가 공허해진다"*). 양성 대조가 없었으면 조용히 통과했다.
- 🔴 **빈 상태가 은어를 가리고 있었다.** 진행 중 카드가
  *"Agent가 진행 중입니다 / 다음 권위 증거를 기다리고 있습니다 / run·승인·outbox·provider
  증거를 하나의 상태로 묶었습니다"* 였는데, 진행 중인 run 이 0이면 카드가 아예 안 그려져
  `05-no-jargon` 이 조용히 초록이었다(`[[red-gate-hides-defects]]`).
- 🔴 **시연 스위트가 자기 발등을 찍고 있었다.** 제품 표면을 열면 로컬 run 생산자가
  `graph_runs` 를 만들고, 스위트 종료 시 Playwright 가 API 를 죽이면 진행 중이던 run 이
  `created` 로 남는다. 그 한 줄이 다음 실행의 브리핑에서 `자동 처리 중 1` 이 되어
  초록 띠가 `3곳` → `4곳` 으로 바뀐다. 🥇 **첫 실행 초록은 빈 DB 에 대한 진술**이다 —
  연속 두 번 돌려야 진짜 첫 실행이다(`[[ambient-state-makes-local-green-lie]]`).
- 🔒 **0건은 증거가 아니다.** 리셋이 두 번 연속 "0건" 을 보고했는데, 그것은
  *닫을 것이 없었다* 와 *못 찾았다* 가 같은 모양이다. 씨앗을 심어 양성 대조를 돌리고서야
  실제로 닫는 것을 확인했다.
- ⚠️ **Windows 콘솔이 스크립트를 죽인다.** `reset_demo_runs.py` 가 **일을 다 하고**
  `print` 의 `—`(em dash)에서 `UnicodeEncodeError` 로 죽었다 — 호출자에게는 실패로 보이고
  DB 는 이미 바뀐 상태다. `sys.stdout.reconfigure(encoding="utf-8")` 한 줄이 막는다.
- ⚠️ **`getByRole(name)` 은 부분 일치다.** `재료비` 가 `개당 재료비` 도 잡고 `마진` 이
  `마진율` 도 잡는다 — 그 실패는 *"열이 두 개다"* 처럼 읽혀 원인을 화면에서 찾게 만든다.
  `exact: true` 를 붙인다. 그리고 `getByText('AGENT')` 가 `Agent…` 를 잡는 것도 같은 성질이다.

---

### Phase 8 에서 배운 것 (2026-08-25)

- 🥇 **그림을 여는 것이 센서다.** 이 Phase 의 계획은 *"낡은 그림을 다시 찍는다"* 였는데,
  다시 찍은 그림을 **눈으로 열자** 제품 결함 아홉이 나왔다(위 표). 그 아홉 중 하나도
  타입체크·유닛 1,842·웹 E2E 134·데모 E2E 106 이 잡지 못했다. 이 레포의 센서는
  *파일에 대한 사실*(mtime·해시)과 *DOM 에 대한 사실*은 잘 잡지만, **그림이 말하는
  내용**은 검사하지 않는다. 재생성 뒤 *열어 보는 단계*를 빼면 이 Phase 는 아무것도
  검증하지 않는다.
- 🔴 **"설계대로 스크롤한다" 와 "손이 닿는다" 는 다른 질문이다.** 표가 자기 안에서 가로로
  스크롤하는 것은 이 레포의 명시적 설계이고, `clippedContent`·`squashedCells` 는 그래서
  **옳게** 통과했다. 그런데 그 스크롤 너머로 밀려난 것이 하필 파이를 여는 유일한 버튼과
  승인 화면의 결정 버튼이었다. 숫자 열은 밀려도 되지만 **누르는 것이 밀리면** 화면은
  멀쩡한데 그 화면의 요점에 닿을 수 없다. ⇒ 셋째 질문을 따로 등재했다(`unreachableActions`).
- 🔴 **차트가 값을 표현하지 못하면 없는 것보다 나쁘다.** 막대와 라벨을 한 상자에 두자
  `flex-shrink` 가 **높은 막대만** 깎아, 1.24배 차이인 넷이 전부 `96px` 로 그려졌다.
  요소도 있고 값 글자도 맞고 대비도 정상이라 모든 센서가 통과한다 — 틀린 것은 **그림이
  말하는 내용**뿐이고, 점주는 "요 며칠 고른 편" 이라고 **읽어 버린다**.
  ⇒ 라벨의 숫자와 막대의 픽셀을 함께 읽어 **비를 맞춘다**(좌표를 못박지 않아 시드에 안 묶인다).
- 🔴 **경계 결함이 "정상 경로" 를 통째로 막고 있어도 테스트는 조용하다.** 직원 근무가능
  창의 상한이 `::date` 캐스팅으로 하루 좁아, *"이번 주 화면에서 다음 주 근무가능을 낸다"*
  가 **시계와 무관하게 항상** 불가능했다. 그 파일의 테스트 30건이 전부 *묻는 주와 같은
  주*에 주기를 둬서 어느 경계에도 닿지 않았다 — 경계를 안 건드리면 범위가 하루 좁든
  넓든 똑같이 통과한다([[timezone-boundary-defects]]).
- 🔴 **그리고 그 결함이 다른 침묵을 덮고 있었다.** 늘 이번 주만 돌아왔으므로 근무가능 폼이
  **어느 주인지 안 적어도** 화면 제목과 우연히 맞아떨어졌다. 하나를 고치자 다음 것이
  드러났다 — 진단서가 원인을 한 겹으로 적어도 **고친 뒤 다시 봐야** 나머지가 나온다
  ([[one-field-two-questions]]).
- 🔴 **`if(…catch) { …catch } → 무조건 다음 단계`** 는 침묵 세 겹이다. 캡처 한 단계가 그
  모양이라 같은 그림을 두 이름으로 찍고 있었고, 스위트는 늘 초록이었다. 판정은 해시로
  했다 — **두 그림이 바이트까지 같으면 한 장은 아무 말도 하지 않은 것**이다.
- ⚠️ **DOM 밖에 그려지는 것이 있다.** Next 개발 인디케이터가 캡처 30장 전부에 찍혀 있었는데
  `elementsFromPoint` 로 그 자리를 찔러도 `.pos-rail-foot` 만 돌아왔다. 그림을 검사하는
  대신 **배지를 끄는 설정의 짝**(설정 env ↔ `next.config.ts` 가 그것을 읽음)을 고정했다 —
  검사할 수 있는 것은 사실이고, 사실은 *"시연 서버가 그것을 껐는가"* 다.
- ⚠️ **한 번 재고 늘린 뒤 무조건 찍으면 여전히 잘린다.** 뷰포트를 키우면 반응형 레이아웃이
  다시 잡히며 내용 높이가 달라진다. 안정화 루프 + **남은 넘침 단언**을 넣었다.
- 🥇 **그릇을 의심하기 전에 재라.** 승인 검토함의 열을 깎을 뻔했는데, 재 보니 표는
  최소 폭(888px)이었고 **그릇이 760px**(`.inbox` 의 카드 목록용 상한)이었다. 화면
  오른쪽에는 460px 이 비어 있었다. 열을 깎았다면 근거가 다시 접히고 빈 자리는 그대로
  남았을 것이다.
- 🔴 **찍히는 목록과 검사받는 목록이 달랐다.** `/ops/checklist-status` 는 시연 캡처
  30장 중 한 장(`11_점검_현황_목록`)인데 `e2e/demo/harness.ts` 의 `ROUTES` 에는 없었다.
  그래서 은어·가독성·도달성 검사가 전부 비껴갔고, 그 차집합 안에서 `담당` 열이 **UUID
  23줄**을, `상태` 열이 영문 `todo` 를 찍고 있었다. **캡처 대상에 넣을 때 검사 대상에도
  넣어라** — 두 목록이 갈리는 순간 그 차이가 결함의 서식지가 된다.
- ⚠️ **번역기가 있다는 것과 모두가 그것을 쓴다는 것은 다른 사실이다.** `taskStatusLabel`
  (`todo → 대기`)이 이미 있었고 직원 화면은 그것을 쓰고 있었다. 점주 화면 하나만 안
  쓰고 있었을 뿐이다 — 그리고 그 하나가 시연 자료에 실렸다.
- 🔴 **시드가 멱등이 아니면 시연이 실행 횟수를 보여준다.** 업무 지시 4건을 매번 새로
  POST 했고 리셋은 시드 제목을 일부러 남기므로, DB 에 제목마다 **19행**이 쌓여 있었다.
  화면 둘이 그것을 그대로 보여줬다 — `/ops/tasks` 는 같은 카드 76장(그림 높이 6,600px),
  점검 현황은 `기한 지난 업무 23건 · 이행률 0%`. **둘 다 제품이 엉망인 것처럼 보였다.**
  ⇒ 시드는 *자기 것을 지우고 다시 넣고*, 리셋은 *나머지를 지운다*. 책임이 갈려야 한다.
- 🔴 **시드의 상대 시각은 심는 시각에 따라 화면을 바꾼다.** 마감을 `지금 + N시간` 으로
  두자 저녁에 심을 때 두 건이 KST 자정을 넘어 *다음 날* 업무가 됐고, 점검 현황이
  `전체 4건` 에서 `전체 2건` 으로 줄었다. 낮에 확인하면 정상이다 —
  [[timezone-boundary-defects]] 의 시드판이다. **서울 영업일 안의 고정 시각**으로 박는다.
- ⚠️ **빈 결과는 오류가 아니라 정상처럼 보인다.** 담당 이름표의 봉투가 `data` 가 아니라
  `items` 였는데, 파서는 빈 표를 돌려주고 화면은 `확인 필요` 를 찍었다 — 그것은 *"이름을
  모른다"* 라는 **정상 갈래**다. 그래서 센서는 *"이름이 있는가"* 를 묻는다.
  엔드포인트 모양은 소비자 코드가 아니라 **응답에게 물어라**([[grep-shaped-conclusions]]).
- ⚠️ **내가 고치면서 넣은 회귀도 둘 있었다** — 루프가 *자랄 때만* 리사이즈해서 짧은 화면
  5장이 1280×720 으로 찍혔고, 고정 열이 `등급` 열을 덮었다. **고친 뒤에 다시 열어 보는
  것**이 두 번 다 유일한 발견 경로였다.
- 🔴 **문서에 적어 둔 확인 명령은 한 번은 그대로 쳐 봐야 한다.** 시드 마지막 줄이
  *"→ `source_freshness` fresh"* 라고 스스로 약속하는데, 실제로 쳐 보니 **`stale`** 이었다.
  범인은 시드가 만들지 않은 것 — 지난 스위트가 남긴 `graph_runs` 한 줄이었고, 열린 run 은
  15분이면 상해서 **그 한 줄이 브리핑 전체를 뒤집는다**. 화면에는 *"오래된 자료"* 로만
  보인다([[red-gate-hides-defects]]).
  ⇒ 만든 것이 시드가 아니어도 **약속한 것은 시드**이므로 시드가 센다.
- 🔴 **그것을 치우는 목록이 손으로 적은 넷이었다.** 대조해 보니 `leased` 는 `RunStatus` 에
  **없는 값**이었고(그 항목은 영원히 0건을 닫는다) 진짜 열린 상태 다섯이 빠져 있었다.
  이번엔 run 이 `created` 라 닫혔지만 **한 tick 만 더 갔으면 `context_loading`** 이고,
  그것은 영원히 열린 채 남는다 — 어느 상태에서 버려질지는 **타이밍이 정한다**.
  🥇 목록을 도메인 `TERMINAL_STATES` 의 **여집합**으로 파생했다. 뮤테이션으로 둘 다
  확인했다: `context_loading` 으로 되돌리자 시드가 🔴 를 내며 처방을 지목했고, 리셋이
  그것을 닫았다(옛 손목록으로는 **못 닫았을** 상태다).
- ⚠️ **기대값 0인 Check 는 기존 양성 대조와 부딪힌다.** `all(expected > 0)` 이 새 줄을
  잡았는데, 그 단언의 뜻은 *"전부 부재를 세고 있지는 않다"* 이지 *"부재를 세지 마라"* 가
  아니다. 그냥 `>= 0` 으로 풀면 그 대조가 통째로 죽으므로 **면제를 등재**하고,
  등재된 이름이 실재하는지를 **반대 방향으로도** 고정했다([[register-gaps-as-sensors]]).

### 빈 표가 거짓 초록을 가려 준다 (2026-08-25 · Phase 8 후속)

- 🔴 **빈 카드 둘을 채우자 그 자리에서 제품 결함 셋이 드러났다.** 판정 표에 자료가
  없는 동안 파서와 화면은 **다른 어휘**로 말하고 있었다 — 파서는 `judgment` 에 한글
  라벨(`'통과'`)을 넣는데 소비자 셋(`judgmentClass` · `judgmentLabel` · `!== 'PASS'`)은
  전부 **원본 코드**를 기대했다. 결과는 *모든* 행이 ① 대기 색 ② `확인 필요` ③ 잠김.
- 🔴 **그런데 컴포넌트 테스트는 초록이었다.** 픽스처가 `judgment: 'PASS'` 를 **손으로**
  적었기 때문이다 — 실물 파서가 만드는 값과 다르다. 대역이 실물과 다르면 테스트는
  실물보다 관대해진다([[narrow-test-runs-hide-broken-doubles]]).
  🥇 그래서 새 테스트는 **백엔드 봉투에서 출발한다**. 픽스처를 고치는 것으로는 같은
  종류의 거짓 초록을 다시 만들 뿐이다.
- 🔒 **같은 사실을 두 벌로 들고 있던 것이 원인이다.** `status`(원본)와 `judgment`(라벨)가
  나란히 있으면 언젠가 갈리고, 갈린 쪽이 맞는지 알 방법이 없다. 필드를 하나로 합치고
  번역은 화면이 한 번만 한다. 지우는 리팩터라 **tsc 가 소비자를 전수 노출**했다.
- ⚠️ **옆 열도 같은 병이었다.** `제출` 이 UUID 원문이었는데, Phase 8 에서 `담당` 을 고칠 때
  이것은 못 봤다 — 그 표가 비어 있었기 때문이다. 한 화면에서 같은 결함을 고칠 때는
  **그 화면의 다른 표도** 열어 봐야 한다.
- 🥇 **연출은 판정 셋을 다 넣는 것으로 한다.** 통과만 다섯 개면 색 구분이 시연에서 한 번도
  발화하지 않고, 화면이 적어 둔 문장(*"모호한 항목은 재확인으로 올립니다"*)이 사례 없는
  **주장**으로 남는다. `INVALID` 한 건이 그 문장을 실물로 만든다.
- ⚠️ **같은 표를 두 화면이 다른 창으로 본다.** 근태 시드 다섯은 전부 과거인데(근태 화면이
  *지난* 근무의 정정 대기를 보는 자리라 옳다) 운영 허브는 `work_date = 오늘` 만 읽는다.
  합계 Check 는 통과하면서 카드가 0 이었다 — 그래서 `verify()` 에 **오늘치**를 따로 센다.
