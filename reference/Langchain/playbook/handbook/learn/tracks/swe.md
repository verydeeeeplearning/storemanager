# SWE·앱 아키텍처 트랙 (김민수)

**목표** — Store OS 백엔드(LangGraph + deepagents)를 *구현*하는 데 필요한 것부터. 런타임·내결함성·deepagents 구현·샌드박스 보안·관측·배포·모델경계 강제를 코드 관점으로.

> 코드 워크스루와 "Failure Modes / Troubleshooting" 절을 가장 꼼꼼히 보세요. 사례 연구(Part 12)와 메모리 이론 일부는 선택입니다(맨 아래 참고).

## 1단계 — Harness 기초와 Middleware

먼저 무엇을 만드는지부터.

1. [CH-00 핸드북 읽는 법 (권위 등급·인용 규율)](../../parts/PART-00/CH-00-reading-guide.ko.md)
2. [CH-01 에이전트란: Agent = Model + Harness](../../parts/PART-01/CH-01-agent-anatomy.ko.md)
3. [CH-03 커스텀 harness 만들기: create_agent + Middleware](../../parts/PART-01/CH-03-custom-harness-middleware.ko.md)
4. [CH-04 Middleware 훅 라이프사이클](../../parts/PART-01/CH-04-middleware-lifecycle.ko.md)
5. [CH-02 Loop Engineering](../../parts/PART-01/CH-02-loop-engineering.ko.md) · [CH-06 ADLC](../../parts/PART-01/CH-06-adlc.ko.md)

## 2단계 — LangGraph 런타임·내결함성 (구현 핵심)

이 파트가 백엔드 신뢰성의 토대입니다.

6. [CH-11 Durable Execution과 체크포인트 (super-step·thread_id·재개)](../../parts/PART-02/CH-11-durable-execution-checkpoint.ko.md)
7. [CH-12 Delta Channels: 체크포인트 폭증 방지](../../parts/PART-02/CH-12-delta-channels.ko.md)
8. [CH-09 노드 단위 내결함성: RetryPolicy·TimeoutPolicy·error_handler](../../parts/PART-02/CH-09-node-fault-tolerance.ko.md)
9. [CH-10 SAGA·보상 트랜잭션](../../parts/PART-02/CH-10-saga-compensation.ko.md)
10. [CH-13 프로덕션 런타임 능력 지도·deploy](../../parts/PART-02/CH-13-production-runtime-deploy.ko.md)
11. [CH-15 토큰→에이전트 스트림](../../parts/PART-02/CH-15-token-to-agent-streams.ko.md) · [CH-14 Autonomous Context Compression](../../parts/PART-02/CH-14-autonomous-context-compression.ko.md) · [CH-16 (부록) Self-Healing 루프](../../parts/PART-02/CH-16-production-self-healing.ko.md)

## 3단계 — Deep Agents 구현

12. [CH-17 deepagents 입문: 4대 primitive](../../parts/PART-03/CH-17-deepagents-intro.ko.md)
13. [CH-18 Subagents 설계: context 격리](../../parts/PART-03/CH-18-subagents-design.ko.md)
14. [CH-19 Async/Background Subagents: Agent Protocol·5-tool](../../parts/PART-03/CH-19-async-background-subagents.ko.md)
15. [CH-21 Virtual Filesystem과 Backends](../../parts/PART-03/CH-21-virtual-filesystem-backends.ko.md)
16. [CH-22 Context Compression](../../parts/PART-03/CH-22-context-compression-deepagents.ko.md) · [CH-23 RubricMiddleware](../../parts/PART-03/CH-23-rubric-middleware.ko.md) · [CH-24 Code Interpreter (REPLMiddleware)](../../parts/PART-03/CH-24-code-interpreter-repl.ko.md) · [CH-25 Harness Profiles](../../parts/PART-03/CH-25-harness-profiles-tuning.ko.md)

## 4단계 — 샌드박스·코드 실행 보안

신뢰 불가 코드/도구를 다루는 모든 경로의 안전장치.

17. [CH-44 왜 격리가 필요한가: 위협 모델](../../parts/PART-06/CH-44-why-isolation.ko.md)
18. [CH-45 Lethal Trifecta·Rule of Two](../../parts/PART-06/CH-45-lethal-trifecta-rule-of-two.ko.md)
19. [CH-46 올바른 샌드박스 선택: 5기준](../../parts/PART-06/CH-46-choosing-sandbox.ko.md)
20. [CH-48 두 연결 패턴: Agent-IN-Sandbox vs Sandbox-as-Tool](../../parts/PART-06/CH-48-two-connection-patterns.ko.md)
21. [CH-49 Interpreter: 중간지대](../../parts/PART-06/CH-49-interpreter-middle-ground.ko.md) · [CH-50 Programmatic Tool Calling](../../parts/PART-06/CH-50-programmatic-tool-calling.ko.md) · [CH-52 Auth Proxy](../../parts/PART-06/CH-52-auth-proxy.ko.md) · [CH-53 실행 표면 선택](../../parts/PART-06/CH-53-execution-surface-mapping.ko.md)

## 5단계 — 관측·평가 (디버깅과 회귀 방지)

22. [CH-54 트레이스가 곧 문서다](../../parts/PART-07/CH-54-traces-as-truth.ko.md)
23. [CH-56 3대 primitive: Runs·Traces·Threads](../../parts/PART-07/CH-56-runs-traces-threads.ko.md)
24. [CH-58 trace-centered improvement loop](../../parts/PART-07/CH-58-trace-improvement-loop.ko.md)
25. [CH-62 평가 준비](../../parts/PART-08/CH-62-eval-readiness.ko.md) → [CH-64 Grader 설계](../../parts/PART-08/CH-64-grader-design.ko.md) → [CH-66 Deep Agents eval 아키텍처](../../parts/PART-08/CH-66-deep-agents-eval-arch.ko.md) → [CH-73 promotion gate·CI/CD](../../parts/PART-08/CH-73-promotion-gate.ko.md)

## 6단계 — 배포·보안 enforcement·모델경계 (코드로 강제)

권한·격리·예산은 프롬프트가 아니라 코드로 강제한다(SPEC §5.1).

26. [CH-91 보안의 단일 enforcement seam: middleware](../../parts/PART-10/CH-91-security-enforcement-seam.ko.md)
27. [CH-87 두 가지 agent 인가: Assistants vs Claws](../../parts/PART-10/CH-87-agent-authorization.ko.md)
28. [CH-89 Deploy CLI와 LangGraph 배포: CI/CD](../../parts/PART-10/CH-89-deploy-cli.ko.md) · [CH-90 Managed Deep Agents](../../parts/PART-10/CH-90-managed-deep-agents.ko.md) · [CH-82 Skills 시스템](../../parts/PART-10/CH-82-skills-system.ko.md)
29. [CH-75 LLM Gateway: runtime governance](../../parts/PART-09/CH-75-llm-gateway.ko.md) → [CH-81 모델 경계를 코드로 강제: ModelGatewayPort·TokenBudget](../../parts/PART-09/CH-81-model-boundary-as-code.ko.md) → [CH-76 Coding agent spend 예측](../../parts/PART-09/CH-76-coding-agent-spend.ko.md)

## 선택 (필요할 때)

- **메모리 깊이** — [CH-34](../../parts/PART-05/CH-34-continual-learning-3layers.ko.md)·[CH-37 쓰기 정책](../../parts/PART-05/CH-37-memory-write-policy.ko.md)·[CH-39 거버넌스](../../parts/PART-05/CH-39-memory-governance.ko.md)
- **멀티에이전트 설계** — [CH-26](../../parts/PART-04/CH-26-single-vs-multi-agent.ko.md)·[CH-27](../../parts/PART-04/CH-27-four-patterns.ko.md)·[CH-30 Open SWE](../../parts/PART-04/CH-30-internal-coding-agents.ko.md)
- **사례 연구 (Part 12)** — 구현 의사결정 레퍼런스. [전체 지도](../../handbook-map.md)에서 필요 시.

---

→ 설계 큰 그림은 [AI 설계 트랙](ai-design.md) 참고.
