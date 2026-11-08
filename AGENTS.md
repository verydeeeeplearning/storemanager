# AGENTS.md

## 제품 설계 철학 — 장기 구현의 공통 기준

제품 방향·설계·구현·리뷰 전에 [W 작업 트리의 MEMORY.md](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/MEMORY.md>)를 읽습니다. 목표는 **인간의 판단 없이도 제대로 가게를 운영하는 Agent**입니다. 구두 위임의 지속 적용, 업장별 동적 workflow·Decision, 실제 결과 확인·복구, 앱에 맞는 기억, 실제 trace 검증을 공통 원칙으로 유지합니다.

제품 철학의 정본은 위 문서 하나입니다. 현재 기본 폴더는 최신 구현과 다르므로 본문을 따로 복제하지 않습니다. W 통합 시 `MEMORY.md`와 관련 문서를 함께 가져오고 이 연결을 저장소 상대경로로 바꿉니다. 현재 구현·중지·미결은 최신 공통 인계를 따르며 철학 기록만으로 운영 권한을 확대하거나 구현을 자동 재개하지 않습니다.

관련 기술 근거는 [2026-10-15 LangChain 생태계 점검](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/docs/design/langchain-ecosystem-audit-20261015.md>)입니다. 최신 API와 관측 규약은 W의 현행 지침을 확인합니다. 아래 self-host Langfuse 전용 문구는 W의 2026-10-10 단일 선택 sink 개정 전 이력입니다.

**2026-10-19 최신 PLAN71 인계:** [공통 인계](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/docs/release/plan71/HANDOFF_next_agent_20261019.md>)를 먼저 읽습니다. 사용자가 작업을 재개하도록 지시했고 후속 선택 통합과 검증을 진행했습니다. 현재 구현은 W 작업 트리의 미커밋 상태이며 기본 폴더 코드와 다릅니다. 표준 전체 검사의 현재 입력 고정·실행 상태와 남은 실제 Agent 인수는 위 문서를 따릅니다. 10월 17일 중지 상태의 원격 보존과 이전 PLAN71·PLAN70 기록은 이력이며 후속 미커밋 구현이 원격에 반영됐다는 뜻이 아닙니다.


## 현재 인수인계 — 모든 Agent가 작업 전에 읽습니다

사용하는 도구와 관계없이 이 디렉토리에서 작업을 이어받는 Agent는 [최신 PLAN71 인계](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/docs/release/plan71/HANDOFF_next_agent_20261019.md>)를 먼저 읽습니다. Codex 채팅의 이전 내용을 볼 수 없어도 이 문서로 같은 작업 상태를 확인할 수 있습니다.

- 사용자가 2026-10-19에 작업 재개를 지시했습니다. R3-B·R4·R5와 앞 단계의 실제 인수 잔여는 미완료입니다. 최신 후속 통합과 검증은 공통 인계를 따릅니다.
- 실제 코드는 기본 폴더가 아니라 `C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저`(브랜치 `codex/plan71-handoff-20261017`)에 있습니다. 작업 위치·실제 로그·남은 검증은 인계 문서를 따릅니다.
- W의 현재 전체 검사 입력 고정과 실행 상태를 먼저 확인합니다. 실행 중인 고정 소스를 바꾸거나 예전 중지 checkpoint로 덮어쓰지 않습니다. 새 운영 권한·예산·모델 호출은 최신 인계의 경계를 유지합니다.
- [PLAN70 인계(2026-10-09)](docs/release/plan70/HANDOFF_next_agent_20261009_unresolved.md)는 Phase 6 중지 당시의 이력이며 현재 기준이 아닙니다.
- 루트 [HANDOFF.md](HANDOFF.md)도 같은 최신 W 공통 인계를 안내합니다. 도구별 인계를 따로 만들지 않습니다.

> 이 디렉토리에서 작업하는 모든 종류의 코딩 에이전트 공통 지침. Claude Code 는 CLAUDE.md(→ 본 파일 import)로 읽는다.
> 단일 출처: 테스트 운영 규칙은 `e2e/SSOT.md`(웹 E2E) + 루트 `TESTING.md`(Agent Kernel).

🔴 **이 파일은 라우터다.** 공통 지침은 이 파일에서 관리하며, 도구의 자동 적재 여부와 관계없이 먼저 읽습니다. 상세는 아래 표의
경로에 있다. 그 파일들은 자동으로 적재되지 않으므로 **해당 작업에 착수할 때 직접 열어야 한다.**
경로를 읽지 않은 채 시작하면, 그 파일이 기록해 둔 실측 함정을 그대로 다시 밟는다.

## 문서 라우팅 · 작업으로 찾기

| 지금 하려는 일 | 착수 전에 여는 파일 | 크기 |
|---|---|---|
| 코드를 고친다(TDD 사이클·품질 게이트·자가검증) | `docs/HARNESS_PROTOCOL.md` | 9.6KB |
| 다음 구현 작업을 결정한다 | `docs/plans/PLAN_00_index.md` §1.1 → `docs/plans/PLAN_25_phase1_wbs.md` | — |
| PLAN71 후속 작업을 이어받는다. R3-B·R4·R5와 이전 실제 인수는 미완료이며 W 전체 검사 입력 고정을 먼저 확인한다 | [W 작업 트리의 `docs/release/plan71/HANDOFF_next_agent_20261019.md`](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/docs/release/plan71/HANDOFF_next_agent_20261019.md>) | — |
| PLAN76(Agent 실행의 LangSmith Cloud 배포 전환)을 이어받는다. P0부터 시작하며 커밋·배포·비용은 사용자 승인이 필요하다. 구현은 W에서 한다 | [W 작업 트리의 `docs/release/plan76/HANDOFF_next_agent_20261101.md`](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/docs/release/plan76/HANDOFF_next_agent_20261101.md>) | 없음 |
| PLAN_70 중지 당시(2026-10-09)의 이력을 본다. 현재 상태는 PLAN71 인계가 대체했다 | `docs/release/plan70/HANDOFF_next_agent_20261009_unresolved.md` | — |
| PLAN68 옛 단계 파이프라인의 이력을 본다(mgr01 실행 구조는 PLAN_70 이 대체했다) | `docs/release/plan68/HANDOFF_next_agent_20261005.md` | — |
| 백엔드 커널 구현에 착수한다(현재 상태·차단 항목·사람 개입) | `docs/agents/execution-status.md` | 12KB |
| 테스트·E2E 를 돌린다, 또는 `web/` 을 고쳤다 | `docs/agents/e2e-control.md` | 35KB |
| LangChain·LangGraph·Deep Agents 코드를 만진다 | `docs/agents/langchain-ecosystem.md` | 6.6KB |
| LangGraph harness 도메인에 처음 진입한다 | `docs/agents/playbook-routing.md` | 2.4KB |
| 회의록을 쓰거나 액션아이템을 추출한다 | `docs/agents/team-and-meetings.md` | 1.7KB |
| 계획서·주석의 `[[슬러그]]` 인용이 무엇을 주장하는지 확인한다 | `docs/agents/memory-index.md` | 19KB |
| 테스트 마커·RED 스텁 인벤토리를 확인한다 | `TESTING.md` | 102KB |
| GCP 배포를 이어받는다 | `docs/operations/GCP_ENVIRONMENT_STATUS.md` | — |
| 옛 계정(`retired-operator`) 시절의 배포 이력을 본다 | `docs/operations/HANDOFF_20260819_GCP배포.md` | — |

⚠️ **`docs/agents/e2e-control.md` 는 크다.** 전체를 읽지 않아도 된다. 그 파일 머리말의 표에서
필요한 절(§A~§E)만 고른 뒤 `grep -n` 으로 제목을 찾아 그 범위만 읽는다.

## 문서 라우팅 · 증상으로 찾기

🥇 **증상이 원인을 닮지 않는 자리를 모아 둔 표다.** 아래 증상이 보이면 개별 실패를 읽기 전에
먼저 해당 절의 환경 조건을 확인한다.

| 증상 | 먼저 볼 곳 | 대개의 원인 |
|---|---|---|
| 웹 E2E 가 대량(80% 이상) 실패한다 | `docs/agents/e2e-control.md` §A | 코드가 아니라 환경(`web/.env.local`·재사용된 dev 서버·`web/.next` 오염) |
| `/tick` 이 500 이고 브리핑이 *"자동 처리 중 0"* 이다 | 같은 파일 §D·§E | 체크포인터 미설치. "볼 것이 없었다"가 아니라 **한 번도 돌지 못했다** |
| BFF 가 502 를 준다 | 같은 파일 §C | 백엔드에 도달조차 못 했다(503·401 과 다른 신호다) |
| 테스트는 초록인데 서버 로그에 `UndefinedColumn` 이 쌓인다 | 같은 파일 §E | 보조 DB(`storeos_dev`·`live`·`qa`)에 마이그레이션이 안 갔다 |
| 시드가 hosted 를 향한다 | 같은 파일 §B | `.env` 의 DSN 이 스크립트 기본값을 이긴다 |
| 계획서의 ✅ 와 실제 동작이 어긋난다 | `docs/agents/execution-status.md` | 자기신고 진척은 한 칸 미끄러진다. 레지스트리가 이긴다 |
| `git ls-files` 결과에 `\354\262\255` 같은 값이 나온다 | 아래 **검색 규약** | 기본 출력이 비ASCII 경로를 escape 한다. `-z` 를 붙여야 한다 |
| LangChain 어휘로 검색했더니 히트 절반이 남의 코드다 | 같은 곳 | `archive/reference/` 는 vendored 사본이다. 범위를 좁혀야 한다 |

## 검색 규약 · 이 레포에서 검색이 조용히 틀리는 세 자리

🥇 **세 함정 모두 실패가 아니라 *"덜 찾음"* 으로 나타난다.** 결과가 나오므로 잘못됐다는
신호가 없고, 그 위에서 내린 결론은 근거가 부족한 채로 확신에 찬다.

1. **한글·공백이 든 추적 경로가 409개다.** `git ls-files` 는 기본적으로 비ASCII 경로를
   따옴표로 감싸고 escape 하므로, 그 출력을 그대로 파이프에 넘기면 한글 경로가 통째로
   빠진다. 실측(2026-09-05)에서 추적된 `.md` 639개 중 **106개**가 이 방식으로 사라졌다.
   따라서 목록을 프로그램이 읽을 때는 **반드시 `git ls-files -z`** 로 NUL 구분자를 쓴다.
   ⚠️ 경로를 ASCII 로 정규화하지 않는다. 이 레포에서는 그 편이 더 해롭다(감사 §7).
2. **`archive/reference/Langchain/playbook/` 은 vendored 사본이다.** LangChain·harness
   어휘로 검색하면 히트의 48~66%가 그 트리에서 나온다(`middleware` 597건 중 391건,
   `subagent` 1,022건 중 598건). 구현 근거를 찾을 때는 `-- ':!archive/reference'` 로
   제외한다. 반대로 패턴 영감을 찾을 때는 그 트리가 목적지다.
   🔒 Store OS 도메인 어휘는 오염되지 않았다(`store_id` 는 0.3%). 즉 이 규약이 필요한 것은
   **프레임워크 어휘**를 검색할 때다.
3. **`graft callers` 는 Python 호출처를 놓친다.** 실측(2026-10-04)에서 Python 메서드 호출처
   13곳 중 `graft callers` 는 **2곳**만 찾았고, 놓친 곳에는 보안 재검증 호출도 있었다.
   정밀 해석 옵션 `graft build --lsp` 는 Windows 에서 언어 서버를 찾지 못해 동작하지 않는다.
   따라서 graft 는 낯선 영역의 위치 파악(`graft ask`·`map`·`skeleton`)에 쓰고, 이름 변경·영향
   범위·보안 불변식처럼 빠짐없이 찾아야 하는 검색은 `graft grep`(같은 측정에서 13곳 전부)
   또는 Grep 으로 한다. `graft init` 이 만드는 `.ignore` 는 graft 카드를 ripgrep 결과에 섞으므로
   두지 않는다.

## 문서 충돌 위계 (Store OS wins)

구현 근거가 충돌하면 **위쪽이 이긴다**. 전체 위계와 근거는 `docs/HARNESS_PROTOCOL.md` §0 에 있다.

```
제품SPEC(docs/specs) · TESTING.md
  > src/domain/interfaces/ports/ 패키지 (contract-first 단일 포트 표면)
  > PLAN_27/28/29 (런타임·오버레이 계약)
  > 개별 PLAN_NN
  > playbook card·checklist (advisory)
  > playbook handbook (패턴 영감)
  > docs_link_only 외부 URL (discovery 전용, 구현 근거 인용 금지)
```

🔴 **공식 API 는 라이브로 확인한다.** 모델 weight 의 LangChain 지식은 낡는다.
**context7 MCP**(`resolve-library-id` → `query-docs`)를 1차로, 없으면 공식 docs 를 WebFetch 한다.
설치본을 직접 확인하는 것(`uv run python -c ...`)이 가장 강한 증거이며 문서보다 우선한다.

## 프로젝트 개요
- 제품: **내 가게 매니저 (Store OS)** — LangGraph outer runtime 기반의 자영업 운영 OS. bounded LangChain inner agent, propose-only soft memory, MON-03 async Deep Agents, reviewed MCP와 approved-outbox remote sandbox가 active runtime에 연결돼 있다. 상세: `docs/specs/`, `docs/plans/`.
- M5 status: MON-03 async dossier Deep Agents lifecycle is active; general-purpose Deep Agents remains planned/contract-only.
- 표면(Phase 1): Next.js 웹 대시보드 + 모바일웹(매직링크). 백엔드: FastAPI + LangGraph active runtime + MON-03 Deep Agents lifecycle. 상태: Supabase.
- **PLAN_39 status: M0.1~M6 production code path implemented; 최종 local gates와 external rollout evidence는 `PLAN_39`/`TESTING.md`를 따른다.**
- 패키지매니저: pnpm(웹) / uv(백엔드 — `uv sync --frozen --group dev`, `uv.lock` 고정). 개발 서버: `pnpm dev` (http://localhost:3000)
- Next.js 웹·모바일웹과 Expo 직원앱의 **정적 제품 프로토타입**, store-scoped 비실행 proposal API/검토함, Playwright critical flow가 구현돼 있다. 실 capability read model·runtime 실행승인·push/native 배포는 아직 미완료다. 백엔드 커널(`src/`)은 mid-flight다. 현재 상태와 다음 작업은 `docs/agents/execution-status.md` 를 본다.
- ⚠️ **프론트는 웹앱 하나다(2026-08-16 결정 · 2026-08-17 예외 조항 삭제).** 마이파이소 제품 표면은 **전부 `web/`** 다 — **직원(F그룹) 표면 포함**. `archive/mobile/`(Expo)은 **동결이지 삭제가 아니다**: 61 tests가 회귀 센서로 계속 돌지만 **더 만들지 않는다**. 포기한 것 = 푸시·오프라인 큐, 얻은 것 = **인앱결제 심사 리스크 소멸**. 이는 `docs/application/10_플랫폼_전략/11` §3("Expo가 기본")에서의 **명시적 이탈**이며 근거·대가는 `PLAN_49` §0.2 에 있다.
  - 🔴 **2026-08-17 정정 — 구 조항 *"직원 표면은 `archive/mobile/`이 소유한다"* 는 실물 없는 약속이었다.** 설계상 직원 화면은 8장(`A-INVITE`·`A-SHOME`·`A-SYNC`·`A-SCHK`·`A-SSCHED`·`A-SMORE`·`A-SATT`·`A-INCIDENT`)인데 `archive/mobile/`은 **라우트 2개**(`app/index.tsx` 1,592줄에 전 기능 압축 + `_layout`)뿐이다. 오프라인 큐·staff-actions 라이브러리는 실재하나 **화면은 소유하고 있지 않았다.** 그 조항의 근거로 적힌 *"웹 설계 정본에 직원 화면이 없다"* 는 플랫폼 논거가 아니라 **설계 공백**이므로 플랫폼을 가르는 사유가 되지 못한다.
  - ⚠️ **직원 웹 화면의 설계 정본은 여전히 없다.** `_설계브리프` §4.1이 *"직원(F그룹)은 모바일 전용이므로 웹버전에서 제외"* 로 못박아 웹 데모 26장이 전부 점주다. 구현 전에 앱 디자인(`A-SHOME` 등)을 웹 폼팩터로 옮기는 판단이 선행된다.
- ⚠️ **`/ops`·`/onboarding` 은 마이파이소 표면이다.** 구 `[surface]` 프로토타입의 AgentOps·연결요청은 2026-08-16 에 `/agent-ops`·`/store-onboarding` 으로 옮겼고, 2026-10-07 PLAN_70 Phase 2 에서 구 표면 16개 키와 함께 지웠다. 남은 `[surface]` 키는 8개(`owner`·`hq`·`labor`·`monitoring`·`forecast`·`franchise`·`social`·`location`)다. Next 는 정적 라우트가 동적 `[surface]` 를 이기므로, 같은 이름의 정적 라우트를 새로 만들면 남은 표면이 **조용히 도달 불가**가 된다. `web/lib/surfaces.test.ts` 의 섀도잉 센서가 이를 막는다.

## 항상 적용되는 규약 (요약 · 근거는 계층 2 파일에 있다)

**LangChain 생태계 우선.** 이것은 선호가 아니라 이 레포의 전제다. 상세와 결정 이력은
`docs/agents/langchain-ecosystem.md`, 강제 센서는 `test/harness/test_langchain_ecosystem.py` 다.
🔒 소스 주석이 인용하는 `AGENTS.md §5` 는 아래 **5번 항목**을 가리킨다.

1. **생태계가 이미 푼 문제를 다시 풀지 않는다.** 구조화 출력·출력 파싱·에이전트 루프·도구 바인딩·
   체크포인팅·HITL interrupt 는 전부 프레임워크 계약이 정본이다. 구조화 출력은
   `langchain.agents.structured_output` 의 **`ToolStrategy`** 를 쓴다. 모델 응답에서 JSON 을
   손으로 긁는 파서를 새로 쓰지 않는다.
2. 🔒 **파싱은 LangChain 쪽으로 한다.** provider native(`ProviderStrategy`)를 쓰지 않는다
   (결정 2026-08-15). provider 별 방언에 기대면 provider 를 바꿀 때 파싱 계약이 함께 깨진다.
3. **경계는 우리 것, 메커니즘은 생태계 것.** privacy·예산·인가·감사·RLS 는 Store OS 포트가
   소유한다(`ModelGatewayPort`·`ToolPolicyGateway`·outbox). 프레임워크를 그 안쪽에 두되
   프레임워크가 요구하는 계약을 깨지 않는다. 둘이 충돌하면 계약을 넓힌다.
4. **버전은 실제 설치본과 맞춘다.** `pyproject.toml` 하한 ≠ 설치본이면 조사 결론이 통째로 틀린다.
   확인은 반드시 `uv run` 으로 한다(맨 `python` 은 다른 인터프리터일 수 있다).
5. **평가도 관측도 self-host Langfuse 하나다.** 싱크가 둘이면 국외이전 표면이 두 배가 된다.
   OTLP 인증은 `LANGFUSE_*` 에서 파생한다. `actor_id` 는 이전에도 지금도 내보내지 않는다.

**에이전트 설정 미러 불변식.** `.claude/`(agents·commands·skills)와 `.codex/prompts/` 는 **같은
상대경로·바이트 동일**로 미러한다(flat 금지). 한쪽을 추가·수정·삭제하면 다른 쪽도 같은 경로로
반영한다. `test/harness/test_harness_selfcheck.py` 의 미러 센서가 이를 강제하며, 발산하면 CI 가
빨개진다. 다만 그 빨강이 머지를 자동으로 막지는 않는다(아래 **CI** 절).

⚠️ **이 불변식의 소비자를 확인하지 못했다(2026-09-05 실측, CDX-1).** `.codex/prompts/` 를
실제로 읽는 도구를 레포 안에서도 이 기계에서도 찾지 못했다. 그런데 **바이트 동일을 유지하는
비용은 확정적으로 지출된다** - 52개 파일이 두 벌이라 에이전트 설정을 검색하면 히트가 항상
두 배로 나온다(NOISE-7). 그 대가를 알고 유지하는 것과 모르고 유지하는 것은 다르므로
여기 적어 둔다. 🔒 지우지 않는 이유는 *"소비자를 찾지 못했다"* 가 *"소비자가 없다"* 는
아니기 때문이다. Codex 세션이 이 경로를 읽는지 확인하기 전까지는 유지한다.

**개발 프로토콜.** TDD 사이클(RED→GREEN→REFACTOR), Phase 분할, 품질 게이트, 자가검증 명령의
정본은 `docs/HARNESS_PROTOCOL.md` 다. 코드를 고치기 전에 연다. 특히 두 가지를 기억한다.
Phase 마다 전체 스위트를 돌리지 않고 바뀐 파일과 영향받는 디렉터리만 돌린다(전체는 계약 변경
시점과 묶음 종료 시점에 한 번씩). 그리고 **돌리지 않은 숫자를 커밋 메시지에 적지 않는다.**

## 코드베이스 Memory MCP
- `.mcp.json`에 `codebase-memory-mcp`가 등록되어 있다. Codex/Claude 세션 재시작 후 MCP 도구가 보이면, 코드 탐색·영향도 파악·아키텍처 질문에는 `search_graph`/`query_graph`/`trace_path`/`get_architecture`를 우선 사용해 repo graph memory를 조회한다.
- 🔴 **이 도구는 이 기계 전용이다(2026-09-05 정정).** 인덱스는 한글/공백 경로 이슈를 피하려고 `C:\Users\aquap\AppData\Local\codebase-memory-mcp\store-os-repo` junction 기준으로 만들었고, 그 junction 은 레포가 아니라 **이 컴퓨터**에 있다. 따라서 다른 기계에서 클론한 사람에게는 이 도구가 없거나 빈 인덱스를 준다. 위 문장을 *"이 레포의 공용 도구"* 로 읽으면 안 된다. 코드 변경이 많으면 `index_repository`를 다시 실행한다.
- graph memory는 탐색 가속용이다. Store OS 정본은 여전히 `AGENTS.md`·`docs/HARNESS_PROTOCOL.md`·`PLAN_00/25`·해당 PLAN·테스트이며, 공식 API/보안/구현 근거가 필요하면 `docs/agents/playbook-routing.md` 의 규칙대로 라이브 공식 docs를 확인한다.

## 작업 원칙
- 코드 변경 후 관련 critical flow의 E2E + 관련 커널 테스트가 통과하는지 확인한다(센서).
- 테스트 실패는 trace/로그로 진단한다(추측 금지). **앱 버그를 테스트로 가리지 않는다.**
- 권한·격리·룰엔진은 프롬프트가 아니라 **코드/테스트로 강제**한다(SPEC §5.1).
- 시크릿은 env로만 다룬다. 테스트 표면 endpoint(/api/test/*)는 prod에서 반드시 비활성.

## CI
- PR마다 웹 E2E(`e2e.yml`) + 백엔드 테스트(`backend-tests.yml`) 실행. 웹 실패 trace는 아티팩트로 업로드.
- 🔴 **CI 는 자문이다. 머지를 막지 못한다.** 무료 플랜이라 필수 체크를 걸 수 없다(branch protection API 403). **따라서 머지 전에 `gh run list --branch <브랜치>` 로 직접 확인한다.** 근거·절차는 `CONTRIBUTING.md` §5.
- CI 실패는 웹: e2e-debug → healer, 백엔드: pytest 출력/로그 순으로 처리한다.

## 클린 아키텍처 (백엔드)
- domain(엔티티·계약)은 외부 의존 0. use case는 port 인터페이스에만 의존. 의존성 주입은 composition root에서만.
- 테스트는 port(계약)에 대해 작성하고, 지금은 in-memory fake로 검증한다. 실제 어댑터가 생기면 fixture만 교체한다.
- **종속규칙은 `test/harness/test_clean_arch_boundaries.py`(AST import-guard)가 강제한다** — domain의 외부의존·application의 infrastructure import는 pytest 실패. 작업 규약 정본은 `docs/HARNESS_PROTOCOL.md`.

[2026-10-17 중지 checkpoint 이력](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/docs/release/plan71/HANDOFF_next_agent_20261017.md>)은 보존하며 현재 기준과 구분합니다.
