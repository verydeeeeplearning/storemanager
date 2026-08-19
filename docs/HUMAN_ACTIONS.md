# HUMAN_ACTIONS — 사람이 해야 할 일 (코드로 못 푸는 것)

> 코딩 에이전트가 진행할 수 없는 외부 계정·법무·정책·결정 항목. 각 항목 완료 시 체크하고
> 관련 PLAN/레지스터에 반영한다. 코드 작업은 이 입력이 오면 이어서 진행한다.
> 최종 갱신: **2026-08-19**.
>
> ⚠️ 이 줄은 2026-08-19 까지 `2026-06-25` 라고 적혀 있었다 — 본문은 08-16 까지 갱신돼
> 있었는데 헤더만 두 달 낡아, 읽는 사람이 **문서 전체를 낡은 것으로 오해**하기 쉬웠다.
>
> 🔴 **GCP 배포를 이어받았다면 `docs/operations/HANDOFF_20260819_GCP배포.md` 를 먼저 읽어라.**
> 이 문서에 없는 차단 2건(git 에 커밋된 실 시크릿 · 인입 워커 Cloud Run Job 부재)이 거기 있다.

---

## ✅ 이미 완료
- LAB-01 W0.5 노무사법 검토 (2026-06-25) — 파일럿 노출 게이트 해제
- Supabase 키 / OpenAI 키 / ~~LangSmith 키~~(2026-08-15 제거 — 싱크=self-host Langfuse) / Discord webhook / 법제처(LAW_OC) → `.env.local` 입력됨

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
- [ ] (배포 시점) **관측 싱크 호스팅** — self-host Langfuse를 서울 리전에 올린다(PLAN_34 A.13).
      ⚠️ **로컬은 이미 끝났다** — `deploy/local/langfuse/compose.yaml`로 기동·실 span 관통 검증 완료(2026-08-16).
      사람이 필요한 것은 *Langfuse 자체*가 아니라 **Cloud Run이 닿을 수 있는 주소**다
      (Cloud Run에서 `localhost:3001`은 그 컨테이너 자신이다). 최소 형태 = GCE VM 1대에 같은 compose.
      → 주소가 생기면 `OTEL_EXPORTER_OTLP_ENDPOINT` + `LANGFUSE_PUBLIC_KEY`/`SECRET_KEY` + **`STOREOS_TRACE_SINK_HOSTS`**(그 주소의 호스트)를 주입한다(코드 변경 0).
      🔒 **allowlist 는 선택이 아니다** — prod 에서 미설정이면 조립이 실패한다(PLAN_51 P0.3).
- [ ] (배포 시점) **Langfuse 콘솔 접근을 개발팀으로 제한** — D-5 결정(2026-08-17).
      전 tenant span 이 한 프로젝트에 앉고 프로젝트 RBAC 은 **EE 기능이라 코드로 강제할 레버가 없다.**
      그래서 이것은 운영 통제다: 계정 발급·회수 대상은 **이 앱을 만든 개발자**뿐이다.
      ⚠️ 접근자가 좁아도 **나가는 내용은 계속 좁게** 유지한다(`actor_id` 미노출·`payload_ref` 해싱).
      ⬜ 미결: 보존 기간(D-6)·파기 요청 응답(D-7). 둘 다 PLAN_51 Phase 5 착수 전에 필요하다.
      이전 문구는 env 3개면 된다고 적었는데, 그때는 목적지를 검증하는 코드가 없어서
      `cloud.langfuse.com` 오타 하나로 국외 SaaS 로 트레이스가 나갈 수 있었다.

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

### 11.2a 제품 결정 — capability가 무엇을 하라고 지시받는가 (mon03 결정됨 2026-08-14)

**✅ mon03 착수 결정(2026-08-14)** — `/tick`에 연결됐고 `driver_kind: "agent"`를 보고한다.
지시문은 `src/infrastructure/agents/instructions.py` 한 곳에 있다(문구 수정은 여기만).

⚠️ **문구를 바꾸면 prompt 아티팩트 버전을 올려야 한다** — `RuntimeIdentity.prompt_version`이
run에 고정되므로, 같은 버전으로 다른 지시를 보내면 eval·replay가 두 run을 구별하지 못한다.

삭제된 capability 그래프와 도너 엔진은 결정 방식이 다르다:

| | 결정 근거 | 성격 |
|---|---|---|
| 삭제된 capability 그래프 | 센서가 준 **구조화된 관측** | 결정론 룰엔진 |
| 도너 deep agent | **자유 텍스트 지시** + ReAct | 모델 주도 |

- [x] **MON-03**(지원금 모니터링) — 자유 텍스트 ReAct. 카탈로그가 이미 deep agent 계약
      (`bounded_inner_agent`·`async_deep_agent`)을 선언한 유일한 capability라 계약 변경 없이 연결
- [ ] **EXE-01 · PEO-01 · PEO-02** — 현재 `outer_graph`·`typed_model`만 선언. 전환하려면
      capability 계약을 먼저 바꿔야 한다(포트 변경 = 단일 PR 동기화)
- [ ] 🔴 **LAB-01** — 위와 같고, 추가로 **노무사 Ed25519 검수 대상이 결정론 룰에서 모델
      출력으로 바뀐다**. 기존 서명이 덮지 않으므로 재검수 없이 전환 금지
- ~~MON-02~~ — agent-run 대상이 아니다(`decision_modes=("deterministic",)`, 테스트가 고정)

코드는 `instruction_for`를 **주입 필수**로 두고 매핑 없는 capability를 fail-closed 한다.
기본 프롬프트를 두면 "무엇을 하라고 했는지 아무도 모르는" 실행이 실 tenant run으로 나간다.
**코딩 에이전트가 이 값을 대신 정하지 않는다.**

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

### 11.4 ✅ 실키 스모크 — DeepSeek (해소 2026-08-16)
provider를 NVIDIA에서 DeepSeek로 전환했다.
⚠️ 아래 스모크 기록의 `deepseek-chat` 은 **당시 모델명**이다. 2026-08-19 에 정식 ID
`deepseek-v4-flash` 로 교체됐고 `deepseek-chat`·`deepseek-reasoner` 는 레거시 별칭이다
(둘 다 v4-flash 로 해소된다 — 실측). 저장된 테넌트 정책은 마이그레이션 `0085` 가 옮긴다.
- [x] `DEEPSEEK_API_KEY` 발급 → env 설정 (사람, 완료)
- [x] 스모크 1회 실행 — **PASS**: `MODEL_PROVIDER_SMOKE_PASS model=deepseek-chat tokens=10 dimension=1536`

> 🚨 **여기 적혀 있던 명령이 작동하지 않았다**(2026-08-16 발견). `python scripts/smoke_model_providers.py`는
> `ModuleNotFoundError: No module named 'src'`로 죽었다 — `python scripts/foo.py`는 `sys.path[0]`을
> repo 루트가 아니라 `scripts/`로 잡는데, `src`를 import하는 형제 스크립트 6개 중 **이 파일만**
> ROOT 삽입이 빠져 있었다. 배포 롤아웃 게이트가 실행 불가 상태였다는 뜻이다.
> 아무도 못 본 이유: 호출처 3곳이 전부 여기 도달하기 전에 멈춰 있었다(CI는 secrets 단계에서 먼저 실패,
> 배포는 사인오프 전, 사람은 이 문서의 깨진 명령을 받았다). 회귀는
> `test/harness/test_scripts_are_runnable.py`가 막는다.
> 실행은 `uv run --env-file .env python scripts/smoke_model_providers.py`.

### 11.5 기능 일시 중단 고지
- **F06 dossier(MON-03 케이스)** — `deep_agent_jobs` 행 생성 코드가 제거돼 PLAN_45 배선까지 멈춘다
- ~~**`/tick` 503**~~ — ✅ 해소(2026-08-14, PLAN_45 Phase 3.3). state DSN이 있으면 도너 에이전트
  driver가 조립돼 `driver_kind: "agent"`를 보고한다. 단 **지시 매핑은 mon03뿐**이며
  나머지 capability는 모델에 닿기 전에 fail-closed 한다(§11.2a)

### 11.6 ~~C1 설계 분기~~ — ✅ **결정 불요** (2026-08-14 철회)

승인 위치를 사람 결정으로 올렸다가 **골격을 다시 읽고 철회한다.** 코드가 이미 정하고 있었다.

`approval_reader.py`의 **INV-3**: `approval_requests.status`를 tri-state resume 신호로 매핑해
런타임을 재개한다(approved→yes, rejected→no, 그 외→interrupt 보존). 즉 **승인 표면은
`/v1/approvals`이고 재개는 그 결정을 읽는다** — 이미 구축·검증된 권위 모델이다.

"대화 내 승인"을 택하면 INV-3·`graph_resumes` FK·RESUMING↔WAITING 바운스 차단·
승인↔outbox 원자성 9건을 전부 버려야 한다. 선택지가 아니라 회귀다.

→ **사람 결정 불요.** 도너 LangGraph 인터럽트는 버리지 않고 **park 신호**로 쓴다.
상세는 `PLAN_45 §3.1`.
