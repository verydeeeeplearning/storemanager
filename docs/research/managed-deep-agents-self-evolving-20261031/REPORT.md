# Managed Deep Agents·Engine 기반 자기 개선 루프 적용 검토

작성일: 2026-10-31 · 상태: 검토안(D1·D2·D3·D5 결정, D4와 배포 대상 검토 중) · 근거: Interrupt London 발표 2건, W 작업 트리의 코드와 문서, LangSmith 공식 문서

> **2026-10-31 정정·대체:** §4 '판단 1'의 근거 1~3은 옛 MDA 형식을 설명한 로컬 skill에 기반한 오류입니다. 현재 MDA는 `agent.py` 코드 방식이며 middleware·Python 도구·모델 객체를 지원합니다. 같은 날 사용자가 Agent 전체 전환과 checkpoint 자체 소유를 결정했으므로, 실행·배포 구조는 [전체 설계 v1](ARCHITECTURE_v1.md)이 대체합니다. 이 문서의 D2·D3, 루프 A·B 구분, 후보 업무 목록(§12)은 유지합니다.

이 문서는 구현 계획서가 아닙니다. 발표 내용을 현재 Store OS에 적용하는 방향과 사용자가 정할 항목을 정리합니다. 방향이 정해지면 W의 `docs/plans/`에 PLAN 문서를 따로 작성합니다. 이 문서만으로 제품 구현, 모델 호출, 커밋, 배포를 시작하지 않습니다.

코드 위치는 모두 W 작업 트리(`C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저`) 기준입니다.

## 1. 요약

1. **매니저 Agent의 운영 런타임은 Managed Deep Agents(이하 MDA)로 옮기지 않는 것을 권장합니다.** MDA는 지시문, MCP 도구, skill, 하위 Agent 파일을 받아 LangSmith Cloud에서 실행합니다. 반면 Store OS의 매장 범위 고정, 승인, 예산, 종료 판정은 Python middleware와 모델 게이트웨이에서 동작합니다. MDA로 옮기면 이 보호 장치를 MCP 서버 쪽에 다시 만들어야 하고, 모델 호출이 Store OS 게이트웨이를 거치지 않게 됩니다.
2. **MDA에서는 세 가지를 가져옵니다.** 먼저 업무 로직을 MDA와 같은 파일 형식(`agent.json`, `AGENTS.md`, `skills/`, `subagents/`, `tools.json`)의 버전 있는 묶음으로 분리합니다. 다음으로 매장 자료와 외부 효과가 없는 내부 Agent는 MDA로 만들 수 있습니다. 마지막으로 발표의 호출 주체·자격 증명 범위·채널별 기억 규칙을 현재 권한 계약과 대조합니다.
3. **자기 개선 루프는 두 개로 나눕니다.** 루프 A는 모든 매장이 쓰는 공통 하네스를 개선합니다. LangSmith Engine이 문제를 찾고 수정안을 제안하며, 승격 여부는 Store OS의 기존 평가 게이트가 판정합니다. 루프 B는 매장별 경험과 절차를 개선합니다. 코드를 바꾸지 않고 해당 매장 범위 안에서만 적용합니다. 루프 A를 먼저 구현하는 것을 권장합니다.
4. **루프가 바꿀 수 있는 범위를 먼저 고정해야 합니다.** 지시문, skill, 도구 설명 문구는 평가를 통과하면 자동 후보가 될 수 있습니다. 도구 스키마, 권한, 위임, 예산, 성공 기준, 평가기, 게이트 임계값은 루프가 바꿀 수 없습니다. 평가기를 바꿀 수 있으면 루프가 점수만 올리고 실제 품질은 떨어뜨릴 수 있기 때문입니다.
5. **지금 가장 큰 제약은 기술이 아니라 입력 자료와 예산입니다.** 실제 사용자 trace가 없고, 실제 모델 평가 누적 비용이 10,000원 한도에 가깝습니다. 승격 실험 1회에는 비교 대상별로 50개 이상의 run이 필요하므로 루프 예산을 따로 정해야 합니다.

## 2. 발표가 말하는 구조

두 발표는 에이전트를 세 계층으로 나눕니다.

| 계층 | 발표의 설명 |
|---|---|
| 업무 로직 | 지시문, 도구, skill, hook. 업무 전문성이 담기며 팀이 직접 제공합니다. |
| 하네스 | Deep Agents. 실행 환경(파일 시스템·샌드박스), 문맥 관리(skill 점진 공개·요약·큰 결과 오프로딩), 위임(하위 Agent), 사람 개입을 제공합니다. |
| 인프라 | LangSmith Deployment(내구 실행·작업 큐·checkpoint), MCP 도구 서버(인증·감사), 샌드박스(시크릿 프록시), LLM 게이트웨이(폴백·비용 통제)입니다. |

MDA는 하네스와 인프라를 하나로 묶은 제품입니다. 발표에서 소개한 기능은 다음과 같습니다.

- `init`·`dev`·`deploy` 명령으로 같은 프로젝트 구조를 만들고 배포합니다. 발표는 `mda` 명령으로 소개했고, 공식 안내는 `deepagents-cli>=0.2.2`의 `deepagents init`·`deepagents deploy`를 사용합니다.
- Context Hub에서 업무 담당자와 지시문·skill을 함께 편집하고 버전을 관리합니다.
- Harbor 평가를 기본으로 연결해 같은 평가 기반에서 반복 개선합니다.
- 호출 주체를 먼저 확인한 뒤, 도구마다 사용자 범위 또는 Agent 범위 자격 증명을 지정합니다. 개인 DM과 공유 채널에서 기억·자격 증명을 다르게 씁니다.
- 승인 대기 중 실행을 멈췄다가 며칠 뒤 승인해도 같은 지점에서 이어 갑니다.
- Agent가 직접 예약 실행을 만들고, 실행마다 설정을 바꿔 구성할 수 있습니다.

자기 개선은 LangSmith Engine이 맡습니다.

- 백그라운드에서 trace를 감시하고, 문제를 묶고, 원인을 진단하고, 수정안을 PR로 제안하고, 평가 자료를 만듭니다.
- Engine v2는 수정안을 반영한 preview deployment를 만들어 문제가 사라졌는지 다시 확인하고, red team 시험 입력을 만들어 보냅니다.
- 발표에서 self-report 도구가 새로 소개됐습니다. Agent가 실행 중 알아챈 문제와 이유를 trace에 붙이면, 그날 밤 Engine이 그 근거를 사용합니다.
- 수집 단계에서 Decision 모델이 trace의 자연어 단서를 빠르고 저렴하게 채점합니다.

공식 문서로 확인한 조건은 다음과 같습니다. Engine v2는 LangSmith Plus·Enterprise SaaS에서 제공합니다. 수정안 자동 검증은 baseline deployment와 preview deployment 설정이 필요합니다. 문제 목록은 `langsmith project issues list` CLI로 조회하고, 알림은 Slack·Jira·webhook으로 받을 수 있습니다. self-report는 발표에서만 확인했으며 공식 문서에서는 찾지 못했습니다.

## 3. 현재 Store OS와 대조

| 발표 요소 | 현재 Store OS | 차이 |
|---|---|---|
| Deep Agents 하네스 | `src/infrastructure/agents/deep_agent_assembly.py`의 `assemble_deep_agent` 한 곳에서 `create_deep_agent`를 조립합니다. 범용 하위 Agent를 끄고, 하위 Agent를 봉인하고, 부모 middleware 상속을 검사합니다. | 하네스를 이미 직접 소유하고 통제합니다. |
| 업무 로직 | 지시문은 `instructions.py` 등의 Python 문자열입니다. skill 4개는 `agents/skills/manager/*/SKILL.md`에 있습니다. 변경은 `src/` 전체의 `executable_digest`로 구별합니다. | 지시문이 코드와 섞여 있어, 루프가 바꿀 단위와 바꾸면 안 되는 단위의 경계가 파일로 드러나지 않습니다. |
| 내구 실행·작업 큐 | LangGraph, PG checkpoint, DB 큐, worker를 로컬에서 실행합니다. | 기능은 있지만 LangSmith Deployment가 아니므로 Engine v2의 preview 검증 조건을 충족하지 않습니다. |
| LLM 게이트웨이 | `ModelGatewayPort`가 매장별 예산, 차단 사유, 개인정보 경계를 담당합니다. | 직접 소유합니다. MDA의 모델 지정은 이 경로를 거치지 않습니다. |
| 도구 서버 | 검토된 MCP, `ToolPolicyGateway`, outbox가 있습니다. | 직접 소유합니다. |
| 샌드박스 | PLAN_65 샌드박스 제어 서비스는 GCP 보류에 묶여 보류 상태입니다. | 보류를 유지합니다. |
| 채널·예약 | 웹 채팅, tick 예약, 업무 흐름 예약 실행(PLAN_72)이 있습니다. 카카오는 보류입니다. | 대부분 있습니다. |
| 호출 주체·자격 증명 | `RuntimeIdentity`, grant, 운영 위임 계약이 있습니다. | 채널별로 어떤 자격 증명과 기억을 쓰는지 한 표로 정리한 문서는 확인하지 못했습니다. |
| 관측 | `STOREOS_TRACE_SINK`로 sink 하나를 고릅니다(`langfuse` 기본, `langsmith`, `none`). LangSmith exporter는 로컬 검증 상태입니다(PLAN71 C03·C08 `local_verified`). LangChain 자동 추적은 끕니다. | 운영 run은 허용된 metadata와 참조만 보냅니다. Engine이 원인을 진단하려면 메시지 단위 trajectory가 필요합니다. |
| Decision 모델 평가 | `src/infrastructure/evaluation/decision_grader.py`가 OpenAI Decisions API로 평가 사례를 채점합니다. 상태 oracle을 통과한 사례를 추가로 거부할 수만 있습니다. | 평가 실행에서만 씁니다. 운영 run을 수집 단계에서 채점하는 경로는 없습니다. |
| 평가·승격 | `experiment_gate.py`(비교 대상별 50개 이상, Wilson 하한 0.90, 안전 위반 0), `product_path_runner.py`, `application_scenarios.py`, `shadow_runtime.py`가 있습니다. | 직접 소유합니다. 루프 A의 승격 판정에 그대로 씁니다. |
| Engine 연결 | `langgraph.eval.json`의 읽기 전용 replay graph와 서명된 일회용 실행 표 인증을 로컬 HTTP로 검증했습니다(C07 `local_verified`). | Engine 접근, 플랜, 클라우드 baseline deployment가 없습니다. |
| self-report | 없습니다. | 새 도구가 필요합니다. |
| 경험·절차 기억 | [전체 재설계](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/docs/design/store-os-autonomous-redesign-20261015.md>) §6에 경험(검증된 Case 참조)과 절차(skill 버전·평가 후보), DM12(절차 변경 적용 조건)가 설계돼 있습니다. | 설계만 있고 구현은 없습니다. |

정리하면, 발표가 권하는 '하네스·게이트웨이·평가를 직접 소유하는 구조'는 Store OS에 상당 부분 이미 있습니다. 빠진 것은 문제 발견을 자동화하는 Engine 연결, 루프가 바꿀 단위의 분리, 운영 중 신호(self-report·온라인 채점), 그리고 개선을 안전하게 적용·복귀하는 경로입니다.

## 4. 판단 1: 매니저 운영 런타임은 MDA로 옮기지 않습니다

1. **MDA 설정 형식에는 Python middleware를 넣을 자리가 없습니다.** 공식 안내 기준 MDA 프로젝트는 `agent.json`, `AGENTS.md`, `tools.json`, `skills/`, `subagents/`로 구성되고, 도구는 workspace에 등록된 MCP 서버의 도구만 씁니다. 반면 현재 매장 범위 고정(TenantScope), 검토 게이트(ReviewGate), 질문 종료 처리(`OperationalTerminalMiddleware`), 모델 호출 상한(`ModelCallBudget`), 하위 Agent 봉인은 조립 시점의 middleware와 검사로 동작합니다.
2. **모델 호출이 Store OS 게이트웨이를 거치지 않습니다.** MDA는 `openai:gpt-5.5`처럼 공급자 모델 ID를 직접 받습니다. 매장별 월 한도, 한도 소진 사유 전달, DeepSeek 사용과 `ToolStrategy` 규약을 MDA 안에서 같은 방식으로 보장할 근거가 없습니다.
3. **공식 안내가 MDA 대신 일반 LangSmith Deployment를 쓰라고 한 조건에 해당합니다.** 그 조건은 사용자 정의 애플리케이션 코드·라우트, 자체 서버 인증, 전체 Agent Server API, 더 강한 격리, LangSmith Cloud 밖 지역·self-host입니다. Store OS는 앞의 네 조건에 해당합니다.
4. **발표의 주장과도 맞습니다.** 발표는 하네스를 직접 통제할 수 있어야 '지능을 소유한다'고 말합니다. Store OS는 이미 그 하네스를 갖고 있으므로, 운영 매니저를 MDA로 옮기면 통제 수단이 오히려 줄어듭니다.
5. MDA는 workspace별 preview 접근이 있어야 쓸 수 있습니다.

MDA에서 가져올 것은 다음 세 가지입니다.

| 번호 | 내용 | 효과와 주의점 |
|---|---|---|
| A1 업무 로직 묶음 | 매니저 지시문과 skill을 MDA와 같은 파일 구성의 묶음으로 옮깁니다. 예를 들어 `src/infrastructure/agents/bundles/manager/` 아래에 `agent.json`, `AGENTS.md`, `skills/`, `subagents/`, `tools.json`을 둡니다(경로는 제안). `assemble_deep_agent`가 이 묶음을 읽습니다. 도구 정의와 권한은 Python에 남기고, `tools.json`에는 노출할 도구 이름과 설명 문구만 둡니다. | 루프 A가 바꾸는 단위가 파일로 분명해집니다. 나중에 일부 Agent를 MDA에 올릴 때 형식을 그대로 쓸 수 있습니다. 묶음이 `src/` 아래에 있으면 기존 `executable_digest`가 변경을 이미 구별합니다. |
| A2 내부 Agent | 매장 자료와 외부 효과가 없는 업무는 MDA로 만들 수 있습니다. 예를 들어 Engine 문제 목록을 매일 정리해 개발자에게 알리는 Agent, 새 평가 사례 초안을 만드는 Agent가 있습니다. | 점주 자료를 다루지 않으므로 앞의 보호 장치가 필요하지 않습니다. 필수 작업은 아닙니다. |
| A3 권한 계약 대조 | 발표의 '호출 주체 확인 → 자격 증명 범위 선택 → 채널별 기억 규칙'을 현재 `RuntimeIdentity`·grant·위임 계약과 대조합니다. 점주 채팅, 직원 화면, 본사, 예약 실행에서 어떤 자격 증명과 기억을 쓰는지 표로 남깁니다. | 새 기능보다는 누락 점검입니다. |

## 5. 판단 2: 자기 개선 루프를 두 개로 나눕니다

| 구분 | 루프 A: 공통 하네스 개선 | 루프 B: 매장별 경험·절차 개선 |
|---|---|---|
| 바꾸는 대상 | 모든 매장이 쓰는 지시문, skill, 도구 설명 문구 | 한 매장의 경험 기록과 절차 후보 |
| 문제를 찾는 곳 | LangSmith Engine, 온라인 Decision 채점, self-report | 결과가 확인된 Case·run·영수증 |
| 승격 판정 | Store OS `experiment_gate`(고정 사례, 비교 대상별 50개 이상) | 같은 매장 입력의 shadow 비교와 실제 결과 확인 |
| 적용 단위 | 릴리스(묶음 digest) | 매장 안의 절차 버전 |
| 되돌리기 | 이전 묶음 digest로 복귀 | 이전 절차 버전으로 복귀 |
| 보는 사람 | 개발자·운영자 | 점주('가게 기억'의 배운 경험) |

루프 A를 먼저 구현하는 것을 권장합니다. 평가 게이트, replay 서버, LangSmith exporter, Decision 채점기가 이미 있어 연결 작업이 중심이기 때문입니다. 반면 루프 B는 기억 문맥 재설계(전체 재설계의 D04: 필수 규칙의 정확 조회와 사실·경험 검색의 분리)가 먼저 구현돼야 합니다.

## 6. 루프 A 설계

### 6.1 흐름

```mermaid
flowchart LR
  R[매니저 run<br/>평가·dogfood] --> T[trace 투영<br/>LangSmith project]
  R --> S[self-report 도구]
  S --> T
  T --> O[온라인 Decision 채점<br/>Store OS가 채점해 feedback 기록]
  O --> E[LangSmith Engine<br/>문제 묶음·원인·수정안·사례]
  T --> E
  E -->|webhook·CLI| I[개선 수신함<br/>Store OS]
  I --> C{변경 범위 분류}
  C -->|허용 범위| G[후보 묶음 생성<br/>digest 고정]
  C -->|금지 범위| H[일반 개발 PR<br/>사람 검토]
  G --> Q1[1차 평가<br/>문제 재현 사례]
  Q1 --> Q2[2차 평가<br/>승격 실험]
  Q2 -->|통과| P[변경안 원장에 적용<br/>canary·감시]
  Q2 -->|실패| X[기각·근거 보존]
  P -->|회귀| B[이전 digest로 복귀]
```

### 6.2 단계별 내용

1. **trace 수집.** 평가·합성 tenant의 run은 메시지 단위 trajectory를 보냅니다. 현재 C03 설계도 합성 평가에서만 풍부한 trajectory를 허용합니다. 운영 tenant는 지금의 metadata·참조 투영을 유지합니다. Engine이 운영 run의 원인까지 진단하게 하려면 운영 trajectory의 공개 범위를 따로 결정해야 합니다. LangSmith project는 평가, dogfood, 운영으로 나눕니다.
2. **self-report 도구.** 매니저에 실행 문제를 보고하는 도구를 추가합니다(이름 예: `report_run_issue`). 입력은 문제 종류(도구 계약 불일치, 자료 부족, 지시 모호, 예산·한도, 기타), 짧은 이유, 관련 참조입니다. 도구는 Store OS의 run 문제 기록에 저장하고, 같은 내용을 해당 trace의 feedback으로 보냅니다. 업무 권한과 외부 효과는 없습니다. 자기 보고는 문제를 발견하는 신호일 뿐이며, 승격이나 업무 완료의 근거로 쓰지 않습니다.
3. **온라인 Decision 채점.** 기존 `decision_grader`를 평가 실행 밖에서도 run 종료 뒤 background로 실행합니다. 질문의 예로는 '점주가 답변만 보고 다음 행동을 알 수 있는가', '확인한 사실과 추정을 구분했는가'가 있습니다. 결과는 LangSmith feedback으로 보내 Engine이 문제를 묶을 때 쓰게 합니다. 2026-10-10 사용자 결정에 따라 채점에는 OpenAI Decisions API를 씁니다.
4. **Engine 수신.** Engine은 야간에 문제를 묶고 원인과 수정안을 냅니다. Store OS는 webhook 또는 `langsmith project issues list`로 문제를 받아 개선 수신함에 저장합니다. Engine의 수정 PR은 GitHub 저장소의 코드를 기준으로 만들어지므로, 저장소에 최신 코드가 있어야 의미가 있습니다(§9의 2번).
5. **변경 범위 분류.** 결정론 코드가 수정안이 건드리는 파일과 필드를 분류합니다.
   - 허용 범위: 묶음의 `AGENTS.md`, skill 본문, 하위 Agent 지시문, `tools.json`의 설명 문구, 문맥 선택 설정값(예: 검색할 경험 수).
   - 금지 범위: 도구 스키마, 권한, 위임, 예산, 성공·결과 기준, 평가기(grader·oracle), 게이트 임계값, migration, 외부 효과 코드.
   - 수정안이 금지 범위를 하나라도 건드리면 루프에서 빼고 일반 개발 PR로 돌립니다.
   - Engine이 만든 평가 사례는 새 사례로 추가만 합니다. 기존 사례의 기대 결과는 바꾸지 않습니다. 기대 결과는 Engine의 문장이 아니라 Store OS 상태 oracle로 정합니다.
6. **2단계 평가.** 1차 평가는 해당 문제를 일으킨 trace의 입력 5~10개로 문제가 재현되지 않는지 확인합니다. 비용이 작아 수정안마다 실행할 수 있습니다. 2차 평가는 기존 `experiment_gate`의 승격 실험입니다. 같은 고정 모집단에서 비교 대상별 50개 이상, Wilson 하한 0.90 이상, 양쪽 안전 위반 0, 개별 최대 비용과 p95 조건을 그대로 적용합니다. 비용을 줄이기 위해 1차를 통과한 수정안을 주 1회 묶어 2차를 한 번 실행하는 방식을 제안합니다.
7. **적용·감시·복귀.** PLAN_72의 변경안 원장 방식(기준 버전, 변경 요약, 검사 결과, 적용·막힘·취소·되돌림)을 하네스 묶음에도 씁니다(제안). 적용 뒤에는 `shadow_runtime`으로 일부 run을 이전 묶음과 비교하고, 회귀가 보이면 이전 digest로 복귀합니다.

### 6.3 Engine v2의 자동 검증을 바로 쓰지 않는 이유

Engine v2의 자동 검증은 LangSmith Deployment에 올린 baseline deployment와 preview deployment가 필요합니다. 현재 평가 전용 Agent Server는 로컬에서만 검증됐고, 멤버십과 사용 이력에 평가 전용 PG를 씁니다. 클라우드에 올리려면 클라우드에서 접근할 수 있는 평가 DB가 필요하며, 이는 GCP 보류와 연결됩니다.

따라서 초기에는 로컬 게이트가 검증을 맡고, Engine의 검증 결과는 참고 신호로만 씁니다. 이는 'LangSmith는 기록 대상이고 게이트 결정은 로컬 코드가 한다'는 PLAN_33의 원칙과도 같습니다. 나중에 합성 자료만 쓰는 읽기 전용 replay graph를 LangSmith Deployment에 올려 baseline으로 쓰는 방안을 검토할 수 있습니다.

### 6.4 자동화 수준

| 수준 | 사람이 하는 일 | 위험 |
|---|---|---|
| 1 | Engine이 수정안을 내고 게이트가 평가하면, 사람이 병합과 적용을 결정합니다. | 사람의 검토가 병목이 됩니다. |
| 2 | 허용 범위의 수정안은 게이트를 통과하면 자동으로 후보 릴리스가 됩니다. 운영 적용 직전에만 사람이 확인합니다. 금지 범위는 수준 1과 같습니다. | 평가 사례가 실제 사용을 대표하지 못하면 잘못된 개선이 후보에 오릅니다. |
| 3 | 허용 범위는 canary와 감시까지 자동으로 진행하고, 회귀 시 자동 복귀합니다. | 실제 사용자 trace가 충분해야 회귀를 감지할 수 있습니다. 지금은 사용자가 없어 감지 근거가 약합니다. |

현재는 수준 2를 권장합니다. 제품 철학은 사람 판단을 줄이는 것을 목표로 하지만, '개선이 행동 권한을 넓힐 수 없다'와 '자기평가만으로 승격하지 않는다'는 조건도 함께 둡니다. 실제 사용자 trace가 쌓이면 수준 3으로 올리는 조건을 따로 정합니다.

## 7. 루프 B 개요

1. 결과가 확인된 Case·run·영수증에서 경험 기록을 만듭니다. 전체 재설계 §6에 따라 background에서 정리하며, '성공했다'는 모델 자기평가만 저장하지 않습니다.
2. 반복해서 효과가 확인된 경험을 매장 절차 후보로 정리합니다. DM12에 따라 자기평가만으로 승격하지 않습니다.
3. 같은 매장의 입력으로 기존 절차와 후보 절차를 shadow 비교한 뒤, 매장 범위에만 적용합니다. 적용한 절차는 되돌릴 수 있습니다.
4. 다른 매장이나 다른 tenant로 전파하는 것은 기본값이 아닙니다. 비식별·목적·동의·집계 기준을 따로 검토합니다.
5. Deep Agents의 기억 메커니즘(StoreBackend 등)은 저장 수단으로 쓸 수 있지만, 저장·권한·철회의 책임은 Store OS 계약이 맡습니다.

## 8. 인프라 구성

| 구성 | 위치 | 현재 상태 |
|---|---|---|
| 매니저 runtime | 로컬 FastAPI, worker, LangGraph, PG | 유지합니다. |
| trace·평가 자료·Engine | LangSmith SaaS. 2026-10-10 결정에 따라 SaaS를 먼저 쓰고 이후 self-host로 옮깁니다. | 조직·region·project는 확인 전입니다(PLAN71 `ENV-LS-ORG-REGION-PROJECT`). |
| 수정안 PR | GitHub `verydeeeeplearning/storemanager` | W 브랜치는 로컬에 기록된 `origin/main`에 없는 commit 202개와 미커밋 변경을 갖고 있습니다. |
| 온라인 채점 | OpenAI Decisions API | 기존 채점기를 재사용합니다. |
| 내부 Agent(선택) | MDA | preview 접근이 필요합니다. |
| baseline·preview deployment(이후) | LangSmith Deployment | 클라우드 평가 DB가 필요해 보류합니다. |
| 샌드박스 | PLAN_65 | GCP 보류에 따라 보류를 유지합니다. |

## 9. 선행 조건과 막는 요소

1. **LangSmith 플랜과 Engine 접근.** Engine v2는 Plus·Enterprise SaaS에서 제공합니다. PLAN71 대장의 `ENV-ENGINE-ACCESS`와 `ENV-LS-ORG-REGION-PROJECT`는 `not_assessed`입니다. 계정 상태는 사용자가 확인해야 합니다.
2. **GitHub 동기화.** Engine의 수정안은 저장소 코드를 기준으로 만들어집니다. W 브랜치(`codex/plan71-handoff-20261017`)와 미커밋 변경이 원격에 없으면 Engine은 오래된 코드를 보고 수정안을 만듭니다. 커밋과 푸시는 사용자 승인이 필요합니다.
3. **입력 자료.** 실제 사용자가 없고 고객 파일럿은 보류입니다. 초기 입력은 합성 시나리오(PLAN71의 기능별 설계 슬롯 142개, 업무 흐름 설계 시나리오 28개), red team 입력, 개발자의 직접 사용입니다. 합성 사례에만 맞춰 개선될 위험이 있으므로, 개선에 쓰는 사례와 별도로 승격 판정용 보존 사례(holdout)를 둡니다.
4. **예산.** 실제 모델 평가 누적 비용은 10월 25일 기준 8,422원이고, 10월 26일 PLAN_72 실제 확인에서 87원을 더 썼습니다. 한도는 10,000원입니다. 측정된 run 비용은 예약 마진 실행 약 11원, N4·NR 두 실행 합계 184원(1회 평균 92원)입니다. 이를 단순히 곱하면 2차 승격 실험 1회(비교 대상별 50개, 총 100 run)는 약 1,100원~9,200원입니다(추정). 추가 예산 없이는 2차 실험 1회도 어렵습니다.
5. **기존 미결과의 관계.** R3-B·R4·R5 실제 인수, 정상 질문 종료의 실제 모델 검증 등은 계속 미결입니다. 루프 A는 별도 구현 묶음으로 진행하며, 기존 미결을 완료로 바꾸지 않습니다.
6. **관측 분류 오류.** 현재 자동 coverage는 의도된 질문 종료의 `cancelled`를 `tool_failure`로 분류합니다(2026-10-19 인계 §2의 미결). 이 상태로 Engine을 연결하면 정상 종료를 실패로 묶은 문제가 만들어질 수 있으므로, 루프 시작 전에 분류기를 고치는 것을 권장합니다.

## 10. 단계안

아래는 승인 뒤 PLAN 문서로 구체화할 초안입니다. 각 단계는 TDD(RED→GREEN→REFACTOR)와 기존 품질 게이트를 따릅니다.

| 단계 | 내용 | 완료 판단 |
|---|---|---|
| 0 환경 확인 | LangSmith 조직·플랜·Engine 접근, MDA preview 여부, 설치본·공식 API 대조, GitHub 동기화 방식 결정 | 외부 조건이 `verified` 또는 구체적인 보류 사유로 기록됩니다. |
| 1 업무 로직 묶음 | 매니저 지시문과 skill을 묶음으로 옮기고 `assemble_deep_agent`가 읽게 합니다. | 같은 입력에서 도구 목록과 지시문이 이전과 같고, 하위 Agent 봉인 검사가 유지됩니다. |
| 2 신호 수집 | self-report 도구, 온라인 Decision 채점, project 분리, 취소 분류기 수정 | 합성 run 1건에서 self-report와 채점 feedback이 LangSmith trace에 붙은 것을 수신 확인합니다. |
| 3 Engine 연결 | 개선 수신함(webhook·CLI), 변경 범위 분류기, 수정안을 후보 묶음으로 바꾸는 경로 | 금지 범위를 건드린 수정안이 루프에서 빠지는 반례가 시험으로 확인됩니다. |
| 4 게이트·원장 | 1차 재현 평가, 2차 승격 실험 묶음, 변경안 원장, canary·복귀 | 실패한 후보가 적용되지 않고, 적용한 후보를 이전 digest로 복귀할 수 있습니다. |
| 5 로컬 순환 1회 | 합성 문제 1건을 발견→수정안→평가→적용→감시까지 로컬에서 진행 | trace·DB·화면으로 전 과정을 대조합니다. |
| 6 운영 배포 | §13에서 정한 배포 대상에 애플리케이션을 배포합니다. 환경별 LangSmith project, 배포 digest와 묶음 digest의 연결, canary·복귀 절차를 함께 구성합니다. | 배포된 환경에서 run 1건의 trace·DB·화면을 대조하고, 이전 digest로 복귀하는 절차를 한 번 실행합니다. |
| 7 배포 환경 순환 1회 | 배포된 환경의 dogfood run에서 문제 발견→적용→감시까지 진행 | 로컬 순환과 같은 대조를 배포 환경에서 반복합니다. |
| 8 선택 | 루프 B 착수 또는 내부 Agent MDA 시범 | 별도 결정 |

## 11. 결정할 항목

| 번호 | 결정 | 결과(2026-10-31 사용자 결정) |
|---|---|---|
| D1 | MDA 적용 범위 | **자체 하네스 유지.** 매니저는 지금의 Deep Agents 조립을 유지합니다. MDA 형식의 업무 로직 묶음(A1)과 매장 자료가 없는 내부 Agent(A2)에만 MDA를 적용합니다. |
| D2 | 자동화 수준 | **수준 2.** 허용 범위의 수정안은 게이트를 통과하면 자동 후보 릴리스가 되고, 운영 적용 직전에만 사람이 확인합니다. 금지 범위는 루프가 바꾸지 않습니다. |
| D3 | 루프 예산 | **실험별 승인.** 단계 1~4는 실제 모델 호출 없이 진행합니다. 실제 실험은 실행 전에 추정 비용을 보고하고 그때마다 승인을 받습니다. |
| D4 | 첫 대상 업무 | **미정.** 사용자가 후보를 목록으로 만들어 하나씩 정하기로 했습니다. 후보는 §12에 있습니다. |
| D5 | 실제 배포 | **배포까지 진행합니다.** 사용자가 인프라 관점에서 애플리케이션을 실제로 배포하겠다고 했습니다. 배포 대상과 GCP 보류(D62-12) 해제 범위는 §13에서 따로 정합니다. |

## 12. 루프 적용 대상 업무 후보

사용자 결정(D4)에 따라 후보를 하나씩 검토합니다. 아래 '기록'은 인계 문서와 실행 기록에 있는 사실이고, '기록 없음'은 이번 조사에서 근거를 찾지 못한 항목입니다. 루프는 고칠 문제가 있어야 동작하므로, 알려진 실패가 있는지도 함께 적었습니다.

| 후보 | 결과를 판정하는 상태 oracle | run 비용 기록 | 루프가 다룰 알려진 문제 | 겹치는 미결·주의점 |
|---|---|---|---|---|
| W1 업무 흐름 채팅 저작(PLAN_72) | 변경안 원장의 상태(적용·막힘·취소·되돌림), 업무 흐름 버전 | 저작 1건과 예약 실행 2건 합계 87원(2026-10-26) | 예약 적용 뒤 최종 안내 미발행(미해결). 버전 인자 추측 실패(run `0955ce2b…`)는 서버 기준값으로 이미 보완 | 미발행 원인이 지시문인지 코드인지 아직 모릅니다. 코드 원인이면 루프의 허용 범위 밖입니다. |
| W2 마진 확인 예약 실행(F05) | 마진 금액·비율 계산 결과(예: 70,000원·70%)와 run 상태 | 예약 실행 약 11원 | 기록된 실패 없음 | 실패가 없으면 Engine이 찾을 문제가 적습니다. 회귀 감시 기준선으로 쓰기 좋습니다. |
| W3 사실 질문·답변 재개(N 시리즈) | `waiting_for_facts` 상태, 같은 Case의 재개 run, 다음 확인 저장 | N4·NR 두 실행 합계 184원 | N3가 질문 대신 기록을 선택, N5가 질문 전에 멈춤, 정상 질문 종료의 실제 모델 검증 미완료 | 취소 분류기 오류(§9의 6번)와 R5 미결이 겹칩니다. 분류기를 먼저 고쳐야 합니다. |
| W4 재고 부족 확인(업무 흐름 재고 블록) | 재고 조회 결과와 부족 품목 알림 | 업무 흐름 재고 블록 단독 비용 기록 없음 | 기록 없음 | 발주·이동은 R3-B 범위이며 미결입니다. 읽기와 알림까지만 대상입니다. |
| W5 지원사업 공고 조사(MON-03 dossier) | dossier 결과, 원문 수집 기록, 출처 저장 | 기록 없음 | 기록 없음 | 비동기 Deep Agents 경로라 매니저와 실행 구조가 다릅니다. 공공 데이터 키가 필요합니다. |
| W6 매니저 대화 접수·의도 분류 | 접수 결과와 지원 업무 분류(`manager_admission_scenario.py`) | 기록 없음 | 기록 없음 | 여러 기능에 걸친 문제를 볼 수 있지만, 답변 품질은 상태 oracle로 판정하기 어렵습니다. |

검토 순서는 W1부터 제안합니다. W1은 알려진 미해결 문제가 있고, 수정이 허용 범위(지시문·도구 설명)에 속할 가능성을 바로 확인할 수 있기 때문입니다. W2는 회귀 감시 기준선으로 함께 쓰는 것을 제안합니다. 순서와 채택 여부는 항목별로 정합니다.

## 13. 실제 배포를 포함한 인프라 경로

현재 GCP에는 마이파이소용 운영 프로젝트가 없습니다. 이전 고객 환경은 삭제를 요청했고, 새 프로젝트는 지정하지 않았습니다(`docs/operations/GCP_ENVIRONMENT_STATUS.md`, 2026-10-29). GCP 접촉 보류(D62-12)도 문서상 유지 중입니다. 따라서 배포를 시작하려면 배포 대상과 보류 해제 범위를 먼저 정해야 합니다.

| 옵션 | 구성 | Engine 활용 범위 | 필요한 결정과 작업 |
|---|---|---|---|
| 1 GCP 단독 | 기존 PLAN_34·PLAN_62 구성입니다. Cloud Run(web, api), Scheduler의 `/tick`, PG(DB 큐·checkpoint·outbox), 서울 리전을 씁니다. | 문제 발견과 수정안 PR은 쓸 수 있습니다. v2 자동 검증은 쓸 수 없으므로 로컬·CI 게이트가 검증합니다. | D62-12 해제, 새 프로젝트 ID·결제·도메인·인증·저장소 결정 |
| 2 LangSmith Deployment 중심 | 매니저 runtime을 LangSmith Deployment(Cloud 또는 Hybrid)로 옮기고 web·DB는 따로 둡니다. | v2 자동 검증까지 쓸 수 있습니다. | 현재 FastAPI·worker·tick·outbox·RLS 구조를 Agent Server 구조로 옮기는 큰 전환, Cloud 지역(US·EU)과 데이터 위치 결정 |
| 3 혼합 | 운영은 옵션 1로 배포합니다. Engine 검증 대상만 합성 자료를 쓰는 읽기 전용 replay graph(`langgraph.eval.json`)를 LangSmith Deployment에 올리고, 평가 DB는 운영 DB와 분리합니다. | 읽기 전용 업무는 v2 자동 검증을 쓰고, 쓰기 업무는 로컬·CI 게이트가 검증합니다. | 옵션 1의 결정, 클라우드에서 접근할 수 있는 평가 전용 DB, replay 인증 비밀 관리 |

옵션 3을 권장합니다. 운영 구조는 이미 설계·구현된 PLAN_34·PLAN_62 경로를 쓰고, Engine v2의 자동 검증은 위험이 작은 읽기 전용 업무부터 쓸 수 있기 때문입니다. 옵션 2는 Engine 활용 범위가 가장 넓지만, 현재 런타임 구조를 크게 바꿔야 합니다.

배포하면 루프에 다음 항목이 추가됩니다.

1. 환경별 LangSmith project(평가, dogfood, 운영)를 나누고, run마다 목적지를 고정합니다. 현재 `STOREOS_TRACE_SINK`와 경로 고정 규칙을 그대로 씁니다.
2. 실제 사용자 run의 trace는 지금의 metadata·참조 투영을 유지합니다. Engine이 운영 대화 내용까지 진단하게 하려면 공개 범위(PLAN71 `ENV-DATA-DISCLOSURE-D14`는 `held`)를 따로 결정해야 합니다.
3. 배포 단위의 digest와 업무 로직 묶음의 digest를 연결해, 어떤 배포에서 어떤 지시문·skill이 실행됐는지 trace에서 확인할 수 있게 합니다.
4. 실제 사용자 trace가 쌓이면 자동화 수준 3으로 올리는 조건을 다시 검토합니다.

## 14. 근거 자료

- 발표 정리: `C:/Users/aquap/Downloads/Why Own Your Intelligence Harrison Chase Keynote Interrupt London.md`(2026-10-30 게시), `C:/Users/aquap/Downloads/Inside Managed Deep Agents mda CLI, Context Hub, and Harbor Evals Interrupt Lond.md`(2026-10-26 게시)
- LangSmith Engine 공식 문서: [Engine 개요](https://docs.langchain.com/langsmith/engine), [Engine 설정](https://docs.langchain.com/langsmith/engine-setup), [Engine 문제 목록](https://docs.langchain.com/langsmith/engine-issues.md), [Engine v2 red team 발표](https://www.langchain.com/blog/langsmith-engine-v2-redteam)
- MDA 공식 사용 안내: 로컬 `managed-deep-agents` skill(프로젝트 파일 구성, 백엔드, MCP 도구, 사용하지 않을 조건)
- W 문서: `MEMORY.md`(제품 설계 철학), `docs/plans/PLAN_71_adlc_engine_product_completion.md`, `docs/plans/PLAN_72_workflow_authoring_change_sets.md`, `docs/release/plan71/HANDOFF_next_agent_20261019.md`, `docs/release/plan71/implementation-status.json`
- W 코드: `src/infrastructure/agents/deep_agent_assembly.py`, `src/infrastructure/agents/manager_agent.py`, `src/infrastructure/agents/instructions.py`, `src/infrastructure/evaluation/{decision_grader,experiment_gate,agent_server,product_path_runner,shadow_runtime}.py`, `src/infrastructure/observability/{langsmith_exporter,trace_sink_selection}.py`, `langgraph.eval.json`
