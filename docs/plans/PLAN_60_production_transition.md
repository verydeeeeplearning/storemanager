# PLAN_60 — 실서비스 전환 (시연 → 프로덕션)

| 항목 | 내용 |
|---|---|
| 문서 | 시연 이후 실서비스 진입까지의 **순서·게이트·종착점**을 소유하는 오버레이 |
| 상태 | Accepted. **P0~P4·P6·P7 실행 완료 · P5 는 `PLAN_58` 소유** (2026-09-05 정정) |
| 작성 | 2026-08-27 |
| 근거 | `docs/audits/DIAGNOSIS_20260827_실서비스_전환.md` (7 subagent 독립 진단 + 작성자 기계 대조 + 시연 후 §13.2) |
| 선행 | PLAN_54 M0~M5 (업무 9묶음 완결, 대부분 Exit 충족) |
| 종착점 | **코드·배선 완결** — 외부 게이트가 열리면 즉시 뜨는 상태 (사용자 결정, 아래 §0.1) |

> 🔒 **이 문서는 메커니즘을 소유하지 않는다.** 선례는 PLAN_34·PLAN_54 의 thin overlay 형태다.
> 여기가 소유하는 것은 넷뿐: ① **Phase 순서와 그 근거(의존 그래프)** ② **각 Phase 의 Exit**
> ③ **병렬 게이트 트랙** ④ **종착점의 조작적 정의**. RED/GREEN 파일 경로는 각 Phase 착수
> 시 owner plan 의 새 `## Phase N` 으로 이관하고 여기에는 인덱스만 남긴다.

---

## 0. 전제

### 0.1 사용자 결정 (2026-08-27)

| # | 결정 | 원문 |
|---|---|---|
| **U1** | 구현 우선순위 없음 — 순서대로 | *"구현의 우선순위는 없어 그냥 순서대로 진행하면 되"* |
| **U2** | 기획된 **모든** 기능을 production level. 기능은 더 추가될 예정 | *"기획 된 모든 기능을 production level 로 구현하는게 중요해"* |
| **U3** | AI Agent 는 되도록 **쓰기 도구 호출까지** | *"AI Agent는 되도록 쓰기 도구 호출까지 할 예정이야"* |
| **U4** | 종착점 = **코드·배선 완결** (게이트 열리면 즉시 뜨는 상태) | GCP 미준비 — B그룹은 병렬 트랙 |
| **U5** | 청솔로9 = **실고객**. 현 디자인 유지 (⚫ 2026-09-14 전제 소멸, §0.2 표 아래 기록) | 역할별 화면 구분·커스터마이징은 **후속** |
| **U6** | **카카오 기능 제외** | |
| **U7** | 지원사업은 **자동 제출만 제외** — 기능 유지 | 사람이 `manual-submission` 으로 낸다 |
| **U8** | 알림은 **앱 안 알림함만** | 외부 채널(SMS·이메일·푸시) 없음 |

🔴 **U1 이 이 문서의 형태를 정한다.** 우선순위가 없으므로 순서는 **의존관계가 정한다** —
"무엇이 더 중요한가" 가 아니라 "**무엇이 없으면 다음이 검증 불가능한가**" 로 줄을 세운다.

### 0.2 결정이 진단을 바꾼 자리

> 🔒 진단서를 지우지 않는다. 무엇이 언제 왜 바뀌었는지가 다음 사람에게 필요하다.

| 진단 항목 | 초판 판정 | U-결정 후 |
|---|---|---|
| **A9** 알림 도달 | 🟡 *"갭이 아니다"* (§13.2 P16) — 알림함은 브리핑을 재단한 뷰이고, 별도 알림 저장소를 안 만든 것은 **중복 금지 원칙의 의도적 설계**(`web/lib/notification-inbox.ts:1-20`) | 🔴 **갭이다** (U8). 외부 채널을 전부 뺐으므로 in-app 이 **유일한 도달 경로**인데 `notification_deliveries` 를 읽는 곳이 `web/` 에 **0건** |
| **A′3** 브랜드 되돌림 | 🟡 Q2 종속 — 텍스트 7곳 + 로고 + 색상·형태 토큰 + 짝 테스트 | ⚫ **삭제** (U5). 청솔로9 디자인이 제품 디자인이다 (⚫ 2026-09-14 전제 소멸, 되돌림 수행, 표 아래 기록) |
| **D4** 카카오 심사 | 🟡 게이트 | ⚫ **소멸** (U6) |
| **`commit_grant`** | 🟡 어느 capability 에도 미배정 (**우연**) | 🔒 **의도로 고정해야 한다** (U7). 현재 `test/` 에 `commit_grant` 참조 **0건** — 누가 카탈로그에 넣어도 조용히 통과한다 |
| **§12.2** 5영역 | 🟡 범위 판단 대기 | ⏭ **후속 트랙** (U4 — 종착점이 코드·배선이므로 운영 영역은 이 계획 밖) |

> 🔴 **2026-09-14 청솔로9 프로젝트 종료로 U5 의 전제가 사라졌다.** 청솔로9 대표자가 비용과 리스크를 이유로
> 프로젝트를 중단했다. 따라서 사용자 요청에 따라 2026-09-14 에 A′3 브랜드 되돌림(이름, 로고, 색상·형태 토큰,
> 짝 테스트)을 수행했다. 다만 되돌린 값 일부는 병합 전 값의 복원이 아니라, 설계브리프와 대비 기준을 함께
> 만족하도록 새로 정한 값이다(`--brand-dark`, `--paper`, 버튼·카드 라운드, 로그인 제목). 이어서 2026-09-15 에
> 사용자는 '청솔로의 디자인만 제거하는거지 그 외 나머지는 Customizable하게 되어있으면 나중에 B2B고객에게 씌울
> 수 있지 않을까 싶어' 라고 답했다. 이에 따라 시연 스위트와 시연 시드는 삭제하지 않고, 고객사 이름만 제거한
> 중립 형태로 유지한다. 시드 파일은 `seed_franchise_demo.py` 로 이름을 바꿨고, 이 문서와 다른 계획서에 남은
> 옛 이름 `seed_cheongsolro9_demo.py` 는 새 파일을 가리킨다. 고객사 미팅 기록 `docs/biz/청솔로9_미팅_20260822/`
> 는 삭제했으며, 원문은 커밋 `4a171237` 에 있다.

### 0.3 착수 시점 실측 (2026-08-27)

| 항목 | 값 | 출처 |
|---|---|---|
| pytest | **5,242 passed · 23 skipped · 0 failed** (25:33, `PYTEST_EXIT=0`) | 진단 §13.2 P1 |
| 웹 typecheck / vitest / node --test | exit 0 / **2,074 passed** / 7 passed | §13.2 P17 |
| `e2e:test` | **133/213 무사고 진행 중 중단** — 재실행 필요 | §13.2 |
| **CI 마지막 실행** | 🔴 **2026-08-21** (6일 전). 이후 커밋에 CI **0회** | `gh run list` |
| `origin/main` 대비 | **137 커밋 앞섬** · 1 커밋 뒤처짐. PR #36 은 MERGED(닫힘) | `git rev-list` |
| 활성 RED (`awaiting_impl`) | **0** | `TESTING.md` |

---

## 1. 종착점의 조작적 정의

U4 의 *"게이트 열리면 즉시 뜨는 상태"* 는 **주장이지 측정이 아니다.** 이 계획은 그것을
다음 셋으로 조작화한다 — 셋을 전부 만족해야 완료다.

| # | 조건 | 어떻게 재나 |
|---|---|---|
| **T1** | `APP_ENV=prod` + C그룹 시크릿을 **더미 값**으로 채우면 프로세스가 뜨고 `/healthz` 가 200 | 실제 부팅. 지금은 **두 지점에서 죽는다**(§2 P1) |
| **T2** | 외부 자원(MCP·샌드박스·kp-db·Langfuse)이 **없을 때의 동작이 선언돼 있다** — 조용한 fail-open 도, 전체 기동 실패도 아닌 **명시된 상태** | 부재 조건마다 테스트 1건. `readiness` 마커 |
| **T3** | 각 게이트에 대해 *"이것이 열리면 무엇이 자동으로 살아나는가"* 가 **센서로 등재**돼 있다 | `assert callers == []` 형태 + 실패 메시지가 다음 단계를 지목 ([[register-gaps-as-sensors]]) |

🔒 **T3 이 이 계획의 핵심 산출물이다.** 게이트가 열리는 날 *"그래서 뭘 해야 하지"* 를
사람 기억에 맡기면, 6개월 뒤 그 지식은 없다. 공백을 **문서가 아니라 테스트로** 적는다.

⚠️ **T1 의 더미 값은 "동작한다" 를 뜻하지 않는다.** 더미로 뜨는 것은 *조립이 성립한다* 는
뜻이고, 실제 동작은 실 값 + 실 자원이 필요하다. 이 구별을 흐리면 이 레포가 이미 겪은
[[wiring-exists-vs-wiring-runs]] 가 된다.

---

## 2. Phase 순서와 그 근거

**U1(우선순위 없음)이므로 순서는 의존관계가 정한다.** 각 화살표는 "앞이 없으면 뒤를
**검증할 수 없다**" 는 뜻이지 "앞이 더 중요하다" 가 아니다.

```
P0 기준선 ──┬─→ P1 프로세스가 뜬다 ──→ P2 에이전트가 한 번 돈다 ──→ P3 쓰기 개방
            │                                    │
            │                                    └─→ P4 알림이 닿는다
            └─────────────────────────────────→ P5 LLM 실답변
                                                 P6 기능 완결 (P0 만 선행)
                                                 P7 종착점 고정 (전부 선행)
```

| Phase | 왜 이 자리인가 |
|---|---|
| **P0** | CI 가 6일째 안 돈다. **이후 모든 Phase 의 초록이 "내 기계에서" 라는 진술만 된다** |
| **P1** | 프로세스가 안 뜨면 P2~P6 의 어떤 것도 프로덕션에서 검증 불가 |
| **P2** | 쓰기(P3)를 열기 전에 **읽기 경로 한 바퀴**가 돌아야 한다. 안 돌면 쓰기 결함이 트리거 결함과 구별 안 됨 |
| **P3** | U3 의 본체 |
| **P4** | 에이전트가 알림을 **만든 뒤에야** 그것이 안 닿는 것을 실증할 수 있다 (P2 선행) |
| **P5** | LLM 답변은 도구 결과를 인용한다 — 도구가 빈 결과를 주면 (P2 의 A7) 검증이 무의미 |
| **P6** | 기능 완결은 에이전트와 독립. P0 만 선행 — **P1~P5 와 병렬 가능** |
| **P7** | §1 의 T1·T2·T3 를 센서로 고정. 전부 선행 |

---

## 3. Phase 상세

> 각 Phase 는 **RED → GREEN → REFACTOR**. 품질게이트는 `docs/HARNESS_PROTOCOL.md §7`.
> 🔴 **Phase 마다 전체 pytest 를 돌리지 않는다** (사용자 지시 2026-08-22). 국소 실행 +
> 계약 변경 시 전체 + 묶음 종료 시 전체 한 번.

### P0 — 기준선을 초록으로 만든다

**Goal**: 이후 모든 Phase 의 초록이 **CI 에서** 증명된다. 결정 U5~U8 을 코드로 고정한다.
**Status**: 🔵 6/8 Complete (2026-08-27) — 잔여 P0.5·Exit4

#### RED
- [x] **P0.1** 카카오 미사용 센서 — `test/harness/test_excluded_scope.py` (신규 — U6·U7 을 한 파일에)
  - `outbox` 채널 상수에 `kakao_alimtalk`·`kakao` 가 있으나 **production 발송 경로가 0건**임을 단언
  - 양성 대조: 발송 코드를 심으면 빨개지는가
  - 🔒 상수를 **지우지 않는다** — `incident_contact.KAKAO`·`ReviewPlatform` 은 *연락 수단*·*리뷰 플랫폼* 어휘이지 발송 채널이 아니다 ([[one-field-two-questions]])
- [x] **P0.2** `commit_grant` 영구 미배정 센서 — 같은 파일
  - 어느 capability 의 `tool_names` 에도 없음을 단언. 실패 메시지에 U7 근거를 적는다
  - ⚠️ 현재 `test/` 참조 **0건** — 지금은 우연이고, 이 테스트가 그것을 **의도로** 바꾼다
- [x] **P0.3** A11 실명 센서 수정의 RED — `test/unit/api/test_app_hardening.py`
  - 현행이 `app.routes`(32개, `_IncludedRouter` 21개는 `.path` 없음)를 보아 **openapi 195 경로 중 188 에 눈이 멀었다**(96%)
  - 금지 접두사 라우트를 **일부러 마운트**해서 현행이 못 잡는 것을 먼저 보인다

#### GREEN
- [x] **P0.4** A11 수정 — `app.openapi()["paths"]` 로 전환 ([[grep-shaped-conclusions]] 정본)
- [x] **P0.5** CI 재부착 — **PR #37 열림**(draft · `demo/cheongsolro9 → main`)
  - PR #36 은 MERGED 로 닫혔고 워크플로는 `on: pull_request` 라 지금 아무것도 안 돈다
  - 🔒 U5 로 브랜드 되돌림이 사라졌으므로 **머지 자체가 목표가 되어도 무방**하다. draft 로 여는 이유는 CI 부착이 먼저이기 때문
  - ⚠️ **첫 실행은 빨갈 가능성이 높고 그것이 이 작업의 산출물이다** (137 커밋 미검증)
  - 🔴 **실행 결과(2026-08-29): 4개 체크 전부 빨강인데, 그것은 "실패" 가 아니라 "안 돌았다" 다.**
    `e2e`·`web-quality`·`quality`·`pytest` 가 **1~3초** 만에 끝났고 잡 상세의 `steps` 가
    **빈 배열**이다. GitHub 주석: *"The job was not started because recent account payments
    have failed or your spending limit needs to be increased."*
    ⚠️ **코드로 고칠 수 있는 것이 아니다** — 어떤 커밋도 이 잡을 시작시키지 못한다.
    Actions 분 2,000/2,000 소진(2026-09-01 초기화)이며, 사용자가 한도를 올리거나 초기화를
    기다려야 한다. 🔒 빨간 X 가 *"검증 실패"* 로 읽히는 정확한 형태다
    ([[red-gate-hides-defects]]) — **부착은 됐고 실행이 막혔다**를 구별해 적는다.
- [x] **P0.6** `web/.next-broken/` 삭제 — 3.2GB · **미추적 확인됨**(`git ls-files` 0건)
- [x] **P0.7** `playwright.capture.config.ts` 삭제 — 죽은 복제본 (진단 §8.3)
- [x] **P0.8** `_TERMINAL` frozenset 단일출처화 — `api:27` · `agents:94` 두 벌 (진단 §13.1)

#### Exit (측정 가능)
1. 🔴 **CI 가 이 브랜치에서 초록 1회** — **차단됨: 코드가 아니라 GitHub 결제다** (실측 2026-08-29)

   ```
   The job was not started because recent account payments have failed or your
   spending limit needs to be increased. Please check the 'Billing & plans' section
   ```

   ⚠️ **증상이 원인을 전혀 안 닮는다.** `gh run list` 에는 그냥 `failure` 로 보이고, 두
   워크플로가 **2초 만에** 끝난다(`quality` 2s · `pytest` 2s). 스텝이 **하나도 없이**
   실패하므로 `--log-failed` 도 비어 있다 — 로그만 보면 아무 일도 일어나지 않은 것 같다.
   진짜 메시지는 **check-run annotation** 에만 있다:

   ```bash
   gh api "repos/<owner>/<repo>/check-runs/<job_id>/annotations"
   ```

   🔴 그래서 **2026-08-29 의 push 세 건(`e199096`·`af9d67e`·`9a5edab`)은 한 번도 실행되지
   않았다.** 마지막으로 실제 실행된 것은 `9953576`(실패 — 그 원인은 아래 정정 5 에서
   고쳤으나 **아직 CI 로 확인되지 않았다**).

   🔴 **정정 (2026-08-29, 사용자 확인) — 원인은 결제 실패가 아니라 `Actions 분 소진`이다.**

   ```
   2,000 min used / 2,000 min included   (100% · 2026-09-01 리셋)
   ```

   ⚠️ 나는 저 문구(*"recent account payments have failed **or** your spending limit needs
   to be increased"*)를 보고 **앞쪽 절**로 읽었다. 실제로는 **뒤쪽 절**이었다 — 한 문장이
   서로 다른 두 상태를 같은 말로 보고하므로, 그 문구만으로는 어느 쪽인지 알 수 없다.
   확인처는 에러 메시지가 아니라 **Billing 의 사용량 게이지**다.

   🔒 **그래서 이 차단은 "사람이 결제를 고치면 풀린다" 가 아니라 "9월 1일에 저절로
   풀린다"** 다. 성격이 다르다 — 지금 할 일은 결제 문의가 아니라 **로컬 게이트를 CI 만큼
   촘촘하게 유지하는 것**이다.

   ##### 남은 4일간의 작업 규칙 (2026-08-29 ~ 09-01)

   | | |
   |---|---|
   | 게이트 | **로컬이 유일하다.** push 해도 워크플로가 실행되지 않는다 |
   | 커밋 | 계속한다 — `git commit` 은 분을 쓰지 않는다 |
   | 🔒 금지 | 돌지 않은 CI 를 근거로 *"통과했다"* 를 적는 것. 지금 초록은 전부 **이 기계에 대한 진술**이다([[ambient-state-makes-local-green-lie]]) |
   | 🥇 보완 | 웹을 만졌으면 `typecheck` + `web test:unit` + `e2e:test` **셋 다**, 백엔드를 만졌으면 영향 디렉터리 + `test/harness` 전체 |

   그전까지 이 브랜치의 모든 초록은 *"내 기계에서"* 라는 진술이다 — P0 이 없애려던 바로
   그 상태이고, **9월 1일까지는 그 상태를 벗어날 방법이 없다**
   ([[github-free-tier-silent-walls]] · [[ambient-state-makes-local-green-lie]]).

##### 🔴 정정 5 — `test_prod_assembly.py` 가 **Windows 경로를 박아 뒀다** (2026-08-29)

`_PY = _ROOT / ".venv" / "Scripts" / "python.exe"` 로 서브프로세스 인터프리터를 지어냈다.
Linux 러너에는 그 경로가 없어(`bin/`) `9953576` 의 CI 가 통째로 빨갰다 — **로컬은 초록**
이었다. `sys.executable` 로 고쳤다.

그리고 같은 커밋에서 `readiness_manifest.json` 에 탐침 5건이 **빠져 있었다.**
`test/readiness/test_prod_assembly.py` 만 좁게 돌려서, **같은 디렉터리**의
`test_readiness_manifest.py` 가 그것을 세고 있다는 것을 놓쳤다
([[narrow-test-runs-hide-broken-doubles]]).

🥇 등재하며 `release_claim_allowed` 를 갈랐다 — 결제 **공백 등재**는 *"조립이 실패한다"*
를 단언하므로 **초록이 곧 미준비**다. 그것을 release claim 으로 세면 게이트가 자기 반대를
증거로 쓴다.
2. P0.1~P0.3 **각각 뮤테이션 1회로 발화** (심은 뒤 빨강, 원복 후 초록, `git diff` 로 원복 확인)
3. `du -sh web/` 가 3.2GB 감소
4. `e2e:test` 재실행 **213/213** (중단된 P5 항목 소화)

#### 품질게이트
`ruff check src test` · `ruff format --check` · `pytest test/harness test/unit/api` · 미러 동기화

---

#### ✅ P0 실행 기록 (2026-08-27)

| 항목 | 결과 | 증거 |
|---|---|---|
| **P0.1** 카카오 미사용 센서 | ✅ `test/harness/test_excluded_scope.py` 2건 | 뮤테이션 2/2 CAUGHT (send 구현 · 가드를 raise 뒤로) |
| **P0.2** `commit_grant` 미배정 센서 | ✅ 같은 파일 3건(양성 대조 포함) | 뮤테이션 2/2 CAUGHT (mon03 에 배정 · 카탈로그 비우기) |
| **P0.3·P0.4** A11 실명 센서 | ✅ `test/unit/api/test_app_hardening.py` — `app.openapi()` + 라우터 재귀 **합집합** | 🥇 같은 뮤테이션에 **새 센서 CAUGHT · 옛 로직 MISSED** |
| **P0.6** `web/.next-broken/` | ✅ 삭제 — **3.45 GB · 32,415 항목** | 가드 스크립트(경로·미추적·Next 표지 3중 확인) |
| **P0.7** `playwright.capture.config.ts` | ✅ 삭제 — 단, **이관 누락 1건을 먼저 복구**(아래) | `--list` 15 tests 정상 |
| **P0.8** `_TERMINAL` 단일출처 | ✅ `src/domain/value_objects/deep_agent_job_state.py` 신설 | 뮤테이션 3/3 CAUGHT |
| 품질게이트 | ✅ `ruff check` · `ruff format --check` 통과 · `test/{harness,unit/api,unit/domain}` **1,271 passed** | |
| **P0.5** CI draft PR | ✅ **PR #37 (draft)** — 커밋 `f1e2f28` push 후 CI 부착 확인 | `e2e`·`backend-tests` 둘 다 기동(6일 만) — **결과는 Exit 1 로 판정** |
| **Exit 4** `e2e:test` | ✅ **213 passed** (`E2E_EXIT=0`, 1.4m) | 첫 실행 212/1 → 센서 수정 후 전량 통과(정정 4) |

##### 🔴 정정 4 — `e2e:test` 가 **화면 아래 조작 요소를 한 번도 검사하지 않았다**

Exit 4 를 실행하니 **212 passed · 1 failed** 이었다 — `/onboarding` 의 "구독 해지" 가
*"눌러도 아무것도 변하지 않는다"* 로 잡혔다(`e2e/tests/interaction-states.spec.ts`,
PLAN_59 Phase 3 이 만든 센서).

**제품 결함이 아니었다.** Playwright 가 남긴 스크린샷이 결정적이다 — 뷰포트 720px 인데
그 버튼은 **화면 밖**(y≈710)에 있었다. 센서가 `scrollIntoViewIfNeeded()` 없이
`boundingBox()` 좌표로 `mouse.move` 를 하므로 **창 밖에 떨어져 `:active` 가 발생하지
않았고**, 그것이 *"눌러도 안 변한다"* 로 보고됐다. `filter: brightness(.94)` 규칙은
`globals.css:486` 에 정상적으로 있었다(경합 규칙 0건 확인).

🥇 **그런데 오탐보다 그 반대편이 중요하다.** 스크롤하지 않는 동안 **화면 아래의 모든
조작 요소는 "통과" 가 아니라 "검사된 적 없음"** 이었다(`[[red-gate-hides-defects]]`).
`scrollIntoViewIfNeeded()` 를 넣고 다시 돌리니 8 passed — 새로 닿게 된 요소들은 전부
정상이었다. 수정 전 빨강 → 수정 후 초록이므로 **수정이 실제로 측정 대상을 바꿨다.**

⚠️ **아직 남은 조용한 상한 하나**: 같은 센서가 `Math.min(count, 6)` 으로 라우트당 **처음
6개**만 잰다. 근거 주석이 없어 *"전부 검사한다"* 로 읽힌다. PLAN_59 의 설계이므로 여기서
바꾸지 않고 **P6.7(센서 잔여 검토)에 넘긴다** — 상한 자체보다 *"몇 개가 빠지는지 말하지
않는 것"* 이 문제다.

🔒 **그리고 `pnpm run e2e:test` 는 단독으로 안 돈다.** 첫 실행이 `auth.setup` 에서
`E2E_USER_EMAIL`/`E2E_TEST_SECRET` 없다고 죽었고 **211 did not run** 이었다 — 그 211 은
통과가 아니다. AGENTS.md §A 가 이미 정본을 적어 두었다(대칭 로컬 값이라 그냥 정하면 된다):

```bash
E2E_MOCK=1 E2E_TEST_SECRET=local-only E2E_USER_EMAIL=e2e@local.test pnpm run e2e:test
```

⚠️ 그리고 그때 백그라운드 작업 알림이 **"exit code 0"** 이라고 보고했다 — 내가
`; echo "E2E_EXIT=$?"` 를 붙여 셸의 종료코드가 0 이 된 탓이다(`[[pipe-eats-the-exit-code]]`
의 사촌). 종료코드는 **명령 바로 뒤에서** 파일로 받는다.

##### 🔴 정정 1 — "카카오 제외 = 비용 0" 은 틀렸다 (§0.2)

진단서의 *"카카오 코드 표면 3파일"* 은 **파일명에 `kakao` 가 든 것**만 센 결과였다
(`[[grep-shaped-conclusions]]`). 실측하면:

| 층 | 상태 |
|---|---|
| 도메인 로직 | ✅ 있다 — `dispatch_kakao`(동의·템플릿·멱등) · `run_kakao_campaign`(quiet-hour·kill-switch) (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| 드라이버 | 🟡 **stub 둘** — `raise NotImplementedError` |
| **정책** | 🔴 **열려 있다** — `KAKAO_PILOT_TOPICS` 가 네 주제(`schedule_published`·`shift_reminder`·`attendance_decision`·`task_assigned`)를 개방 |
| API 계약 | ✅ `channel: Literal["app", "kakao_alimtalk"]` (근무표 승인 요청) |
| 웹 표면 | ✅ **노출** — `notification-preferences` `CHANNELS=['inapp','kakao']` 등 3곳 |

🥇 **U6 의 진짜 구현은 `KAKAO_PILOT_TOPICS` 를 비우는 것이다.** 정책 구조는 이미 옳게
서 있다 — 가드가 `raise` **앞**에 있고 상수 하나가 전부를 결정한다. 그리고 그러면
U8(앱 알림함만)도 같은 상수가 만족시킨다.

⚠️ **그런데 그 집합이 열려 있음을 단언하는 테스트가 10개 파일이고 그중 넷이
`test/security/` 다.** 웹 표면 셋도 딸려 있는데, 그중 둘(`ConsentSurface` ·
`CustomerReplyForm`)의 `kakao` 는 *"우리가 보내는 채널"* 이 아니라 **"고객이 쓴 채널"**
일 수 있다(`[[one-field-two-questions]]`) — 분류가 선행이다.

⇒ **P0 의 크기가 아니다.** 아래 **P0.9** 로 등재한다. P0 에서는 *"발송 경로가 없다"* 만
   센서로 고정했다 — *"정책이 닫혔다"* 와는 **다른 문장**이고, 섞으면 안 한 일을 한 것으로
   읽게 된다.

##### 🔴 정정 2 — `playwright.capture.config.ts` 는 죽은 복제본이 **맞았지만**

진단 §8.3 판정(삭제 안전)은 옳았다. `playwright.demo.config.ts:107` 에 `capture`
프로젝트가 이미 있고 `pnpm run e2e:demo:capture` 로 불린다.

**그러나 이관 때 `deviceScaleFactor: 2` 가 따라오지 않았다.** 구 설정의 주석이 그 이유를
적어 두고 있었다 — *"문서에 실릴 그림이라 넓게 잡는다."* 실측이 확인한다: 캡처 산출물
**30장이 전부 1440px 폭**이고, scale 2 였다면 2880 이어야 한다.

🔒 **그 손실은 어떤 센서도 못 잡는다** — 파일은 생기고 치수도 정상으로 보이며, 문서에
   실린 뒤 사람이 흐릿하다고 느낄 때에야 드러난다(`[[rendered-output-needs-human-eyes]]`).
   삭제 전에 옮겼고 근거를 주석으로 남겼다.

##### 🔴 정정 3 — P0.8 의 처방을 바꿨다

`_TERMINAL`(5개)을 도메인의 `RunStatus.TERMINAL_STATES`(9개)와 **합치지 않았다.**
전자는 `deep_agent_jobs`, 후자는 `graph_runs` 로 **다른 생애주기**다. outer run 에만 있는
`approval_rejected`·`policy_denied`·`model_blocked`·`policy_drift` 는 승인·정책 경계에서
나오고 job 에는 그 경계가 없다. 겹치는 어휘를 보고 하나로 접으면
`[[one-field-two-questions]]` 가 된다 — 새 테스트가 **둘이 다르다는 것까지** 단언한다.

⚠️ 그리고 `_FAILURE` 는 리터럴이 아니라 **여집합으로 파생**했다 — 새 종착이 생기면
자동으로 실패가 되고, 실패가 아니어야 하는 것만 이름을 적어 빼낸다
(`[[sync-list-cannot-count-itself]]`).

---

### P0.9 — 카카오 정책을 닫는다 (U6 의 진짜 구현)

**Goal**: `KAKAO_PILOT_TOPICS` 를 비우고, 그것에 딸린 테스트·웹 표면을 정리한다.
**Status**: ✅ **종료** (2026-08-29) — Exit ①②③ 전부 충족
**크기**: 테스트 10파일(보안 4) + 웹 표면 3곳 + 분류 판단 1건

- [x] **P0.9.1** 분류 완료 — **세 뜻**이었다(둘이 아니라)
- [x] **P0.9.2** `KAKAO_PILOT_TOPICS = frozenset()` + 근거 주석
- [x] **P0.9.3** 딸린 테스트 **3파일 7건** 을 반대 방향으로 다시 적었다(10파일이 아니었다)
- [x] **P0.9.4** 웹 선택지 내리기 + **BFF 쓰기 경로**까지
- [x] **Exit** ①②③ 전부 충족 (아래)

#### ✅ P0.9 실행 기록 (2026-08-29)

**P0.9.1 — 계획서는 "두 뜻" 이라 했는데 실물은 셋이었다**

| 뜻 | 어디 | 처리 |
|---|---|---|
| ① **우리가 보내는 채널** | 수신 설정 목록·컴포넌트 꼬리표·BFF 쓰기 검증 | 🔴 **닫았다** |
| ② **고객이 쓴 / 이미 저장된 것** | `ConsentSurface` 라벨맵 · `manager-bff` 파서 · `schedule-linkage-reason` 사유문 | ✅ **안 건드렸다** |
| ③ **소셜 로그인** | `oauth-providers.ts` (`카카오로 시작하기`) | ✅ **범위 밖** |

⚠️ ②를 지우면 **과거에 저장된 행이 원시 코드로 렌더된다.** `ConsentSurface` 는 이미
그 실패를 한 번 겪어 주석으로 남겨 두었다(`kakao_friendtalk` 이 한글 사이에 영문으로
떠 있었다). 파서(`manager-bff:735`)도 마찬가지다 — 그건 **읽는 쪽**이라, 좁히면 상류가
보내는 것을 화면이 거부하게 된다.

🔒 ③은 **U6 의 범위가 아니다.** P0.1 에서 만든 U6 센서(`test_excluded_scope.py`)가
`_KAKAO_SEND_ENTRYPOINTS = ("kakao_alimtalk_send",)` 로 **나가는 발송**을 대상으로 잡고
있다. 로그인은 인증이지 발송이 아니고, 내리면 기존 카카오 계정 사용자가 로그인하지
못한다 — 그건 다른 결정이므로 사용자 확인 없이 하지 않았다.

**P0.9.3 — "10파일" 이 아니라 3파일 7건이었다**

계획서의 *"테스트 10파일(보안 4)"* 은 `kakao` 문자열이 든 파일을 센 수다. 실제로
**파일럿 개방에 의존하던** 것은 셋뿐이었다 — 나머지는 카카오를 *리뷰 플랫폼*·*동의
채널*로 언급할 뿐이다. 🔒 상수를 비우고 **스위트가 알려 주게** 했다. 목록을 눈으로
세어 고쳤으면 무관한 파일을 건드리고 진짜를 놓쳤을 것이다.

셋 다 **지우지 않고 반대로 다시 적었다**:

| 파일 | 무엇이 뒤집혔나 |
|---|---|
| `test_notification_channel_policy.py` | `..._may_use_kakao` → `test_the_former_pilot_topics_can_no_longer_use_kakao` + **등록된 전 주제**를 훑는 검사 추가 |
| `test_kakao_channel_policy.py` (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) | 🔴 **양성 대조가 성립 불가능해졌다** — 아래 |
| `test_kakao_template_injection.py` (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) | 키 노출 검사가 닿던 길이 막혀, **다른 길 + 새 거부 경로 하나 더** |

🔴 **두 번째가 이 작업에서 가장 조심스러운 자리였다.** 그 테스트는 *"게이트가 전부를
막는 것은 아니다"* 를 증명하는 **양성 대조**였다. U6 이후 카카오에서는 그 대조가
성립할 수 없다 — 이제 전부 막는 것이 옳은 동작이기 때문이다. 그대로 두면 거부 단언들이
*"이 조합이 막힌다"* 인지 *"무엇이든 막힌다"* 인지 구별되지 않는다.
🔒 그래서 대조를 **옮겼다** — 같은 주제·같은 드라이버를 `"app"` 채널로 보내면 여전히
`NotImplementedError`(원래의 벽)에 닿는다. 드라이버는 살아 있고 막는 것은 **정책**이다.

**거부 사유도 고쳤다.** 전에는 `(PLAN_37 §3 파일럿 개방 = [])` 였는데, 빈 목록만 보면
*"설정이 빠졌나"* 로 읽힌다 — **결정이 미설정처럼 보인다.** 이제 *"결정 U6 으로 범위에서
제외됐습니다"* 라고 말하고, 테스트가 그 문구를 고정한다.

**P0.9.4 — 화면만 내리는 것으로는 부족했다**

`web/lib/notification-preferences.ts` 목록과 컴포넌트 꼬리표를 내렸고, **BFF 쓰기 검증**
(`app/api/notification-preferences/route.ts` 의 `CHANNELS`)도 함께 좁혔다.
⚠️ 화면만 내리면 낡은 클라이언트나 직접 호출이 카카오 수신 설정을 **저장**할 수 있고,
그 행은 영원히 이행되지 않는다. 지킬 수 없는 약속을 받아 두지 않는다.
🔒 읽기 경로는 안 건드렸다 — 과거 행이 있으면 그대로 보여 줘야 한다.

🔴 **그 제거가 웹 유닛 2,090건 중 하나도 깨지 않았다.** 즉 그 선택지의 존재도 부재도
지키는 센서가 **없었다** — 다음 사람이 한 줄 되살려도 아무도 모른다. 새로
`web/lib/notification-preferences.test.ts` (3 tests)를 만들었다: 키·**라벨** 둘 다 확인,
목록이 비어서 통과하는 것이 아님을 보는 양성 대조, 그리고 *"채널을 닫은 것이지 알림을
끈 것이 아니다"* (주제 5개는 살아 있다).

**Exit 판정**

| | 결과 |
|---|---|
| ① `channel_allowed(t,"kakao")` | 5개 주제 **전부 False** · 허용 = `['inapp']` |
| ② 뮤테이션 1회 | `task_assigned` 하나만 되열자 **2건 빨강** (`try/finally` 로 바이트 복원, `git status` 확인) |
| ③ 웹 선택지 | **0개** (로그인 ③은 범위 밖 — 위 분류표) |

**검증**: 유닛+보안 카카오 25 passed · 웹 유닛 **2,093 passed** · `pnpm typecheck` ✅ ·
ruff·mypy clean

⚠️ **캠페인 친구톡은 이 작업에서 손대지 않았다.** `CampaignPlanForm` 의 기본
`templateId: 'kakao-template-v1'` 은 남아 있다. 그쪽은 알림 채널이 아니라 **GRO-01
캠페인**이고, 이미 fail-closed 다 — BFF 가 `channel` 을 **받지 않으며**(`manager-bff:765`)
상류가 `kakao_alimtalk` 커넥터 미결속으로 `blocked` 를 돌려준다. U6 을 캠페인까지
넓힐지는 **범위 판단**이라 사용자 확인 없이 하지 않았다.

---

### P1 — 프로덕션에서 프로세스가 뜬다

**Goal**: `APP_ENV=prod` + 더미 시크릿으로 `/healthz` 200. (§1 T1)
**Status**: 🔵 **P1.1~P1.5 전부 실행 완료** (2026-08-29) · **잔여는 코드가 아니라 B1**(결제 벤더)
> ⚠️ **이 줄은 2026-08-30 재진단이 고쳤다.** `Pending` 인 채로 P1.3·P1.4·P1.5 가 커밋돼
> 있었고(`af9d67e` 등), 다음 사람이 그것을 **안 한 일로** 읽을 상태였다.
> 🔴 **다만 T1 자체는 여전히 초록이 아니다** — `test_prod_assembly_succeeds_with_reviewed_artifacts`
> 가 `awaiting_impl` 로 자동 skip 되므로 *"조립이 성공한다"* 는 **한 번도 측정된 적이 없다.**
**Owner plan**: 메커니즘은 `PLAN_34`(배포) · `PLAN_45/46`(에이전트 층)

#### 현황 (실측)
| 차단 | 위치 | 성격 |
|---|---|---|
| **A1** 결제 | `composition.py:877` `MockPaymentGatewayAdapter()` 가 prod 에서 자기 생성 거부 → `create_app` 이 `build_onboarding_service` 를 **무조건** 부르므로 **API 전체**가 죽는다 | D3(PG 벤더) 게이트 |
| **A2** `/tick` | `composition.py:3615-3617` `prod and drive is None and deep_runtime is None` → raise. `deep_agent_runtime` 은 `src/`+`scripts/` 전체에서 **2곳뿐이고 둘 다 `build_tick_runtime` 자기 안**. `main.py:358` 은 4개 인자만 넘긴다 | **순수 코드 — 지금 가능** |
| **B1** MCP | 서버 목록이 비면 파싱 단계 거부 | GCP 게이트 |
| **B2** 샌드박스 | 응답하는 실행 서비스 필요 | GCP 게이트 |

#### ✅ R-1 판정 (2026-08-28) — **U4 는 성립한다**

> P1 의 첫 작업이자 이 계획 최대 리스크였다. *"MCP 서버 0개가 정말 prod 기동을 막아야
> 하는가 — 막아야 한다면 GCP 없이 T1 이 불가능하다."*

**측정 방법**: 깨끗한 env(레포 `.env` 미상속)로 `create_app()` 을 `APP_ENV=prod` 에서
**한 겹씩 채우며** 호출했다. 한꺼번에 채우면 마지막 하나만 보이고 앞의 것들은 확인된 적이
없게 된다. 🔒 값은 전부 더미이고 어떤 값도 출력하지 않았다.

**결과 — 차단 순서 (실측)**

| # | 차단 | 성격 |
|---|---|---|
| 1 | `TICK_SHARED_SECRET` | C |
| 2 | `RUNTIME_ARTIFACT_MANIFEST_JSON` + `SERVICE_VERSION` | C (digest 핀 — 소스에서 계산) |
| 3 | `MCP_ENABLED=true` + `MCP_MANIFEST_JSON` | **B1 → 실은 C** |
| 4 | `TOOL_RECEIPT_HMAC_KEY` ≥ 32B | C |
| 5 | `STOREOS_SCOPED_CREDENTIALS_JSON` (`{tenant: {"cred://h/p": secret}}`) | C |
| 6 | `SANDBOX_ENABLED` + endpoint(**origin only**) + `cred://host/path` | **B2 → 실은 C** |
| 7 | `RUNTIME_LIVE_DEPENDENCY_PROBES_JSON` + `SANDBOX_EXECUTION_PROFILES_JSON` | C (readiness 프로필은 **격리** + `timeout ≤ probe timeout`) |
| 8 | 🔴 **A1** `MockPaymentGatewayAdapter` — prod 거부 | **코드** |
| 9 | 🔴 **A2** `deep_agent_runtime` 없음 | **코드** (독립 확인: `build_tick_runtime()` 직접 호출) |

🥇 **판정: B1·B2 는 GCP 의존이 아니다.** 둘 다 요구하는 것은 **검수된 JSON 산출물**이지
살아 있는 서비스가 아니다 — MCP 매니페스트(서버·도구·스키마 해시 핀)와 샌드박스
실행 프로필(digest 핀 이미지)을 **로컬에서 작성해 통과시켰다.** 실제 서버·샌드박스는
**런타임에 필요하지 조립에는 필요 없다.**

`build_secure_mcp_runtime_from_env` 의 docstring 이 설계 의도를 이미 적고 있었다 —
*"production cannot silently **omit** it."* 요점은 *"MCP 가 살아 있어야 한다"* 가 아니라
**"모르고 빠뜨릴 수 없다"** 이고, 검수 산출물이 그 요구를 만족시킨다.

🔴 **⇒ 진단서 §10 B그룹 분류를 정정한다.** *"검수가 필요한 것"* 과 *"인프라가 필요한 것"*
을 한 칸에 뭉쳐 놓았다. B1·B2 는 **C그룹(값·산출물)** 에 가깝고, 진짜 인프라 의존은
B3(kp-db)·B4(Langfuse)·B5(Scheduler)·B6(WIF/Secret Manager)다.

✅ **U4(종착점 = 코드·배선 완결, 게이트 열리면 즉시 뜬다)는 성립한다.** T1 은 GCP 없이
달성 가능하며, 남은 것은 **A1·A2 두 코드 작업**뿐이다.

⚠️ **다만 "떴다" 가 "동작한다" 는 아니다.** 더미 매니페스트로 뜬 프로세스는 첫 MCP 호출·
첫 샌드박스 실행에서 죽는다. T2(부재 시 동작 선언)·T3(게이트→활성화 지도)가 그 구별을
센서로 들고 있어야 한다 — 안 그러면 이 레포가 이미 겪은
`[[wiring-exists-vs-wiring-runs]]` 가 된다.

⚠️ **A1 이 A2 를 가리고 있었다.** `create_app` 이 결제에서 먼저 죽으므로 그 뒤는 *"실패"*
가 아니라 **"실행된 적 없음"** 이다(`[[red-gate-hides-defects]]`). A2 는 프로덕션 코드를
건드리지 않고 `build_tick_runtime()` 을 같은 env 로 직접 불러 **따로** 관측했다.

#### RED
- [x] **P1.1** prod 부팅 테스트 — `test/readiness/test_prod_assembly.py` (신규)
  - 더미 시크릿 전량 + `APP_ENV=prod` 로 `create_app()` 조립 → **현재 실패해야 정상**
  - 🔒 실패 메시지가 **어느 지점인지** 를 말해야 한다. 두 크래시가 하나로 뭉치면 하나 고치고 나머지를 못 본다
- [x] **P1.2** B1·B2 부재 시 동작 선언 — ✅ **R-1 로 판정 완료**(위). 잔여=T2 부재 매트릭스는 P7 (§1 T2)
  - MCP 서버 0개 / 샌드박스 미응답 각각에 대해 **기대 동작을 단언**한다
  - ⚠️ **여기서 설계 판단이 하나 든다**: *"서버 0개 = prod 기동 거부"* 가 옳은가, 아니면 *"0개 = 그 도구가 없는 것"* 이 옳은가. 전자면 GCP 없이 T1 이 불가능하고, 후자면 U4 가 성립한다. **P1 착수 시 첫 작업으로 판정하고 근거를 남긴다**

#### GREEN
- [x] **P1.3** **A2 종료** (2026-08-29) — 조사 워커가 tick **밖**에 섰다
  - 실측: **양쪽 다 미배선**이었다 — in-tick `run_next` 는 **생산자 0건**, tick 밖 `DossierJobRunner` 는 **호출자 0건**
  - 🔒 코드 두 곳이 **독립으로** *"이 러너는 tick 밖에서 돈다"* 고 적고(`dossier_runner.py:5` · `dossier_draft_seam.py:10`), 근거가 취향이 아니라 **물리**다(조사 `timeout_seconds` 최대 24h vs run lease 최대 1h). `composition.py:3613` 의 in-tick 요구는 PLAN_44 가 실행 층을 지우며 남긴 **골격**이다
  - RED 명세: `test/unit/deploy/test_dossier_worker_entrypoint.py` (공백 등재 1 + `awaiting_impl` 3)
  - 남은 빈 자리: **`GraphForJob` 구현**(생산자 0건) → `build_dossier_worker` → `scripts/workers/run_dossier_worker.py` → PLAN_34 Cloud Run Job 등재
  - 🥇 재사용할 기계는 있다 — `_default_agent_container` · `_default_agent_graph` · `GatewayBoundModelFactory`. job row 가 `capability`·`graph_version`·`prompt_version`·`model_name`·`context_projection`·`specialist_manifest` 를 **얼어붙은 채로** 들고 있다(마이그레이션 0033)
  - ⚠️ **안전 가드를 하나 없앤다** — `APP_ENV=prod requires the MON-03 Deep Agent runtime` 완화. 그 자리는 위 RED 파일이 **대신 지킨다**(`[[register-gaps-as-sensors]]`: 가드를 지우면서 자리를 비우면 조사가 영원히 안 도는 것이 아무 신호도 내지 않는다)
  - 🔒 [[hard-fail-default-needs-a-supplier]]: 옵션 인자를 **안 넘기면** "미설정" 이 아니라 **동작**이 된다. 이 레포는 정확히 이 자리에서 같은 병을 5번 겪었다
  - 🥇 짝 테스트 필수 — **안 넘기는 쪽도** 단언한다(양성 대조). 조립이 다리를 안 넘겨도 초록이면 수정이 무의미

  **만든 것** (2026-08-29)

  | 자리 | 파일 |
  |---|---|
  | `GraphForJob` 구현 — 얼어붙은 핀으로 그래프 재조립 | `src/infrastructure/agents/dossier_graph_seam.py` |
  | 초안 스키마 — **도메인에서 파생** | `src/infrastructure/agents/dossier_schema.py` |
  | 워커 루프 — 테넌트 순회·격리 | `src/infrastructure/agents/dossier_worker.py` |
  | composition 빌더 | `composition.build_dossier_worker` |
  | Cloud Run Job 진입점 | `scripts/workers/run_dossier_worker.py` |
  | 이미지 COPY + Job + Scheduler | `deploy/api/Dockerfile` · `backend-deploy.yml` |

  **판정 근거** — `test_prod_assembly.py` 의 tick 탐침이 `FAIL/Deep Agent runtime` → **`OK`** 로 뒤집혔다. 그 센서는 지우지 않고 `test_prod_tick_assembles_without_an_in_tick_deep_agent_runtime` 으로 **옮겨 적었다**(대체 센서의 존재까지 함께 단언).

  🥇 **가장 좋은 증거는 도달성 센서였다.** `test_donor_reachability` 의 `INTENDED_UNREACHABLE` 에서 `dossier_runner`·`dossier_draft_seam` 이 **스스로 내려갔다** — 두 모듈이 production 코드에서 도달 가능해졌다는 뜻이고, 그 목록에서 내려가는 것이 곧 진척의 기록이다.

  **덤으로 닫은 것 둘** (설계 중 실측)
  - 🔴 `assert_running`(*"모든 모델/도구 경계에서 리스 연장"*)의 **production 호출자가 0건**이었다 — 테스트에만 있었다. 기본 리스 120초보다 긴 초안은 만료돼 **다른 워커가 같은 job 을 다시 집는다.** `LeaseHeartbeat` 가 모델 경계마다 연장한다.
  - 🔒 매니페스트에는 프롬프트 **해시만** 있다. 그래서 워커가 코드에서 specialist 를 다시 만들고 해시를 대조한다 — 없으면 *"인가는 A 프롬프트로, 실행은 B 프롬프트로"* 가 조용히 성립한다. `tool_names` 대조가 특히 중요하다(도구가 붙으면 `safe-fact:` 접두사 제약이 통째로 무의미해진다).

  ⚠️ **아직 실 job 을 돌려 보지 않았다.** 유닛 46건은 계약·핀·격리를 고정하지만, 실 PG 에 queued job 을 넣고 워커가 초안을 만들어 `deep_agent_results` 에 남기는 **관통**은 P2 의 일이다.
- [x] **P1.4** **A1 골격 종료** (2026-08-29) — 벤더 중립 어댑터가 섰다. **잔여는 코드가 아니라 B1(사람)**
  - 🔴 **막던 것의 정체가 바뀌었다.** 종전 prod 조립은 `MockAdapterInProduction` 에서 멈췄는데, 그 오류는 **모의 클래스 이름만** 가리켜 원인이 *벤더 미선정*이라는 것을 말해 주지 않았다. 이제 `APP_ENV=prod requires PAYMENT_GATEWAY_VENDOR and PAYMENT_GATEWAY_API_KEY … PG 벤더 선정(B1)이 아직 사람 결정으로 남아 있습니다` 로 죽는다
  - 🥇 **바뀐 것은 "왜 못 뜨는가" 의 정확도다** — 코드 공백 → 사람 결정. 그 구별이 없으면 다음 사람이 어댑터를 또 짠다
  - 만든 것: `drivers/payment_gateway.py`(`BillingKeyPaymentGateway` · `BillingKeyTransport` · 멱등키 · customer key 파생 · 웹훅 HMAC 검증) · `composition.build_payment_gateway_adapter`(지도 어댑터와 **같은 규칙**: 자격증명 있으면 실물 · prod 에서 없으면 무엇이 없는지 말하며 죽음 · dev 는 모의)
  - 🔒 **벤더가 채우는 자리는 하나다** — `BillingKeyTransport.issue`/`revoke`. 국내 PG 정기결제는 구조가 같고(일회용 인증값 → 재사용 가능한 빌링키) 다른 것은 필드 이름·엔드포인트·인증 헤더뿐이다
  - 🔒 어댑터가 소유하는 것(벤더가 바뀌어도 안 변한다): **결과 분류**(거절 ≠ 장애) · **멱등키**(같은 등록 한 번, **다른 카드는 다른 키**) · **게이트 규칙**(200 인데 키가 없으면 성공이 아니다) · **비밀 비유출**(인증값·빌링키가 로그·예외·멱등키에 안 실린다)
  - ⚠️ `MockPaymentGatewayAdapter` 를 **지우지 않았다**. prod 거부는 옳은 설계이고, dev 의 거절·장애 재현 경로가 그것뿐이다
  - 🔴 **사용자 결정(2026-08-29): 벤더는 아직 정하지 않는다.** 그러므로 `VENDOR_TRANSPORTS` 는 비어 있고 **T1 은 미충족으로 남는다.** 그 부재는 `test_no_vendor_transport_is_registered_yet` 가 등재하며, 벤더가 정해지면 그 센서가 빨개지고 docstring 이 **그 벤더에서 확인할 네 가지**(타임아웃/5xx=`unreachable` · 거절 코드 · 멱등키가 실제 헤더에 · 비밀 비유출)를 지목한다
  - 🥇 **덤으로 센서 사각지대 하나를 닫았다** — 내가 그리로 걸어 들어갔다. env 파리티 센서는 리터럴(`values.get("NAVER_CLIENT_ID")`)은 잡는데 **모듈 상수 경유**(`values.get(PAYMENT_VENDOR_ENV)`)는 조용했다. 전 트리 측정 결과 그 모양은 5건뿐(2건은 운으로 이미 문서화)이라 확장 비용이 거의 없어 `_constant_env_reads` 를 더하고 양성·음성 대조를 함께 고정했다
- [x] **P1.5** **종료** (2026-08-29) — B1·B2 부재 경로가 계약으로 고정됐다

  P1.2 의 판정(= prod 는 검수 산출물이 없으면 **거부**)을 P7.2 의
  `test/readiness/test_external_absence_matrix.py` 가 계약으로 들고 있다. 구현을 새로
  한 것이 아니라 **이미 그렇게 동작하고 있던 것을 못박았다** — 먼저 재고 그 결과를
  계약으로 삼는 순서였다.

  | 부재 조건 | 테스트 |
  |---|---|
  | B2 샌드박스 `SANDBOX_ENABLED=false` | `..._without_the_reviewed_artifacts[sandbox_disabled]` |
  | B2 샌드박스 endpoint 없음 | `...[sandbox_enabled_but_no_endpoint]` |
  | MCP 비활성 | `...[mcp_disabled]` |
  | MCP 매니페스트 없음 | `...[mcp_enabled_but_no_manifest]` |
  | B1 결제 벤더 미선정 | `test_prod_assembly.test_payment_adapter_is_the_first_code_gap` |
  | B1 전송 미등록 | `test_no_vendor_transport_is_registered_yet` |

  **Exit 3(각각 뮤테이션 1회)의 처리** — 🔴 **소스 뮤테이션을 하지 않았다.**
  뮤테이션 대상이 `composition.py` 인데 **다른 세션이 미커밋으로 잡고 있어**, 건드리면
  남의 작업을 깨뜨린다([[working-tree-is-not-mine-alone]]).

  🥇 대신 **같은 것을 더 강하게** 했다 — 부재 케이스의 **대조군을 파일 안에** 넣었다
  (`mcp_present` · `sandbox_present`, 같은 자식·같은 빌더에 아무것도 빼지 않고 물어 `OK`).
  부재 테스트의 고질적 실패 모양은 *"빌더가 무엇을 줘도 죽는데 전부 초록"* 인데, 이
  대조군이 정확히 그것을 막는다. 그리고 **뮤테이션은 한 번 돌고 사라지지만 대조군은
  매번 돈다** — 이 레포에서 뮤테이션 도구가 거짓말한 전례도 있다.

  **검증**: `test/readiness/` **33 passed · 1 skipped** · 매니페스트 48 → **49**

#### Exit
1. `APP_ENV=prod` + 더미 시크릿 → **`/healthz` 200** (실제 부팅, curl 응답 첨부)
   - 🔴 **잔여 차단은 A1 하나다** (실측 2026-08-29): 탐침이 `MockAdapterInProduction` 에서만 멈춘다. mcp·sandbox·tick 셋은 `OK`
2. ✅ P1.3 의 **양성 대조** 존재 — `test_the_builder_refuses_a_worker_that_cannot_write_drafts`(저장소 공급자 둘 다 막아 `None` 확인) + 핀 11개를 **하나씩** 어긋뜨리는 파라미터화
3. B1·B2 부재 조건마다 테스트 1건, 각각 뮤테이션 1회
4. ✅ `pytest -m readiness` 초록 (24 passed · 1 skipped — skip 은 T1 자체, A1 대기)

> 🔴 **P1 은 Exit 1 만 남기고 닫힌다.** 남은 것은 코드가 아니라 **B1(PG 벤더 선정)** 이고,
> 사용자가 2026-08-29 에 *"아직 정하지 않는다"* 로 판단했다. 벤더가 정해지면 전송 구현
> 하나로 T1 이 열린다 — 그 자리를 `VENDOR_TRANSPORTS` 와 두 센서가 지키고 있다.

#### 리스크
🔴 **P1.2 의 판정이 U4 를 뒤집을 수 있다.** *"MCP 0개 = prod 기동 거부"* 가 옳다면 GCP
없이는 T1 이 불가능하고, 종착점 정의를 사용자와 다시 맞춰야 한다. **판정 즉시 보고한다.**

---

### P2 — 에이전트가 한 번 돈다 (종단 관통)

**Goal**: `run 생성 → 도구 호출 → HITL 정지 → 승인 → outbox → 부작용` 을 **로컬 실 PG 로 완주**. (진단 R2)
**Status**: ✅ **P2.1~P2.8 전부 실행 완료** (2026-08-29) — 아래 차단은 **해소됐다**
> ⚠️ **이 줄은 2026-08-30 재진단이 고쳤다.** 아래 "차단 사유" 가 지목한 미커밋 작업은
> `01fbdec` 로 커밋됐고 그 위에서 P2.4~P2.7 이 이어졌다(`4dd4096`). 차단 기록은 **지우지
> 않고 남긴다** — 왜 한때 멈췄는지가 다음 사람에게 필요하다.
**Owner plan**: `PLAN_46`(도너 활성화) · `PLAN_58`(지시·집행)

#### 🔴 차단 사유 (2026-08-29 실측)

작업 트리에 **PLAN_58 Phase 5·6 작업이 미커밋으로** 있다 — 수정된 추적 파일 **80개**
(`+2,464 / -282`) + **untracked 17개**. 마지막 수정 08-26~08-27 이라 지금 타이핑 중은
아니고, **커밋되지 않은 채 사흘째** 머물러 있다.

P2·P3 이 손대야 하는 파일 6개 중 **5개가 그 안에 있다**:

| 파일 | 상태 | P2·P3 에서 하는 일 |
|---|---|---|
| `agents/instructions.py` | 수정됨 | `exe01` 지시 매핑이 **그쪽에서 이미 추가됐다** |
| `agents/tick_driver.py` | 수정됨 (+92) | A3 트리거가 붙는 자리 |
| `agents/tools/execute.py` | 수정됨 | `execute` → **`agent_execute` 개명**(P3 의 본체) |
| `domain/services/capability_catalog.py` | 수정됨 (+31) | A5/A6 도구 선언 |
| `kernel/policy_hook.py` | 수정됨 (+33) | `TOOL_SPECS` — A5/A6 결선 대상 |
| `agents/config/container.py` | **clean** | A5/A6 capability 인자 |

🔒 **그래서 진행하지 않는다.** 두 선택지가 다 나쁘다 — ⓐ 미커밋 위에 쌓으면 **커밋할 수
없다**(CI 는 그 파일들을 못 본다. 이 세션이 이미 그 실수로 CI 를 한 번 빨갛게 만들었다),
ⓑ HEAD 기준으로 따로 만들면 **같은 자리를 두 번 구현**하게 된다.

⇒ **선행 조건: 그 세션이 PLAN_58 Phase 5·6 을 커밋한다.** 그 뒤 P2 는 계획대로 간다.

#### ✅ 그동안 확인한 것 — **A7 처방이 틀렸다**

계획서는 A7 을 *"`agent_store` production writer 를 만든다"* 로 적었다. 실측하니 아니다:

- **투영기와 소스가 이미 있다** — `persistence/observation_projection.py` ·
  `observation_source.py`(둘 다 그 세션의 **untracked** 파일). `.put(` grep 이 그것을
  걸러내 "writer 0건" 으로 보였다([[grep-shaped-conclusions]]).
- 남은 것은 **주기 투영 Job 진입점**이고, `test_donor_reachability` 가 그 다음 단계를
  이미 등재해 뒀다: *"제품 진입점은 주기 실행 Job(PLAN_34)이고, 그것이 생기면 이 두
  줄이 함께 내려간다."* 즉 A2(조사 워커)와 **같은 모양**이다.
- 🔴 **기준(criteria)은 코드 공백이 아니라 등재된 비즈 공백이다.**
  `test_criteria_have_no_product_writer.py` 가 그 결정을 적어 뒀다 — 기준은 *"개발 없이
  값만 넣는"* 파일럿 준비 **설정 항목**이고, 표를 먼저 만드는 것이 아니라 **청솔로9와
  항목을 확정한 뒤** 넣는 순서다. (⚫ 청솔로9 프로젝트가 2026-09-14 에 종료되어, 항목을 확정할
  고객사는 아직 정해지지 않았다.)
  - ⚠️ 나는 `operation_template_items` 에서 `read_criterion_facts` 를 만들었다가
    **되돌렸다.** 그 센서가 *"정본은 하나여야 한다"* 를 고정하고 있는데, 시드의
    `DEMO_CRITERIA` 를 그대로 둔 채 제품 소스를 더하면 **정본이 둘**이 된다 — 어긋난 날
    증상은 *"에이전트가 이상한 기준으로 판정한다"* 뿐이라 출처를 되짚을 수 없다.

#### 현황 (실측)
| capability | 지시 | production run 생산자 | 처방 |
|---|---|---|---|
| `mon03` | ✅ | ❌ | **A3 트리거** |
| `exe01` | ✅ | ❌ | **A3 트리거** |
| `peo02` | 문구만 (`STAGED_EXECUTING_INSTRUCTIONS`) | ❌ | PLAN_55 T4 |
| `lab01` | ❌ | ❌ | D1 노무사 게이트 — **건드리지 않는다** |
| `peo01` | **영원히 제외 (의도)** | ✅ 결정론 경로 | 정상 — `test_prepared_decision_consumer.py` 가 부재를 지킨다 |

- **A5/A6**: `container.online_tools = [*retrieval_tools, signal_tool]` (`config/container.py:89`) — `build_container` 에 capability 인자가 **없어 mon03·exe01 이 같은 Container 를 공유**한다. `ToolExecutionRegistry` 6종·`mcp_*`·`sandbox_execute` 가 여기 안 붙는다
- **A7**: `retrieve_*` 5종은 **실행 구현이 있다**(`retrieval.py:89` `StructuredTool.from_function`, 이름은 `retrieval_tool_name(entry.key)` 로 **조립**되어 문자열 grep 이 0건으로 보인다 — [[assembled-paths-erase-the-caller]]). 없는 것은 **읽을 행**이다. `agent_store` 37행은 전부 데모 시드가 넣었고 production writer 는 0건 (§13.2 P15)
- **A4**: `build_automation_event_worker` 호출자 = `scripts/seed/seed_cheongsolro9_demo.py:2322` **하나**

#### RED
- [x] **P2.1** **종료** (2026-08-29) — `test/e2e/test_agent_write_walkthrough.py` (4 tests, 실 PG)

  **아무것도 없는 테넌트 → `/tick` 이 집을 수 있는 run** 까지를 production 객체만으로
  관통한다: `AutomationProvisioner` → `automation_registry` → `AutomationScheduler` →
  `AutomationEventWorker` → `PostgresAgentRunFactory` → `graph_runs` →
  `PostgresRunQueue.claim_due`. 페이크는 **시계 하나뿐**이다(cron 이 걸리는 분을 골라야
  하므로, 그리고 스케줄러가 `now` 를 주입받는 이유가 정확히 [[timezone-boundary-defects]]다).

  🔒 **뒤 절반은 여기서 다시 걷지 않는다.** *"승인 → outbox 적재"* 는
  `test_executor_seam_pg.py`(5, 실 PG)가 이미 건다. 계획서가 이 파일에 `outbox` 까지
  적었지만, 그 사슬에서 **없었던 것은 앞 절반**이다 — 뒤를 페이크로 다시 이으면
  [[wiring-exists-vs-wiring-runs]] 다.

  🔒 **행이 생겼다로 끝내지 않는다.** 실제 소비자(`claim_due`)가 그것을 집어 오는지까지
  본다 — 행은 있는데 claim 조건에 걸려 영원히 안 나오는 상태가 이 레포에 실재한다
  (`product_preparation` 링크 가드). [[two-guards-cancel-each-other]].

  🔒 **cron 을 테스트에 다시 적지 않는다.** `_due_moment()` 가 표의 표현에서 걸리는 첫 분을
  **찾는다** — 손으로 `9:30` 을 적으면 표를 바꾼 순간 이 테스트가 *"발화 0건"* 으로
  **아무것도 검증하지 않는 통과**가 된다.

  대조군 둘: 등록 중(`STORE_DRAFT`) 매장이면 첫 칸부터 비고, 점주가 끈 자동화는 발화하지
  않는다. 그리고 같은 분의 **재시도가 run 을 복제하지 않는다**(복제되면 점주가 같은 일을
  두 번 승인한다).
- [x] **P2.2** **종료** (2026-08-29) — `test/harness/test_agent_store_writer_gap.py` (4 tests)

  🔴 **공백의 모양이 예상과 달랐다. "호출자 0건" 이 아니라 "데모만 호출" 이다.**
  AST 로 재면 관측 투영기(`observation_projection`·`observation_source`)를 import 하는
  모듈이 **`src/` 0건 · `scripts/` 1건 · `test/` 0건** 이고, 그 1건이
  `seed_cheongsolro9_demo.py`(시연 시드)다.

  ⚠️ **그래서 부재보다 나쁘다.** 데모 환경에서는 표가 차 있어 에이전트가 매장을 알고,
  프로덕션에서는 비어 있어 도구가 `absent` 를 돌려주며 지시문이 *"확인 불가 →
  알리지 않음"* 을 택한다. **같은 코드에서 다른 제품**을 보게 된다 —
  부재는 최소한 일관되게 없다. 그리고 `test/` 가 0 이라 투영기가 깨져도 **아무도
  말하지 않는다**([[readers-without-a-writer]]).

  🔒 **이름이 아니라 import 그래프로 쟀다.** `_case_projector.project(...)` 가 `api/`
  열 곳에서 불리는데 그것은 **다른 `project`**(케이스 투영기)다 — 이름으로 세면
  *"호출자 10건"* 이라는 정반대 결론이 나온다([[grep-shaped-conclusions]]).

  센서는 넷을 지킨다: ① 스캐너가 실제로 트리를 훑는가(양성 대조) ② production 호출자
  0건 ③ **오늘의 유일한 호출자가 시연 시드라는 사실** — 이게 바뀌면 데모조차 비어 간다는
  뜻이다 ④ **읽는 쪽이 아직 배선돼 있는가** — 없으면 공백이 "해결" 이 아니라 기능 소멸로
  닫힌다.

- [x] **P2.3** **종료** (2026-08-29) — `test/harness/test_capability_tool_binding.py` (4 tests)

  🔴 **등록부를 잘못 골라 오진 13건을 낼 뻔했다.** 처음 `LOCAL_SYNC_TOOL_NAMES`(6개)와
  비교해 *"미등록 13건"* 이 나왔는데 **틀렸다** — 그것은 `ToolExecutionRegistry` 의 로컬
  동기 핸들러 목록이고, MCP·샌드박스 도구는 실행기가 붙을 때 더해지며, **도구 실물
  등록부는 `TOOL_SPECS`(`kernel/policy_hook.py`, 31개)** 다. 이름이 비슷한 목록이 여럿일
  때 아무거나 집으면 **차집합 전체가 거짓**이 된다.

  올바른 등록부로 잰 결과:

  | | 결과 |
  |---|---|
  | 카탈로그 → 등록부 | **미등록 0건** ✅ (2026-08-24 에 깨졌던 방향 — 지금은 깨끗) |
  | 도구 0개 선언 capability | **7개** — `mon02`·`exe02`·`int01`·`int02`·`inc01`·`gro01`·`gro03` |
  | 아무도 안 쓰는 도구 | **12개** |

  🔒 **12개 중 `commit_grant` 는 결정(U7)이지 공백이 아니다.** 한 덩어리로 세면 그것이
  어느 날 capability 에 배정돼도 *"미사용 도구가 하나 줄었네"* 로만 보이고 **U7 이 풀린
  것을 못 본다.** 센서가 둘을 갈라, `commit_grant` 가 배정되면 *"결정이 뒤집혔다"* 로
  빨개진다.

  ⚠️ 나머지 11개는 **막지 않는다**(상한만 둔다). 막으면 도구를 먼저 만들고 나중에
  배선하는 정상 순서가 불가능해진다.

  🔒 형제 센서와 겹치지 않는다 — `test_execute_tool_name_is_one_name.py`(다른 작업)는
  *"한 도구의 이름이 하나인가"* 를 묻고, 이 파일은 *"선언한 도구가 실재하고 만든 도구를
  누가 쓰는가"* 를 묻는다.

#### GREEN
- [x] **P2.4** **A3 종료 — 에이전트가 실제로 돈다** (2026-08-29)
  신규 4파일 + 조립·배포 배선, `test/unit/domain/test_default_automations.py`(8) ·
  `test/integration/test_automation_provisioning_pg.py`(9, 실 PG) ·
  `test/unit/deploy/test_automation_scheduler_entrypoint.py`(+3)

  🔴 **계획서가 물은 "둘 중 택일" 은 틀린 질문이었다.** 실측하면 메커니즘은 **양쪽 다**
  서 있었다 — 빠진 것은 트리거가 아니라 **등록부에 들어갈 행**이다:

  | 무엇 | production writer |
  |---|---|
  | `automation_registry` | `POST /v1/automations` 하나 — **웹 BFF 호출자 0건** |
  | `proactive_service_principals` | **0건** (시연 시드뿐) |

  즉 [[readers-without-a-writer]] 의 반대편이다. P2.7 이 읽는 쪽(스케줄러)을 막 만들었고
  채우는 쪽이 없었다. ⚠️ 그 부재의 얼굴은 오류가 아니라 *"발화 0건"* 이라 **한가한 분과
  구별되지 않는다.**

  **채우는 쪽을 만들었다** — `AutomationProvisioner` 가 매 sweep 마다 활성 매장의 기본
  자동화를 **수렴**시킨다(고정 uuid5 id · `ON CONFLICT DO NOTHING`).

  🔒 **권한이 갈려서 커넥션이 둘이다.** `proactive_service_principals` 에는 `app` 역할의
  INSERT 권한이 **없다**(0069 — *"Keep the application role read-only"*). 그 비대칭은
  실수가 아니라 설계다: 앱이 *"사람이 아닌 주체"* 를 스스로 발급할 수 있으면 승인
  직무분리가 우회된다. 그래서 주체는 service-role, 등록부는 `app`+RLS 다.

  🔴 **그 사실이 배포에서 조용한 결함이 될 뻔했다.** 자동화 Job 은 `RUNTIME_SECRET_MAP`
  만 받는데 거기에는 `STOREOS_SERVICE_DSN` 이 없다(**있어서도 안 된다** — 그것은 공개 API
  서비스가 받는 목록이다). 그대로 뒀으면 프로비저닝이 **prod 에서만** 조용히 안 됐다.
  Job 에만 따로 얹고 센서 셋으로 고정했다(Job 은 받는다 · API 목록에는 없다 · 발화 **전에**
  프로비저닝한다).

  🔒 **표를 도메인에 뒀다.** *"어떤 capability 가 저절로 도는가 · 언제"* 는 배선이 아니라
  제품 정책이다. SQL 옆에 두면 다음 사람이 구현 세부로 읽고 조용히 바꾼다.
  - `exe01` — `30 9 * * *`(KST). 오픈 준비 시간대. 더 이르면 전날 마감이 안 들어와 있다.
  - `mon03` — `0 10 * * 1`. 🔴 **매일이 아니다** — 공고는 주 단위로 갱신되므로 매일 돌리면
    같은 공고로 매일 알림이 가고, 그러면 점주가 알림함 자체를 안 보게 된다.

  ⚠️ **검사기가 세 가지를 각각 본다.** 하나만 보면 나머지는 **다른 자리에서** 다른 얼굴로
  실패한다: 카탈로그 천장 위반은 run 생성에서, 문법 오류는 스케줄러 로그에서, 그리고
  *"문법은 맞지만 안 걸리는 표현"*(`0 9 30 2 *` = 2월 30일)은 **아무 데서도** 실패하지
  않는다.

  🔒 **주체 id 를 되읽는다.** `ON CONFLICT DO NOTHING` 이라 이미 다른 id 로 주체가 있으면
  계산값이 조용히 버려진다 — 그것을 `identity_snapshot.actor_id` 에 실으면 **실재하지 않는
  주체를 가리키는 등록부 행**이 된다. 시연 테넌트가 정확히 그 경우다.

  🔒 **끈 것을 되켜지 않는다.** `DO UPDATE SET enabled=true` 였다면 점주가 끈 자동화가
  **다음 분에 저절로 켜진다** — 사용자의 선택을 Job 이 매분 되돌리고, 그 사실은 어디에도
  안 보인다. 뮤테이션으로 확인했다(둘 다 1 failed).

  🔒 스냅샷 조립기를 `runtime/automation_snapshots.py` 로 옮겨 **정본을 하나로** 뒀다 —
  복사했으면 `executable_digest` 를 싣는 자리가 둘이 되고, 갈리는 날의 증상은
  *"어떤 자동화만 run 이 안 생긴다"* 뿐이다.

  **👉 남은 것은 코드가 아니다**: 이 경로가 prod 에서 돌려면 B5(Cloud Scheduler 실배포)와
  C 그룹 시크릿이 있어야 한다.
- [x] **P2.5** **A5/A6 종료** (2026-08-29) — 신규 3파일 + 조립 배선, `test/unit/agents/test_kernel_tools_are_bound.py` (12 tests)

  🔴 **한때는 이어져 있었다.** `src/infrastructure/agents/inner_agent_tools.py` 가 스키마
  전용 스텁 4개를 선언하고 policy middleware 가 실행을 소유했는데, PLAN_44(`d009c83`)가
  에이전트 실행 층을 걷어내며 함께 사라졌다. 도너 엔진으로 갈아탄 뒤 아무도 다시 잇지
  않았고, 그래서 `Container.online_tools` 는 `retrieve_*` 5종 + `emit_signal` 뿐이었다.
  ⚠️ 그 흔적이 `__pycache__` 에 `.pyc` 로만 남아 있었다 — 소스 없는 `.pyc` 가 A5 의 실물
  증거였다.

  **되살린 구조(옛 설계 그대로)**:

  | 층 | 책임 |
  |---|---|
  | `agents/tools/kernel.py` | **스키마만** — 본문은 `RuntimeError` 로 fail-closed |
  | `agents/middleware/kernel_tools.py` | 봉투 조립 → 게이트웨이 인가 → 레지스트리 실행 |
  | `composition.build_agent_kernel_tools` | run 마다 그 둘을 만들어 driver 에 넘긴다 |

  🔒 **도구 본문에서 레지스트리를 부르지 않는다.** 부르면 HITL 이 도구 실행 *전에* 서지
  못한다 — 이 레포가 이미 겪은 [[two-guards-cancel-each-other]] 다. 미들웨어가 `handler`
  를 부르지 않으므로 스텁 본문은 정상 경로에서 **한 번도 실행되지 않는다.**

  🔴 **광고를 두 번 좁혔다 — 각각 다른 결함을 막는다.**

  | 좁힘 | 안 하면 |
  |---|---|
  | `policy.allowed_tools` | 테넌트가 안 준 도구를 모델이 계속 고르고 계속 거절당한다 |
  | `registry.resolve(name, capability)` | **mon03 이 peo01 도구를 본다** — 31개 스펙 중 8개가 capability 로 묶여 있고 그중 5개가 로컬 6종이다 |

  실측 결과: `mon03 → okf_search·draft_grant_match` · `peo01 → okf_search·propose_schedule`
  · `exe01 → check_manual_submission`. 🔒 판정을 복제하지 않고 **게이트웨이가 쓰는 그
  함수**(`registry.resolve`)로 묻는다 — 복제하면 둘이 갈릴 때 광고와 인가가 어긋난다.

  🔴 **`StaticToolRegistry()` 를 그냥 쓸 뻔했다.** 그러면 MCP 도구가 전부
  *"has no registered category/spec"* 로 DENY 된다 — A6 으로 **보여 주고서 막는** 상태다.
  run freeze 와 활성 실행이 쓰는 정본(`build_runtime_tool_registry(mcp_runtime)`)으로 바꿨다.

  🔒 **`build_knowledge_retrieval` 의 첫 호출자가 생겼다.** 검색측 injection 게이트를 단일
  경로로 강제하려고 만든 use case 인데 여태 **호출자가 0건**이었다 —
  `okf_search` 가 붙는 순간 그 게이트도 함께 켜진다([[readers-without-a-writer]] 의 반대편).

  ⚠️ **`kernel_tools_for` 를 필수로 만들자 호출 지점 11곳이 드러났다**(계획서가 예고한
  [[narrow-test-runs-hide-broken-doubles]]). 그 11곳에는 *"도구 없음"* 을 명시로 넣었다 —
  그 테스트들은 도구를 시험하지 않기 때문이다. 🔒 **그러고 나면 아무 테스트도 production
  이 진짜 도구를 준다고 말하지 않으므로**([[wiring-exists-vs-wiring-runs]]) 조립 지점을
  AST 로 보는 센서를 함께 뒀다 — 빈 람다로 바뀌면 빨개진다.

  🔒 승인 대기를 **성공으로 말하지 않는다**. `STAGE_AND_INTERRUPT`·
  `ENQUEUE_OUTBOX_AFTER_APPROVAL` 은 실행하지 않고 *"승인 뒤에 실행됩니다"* 를 돌려준다 —
  `executor_seam` 이 `approval:{id}` 를 돌려주는 것과 같은 이유다.
- [x] **P2.6** **A7 종료** (2026-08-29) — writer + 워커 + Job 진입점 + 배포 등재, 센서 3파일 (17 tests)

  **사슬**: `scripts/workers/refresh_agent_observations.py` → `composition.build_observation_projection_worker`
  → `ObservationWorker`(테넌트 순회) → `refresh_observations` → 투영기·읽기.

  🔴 **가장 중요한 것은 코드가 아니라 되돌린 설계다.**

  처음엔 투영을 `/tick` 안에 넣었다 — driver 에 `observations_for` 를 필수 인자로 더하고
  호출 지점 11곳을 고쳤고, 전부 초록이었다. 그런데
  `test/harness/test_donor_reachability.py` 가 그 자리에 **이미 판단을 적어 두고 있었다**:

  > 투영은 tick 안에서 돌 일이 아니다 — run 하나가 자기 사실을 만들어 자기가 읽으면
  > 그것은 관측이 아니라 **자기충족**이 된다. 제품 진입점은 **주기 실행 Job**이다.

  ⚠️ 그 말이 옳다. tick 안에서 하면 `StoreObservations` 의 `freshness_hours` 창과
  `stale_sources`(*"수집이 3주 멈췄다"* 를 잡는 장치)가 **통째로 죽은 코드**가 된다 —
  읽기 직전에 매번 새로 쓰면 관측은 결코 낡지 않기 때문이다. 그래서 배선을 전부 되돌리고
  형제 워커(`scripts/workers/run_dossier_worker.py`, P1.3)와 같은 모양으로 다시 만들었다.

  🥇 **산문 주석이 코드 결정을 되돌린 드문 사례다.** 그 센서가 빨개지지 않았다면 그 주석을
  읽을 일이 없었다 — [[register-gaps-as-sensors]] 의 가치가 *"공백을 알린다"* 를 넘어
  **"왜 그 공백인지를 그때 읽게 한다"** 는 것을 보여 준다.

  🔴 **공백의 모양이 예상과 달랐다(P2.2 재확인).** 투영기 호출자는 0건이 아니라 **데모
  1건**이었다. 그래서 부재보다 나쁘다 — 데모는 차 있고 프로덕션은 비어, **같은 코드가
  환경에 따라 다른 제품**이 된다. 증상은 오류가 아니라 침묵이다(도구가 `absent` →
  지시문이 *"확인 불가 → 알리지 않음"*).

  🔒 **`criteria=[]` 와 `criteria=None` 을 갈랐다.** 넷 중 셋만 제품 표에서 읽을 수 있고
  점검 기준은 표도 화면도 아직 없다(그 공백은 이미 등재돼 있다). 그런데 `project()` 는
  구획을 통째로 덮어쓰므로 **빈 목록을 넘기면 시연·수동으로 넣은 기준이 사라진다.**

  | 인자 | 뜻 | 결과 |
  |---|---|---|
  | `[]` | *"기준이 하나도 없다"* | 기존 기준을 **지운다** |
  | `None` | *"기준은 내 소관이 아니다"* | 기존 기준을 **그대로 둔다** |

  🔒 **센서 둘이 스스로 빨개져 갱신을 강제했다** — 계획서 Exit 3 이 예고한 그대로다:
  ① `test_agent_store_writer_gap.py`(P2.2 등재)가 빨개져 *"등재를 지우고 호출자를 지키는
  테스트를 남겨라"* 를 지시했고 ② `test_donor_reachability.py` 가 두 모듈이 도달 가능해진
  것을 알렸다. ③ 배포 쪽에서는 `test_backend_deploy_workflow.py` 의 배포 명령 **개수**
  단언(8→9)이 빨개져 새 Job 의 VPC 3종을 확인하게 했다.

  🔴 **내 스캐너가 [[grep-shaped-conclusions]] 에 걸렸다.** `build_observation_projection_worker`
  라는 **함수 이름**이 `observation_projection` 을 부분 문자열로 포함해서, 그 함수를
  import 하는 Job 스크립트가 *"투영기 호출자"* 로 잘못 잡혔다. 점으로 끊어 **모듈 경로
  조각**으로만 맞추도록 고쳤다.

  ⚠️ **`scripts/` 는 파일 단위로만 복사된다** — Dockerfile 에 COPY 한 줄이 없으면 Job 은
  만들어지고 실행 파일은 없다(PLAN_54 C9 Phase 7 에서 겪은 모양). 진입점·Job·Scheduler·
  이미지 4가지를 한 센서가 함께 고정한다.
- [x] **P2.7** **A4 종료** (2026-08-29) — cron 판정 + 스케줄러 + Job 진입점 + 배포 등재 + 쓰기 검증 (43 tests)

  **사슬**: `scripts/workers/run_automation_scheduler.py` → `composition.build_automation_scheduler`
  → `AutomationScheduler`(테넌트 순회 · cron 판정) → `AutomationEventWorker.handle`.

  🔴 **이것은 편의 기능이 아니라 인가 경계다.** 제품 경로가 만든 run 은 `actor_id=점주`
  를 싣고, 그 run 의 승인 행은 `requester_actor_id=점주` 가 된다. 검토함 질의는
  `requester_actor_id <> 조회자` 로 **그 행을 제외한다** — 자기가 낸 요청을 자기가 승인할
  수 없기 때문이다(직무분리). 그러니 고칠 자리는 질의가 아니라 **요청자**이고, 자율 run 은
  사람이 아니라 **서비스 주체**가 소유해야 한다. 이 Job 이 그 경로다.

  ⚠️ 그래서 이것이 없을 때의 증상은 *"승인 요청이 안 보인다"* 하나뿐이고, 그것은
  *"승인할 것이 없다"* 와 구별되지 않는다([[red-gate-hides-defects]]).

  🔴 **`cron_expr` 를 읽는 코드가 이번에 처음 생겼다** — 그리고 그 필드는 여태
  *"비어 있지 않다"* 만 검사받고 있었다. 즉 **`"매일 아침"` 도 저장된다.** 읽는 쪽이 없어서
  무해했던 것이지 옳았던 것이 아니다([[readers-without-a-writer]] 의 반대편: 쓰는 쪽만
  있고 읽는 쪽이 없던 필드). 스케줄러와 **같은 파서**를 등록 API 에 물려 저장 시점에 막았고,
  둘이 갈리지 않는지를 AST 로 고정했다.

  🔒 **파싱 실패는 건너뛰기가 아니라 오류다.** *"안 걸림"* 으로 접으면 그 자동화는 영원히
  안 돌면서 아무도 말하지 않는다. 오류로 세어 **종료 코드 1** 에 도달시킨다.

  🔒 **의존을 더하지 않고 40줄을 소유했다.** `croniter` 는 설치돼 있지 않고 필요한 것은
  표준 5필드의 부분집합(`*` · `n` · `*/n` · `a-b` · `a,b`)이다. 대신 지원하지 않는 문법
  (`L` · `W` · `#` · `@daily` · 요일 이름)은 **거절**한다.

  ⚠️ **표준 cron 의 함정을 테스트로 박았다** — 일(`day_of_month`)과 요일(`day_of_week`)이
  둘 다 지정되면 **OR** 다. AND 로 읽으면 `0 9 1 * 1` 이 *"1일이면서 월요일"* 이 되어 몇
  년에 한 번만 발화한다.

  🔒 **`event_id` 를 분에 결속했다** (`schedule:{automation_id}:{분}`). 같은 분에 Job 이 두
  번 돌아도 워커의 멱등 키가 같아 run 이 하나다 — 그래서 Scheduler 를 **매분**으로 두는
  것이 안전하고, 오히려 성긴 주기가 누락을 만든다(센서가 그 기본값을 고정한다).

  ⚠️ **`occurred_at` 에는 cron 버킷이 아니라 지금을 넣는다.** 워커가 `max_event_age=1h` 로
  낡은 이벤트를 거부하므로, 버킷(과거일 수 있다)을 넣으면 밀린 Job 이 통째로 거부된다.

  🔒 **시각은 서울이다** — 배포 Scheduler 도 `--time-zone "Asia/Seoul"` 이다. UTC 로 재면
  KST 00~09시에만 하루가 밀려 **낮에 확인하면 영원히 정상**으로 보인다
  ([[timezone-boundary-defects]]).

  **잔여(B5)**: 실제 Cloud Scheduler 배포. 코드·배선은 완결이고 그것은 GCP 트랙이다(U4).

- [x] **P2.8** **A10 종료** (2026-08-29) — OKF 인입·파기 워커의 Cloud Run Job + 이미지 push 경로 (배포 센서 8건)

  🔴 **이것이 배포 인계 문서의 차단 ②였다.** 진입점 둘과 전용 이미지는 2026-08-18~19 에
  이미 있었는데(`deploy/local/ingest-worker/Dockerfile` 이 파서 모델까지 굽는다)
  `backend-deploy.yml` 에 `okf` 문자열이 **0건**이었다. 증상이 두 방향으로 조용하다:

  | 없는 것 | 사용자가 보는 것 |
  |---|---|
  | 인입 Job | 업로드가 `pending` 으로 쌓이고 지식이 **영원히 안 들어간다** |
  | 파기 Job | 파기 요청은 접수·표시되는데 KP 인덱스의 문서는 **남는다**(GDPR) |

  🥇 **등재된 공백이 또 제 몫을 했다.** `test_okf_workers_have_no_production_job_yet` 이
  *잡이 없다*를 고정하고 **닫는 순간의 3단계**(이 목록 · PLAN_34 §A.12 · PLAN_00 §1.1)를
  docstring 에 적어 두었다. 배선하자 빨개졌고, 그래서 세 곳을 함께 갱신했다.
  같은 자리가 이제 **양성 센서**다 — 잡·스케줄·이미지 다이제스트·드리프트·주기 대소.

  🔒 **파기를 인입보다 자주 친다**(`*/5` vs `*/10`). 파기는 비용 0이고(모델을 안 부른다)
  늦으면 법적 의무가 밀린다. 인입 주기를 늘릴 때 파기까지 같이 늘리는 실수가
  자연스럽고 그 실수는 **오류가 아니라 지연**으로만 나타나므로 센서로 고정했다.

  🔒 **쓰기 DSN 을 API 에 주지 않는다.** 종전 센서에 `KP_DATABASE_URL` 이 파일 전체에
  없어야 한다는 근거 없는 한 줄이 있었는데, 그 **의도**는 *API 서비스에 KP 쓰기 권한을
  주지 않는다*이지 *이 문자열이 없다*가 아니다. 그래서 워커 잡을 더하는 정당한 변경이
  그것을 터뜨렸다 — 부재 단언을 의도 쪽으로 좁혔다(API deploy 블록 안만 본다).

  ⚠️ **취약점 게이트는 일부러 안 걸었다.** API 이미지는 HIGH/CRITICAL 에서 배포를
  막지만 워커는 torch·MinerU 등 수 GB ML 스택이라 같은 게이트면 **우리가 못 고치는
  CVE 로 배포가 상시 막힌다.** 보안 판단이라 사람이 정해야 하고, 그 부재를 테스트로
  등재했다 — 누가 붙이면 빨개져 예외 정책을 함께 정하게 한다.

  **잔여는 코드가 아니라 값이다**: `GCP_KP_INGEST_SECRET_REF`(KP **쓰기** DSN)와
  `GCP_OKF_*` 변수 4개가 protected `production` environment 에 있어야 한다(B6·D 그룹).


#### Exit
1. **관통 1회 실증** — 로컬 실 PG 에서 `graph_runs` · `approval_requests` · `outbox` 세 테이블 되읽기 첨부
2. `retrieve_*` 5종이 **데모 시드 없이** 비어있지 않은 결과를 준다
3. P2.2·P2.3 센서가 GREEN 전환 시 **스스로 빨개져** 갱신을 강제한다
4. 전체 pytest 1회 (계약 변경 — `ports`·카탈로그·컨테이너 시그니처)

---

### P3 — 에이전트 쓰기 개방 (U3)

**Goal**: 승인함에 에이전트가 만든 쓰기 카드가 뜨고, 승인하면 부작용이 일어난다.
**Status**: Complete (2026-08-29) — 부작용의 실증 한계는 outbox 적재(P3.2 참조)

#### 개방 범위 (U3·U6·U7 확정)

| 도구 | tier | capability | 판정 |
|---|---|---|---|
| `agent_execute` | commit R3 | `exe01` | ✅ **개방** — 사내 상태 변경 |
| `sandbox_execute` | commit R3 | `mon03` | 🟡 **B2 게이트 뒤** |
| `schedule_confirm` | commit R3 | `peo01` | ⚫ **제외** — peo01 은 결정론 경로 소유 (의도) |
| `notify_send_staff` | notify R3 | `peo02` | 🔄 **U8 로 in-app 경로만** |
| `notify_send` | notify R3 | 미배정 | ⚫ **제외** (U6·U8) |
| `commit_grant` | commit R3 | 미배정 | ⚫ **영구 제외** (U7) — P0.2 가 고정 |
| `mcp_notify` | notify R2 | `mon03` | 🟡 **B1 게이트 뒤** — 🔴 이 표에 **없던 것**(P3.1 이 유도로 찾았다) |
| `notify_in_app` | notify R2 | `exe01`·`mon03` | ✅ **개방** — U8 인앱 경로, P4 가 카드까지 연결 |

🔴 **이 표는 스스로를 셀 수 없었다.** 손으로 여섯을 적었는데 에이전트가 실제로
닿는 쓰기 도구는 **일곱**이었다 — `mcp_notify` 가 판정 없이 mon03 에 붙어 있었다
([[sync-list-cannot-count-itself]]). 그래서 P3.1 은 표를 검사하지 않고 **유도**한다:
`(지시문 매핑된 capability 의 tool_names) ∩ (TOOL_SPECS 중 commit·notify)`.

#### RED / GREEN
- [x] **P3.1** **종료** (2026-08-29) — `test/harness/test_agent_write_openings.py` (5 tests)

  🔴 **계획서가 적어 둔 두 가지를 먼저 정정한다.**

  ① *"승인함에 뜨는 문구"* 는 이미 있었다 — `test_approval_says_what_goes_out.py`(4) +
  `test_execute_approval_says_what_goes_out.py`(3)가 *"도구 이름을 내용으로 내지
  않는다"* 와 *"문장이 frozen preview 안에서 함께 이동한다"* 를 이미 건다.
  ② *"되돌림 안내"* 도 있었다 — PLAN_59 Phase 6 이 WCAG 2.2 AA **3.3.4** 근거로
  유예 창(`ApprovalQueue.tsx`)을 만들었고, **되돌릴 수 없는 것에만** 마찰을 준다.

  🥇 **그래서 실제 공백은 문구가 아니라 *무엇이 열려 있는지 아무도 세지 않는 것*
  이었다.** 위 개방 범위 표는 손으로 쓴 목록이라 스스로를 셀 수 없다 — 재 보니
  `mcp_notify` 가 판정 없이 하나 더 있었다.

  🔒 그래서 센서는 목록을 **유도**한다. 두 방향 모두 빨개진다:

  | 빨개지는 방향 | 무슨 일이 일어난 것 |
  |---|---|
  | 판정 없는 도구 | 쓰기 권한이 **판단 없이** 열렸다 |
  | 대상 없는 판정 | 도달 불가가 됐는데 판정이 남아 **지키는 척**한다 |

  ⚠️ **`peo01` 이 왜 안전한지도 여기서 드러난다.** `schedule_confirm`(commit R3)을
  선언하지만 **지시문 매핑이 없어** 도달 불가다. 즉 그 제외는 정책이 아니라
  *매핑의 부재*가 지키고 있다 — 누가 `peo01` 을 매핑하면 R3 commit 이 **조용히**
  열린다. 뮤테이션으로 확인했다: 매핑을 더하자 2건이 빨개진다.

  🔒 `commit_grant` 를 exe01 에 몰래 붙이는 뮤테이션도 2건을 죽인다(발화 개수의
  모양이 맞다, [[mutation-instrument-lies]]).
- [x] **P3.2** **개방 완료 · 실증은 outbox 까지** (2026-08-29)

  개방은 이미 돼 있었다 — `agent_execute` 가 exe01 카탈로그에 있고(PLAN_58 Phase 6.6)
  지시문도 매핑돼 있다(Phase 6.7). 승인 뒤 경로는 `test/integration/
  test_executor_seam_pg.py`(5, 실 PG)가 건다: 승인 행 생성 · 멱등 · payload 바꿔치기
  거부 · **승인된 run 이 재개되면 점주가 승인한 outbox job 을 보고** · 반려는 거절.

  🔴 **그 너머는 이 레포가 말하지 않는다.** P3.3 이 실측한 대로 `agent_execute`
  job type 을 분기하는 dispatcher 가 **0개**이고 최종 목적지는 범용 서명 HTTPS
  릴레이다. 즉 *"승인 → outbox 적재"* 까지가 이 레포의 실증 한계이고, 그 뒤는
  **B 그룹(외부 인프라)** 이 소유한다. 실증을 여기서 끊는 것이 정직하다 —
  릴레이를 페이크로 세워 초록을 만들면 [[wiring-exists-vs-wiring-runs]] 다.
- [x] **P3.3** **종료** (2026-08-29) — `test/unit/agents/test_agent_notify_channel_binding.py` (4 tests)

  🔴 **계획서의 전제를 먼저 정정한다 — `notify_send_staff` 는 알림 경로가 아니다.**
  그것은 `TOOL_SPECS` 의 `notify` 범주 R3 도구라 **직접 실행되지 않는다**
  (`_execution_authorized`: `EXECUTE_SYNC` 이거나 서명된 receipt 를 든 `sandbox_execute`
  만 통과). 설령 인가돼도 핸들러 표에 없어 `unknown_tool` 로 **명시 거절**한다 —
  두 겹 다 fail-closed 이고 조용한 성공이 아니다.

  에이전트가 실제로 알림을 내보내는 자리는 **도너 `NotifierPort` 접합부**
  (`ChannelBoundNotifier`)다. U8 을 지켜야 하는 곳도 거기다.

  🔴 **그리고 그곳의 U8 은 "정책" 이 아니라 아무도 채우지 않는 기본 인자였다.**
  `build_agent_notifier(..., channel: str = "app")` 이고, `src/` 전체에서 그 함수의 호출
  지점은 **딱 하나**(`composition.py:3274`)인데 `channel=` 을 넘기지 않는다
  ([[hard-fail-default-needs-a-supplier]]).

  ⚠️ **형제 파일이 이것을 못 본다.** `test_notifier_seam.py` 의 11 tests 는 채널을
  **인자로 받아** 갈래를 검증하므로, 누가 호출 지점에 `channel="kakao"` 한 줄을 더해도
  **전부 그대로 초록**이다. 조립을 보는 눈이 따로 필요했다.

  🔒 **봉인은 코드를 지우는 것이 아니다.** 외부 갈래(항상 outbox 경유)는 남겼다 — 그것이
  승인·감사·재시도 경계이고, 지우면 나중에 여는 사람이 **직접 발신**을 새로 짤 것이다.
  막는 대신 **바뀌면 말하게** 했다.

  🔴 **덤으로 드러난 것: 외부 갈래에는 아직 도착지가 없다.**

  | | 실측 (2026-08-29) |
  |---|---|
  | `agent_notify` 를 **만드는** `src/` 파일 | 1개 (`notifier_seam.py`) |
  | 그 job type 을 **분기하는** dispatcher | **0개** — 워커가 특별 취급하는 것은 `aggregate_saga` 뿐 |
  | 최종 목적지 | 범용 서명 HTTPS 릴레이 — `payload_ref` 만 넘긴다(job type 무관) |

  즉 외부 채널을 열면 알림이 outbox 에 쌓여 범용 엔드포인트로 던져지고, **그 너머가
  카카오를 보낼 줄 아는지는 이 레포가 말하지 않는다.** U8 이 풀릴 때 함께 만들어야 하는
  조각이라 그 부재를 **등재**했다 — 누가 `agent_notify` 를 다루기 시작하면 빨개진다
  ([[register-gaps-as-sensors]]).

  🔒 대조군은 합성 호출을 **본문이 쓰는 바로 그 함수**에 먹인다(`kakao` 는 잡히고 `app` 은
  안 잡힌다). 판정 로직을 대조군이 복제하면 둘이 같이 틀려도 둘 다 초록이다.
- [x] **P3.4** **종료** (2026-08-29) — `test/unit/kernel/test_sandbox_absence_is_explicit.py` (4 tests)

  🔴 **동작은 이미 옳았는데 테스트가 0건이었다.** `ToolExecutionRegistry` 는 샌드박스
  어댑터가 없으면 `sandbox_adapter_unavailable` 로 거절한다(`tool_execution.py:291`).
  그런데 그 문자열은 전 트리에서 **production 한 줄뿐**이었다 — 누가 그 분기를 지우거나,
  `None` 을 조용한 성공으로 바꾸거나, 예외로 바꿔도 **아무도 말하지 않았다.**

  ⚠️ 셋이 서로 다른 제품이 된다:

  | 어댑터 부재 시 | 사용자가 보는 것 |
  |---|---|
  | 조용한 성공 | 에이전트가 *"실행했습니다"* 라고 말한다 — **거짓 보고** |
  | 예외 | run 이 통째로 죽는다 — 다른 도구까지 못 쓴다 |
  | ✅ 명시적 거절 | *"이 도구는 지금 없다"* — 다른 길을 찾거나 사람에게 넘긴다 |

  §1 T2 가 요구하는 *"조용한 fail-open 도, 전체 기동 실패도 아닌 명시된 상태"* 가 셋째다.

  🔒 **두 겹을 함께 고정했다** — ① 어댑터가 없으면 `supported_tools` 에서 **광고되지
  않고**(모델이 없는 도구를 고르지 않게) ② 그래도 불리면 **명시적으로 거절**한다(낡은
  계획이 부를 때를 위해). 앞만 있으면 부르는 순간 무슨 일이 날지 모르고, 뒤만 있으면
  모델이 계속 그 도구를 고른다.

  🔒 **부재와 미인가를 갈랐다.** 같은 `success=False` 라도 뜻이 정반대다 — 하나는
  *"게이트가 열리면 된다"*, 다른 하나는 *"이 호출은 애초에 허용되지 않는다"*. 한
  문자열로 접으면 운영자가 무엇을 해야 할지 알 수 없다
  ([[permanent-block-vs-transient-failure]]).

  ⚠️ **테스트를 쓰다 한 번 헛짚었다.** 봉투와 다른 테넌트(`FakeTenantScope("t1")`)로
  스코프를 만들었더니 레지스트리가 `tenant_scope_mismatch` 로 **먼저** 막아 어댑터 부재
  분기에 닿지 못했다 — 초록이었지만 그것은 샌드박스가 아니라 **스코프 검사**를 시험한
  것이다. 같은 테넌트로 고쳤다.

  🔒 양성 대조 둘 — 어댑터가 **있으면** 광고되고 실제로 그쪽으로 간다. 없으면 위
  단언들이 *"이 도구는 무엇을 해도 안 된다"* 와 구별되지 않는다(오타 하나로 영원히 통과).

#### Exit
1. 개방 도구마다 **승인 → 부작용 → 되읽기** 1회
2. 제외 도구마다 **센서 + 뮤테이션** (넣으면 빨개진다)
3. `pytest -m security` 초록 — 자동제출 T3 금지 불변식 유지

---

- [x] **P6.8** **A12 종료** (2026-08-29) — 인건비 **총액** + 게이트 갈림 2건 정정

  🔴 **먼저 내 측정이 틀렸다는 것부터 적는다.** 진단서는 A12 를 *"LAB-01 화면(인건비
  요약, S11)이 없다"* 로 적었고 나도 `web/app/labor/` 가 없는 것을 보고 그대로 읽었다.
  **디렉터리를 본 것이지 렌더를 본 것이 아니었다**([[grep-shaped-conclusions]]).
  `/labor` 는 `[surface]` 를 타고 `LiveFeatureSurface` 가 직원별 급여 초안을 이미
  그리고 있었다 — 금액은 `gross` 키의 유무로 **올바르게 가려진 채로**.

  🚨 **그 오독으로 위험한 것을 만들 뻔했다.** 새 BFF(`/api/labor/payslips`)와 요약
  컴포넌트를 만들어 금액을 그렸는데, 라이브 spec 이 *"검수 전인데 금액이 보인다"* 를
  단언하고 있었다. LAB-01 은 독립 노무 전문가 서명 전까지 금액을 내보내지 않는다.
  즉 **이미 게이트된 데이터를 게이트 없이 여는 두 번째 문**이 될 뻔했다 — 전부 지웠다.

  **실제로 없던 것은 총액 하나였다.** 카드가 직원별 금액을 그리는데 지표 줄은
  **개수**만 셌다(상태·초안 수·차단 수). *"다 합치면 얼마인가"* 가 점주가 이 화면에
  오는 이유인데 아무도 답하지 않았다. 같은 게이트 아래에서 더한다:

  | 상황 | 총액 칸 |
  |---|---|
  | 전원 검수 완료 | `2,000,000원` |
  | **한 명이라도** 가려짐 | `검수 전 비공개` — 부분합을 총액으로 말하지 않는다 |
  | 초안 0건 | `아직 계산 전` — `0원` 과 다른 사실이다 |

  🔒 두 번째 줄이 핵심이다. 보이는 것만 더한 수는 화면에서 총액과 **똑같이 생겼고**,
  그 차이는 사장님이 자금을 잡을 때 드러난다. 합계가 검수 게이트를 우회하면 게이트를
  우회하는 것과 같다(`live-feature-types.test.ts` 3건).

  ### 덤으로 드러난 게이트 결함 둘

  **① 기능 플래그가 형제를 놓쳤다** — `/v1/labor/close` 는 `F04_PAYROLL_CLOSE_READ`
  뒤인데 `/v1/labor/payslips`(GET·POST)는 접두사에 안 걸려 **게이트 밖**이었다.
  미매핑 경로는 그냥 지나간다(`main.py` — `required is not None`). 즉 **직원별 급여
  행이 마감 요약보다 덜 잠겨** 있었다 — 민감도는 정반대다. 접두사를 `/v1/labor/` 로
  넓혔다.
  ⚠️ 그 함정은 **같은 파일 바로 아래 주석이 두 번 기록**해 두었는데도
  (`margins`→`margin-trend`, `automations`→`automation-inbox`) labor 줄만 좁게
  남아 있었다 — **경고가 이웃에 있어도 옮지 않는다.** 그래서 산문 대신 목록으로 센다:
  `test_feature_gate_families.py` 가 게이트 있는 형제와 없는 형제가 **섞인** 자리를
  유도해 고정한다. 지금 **25경로 · 4가족**이 그렇게 섞여 있다(대부분 `미판정`으로
  등재 — 고치라는 뜻이 아니라 **새로 섞이면 말하겠다**는 뜻이다).

  **② 노출 경계에 문이 둘인데 잠긴 것은 하나다** — `PayrollCloseGate.amounts_exposable`
  (*"급여 금액을 점주에게 노출해도 되는가"*)은 도메인의 1급 필드이고 소비자가
  **정확히 하나**(`get_payroll_close`)다. 형제 `list_payslips` 는 같은 금액을 조건
  없이 돌려준다.
  🔒 **여기서 좁히지 않았다** — `list_payslips` 는 직원 본인도 부르고(자기 것만),
  `amounts_exposable` 은 문구상 *"점주에게"* 판정이다. 직원의 본인 정보 열람권에
  같은 게이트를 씌우는 것은 노무사법·개인정보 양쪽에 걸리는 **다른 질문**이라
  코딩 에이전트가 단독으로 정할 자리가 아니다.
  👉 `test_payslip_disclosure_boundary.py` 가 등재한다 — **웹 소비자가 생기는 순간**
  (= 이 경계가 실제 위험이 되는 순간) 빨개져 판단을 강제한다.

- [x] **P6.9** **A13 종료** (2026-08-29) — 리뷰 웹훅 Postgres 어댑터 + 마이그레이션
  `0095` + 실 PG 통합테스트 10건

  🔴 **차단 사유가 낡아 있었다.** 등재 센서는 *"이 기계에 테스트 Postgres 가 없다
  (Docker 컨테이너 0개 · 네이티브 설치 없음)"* 라고 적어 두었는데, 같은 세션에서
  실 PG 통합테스트를 계속 돌리고 있었다. 없는 의존을 차단으로 적어 두면 그 항목은
  **아무도 다시 재지 않는다**([[missing-dependency-is-not-a-blocker]] — 이 레포에서
  같은 오진을 두 번 했고 실제 차단은 사람 결정과 과금뿐이었다).

  🥇 **등재 센서가 세 번째로 제 몫을 했다.** *"어댑터가 생기면 빨개진다"* 고 적고
  닫는 순간의 3단계(조립 배선 · 실 PG 테스트 · 계획서 갱신)를 docstring 에 남겼는데,
  어댑터를 쓰자 정확히 그렇게 됐다. 파일은 이제 `test_review_webhook_wiring.py` 로
  이름이 바뀌었고 **공백의 부재가 아니라 배선의 존재**를 센다 — 되깨지는 방향이
  조용하기 때문이다(어댑터가 남아도 `service=None` 이면 503 이고, 증상은
  *"플랫폼이 안 보낸다"* 로 보인다).

  ### 구현에서 갈린 판단 하나

  멱등 유일성을 등재 센서의 체크리스트(`(tenant_id, event_id)`)가 아니라
  **`(tenant_id, platform, event_id)`** 로 잡았다. 이 레포의 기존 서명 인입
  (`pos_webhook_events`)이 공급자별로 잡고, 외부 id 공간은 플랫폼마다 다르다 —
  🔴 전역 유일이면 네이버의 `12345` 가 구글의 `12345` 를 막고, **그 거부는 200
  `duplicate` 로 나가서 조용하다**(상대는 성공으로 읽고 재전송하지 않는다).
  좁히는 쪽이 안전해 보이지만 여기서는 좁힘이 곧 **손실**이다.

  ### 실 PG 로 확인한 경계

  | 무엇 | 결과 |
  |---|---|
  | 서명 인입 1회 | 202 · `reviews` 1행 · `review_webhook_events` 1행 · 원문 아닌 참조 |
  | 같은 이벤트 재전송 | **200 duplicate** — 4xx 면 상대가 영원히 재시도하거나 끊는다 |
  | 다른 플랫폼 같은 id | 202 (위 판단의 실증) |
  | 서명 실패 | 401 · **아무것도 안 남는다** |
  | 남의 테넌트 연결 | 404 (RLS 0행) — 403 이면 *"있긴 있다"* 를 흘린다 |
  | 비활성 연결 | 부재와 **같은 404** |
  | 동의 없음 | 403 — 연결 생성이 동의를 뜻하지 않는다(컬럼 기본값 거짓) |
  | 빈 배치 | 422 · 멱등 행도 안 남는다(남으면 재전송해도 영원히 복구 안 됨) |
  | 원문 시크릿 저장 | CHECK 위반 — `cred://` 참조만 |

  🔒 **어댑터가 규칙을 다시 쓰지 않는다.** 재생 창·스코프 대조·동의·중복 판정은
  전부 순수 계약(`ingest_review_webhook`)이 소유하고 어댑터는 셋(`verify_signature`·
  `normalize`·`persist_if_absent`)만 채운다. 센서가 그 성질을 고정한다 — 두 벌의
  규칙은 **한쪽만 고쳐진 채로 둘 다 맞아 보인다**.

  **잔여는 값이다**: `REVIEW_WEBHOOK_SECRET_REFS_JSON`(플랫폼별 HMAC 시크릿)과 실제
  플랫폼 연동 계약. 미설정이면 서명 검증이 **항상 거짓**이라 401 로 fail-closed 한다.

- [x] **P7.6** **A14 종료 — 단, 진단이 물은 것의 절반만** (2026-08-29)
  `test/harness/test_security_gate_scope.py` (3 tests)

  진단은 *"무엇이 보안 게이트인지 범위 불명"* 이라 적었다. 두 가지를 재고 하나는
  **하지 않기로** 했다.

  **① 조용한 skip 은 없었다** — `test/security/` **82파일 전부** 마커를 달고 있다
  (실측). 즉 출시 게이트가 그 디렉터리를 통째로 건너뛰는 일은 지금 없다.
  현재 `-m security` 는 **144파일 · 534테스트**를 돈다(같은 실측).

  **② 범위 정의는 하지 않았다.** *"보안 불변식을 단언하는데 마커가 없는 테스트"*
  를 이름 휴리스틱으로 세자 373건이 나왔는데 상당수가 오탐이었다 — 신호 `rls` 가
  **u`rls`** 에 걸렸다([[grep-shaped-conclusions]], 같은 세션 두 번째).
  🔒 오탐을 걷어내도 *"이것이 출시 보안 게이트인가"* 는 **제품·보안 판단**이지
  스캐너가 정할 일이 아니다. 200여 개에 마커를 다는 것은 범위를 정의하는 것이
  아니라 **정의한 척하는 것**이다.

  🥇 **대신 줄어드는 것을 막았다.** 범위를 정의하는 것과 범위가 조용히 줄어드는 것을
  막는 것은 다른 일이고, 뒤쪽은 지금 할 수 있다. 실제 위험의 모양:

  > 보안 테스트가 삭제되거나 마커를 잃는다 → `-m security` 가 **더 적게 돌고**,
  > 그래도 **초록**이다. 사라진 테스트는 실패하지 않는다.

  ⚠️ 개수를 **등식으로 못박지 않았다**(하한이다). 정확히 같기를 요구하면 보안
  테스트를 더할 때마다 빨개지고, 사람들이 그 실패를 반사적으로 숫자만 고쳐 넘기게
  된다 — 그러면 진짜 감소도 같은 손짓으로 지나간다.

  🔒 양성 대조가 **두 형태를 다** 본다(모듈형 `pytestmark` · 데코레이터형). 하나만
  보면 다른 쪽 파싱이 깨져도 조용하고, 이 레포는 두 형태를 섞어 쓴다.

  **👉 남은 절반은 사람 것이다**: *어떤 불변식이 출시 보안 게이트인가* 를 정하는 일.
  정해지면 이 파일의 하한을 올리고 그 목록을 등재하면 된다.

---

### P4 — 알림이 사람에게 닿는다 (A9, U8 로 승격)

**Goal**: 에이전트가 만든 알림이 사용자 눈에 보인다.
**Status**: Complete (2026-08-29)

#### 문제의 정확한 모양
`notification_deliveries` 는 **writer 가 여럿**(`drivers/notify.py:69` · `runtime/tool_execution.py:214` ·
`runtime/schedule_approval.py:479`)인데 **`web/` reader 가 0건**이다. 알림함
(`web/app/notifications/page.tsx`)은 **브리핑을 재단한 뷰**이고, 그 설계에는 명시적 근거가 있다 —
*"알림을 따로 쌓으면 같은 사건이 두 개의 할 일로 보인다"*(`notification-inbox.ts:1-20`).

🔴 **두 옳은 설계가 충돌한다.** 단일 원천(브리핑) vs 에이전트 알림의 도달.

#### RED
- [x] **P4.1** 소비자 쪽 검증 — **완료** (2026-08-29). 진단을 소비 지점에서 하자 결함이
  한 겹 더 있었다: `notification_deliveries` 에 reader 가 없는 것뿐 아니라, 카드를
  조립하는 `_progress_item` 이 제목과 한 줄을 **하드코딩**하고 있었다. 즉 알림은
  저장까지 되고 **문구만 버려졌다**([[parser-discards-what-backend-sends]] 의 거울상 —
  이번엔 소비 지점이 버렸다).

  센서: `test/integration/test_briefing_agent_notification_pg.py`(7, 실 PG 관통) ·
  `test/unit/api/test_progress_card_speaks.py`(4, 카드 조립 우선순위).
  🔒 **실 PG 로 짠 이유**: 이 경로의 실패는 전부 **조용한 0행**이다(인자 순서 · RLS ·
  `status` 절). 셋 다 예외를 내지 않고 종전 문구로 되돌아갈 뿐이라 fake 는 전부
  통과시킨다([[wiring-exists-vs-wiring-runs]]).

#### GREEN
- [x] **P4.2** **판정 완료 = ⓑ** (2026-08-29) — 근거는 원칙이 아니라 **컬럼**이다

  계획서는 *"ⓑ 가 단일 원천 원칙을 지킨다"* 는 **선호**를 적어 두었다. 선호는 근거가
  아니므로 측정으로 닫았다.

  🔴 **ⓐ 는 원칙 이전에 스키마가 허락하지 않는다.** 브리핑(`api/manager.py`)이 원천
  테이블에서 반드시 얻어야 하는 것이 둘인데, `notification_deliveries`
  (`0015_phase2_platform.sql:107`)에 **둘 다 없다**(이후 `ALTER` 도 0건):

  | 필요한 것 | 브리핑이 어디에 쓰나 | 없으면 |
  |---|---|---|
  | `run_id` | `NOT EXISTS (approval_requests … run_id=run.run_id)` | **중복을 막을 키가 없다** — 승인 알림이 승인 카드와 두 개로 뜬다 |
  | `store_id` | `run.store_id = ANY(%s::uuid[])` | **매장을 가릴 수 없다** — 다점포 점주 브리핑에 출처 모를 카드가 섞인다 |

  🥇 두 번째가 특히 무겁다. 이 레포는 *"다점포 점주에게 인건비는 늘 1호점이었다"* 를
  이미 겪었고, **조용히 틀린 매장을 보여 주는 것은 오류 화면보다 나쁘다.**

  🔒 판정을 `test/harness/test_notification_source_of_truth.py` (3 tests)로 고정했다:
  ① 두 컬럼의 부재 ② 브리핑이 **실제로** 그 둘로 중복 제거·스코프를 한다는 것
  (안 그러면 `_BRIEFING_NEEDS` 는 내가 고른 두 단어일 뿐이다) ③ 알림함의 단일 원천
  근거 문구가 살아 있는가(주석은 사라져도 테스트를 깨뜨리지 않는다).
  뮤테이션 확인: 실재 컬럼(`status`)을 넣자 즉시 빨개진다.

  ✅ **ⓑ 구현 완료** (2026-08-29, 마이그레이션 `0094`). 그리고 **판정이 한 번 다시
  이뤄졌다** — `run_id` 를 추가하자 위 센서가 스스로 빨개져, 컬럼을 더한 사람이 판정문을
  읽고 다시 판단하게 만들었다. 🥇 등재된 공백의 진짜 값어치가 여기 있다: 공백을 막는
  것이 아니라 **닫히는 순간 근거를 다시 읽게 하는 것**이다([[register-gaps-as-sensors]]).

  재판정 결과는 **그대로 ⓑ**, 근거는 더 좁아졌다 — ⓐ 가 요구하던 둘 중 **하나만**
  필요했다:

  | ⓐ 가 요구하던 것 | ⓑ 에서는 |
  |---|---|
  | `run_id` — 중복 제거 키 | **필요하다** → 추가 |
  | `store_id` — 매장 스코프 | **필요 없다.** 카드 주인이 run 이라 `run.store_id` 가 가른다 |

  🔒 그래서 `store_id` 를 **일부러 넣지 않았고, 그 부재가 이제 판정의 증거다** —
  알림이 스스로 스코프할 일이 없다는 것이 곧 *"원천이 아니라 부속"* 이라는 뜻이다.

  🥇 **웹은 한 줄도 고치지 않았다.** 기존 카드 필드(`title`·`one_line_impact`·
  `agent_work_summary`)로 흐르므로 알림함 4분류 렌더링을 그대로 탄다 — ⓑ 를 고른
  대가가 여기서 돌아왔다.
- [x] **P4.3** 중복 금지 원칙 회귀 센서 — **완료**. 알림은 새 카드를 만들지 않고 기존 run
  카드에 문구만 얹으므로 중복이 **원리적으로** 불가능하다. 같은 run 에 알림을 둘 넣어도
  카드 수가 그대로임을 고정한다(`test_the_notification_does_not_create_a_second_card`).

  🔒 뮤테이션으로 단언이 공허하지 않음을 확인했다 — 조인 절 · `target_ref` 절 ·
  `status` 절을 각각 죽이자 1 · 6 · 1 건이 빨개졌다(발화 개수의 모양이 맞다,
  [[mutation-instrument-lies]]).

#### Exit
1. 에이전트 알림 1건이 알림함 4분류 중 하나에 뜬다 (브라우저 실증)
2. 중복 0 — 같은 사건이 브리핑·알림함에 **한 번**

---

### P5 — LLM 이 실제 답변을 한다

**Goal**: 템플릿 문장이 아니라 모델이 쓴 문장. 숫자는 인용만.
**Status**: ✅ **P5.1·P5.2·P5.3 실행 완료** (2026-08-29)
> ⚠️ **이 줄은 2026-08-30 재진단이 고쳤다** — `Pending` 인 채로 세 항목이 커밋돼 있었다
> (`d924143`·`6400307`·`66a1c77`, 그리고 후속 수정 `60a50d9`).
> 🔒 **회계는 닫혔고 집행은 아니다**(P5.3) — 월 누적으로 막는 자리는 지금도 0곳이고
> 그 부재를 `test_cost_still_blocks_nothing` 이 등재한다.
**Owner plan**: 🔒 **`PLAN_58 Phase 3b` 가 소유한다** — 여기서 중복 정의하지 않는다

- [x] **P5.1** 봉인 해제 — **종료** (2026-08-29). 계획서가 판정한 대로 *"우회하지 말고 넓혔다"*

    🔒 **봉인 문구가 둘을 함께 묶고 있었다** — *"숫자와 문장은 결정론적으로 만든다"*.
    지금은 **숫자만** 묶는다. 문장은 `AnswerPhrasingPort` 가 **계산이 끝난 뒤** 다시 쓴다.

    | 그때 | 지금 |
    |---|---|
    | 모델은 문장을 만들지 못한다 | 모델은 **계산이 끝난 뒤에만** 문장을 만든다 |
    | 숫자는 f-string 이 만든다 | 숫자는 **여전히** 계산이 만든다 |
    | — | 인용 안 된 숫자가 있으면 그 문장을 **버린다** |

    🥇 **보장이 프롬프트로 옮겨 가지 않은 것이 이 작업의 전부다.** 프롬프트의
    *"숫자를 지어내지 마라"* 는 부탁이지 강제가 아니다. 강제는
    `src/domain/services/numeric_citation.py` 가 하고, **막는 자리는 유스케이스**다 —
    검사하지 않는 어댑터를 꽂아도 지어낸 숫자는 못 나간다(유닛이 그 대역으로 확인한다).

    ⚠️ **거절·UNKNOWN 은 넘기지 않는다.** 권한·부재에 대한 진술이라 말투를 부드럽게 하면
    뜻이 바뀐다 — *"권한이 없어요"* 가 *"곧 보여드릴게요"* 가 되면 점주는 기다린다.

    🔴 **`request_id` 가 분류기와 갈라져야 한다**(`asst:phrase:…`). 같으면 예약 원장이
    중복으로 막아 **문장 생성이 전부 조용히 죽는다**(화면은 결정론적 문장으로 멀쩡하다).
    PLAN_58 3a 의 실측 교훈이 그대로 재현될 자리였다.

    **자산** — 33 tests: `numeric_citation.py`(도메인 9) ·
    `model_phrasing.py`(어댑터 13) · `test_assistant_service_ports.py`(**조립 6**) ·
    `test_answer_numbers_stay_computed.py`(봉인 센서 5, 구 센서를 개정).

    🔒 **뮤테이션 4회 전부 잡혔다**(복원 확인): ① 인용 검사 제거 → 2 failed
    ② 거절도 다시 쓰기 → 3 failed ③ 검증기 무력화 → 8 failed
    ④ 작성기를 유스케이스에 안 넘김 → 1 failed.

    🥇 **④ 를 일부러 넣었다.** 같은 날 인접한 자리에서 *"만들어 놓고 안 넘기는"* 결함에
    당했다(P5.3 의 `budget_ledger` 주입). 소스를 읽는 센서는 그때 초록이었다 —
    그래서 이번에는 조립을 **런타임으로** 확인한다([[wiring-exists-vs-wiring-runs]]).
- [~] **P5.2** 🔴 **숫자 인용 검증기를 같은 커밋에** — 봉인을 풀면서 이것을 안 만들면 **환각 방어가 함께 사라진다**. PLAN_58 에 뮤테이션 절차까지 적혀 있다
  - **그 경고를 센서로 옮겼다** (2026-08-29) — `test/harness/test_answer_text_stays_deterministic.py` (3 tests)

    🔴 **봉인을 지키는 테스트가 0건이었다.** 봉인을 언급하는 `src/` 파일은 5개인데
    `test/` 는 0개이고, 숫자 인용 검증기도 전 트리 0건이다. 즉 지금 누가 P5.1 을 하면서
    P5.2 를 잊으면 **환각 방어가 함께 사라지고 아무도 말하지 않는다.** 계획서의 경고는
    산문이라 아무것도 강제하지 않았다([[산문 규칙은 가드가 아니다]]).

    🔒 **봉인의 정체는 프롬프트가 아니라 구조다.** `AnswerStoreQueryUseCase` 는 포트를
    **둘만** 받는다(`reader`·`classifier`) — 모델 게이트웨이가 없고, 답변 문장은 전부
    계산된 값 위의 f-string 이다. 센서가 그 구조를 고정한다: ① 포트 집합 ② 이름으로
    한 번 더(포트 이름을 바꿔 모델을 숨기는 우회) ③ 검증기 부재의 등재.

    🥇 **막는 것이 목적이 아니다.** P5 는 열려야 하는 기능이므로, 센서는 열리는 순간
    **무엇이 함께 와야 하는지**를 말한다 — 검증기·뮤테이션 1회·비용 계측(P5.3)·설명 갱신.
    뮤테이션 확인: 포트에 `ModelGatewayPort` 를 더한 척하자 즉시 빨개진다.

    ✅ **그 뒤 P5.1 을 실행했다**(2026-08-29). 이 센서는 파일 이름이 사실과 어긋나
    `test_answer_numbers_stay_computed.py` 로 바뀌었고(문장은 이제 결정론적이지 않다),
    내용은 *"열렸고 대신 무엇이 지키는가"* 로 다시 썼다 — 이 문단이 지시한 4가지를
    그대로 따랐다.
- [x] **P5.3** 비용 계측 — §12.2-3(*"대화 경로 지출이 월 예산에 안 쌓인다"*) **종료** (2026-08-29)

    🔴 **진단이 말한 공백보다 넓었다.** *"대화 경로가 안 쌓인다"* 는 문장은 읽는 사람에게
    **다른 경로는 쌓인다**는 뜻을 준다. 실측하면 아니었다 — 기간 지출을 합산하는 질의가
    **전 트리 0건**이었고, 대시보드 응답의 `model_budget_usage_krw` 는 **하드코딩된
    `None`**, 그 블록(`tenant_policy_quota`)을 읽는 **화면은 0개**였다. run 경로도 행만 남기고 아무도 세지 않았다. 이름이 `monthly_*` 라 읽는 사람이
    반대를 가정한다([[상한의 출처를 물어라]] 의 사촌).

    | 무엇 | 고치기 전 | 지금 |
    |---|---|---|
    | 기간 지출 합산 질의 | 0건 | 대시보드 1건(두 원천 UNION) |
    | 대화(run 없음) 지출 기록 | 없음 | `model_spend_events`(0096) |
    | 대시보드 이번 달 사용액 | `None` | 두 원천의 합, **서울 기준** 달 경계 |
    | 비용으로 막는 자리 | 0곳 | **여전히 0곳** — 아래 참조 |

    🔒 **새 표가 필요했다.** `model_budget_reservations` 는 PK·FK 에 `run_id` 가 있어
    대화가 들어갈 수 없다. 넣으려고 질문마다 `graph_runs` 행을 만들면 브리핑의
    *"자동 처리 중"* 이 질문 수만큼 오른다 — 회계를 얻으려고 제품 화면을 거짓말하게
    만드는 교환이다. 판정 규칙은 복제하지 않고 in-memory 원장에 **위임**한다.

    🔴 **여기서 결함이 하나 나왔다 — 주입이 조용히 버려지고 있었다.**
    `build_model_gateway(budget_ledger=…)` 안의 대입이 `if conn_factory is not None:`
    **안**에 있었고 대화 경로는 `conn_factory` 를 일부러 넘기지 않으므로, 호출부에
    원장이 적혀 있는데 게이트웨이는 기본 in-memory 를 썼다([[배선이 있다 ≠ 배선이 돈다]]).
    ⚠️ 그동안 **소스를 읽는 센서는 초록이었다** — 호출 모양은 옳았기 때문이다. 그래서
    센서를 런타임으로 바꿨다(`build_model_gateway(budget_ledger=표식).budget_ledger is 표식`).
    증상은 오류가 아니라 **빈 표**이고, 그것은 *"아직 안 썼다"* 와 같은 화면이다.

    ⚠️ **회계이지 집행이 아니다.** 월 누적으로 막는 자리는 지금도 없다(막는 것은
    `max_runs_per_day` 하나). 그 부재를 `test_cost_still_blocks_nothing` 이 **등재**한다 —
    그 단언이 빨개지면 그것은 결함이 아니라 *"누군가 집행을 만들었다"* 는 뜻이다
    ([[공백을 센서로 등재하라]]).

    | 자산 | 무엇 |
    |---|---|
    | `…/migrations/0096_model_spend_events.sql` | append-only(app 에 UPDATE·DELETE 없음)·RLS·`actor_id` 없음 |
    | `src/infrastructure/model/spend_ledger.py` | `PostgresRunlessSpendLedger` — 판정 위임, 정산만 durable |
    | `src/infrastructure/api/dashboard.py` | 두 원천 합산 + `_month_start_kst()` |
    | `test/unit/test_monthly_budget_accounting.py` | 9 tests — 회계와 집행을 **갈라** 고정 |
    | `test/integration/test_model_spend_accumulates_pg.py` | 5 tests — 게이트웨이 관통 → 실 PG → **대시보드 되읽기** |

    🥇 **원장을 손으로 부르지 않고 게이트웨이를 통과시킨다.** 첫 판은 `settle()` 을 직접
    불렀는데, 그러면 production 의 순서(reserve→provider→settle)를 건너뛰고 무엇보다
    *"조립이 이 원장을 실제로 꽂았는가"* 를 못 본다 — 위 결함이 정확히 그 자리에 있었다.
    뮤테이션 1회: 대시보드에서 대화 원천을 0 으로 죽이자 즉시 빨개진다(복원 확인).

#### Exit
1. 같은 질문 2회에 **다른 문장**이 나온다 (템플릿이 아님)
2. 응답의 모든 숫자가 도구 결과에 **실재**한다 — 검증기 뮤테이션 1회
3. ✅ 대화 1회의 토큰·비용이 예산에 **쌓인다** (되읽기) — `test_model_spend_accumulates_pg.py` 5 tests

**실 DeepSeek 라이브 확인** (2026-08-29): 인용 준수 **3/3** · 거절 0 · 지어낸 숫자 **0건**.
같은 질문 2회가 **다른 문장**을 냈다(Exit ①).

🔴 **처음 측정은 2/3 이었고, 거절 1건을 *"provider 의 간헐적 빈 응답"* 으로 적었다가 틀렸다.**
provider 를 직접 부르면 빈 응답이 0/6 인데 `max_tokens=512` 를 걸면 2/6 이 비고 **전부 정확히
512** 였다 — `max_tokens` 가 답변 길이가 아니라 **추론 토큰까지 합친 상한**이라, 모델이 본문을
한 글자도 내기 전에 잘린 것이다. 그 상수는 **분류**(한 줄 JSON)를 보고 정해졌는데 같은 값이
**문장 생성**에도 걸려 있었다. 512 → 2,048 로 넓혀 해소했다(돈의 벽 50원은 그대로 · 4원).

---

### P6 — 기능 완결 (U2) · P0 만 선행 → P1~P5 와 병렬

**Goal**: 기획된 기능이 전부 제품 표면에서 도달 가능.
**Status**: 🔵 **P6.1·P6.2·P6.4~P6.9 실행 완료** (2026-08-29) · **P6.3(A13)은 `[~]`** — DB 없이 검증되는 데까지
> ⚠️ **이 줄은 2026-08-30 재진단이 고쳤다** — `Pending` 인 채로 여덟 항목이 커밋돼 있었다
> (`9a5edab`·`a69a7b1`·`4dd4096` 등).

- [x] **P6.1** **A8 종료** (2026-08-29) — 6장이 제품 내비에서 도달 가능해졌다
  - 만든 것: `web/lib/deep-surfaces.ts`(레지스트리) · `deep-surfaces.test.ts`(센서 10건) · `components/DeepSurfaceLinks.tsx`(두 허브 공용 마크업) · `/ops`·`/store` 배선
  - 🥇 **배치를 취향이 아니라 BFF 네임스페이스로 정했다** — `/api/ops/*`·`/api/labor/*` → `/ops`, `/api/growth/*` → `/store`. 그 규칙을 테스트가 강제하므로 어기려면 규칙을 먼저 고쳐야 하고, 그때 이유를 적게 된다
  - 🥇 **이 파일의 진짜 값은 마지막 센서다** — *"라이브 화면에는 전부 집이 있다"*. 새 라이브 화면을 더하면서 문을 안 달면 빨개진다. 그러지 않으면 증상이 **오류가 아니라 부재**라 어떤 스위트도 말하지 않는다(그래서 6장이 오래 숨어 있었다)
  - 🔴 그 센서가 **곧바로 내 오기를 잡았다** — `orders` 의 제품 라우트를 `app/store/orders/page.tsx` 로 적었는데 그 디렉터리엔 `[proposalId]/` 뿐이고 페이지가 없다. 실제 목적지는 재고 화면이다([[existence-check-is-not-correctness]])
  - 🔒 정적 라우트를 만들지 않았다(링크만) — 만들면 `[surface]` 가 조용히 가려진다. 그 부재도 센서가 지킨다
  - ⚠️ `tax`·`reports` 는 제외했다 — openapi 경로 **0건**인 정적 껍데기라 링크를 걸면 빈 화면으로 데려간다
- [x] **P6.2** **A12 종료** (2026-08-29) — `[surface]` 22장을 **제품 셸로** 옮겼다
  - ⚠️ **2026-10-07 각주.** PLAN_70 Phase 2 GS에서 구 `[surface]` 표면 16개 키를 제거했다. 아래는 당시 기록이므로 원문을 그대로 둔다. 지금 `web/lib/surfaces.ts` 에 남은 키는 8개(라이브 화면 6장 `labor`·`monitoring`·`forecast`·`franchise`·`social`·`location` 과 `owner`·`hq`)이고, `SurfaceClient`·`IncidentOwnerSurface` 는 삭제했으며 `LIVE_FEATURE_FETCHABLE` 은 12개에서 6개로 줄었다.
  - 🔴 **진단의 전제가 grep 모양이었다.** *"`lab01` 문자열이 `web/` 에 0건"* 은 맞지만,
    웹 표면의 키는 `lab01` 이 아니라 **`labor`** 다. S11 은 사라진 적이 없다 — 진단서도
    스스로 §6.5 에서 그렇게 정정했다(*"`[surface]/labor` 에 A등급으로 살아 있다"*).
    실제 공백은 **화면의 부재가 아니라 셸의 부재**였다(A12 원문: *"제품 셸에 없음"*).
  - 🔴 **`[surface]` 가 제품 셸의 마지막 예외였다.** 24개 페이지가 `AppShell` 을 쓰는 동안
    이 라우트만 구 셸(`AppNav` + `.topbar`)이라, 여기 사는 22장에 **매장 전환기가 없었다.**
    `AppShell` 이 자기 주석에 그 실패를 미리 적어 두었다 — *"27개 화면 중 하나는 반드시
    잊고, 그 화면만 스위처 없이 늘 1호점을 보여 준다."* 다점포 점주에게 `/labor`(인건비)는
    늘 1호점이었고 **오류는 나지 않았다**(`[[clipped-layout-passes-every-sensor]]` 부류).
  - `web/lib/surface-hub.ts` — 화면이 어느 탭에 속하는가. 허브에서 링크한 6장은
    `DEEP_SURFACES` 에서 **파생**한다(눌러 들어온 곳과 밝는 탭이 어긋나지 않게).
    `surface-hub.test.ts` 가 레지스트리 전 키에 대해 **전수성**을 강제한다.
  - `web/components/SurfaceHero.tsx` — 다섯 컴포넌트가 각자 들고 있던 같은 다섯 줄을 하나로.
    `shellOwnsHeading` 일 때 `<h1>` 만 빼고 eyebrow·요약은 남긴다(`· 실시간` 신호 보존).

  ##### 센서가 세 번 먼저 말했다

  | 센서 | 무엇을 말했나 |
  |---|---|
  | `surface-hub.test.ts`(신규) | 내 손 열거가 `store-onboarding`·`agent-ops` 를 빠뜨렸다 — 키에 하이픈이 있어 정규식이 놓쳤다 |
  | `role-label.test.ts` | `{ owner: …, staff: … }` 를 **역할 표**로 읽었다. 여기선 화면 이름이라 정면 충돌 → 표를 탭 기준으로 뒤집어 충돌을 없앴다(면제받지 않았다) |
  | `back-link.test.ts` | 셸에 얹은 순간 22장이 **허브 아래 화면**이 됐는데 돌아가는 길이 없었다 → `BackLink` 추가 |

  ##### 곁가지 — catch-all 이 남의 데이터를 그리고 있었다

  `LiveFeatureSurface.endpoint()` 의 마지막 줄이 무조건 `campaign-opportunities` 였다.
  매핑에서 빠진 화면은 **빈 화면이 아니라 캠페인 데이터**를 받는다
  (`[[hard-fail-default-needs-a-supplier]]`). 조회 가능한 12장을
  `LIVE_FEATURE_FETCHABLE` 로 타입화해 전수성을 컴파일러가 지키게 했다.
  ⚠️ `LiveSurfaceKey`(14) ≠ `LIVE_FEATURE_FETCHABLE`(12) 은 **결함이 아니다** — `staff` 는
  `StaffToday`, `store-onboarding` 은 자기 컴포넌트가 직접 파서를 부른다. 처음엔 표류로
  읽었는데 **소비자를 확인하니 의도였다**(`[[grep-shaped-conclusions]]`).

  ##### ⚠️ 검증 공백 (등재)

  `pnpm typecheck`(web·mobile·e2e) · 웹 유닛 **2,088 passed** · `e2e:test`.
  🔴 `e2e:demo` · `e2e:rehearsal` · `e2e:live` 는 **돌리지 못했다** — 이 기계에 테스트
  Postgres 가 없다(Docker 컨테이너 0개, 네이티브 설치 없음, 레포에 compose 파일 없음).
  공용 UI 를 바꾸면 스위트 셋이 함께 낡는다는 것을 이미 겪었으므로
  (`[[redesign-goes-stale-in-three-suites]]`) **이 셋은 미검증으로 등재한다.**
  ⚠️ `font-subset.test.ts` 는 내 변경 전부터 빨갛다 — 다른 세션이 빌링·근태 문구를
  고치는 중이고 폰트 서브셋 바이너리도 그쪽이 이미 만지고 있다. 건드리지 않았다.
- [~] **P6.3** **A13** — GRO-01 리뷰 웹훅: **DB 없이 검증되는 데까지 완료**, 어댑터는 등재 (2026-08-29)
  - 🔴 **왜 웹훅이 따로 필요한가.** 기존 `POST /v1/growth/reviews` 는 인증된 점주가 부르는
    길이고 `_require_role` 이 지킨다. 외부 플랫폼은 그 문을 통과할 수 없다 — 사람도 세션도
    없다. 그래서 신원을 **연결별 HMAC** 으로 세우는 별도 표면이 필요했다.
  - 🔒 **모양은 `pos_webhooks.py` 를 그대로 따랐다.** 서명된 인입 계약이 이미 하나 있고
    그 규칙(시크릿=`cred://` 참조 · 스코프=연결 행 · 이벤트 멱등 · 원문은 State Plane 밖)은
    리뷰에도 그대로 옳다. 두 번째 모양을 만들면 다음 사람이 정본을 물어야 한다.

  ##### 만든 것 (전부 검증됨 · 31 tests)

  | | |
  |---|---|
  | `ReviewConnection`·`ReviewWebhookEvent`·`ReviewBatch` | 도메인. 시크릿은 `cred://` 만 |
  | `ingest_review_webhook` | **순수 use case** — 서명검증·정규화·영속을 주입받는다 |
  | `create_review_webhook_router` | 라우터. 오류를 상태코드로만 구별하고 **문장은 안 흘린다** |
  | `test_review_webhook_authority` (16) | 스코프·재생·멱등·순서 |
  | `test_review_webhook_route` (15) | fail-close·헤더·원문 바이트·정보 누출 |

  🥇 **순수성이 곧 검증 가능성이었다.** DB 가 없는 기계에서 계약 전체를 시험할 수 있는
  이유가 그 설계 하나다 — `test_review_webhook_wiring` 이 그 성질을 센서로 고정한다.

  🔒 특히 **순서를 잰다**: 서명 실패 시 정규화가 **한 번도 불리지 않는다.** 정규화를 앞에
  두면 서명 실패한 요청의 본문이 파서를 먼저 통과하고, 그것이 파서의 공격 표면이 된다.

  🔒 그리고 **거부 문장을 흘리지 않는다.** 도메인 메시지에는 매장 이름·테넌트 id·시각이
  들어 있다. 인증 없이 열린 표면에서 그대로 돌려주면 아무나 URL 을 훑어 어떤 연결이
  실재하는지 알아낼 수 있다(존재 오라클).

  ##### 🔴 남은 것 — `PostgresReviewWebhookService` + 마이그레이션

  `main.py` 가 `service=None` 으로 조립해 라우트는 **503 fail-close** 다. 조립은 성립하고
  인입만 닫혀 있다.

  ⚠️ **왜 지금 안 썼나**: 이 기계에 테스트 Postgres 가 없다(컨테이너 0개·네이티브 없음·
  레포에 compose 없음). SQL 과 마이그레이션은 실행해 보지 않으면 검증이 0이고, **돌려보지
  않은 것을 통과했다고 적지 않는다.**

  🔒 문서가 아니라 **센서로 등재**했다(`test/harness/test_review_webhook_wiring.py`). 어댑터나
  `review_connections` 표가 생기는 순간 빨개지며 배선·통합테스트·이 항목 닫기를 지목한다.
  그러지 않으면 어댑터는 있는데 라우트가 계속 503 이고, 증상은 *"플랫폼이 안 보낸다"* 로
  보인다([[readers-without-a-writer]] 의 거울상).

  ⚠️ **플랫폼 현실**: 공식 답글 API 는 구글만 있고 네이버·카카오맵·배민은 없다
  (`데이터소스_리서치` §3). 이 인입은 *답글을 보내는 길*이 아니라 **받아 오는 길**이며
  게시는 사람이 한다 — 응답이 `external_effect: false` 로 그 사실을 말한다.
- [x] **P6.4** **A14 종료** (2026-08-29) — 게이트 수집 **651 → 681**(+30), 면제 목록 제거
  - 🔴 `AGENTS.md` 가 침투·회귀 게이트로 광고하는 `pytest -m security` 가 `test/security/`
    의 **열두 파일을 한 번도 실행하지 않았다.** 전체 `pytest` 로는 돌아서 아무도 몰랐다.
  - 🥇 **이미 등재돼 있던 공백이다.** `test_security_skip_guard._NOT_IN_SECURITY_GATE` 가
    12개를 담고 주석이 *"괜찮다가 아니라 아직 판정하지 않았다"* 라고 적어 두었다 —
    P6.4 의 일은 그 **판정**이었다(`[[register-gaps-as-sensors]]` 가 실제로 작동한 사례).
  - 열둘을 전부 읽었다: 서버 권위 경계 · 무인 가드레일 4종 · 동의 재확인 · 직접발송 금지 ·
    시크릿 이미지 미포함 · 승인 ref 전용 · safe-fact 전용 · proposal-only ·
    Cypher 인젝션 lock-in · 본인 범위 · OIDC fail-closed · 미지 capability fail-closed.
    **하나도 예외가 아니었다** — 전부 인가·프라이버시·인젝션·fail-closed 다.
  - 🔒 목록을 비우는 대신 **escape hatch 자체를 지웠다.** 이제 마커 없는 새 파일은
    센서가 막는다 — 다음 파일이 조용히 게이트 밖에 서지 못한다.
  - ⚠️ **검증 공백**: `-m "security and not integration"` → 522 passed · 23 skipped.
    integration 갈래는 Docker/Postgres 미기동으로 실행하지 못했다.
  - ⚠️ 작업 중 `ruff --fix` 를 디렉터리 통째로 돌렸는데 그 트리에 **다른 세션의 미커밋
    작업**이 있었다. 무해했음을 확인했다(`format` 140파일 unchanged · `--fix` 5건이 내가
    넣은 `import pytest` 5개와 정확히 일치). 다음부터 **파일을 지정**한다.
- [x] **P6.5** **R3 종료** (2026-08-29) — 22/22 가 이제 **매번** 열린다
  - ⚠️ **2026-10-07 각주.** 아래 '22장 전부'는 당시 기록이다. PLAN_70 Phase 2 GS에서 구 표면 16개 키를 제거하면서 `readable-surfaces.spec.ts` 목록에서도 그 16개 주소(`/consent`·`/margin`·`/schedule`·`/staff`·`/orders`·`/grants`·`/inquiries`·`/approvals`·`/agent-ops`·`/store-onboarding`·`/policies`·`/incidents`·`/reviews`·`/campaigns`·`/tax`·`/reports`)를 뺐다. 그 목록에 남은 `[surface]` 주소는 `/labor`·`/monitoring`·`/forecast`·`/franchise`·`/social`·`/location`·`/owner`·`/hq` 8개다.
  - 🔴 R3 의 걱정은 *"승격 6장 중 실측한 것은 1장뿐 — 나머지 5장이 A등급이 아니면 P6.1 이
    내비 배선이 아니라 **구현**이 된다"* 였다. 두 축으로 답했다.
  - **① 배선** — 다섯 화면 전부 BFF→백엔드가 실재한다:

    | 화면 | BFF | 백엔드 |
    |---|---|---|
    | `monitoring` | `/api/ops/monitor` | `/v1/ops/monitor` |
    | `forecast` | `/api/ops/demand-forecasts` | `/v1/ops/demand-forecasts` |
    | `franchise` | `/api/ops/franchise-roadmaps` | `/v1/ops/franchise-roadmaps` |
    | `social` | `/api/growth/social-posts` | `/v1/growth/social-posts` |
    | `location` | `/api/growth/location-briefs` | `/v1/growth/location-briefs` |

    ⚠️ 뒤 둘은 처음에 **핸들러 0건**으로 보였다 — 라우터가 `prefix="/v1/growth"` 를 달고
    `@router.get("/social-posts")` 로 적기 때문이다. 전체 경로 문자열이 소스에 없어서
    grep 이 못 본다(`[[assembled-paths-erase-the-caller]]`). **⇒ P6.1 은 배선이 맞다.**
  - **② 렌더** — 손으로 한 번 여는 대신 `readable-surfaces.spec.ts` 목록에 남은 여섯
    (`policies`·`incidents`·`reviews`·`campaigns`·`tax`·`reports`)을 넣었다. 이제 `[surface]`
    **22장 전부**가 매 실행마다 열리고 대비까지 재진다 — **50 passed**.
    🥇 한 번 손으로 여는 것은 *그 시점*에 대한 진술이라 다음 변경에 다시 모른다.
  - ⚠️ **남은 것은 "실 PG 완주"(A등급)이고 그것은 P6.6 이 소유한다.** *"렌더된다"* 와
    *"실 데이터로 완주한다"* 를 같은 문장으로 적지 않는다.
    🔴 **정정(2026-08-29)** — 여기 원래 *"이 기계에 테스트 Postgres 가 없어 `e2e:live` 를
    돌릴 수 없다"* 고 적혀 있었다. **틀렸다** — `docker run` 한 줄이었다
    ([[missing-dependency-is-not-a-blocker]]). 환경 부재를 차단으로 적으면 그 뒤 작업이
    전부 *"할 수 없었다"* 로 접힌다.
- [x] **P6.6** **R4 종료 — B등급 24장 전부 실 PG 로 열린다** (2026-08-29)
  `e2e/live/tests/13-screen-sweep.spec.ts`(18) · `14-cases-and-incidents.spec.ts`(2) ·
  센서 `test_live_e2e_harness_contract.py`(+2). **`e2e:live` 41 → 61 passed** (2.6m, 서버 Traceback 0건).

  🔒 **두 가지를 함께 본다.** ① `<title>` 이 그 화면의 것이다(경로가 실제로 해석됐다)
  ② 그 화면 **자신의** 저하 문구가 0건이다(데이터 경로가 안 죽었다). 🔴 하나만 보면
  각각 다른 거짓 초록이 난다 — 제목만 보면 상류가 죽어도 셸은 그려지고, 문구만 보면
  **404 페이지**도 통과한다(거기엔 그 문구가 없다).

  ⚠️ **빈 상태는 실패가 아니다.** *"아직 없습니다"* 는 실 백엔드가 정상적으로 0행을 준
  것이다. 여기서 세는 것은 *"못 불러왔다"* 뿐이다.

  🔴 **직원 화면 다섯 장은 직원 세션으로 연다.** 점주로 `/work` 를 열면 403 이 설명으로
  그려지므로(`06`), 그 갈래로 훑으면 *"열린다"* 는 초록이 나오면서 **실 데이터 경로는
  한 번도 안 탄다.** `05` 가 만든 직원의 토큰을 실어 연다 — 파일명의 숫자가 그 순서를
  강제한다.

  🔒 **상세 두 장은 목록의 링크로 들어간다.** `goto('/store/incidents/' + id)` 로 가면
  **목록이 그 링크를 실제로 걸어 주는지**를 건너뛴다 — 이 레포는 화면이 있는데 가는
  문이 없어 도달 불가였던 `[surface]` 여섯 장을 이미 겪었다(A8). 그리고 열 대상은
  시드가 아니라 **제품이 만든다**: 점주가 문의를 등록하고, **직원이** 사고를 접수한다
  (백엔드 `_REPORT_ROLES` 에 `staff` 가 있는 것이 `/work/incident` 의 존재 이유다).

  🔴 **`toHaveCount(0)` 은 문구가 바뀌면 실패하지 않고 조용해진다.** 제품이 저하 문구를
  다른 말로 바꾸면 단언이 **영원히 참**이 되고 그 화면은 검사 대상에서 조용히 빠진다.
  그리고 이 스위트는 CI 에서 안 돈다 — 그래서 상시 도는 pytest 가 *sweep 이 세는 문구가
  제품에 실재하는가* 를 대조한다(뮤테이션 확인: 문구 하나를 바꾸자 1 failed).

  <details><summary>착수 전 기록 — 바닥을 놓던 단계</summary>

  🟡 **진행 중 — 닫지 않는다** (2026-08-29). 몸통 목표는 *24장 확장*이고 그것은
  아직이다. 오늘 바뀐 것은 **그 확장이 딛고 설 바닥**이다.

  | | 전 | 후 |
  |---|---|---|
  | 실행 가능성 | *"돌릴 수 없다"* (오판) | `storeos_live` 마이그레이션 93 · 표 164 · 시드 완료 |
  | 스위트 상태 | 미실행 | **40 passed** (1.9m, exit 0) |

  🔴 **돌리자마자 결함 하나가 나왔다 — 그리고 그것은 제품이 아니라 spec 이었다.**
  `11-grants.spec.ts` 의 `getByRole('link', { name: '라이브 E2E 매칭용 지원사업' })` 이
  **두 개**를 잡아 strict mode 위반으로 죽었다. 범인은 바로 앞 커밋 `4836764`(디자인
  리뷰 리메디에이션)이다 — 리뷰 A-25가 *"새 창으로 열린다는 말이 어디에도 없다"* 를
  지적해 외부 링크의 접근 이름을 `{제목} — 공고 원문 보기 (새 창)` 으로 바꿨는데,
  그 이름이 제목을 **포함**한다.

  ⚠️ **증상이 원인을 안 닮는다.** 실패 메시지는 *"element not found"* 가 아니라
  *"resolved to 2 elements"* 였고, 그 뒤 단계 전부는 *"통과 못 함"* 이 아니라
  **"실행된 적 없음"** 이었다([[red-gate-hides-defects]]). `exact: true` 한 줄을 넣자
  그 사슬(동의 → 준비 시작 `201` → 준비실 `200` → 중단 `200` →
  `grant_dossier_cases.state = cancelled`)이 **처음으로 관통**했다.

  🔒 **제품을 고치지 않았다.** 접근 이름에 제목을 담는 것은 옳다 — 고립된
  *"공고 원문 보기"* 는 화면낭독으로 들을 때 어느 공고인지 알 수 없다. 낡은 쪽은 spec 이다.

  🔴 **그런데 왜 엿새나 몰랐나** — `AGENTS.md` 의 *"스위트 셋 다 낡는다"* 표에
  **`e2e:live` 가 없었다.** 실측하니 루트 config 는 **5개**인데 표는 **3행**이었고,
  빠진 둘은 `e2e:live` 와 `playwright.qa.config.ts`(npm 스크립트 자체가 없는 수동
  스위트 — 진단 P18)다. 표는 산문이라 아무것도 강제하지 않았다
  ([[산문 규칙은 가드가 아니다]]).

  🔒 **센서로 바꿔 달았다** — `test/harness/test_e2e_suite_registry.py` (4 tests).
  루트의 `playwright*.config.ts` 는 **전부** 그 표에 이름이 있어야 한다. config 파일을
  단위로 센 이유는 목록끼리의 합의가 아니라 **실재하는 스위트**를 근거로 삼기
  위해서다([[list-agreement-is-not-correctness]]). 대조군은 표 사본에서 `e2e:live` 행을
  지워 **같은 함수에** 먹여 실제로 잡히는지를 본다 — 로직을 복제하면 대조가 아니다.
  그리고 `playwright.qa.config.ts` 의 *스크립트 없음*을 **공백으로 등재**했다 — 누가
  스크립트를 붙이면 빨개져 표를 함께 고치게 된다([[register-gaps-as-sensors]]).

  </details>
- [x] **P6.7** **R5 종료** (2026-08-29) — 139파일 → 후보 13 → **진짜 6**
  - 🔒 **첫 실명 센서가 보안 가드였다.** 두 번째가 있다면 그것도 보안일 수 있다 — 맞았다.
    다만 가장 큰 것은 보안이 아니라 **아키텍처 가드**였다(`ce0a60d`).

  ##### 무엇이 실명이었나

  | 파일 | 실명 방식 | 실측 |
  |---|---|---|
  | `test_clean_arch_boundaries` | `rglob` 이 0개를 줘도 위반 0건 | `_SRC` 를 없는 경로로 돌리자 **두 테스트 다 통과**(정상은 domain 160·application 65) |
  | `test_langfuse_boundary` | 단언 **넷 전부**가 `_python_files` 결과에 얹힘 | 트리 4곳+`src` 열거를 대조로 세움 |
  | `test_trace_sink_destination` | `rglob` + 문자열 매칭이 통째로 공허 가능 | 거부 목록 파일 **자신**이 스캔에 걸리는지 본다 |
  | `test_promotion_gate_single_owner` | `langfuse_*.py` glob 0건이면 무엇이든 통과 | 파일명 규칙 변경에 하한 |
  | `test_no_auto_submit` (U7) | `except ModuleNotFoundError: continue` 가 **네 모듈 전멸**을 삼킴 | escape 제거 + 훑은 함수 수 하한 + 심은 `submit_application` 포착 |
  | `test_incident_rbac_rls` · `test_okf_adapter_kp_rls` | fail-closed 가 **어디서나** 걸려도 초록 | 주인이 자기 것을 보는지 먼저 묻는다 |

  ##### 🥇 계측기가 세 번째로 틀렸다

  나머지 7개는 **분류기의 오탐**이다. 대조를 이런 모양으로 쓴 파일을 못 알아봤다 —
  `_ALLOWED_TEMPLATES <= found`(부분집합) · `writers == {_EVIDENCE_WRITER}`(비지 않은
  집합) · `sent == [ch]`(형제 파라미터 케이스) · `pytest.raises(...)`(경로가 돌았다는
  증명) · `len(messages) == len(_INJECTIONS)`.

  훑기는 **139→13 으로 좁히는 데까지**가 제 몫이고 판정은 읽어서 한다. 분류기를 더
  관대하게 만들면 진짜 실명 센서를 놓친다 — **오탐이 미탐보다 싸다**
  (`[[mutation-instrument-lies]]` 와 같은 교훈: 대상보다 계측기를 먼저 의심하라).

  ##### ⚠️ 검증 공백 (등재)

  `test_incident_rbac_rls` · `test_okf_adapter_kp_rls` 두 건은 **실행하지 못했다** —
  Docker/Postgres 5433 미기동. 수집(4 nodes)까지만 확인했다. 나머지는
  `test/harness` + `test/security -m "not integration"` → **815 passed · 23 skipped**.

#### Exit
1. `primaryNav` 에서 도달 불가한 백엔드 배선 기능 **0개**
2. B등급 24장 중 완주 실증 **24/24**
3. ✅ P6.7 에서 발견된 실명 센서 전부 수정 + 뮤테이션 (2026-08-29 — 6/6.
   뮤테이션은 파일을 건드리지 않고 모듈을 로드해 `_SRC` 를 돌리는 방식으로 했다:
   원본 훼손 없이 *"실명하면 빨개지는가"* 만 잰다)

---

### P7 — 종착점 고정

**Goal**: §1 의 T1·T2·T3 를 **테스트로** 못박는다.
**Status**: 🔵 **T2·T3·P7.4 종료** (2026-08-29) · T1 은 B1 대기 · 잔여 **P7.5**

- [~] **P7.1** T1 — prod 조립 테스트를 `readiness` 마커로 상시화 — **막혀 있다(B1)**
- [x] **P7.2** T2 — 외부 자원 부재 매트릭스 (2026-08-29)
- [x] **P7.3** 🥇 **T3 — 게이트 → 자동 활성화 지도** (2026-08-29)
- [x] **P7.4** **종료** (2026-08-29) — 역추적하자 **4개가 빠져 있었다**

#### 🔴 P7.4 실행 기록 — 목록 넷이 일치한 채 넷 다 틀렸다

`test_runtime_secret_parity.py` 가 이미 런타임 시크릿 이름의 출처들이 갈라지지 않게
지키고 있었고, **그것들은 완벽히 일치했다**(14개).

⚠️ 그런데 **어느 것도 조립이 실제로 요구하는 것에서 나오지 않았다.** 전부 사람이 손으로
옮겨 적은 목록이고 서로를 베낀 것이다. 목록끼리의 합의는 *"여러 곳이 같다"* 는 뜻이지
*"옳다"* 는 뜻이 아니다.

🔴 **그리고 목록은 셋이 아니라 넷이었다.** parity 센서 머리말이 *"세 곳"* 이라 적고
있었는데 형제 센서 `test_gcp_production_bootstrap.py` 의 기대 배열이 넷째였다 —
**목록을 세는 문장조차 목록이라 같은 병을 앓는다.** 그 머리말도 함께 고쳤다.

**빠져 있던 것 4개.** 읽어서가 아니라 **제거로** 확인했다(각각 대조군과 함께 — 빼지
않으면 OK, 빼면 FAIL):

| 없던 키 | 빌더에서 뺐을 때 |
|---|---|
| `AT_REST_KEY` | `APP_ENV=prod requires AT_REST_KEY — …인입을 실행하지 않는다` |
| `STOREOS_PHONE_HASH_PEPPER` | `APP_ENV=prod requires STOREOS_PHONE_HASH_PEPPER` |
| `NAVER_CLIENT_ID`·`NAVER_CLIENT_SECRET` | `APP_ENV=prod requires … for map search` |
| service-role DSN | `APP_ENV=prod requires a service-role DSN for billing writes` |

🔴 **첫 실배포가 부팅에 실패했을 것이고, 그 화면은 원인을 말하지 않는다.** Cloud Run 은
*"revision failed to become healthy"* 만 보여 준다 — 코드는 옳고 **목록이 틀렸다**는
것을 거기서 읽어 낼 방법이 없다.

⚠️ **오진할 뻔한 것이 더 있었다.** 처음 센 미커버 7건 중 **3건은 진짜 결함이 아니었다** —
`DATABASE_URL`(←`STOREOS_APP_DSN` 별칭) · `STOREOS_SERVICE_DSN`(←`STOREOS_MIGRATION_DSN`
별칭) · `TICK_SHARED_SECRET`(prod 는 `google_oidc` 모드라 불필요). 확인 없이 셌으면
7건짜리 거짓 보고가 됐다.

**고친 것**

1. 네 목록 전부에 4개 추가 (`bootstrap-production.sh` · `backend-deploy.yml` `required=(…)` ·
   런북 · bootstrap 센서 기대 배열), `_EXPECTED_COUNT` 14 → **18**
   - 🔒 **끝에 덧붙였다.** `bootstrap-production.sh:485` 가 `RUNTIME_SECRET_IDS[0]`·`[9]` 를
     **인덱스로** 참조한다 — 중간에 끼우면 엉뚱한 시크릿에 migration 접근권을 준다.
2. 🔴 **service-role DSN 은 배선하지 않았다 — 한 번 배선했다가 되돌렸다.**
   - 커밋 전에 확인하다 **내 배선이 동작하지 않았을 것**임을 발견했다.
     `storeos-migration-dsn` 은 migration SA 에게만 grant 돼 있고
     (`bootstrap-production.sh:479`), 부트스트랩은 특권 시크릿에 대해 api SA 접근을
     **명시적으로 revoke** 한다(`:481`·`:484`). `--set-secrets` 에 이름을 적는 것만으로는
     컨테이너가 그 시크릿을 **읽지 못한다** — revision 시작에서 permission denied 다.
   - ⚠️ **그래서 이것은 배선 누락이 아니라 권한 결정이다.** 부트스트랩이 지금 *반대
     방향*으로 강제하고 있으므로, 넘으려면 사람이 골라야 한다:
     - ① api SA 에 `storeos-migration-dsn` 접근을 준다 — 컨테이너 폭발반경이 **소유자
       롤**로 넓어진다. 코드의 분리는 커넥션 팩토리 수준(app 롤 vs service 롤)이지
       컨테이너 수준이 아니므로, 부트스트랩의 revoke 정책과 정면으로 어긋난다.
     - ② `billing_subscriptions` 만 쓸 수 있는 **좁은 롤 + 전용 시크릿**을 만든다 —
       DB 롤과 grant 마이그레이션이 필요하다.
   - 🔒 그전까지 prod 온보딩/결제 경로는 **조립 단계에서 fail-closed** 다. 이 공백은
     `_REGISTERED_GAPS` 에 등재했고, 누가 배선하면
     `test_the_registered_gaps_are_still_open` 이 빨개지며 *"IAM grant 도 함께 갔는가"* 를
     묻는다(내가 정확히 그것을 빠뜨렸으므로).
   - 🥇 **이걸 잡은 것이 P7.4 의 값이다.** 센서를 짓다가 내 손의 결함을 찾았고, 그 결함은
     테스트로는 잡히지 않는 종류였다 — 배포해야만 드러난다.
3. 네 번째 변을 센서로 — `test/unit/deploy/test_deploy_covers_prod_requirements.py` (4 tests)
   - 기준은 `_prod_env()` — **실행이 검증하는 집합**이다(prod 조립이 실제로 그걸로 돈다).
     또 하나의 손목록을 만들면 병이 반복된다.
   - 커버되지 않는 키는 **면제 사유를 강제**한다(40자 이상). 침묵이 원래의 실패였다.
   - 면제가 낡는 것도 잡는다 — *"배포가 이미 주는데 면제로 적힌 키"* 가 있으면 실패다.
     그것이 남아 있으면 그 키가 빠지는 날 이 파일이 조용하다. (내가 실제로 두 개를
     그렇게 적었다가 이 검사에 걸려 지웠다.)
   - 반대 방향도 본다 — 배포가 만드는데 코드가 안 읽는 **죽은 시크릿**. 죽은 시크릿은
     고장 나지 않으므로 영원히 조용하면서 회전 대상과 유출 표면에는 계속 남는다.
   - 🔴 파서를 **컨테이너 단위로** 좁혔다. 처음엔 워크플로 전체의 `--set-secrets` 를 쓸어
     담아 **공고 인입 Job 이 받는 키를 런타임이 받는 것으로 셌다** — 이 파일이 잡으려던
     결함과 정확히 같은 모양이다([[grep-shaped-conclusions]]).

**검증**: `test/unit/deploy/` + `test/harness/` + `test/readiness/` **651 passed, 1 skipped**
· ruff clean · YAML·bash 문법 확인 · 시크릿 키/ID 배열 18:18 짝 확인(인덱스 `[0]`·`[9]`
불변 — 부트스트랩이 그 둘을 **인덱스로** 참조한다)

**전체 스위트** (P7.5): **4,461 passed · 959 skipped · 3 failed** (247초, exit 1)
⚠️ 실패 3건은 전부 `test/unit/test_demo_seed_failure_is_loud.py` 이고, 그 스크립트
(`seed_cheongsolro9_demo.py` +538줄)와 테스트는 **다른 세션의 미커밋 작업**이다.
원인은 `ConnectionRefusedError` — 로컬 서버가 안 떠 있는 것이지 내 변경과 무관하다.
🔒 남의 미커밋 작업이 섞인 트리에서 잰 숫자이므로 **clean full run 이라 부르지 않는다**
([[working-tree-is-not-mine-alone]]).

🔒 **이것은 배포를 검증하지 않는다.** GCP 가 아직 없으므로 확인된 것은 *"목록이 조립의
요구를 덮는다"* 이지 *"배포가 성공한다"* 가 아니다([[wiring-exists-vs-wiring-runs]]).
새 시크릿 4개는 **사람이 Secret Manager 에 만들어야** 한다 — `bootstrap-production.sh`
재실행이 빈 항목을 만들고, 값은 사람이 넣는다.
- [x] **P7.5** 전체 스위트 실행 + 진단서 종료 기록 — **2026-08-30 에 clean 으로 다시 쟀다**

  ✅ **clean full run (2026-08-30)**: `pytest` **5,579 passed · 67 skipped · 0 failed**
  (21m36s · `PYTEST_EXIT=0`). 스위트가 도는 동안 `src/`·`test/` 를 만지지 않았고
  ([[edits-during-a-running-suite]]) 다른 pytest 세션이 없음을 먼저 확인했다.
  함께: `pnpm typecheck` 0 errors · web unit **2,096 passed · 5 skipped** · `node --test` **7 pass**.
  ⚠️ 웹 E2E 5종과 CI 는 **안 돌렸다** — 초록이라 적지 않는다.
  전량 기록은 `docs/audits/DIAGNOSIS_20260830_실서비스_전환_재진단.md` §9.

  <details><summary>2026-08-29 의 첫 측정 (clean 아님 — 기록으로 남긴다)</summary>

  | 스위트 | 결과 |
  |---|---|
  | `pytest` | **4,461 passed · 959 skipped · 3 failed** |
  | `pnpm typecheck` | ✅ |
  | web unit | **2,090 passed · 5 skipped** |
  | `node --test e2e-mock` | **7 passed** |
  | `pnpm run e2e:test` | **226/227 · 225/227** (2회) — 실패는 매번 **다른 테스트**의 `apiRequestContext.post: read ECONNRESET` |
  | `e2e:live`·`e2e:demo`·`e2e:rehearsal` | 🔴 불가 (테스트 Postgres 없음) |
  | CI | 🔴 불가 (Actions 분 소진, 09-01 초기화) |

  ⚠️ pytest 실패 3건은 **다른 세션의 미커밋 작업**(`seed_cheongsolro9_demo.py` +538줄과
  그 테스트)이고 원인은 `ConnectionRefusedError` 다. 🔒 남의 미커밋 작업이 섞인 트리에서
  잰 숫자이므로 **clean full run 이라 부르지 않는다** ([[working-tree-is-not-mine-alone]]).
  돌리지 못한 셋을 초록이라 적지도 않는다.

  🔴 이 항목은 **다른 세션이 커밋을 마치고 CI 분이 돌아온 뒤** 다시 판정해야 한다.

  </details>

  ✅ 그 재판정의 **앞쪽 절반**을 위 clean run 이 했다(미커밋 작업은 `01fbdec` 로 커밋됐다).
  🔴 **뒤쪽 절반 — CI — 은 아직이다.** Actions 분이 2026-09-01 에 초기화된다.

#### ✅ P7.2 · P7.3 실행 기록 (2026-08-29 · `cca0218`)

**T2 — 부재 매트릭스** (`test/readiness/test_external_absence_matrix.py`, 7 tests)

🔒 **계약을 짓기 전에 먼저 쟀다.** 무엇이 옳은지 내가 정한 것이 아니라, 지금 코드가
무엇을 하는지 보고 그것을 계약으로 고정했다. 다음에 누가 이 동작을 바꾸면 여기가
빨개지고 그때 그것이 **의도인지**를 묻게 된다.

| 부재 | 실측 동작 |
|---|---|
| `MCP_ENABLED=false` | `RuntimeError: requires MCP_ENABLED=true` — **거부** |
| `MCP_MANIFEST_JSON` 없음 | `RuntimeError: requires MCP_MANIFEST_JSON` — **거부** |
| `SANDBOX_ENABLED=false` | `RuntimeError: requires SANDBOX_ENABLED=true` — **거부** |
| `SANDBOX_CONTROL_ENDPOINT` 없음 | `RuntimeError: requires SANDBOX_CONTROL_ENDPOINT` — **거부** |
| 트레이스 싱크 미설정 | **OK** — `OtelTraceExporter` 가 서고 readiness 가 따로 `False` 로 보고 |

🔴 **마지막 행이 T2 의 요점이다.** *"조용한 fail-open 도, 전체 기동 실패도 아닌
명시된 상태."* 조립이 관대한 만큼 보고가 엄격해야 한다 — 둘 다 관대하면 싱크 없이
배포가 통과하고, 둘 다 엄격하면 관측이 없다고 매장 운영이 멈춘다.

🔒 **그리고 이 측정이 P1.2 의 미결 판정을 끝냈다.** 계획서가 *"'서버 0개 = prod 기동
거부' 가 옳은가"* 를 열어 두었는데 답은 **거부**다. 그럼에도 **U4 는 성립한다** —
요구되는 것이 살아 있는 서비스가 아니라 **검수 산출물**(매니페스트 JSON·프로필·origin)
이라 GCP 없이 통과시킬 수 있고 실제로 그렇게 돌고 있다.

⚠️ 비용 설계: env 는 프로세스 전역이라 케이스마다 프로세스를 나누면 앱 import 가 N 번
이고, 그 비용이 CI 를 30분 한도로 밀어낸 전례가 있다. **자식 하나** 안에서 `os.environ`
을 갈아 끼우며 빌더만 부른다. 자식이 못 뜨면 값을 지어내지 않고 `CRASH` 로 표시해
`test_every_case_actually_ran` 이 먼저 읽을 수 있는 문장으로 실패한다.

**T3 — 게이트 활성화 지도** (`test/harness/test_gate_activation_map.py`, 7 tests)

게이트 **12건**을 등재하고, 각각에 대해 담당 센서가 ① 실재하고 ② 그 게이트를 실제로
**언급**하며 ③ 실패 메시지에 **다음 행동**이 적혀 있는지 본다.

⚠️ ②가 없으면 센서를 다른 것으로 갈아 끼워도 지도는 초록이다
([[existence-check-is-not-correctness]]).

🔴 **이 지도가 곧바로 자기 저자를 잡았다.** 방금 쓴 T2 부재 매트릭스가 *"무엇이
잘못됐다"* 만 말하고 *"그래서 뭘 해야 하지"* 를 말하지 않았다. 실패 메시지에 다음 할
일을 넣어 고쳤다.

⚠️ **그리고 한 번은 틀리게 잡았다 — 그게 더 값진 기록이다.** LAB-01 센서는 *"노무
전문가가 maker 와 독립적으로 승인하고 Ed25519 서명을 **남겨야 한다**"* 라고 다음 할
일을 정확히 적고 있었는데, 내 단어 목록이 **명령형만** 알아서 못 봤다. 목록을 넓히기
전에 쟀다: 넓힌 뒤에도 테스트 파일 **733개 중 304개(41%)** 만 걸리므로 나머지 59%는
여전히 걸러진다. 그 사실을 사람 판단에 맡기지 않도록 **음성 대조**를 붙였고, 대조는
검사 로직을 복제하지 않고 `_says_what_to_do` 를 **그대로 부른다** — 복제본은 원본이
썩어도 초록이기 때문이다.

🔒 음성 대조를 쓰다 **자기 자신에 걸린 것**도 하나 있었다. sentinel 을 리터럴로 적으면
그 문자열이 소스에 그대로 있어 `not in` 이 거짓이다. 대조군이 자기를 포함하면 그것은
대조가 아니다 — 이제 조립해서 만든다.

**등재된 게이트 12건** — 열리는 날 이 센서들이 다음 할 일을 말한다:

| 게이트 | 열리면 무엇이 살아나는가 |
|---|---|
| B1 · 결제 PG 벤더 | 온보딩 결제 등록 → 구독 활성 → 유료 테넌트 경로 전체 |
| B2 · 원격 샌드박스 | `sandbox_execute` — 없으면 prod 조립 자체가 거부 |
| MCP 검수 매니페스트 | `mcp_search`·`mcp_notify` — 없으면 prod 조립 자체가 거부 |
| 트레이스 싱크 | 관측 export — 부재는 조립을 죽이지 않고 readiness 가 보고 |
| Langfuse 실험 스케줄러 | 백테스트/실험 — 승격 판정은 PLAN_11 이 계속 소유 |
| 리뷰 인입 어댑터 (A13) | 외부 리뷰 인입 — 지금은 라우트가 503 fail-close |
| U6 · 카카오 | 알림톡 발송 — **의도적으로 닫아 둔 것**이라 여는 것은 결정이다 |
| U7 · 지원사업 자동 제출 | 승인함의 '정부에 제출' 카드 — **의도적으로 닫아 둔 것** |
| 도너 미도달 모듈 | 착지했지만 호출자 없는 모듈 — 배선되면 목록에서 내린다 |
| LAB-01 노무 전문가 서명 | **급여 금액 공개** — 지금은 검수 전이라 가린다 |
| 배포 시크릿 **값** 주입 | at-rest 암호화·전화 해시·지도 검색·결제 쓰기 (P7.4 에서 추가) |
| 추적된 시크릿 파일 폐기 | 배포 — 키 회전이 끝나야 한다. `git rm` 은 폐기가 아니다 |

**readiness 매니페스트 44 → 48건.** 이 넷은 **안전 성질**(부재 시 거부 · 관용의 범위 ·
보고의 정직성)을 단언하므로 초록이 곧 *"그 가드가 작동한다"* 다 — `release_claim` 으로
센다. 결제 공백 등재처럼 초록이 곧 *미준비* 를 뜻하는 항목과는 성격이 다르다.

**검증**: `test/harness/` + `test/readiness/` **463 passed, 1 skipped** (exit 0) · ruff clean

🔴 **P7.1(T1)은 여전히 막혀 있다 — 코드가 아니라 B1 때문이다.** 결제 PG 벤더가
미결이라 `VENDOR_TRANSPORTS` 가 **의도적으로 비어 있고** 어떤 벤더 값도 실패한다.
T3 지도의 **첫 행**이 정확히 그 게이트를 등재하고 있으므로, 벤더가 정해지는 날
빨개지며 다음 할 일을 말한다.

#### Exit
1. §1 T1·T2·T3 **전부 테스트로 존재**하고 각각 뮤테이션 1회
   - T2·T3 ✅ — 다만 **일회성 뮤테이션 대신 파일 안의 음성 대조**로 했다. 뮤테이션은 한 번
     돌고 사라지지만 대조군은 **매번 돈다**. 그리고 이 레포에서 뮤테이션 도구가 거짓말한
     전례가 있다([[mutation-instrument-lies]]).
   - T1 🔴 **막혀 있다 — 코드가 아니라 B1(사람)이다.** `VENDOR_TRANSPORTS` 가 의도적으로
     비어 있어 `create_app` 이 `APP_ENV=prod requires PAYMENT_GATEWAY_VENDOR` 로 죽는다.
2. clean full run — `pytest` · `e2e:test` · `e2e:live` · `e2e:demo` · `e2e:rehearsal` 전부 초록
   - ⚠️ `e2e:live`·`e2e:demo`·`e2e:rehearsal` 은 **이 기계에서 불가**하다(테스트 Postgres
     없음 — Docker 데몬은 떴으나 컨테이너 0개). 돌리지 않은 것을 초록이라 적지 않는다.
3. CI 초록 — 🔴 **2026-09-01 까지 불가**(Actions 분 2,000/2,000 소진)

---

## 4. 병렬 게이트 트랙 (B·C·D)

> U4 로 **이 계획의 완료 조건이 아니다.** 그러나 §1 T3 가 각 게이트의 활성화 경로를
> 센서로 들고 있어야 하므로, **상태를 여기서 추적한다.**

| 게이트 | 막는 것 | 소유 | 상태 |
|---|---|---|---|
| 🔴 **D2** `.env.bak.20260815` 키 폐기·재발급 | **배포 전량** — 추적 파일로 `origin/main` 에 있고 현행 키 **15개와 해시 동일**. `git rm` 은 폐기가 아니다 | 진영 | ⬜ |
| 🔴 **D3** PG 벤더·요금·플랜 | **A1** — 최장 리드타임 | 동건·태환 | ⬜ |
| 🔴 **D1** LAB-01 Ed25519 노무 서명 2건 | **유일한 배포 시도(2026-07-13)가 정확히 이것으로 실패** | 동건(섭외) | ⬜ |
| **B6** GCP WIF·Secret Manager·protected env | hosted rollout 전량 | 진영 | ⬜ |
| **B1** 리뷰된 MCP 서버 ≥1 | P1.2 판정에 따라 prod 기동 | 진영 | ⬜ |
| **B2** remote sandbox | `sandbox_execute` (P3.4) | 진영 | ⬜ |
| **B3** kp-db 운영 GCE | OKF 지식 플레인 | 진영 | ⬜ |
| **B4** 운영 Langfuse | 관측 | 진영 | ⬜ |
| **B5** Cloud Scheduler | 큐 드레인 · **A4** | 진영 | ⬜ |
| **A10** OKF 인입·파기 Cloud Run Job | 업로드가 조용히 큐에 쌓인다 | 진영 | ⬜ |
| **D5** 네이버 지역검색 키 | 지도 | 진영 | ⬜ |
| **D6** POS 실연동 | 자동 매출 (수기 우회 가능) | 태환·동건 | ⬜ |
| **D7** PIPA 동의 문구 | | 법무 | ⬜ |
| ~~**D4** 카카오~~ | ~~알림·캠페인~~ | — | ⚫ **소멸 (U6)** |

🔴 **D2 는 배포 이전에 반드시.** 이 계획의 어떤 Phase 도 D2 를 우회하지 않지만,
**P7 종료 = 배포 준비 완료**이므로 그 시점에 열려 있어야 한다.

---

## 5. 후속 트랙 (이 계획 밖)

| # | 무엇 | 왜 밖인가 |
|---|---|---|
| **F1** | **역할별 화면 구분** — 본사 / 점주 / 직원 | U5 로 새로 등장. 사용자가 *"지금은 우선 기획된 기능을 제대로 구현"* 이라 명시. ⚠️ **직원 웹 화면의 설계 정본이 아직 없다**(AGENTS.md) — 설계가 선행 |
| **F2** | 테넌트별 기능 커스터마이징 | 위와 같음 |
| **F3** | §12.2 5영역 — 성능·부하 / 백업·복구 / 비용 모델 / 장애 대응 / 데이터 마이그레이션 | U4(종착점=코드·배선). **운영 국면 진입 시 별도 계획** |
| **F4** | `A′4` 마진 계산·dossier 생성 중복 2쌍 / `A′5` `test/` 에서만 닿는 81개 | 사전 부채, 기능을 막지 않음 |
| **F5** | PLAN_09 카카오 채널 | ⚫ U6 로 **보류** (삭제 아님 — 결정이 바뀌면 되살린다) |

🔒 **F5 를 "삭제" 가 아니라 "보류" 로 두는 이유**: 카카오 코드 표면은 계획서 1 + 보안
테스트 2 로 **비용이 0** 이다. 지우면 다시 쓰는 비용이 생기고, 남겨 두면
*"쓰지 않았다"* 와 *"쓸 수 없다"* 가 구별된다 (`instructions.py:170` 의 선례).

---

## 6. 리스크

| # | 리스크 | 확률 | 영향 | 완화 |
|---|---|---|---|---|
| R-1 | **P1.2 판정이 U4 를 뒤집는다** — MCP 0개가 정말 prod 기동을 막아야 한다면 GCP 없이 T1 불가 | 중 | 높 | P1 착수 **첫 작업**으로 판정, 즉시 보고 |
| R-2 | **CI 첫 실행이 대량 빨강** (137 커밋 미검증) | 높 | 중 | P0 의 **산출물로 간주**. 실패 목록을 P0 안에서 소화 |
| R-3 | **A5/A6 시그니처 변경이 다른 디렉터리 fake 를 깨뜨린다** | 높 | 중 | 필수 인자로 만들어 `TypeError` 가 호출자를 전수 노출 ([[narrow-test-runs-hide-broken-doubles]]) |
| R-4 | **P5 봉인 해제가 환각 방어를 함께 없앤다** | 중 | 높 | 숫자 인용 검증기를 **같은 커밋에**. 없으면 봉인을 풀지 않는다 |
| R-5 | **D3(PG 벤더)가 오래 걸려 A1 이 영원히 골격으로 남는다** | 중 | 높 | P1.4 가 골격 + 계약 테스트를 완성해 **채울 자리만** 남긴다. §1 T3 센서가 그 자리를 지목 |
| R-6 | **작업 트리를 다른 세션과 공유 중** — 진단 내내 unstaged 30+ | 높 | 중 | 부분 커밋(`git commit -F msg -- <경로>`) · `git checkout` **절대 금지** ([[checkout-head-destroys-session-work]]) |
| R-7 | **P2 관통이 두 가드 상쇄로 막힌다** — run 은 `waiting_approval`, `approval_requests` 0행 | 중 | 높 | 양쪽을 **각각 되읽는다**. 화면으로 진단하지 않는다 |
| R-8 | **P6 승격이 정적 라우트로 구 표면을 가린다** | 낮 | 중 | `web/lib/surfaces.test.ts` 섀도잉 센서 확인 |

---

## 7. 롤백

| Phase | 되돌리는 법 |
|---|---|
| P0 | 삭제는 미추적 파일(`.next-broken`)과 죽은 복제본뿐 — **복구 불필요**. 센서 추가는 파일 단위 revert |
| P1 | `deep_agent_runtime` 주입은 인자 하나 — revert 1줄. 결제 어댑터는 신규 파일이라 조립에서 빼면 됨 |
| P2 | 트리거를 **기능 플래그 뒤에** 둔다. `AGENT_RUN_ENABLED=0` 이면 시연 이전 동작 |
| P3 | 도구 개방은 카탈로그 `tool_names` 편집 — 항목 제거로 즉시 봉인 |
| P4 | 알림 원천 변경은 브리핑 조립 지점 1곳 |
| P5 | 봉인 복원 = `assistant.py` revert. 검증기는 남긴다 |
| P6 | 내비 등록 제거 — `[surface]` 경로는 그대로 살아 있다 (2026-10-07 PLAN_70 Phase 2 GS에서 구 [surface] 표면 16개 키를 제거했다. P6이 승격한 화면 여섯(`labor`·`monitoring`·`forecast`·`franchise`·`social`·`location`)은 남아 있으므로 이 절차는 그대로 성립한다) |

🔒 **모든 Phase 에서 `git checkout`/`git restore` 금지.** 이 레포는 그 명령으로 미커밋
세션 작업 전부를 잃은 적이 있다. 되돌림은 **원본 바이트를 변수에 담았다가 되쓰기** 또는
파일 단위 revert 로 한다.

---

## 8. 진척

| Phase | 상태 | 갱신 |
|---|---|---|
| P0 기준선 | 🔵 **P0.1~P0.9 전부 실행 완료**(P0.5 PR #37 열림 · **P0.9 U6 카카오 종료**) · 🔴 Exit 1 은 **과금 차단**(잡이 1~3초에 `steps:[]` — 안 돌았다, 09-01 초기화; 2026-08-30 재확인) · ✅ **P0.10 추가**: 9/1 에 분이 복구돼도 4단계가 빨갛다는 것을 실증하고, 사용자 결정 ⓑ 로 출시 게이트를 형제 잡 `release-readiness` 로 분리(뮤테이션 5/5) | 2026-08-30 |
| P1 프로세스 기동 | 🔵 **P1.1~P1.4 종료** — A2 해소, A1 은 벤더 중립 어댑터까지. 🔴 잔여는 코드가 아니라 **B1(PG 벤더 선정 · 사람)** | 2026-08-29 |
| P2 에이전트 관통 | 🟢 **P2.1~P2.8 전부 종료** — **A3 해소**(등록부를 채우는 쪽 신설)로 아무것도 없는 테넌트에서 claim 가능한 자율 run 까지 관통 · 잔여는 코드가 아니라 **B5(Scheduler 실배포)** | 2026-08-29 |
| P3 쓰기 개방 | 🟢 **P3.1~P3.4 종료** — 쓰기 개방 판정을 **유도**로 고정(표에 없던 `mcp_notify` 발견) · 실증은 outbox 적재까지(그 뒤는 B 그룹) | 2026-08-29 |
| P4 알림 도달 | 🟢 **P4.1·P4.2·P4.3 종료** — ⓑ 구현(마이그레이션 `0094`), 에이전트의 말이 run 카드로 나온다. 웹 변경 0줄 · 뮤테이션 확인 | 2026-08-29 |
| P5 LLM 실답변 | 🟢 **3/3 종료** — P5.1(봉인 해제·인용 검증기) · P5.2(센서) · P5.3(비용 회계). 실 DeepSeek 로 문장 생성 확인(인용 준수 2/3 · 지어낸 숫자 0건). 뮤테이션 7회 전부 잡힘 | 2026-08-29 |
| P6 기능 완결 | 🟢 **9/9 종료** — P6.1~P6.9. **P6.6(R4)** 로 B등급 24장이 전부 실 PG 로 열린다(`e2e:live` **41 → 61 passed**) | 2026-08-29 |
| P7 종착점 고정 | 🔵 **T2·T3·P7.4·P7.5·P7.6(A14) 실행 완료** · T1 은 **B1 대기** · A14 는 절반만(범위 *정의*는 사람 판단) · ✅ **P7.7 추가**: T1 의 *문 뒤*를 실측 — 더미 벤더 전송을 꽂으면 `APP_ENV=prod` 조립이 **성공**(라우트 196). 즉 *"남은 것은 사람 결정뿐"* 이 추론에서 **측정**이 됐다(`test_the_payment_vendor_is_the_only_thing_left_behind_t1`, 뮤테이션 3/3) | 2026-08-30 |

⚠️ **퍼센트를 적지 않는다.** 남은 것 대부분이 코드가 아니라 **게이트**(B1 벤더 결정 ·
실 PG · CI 분 초기화 · 사람 서명)라, 숫자를 적으면 그것이 *"얼마나 했나"* 가 아니라
*"얼마나 남았나"* 를 잘못 말한다 ([[self-reported-progress-slips-one-step.md]]).

---

## 9. 이 계획이 틀릴 수 있는 자리

> 🔒 진단서 §12 와 같은 규약 — 스스로 걸러 두지 않으면 다음 사람이 이 문서를 측정으로 읽는다.

1. **P1.2 의 판정을 아직 안 했다.** MCP·샌드박스 부재가 prod 기동을 막는지는 **코드를 읽은
   추론**이지 실측이 아니다. 실제로 부팅해 봐야 안다 (R-1).
2. **A1 의 "API 전체가 죽는다" 는 `create_app` 이 `build_onboarding_service` 를 무조건
   부른다는 관찰에 근거**한다. 조건부 조립 경로가 있다면 영향 범위가 좁아진다.
3. **P2 의 dev-day 를 추정하지 않았다.** U1 이 우선순위를 없앴으므로 캘린더 압박이 없다고
   보았으나, 사용자가 일정을 필요로 하면 다시 추정해야 한다.
4. **P6 의 승격 6장 중 실측한 것은 1장뿐**이다(진단 §12.1 R3). 나머지 5장이 A등급이
   아니면 P6.1 이 "내비 배선" 이 아니라 "구현" 이 된다 — **범위가 커진다**.
5. **P4 의 설계 판정(ⓐ vs ⓑ)을 미리 정해 두지 않았다.** ⓑ 를 권했으나 브리핑 조립의
   실제 구조를 열어 보지 않았다.
6. **`e2e:live`·`e2e:demo`·`e2e:rehearsal` 을 시연 후 한 번도 안 돌렸다.** P0 Exit 4 는
   `e2e:test` 만 요구한다 — 나머지 셋의 현재 상태는 **모른다**
   ([[redesign-goes-stale-in-three-suites]]: 하나를 초록으로 만들고 나머지 둘이 19건
   빨강이었던 전례).
7. **F1(역할별 화면 구분)의 규모를 재지 않았다.** 사용자가 *"구분해야할 요소들이 많아"*
   라고 했으므로 작지 않을 가능성이 높다. 후속 트랙으로 미뤘지만 **설계 정본이 없다는 것**
   자체가 리드타임이다.

---

## 부록. 근거 문서

| 문서 | 무엇 |
|---|---|
| `docs/audits/DIAGNOSIS_20260827_실서비스_전환.md` | 이 계획의 전 근거. §10 A/A′/B/C/D 전수 목록 |
| `docs/audits/diagnosis_20260827_원본/` | 7개 subagent 원 보고서 (272KB) |
| `docs/plans/PLAN_54_completion_roadmap.md` | 업무 9묶음 M0~M6 — **선행 완료** |
| `docs/plans/PLAN_58_demo_llm_activation.md` | **P5 의 owner** |
| `docs/plans/PLAN_34_production_runtime_deployment.md` | B그룹 배포 메커니즘 owner |
| `docs/plans/PLAN_46_donor_activation.md` | 에이전트 층 owner |
| `docs/HARNESS_PROTOCOL.md` | TDD·품질게이트·Clean Arch 정본 |
