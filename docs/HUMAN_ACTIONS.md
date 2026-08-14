# HUMAN_ACTIONS — 사람이 해야 할 일 (코드로 못 푸는 것)

> 코딩 에이전트가 진행할 수 없는 외부 계정·법무·정책·결정 항목. 각 항목 완료 시 체크하고
> 관련 PLAN/레지스터에 반영한다. 코드 작업은 이 입력이 오면 이어서 진행한다.
> 최종 갱신: 2026-06-25.

---

## ✅ 이미 완료
- LAB-01 W0.5 노무사법 검토 (2026-06-25) — 파일럿 노출 게이트 해제
- Supabase 키 / OpenAI 키 / LangSmith 키 / Discord webhook / 법제처(LAW_OC) → `.env.local` 입력됨

## 2. ✅ MON-03 기업마당 키 — 해결됨 (2026-06-25)
- ✅ `BIZINFO_CRTFC_KEY`(기업마당 native crtfcKey) `.env.local` 입력 + **라이브 검증 통과**(PR #20). MON-03 실 지원금 데이터 동작(totCnt 1513).
- ✅ `DATA_GO_KR_API_KEY`(data.go.kr 공공데이터 serviceKey)도 저장됨 — `apis.data.go.kr` 호스팅 API(K-Startup 등)용으로 보관. (옵션) K-Startup 데이터셋 URL 주면 별도 드라이버 배선 가능.
- 잔여: MON-03 use case(ingest_grants)를 build_bizinfo_driver로 배선해 실 카탈로그를 StateRepository에 적재(코드 작업, 승인 불필요).

---

## 4. 카카오 알림톡 (비즈니스 채널 + 템플릿 심사)
**목적**: 파일럿에서 근무·출퇴근·업무지시 알림을 카카오로 발송(PLAN_37 §3, NotifyPort).
**왜 사람만**: 사업자 인증·채널 개설·템플릿 사전심사는 카카오 콘솔에서 사람이 해야 함(리드타임 수일).

- [ ] **카카오 비즈니스 채널 개설** (비즈니스 카카오 계정, 사업자등록 필요)
- [ ] **알림톡 발신 프로필 등록** + 발신번호 등록
- [ ] **템플릿 사전심사 신청** (아래 3종, 변수 `#{...}` 포함):
  - [ ] 근무 완료: `#{직원명} 오늘 #{시작}~#{종료} 근무 완료`
  - [ ] 출퇴근/지각: `#{직원명} #{상태}(출근 #{시각})`
  - [ ] 업무 지시: `#{매장명} 업무지시: #{내용}`
- [ ] 발급된 **REST API 키 / 발신 프로필 키**를 `.env.local`(또는 secret)에 추가 → 변수명 알려주면 NotifyPort 카카오 어댑터 배선
> 심사 통과 전에는 인앱 fallback으로 동작(코드는 채널 선택 정책).

---

## 7. 개인정보보호법(PIPA) 동의 — W0.4
**목적**: 직원 근무시간·사진·(향후)위치 수집 동의. PEO-02/EXE-01 PII 입력 게이트(PLAN_06 PII 매트릭스).
**왜 사람만**: 법무 검토 + 동의 문구·항목 확정은 사람/법무 판단.

- [ ] **수집 항목 확정**: 근무시간, 출퇴근 사진(홀·화장실·주방), 조기퇴근 사유, (위치는 Phase 2)
- [ ] **목적 제한 문구** 작성 (근태관리·급여계산 목적 한정)
- [ ] **보유·파기(retention) 정책**: 출퇴근 기록부 보관기간(노무 목적), 사진 보관기간
- [ ] **redaction 정책**: trace/로그에 PII 마스킹 범위
- [ ] **동의 시점·UX**: 가입 시 빠른 동의(피드백 반영) → 동의 기록(audit) 보관
- [ ] 직원 동의(본인) + 제3자(지원자) 등록 금지 원칙은 코드로 이미 강제(`StaffRegistration` 게이트)
> 확정 문구·항목을 주면 동의 모델·PII 매트릭스 테스트에 반영.

---

## 8. 세무(MON-01) 세무사법 검토 — Phase 2 게이트
**목적**: 세무 capability(세금 계산/신고서 초안 + 세무사 아웃소싱) 착수 전 법무 확인. 노무(LAB-01)와 동일 패턴.
**상태**: Phase 2. **노무는 완료**(2026-06-25)됐으나 세무는 별도.

- [ ] **세무사법 경계 검토**: AI 계산/초안 허용 범위 vs 세무사 전속 업무(신고 제출·세무대리)
- [ ] **세무사 아웃소싱 파트너** 섭외 (제출·대리 위임)
- [ ] employee/headcount 제외 등 Phase 2 MON-01 착수 조건 확정
> 노무(LAB-01)와 동일 maker/checker·아웃소싱·R4 패턴 적용 예정. Phase 1 비차단.

---

## 9. 최종 가격 — C4 + 창업자 사인오프
**목적**: cost model에 들어갈 최종 가격 숫자 확정(PLAN_00 C4, PLAN_06 cost).
**왜 사람만**: 사업 결정(창업자).

- [ ] **요금제·가격 숫자 확정** (월 구독료 등)
- [ ] **창업자 sign-off**
> 코드의 cost model은 공식·구조만 유지, 숫자는 승인 후 고정.

---

## 1. labor_rate_set 법정값 — 검증·승인 (검색 결과 초안 제공)
**상태**: 2026년 요율을 검색해 **초안 시드** 작성(`src/infrastructure/persistence/seeds/labor_rate_set_2026.sql`).
**왜 사람 확인**: 급여 계산 입력이라 법적 정확성 필수(maker(검색 초안)≠checker(사람 승인)).

- [ ] **시드 값 검증·승인** 후 운영 DB에 적재 (공식 출처와 대조)
- [ ] ⚠️ **장기요양보험·최저임금 컬럼은 현 스키마에 없음** → 정확 계산 위해 컬럼 추가 필요(후속 마이그레이션, 아래 §시드 노트)

검색된 2026년 근로자 부담 요율(출처 검증 필요):
| 항목 | 근로자 부담 | 비고 |
|---|---|---|
| 국민연금 | 4.75% | 총 9.5% |
| 건강보험 | 3.595% | 총 7.19% |
| 장기요양 | 약 0.4724% | 총 0.9448% (스키마 컬럼 없음) |
| 고용보험 | 0.9% | 실업급여분 |
| 산재 | 0% (사업주 100%) | 공제 제외 |
| 최저임금 | 시급 10,320원 | 월 2,156,880원(주40h) (스키마 컬럼 없음) |

출처: nodong.kr 4대보험 계산기, 4insure.or.kr(4대사회보험), brunch/hrsideteam 2026 요율 정리. **공식 공단 고시로 최종 확인 필요.**

---

## 5. Supabase 클라우드 — (이미 프로젝트 존재)
키가 `.env.local`에 있으니 프로젝트는 생성됨. 코드 배선은 가능. **단 클라우드 DB에 마이그레이션 적용은 운영 행위** → 사인오프 후 진행.
- [ ] 클라우드 Supabase에 마이그레이션(0001~0008) 적용 승인 (현재는 로컬 PG로 개발)
- [ ] `SUPABASE_URL`(백엔드용) 값 확인 — `NEXT_PUBLIC_SUPABASE_URL`과 동일

## 6. GCP 프로젝트 ID — 배포 단계(M5/M6)
GCP 배포는 Phase 1의 **배포 마일스톤(M5 출시게이트/M6 파일럿)** 범위 — *지금 개발 단계엔 불필요*. 실 배포 착수 시 프로젝트 ID 필요.
- [ ] (배포 시점) GCP 프로젝트 생성 + 프로젝트 ID

## 10. UI/UX 피드백 — 전달 대기
- [ ] 받으신 UI/UX 의견 전달 → web 표면 설계 반영

## 11. 에이전트 층 migration (PLAN_44/45) — 결정·승인 대기

**배경**: 2026-08-14 PLAN_44로 기존 에이전트 실행 층을 제거했다(src 19파일 8,101 LOC, 총 -18,090줄).
존치 골격(ToolPolicyGateway·approval/outbox 원자성·RLS·checkpointer·durable budget)은 무손상이다.
도너 이식은 PLAN_45가 소유한다.

### 11.1 제품 결정 — 소프트메모리 3갈래 (PLAN_45 입력)
"에이전트가 점주의 말투·형식 취향을 학습해 다음 대화에 반영한다"는 기능의 존폐다.
생성 경로가 `propose → approve` 하나뿐이라 **쓰기를 빼면 읽을 데이터가 영원히 0건**이다.

- [ ] (a) **전량 이식** — 도너가 인수 시험 **29건**을 통과해야 한다(propose-only fail-safe·동의근거·
      tenant+user RLS·tombstone·crash window 재생·비권위 분리 4중 강제)
- [ ] (b) **폐기** — 엔드포인트 5개 + 1,809 LOC가 사라진다. 코드는 이미 제거됨(재구현 안 함)
- [ ] (c) **생성경로 단순화** — 사용자 직접 설정으로 바꾸면 ~11건만 남는다.
      대신 "알아서 학습한다"는 제품 가치는 사라지고 설정 화면이 된다

### 11.2 제품 결정 — model replay 존폐 (PLAN_45 입력)
- [ ] 유지 / 폐기 — 판단 재료는 `PLAN_45 §7`

### 11.3 실행 승인 — DB 스키마 처분 (파괴적)
**현재 방침 = (a) 보존.** 아무것도 지우지 않았다. 아래는 재개 시에만 필요하다.

로컬 개발 DB 실측(2026-08-14): 에이전트 계열 테이블 **전부 0행**
(`agent_soft_memories`·`agent_soft_memory_events`·`agent_tool_authorizations`·`agent_trace_baselines`·
`agent_trajectory_events`·`deep_agent_job_events`·`deep_agent_jobs`·`deep_agent_results`·
`inner_model_results`). 예외: `soft_memory_retention_health` 2행(테스트 잔여).
⚠️ **production 행 수는 미확인** — drop 판단 전 반드시 확인해야 한다.

- [ ] production 행 수 확인 후 drop 여부 결정 (기본값 보존 유지 시 불필요)
- 🚫 **`deep_agent_jobs`는 drop 불가** — `0060_f06_dossier_cases.sql`의 하드 FK와 상태 제약이 막는다.
      F06 dossier 기능이 이 테이블 행의 존재를 전제한다

### 11.4 실키 스모크 — DeepSeek
provider를 NVIDIA에서 DeepSeek로 전환했다(`deepseek-chat`). 코딩 에이전트가 대신할 수 없다.
- [ ] `DEEPSEEK_API_KEY` 발급 → env 설정 → `python scripts/smoke_model_providers.py` 1회 실행

### 11.5 기능 일시 중단 고지
- **F06 dossier(MON-03 케이스)** — `deep_agent_jobs` 행 생성 코드가 제거돼 PLAN_45 배선까지 멈춘다
- **`/tick`** — 엔드포인트와 인증·drain 가드는 존치하나 `tick_runner` 미구성이라 **503 fail-close**

### 11.6 🔴 C1 설계 분기 — 승인이 어디서 일어나는가 (PLAN_45 Phase 3 착수 조건)

도너의 집행 승인은 **에이전트 대화 안의 LangGraph 인터럽트**이고, Store OS의 승인은
**`/v1/approvals` 검토함 + `approval_requests` 행**이다. 둘 다 유효하지만 **점주가 승인
버튼을 누르는 위치가 다르다.** 코드가 아니라 제품 표면 결정이라 개발이 임의로 못 고른다.

- [ ] **(A) 대화 내 승인** — 도너 UX 유지. 구현량 작음. 단 승인 표면이 대화와 검토함으로 **이원화**
- [ ] **(B) 검토함 승인** — 기존 제품 표면 유지. 크로스 tick durable resume까지 얻음. 도너 tool 흐름 재작성 필요

판단 근거: 이미 만든 `/v1/approvals` 검토함과 PLAN_23 대시보드 승인 목록이 어느 쪽을 전제하는가.
상세 비교표는 `docs/plans/PLAN_45_donor_transplant.md` §3.1.

> 어느 쪽을 고르든 공통 불변식은 지킨다 — 도너가 준 `store_id` 무시(권위는 frozen identity),
> action/detail을 frozen payload로 해시 고정, 단회 nonce, 직접 외부 발신 0.
