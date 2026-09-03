# AI 설계 트랙 (김태환)

**목표** — 에이전트 시스템을 *설계*할 수 있을 만큼 전체 그림을 깊게 잡는다. 멘탈모델 → deepagents → 멀티에이전트 → 메모리 → 관측/평가 → 모델경계 순으로 누적한다.

> 이 트랙은 사실상 핸드북 전체를 다룹니다. 단, **읽는 순서**를 "기초 멘탈모델 먼저, 운영/부록은 마지막"으로 재배열했습니다. `core` 챕터를 먼저, `standard`는 같은 파트 안에서 이어서, `appendix`(부록)·사례는 마지막 단계로 미룹니다.

## 1단계 — 기초 멘탈모델 (필수)

여기서 막히면 뒤가 다 흔들립니다. 천천히.

1. [CH-00 핸드북 읽는 법과 출처 권위 등급](../../parts/PART-00/CH-00-reading-guide.ko.md)
2. [CH-01 에이전트란 무엇인가: Agent = Model + Harness](../../parts/PART-01/CH-01-agent-anatomy.ko.md)
3. [CH-02 Loop Engineering: Observe·Decide·Act·Learn](../../parts/PART-01/CH-02-loop-engineering.ko.md)
4. [CH-03 커스텀 harness 만들기: create_agent + Middleware](../../parts/PART-01/CH-03-custom-harness-middleware.ko.md)
5. [CH-06 Agent Development Lifecycle (ADLC)](../../parts/PART-01/CH-06-adlc.ko.md)
6. [CH-05 Harness Engineering 실전: eval로 hill-climbing](../../parts/PART-01/CH-05-harness-hillclimbing.ko.md)
7. [CH-04 Middleware 훅 라이프사이클](../../parts/PART-01/CH-04-middleware-lifecycle.ko.md) · [CH-07 Agentic Engineering 마인드셋](../../parts/PART-01/CH-07-agentic-engineering.ko.md) · [CH-08 Harness는 곧 Memory다](../../parts/PART-01/CH-08-harness-is-memory.ko.md)

## 2단계 — Deep Agents와 Subagents (핵심 아키텍처)

8. [CH-17 deepagents 입문: 4대 primitive](../../parts/PART-03/CH-17-deepagents-intro.ko.md)
9. [CH-18 Subagents 설계: context 격리](../../parts/PART-03/CH-18-subagents-design.ko.md)
10. [CH-19 Async/Background Subagents](../../parts/PART-03/CH-19-async-background-subagents.ko.md)
11. [CH-22 Context Compression](../../parts/PART-03/CH-22-context-compression-deepagents.ko.md)
12. [CH-23 RubricMiddleware: 스스로 평가·교정](../../parts/PART-03/CH-23-rubric-middleware.ko.md)
13. 나머지: [CH-20 Skills 통합 관점](../../parts/PART-03/CH-20-skills-deepagents-view.ko.md) · [CH-21 Virtual Filesystem](../../parts/PART-03/CH-21-virtual-filesystem-backends.ko.md) · [CH-24 Code Interpreter](../../parts/PART-03/CH-24-code-interpreter-repl.ko.md) · [CH-25 Harness Profiles](../../parts/PART-03/CH-25-harness-profiles-tuning.ko.md)

## 3단계 — 멀티 에이전트 아키텍처 결정

14. [CH-26 단일 vs 멀티 에이전트 결정 프레임워크](../../parts/PART-04/CH-26-single-vs-multi-agent.ko.md)
15. [CH-27 네 가지 패턴: Subagents·Skills·Handoffs·Router](../../parts/PART-04/CH-27-four-patterns.ko.md)
16. [CH-29 Subagents 심화: 구조화 출력·병렬 실행](../../parts/PART-04/CH-29-subagents-structured-output.ko.md)
17. [CH-30 내부 코딩 에이전트: Open SWE & Deep Agents](../../parts/PART-04/CH-30-internal-coding-agents.ko.md)
18. 나머지: [CH-28 성능 분석](../../parts/PART-04/CH-28-multi-agent-performance.ko.md) · [CH-31 에이전틱 vs 결정론적](../../parts/PART-04/CH-31-agentic-vs-deterministic.ko.md) · [CH-32 General vs Specialized](../../parts/PART-04/CH-32-general-vs-specialized.ko.md) · [CH-33 횡단 관심사](../../parts/PART-04/CH-33-crosscutting-concerns.ko.md)

## 4단계 — 메모리·컨텍스트 엔지니어링

19. [CH-34 지속 학습의 3계층: Model·Harness·Context](../../parts/PART-05/CH-34-continual-learning-3layers.ko.md)
20. [CH-35 COALA 메모리 분류](../../parts/PART-05/CH-35-coala-memory.ko.md)
21. [CH-37 메모리 쓰기 정책](../../parts/PART-05/CH-37-memory-write-policy.ko.md)
22. [CH-39 메모리 거버넌스: HITL·Prompt Injection 방어](../../parts/PART-05/CH-39-memory-governance.ko.md)
23. [CH-41 Context Hub](../../parts/PART-05/CH-41-context-hub.ko.md)
24. 나머지: [CH-36 백엔드](../../parts/PART-05/CH-36-memory-backends.ko.md) · [CH-38 Skills as Memory](../../parts/PART-05/CH-38-skills-as-memory.ko.md) · [CH-40 Agent Builder 메모리](../../parts/PART-05/CH-40-agent-builder-memory-ops.ko.md) · [CH-42 학습 루프 닫기](../../parts/PART-05/CH-42-context-hub-learning-loop.ko.md) · [CH-43 (부록) 열린 메모리 로드맵](../../parts/PART-05/CH-43-open-memory-roadmap.ko.md)

## 5단계 — 관측·평가 (개선 루프의 엔진)

25. [CH-54 트레이스가 곧 문서다](../../parts/PART-07/CH-54-traces-as-truth.ko.md)
26. [CH-56 3대 primitive: Runs·Traces·Threads](../../parts/PART-07/CH-56-runs-traces-threads.ko.md)
27. [CH-57 feedback가 학습을 만든다](../../parts/PART-07/CH-57-feedback-powers-learning.ko.md)
28. [CH-58 trace-centered improvement loop](../../parts/PART-07/CH-58-trace-improvement-loop.ko.md)
29. [CH-62 평가 준비](../../parts/PART-08/CH-62-eval-readiness.ko.md) → [CH-63 평가 레벨·dataset](../../parts/PART-08/CH-63-eval-levels-datasets.ko.md) → [CH-64 Grader 설계](../../parts/PART-08/CH-64-grader-design.ko.md)
30. [CH-66 Deep Agents eval 아키텍처](../../parts/PART-08/CH-66-deep-agents-eval-arch.ko.md) · [CH-70 human judgment](../../parts/PART-08/CH-70-human-judgment-loop.ko.md) · [CH-71 LangSmith Engine](../../parts/PART-08/CH-71-langsmith-engine.ko.md)
31. 나머지 관측/평가: [CH-55](../../parts/PART-07/CH-55-why-agent-observability.ko.md)·[CH-59](../../parts/PART-07/CH-59-production-monitoring.ko.md)·[CH-60](../../parts/PART-07/CH-60-traces-to-insights.ko.md)·[CH-65](../../parts/PART-08/CH-65-eval-execution.ko.md)·[CH-67](../../parts/PART-08/CH-67-efficient-verifiers.ko.md)·[CH-69](../../parts/PART-08/CH-69-reusable-evaluators.ko.md)·[CH-72](../../parts/PART-08/CH-72-evaluating-skills.ko.md)·[CH-73](../../parts/PART-08/CH-73-promotion-gate.ko.md)

## 6단계 — 런타임·모델경계 (설계 시 알아야 할 하부)

32. [CH-11 Durable Execution과 체크포인트](../../parts/PART-02/CH-11-durable-execution-checkpoint.ko.md) · [CH-12 Delta Channels](../../parts/PART-02/CH-12-delta-channels.ko.md)
33. [CH-09 노드 단위 내결함성](../../parts/PART-02/CH-09-node-fault-tolerance.ko.md) · [CH-14 Autonomous Context Compression](../../parts/PART-02/CH-14-autonomous-context-compression.ko.md) · [CH-15 토큰→에이전트 스트림](../../parts/PART-02/CH-15-token-to-agent-streams.ko.md)
34. [CH-74 Model Neutrality](../../parts/PART-09/CH-74-model-neutrality.ko.md) → [CH-77 Open model 임계점](../../parts/PART-09/CH-77-open-models-threshold.ko.md) → [CH-79 evals로 right-sizing](../../parts/PART-09/CH-79-model-rightsizing-evals.ko.md)

## 7단계 — 보안·플랫폼·사례 (마무리)

35. 샌드박스 보안 모델: [CH-44](../../parts/PART-06/CH-44-why-isolation.ko.md)·[CH-45 Lethal Trifecta·Rule of Two](../../parts/PART-06/CH-45-lethal-trifecta-rule-of-two.ko.md)·[CH-46 샌드박스 선택](../../parts/PART-06/CH-46-choosing-sandbox.ko.md)·[CH-48 두 연결 패턴](../../parts/PART-06/CH-48-two-connection-patterns.ko.md)·[CH-49 Interpreter](../../parts/PART-06/CH-49-interpreter-middle-ground.ko.md)·[CH-52 Auth Proxy](../../parts/PART-06/CH-52-auth-proxy.ko.md)
36. 플랫폼·스킬: [CH-82 Skills 시스템(정본)](../../parts/PART-10/CH-82-skills-system.ko.md)·[CH-87 두 가지 인가](../../parts/PART-10/CH-87-agent-authorization.ko.md)·[CH-91 보안 enforcement seam](../../parts/PART-10/CH-91-security-enforcement-seam.ko.md)
37. **사례 연구 (Part 12)** — 설계 결정의 실제 증거. [전체 지도](../../handbook-map.md)의 Part 12에서 관심 사례부터.

---

→ 구현 디테일이 더 궁금하면 [SWE 트랙](swe.md)을, 비개발 동료에게 공유할 땐 [Biz 트랙](biz.md)을 권하세요.
